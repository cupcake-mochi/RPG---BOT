"""Carteira web: sessão identificada, projeções mínimas e ações fechadas."""
import asyncio
from contextlib import suppress
from pathlib import Path
import re
import secrets
from urllib.parse import urlencode

from aiohttp import web
from .segredos import AcessoNegado, ErroCarteira
from .sessoes import SessaoEncerrada, nome_cookie

STATIC=Path(__file__).with_name('static')
PID=re.compile(r'[a-f0-9]{32}\Z')
GID=re.compile(r'[1-9][0-9]{0,21}\Z')


def contexto(request):
    from .web import CFG
    gid=request.match_info['servidor']
    pid=request.match_info.get('personagem')
    # Aqui só o formato. Participação, cargos e dono são conferidos no Discord para este servidor, em identidade().
    if not GID.fullmatch(gid) or (pid is not None and not PID.fullmatch(pid)):
        raise web.HTTPNotFound(text='{"erro":"acesso"}',content_type='application/json')
    return gid,pid


def sid(request):
    from .web import CFG
    return request.cookies.get(nome_cookie(request.app[CFG].segura),'')


async def banco(request,metodo,*a,**kw):
    from .web import DADOS
    return await request.app[DADOS].chamar('sessoes.'+metodo,*a,**kw)


def cookie(out,request,valor):
    from .web import CFG
    out.set_cookie(nome_cookie(request.app[CFG].segura),valor,path='/',max_age=28800,
                   secure=request.app[CFG].segura,httponly=True,samesite='Lax')


async def identidade(request,*,mutacao=False):
    from .web import PROVEDORES,csrf
    gid,_=contexto(request)
    uid=await banco(request,'identidade',sid(request),csrf(request) if mutacao else None)
    try:m=await request.app[PROVEDORES].membro(gid,uid)
    except AcessoNegado:
        await banco(request,'invalidar',sid(request));raise SessaoEncerrada('A participação mudou.') from None
    return m


async def finalizar(request,m,data):
    from .web import PROVEDORES,resposta_json
    # A saída só é emitida se logout/expiração/saída não ocorreram na espera.
    try:await request.app[PROVEDORES].membro(m.servidor,m.usuario)
    except AcessoNegado:
        await banco(request,'invalidar',sid(request));raise SessaoEncerrada('A participação mudou.') from None
    s=await banco(request,'conferir',sid(request),m.usuario,tocar=True)
    out=resposta_json(data);out.headers['X-Carteira-Expira-Em']=str(s['expira_em'])
    return out


async def pagina(request,arquivo='carteira.html'):
    if 'servidor' not in request.match_info:
        return web.Response(text=(STATIC/arquivo).read_text(encoding='utf-8'),content_type='text/html')
    contexto(request)
    novo=secrets.token_urlsafe(32)
    trocar=await banco(request,'abrir',sid(request),novo)
    out=web.Response(text=(STATIC/arquivo).read_text(encoding='utf-8'),content_type='text/html')
    if trocar:cookie(out,request,novo)
    return out


async def pagina_preencher(request):
    return await pagina(request,'preencher.html')


async def estado(request):
    from .web import CFG,DADOS,DEMO,resposta_json
    contexto(request);s=await banco(request,'estado',sid(request))
    s['demonstracao']=request.app[DEMO];s['idioma']='pt-BR'
    if not s['autenticado']:return resposta_json(s)
    m=await identidade(request)
    s['nome']=m.nome
    s['preencher']=request.app[CFG].pode_preencher(m.usuario)
    s['migrar']=request.app[CFG].pode_atualizar(m.usuario, m.servidor)
    s['idioma']=await request.app[DADOS].chamar('cadastro.idioma_carteira',m)
    s['modelos']=await request.app[DADOS].chamar('cadastro.modelos',m)
    return await finalizar(request,m,s)


async def entrar(request):
    from .web import PROVEDORES,corpo,csrf,resposta_json
    gid,_=contexto(request);d=await corpo(request)
    if set(d)-{'personagem','idioma','preencher'} or d.get('preencher',False) not in (True,False) or d.get('idioma','pt-BR') not in ('pt-BR','en'):raise ErroCarteira('Campos inesperados.')
    pid=d.get('personagem')
    if pid is not None and (not isinstance(pid,str) or not PID.fullmatch(pid)):raise ErroCarteira('Personagem inválido.')
    destino='preencher' if pid and d.get('preencher') is True else None
    o=await banco(request,'login',sid(request),csrf(request),gid,pid,idioma=d.get('idioma'),destino=destino)
    return resposta_json({'url':request.app[PROVEDORES].autorizar('discord',o['estado'],o['verificador'])})


async def retorno(request,state):
    from .web import PROVEDORES,CFG
    destino='/carteira';consumido=False
    try:
        o=await banco(request,'consumir',sid(request),state);consumido=True
        destino='/carteira/'+o['servidor']+('/'+o['personagem'] if o['personagem'] else '')
        if o.get('destino')=='preencher' and o['personagem']:destino+='/preencher'
        if o.get('idioma'):destino+='?'+urlencode({'idioma':o['idioma']})
        if 'error' in request.query or not request.query.get('code'):raise AcessoNegado('Login cancelado.')
        retorno=request.app[CFG].origem+request.path+'?'+urlencode(list(request.query.items()))
        token=await request.app[PROVEDORES].trocar_codigo('discord',estado=state,verificador=o['verificador'],retorno=retorno)
        user=await request.app[PROVEDORES].usuario_discord(token['access_token'])
        await request.app[PROVEDORES].membro(o['servidor'],user)
        novo=secrets.token_urlsafe(32)
        await banco(request,'finalizar',sid(request),state,novo,user)
        out=web.HTTPFound(destino);cookie(out,request,novo);return out
    except ErroCarteira:
        # Um state de outra pessoa não pode causar logout da sessão atual.
        if consumido:await banco(request,'invalidar',sid(request))
        return web.HTTPFound(destino+('&' if '?' in destino else '?')+'erro=conexao')


async def sair(request):
    from .web import CFG,corpo,csrf,resposta_json
    d=await corpo(request)
    if d:raise ErroCarteira('Campos inesperados.')
    await banco(request,'sair',sid(request),csrf(request))
    out=resposta_json({'ok':True});out.del_cookie(nome_cookie(request.app[CFG].segura),path='/')
    return out


async def galeria(request):
    from .web import GALERIA
    if set(request.query)-{'dono','depois'}:raise ErroCarteira('Campos inesperados.')
    m=await identidade(request)
    d=await request.app[GALERIA].listar(m.servidor,m.usuario,**dict(request.query))
    return await finalizar(request,m,d)


async def cartao(request):
    from .web import GALERIA
    m=await identidade(request);_,pid=contexto(request)
    return await finalizar(request,m,await request.app[GALERIA].cartao_salvo(m.servidor,m.usuario,pid))


def apresentar(bundle,idioma,pagina,analisar):
    # O mesmo apresentador usado no Discord; não reimplementa as contas.
    from .discord_ui import paginas_privadas
    ps=paginas_privadas(bundle,idioma,analisar)
    if type(pagina) is not int or not 0<=pagina<len(ps):raise ErroCarteira('Página inválida.')
    p=ps[pagina]
    return {'pagina':pagina,'total':len(ps),'titulo':p.title,'descricao':p.description or '',
            'campos':[{'nome':f.name,'valor':f.value} for f in p.fields],
            'rodape':(p.footer.text or '').replace(' · controles por 10 min','').replace(' · controls for 10 min',''),'cor':p.colour.value if p.colour else 0,
            'arquivo':'https://docs.google.com/spreadsheets/d/'+bundle['arquivo']+'/edit',
            'lido_em':bundle['leitura']['lido_em']}


async def acao(request):
    from .web import GALERIA,corpo
    from closure_bot.ficha_leitor import FichaIlegivel
    m=await identidade(request,mutacao=True);_,pid=contexto(request);d=await corpo(request)
    if set(d)-{'pagina','idioma'} or d.get('idioma','pt-BR') not in ('pt-BR','en'):
        raise ErroCarteira('Campos inesperados.')
    g=request.app[GALERIA];a=request.match_info['acao']
    try:
        if a=='atualizar':
            if d:raise ErroCarteira('Campos inesperados.')
            c=await g.cartao_salvo(m.servidor,m.usuario,pid)
            if not c['capacidades']['ver_detalhes']:raise AcessoNegado('Somente cartão básico.')
            return await finalizar(request,m,await g.cartao(m.servidor,m.usuario,pid))
        if a not in ('detalhes','analisar','analise'):raise web.HTTPNotFound()
        if a!='analise' and d.get('pagina',0)!=0:raise ErroCarteira('Comece pela primeira página.')
        b=await g.analise_salva(m.servidor,m.usuario,pid) if a=='analise' else await g.detalhes(m.servidor,m.usuario,pid,analisar=a=='analisar')
        await banco(request,'conferir',sid(request),m.usuario)
        data=await asyncio.to_thread(apresentar,b,d.get('idioma','pt-BR'),d.get('pagina',0),a!='detalhes')
        # Conversão pode levar tempo; revalidar a análise antes de devolver.
        if a!='detalhes':
            atual=await g.analise_salva(m.servidor,m.usuario,pid)
            if atual['analise']!=b['analise']:raise ErroCarteira('A análise mudou. Abra novamente.')
        else:
            membro=await g.membro(m.servidor,m.usuario);await g._dono(membro,pid)
            atual=await g.banco('detalhes',membro,pid)
            if not atual['leitura'] or atual['leitura']['id']!=b['leitura']['id']:raise ErroCarteira('A leitura mudou.')
        return await finalizar(request,m,data)
    except FichaIlegivel:
        from .web import resposta_json
        return resposta_json({'erro':'leitura'},422)


async def preencher(request):
    """Um passo do preenchimento. Só o dono, e só quem está liberado em CARTEIRA_PREENCHER."""
    from .web import CFG,PREENCHER,corpo,resposta_json
    from .criacao_plano import JaPreenchido,Recusa
    from .preencher import Mudou
    m=await identidade(request,mutacao=True);_,pid=contexto(request)
    if not request.app[CFG].pode_preencher(m.usuario):raise AcessoNegado('Preenchimento não liberado.')
    d=await corpo(request,192*1024);passo=request.match_info['passo'];p=request.app[PREENCHER]
    if passo=='ler':
        if d:raise ErroCarteira('Campos inesperados.')
        return await finalizar(request,m,await p.estado(m.servidor,m.usuario,pid))
    if set(d)!={'dados','base','confirmados'} or type(d['confirmados']) is not list:raise ErroCarteira('Campos inesperados.')
    try:
        return await finalizar(request,m,await p.salvar(m.servidor,m.usuario,pid,passo,**d))
    except JaPreenchido as e:
        return resposta_json({'erro':'preenchido','campos':list(e.campos)},409)
    except Recusa as e:
        return resposta_json({'erro':'recusa','motivos':list(e.motivos)},422)
    except Mudou as e:
        return resposta_json({'erro':'mudou','estado':e.estado},409)


async def retorno_modelo(request, state):
    from .web import CFG, CONSULTAS, PROVEDORES
    from .modelos import ID_CICLO_2026
    d = await banco(request, "consumir_modelo", sid(request), state)
    cfg, p = request.app[CFG], request.app[PROVEDORES]
    gid, pid, uid = d["servidor"], d["personagem"], d["usuario"]
    if not cfg.pode_atualizar(uid, gid):
        raise AcessoNegado("Atualização indisponível.")
    destino = cfg.origem + f"/carteira/{gid}/{pid}"
    if "error" in request.query or not request.query.get("code"):
        return web.HTTPFound(destino)
    callback = cfg.origem + request.path + "?" + urlencode(list(request.query.items()))
    token = await p.trocar_codigo("google", estado=state, verificador=d["verificador"], retorno=callback)
    conta = await p.conta_google(token["access_token"])
    m = await p.membro(gid, uid)
    svc = request.app[CONSULTAS]
    fonte = await svc._banco("contexto_preencher", m, pid)
    cred = await svc._banco("_credencial", m, fonte)
    await banco(request, "conferir", sid(request), uid)
    if fonte.revisao != d["revisao"] or cred.conta != conta:
        return web.HTTPFound(destino + "?erro=conta")
    await p.versao_arquivo(token["access_token"], ID_CICLO_2026)
    return web.HTTPFound(destino + "?modelo=ok")


MIGRACOES = web.AppKey("migracoes", dict)


async def acompanhar(jobs, chave, consulta, iniciar, espera=8):
    """Uma transferência por processo. Cada consulta revalida membro e sessão."""
    from .segredos import Conflito
    job = jobs.get(chave)
    if consulta is not None and (job is None or job[0] != consulta):
        raise Conflito("Reabra a atualização.")
    if job is None:
        if any(not tarefa.done() for _, tarefa in jobs.values()):
            raise web.HTTPTooManyRequests(text='{"erro":"ocupado"}', content_type="application/json")
        job = (secrets.token_hex(16), asyncio.create_task(iniciar()))
        jobs[chave] = job

        def remover():
            if jobs.get(chave) is job:
                del jobs[chave]

        def terminou(tarefa):
            if not tarefa.cancelled():
                tarefa.exception()
            asyncio.get_running_loop().call_later(120, remover)
        job[1].add_done_callback(terminou)
    codigo, tarefa = job
    pronto, _ = await asyncio.wait([tarefa], timeout=espera)
    if not pronto:
        return dict(estado="andamento", consulta=codigo)
    if jobs.get(chave) is job:
        del jobs[chave]
    return tarefa.result()


async def migrar(request):
    from .web import CFG, CONSULTAS, PROVEDORES, corpo, csrf
    from .modelos import ID_CICLO_2026
    from .migracao import Incompativel
    from .migracao_servico import migrar as preparar
    m = await identidade(request, mutacao=True)
    _, pid = contexto(request)
    if not request.app[CFG].pode_atualizar(m.usuario, m.servidor):
        raise AcessoNegado("Atualização indisponível.")
    d = await corpo(request)
    if d == {"seletor": True}:
        oauth = await banco(request, "pedir_modelo", sid(request), csrf(request), m, pid)
        url = request.app[PROVEDORES].autorizar("google", **oauth, modelo=ID_CICLO_2026)
        return await finalizar(request, m, {"url": url})
    consulta = d.pop("consulta", None)
    if consulta is not None and (not isinstance(consulta, str) or not PID.fullmatch(consulta)):
        raise ErroCarteira("Consulta inválida.")
    if d and (set(d) != {"usar"} or not isinstance(d["usar"], str)
              or not re.fullmatch("[a-f0-9]{64}", d["usar"])):
        raise ErroCarteira("Confirmação inválida.")

    from .web import DADOS
    dados, sessao_id = request.app[DADOS], sid(request)
    async def sessao():
        await dados.chamar("sessoes.conferir", sessao_id, m.usuario)
    svc = request.app[CONSULTAS]
    await svc._banco("contexto_preencher", m, pid)
    chave = (m.servidor, m.usuario, sessao_id, pid, d.get("usar"))
    try:
        resultado = await acompanhar(request.app[MIGRACOES], chave, consulta,
                                     lambda: preparar(svc, m, pid, d.get("usar"), sessao=sessao))
    except Incompativel as erro:
        resultado = dict(estado="incompativel", lugar=erro.lugar)
    return await finalizar(request, m, resultado)


async def imagem(request):
    from .web import GALERIA
    m=await identidade(request);_,pid=contexto(request)
    b=await request.app[GALERIA].imagem(m.servidor,m.usuario,pid)
    await banco(request,'conferir',sid(request),m.usuario)
    return web.Response(body=b,content_type='image/webp')


def registrar(app):
    app[MIGRACOES] = {}
    app.router.add_get('/carteira',pagina)
    app.router.add_get('/carteira/{servidor}',pagina)
    app.router.add_get('/carteira/{servidor}/{personagem}',pagina)
    app.router.add_get('/api/carteira/{servidor}/sessao',estado)
    app.router.add_post('/api/carteira/{servidor}/entrar',entrar)
    app.router.add_post('/api/carteira/sair',sair)
    app.router.add_get('/api/carteira/{servidor}/galeria',galeria)
    app.router.add_get('/api/carteira/{servidor}/personagens/{personagem}',cartao)
    app.router.add_get('/api/carteira/{servidor}/personagens/{personagem}/imagem',imagem)
    app.router.add_get('/carteira/{servidor}/{personagem}/preencher',pagina_preencher)
    app.router.add_post('/api/carteira/{servidor}/personagens/{personagem}/preencher/{passo}',preencher)
    app.router.add_post('/api/carteira/{servidor}/personagens/{personagem}/migrar',migrar)
    app.router.add_post('/api/carteira/{servidor}/personagens/{personagem}/{acao}',acao)
