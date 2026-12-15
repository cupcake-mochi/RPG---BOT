"""GC:atualizar. Autorizações temporárias, sem cadastro, troca de vínculo ou compartilhamento."""
import asyncio
from dataclasses import dataclass, field
import hmac
import logging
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
log = logging.getLogger(__name__)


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

    def ativo(self):
        return time.monotonic() < self.ate

    def finalizar(self, estado, aviso="", url=""):
        self.estado, self.aviso, self.url = estado, aviso, url
        self.ate = time.monotonic() + 300
        self.cookie = self.estado_oauth = self.verificador = self.conta = self.chave = ""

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
    if s not in cfg.servidores or not cfg.pode_atualizar(u, s):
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
    if edicao == mg.ATUAL:
        return {"estado": "atual"}
    grupos = mg.quartetos(origem[mg.INV])
    # Uma cópia recém-criada pode ter modifiedTime posterior à criação.
    # O padrão de comparação vem do próprio modelo, nunca da candidata.
    oficial = await g.ler(MODELO)
    await asyncio.to_thread(mg.conferir_modelo, oficial)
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

    return await transferir(g, p.arquivo, fonte, origem, edicao, grupos, ref, d,
                            p.protocolo, guardar, assinatura_modelo=assinatura_modelo)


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
    except mg.Incompativel:
        p.finalizar("erro", "Não reconheci esta edição da ficha. Envie o link da sua cópia oficial.")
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


def proxima(app, p, etapa):
    p.etapa = etapa
    p.estado_oauth = "gcup_" + secrets.token_urlsafe(32)
    p.verificador = secrets.token_urlsafe(56)
    arquivo = {"discord": None, "fonte": p.arquivo, "modelo": MODELO}[etapa]
    provedor = "discord" if etapa == "discord" else "google"
    url = app[PROVEDORES].autorizar(provedor, p.estado_oauth, p.verificador,
                                    modelo=arquivo, temporario=True)
    resp = web.HTTPFound(url)
    cfg = app[CFG]
    resp.set_cookie(nome_cookie(cfg, p), p.cookie, path="/", max_age=PRAZO,
                    httponly=True, samesite="Lax", secure=cfg.segura)
    return resp


def localizar(app, campo, valor):
    for p in app[PEDIDOS].values():
        if (p.ativo() and p.estado == "aguardando" and valor and valor.isascii()
                and hmac.compare_digest(getattr(p, campo), valor)):
            autorizar(app[CFG], p.servidor, p.usuario)
            return p
    raise web.HTTPGone(text="Este pedido expirou ou já foi usado. Confira suas mensagens no Discord.")


async def iniciar(request):
    app = request.app
    p = localizar(app, "chave", request.match_info["chave"])
    if request.method == "HEAD":
        return web.Response()
    # Pré-visualizações do Discord não devem invalidar uma autorização em andamento.
    if p.etapa != "discord":
        raise web.HTTPConflict(text="Prossiga na janela que abriu o Google.")
    p.cookie = secrets.token_urlsafe(32)
    return proxima(app, p, "discord")


async def retorno(request, provedor, state):
    app, cfg = request.app, request.app[CFG]
    p = localizar(app, "estado_oauth", state)
    cookie = request.cookies.get(nome_cookie(cfg, p), "")
    if (not cookie or not cookie.isascii() or not hmac.compare_digest(cookie, p.cookie)
            or provedor != ("discord" if p.etapa == "discord" else "google")):
        raise web.HTTPForbidden(text="Continue no navegador em que abriu o link privado.")
    verificador = p.verificador
    p.estado_oauth = p.verificador = ""
    etapa, p.etapa = p.etapa, "retorno"
    try:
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
            raise AcessoNegado("Google divergente.")
        p.conta = conta
        await pr.versao_arquivo(token.acesso, p.arquivo)
        try:
            await pr.versao_arquivo(token.acesso, MODELO)
        except ErroProvedor as erro:
            if etapa != "fonte" or erro.codigo not in ("acesso", "arquivo"):
                raise
            return proxima(app, p, "modelo")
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
    except Exception as exc:
        log.warning("Autorização avulsa interrompida (%s)", type(exc).__name__)
        p.finalizar("erro", "Autorização não concluída. Use o mesmo Discord e a conta Google dona da ficha em todas as etapas.")
    resp = web.Response(text=p.aviso or "Autorização concluída. Pode fechar esta página. O resultado chegará no privado do Discord.")
    resp.del_cookie(nome_cookie(cfg, p), path="/")
    return resp


def instalar(app):
    app[PEDIDOS] = {}
    app.router.add_get("/atualizar/{chave}", iniciar)

    async def limpar(app):
        log.info("GC:atualizar pronto em %d servidor(es) com migração habilitada.",
                 len(app[CFG].migracao_servidores))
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
