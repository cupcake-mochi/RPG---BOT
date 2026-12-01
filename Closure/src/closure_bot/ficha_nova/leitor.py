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
LIMITE_BYTES = 1_000_000  # cada aba lida tem de 8 a 20 KB
ERROS = ("#REF!", "#N/A", "#N/D", "#NAME?", "#NOME?", "#VALUE!", "#VALOR!", "#DIV/0!", "#NUM!", "#NÚM!", "#NULL!", "#ERROR!",
         "#ERRO!", "#SPILL!", "#CALC!")


@lru_cache(maxsize=1)
def mapa() -> dict:
    return json.loads((Path(__file__).parent / "mapa.json").read_text(encoding="utf-8"))


@dataclass
class Leitura:
    ficha: dict[str, Campo]
    recusados: dict[str, str] = field(default_factory=dict)   # bloco -> por que nada dele foi usado
    invalidos: dict[str, str] = field(default_factory=dict)   # chave -> valor fora do tipo
    erros_da_ficha: dict[str, str] = field(default_factory=dict)  # chave -> erro de fórmula (#REF! etc.), culpa da ficha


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
    """{"principal": linhas do CSV, "pessoal": ..., "missoes": ...} -> Leitura. Âncora fora do lugar derruba tudo."""
    m = mapa()
    fora = [f"{m['abas'][aba]['titulo']}!{celula} devia ser “{rotulo}”" + (f" e está “{achado}”" if achado else " e está vazia")
            for aba, marcas in m["ancoras"].items() for celula, rotulo in marcas.items()
            if (achado := _junto(_celula(abas.get(aba, []), celula))) != rotulo]
    if fora:
        if len(fora) == sum(len(x) for x in m["ancoras"].values()):
            raise FichaIlegivel("não reconheci essa planilha como a ficha nova do Ciclo Maldito")
        raise FichaIlegivel("a ficha está com linha, coluna ou rótulo fora do lugar (" + "; ".join(fora[:3]) + "). Não li nada, pra não "
                            "pegar a célula errada. Desfaça a mudança ou comece de uma cópia nova da oficial")
    r = Leitura({"formato.versao": Campo(VERSAO, "", "cabeçalho"), "ficha.sistema": Campo("Ciclo Maldito", "", "cabeçalho")})
    for c in m["campos"]:
        for celula, rotulo in c["provas"].items():
            if c["bloco"] not in r.recusados and _junto(_celula(abas[c["aba"]], celula)) != rotulo:
                r.recusados[c["bloco"]] = f"{m['abas'][c['aba']]['titulo']}!{celula} devia ser “{rotulo}”"
    for c in m["campos"]:
        if c["bloco"] in r.recusados:
            continue
        onde = f"{m['abas'][c['aba']]['titulo']}!{c['celula']}"
        bruto = _celula(abas[c["aba"]], c["celula"])
        if bruto.upper() in ERROS:
            r.erros_da_ficha[c["chave"]] = f"{onde}: {bruto}"
            continue
        try:
            r.ficha[c["chave"]] = Campo(converter(bruto, c["tipo"]), onde, c["parte"])
        except ValueError as erro:
            r.invalidos[c["chave"]] = f"{onde}: {erro} ({bruto[:40]})"
    _derivar(r)
    return r


def _derivar(r: Leitura) -> None:
    """Contagem dos marcos (a ficha antiga exportava o total) e provas cruzadas entre abas."""
    def v(chave):
        return r.ficha[chave].valor if chave in r.ficha else None
    for a, b in (("nivel", "xp.nivel"), ("xp", "xp.total")):
        if a in r.ficha and b in r.ficha and v(a) != v(b):
            raise FichaIlegivel(f"a Ficha Principal e Missões e XP não batem em {a} ({v(a)} e {v(b)}): a planilha pode estar "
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
