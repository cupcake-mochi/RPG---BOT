"""Repintor das duas interfaces. Lê a paleta e os intervalos do modelo conferido."""
from functools import lru_cache
import re

from . import migracao as mg
from . import paineis as pn


def _rgb(cor):
    if not re.fullmatch(r"#[a-fA-F0-9]{6}", cor):
        raise mg.Incompativel("Galeria de artes")
    return tuple(bytes.fromhex(cor[1:]))


def _dot(a, b):
    return sum(x*y for x,y in zip(a,b))


@lru_cache(maxsize=512)
def pesos(cor):
    # Mesma projeção usada pelo rpPesos_ do Apps Script original.
    p, t, a, x = map(_rgb, ("#F3F1E9", "#123638", "#954A40", cor))
    u, v, r = [tuple(v0-p0 for p0,v0 in zip(p,k)) for k in (t,a,x)]
    uu, uv, vv, ru, rv = _dot(u,u), _dot(u,v), _dot(v,v), _dot(r,u), _dot(r,v)
    det = uu*vv - uv*uv
    g = (rv*uu-ru*uv)/det
    if g < 0:
        return ru/uu, 0
    return (ru*vv-rv*uv)/det, g


def tom(cor, paleta):
    b, g = pesos(cor)
    mistura = [p + b*(t-p) + g*(a-p) for p,t,a in zip(*paleta)]
    if min(mistura) >= 248:
        return (255,255,255)
    return tuple(min(255, max(0, int(n+0.5))) for n in mistura)


def _texto(aba, linha, coluna):
    return (aba.valor(mg.endereco(linha, coluna)) or {}).get("stringValue", "")


def paleta(ficha):
    nome = _texto(ficha[mg.PRINCIPAL], 27, 44).strip()
    if not nome or nome == "Original da ficha":
        return None
    gal = ficha["Galeria de artes"]
    for coluna in range(10,gal.tamanho[1]):
        if _texto(gal, 1, coluna) == nome:
            return tuple(_rgb(_texto(gal, linha, coluna)) for linha in (2,3,4))
    raise mg.Incompativel("Ficha Principal!AS28")


def pedidos(ficha, nomes=None):
    """Somente as cores das novas guias. Sem alterar bordas, fontes ou validações."""
    tema = paleta(ficha)
    if not tema:
        return
    versao = (ficha[pn.MARCADOR[0]].valor(pn.MARCADOR[1]) or {}).get("stringValue")
    consulta = nomes is None and pn.INDICE in ficha and versao in pn.COM_CONSULTA
    nomes = set(pn.DESTINOS.values() if nomes is None else nomes)
    if consulta:
        nomes.add(mg.PRINCIPAL)
    mapa = ficha["_CORES"]
    v3 = (versao in pn.COM_NOMES_NOVOS
          and (ficha[pn.DESTINOS[pn.TEC]].gid, pn.TEC) in pn.IDENTIDADES)
    vistos = set()
    for i in range(1, mapa.tamanho[0]):
        nome = _texto(mapa,i,0)
        if v3 and nome == pn.TEC:
            nome = pn.DESTINOS[pn.TEC]
        if nome not in nomes:
            continue
        tipo, base, faixas = (_texto(mapa,i,j) for j in (1,2,3))
        if tipo not in {"f","l"}:
            raise mg.Incompativel("_CORES")
        aba = ficha[nome]
        vistos.add(nome)
        canais = tom(base, tema)
        if canais == _rgb(base):
            continue
        rgb = {canal: round(x/255,5) for canal,x in zip(("red","green","blue"), canais)}
        cor = {"rgbColor": rgb}
        if tipo == "f":
            campo, estilo = "backgroundColorStyle", {"backgroundColorStyle": cor}
        else:
            campo = "textFormat.foregroundColorStyle"
            estilo = {"textFormat": {"foregroundColorStyle": cor}}
        for a1 in faixas.split(","):
            extremos = a1.split(":")
            y,x = mg.posicao(extremos[0])
            yy,xx = mg.posicao(extremos[-1])
            if consulta and nome == mg.PRINCIPAL:
                # A:CH vem da origem, inclusive retoques de cor pessoais.
                if xx < pn.INICIO_CONSULTA:
                    continue
                x = max(x, pn.INICIO_CONSULTA)
            if not (0 <= y <= yy < aba.tamanho[0] and 0 <= x <= xx < aba.tamanho[1]):
                raise mg.Incompativel(f"_CORES!D{i+1}")
            yield {"repeatCell": {"range": mg.faixa(aba.gid,y,x,yy-y+1,xx-x+1),
                                  "fields": "userEnteredFormat."+campo,
                                  "cell": {"userEnteredFormat": estilo}}}
    if not nomes <= vistos:
        raise mg.Incompativel("_CORES")
