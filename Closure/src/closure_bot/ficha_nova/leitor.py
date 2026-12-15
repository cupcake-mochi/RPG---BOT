"""Leitor da ficha nova: CSV por aba (export?format=csv&gid=), rótulo conferido, tipo conferido. Só lê.

O gviz não serve aqui: ele adivinha tipo por coluna e troca valor de lugar (30/11/2026: CB23 voltou com o Bloqueio).
A capa e os cabeçalhos mostram a Kasumi Miwa de exemplo enquanto a ficha está vazia; nenhuma célula delas está no mapa.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..ficha_leitor import Campo, FichaIlegivel, id_da_planilha

VERSAO = "ficha-2026"
URL = "https://docs.google.com/spreadsheets/d/{id}/export?format=csv&gid={gid}"
LIMITE_BYTES = 3_000_000  # a oficial limpa tem 8 a 23 KB por aba e 123 KB nas invocações (4 de 16 criadas)
ERROS = ("#REF!", "#N/A", "#N/D", "#NAME?", "#NOME?", "#VALUE!", "#VALOR!", "#DIV/0!", "#NUM!", "#NÚM!", "#NULL!", "#ERROR!",
         "#ERRO!", "#SPILL!", "#CALC!")


@lru_cache(maxsize=1)
def mapa() -> dict:
    """O mapa.json com os moldes abertos: "campos" traz todos, um por célula; "blocos" as provas de cada um, sem repetir."""
    m = json.loads((Path(__file__).parent / "mapa.json").read_text(encoding="utf-8"))
    opcionais = {}
    for molde in m["moldes"]:
        for copia in molde["copias"]:
            dl, dc = copia["dl"], copia["dc"]
            provas = {**{_anda(c, dl, dc): t.replace("{n}", copia["n"]) for c, t in molde["provas"].items()}, **copia.get("provas", {})}
            novos = [dict(chave=".".join(x for x in (copia["prefixo"], sufixo) if x), aba=molde["aba"], bloco=copia["bloco"],
                          celula=_anda(celula, dl, dc), provas=provas, tipo=tipo, parte=parte) for sufixo, celula, tipo, parte in molde["campos"]]
            m["campos"] += novos
            if copia.get("opcional"):
                opcionais[copia["bloco"]] = (molde["aba"], [*provas, *(c["celula"] for c in novos)])
    blocos: dict[str, dict[tuple[str, str], str]] = {}
    for c in m["campos"]:
        blocos.setdefault(c["bloco"], {}).update({(c["aba"], celula): t for celula, t in c["provas"].items()})
    return {**m, "blocos": blocos, "opcionais": opcionais}


def _anda(celula: str, dl: int, dc: int) -> str:
    l, c = posicao(celula)
    n, letras = c + dc + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        letras = chr(65 + r) + letras
    return f"{letras}{l + dl + 1}"


def _vale(achado: str, rotulo: str) -> bool:
    """Rótulo com * no fim vale pelo começo (a ficha completa o texto com nome ou aviso)."""
    if rotulo in ("Escolha da trilha 1", "Escolha da trilha 2", "Escolha da trilha 3"):
        nivel = 8 * int(rotulo[-1])
        return achado in (rotulo, f"{rotulo} · ⚠ chega no nível {nivel} dela",
                          f"{rotulo} · ⚠ só na invocação principal")
    return achado.startswith(rotulo[:-1]) if rotulo.endswith("*") else achado == rotulo


@dataclass
class Leitura:
    ficha: dict[str, Campo]
    recusados: dict[str, str] = field(default_factory=dict)   # bloco -> por que nada dele foi usado
    invalidos: dict[str, str] = field(default_factory=dict)   # chave -> valor fora do tipo
    erros_da_ficha: dict[str, str] = field(default_factory=dict)  # chave -> erro de fórmula (#REF! etc.), culpa da ficha
    nao_criados: set[str] = field(default_factory=set)        # blocos que a ficha ainda não criou (invocações 05 a 16)


SEM_ENERGIA = "Restrição Celestial · Sem Energia"
CORPORAL = "Restrição Celestial · Restrição corporal"
ACEITAM_SEM_TECNICA = {"Latente", "Receptáculo", "Descendente", "Encarnado", "Híbrido"}
BASES = ACEITAM_SEM_TECNICA | {"Corpo Amaldiçoado", SEM_ENERGIA, CORPORAL}


@dataclass(frozen=True)
class Origem:
    base: str
    sem_energia: bool


def origem_efetiva(ficha: dict[str, Campo]) -> Origem:
    """Espelha a base e a rota de um cadastro sem substituir o nome que o mestre precisa conferir."""
    def v(chave):
        return ficha[chave].valor if chave in ficha else ""

    nome = v("origem")
    if (curto := nome.removesuffix(" · Sem Técnica")) in ACEITAM_SEM_TECNICA:
        nome = curto
    if not nome or nome in BASES:
        return Origem(nome, nome == SEM_ENERGIA)
    for i in range(1, 26):
        p = f"cadastro.{i}."
        if (v(p + "tipo") != "Origem" or v(p + "nome") != nome
                or p + "situacao" not in ficha or v(p + "situacao")):
            continue
        # Os campos de um cadastro mudam de significado conforme o tipo escolhido.
        base = v(p + "campo.6") if v(p + "rotulo.6") == "Base do livro" else ""
        rota = v(p + "campo.5") if v(p + "rotulo.5") == "Rota" else ""
        return Origem(base if base in BASES else "", rota == "Técnica Marcial sem energia")
    return Origem("", False)


@lru_cache(maxsize=None)
def posicao(celula: str) -> tuple[int, int]:
    letras, linha = re.fullmatch(r"([A-Z]+)(\d+)", celula).groups()
    coluna = 0
    for letra in letras:
        coluna = coluna * 26 + ord(letra) - 64
    return int(linha) - 1, coluna - 1


def _celula(linhas: list[list[str]], celula: str) -> str:
    l, c = posicao(celula)
    return linhas[l][c].strip() if l < len(linhas) and c < len(linhas[l]) else ""


def _junto(texto: str) -> str:
    return " ".join(texto.split())


def converter(texto: str, tipo: str):
    """Valor no tipo do campo. "" é vazio e sempre vale, menos na caixa. ValueError se não for do tipo."""
    texto = texto.strip()
    if tipo == "texto":
        return texto
    if tipo == "caixa":
        if texto.upper() in ("TRUE", "VERDADEIRO"):
            return 1
        if texto.upper() in ("FALSE", "FALSO"):
            return 0
        raise ValueError("não é caixa de marcar")
    if texto == "":
        return ""
    plano = texto.replace("−", "-").replace("–", "-")
    if tipo == "inteiro":
        if re.fullmatch(r"[+-]?\d+", plano):
            return int(plano)
        raise ValueError("não é número inteiro")
    if tipo == "numero":
        if re.fullmatch(r"[+-]?\d+(?:[,.]\d+)?", plano):
            n = float(plano.replace(",", "."))
            return int(n) if n.is_integer() else n
        raise ValueError("não é número")
    if tipo == "porcento":  # "25,00%" -> 0.25; a campanha também pode escrever 0,25
        m = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*(%?)", plano)
        if m:
            return float(m[1].replace(",", ".")) / (100 if m[2] else 1)
        raise ValueError("não é porcentagem")
    if tipo == "rolagem":  # "d20", "d20 + 1", "d20 − 1", "2d10 + 0", "+1" ou "3": fica o texto, conferido
        if re.fullmatch(r"(?:\d*d\d+)(?:\s*[+-]\s*\d+)?|[+-]?\d+", plano):
            return plano if "d" in plano else int(plano)
        raise ValueError("não é rolagem nem bônus")
    if tipo == "metros":
        m = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*m(?:etros?)?", plano)
        if m:
            n = float(m[1].replace(",", "."))
            return int(n) if n.is_integer() else n
        raise ValueError("não é distância em metros")
    if tipo == "dinheiro":
        m = re.fullmatch(r"(-?)\s*¥?\s*(-?)(\d{1,3}(?:\.\d{3})+|\d+)", plano)
        if m:
            return int(m[3].replace(".", "")) * (-1 if m[1] or m[2] else 1)
        raise ValueError("não é valor em ienes")
    raise ValueError(f"tipo desconhecido: {tipo}")


def de_abas(abas: dict[str, list[list[str]]]) -> Leitura:
    """{"principal": linhas do CSV, "pessoal": ..., e assim por diante} -> Leitura. Âncora fora do lugar derruba tudo."""
    m = mapa()
    fora = [f"{m['abas'][aba]['titulo']}!{celula} devia ser “{rotulo}”" + (f" e está “{achado}”" if achado else " e está vazia")
            for aba, marcas in m["ancoras"].items() for celula, rotulo in marcas.items()
            if not _vale(achado := _junto(_celula(abas.get(aba, []), celula)), rotulo)]
    if fora:
        if len(fora) == sum(len(x) for x in m["ancoras"].values()):
            raise FichaIlegivel("não reconheci essa planilha como a ficha nova do Ciclo Maldito")
        raise FichaIlegivel("a ficha está com linha, coluna ou rótulo fora do lugar (" + "; ".join(fora[:3]) + "). Não li nada, pra não "
                            "pegar a célula errada. Desfaça a mudança ou comece de uma cópia nova da oficial")
    r = Leitura({"formato.versao": Campo(VERSAO, "", "cabeçalho"), "ficha.sistema": Campo("Ciclo Maldito", "", "cabeçalho")})
    for bloco, (aba, celulas) in m["opcionais"].items():
        if not any(_celula(abas[aba], celula) for celula in celulas):
            r.nao_criados.add(bloco)
    for bloco, provas in m["blocos"].items():
        if bloco in r.nao_criados:
            continue
        for (aba, celula), rotulo in provas.items():
            if not _vale(_junto(_celula(abas[aba], celula)), rotulo):
                r.recusados[bloco] = f"{m['abas'][aba]['titulo']}!{celula} devia ser “{rotulo.rstrip('*')}”"
                break
    travessao = None
    for c in m["campos"]:
        if c["bloco"] in r.recusados or c["bloco"] in r.nao_criados:
            continue
        onde = f"{m['abas'][c['aba']]['titulo']}!{c['celula']}"
        bruto = _celula(abas[c["aba"]], c["celula"])
        if bruto == "—" and c["chave"] == "pericia.sentir_energia.bonus":
            # A rota de um cadastro só é conhecida após a leitura de Configurações.
            travessao = (c["chave"], onde, c["parte"])
            continue
        if bruto.upper() in ERROS:
            r.erros_da_ficha[c["chave"]] = f"{onde}: {bruto}"
            continue
        try:
            r.ficha[c["chave"]] = Campo(converter(bruto, c["tipo"]), onde, c["parte"])
        except ValueError as erro:
            r.invalidos[c["chave"]] = f"{onde}: {erro} ({bruto[:40]})"
    if travessao:
        chave, onde, parte = travessao
        if origem_efetiva(r.ficha).sem_energia:
            r.ficha[chave] = Campo("", onde, parte)
        else:
            r.invalidos[chave] = f"{onde}: não é rolagem nem bônus (—)"
    _derivar(r)
    return r


def _derivar(r: Leitura) -> None:
    """Contagem dos marcos (a ficha antiga exportava o total) e provas cruzadas entre abas."""
    def v(chave):
        return r.ficha[chave].valor if chave in r.ficha else None
    for a, b, aba in (("nivel", "xp.nivel", "Missões e XP"), ("xp", "xp.total", "Missões e XP"), ("nivel", "invocador.nivel", "Fichas de Invocações")):
        if a in r.ficha and b in r.ficha and v(a) != v(b):
            raise FichaIlegivel(f"a Ficha Principal e {aba} não batem em {a} ({v(a)} e {v(b)}): a planilha pode estar "
                                "recalculando. Espere uns segundos e mande de novo")
    nivel = v("nivel")
    if isinstance(nivel, int) and "marcos" not in r.recusados:
        escolhas = [c.valor for k, c in r.ficha.items() if re.fullmatch(r"marco_nivel\.\d+\.escolha", k) and int(k.split(".")[1]) <= nivel]
        for chave, nome in (("refino", "Refino"), ("corpo", "Corpo"), ("leque", "Leque")):
            r.ficha["marco." + chave] = Campo(escolhas.count(nome), "Ficha Principal!BL59:BL65", "entrada")
        r.ficha["marcos.escolhidos"] = Campo(sum(1 for e in escolhas if e), "Ficha Principal!BL59:BL65", "entrada")


def linhas_csv(texto: str) -> list[list[str]]:
    if texto.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        raise FichaIlegivel("a planilha não está aberta pra leitura pelo link")
    try:
        return list(csv.reader(io.StringIO(texto), strict=True))
    except csv.Error as erro:
        raise FichaIlegivel("o Google devolveu uma aba fora do formato") from erro


async def _baixar(sessao, pid: str, gid: int) -> str | None:
    """O CSV da aba; None se a planilha não tem esse gid (o Google responde 400)."""
    async with sessao.get(URL.format(id=pid, gid=gid)) as resposta:
        if resposta.status == 400:
            return None
        if resposta.status != 200:
            raise FichaIlegivel("a planilha não está aberta pra leitura pelo link"
                                if resposta.status in (401, 403, 404) else f"o Google respondeu {resposta.status}")
        corpo = b""
        async for pedaco in resposta.content.iter_chunked(65536):
            corpo += pedaco
            if len(corpo) > LIMITE_BYTES:
                raise FichaIlegivel("a aba da ficha é grande demais")
    return corpo.decode("utf-8", errors="replace")


async def de_link_novo(link: str, *, sessao=None, espera: float = 60) -> Leitura | None:
    """Lê a ficha nova pelo link aberto. None quando a planilha não é a ficha nova (aí vale o leitor antigo)."""
    import aiohttp

    pid = id_da_planilha(link)
    propria = sessao is None
    sessao = sessao or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=espera))
    abas = mapa()["abas"]
    try:
        textos = await asyncio.gather(*(_baixar(sessao, pid, a["gid"]) for a in abas.values()))
    except (aiohttp.ClientError, asyncio.TimeoutError) as erro:
        raise FichaIlegivel("não deu pra baixar a planilha agora") from erro
    finally:
        if propria:
            await sessao.close()
    if all(t is None for t in textos):
        return None
    faltam = [a["titulo"] for a, t in zip(abas.values(), textos) if t is None]
    if faltam:
        raise FichaIlegivel("a ficha está sem a aba " + ", ".join(faltam) + ": comece de uma cópia nova da oficial")
    return de_abas({nome: linhas_csv(t) for nome, t in zip(abas, textos)})
