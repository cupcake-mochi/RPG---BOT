"""GC:atualizar. Autorizações temporárias, sem cadastro, troca de vínculo ou compartilhamento."""
import asyncio
from dataclasses import dataclass, field
import hmac
import html
import logging
import re
import secrets
import time
from urllib.parse import urlencode

from aiohttp import web

from . import migracao as mg
from .copias_banco import ReferenciaCopia
from .copias_google import ID, enviar, observar, procurar
from .migracao_servico import Google, ler_origem, transferir
from .modelos import ID_CICLO_2026 as MODELO
from .provedores import ErroProvedor, TokenGoogle
from .segredos import AcessoNegado, Conflito, ErroCarteira
from .web import CFG, CONSULTAS, PROVEDORES
from .web_carteira import MIGRACOES

PEDIDOS = web.AppKey("atualizacoes_discord", dict)
PRAZO = 900
GOOGLE = ("fonte", "modelo")
log = logging.getLogger(__name__)


class ModeloIncompativel(mg.Incompativel):
    """A divergência pertence à Oficial, não à ficha do jogador."""


class TransferenciaIncompativel(mg.Incompativel):
    """Edição reconhecida, mas um campo não pode ser transferido com segurança."""


class Recusada(AcessoNegado):
    """Recusa com explicação própria para a pessoa. O texto é fixo, sem dado da conta ou da ficha."""


def aviso_incompativel(erro):
    # Mostrar só nomes de abas conhecidos e endereços de célula. Nunca o
    # conteúdo de uma célula ou um título particular do jogador no Discord.
    nome, _, celula = str(erro.lugar).partition("!")
    visivel = nome in mg.FOTO["abas"] or nome in mg.paineis.DESTINOS.values()
    onde = ""
    if visivel:
        onde = " em " + (mg.AMALDICOADA if nome == mg.paineis.DESTINOS[mg.AMALDICOADA] else nome)
        if re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", celula):
            onde += "!" + celula
    if isinstance(erro, ModeloIncompativel):
        return f"O modelo oficial mudou{onde}. Avise a equipe para revisar o modelo. Sua ficha original está intacta."
    if isinstance(erro, TransferenciaIncompativel):
        return (f"Reconheci a versão, mas não consegui transferir os dados{onde} com segurança. "
                "Avise a equipe e continue usando a ficha original.")
    return (f"Não reconheci a estrutura da ficha{onde}. Confira se o link é da sua cópia "
            "e se alguma aba foi removida ou renomeada.")


@dataclass(repr=False)
class Pedido:
    servidor: str
    usuario: str
    arquivo: str
    protocolo: str = field(default_factory=lambda: secrets.token_hex(24))
    chave: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    ate: float = field(default_factory=lambda: time.monotonic() + PRAZO)
    estado: str = "aguardando"
    aviso: str = ""
    url: str = ""
    etapa: str = "discord"
    cookie: str = ""
    estado_oauth: str = ""
    verificador: str = ""
    conta: str = ""
    recado: str = ""

    def ativo(self):
        return time.monotonic() < self.ate

    def finalizar(self, estado, aviso="", url=""):
        self.estado, self.aviso, self.url = estado, aviso, url
        self.ate = time.monotonic() + 300
        self.cookie = self.estado_oauth = self.verificador = self.conta = self.chave = self.recado = ""

    def resposta(self, cfg):
        dados = dict(estado=self.estado, protocolo=self.protocolo)
        if self.estado == "aguardando":
            dados["url"] = cfg.origem + "/atualizar/" + self.chave
        elif self.estado == "conferida":
            dados["url"] = self.url
        if self.aviso:
            dados["aviso"] = self.aviso
        return dados


def autorizar(cfg, s, u):
    # Vale em qualquer servidor do bot. Quem confere a participação é membro(); a posse da ficha, o Google.
    if not cfg.pode_atualizar(u, s):
        raise AcessoNegado("Atualização indisponível.")


async def pedir(app, s, u, dados):
    cfg = app[CFG]
    autorizar(cfg, s, u)
    itens = app[PEDIDOS]
    if set(dados) == {"protocolo"} and isinstance(dados["protocolo"], str):
        p = itens.get(dados["protocolo"])
        if not p or not p.ativo() or (p.servidor, p.usuario) != (s, u):
            raise AcessoNegado("Pedido indisponível.")
        if p.estado == "conferida":
            await app[CONSULTAS]._membro(s, u)
        return p.resposta(cfg)
    arq = dados.get("arquivo")
    if set(dados) != {"arquivo"} or not isinstance(arq, str) or not ID.fullmatch(arq) or arq == MODELO:
        raise ErroCarteira("Informe o link de uma ficha pessoal.")
    await app[CONSULTAS]._membro(s, u)
    for p in itens.values():
        if (p.servidor, p.usuario) == (s, u) and p.ativo():
            if p.arquivo == arq and p.estado != "erro":
                return p.resposta(cfg)
            if p.estado in ("processando", "aguardando"):
                raise Conflito("Há um pedido em andamento.")
    if len(itens) >= 200:
        raise web.HTTPTooManyRequests()
    p = Pedido(s, u, arq)
    itens[p.protocolo] = p
    return p.resposta(cfg)


async def copiar(svc, p, token, conferir):
    g = Google(svc, token, p.conta, conferir)
    fonte = await g.fonte(p.arquivo)
    fonte, origem = await ler_origem(g, p.arquivo, fonte, fonte)
    edicao = mg.edicao(origem)
    reparo = edicao == mg.paineis.VERSAO and mg.paineis.precisa_talentos_inv(origem)
    textos = edicao == mg.paineis.VERSAO and mg.paineis.precisa_textos(origem)
    if edicao == mg.paineis.VERSAO and not reparo and not textos:
        return {"estado": "atual"}
    mg.paineis.pendencias(origem)
    grupos = [] if edicao in mg.paineis.EDICOES else mg.quartetos(origem[mg.INV])
    # Uma cópia recém-criada pode ter modifiedTime posterior à criação.
    # O padrão de comparação vem do próprio modelo, nunca da candidata.
    try:
        oficial = await g.ler(MODELO)
        await asyncio.to_thread(mg.conferir_modelo, oficial)
        edicao_oficial = mg.edicao(oficial)
        textos = textos and mg.paineis.precisa_textos(origem, oficial)
    except mg.Incompativel as exc:
        raise ModeloIncompativel(exc.lugar) from exc
    if edicao == edicao_oficial and not reparo and not textos:
        return {"estado": "atual"}
    if edicao in mg.paineis.EDICOES and edicao_oficial not in mg.paineis.MODELOS:
        raise ModeloIncompativel("O modelo não contém os painéis.")
    assinatura_modelo = await asyncio.to_thread(mg.assinatura, oficial)
    del oficial
    ref = ReferenciaCopia(p.servidor, p.usuario, secrets.token_hex(32), "")
    await g.antes()
    try:
        destino = await enviar(g.p, token.acesso, ref.operacao, MODELO)
    except ErroProvedor as erro:
        if erro.codigo != "copia_incerta":
            raise
        # Uma resposta perdida não autoriza um segundo POST.
        await g.antes()
        destino = await procurar(g.p, token.acesso, ref.operacao, MODELO)
    if destino in (MODELO, p.arquivo):
        raise Conflito("Destino inválido.")
    await g.antes()
    meta = await observar(g.p, token.acesso, ref.operacao, MODELO, destino)
    d = dict(origem=MODELO, destino=destino, versao_destino=meta.versao)

    async def guardar(anterior, novo):
        if d.get("migracao") != anterior:
            raise Conflito("Etapa inválida.")
        d["migracao"] = novo

    try:
        return await transferir(g, p.arquivo, fonte, origem, edicao, grupos, ref, d,
                                p.protocolo, guardar, assinatura_modelo=assinatura_modelo)
    except mg.LancamentoPendente:
        raise
    except mg.Incompativel as exc:
        raise TransferenciaIncompativel(exc.lugar) from exc


async def executar(app, p, token):
    svc = app[CONSULTAS]

    async def conferir():
        autorizar(app[CFG], p.servidor, p.usuario)
        if not p.ativo():
            raise Conflito("Tempo esgotado.")

    try:
        await conferir()
        await svc._membro(p.servidor, p.usuario)
        resultado = await asyncio.wait_for(copiar(svc, p, token, conferir),
                                           max(1, p.ate - time.monotonic()))
        await conferir()
        await svc._membro(p.servidor, p.usuario)
        if resultado["estado"] == "atual":
            p.finalizar("atual")
        elif resultado["estado"] == "conferida":
            revisar, erros = len(resultado["revisar"]), len(resultado["alertas"])
            aviso = ""
            if revisar or erros:
                aviso = f"Confira a cópia antes de usar. Há {revisar} campos para revisar e {erros} alertas de fórmula."
            p.finalizar("conferida", aviso, "https://docs.google.com/spreadsheets/d/" + resultado["arquivo"] + "/edit")
        else:
            p.finalizar("erro", "A conferência encontrou diferenças. Continue usando a ficha original.")
    except mg.LancamentoPendente:
        p.finalizar("erro", "Há um ajuste de vida, energia ou integridade pendente. Espere a caixa esvaziar e tente novamente.")
    except mg.Incompativel as exc:
        p.finalizar("erro", aviso_incompativel(exc))
    except AcessoNegado:
        p.finalizar("erro", "Confira se a conta Google é dona da ficha e se você ainda está no servidor.")
    except Conflito as exc:
        # Identifica a guarda que interrompeu a operação, sem registrar informações da ficha.
        tb = exc.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        log.warning("Conferência de cópia interrompida em %s:%d", tb.tb_frame.f_code.co_name, tb.tb_lineno)
        p.finalizar("erro", "A planilha mudou durante a conferência. Feche as edições e tente de novo.")
    except Exception as exc:
        log.warning("Atualização avulsa interrompida (%s)", type(exc).__name__)
        p.finalizar("erro", "Não consegui conferir a cópia. Sua ficha original continua intacta.")


def nome_cookie(cfg, p):
    return ("__Host-" if cfg.segura else "") + "gcup_" + p.protocolo


def preparar(app, p, etapa):
    p.etapa = etapa
    p.estado_oauth = "gcup_" + secrets.token_urlsafe(32)
    p.verificador = secrets.token_urlsafe(56)
    arquivo = {"discord": None, "fonte": p.arquivo, "modelo": MODELO}[etapa]
    provedor = "discord" if etapa == "discord" else "google"
    return app[PROVEDORES].autorizar(provedor, p.estado_oauth, p.verificador,
                                     modelo=arquivo, temporario=True)


def com_cookie(app, p, resp):
    cfg = app[CFG]
    resp.set_cookie(nome_cookie(cfg, p), p.cookie, path="/", max_age=PRAZO,
                    httponly=True, samesite="Lax", secure=cfg.segura)
    return resp


def proxima(app, p, etapa):
    return com_cookie(app, p, web.HTTPFound(preparar(app, p, etapa)))


def pagina(titulo, textos, botao=None, aviso="", status=200):
    e = html.escape
    corpo = "".join(f"<p>{e(x)}</p>" for x in textos)
    if aviso:
        corpo = f'<p class="aviso" role="status">{e(aviso)}</p>' + corpo
    if botao:
        corpo += f'<p><a class="botao" href="{e(botao[1], quote=True)}">{e(botao[0])}</a></p>'
    return web.Response(status=status, content_type="text/html", text=(
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{e(titulo)} · Guias do Ciclo</title><link rel="stylesheet" href="/static/conectar.css"></head>'
        f'<body><main><p class="marca">GUIAS DO CICLO</p><h1>{e(titulo)}</h1>{corpo}</main></body></html>'))


def pagina_google(app, p):
    """As duas idas ao Google são iguais na tela. Sem esta página, a segunda parecia um erro (27/12/2026)."""
    recado, p.recado = p.recado, ""
    url = preparar(app, p, p.etapa)
    if p.etapa == "fonte":
        resp = pagina("Etapa 1 de 2: sua ficha", (
            "O Google vai pedir sua conta. Escolha a conta dona da ficha.",
            "Depois selecione a ficha que aparece na janela e confirme."), ("Escolher minha ficha", url), recado)
    else:
        resp = pagina("Etapa 2 de 2: ficha modelo", (
            "Sua ficha já foi reconhecida. Falta só liberar a ficha modelo, de onde sai a versão nova.",
            "O Google vai abrir de novo, com as mesmas telas da primeira vez. Não é erro.",
            "Escolha a mesma conta, selecione “Ciclo Maldito · Ficha Oficial” e confirme."),
            ("Continuar para a etapa 2", url), recado)
    return com_cookie(app, p, resp)


def localizar(app, campo, valor):
    for p in app[PEDIDOS].values():
        if (p.ativo() and p.estado == "aguardando" and valor and valor.isascii()
                and hmac.compare_digest(getattr(p, campo), valor)):
            autorizar(app[CFG], p.servidor, p.usuario)
            return p
    raise web.HTTPGone(text="Este pedido expirou ou já foi usado. Confira suas mensagens no Discord.")


def cookie_confere(request, p):
    cookie = request.cookies.get(nome_cookie(request.app[CFG], p), "")
    return bool(cookie and cookie.isascii() and hmac.compare_digest(cookie, p.cookie))


async def iniciar(request):
    app = request.app
    p = localizar(app, "chave", request.match_info["chave"])
    if request.method == "HEAD":
        return web.Response()
    # Pré-visualizações do Discord não devem invalidar uma autorização em andamento: elas chegam sem o
    # cookie e não seguem o botão. Quem fechou a janela do Google volta para a etapa em que parou.
    if p.etapa in GOOGLE and cookie_confere(request, p):
        return pagina_google(app, p)
    if p.etapa in GOOGLE and request.query.get("reiniciar") == "1":
        p.conta = p.recado = ""
    elif p.etapa != "discord":
        return pagina("Esta atualização já começou", (
            "Volte para a janela em que você abriu o Google.",
            "Se você fechou essa janela ou trocou de navegador, comece de novo por aqui."),
            ("Começar de novo", f"/atualizar/{p.chave}?reiniciar=1") if p.etapa in GOOGLE else None, status=409)
    p.cookie = secrets.token_urlsafe(32)
    return proxima(app, p, "discord")


async def retorno(request, provedor, state):
    app, cfg = request.app, request.app[CFG]
    p = localizar(app, "estado_oauth", state)
    if (not cookie_confere(request, p)
            or provedor != ("discord" if p.etapa == "discord" else "google")):
        raise web.HTTPForbidden(text="Continue no navegador em que abriu o link privado.")
    verificador = p.verificador
    p.estado_oauth = p.verificador = ""
    etapa, p.etapa = p.etapa, "retorno"

    def voltar(para, recado=""):
        p.etapa, p.recado = para, recado
        return web.HTTPFound(f"/atualizar/{p.chave}")

    try:
        if etapa in GOOGLE and request.query.get("error") == "access_denied":
            # Fechar a janela do Google não encerra o pedido.
            log.info("Autorização avulsa cancelada na etapa %s", etapa)
            return voltar(etapa, "O Google não recebeu a autorização. Tente de novo quando quiser.")
        if request.query.get("error") or not request.query.get("code"):
            raise AcessoNegado("Cancelado.")
        pr = app[PROVEDORES]
        dados = await pr.trocar_codigo(provedor, estado=state, verificador=verificador,
            retorno=cfg.origem + request.path + "?" + urlencode(list(request.query.items())))
        if provedor == "discord":
            if await pr.usuario_discord(dados["access_token"]) != p.usuario:
                raise AcessoNegado("Discord divergente.")
            await app[CONSULTAS]._membro(p.servidor, p.usuario)
            return proxima(app, p, "fonte")
        cred = pr.token_google(dados)
        token = TokenGoogle(cred.acesso, None, cred.expira)
        conta = await pr.conta_google(token.acesso)
        if p.conta and p.conta != conta:
            raise Recusada("Você escolheu contas Google diferentes nas duas etapas. "
                           "Envie o comando de novo e use a conta dona da ficha nas duas.")
        try:
            await pr.versao_arquivo(token.acesso, p.arquivo)
        except ErroProvedor as erro:
            if etapa != "fonte" or erro.codigo not in ("acesso", "arquivo"):
                raise
            return voltar("fonte", "Essa conta não liberou a ficha. Escolha a conta dona dela e selecione a ficha na janela.")
        p.conta = conta
        try:
            await pr.versao_arquivo(token.acesso, MODELO)
        except ErroProvedor as erro:
            if erro.codigo not in ("acesso", "arquivo"):
                raise
            return voltar("modelo", "" if etapa == "fonte" else
                          "A ficha modelo ainda não foi liberada. Selecione “Ciclo Maldito · Ficha Oficial” na janela.")
        # A mesma fila da Carteira limita a uma cópia pesada por processo.
        fila = app[MIGRACOES]
        if any(not t.done() for _, t in fila.values()):
            p.finalizar("erro", "Outra atualização está em andamento. Tente de novo em alguns minutos.")
        elif p.ativo():
            p.estado = "processando"
            p.cookie = p.chave = ""
            tarefa = asyncio.create_task(executar(app, p, token))
            chave = ("discord", p.protocolo)
            fila[chave] = (p.protocolo, tarefa)
            tarefa.add_done_callback(lambda _: fila.pop(chave, None))
        else:
            p.finalizar("erro", "O pedido expirou. Envie o comando novamente.")
    except Recusada as exc:
        log.warning("Autorização avulsa interrompida (contas diferentes)")
        p.finalizar("erro", str(exc))
    except Exception as exc:
        log.warning("Autorização avulsa interrompida (%s na etapa %s)", type(exc).__name__, etapa)
        p.finalizar("erro", "Autorização não concluída. Use o mesmo Discord e a conta Google dona da ficha em todas as etapas.")
    resp = (pagina("Atualização não concluída", (p.aviso,)) if p.estado == "erro" else
            pagina("Tudo autorizado", ("Pode fechar esta página. O resultado chega no privado do Discord.",)))
    resp.del_cookie(nome_cookie(cfg, p), path="/")
    return resp


def instalar(app):
    app[PEDIDOS] = {}
    app.router.add_get("/atualizar/{chave}", iniciar)

    async def limpar(app):
        log.info("GC:atualizar: %s.", "todos os servidores do bot" if app[CFG].migracao_servidores else "só contas de teste")
        async def rotina():
            while True:
                await asyncio.sleep(30)
                for k, p in list(app[PEDIDOS].items()):
                    if not p.ativo():
                        app[PEDIDOS].pop(k, None)
        tarefa = asyncio.create_task(rotina())
        try:
            yield
        finally:
            tarefa.cancel()
            pendentes = [t for chave, (_, t) in app[MIGRACOES].items() if chave[0] == "discord"]
            for t in pendentes:
                t.cancel()
            await asyncio.gather(tarefa, *pendentes, return_exceptions=True)
    app.cleanup_ctx.append(limpar)
