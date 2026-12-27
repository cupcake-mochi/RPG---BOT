"""Prepara e verifica uma cópia particular. A troca na Carteira é um segundo pedido."""
import asyncio
from dataclasses import dataclass
import logging
from urllib.parse import urlencode

import httpx

from closure_bot.ficha_nova.leitor import VERSAO, posicao
from . import migracao as mg
from . import cores_paineis
from .copias_banco import ReferenciaCopia, hash_texto
from .copias_google import DRIVE, ID, observar
from .modelos import CICLO_2026, ID_CICLO_2026
from .provedores import ErroProvedor, MODIFICADO
from .segredos import AcessoNegado, Conflito, json_bytes

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/"
CAMPOS = ("sheets(properties(sheetId,title,hidden,gridProperties(rowCount,columnCount)),merges,columnGroups,"
          "data(startRow,startColumn,rowMetadata(pixelSize),columnMetadata(pixelSize),"
          "rowData(values(userEnteredValue,effectiveValue(errorValue),"
          "dataValidation(condition),note,textFormatRuns,"
          f"userEnteredFormat(textFormat(bold,italic,{','.join(mg.FONTE_VISUAL)}),"
          f"numberFormat,{','.join(mg.FORMATO_VISUAL)})))))")
log = logging.getLogger(__name__)
TENTATIVAS_LEITURA = 3


def paginas(folhas):
    """Limita a resposta REST quando a ficha traz os quatro quartetos expandidos."""
    lote, total = [], 0
    for p in folhas:
        nome = p["title"]
        grade = p.get("gridProperties", {})
        altura, largura = grade.get("rowCount", 0), grade.get("columnCount", 0)
        if not altura or not largura:
            raise ErroProvedor("formato")
        titulo = "'" + nome.replace("'", "''") + "'"
        area = altura * largura
        if lote and (len(lote) >= 3 or total + area > 78000):
            yield lote
            lote, total = [], 0
        if area > 78000:
            passo = max(1, 42000 // largura)
            for inicio in range(0, altura, passo):
                fim = min(inicio + passo, altura)
                yield [(nome, f"{titulo}!A{inicio+1}:{mg.endereco(fim-1, largura-1)}")]
        else:
            lote.append((nome, titulo))
            total += area
    if lote:
        yield lote


@dataclass(frozen=True)
class MetadadosOrigem:
    versao: str
    modificado: str | None
    acessos: tuple[str, ...]
    permissoes: tuple[tuple[str, str, str], ...] = ()

    def mesma_modificacao(self, outra):
        return (self.modificado is not None and self.modificado == outra.modificado
                and self.acessos == outra.acessos and self.permissoes == outra.permissoes)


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
            fields="id,version,modifiedTime,ownedByMe,trashed,permissions(id,type,role,displayName,deleted)")),
            self.token.acesso)
        if (meta.get("id") != arquivo or meta.get("ownedByMe") is not True
                or meta.get("trashed") is not False or not meta.get("version")):
            raise AcessoNegado("É preciso ser dono da ficha.")
        membros = [p for p in meta.get("permissions", []) if not p.get("deleted") and p["role"] != "owner"]
        acessos = tuple(sorted(p.get("displayName") or p["type"] for p in membros))
        permissoes = tuple(sorted((p.get("id", ""), p["type"], p["role"]) for p in membros))
        modificado = meta.get("modifiedTime")
        if not isinstance(modificado, str) or not MODIFICADO.fullmatch(modificado):
            modificado = None
        return MetadadosOrigem(meta["version"], modificado, acessos, permissoes)

    async def destino(self, ref, d):
        await self.antes()
        meta = await observar(self.p, self.token.acesso, ref.operacao, d["origem"], d["destino"])
        return meta.versao

    async def sem_edicao(self, arquivo, versao):
        await self.antes()
        meta = await self.p._json(DRIVE + "/" + arquivo + "?" + urlencode(dict(
            fields="id,version,createdTime,modifiedTime")), self.token.acesso)
        criado = meta.get("createdTime")
        return (meta.get("id") == arquivo and meta.get("version") == versao
                and isinstance(criado, str) and MODIFICADO.fullmatch(criado) is not None
                and meta.get("modifiedTime") == criado)

    async def ler(self, arquivo):
        await self.antes()
        base = SHEETS + arquivo + "?"
        campos = f"properties({mg.ARTES_EXTERNAS}),sheets(properties(sheetId,title,gridProperties))"
        meta = await self.p._json(base + urlencode(dict(fields=campos)),
                                  self.token.acesso)
        folhas = [s["properties"] for s in meta["sheets"]]
        # Consultar os intervalos físicos do Google e indexar pela função histórica da guia.
        internos = {p["title"]: mg.paineis.nome_interno(p) for p in folhas}
        if len(set(internos.values())) != len(folhas):
            raise ErroProvedor("formato")
        area = sum(p.get("gridProperties", {}).get("rowCount", 0) *
                   p.get("gridProperties", {}).get("columnCount", 0) for p in folhas)
        limite = 800000
        if area > limite and set(mg.paineis.DESTINOS.values()) <= set(internos.values()):
            novas = mg.paineis.contrato()["abas"]
            limite += sum(novas[n]["tamanho"][0] * novas[n]["tamanho"][1]
                          for n in mg.paineis.DESTINOS.values())
            if mg.paineis.INDICE in internos.values() and mg.paineis.INDICE in novas:
                h, w = novas[mg.PRINCIPAL]["tamanho"]
                a, b = novas[mg.paineis.INDICE]["tamanho"]
                limite += h * (w - mg.paineis.INICIO_CONSULTA) + a * b
            if mg.paineis.BASE in internos.values():
                a, b = novas[mg.paineis.BASE]["tamanho"]
                limite += a * b
        if len(folhas) > 32 or area > limite:
            raise ErroProvedor("tamanho")
        resultado = mg.Ficha()
        resultado.artes_externas = meta.get("properties", {}).get(mg.ARTES_EXTERNAS) is True
        # Não manter o JSON completo de duas planilhas na memória ao mesmo tempo.
        for conjunto in paginas(folhas):
            nomes = [internos[n] for n, _ in conjunto]
            ranges = [r for _, r in conjunto]
            await self.antes()
            obj = await self.p._json(base + urlencode(dict(fields=CAMPOS, ranges=ranges), doseq=True),
                                     self.token.acesso, limite=32 * 1024 * 1024)
            parte = await asyncio.to_thread(mg.abas, obj)
            if set(parte) != set(nomes):
                raise ErroProvedor("formato")
            for nome, aba in parte.items():
                if nome not in resultado:
                    resultado[nome] = aba
                    continue
                anterior = resultado[nome]
                if (aba.gid, aba.tamanho, aba.oculta) != (anterior.gid, anterior.tamanho, anterior.oculta):
                    raise ErroProvedor("formato")
                if anterior.celulas.keys() & aba.celulas.keys():
                    raise ErroProvedor("formato")
                for campo in ("mesclas", "celulas", "alturas", "larguras", "formatos"):
                    getattr(anterior, campo).update(getattr(aba, campo))
                anterior.alertas.extend(aba.alertas)
            del obj, parte
        return resultado

    async def cores(self, arquivo, intervalo, altura, largura):
        await self.antes()
        campos = ("sheets(data(rowData(values(userEnteredFormat("
                  "backgroundColorStyle,textFormat(foregroundColorStyle))))))")
        url = SHEETS + arquivo + "?" + urlencode(dict(fields=campos, ranges=intervalo))
        obj = await self.p._json(url, self.token.acesso, limite=16 * 1024 * 1024)
        dados = obj["sheets"][0]["data"][0].get("rowData", [])
        for i in range(altura):
            linha = dados[i].get("values", []) if i < len(dados) else []
            # Só as cores. Copiar o formato inteiro também levaria a validação antiga.
            dados_linha = [v.get("userEnteredFormat", {}) for v in linha]
            yield dados_linha + [{}] * (largura - len(dados_linha))

    async def copiar_cores(self, fonte, destino, origem, plano):
        paleta = origem.get("_CORES")
        if not paleta or not (paleta.valor("E1") or {}).get("stringValue", "").startswith("cor: "):
            return
        for nome in mg.ABAS_VISUAIS:
            if plano.paineis and nome in mg.paineis.DESTINOS:
                continue
            aba = origem[nome]
            altura, largura = aba.tamanho
            if plano.paineis and nome == mg.PRINCIPAL:
                largura = min(largura, mg.paineis.INICIO_CONSULTA)
            passo = max(1, 35000 // largura)
            for inicio in range(0, altura, passo):
                fim = min(inicio + passo, altura)
                intervalo = f"'{nome}'!A{inicio + 1}:{mg.endereco(fim - 1, largura - 1)}"
                async def ler(arquivo):
                    return [l async for l in self.cores(arquivo, intervalo, fim - inicio, largura)]
                anterior = await ler(fonte)
                atual = await ler(destino)
                diferentes = [[a if a != b else None for a, b in zip(x, y)]
                              for x, y in zip(anterior, atual)]
                for pedido in mg.faixas_de_cor(aba.gid, diferentes):
                    area = pedido["repeatCell"]["range"]
                    area["startRowIndex"] += inicio
                    area["endRowIndex"] += inicio
                    plano.pedidos.append(pedido)
                del anterior, atual, diferentes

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
            if nome == mg.INV and a in plano.retratos_novos:
                painel, celula, medidas, nota = plano.retratos_novos[a]
                # As molduras antigas e novas têm tamanhos distintos. Só tocar na
                # âncora da foto, conservando uma cópia local do formato de chegada.
                y, x = posicao(a)
                if aba.mesclas[a][0] < 2 or medidas == (1, 1):
                    raise mg.Incompativel(f"{nome}!{a}")
                caixa = mg.faixa(painel, *posicao(celula), *medidas)
                foto, reserva = mg.faixa(gid, y, x), mg.faixa(gid, y + 1, x)
                alvo = mg.faixa(painel, *posicao(celula))
                plano.pedidos.extend([
                    {"unmergeCells": {"range": area}},
                    {"unmergeCells": {"range": caixa}},
                    {"copyPaste": {"source": alvo, "pasteType": "PASTE_FORMAT", "destination": reserva}},
                    {"copyPaste": {"source": foto, "pasteType": "PASTE_NORMAL", "destination": alvo}},
                    {"copyPaste": {"source": reserva, "pasteType": "PASTE_FORMAT", "destination": alvo}},
                    {"updateCells": {"range": alvo, "fields": "note",
                                     "rows": [{"values": [{"note": nota} if nota else {}]}]}},
                    {"mergeCells": {"range": caixa, "mergeType": "MERGE_ALL"}},
                ])
                continue
            plano.pedidos.append({"copyPaste": {"source": area, "pasteType": "PASTE_NORMAL",
                                   "destination": {**area, "sheetId": plano.ids_imagens.get(nome, aba.gid)}}})
        # Única exclusão. A aba foi criada pelo próprio copyTo nesta operação.
        plano.pedidos.append({"deleteSheet": {"sheetId": gid}})


async def colorir_paineis(g, destino, nova, validar):
    """Prepara só a apresentação da cópia. O conteúdo entra em um único lote posterior."""
    pedidos = await asyncio.to_thread(lambda: list(cores_paineis.pedidos(nova)))
    for i in range(0, len(pedidos), 4500):
        await validar()
        await g.lote(destino, pedidos[i:i+4500])
    return bool(pedidos)


async def ler_origem(google, arquivo, referencia, atual, assinatura=None, visual=None):
    """Reconcilia a versão só com modificação, acessos e conteúdo preservados."""
    for _ in range(TENTATIVAS_LEITURA):
        if atual != referencia and not referencia.mesma_modificacao(atual):
            raise Conflito("A ficha de origem mudou.")
        grade = await google.ler(arquivo)
        depois = await google.fonte(arquivo)
        if depois == atual:
            if assinatura is not None and await asyncio.to_thread(mg.assinatura, grade) != assinatura:
                raise Conflito("O conteúdo da ficha de origem mudou.")
            if visual is not None and await asyncio.to_thread(mg.assinatura_visual, grade) != visual:
                raise Conflito("A aparência da ficha de origem mudou.")
            return depois, grade
        del grade
        atual = depois
    raise Conflito("A versão da ficha de origem ainda está mudando.")


async def conferir_anexos(g, destino, validar, base, visual=None):
    """Espera o copyTo do retrato assentar no Drive. Só repete a leitura."""
    atual = await validar()
    assinatura = None
    for _ in range(5):
        com_anexos = await g.ler(destino)
        nomes = set(mg.FOTO["abas"])
        edicao = mg.paineis.reconhecer(com_anexos)
        if edicao:
            nomes.update(mg.paineis.DESTINOS.values())
            if edicao in mg.paineis.COM_CONSULTA:
                nomes.add(mg.paineis.INDICE)
            if edicao == mg.paineis.VERSAO:
                nomes.add(mg.paineis.BASE)
        originais = {n: s for n, s in com_anexos.items() if n in nomes}
        if await asyncio.to_thread(mg.assinatura, originais) != base:
            raise Conflito("A ficha mudou durante a transferência das abas.")
        if visual is not None and await asyncio.to_thread(mg.assinatura_visual, originais) != visual:
            raise Conflito("A aparência mudou durante a transferência das abas.")
        conferida = await asyncio.to_thread(mg.assinatura, com_anexos)
        if assinatura is not None and conferida != assinatura:
            raise Conflito("Os anexos mudaram durante a transferência.")
        assinatura = conferida
        del com_anexos, originais
        depois = await validar()
        if atual == depois:
            return depois
        atual = depois
    raise Conflito("A transferência das abas ainda está mudando.")


async def migrar(servico, membro, personagem, confirmar=None, *, sessao):
    b = servico._banco
    fonte = await b("contexto_preencher", membro, personagem)
    if not ID.fullmatch(fonte.arquivo):
        raise ErroProvedor("arquivo")
    alvo = mg.paineis.VERSAO if mg.paineis.ARQUIVO.is_file() else mg.ATUAL
    pedido = f"migrar-{personagem}-{fonte.revisao}-{alvo}"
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
    referencia = await g.fonte(fonte.arquivo)
    referencia, origem = await ler_origem(g, fonte.arquivo, referencia, referencia)
    edicao = mg.edicao(origem)
    textos = edicao == mg.paineis.VERSAO and mg.paineis.precisa_textos(origem)
    if (edicao == mg.paineis.VERSAO and not textos) or (edicao == mg.ATUAL and alvo == mg.ATUAL):
        return {"estado": "atual"}
    mg.paineis.pendencias(origem)
    if edicao == mg.ATUAL or edicao in mg.paineis.EDICOES:
        modelo = await g.ler(ID_CICLO_2026)
        await asyncio.to_thread(mg.conferir_modelo, modelo)
        if mg.edicao(modelo) == edicao and not (textos and mg.paineis.precisa_textos(origem, modelo)):
            return {"estado": "atual"}
        if edicao in mg.paineis.EDICOES and mg.edicao(modelo) not in mg.paineis.MODELOS:
            raise mg.Incompativel("O modelo não contém os painéis.")
        del modelo
    grupos = [] if edicao in mg.paineis.EDICOES else mg.quartetos(origem[mg.INV])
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
        try:
            await servico.copiar_modelo(membro.servidor, membro.usuario, **opcoes)
        except Conflito:
            # Algumas cópias mudam até o modifiedTime durante a criação.
            # Nunca repetir files.copy. Comparar a candidata exata com o
            # modelo original estável, incluindo notas, fórmulas e mesclas.
            pendente = await conferir()
            candidata = pendente.get("candidata")
            if (pendente["estado"] != "enviada" or not candidata
                    or candidata["arquivo"] == fonte.arquivo):
                raise
            async def observar_par():
                await g.antes()
                v = await servico.provedores.versao_arquivo(token.acesso, ID_CICLO_2026)
                if v != pendente["versao_origem"]:
                    raise Conflito("O modelo mudou.")
                await g.antes()
                return await observar(servico.provedores, token.acesso, ref.operacao,
                                      ID_CICLO_2026, candidata["arquivo"])
            async def medir(arquivo):
                grade = await g.ler(arquivo)
                await asyncio.to_thread(mg.conferir_modelo, grade)
                return await asyncio.to_thread(mg.assinatura, grade)

            await observar_par()
            modelo = await medir(ID_CICLO_2026)
            antes = await observar_par()
            for tentativa in range(3):
                copia = await medir(candidata["arquivo"])
                depois = await observar_par()
                if copia != modelo:
                    raise Conflito("A candidata diverge do modelo.")
                if antes == depois:
                    break
                antes = depois
            else:
                raise Conflito("A versão da candidata ainda está mudando.")
            await conferir()
            await b("registrar_destino_copia", membro, ref, antes,
                    comparacao=(candidata, pendente["versao_origem"], modelo, copia))
        d = await conferir()
    destino = d["destino"]
    if not destino or destino in (d["origem"], fonte.arquivo):
        raise Conflito("Destino inválido.")

    async def guardar(anterior, novo):
        m = await servico._membro(membro.servidor, membro.usuario)
        await b("registrar_migracao", m, fonte, ref, anterior, novo)

    resultado = await transferir(g, fonte.arquivo, referencia, origem, edicao, grupos,
                                 ref, d, pedido, guardar, confirmar=confirmar)
    if confirmar is None or resultado["estado"] != "conferida":
        return resultado
    m = await servico._membro(membro.servidor, membro.usuario)
    await sessao()
    await b("trocar_arquivo", m, personagem, arquivo=destino, conexao=fonte.conexao,
            contrato=VERSAO, revisao=fonte.revisao, pedido=ref.operacao)
    return dict(estado="trocada", arquivo=destino, anterior=fonte.arquivo)


async def transferir(g, arquivo, referencia, origem, edicao, grupos, ref, d, pedido, guardar,
                     *, confirmar=None, assinatura_modelo=None):
    """Motor comum. Só o chamador da Carteira pode trocar um vínculo após a conferência."""
    destino = d["destino"]
    if not destino or destino in (d["origem"], arquivo):
        raise Conflito("Destino inválido.")
    assinatura = await asyncio.to_thread(mg.assinatura, origem)
    visual_origem = await asyncio.to_thread(mg.assinatura_visual, origem)

    async def validar():
        nonlocal referencia
        observada = await g.fonte(arquivo)
        if observada != referencia:
            if not referencia.mesma_modificacao(observada):
                raise Conflito("A ficha de origem mudou.")
            referencia, _ = await ler_origem(g, arquivo, referencia, observada, assinatura, visual_origem)
            log.warning("Migração retomada após avanço da versão da origem sem edição.")
        return await g.destino(ref, d)

    dados = dict(arquivo=destino, anterior=arquivo)
    diario = d.get("migracao")
    atual = await validar()
    resposta_incerta = False
    if diario is None:
        # No pedido avulso a prova de equivalência é a assinatura do próprio
        # modelo, incluindo notas e mesclas. A Carteira usa seu diário persistente.
        if confirmar is not None or (assinatura_modelo is None and atual != d["versao_destino"] and
                                     not await g.sem_edicao(destino, atual)):
            raise Conflito("A cópia mudou antes da atualização.")
        for tentativa in range(5):
            nova = await g.ler(destino)
            await asyncio.to_thread(mg.conferir_modelo, nova)
            if assinatura_modelo is not None and await asyncio.to_thread(mg.assinatura, nova) != assinatura_modelo:
                raise Conflito("A cópia diverge da planilha oficial.")
            depois = await validar()
            if depois == atual:
                break
            if tentativa == 4 or (assinatura_modelo is None and not await g.sem_edicao(destino, depois)):
                raise Conflito("A cópia mudou durante a leitura.")
            atual = depois
            del nova
            await asyncio.sleep(1 + tentativa)
        inicio = {"estado": "preparando", "fonte": assinatura, "pedido": pedido}
        await guardar(None, inicio)
        versao_destino = mg.edicao(nova)
        com_paineis = versao_destino in mg.paineis.MODELOS
        if grupos and not com_paineis:
            await g.lote(destino, mg.criar_quartetos(nova[mg.INV], grupos))
            atual = await validar()
            nova = await g.ler(destino)
        base = await asyncio.to_thread(mg.assinatura, nova)
        base_visual = await asyncio.to_thread(mg.assinatura_visual, nova)
        plano = await asyncio.to_thread(mg.planejar, origem, nova)
        if "_CORES" in origem and origem["_CORES"].valor("E1"):
            await g.copiar_cores(arquivo, destino, origem, plano)
        # A preparação da paleta pode demorar uma janela de cota do Sheets.
        # O Drive avança a versão da cópia nesse intervalo, inclusive sem edição.
        # Conferir a assinatura completa em uma leitura estável. Nunca repetir a escrita.
        depois = await validar()
        if depois != atual:
            if assinatura_modelo is None and ((grupos and not com_paineis) or not await g.sem_edicao(destino, depois)):
                raise Conflito("A cópia mudou durante a preparação.")
            for _ in range(TENTATIVAS_LEITURA):
                relida = await g.ler(destino)
                if await asyncio.to_thread(mg.assinatura, relida) != base:
                    raise Conflito("A ficha diverge do modelo após a preparação.")
                if await asyncio.to_thread(mg.assinatura_visual, relida) != base_visual:
                    raise Conflito("A aparência da cópia mudou durante a preparação.")
                del relida
                atual = await validar()
                if atual == depois:
                    break
                if assinatura_modelo is None and not await g.sem_edicao(destino, atual):
                    raise Conflito("A cópia foi editada durante a preparação.")
                depois = atual
            else:
                raise Conflito("A cópia ainda está sendo criada pelo Google.")
        repintada = com_paineis and await colorir_paineis(g, destino, nova, validar)
        esperado = await asyncio.to_thread(mg.assinatura, nova)
        prevista = await asyncio.to_thread(mg.assinatura_visual, nova)
        artes_previstas = getattr(nova, "artes_externas", False)
        # A conferência só precisa dos resumos. Não manter três grades e as
        # cópias temporárias de até dezesseis retratos simultaneamente.
        del nova
        await anexos(g, arquivo, destino, origem, plano, validar)
        if plano.proprias or plano.imagens or repintada:
            atual = await conferir_anexos(g, destino, validar, base, base_visual)
        plano.pedidos.append({"updateSpreadsheetProperties": {
            "properties": {"title": "Ciclo Maldito · " + str(
                (origem[mg.PRINCIPAL].valor("AO25") or {}).get("stringValue", "Ficha"))[:100]},
            "fields": "title"}})
        relatorio = dict(campos={mg.paineis.nome_real(n, versao_destino): v for n,v in plano.contagem.items()},
                         abas=plano.proprias, revisar=[mg.paineis.rotulo_real(a, versao_destino) for a in plano.revisar],
                         imagens={mg.paineis.nome_real(n, versao_destino): v for n,v in plano.imagens.items()},
                         quartetos=[i+1 for i in grupos], de=edicao, para=versao_destino)
        diario = {**inicio, "estado": "verificando", "esperado": esperado,
                  "aparencia": prevista,
                  "artes_externas": artes_previstas,
                  "relatorio": relatorio}
        await guardar(inicio, diario)
        if await validar() != atual:
            raise Conflito("A cópia foi editada antes da gravação.")
        try:
            await g.lote(destino, plano.pedidos)
        except (TimeoutError, ErroProvedor) as erro:
            if isinstance(erro, ErroProvedor) and erro.codigo != "temporario":
                raise
            resposta_incerta = True
            log.warning("Migração com resposta de gravação incerta. Conferindo a cópia.")
        del plano
    # Se o POST final perdeu a resposta, só se relê. Nunca reenviar lotes ou copyTo.
    if diario["estado"] == "preparando" or diario["fonte"] != assinatura:
        return dict(estado="incompleta", **dados)
    atual = await validar()
    for tentativa in range(TENTATIVAS_LEITURA):
        lida = await g.ler(destino)
        conteudo = await asyncio.to_thread(mg.assinatura, lida) == diario["esperado"]
        aparencia = "aparencia" not in diario or (
            await asyncio.to_thread(mg.assinatura_visual, lida) == diario["aparencia"])
        artes = "artes_externas" not in diario or (
            getattr(lida, "artes_externas", False) == diario["artes_externas"])
        corresponde = conteudo and aparencia and artes
        depois = await validar()
        if depois == atual and corresponde:
            break
        if tentativa + 1 == TENTATIVAS_LEITURA or (depois == atual and not resposta_incerta):
            log.warning("Cópia não conferida: conteúdo=%s aparência=%s artes=%s versão estável=%s",
                        conteudo, aparencia, artes, depois == atual)
            return dict(estado="incompleta", **dados)
        atual = depois
        if resposta_incerta:
            await asyncio.sleep(tentativa + 1)
        del lida
    if confirmar is None:
        alertas = [f"{s.titulo or nome}!{a}" for nome, s in lida.items() for a in s.alertas]
        return dict(estado="conferida", operacao=ref.operacao, acessos=list(referencia.acessos), alertas=alertas,
                    **dados, **diario["relatorio"])
    return dict(estado="conferida", **dados)
