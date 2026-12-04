"""Prepara e verifica uma cópia particular. A troca na Carteira é um segundo pedido."""
import asyncio
from urllib.parse import urlencode

import httpx

from closure_bot.ficha_nova.leitor import VERSAO, posicao
from . import migracao as mg
from .copias_banco import ReferenciaCopia, hash_texto
from .copias_google import DRIVE, ID, observar
from .modelos import CICLO_2026, ID_CICLO_2026
from .provedores import ErroProvedor
from .segredos import AcessoNegado, Conflito, json_bytes

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
CAMPOS = ("sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)),merges,"
          "data(startRow,startColumn,rowData(values(userEnteredValue,effectiveValue(errorValue),"
          "dataValidation(condition),note,textFormatRuns,"
          "userEnteredFormat(textFormat(bold,italic))))))")


class Google:
    def __init__(self, servico, token, conta, conferir):
        self.servico = servico
        self.p = servico.provedores
        self.token = token
        self.conta = hash_texto(conta)
        self.conferir = conferir

    async def antes(self):
        await self.servico.cotas.esperar(self.conta)
        await self.conferir()
        if self.servico.agora() + 15 >= self.token.expira:
            raise ErroProvedor("expirado")

    async def fonte(self, arquivo):
        await self.antes()
        meta = await self.p._json(DRIVE + "/" + arquivo + "?" + urlencode(dict(
            fields="id,version,ownedByMe,trashed,permissions(type,role,displayName,deleted)")), self.token.acesso)
        if (meta.get("id") != arquivo or meta.get("ownedByMe") is not True
                or meta.get("trashed") is not False or not meta.get("version")):
            raise AcessoNegado("É preciso ser dono da ficha.")
        acessos = [p.get("displayName") or p["type"] for p in meta.get("permissions", [])
                   if not p.get("deleted") and p["role"] != "owner"]
        return meta["version"], acessos

    async def destino(self, ref, d):
        await self.antes()
        meta = await observar(self.p, self.token.acesso, ref.operacao, d["origem"], d["destino"])
        return meta.versao

    async def ler(self, arquivo):
        await self.antes()
        base = SHEETS + arquivo + "?"
        meta = await self.p._json(base + urlencode(dict(fields="sheets(properties(title,gridProperties))")),
                                  self.token.acesso)
        folhas = [s["properties"] for s in meta["sheets"]]
        if len(folhas) > 32 or sum(p.get("gridProperties", {}).get("rowCount", 0) *
                                   p.get("gridProperties", {}).get("columnCount", 0) for p in folhas) > 800000:
            raise ErroProvedor("tamanho")
        resultado = {}
        # Não manter o JSON completo de duas planilhas na memória ao mesmo tempo.
        for i in range(0, len(folhas), 3):
            nomes = [p["title"] for p in folhas[i:i+3]]
            ranges = ["'" + n.replace("'", "''") + "'" for n in nomes]
            await self.antes()
            obj = await self.p._json(base + urlencode(dict(fields=CAMPOS, ranges=ranges), doseq=True),
                                     self.token.acesso, limite=32 * 1024 * 1024)
            parte = await asyncio.to_thread(mg.abas, obj)
            if set(parte) != set(nomes):
                raise ErroProvedor("formato")
            resultado.update(parte)
        return resultado

    async def post(self, caminho, corpo):
        if len(json_bytes(corpo)) > 8 * 1024 * 1024:
            raise ErroProvedor("tamanho")
        await self.antes()
        try:
            r = await self.p._cliente_http().post(SHEETS + caminho, json=corpo,
                headers={"Authorization": "Bearer " + self.token.acesso}, timeout=180)
            if r.status_code != 200:
                raise ErroProvedor("temporario")
            return r.json()
        except (httpx.HTTPError, ValueError):
            raise ErroProvedor("temporario") from None

    async def lote(self, arquivo, pedidos):
        await self.post(arquivo + ":batchUpdate", {"requests": pedidos})

    async def copiar_aba(self, velha, gid, nova):
        r = await self.post(f"{velha}/sheets/{gid}:copyTo", {"destinationSpreadsheetId": nova})
        return r["sheetId"]


async def anexos(g, fonte, destino, origem, plano, validar):
    for nome in [*plano.proprias, *plano.imagens]:
        aba = origem[nome]
        await validar()
        gid = await g.copiar_aba(fonte, aba.gid, destino)
        if nome in plano.proprias:
            plano.pedidos.insert(0, {"updateSheetProperties": {
                "properties": {"sheetId": gid, "title": nome}, "fields": "title"}})
            continue
        for a in plano.imagens[nome]:
            area = mg.faixa(gid, *posicao(a), *aba.mesclas.get(a, (1, 1)))
            plano.pedidos.append({"copyPaste": {"source": area, "pasteType": "PASTE_NORMAL",
                                   "destination": {**area, "sheetId": aba.gid}}})
        # Única exclusão. A aba foi criada pelo próprio copyTo nesta operação.
        plano.pedidos.append({"deleteSheet": {"sheetId": gid}})


async def migrar(servico, membro, personagem, confirmar=None, *, sessao):
    b = servico._banco
    fonte = await b("contexto_preencher", membro, personagem)
    if not ID.fullmatch(fonte.arquivo):
        raise ErroProvedor("arquivo")
    pedido = f"migrar-{personagem}-{fonte.revisao}-{mg.ATUAL}"
    opcoes = dict(conexao=fonte.conexao, modelo=CICLO_2026, pedido=pedido)
    ref = None

    async def conferir():
        await sessao()
        m = await servico._membro(membro.servidor, membro.usuario)
        await b("conferir_preencher", m, fonte)
        if ref:
            return await b("contexto_copia", m, ref)

    cred, token = await servico._renovar_google(membro, fonte)
    g = Google(servico, token, cred.conta, conferir)
    if fonte.arquivo == ID_CICLO_2026:
        raise AcessoNegado("Selecione sua ficha pessoal.")
    versao, acessos = await g.fonte(fonte.arquivo)
    origem = await g.ler(fonte.arquivo)
    edicao = mg.edicao(origem)
    if edicao == mg.ATUAL:
        return {"estado": "atual"}
    grupos = mg.quartetos(origem[mg.INV])
    # Um pedido preparado bloqueia novas cópias. Só reservar depois de confirmar o acesso.
    await g.antes()
    try:
        await servico.provedores.versao_arquivo(token.acesso, ID_CICLO_2026)
    except ErroProvedor as exc:
        if exc.codigo in ("acesso", "arquivo"):
            return {"estado": "modelo"}
        raise
    if confirmar is None:
        ref = await b("preparar_copia_modelo", membro, **opcoes)
    else:
        ref = ReferenciaCopia(membro.servidor, membro.usuario, confirmar, fonte.conexao)
    d = await conferir()
    if confirmar is not None and (d.get("migracao") or {}).get("pedido") != pedido:
        raise Conflito("Abra novamente a atualização.")
    if d["estado"] != "identificada":
        if confirmar is not None:
            raise Conflito("Cópia ainda não preparada.")
        await servico.copiar_modelo(membro.servidor, membro.usuario, **opcoes)
        d = await conferir()
    destino = d["destino"]
    if not destino or destino in (d["origem"], fonte.arquivo):
        raise Conflito("Destino inválido.")

    async def validar():
        if (await g.fonte(fonte.arquivo))[0] != versao:
            raise Conflito("A ficha de origem mudou.")
        return await g.destino(ref, d)

    async def guardar(anterior, novo):
        m = await servico._membro(membro.servidor, membro.usuario)
        await b("registrar_migracao", m, fonte, ref, anterior, novo)

    dados = dict(arquivo=destino, anterior=fonte.arquivo)
    diario = d.get("migracao")
    atual = await validar()
    assinatura = await asyncio.to_thread(mg.assinatura, origem)
    if diario is None:
        if confirmar is not None or atual != d["versao_destino"]:
            raise Conflito("A cópia mudou antes da atualização.")
        nova = await g.ler(destino)
        await asyncio.to_thread(mg.conferir_modelo, nova)
        if await validar() != atual:
            raise Conflito("A cópia mudou durante a leitura.")
        inicio = {"estado": "preparando", "fonte": assinatura, "pedido": pedido}
        await guardar(None, inicio)
        if grupos:
            await g.lote(destino, mg.criar_quartetos(nova[mg.INV], grupos))
            atual = await validar()
            nova = await g.ler(destino)
        base = await asyncio.to_thread(mg.assinatura, nova)
        plano = await asyncio.to_thread(mg.planejar, origem, nova)
        if await validar() != atual:
            raise Conflito("A cópia mudou durante a preparação.")
        await anexos(g, fonte.arquivo, destino, origem, plano, validar)
        if plano.proprias or plano.imagens:
            atual = await validar()
            com_anexos = await g.ler(destino)
            originais = {n: s for n, s in com_anexos.items() if n in mg.FOTO["abas"]}
            if await asyncio.to_thread(mg.assinatura, originais) != base:
                raise Conflito("A ficha mudou durante a transferência das abas.")
        plano.pedidos.append({"updateSpreadsheetProperties": {
            "properties": {"title": "Ciclo Maldito · " + str(
                (origem[mg.PRINCIPAL].valor("AO25") or {}).get("stringValue", "Ficha"))[:100]},
            "fields": "title"}})
        relatorio = dict(campos=dict(plano.contagem), abas=plano.proprias, revisar=plano.revisar,
                         imagens=plano.imagens, quartetos=[i+1 for i in grupos], de=edicao, para=mg.ATUAL)
        diario = {**inicio, "estado": "verificando", "esperado": await asyncio.to_thread(mg.assinatura, nova),
                  "relatorio": relatorio}
        await guardar(inicio, diario)
        if await validar() != atual:
            raise Conflito("A cópia foi editada antes da gravação.")
        await g.lote(destino, plano.pedidos)
    # Se o POST final perdeu a resposta, só se relê. Nunca reenviar lotes ou copyTo.
    if diario["estado"] == "preparando" or diario["fonte"] != assinatura:
        return dict(estado="incompleta", **dados)
    atual = await validar()
    lida = await g.ler(destino)
    if await asyncio.to_thread(mg.assinatura, lida) != diario["esperado"] or await validar() != atual:
        return dict(estado="incompleta", **dados)
    if confirmar is None:
        alertas = [f"{nome}!{a}" for nome, s in lida.items() for a in s.alertas]
        return dict(estado="conferida", operacao=ref.operacao, acessos=acessos, alertas=alertas,
                    **dados, **diario["relatorio"])
    m = await servico._membro(membro.servidor, membro.usuario)
    await sessao()
    await b("trocar_arquivo", m, personagem, arquivo=destino, conexao=fonte.conexao,
            contrato=VERSAO, revisao=fonte.revisao, pedido=ref.operacao)
    return dict(estado="trocada", **dados)
