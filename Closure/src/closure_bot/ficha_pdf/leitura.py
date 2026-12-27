"""De onde sai a ficha em PDF: link da planilha nova, .xlsx baixado dela ou um PDF que o bot já fez.

O leitor da ficha nova (ficha_nova.leitor) é o mesmo do /ficha analisar: as mesmas abas, o mesmo mapa e as mesmas
âncoras conferidas. Aqui só entra o que ele não lê e o PDF precisa, num mapa à parte (decisão do Mizuki, 11/12/2026):
- Ficha Principal AS26 (nome do jogador), AS28 (cor da ficha) e BD3 (nome em kanji);
- a aba Ficha de Habilidades (gid 815131): Caminho e Trilha, quatro degraus cada, com o texto embaixo.
O rótulo ao lado de cada célula extra é conferido, como no leitor: se a ficha mudou, o extra fica vazio.
"""
from __future__ import annotations

import asyncio
import datetime
import io
import re

from ..ficha_leitor import FichaIlegivel, id_da_planilha
from ..ficha_nova import leitor

GID_HABILIDADES = 815131
# célula -> (célula do rótulo, rótulo esperado)
EXTRAS = {"jogador": ("AS26", "AJ26", "Nome do jogador"), "paleta": ("AS28", "AJ28", "Cor da ficha")}
KANJI = "BD3"
HAB_LINHAS = (8, 68, 111, 127)
HAB_COLUNAS = {"caminho": ("C", "D", "E"), "trilha": ("K", "L", "M")}
ABAS_XLSX = {"principal": "Ficha Principal", "pessoal": "Ficha Pessoal", "missoes": "Missões e XP",
             "amaldicoada": "Ficha Amaldiçoada", "invocacoes": "Fichas de Invocações", "configuracoes": "Configurações",
             "habilidades": "Ficha de Habilidades"}
MARCA_PDF = re.compile(r"planilha=(https://docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]+)")


def _cel(grade, celula) -> str:
    l, c = leitor.posicao(celula)
    return grade[l][c].strip() if l < len(grade) and c < len(grade[l]) else ""


def extras(grades: dict[str, list[list[str]]]) -> dict:
    p, h = grades["principal"], grades.get("habilidades", [])
    saida = {}
    for chave, (celula, rotulo_em, rotulo) in EXTRAS.items():
        saida[chave] = _cel(p, celula) if _cel(p, rotulo_em) == rotulo else ""
    saida["kanji"] = _cel(p, KANJI)
    hab = {}
    for lado, (marca, nivel, nome) in HAB_COLUNAS.items():
        hab[lado] = []
        for linha in HAB_LINHAS:
            sinal = _cel(h, f"{marca}{linha}")
            if sinal not in ("◆", "◇"):  # não é o degrau que a gente conhece: não usa
                hab[lado].append({"alcancado": False, "nivel": "", "nome": "", "texto": ""})
                continue
            hab[lado].append({"alcancado": sinal == "◆", "nivel": _cel(h, f"{nivel}{linha}"),
                              "nome": _cel(h, f"{nome}{linha}"), "texto": _cel(h, f"{nivel}{linha + 1}")})
    saida["habilidades"] = hab
    return saida


def _montar(grades) -> tuple[dict, dict]:
    r = leitor.de_abas(grades)
    dados, ext = {k: c.valor for k, c in r.ficha.items()}, extras(grades)
    if not str(dados.get("nome") or "").strip():
        ext["kanji"] = ""  # ficha sem nome mostra o da Kasumi Miwa de exemplo na capa
    return dados, ext


async def de_link(link: str, *, sessao=None, espera: float = 60) -> tuple[dict, dict, str]:
    """(dados, extras, link limpo). FichaIlegivel com o motivo, como o leitor."""
    import aiohttp

    pid = id_da_planilha(link)
    propria = sessao is None
    sessao = sessao or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=espera))
    abas = {nome: a["gid"] for nome, a in leitor.mapa()["abas"].items()}
    abas["habilidades"] = GID_HABILIDADES
    try:
        textos = await asyncio.gather(*(leitor._baixar(sessao, pid, gid) for gid in abas.values()))
        if all(t is not None for t in textos):
            grades = {nome: leitor.linhas_csv(t) for nome, t in zip(abas, textos)}
            await leitor.completar(sessao, pid, grades)
    except (aiohttp.ClientError, asyncio.TimeoutError) as erro:
        raise FichaIlegivel("não deu pra baixar a planilha agora") from erro
    finally:
        if propria:
            await sessao.close()
    if all(t is None for t in textos):
        raise FichaIlegivel("essa planilha não é a ficha nova do Ciclo Maldito. O PDF só sai da ficha nova")
    faltam = [nome for nome, t in zip(abas, textos) if t is None]
    if faltam:
        raise FichaIlegivel("a ficha está sem uma das abas que o PDF usa: comece de uma cópia nova da oficial")
    dados, ext = await asyncio.to_thread(_montar, grades)
    return dados, ext, f"https://docs.google.com/spreadsheets/d/{pid}"


def _texto(v) -> str:
    """Célula do .xlsx no mesmo texto que o CSV do Google traria."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else str(v).replace(".", ",")
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.strftime("%d/%m/%Y")
    return str(v)


def grades_do_xlsx(conteudo: bytes) -> dict[str, list[list[str]]]:
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True, read_only=True)
    except Exception as erro:  # zip quebrado, outro formato
        raise FichaIlegivel("o anexo não abriu como planilha .xlsx") from erro
    try:
        renomeada = leitor.CALCULO_TECNICA in wb.sheetnames
        titulos = {**ABAS_XLSX, **leitor.titulos_leitura(renomeada)}
        if any(titulos[k] not in wb.sheetnames for k in ABAS_XLSX):
            raise FichaIlegivel("esse .xlsx não é a ficha nova do Ciclo Maldito. O PDF só sai da ficha nova")
        grades = {chave: [[_texto(v) for v in linha] for linha in wb[titulos[chave]].iter_rows(values_only=True)]
                  for chave in ABAS_XLSX}
        ids = leitor.manifesto(grades)
        if renomeada and ("a3_v2" not in ids or titulos["a3_v2"] not in wb.sheetnames
                          or leitor.GUIAS["a3_v2"][2] in wb.sheetnames):
            raise FichaIlegivel("confira a Ficha Amaldiçoada na cópia do Google e baixe o arquivo novamente")
        for chave in ids:
            titulo = titulos[chave]
            if titulo in wb.sheetnames:
                grades[chave] = [[_texto(v) for v in linha] for linha in wb[titulo].iter_rows(values_only=True)]
        return grades
    finally:
        wb.close()


def de_xlsx(conteudo: bytes) -> tuple[dict, dict]:
    return _montar(grades_do_xlsx(conteudo))


def link_do_pdf(conteudo: bytes) -> str | None:
    """O link que o bot gravou no PDF quando o fez. None se o PDF não é dele ou não tem link."""
    from pypdf import PdfReader
    try:
        meta = PdfReader(io.BytesIO(conteudo)).metadata or {}
    except Exception as erro:
        raise FichaIlegivel("o anexo não abriu como PDF") from erro
    achou = MARCA_PDF.search(str(meta.get("/Keywords", "")))
    return achou.group(1) if achou else None
