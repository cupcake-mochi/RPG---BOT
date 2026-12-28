"""De onde sai a ficha em PDF: link da planilha nova, .xlsx baixado dela ou um PDF que o bot já fez.

O leitor da ficha nova (ficha_nova.leitor) é o mesmo do /ficha analisar: as mesmas abas, o mesmo mapa e as mesmas
âncoras conferidas. Aqui só entra o que ele não lê e o PDF precisa, num mapa à parte (decisão do Mizuki, 11/12/2026):
- Ficha Principal AS26 (nome do jogador), AS28 (cor da ficha) e BD3 (nome em kanji);
- a aba Ficha de Habilidades (gid 815131): Caminho e Trilha, com até cinco marcos do Caminho e quatro da Trilha.
O rótulo ao lado de cada célula extra é conferido, como no leitor: se a ficha mudou, o extra fica vazio.
"""
from __future__ import annotations

import asyncio
import datetime
import io
import logging
import re
import unicodedata

from ..ficha_leitor import FichaIlegivel, id_da_planilha
from ..ficha_nova import leitor

log = logging.getLogger(__name__)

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
    # Os selos de imagem desaparecem no CSV público. Só reconstruir o marco
    # para rótulos e níveis exatos, quando o nível da ficha confirma o da guia.
    n = _cel(p, "BP6")
    h_nivel = _cel(h, "C199")
    if not re.fullmatch(r"(?:[1-9]|[12][0-9]|30)", n) or (h_nivel and n != h_nivel):
        n = ""
    def selo(celula, rotulo, previsto):
        marca = _cel(h,celula)
        if not marca and n and re.fullmatch(rf"n[íi]vel\s+{previsto}",_cel(h,rotulo),re.I):
            return "◆" if int(n)>=previsto else "◇"
        return marca
    hab = {}
    for lado, (marca, nivel, nome) in HAB_COLUNAS.items():
        hab[lado] = []
        marcos = (2,7,15,23) if lado=="caminho" else (2,11,19,27)
        for linha, previsto in zip(HAB_LINHAS,marcos):
            sinal = selo(f"{marca}{linha}", f"{nivel}{linha}", previsto)
            if sinal not in ("◆", "◇"):  # não é o degrau que a gente conhece: não usa
                hab[lado].append({"alcancado": False, "nivel": "", "nome": "", "texto": ""})
                continue
            hab[lado].append({"alcancado": sinal == "◆", "nivel": _cel(h, f"{nivel}{linha}"),
                              "nome": _cel(h, f"{nome}{linha}"), "texto": _cel(h, f"{nivel}{linha + 1}")})
    # No painel atual, D149 é o quinto marco e L149 abre as escolhas da Trilha.
    # Edições sem esse marco continuam com quatro posições. As anotações não entram.
    sinal, nivel, nome = selo("C149","D149",30), _cel(h,"D149"), _cel(h,"E149")
    if (sinal in ("◆", "◇") and re.fullmatch(r"n[íi]vel\s+30", nivel, re.I)
            and nome.casefold() not in {"", "—", "-", "anotações", "escolhas da trilha",
                                        "habilidade do caminho", "habilidade da trilha"}):
        hab["caminho"].append({"alcancado": sinal == "◆", "nivel": nivel,
                               "nome": nome, "texto": _cel(h, "D150")})
    saida["habilidades"] = hab
    return saida


def _precos_liberacoes(aba):
    """Lê o texto livre do painel A3 sem confundir o preço com o gasto de PE."""
    def normalizar(s):
        sem_acentos = unicodedata.normalize("NFKD", s.casefold())
        return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in sem_acentos if not unicodedata.combining(c))))

    for n, titulo, coluna, linha in ((1, "AV55", "AU", 64), (2, "AV120", "AU", 140),
                                     (3, "BE120", "BD", 140)):
        secao = normalizar(_cel(aba, titulo))
        if not re.fullmatch(rf"liberacao maxima 0?{n}(?: nivel {10*n})?", secao):
            continue
        valor = _cel(aba, f"{coluna}{linha}")
        cabecalho = _cel(aba, f"{coluna}{linha-1}")
        def rotulo(s):
            return bool(re.fullmatch(r"custos? (?:e )?consequencias?", normalizar(s)))

        if not rotulo(cabecalho):
            # Algumas cópias receberam texto por cima do título de 02 ou 03.
            # Só recupere essa linha se as duas âncoras vizinhas ainda conferem.
            if (n == 1 or normalizar(_cel(aba, coluna+"137")) != "limites"
                    or normalizar(_cel(aba, coluna+"138")) != "avisos"):
                continue
            if not valor:
                termos = normalizar(cabecalho).split()
                if (len(termos) < 2 or not any(t.isalpha() for t in termos)
                        or normalizar(cabecalho) in {"preco da liberacao", "custo da liberacao",
                                                     "efeito e preco da liberacao", "sem dados"}):
                    continue
                valor = cabecalho
        if (valor and not rotulo(valor) and valor.upper() not in leitor.ERROS
                and valor.casefold() not in {"-", "—", "–", "true", "false", "verdadeiro", "falso"}
                and not valor.startswith(("=", "#REF!", "#ERROR!"))):
            yield f"liberacao.{n}.preco", valor


def _montar(grades) -> tuple[dict, dict]:
    r = leitor.de_abas(grades)
    dados, ext = {k: c.valor for k, c in r.ficha.items()}, extras(grades)
    if grades.get("a3_v2"):
        dados.update(_precos_liberacoes(grades["a3_v2"]))
    if not str(dados.get("nome") or "").strip():
        ext["kanji"] = ""  # ficha sem nome mostra o da Kasumi Miwa de exemplo na capa
    if "a3_v2" not in grades:
        # Em edições anteriores, o nome personalizado ficava ao lado do seletor.
        titulos={}
        for pref, linhas in (("talento",(89,97)), ("talento_gratis",(107,115,123))):
            for i in range(5 if pref=="talento" else 9):
                chave=f"{pref}.{i+1}.texto"
                entrada=str(dados.get(f"{pref}.{i+1}.nome") or "")
                if "próprio" not in entrada.casefold():
                    continue
                aba=grades.get("amaldicoada") or []
                linha=linhas[i//3]
                if _cel(aba,"BHN"[i%3]+str(linha))!=entrada:
                    continue
                titulo=_cel(aba,"DJP"[i%3]+str(linha))
                if titulo not in ("","-","—",entrada) and len(titulo)<=120:
                    titulos[chave]=titulo
        if titulos:
            ext["titulos_proprios"]=titulos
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
        if all(t is None for t in textos):
            raise FichaIlegivel("essa planilha não é a ficha nova do Ciclo Maldito. O PDF só sai da ficha nova")
        if any(t is None for t in textos):
            raise FichaIlegivel("a ficha está sem uma das abas que o PDF usa: comece de uma cópia nova da oficial")
        grades = {nome: leitor.linhas_csv(t) for nome, t in zip(abas, textos)}
        await leitor.completar(sessao, pid, grades)
        dados, ext = await asyncio.to_thread(_montar, grades)
        # O CSV não contém imagens. Só buscamos a foto para uma ficha já validada.
        if isinstance(sessao, aiohttp.ClientSession):
            try:
                from . import notas, notas_link, retrato

                async def _opcional(chamada):
                    try:
                        return await chamada
                    except Exception as exc:
                        log.debug("Complemento opcional indisponível (%s)", type(exc).__name__)
                        return None

                # Um único XLSX cobre notas e foto. Sem pedido de nota, só se
                # baixa o arquivo inteiro quando o recorte de AJ9 falha.
                com_notas = bool(notas.referencias(dados, grades))
                if com_notas:
                    foto, livro = await asyncio.gather(
                        _opcional(retrato.de_link(sessao, pid)),
                        _opcional(notas_link.de_link(sessao, pid)),
                    )
                else:
                    foto = await _opcional(retrato.de_link(sessao, pid))
                    livro = None if foto else await _opcional(notas_link.de_link(sessao, pid))
                if livro and com_notas:
                    anotacoes = await _opcional(asyncio.to_thread(notas.de_xlsx, livro, dados, grades))
                    if anotacoes:
                        ext["notas"] = anotacoes
                if livro and not foto:
                    foto = await _opcional(asyncio.to_thread(retrato.de_xlsx, livro))
                if isinstance(foto, bytes) and foto:
                    ext["retrato"] = foto
            except Exception as erro:
                log.debug("Retrato opcional da planilha indisponível (%s)", type(erro).__name__)
    except (aiohttp.ClientError, asyncio.TimeoutError) as erro:
        raise FichaIlegivel("não deu pra baixar a planilha agora") from erro
    finally:
        if propria:
            await sessao.close()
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
    grades = grades_do_xlsx(conteudo)
    dados, ext = _montar(grades)
    try:
        from . import notas
        textos = notas.de_xlsx(conteudo, dados, grades)
        if textos:
            ext["notas"] = textos
    except Exception as erro:
        log.debug("Notas opcionais do XLSX indisponíveis (%s)", type(erro).__name__)
    try:
        from . import retrato
        foto = retrato.de_xlsx(conteudo)
        if isinstance(foto, bytes) and foto:
            ext["retrato"] = foto
    except Exception as erro:
        log.debug("Retrato opcional do XLSX indisponível (%s)", type(erro).__name__)
    return dados, ext


def link_do_pdf(conteudo: bytes) -> str | None:
    """O link que o bot gravou no PDF quando o fez. None se o PDF não é dele ou não tem link."""
    from pypdf import PdfReader
    try:
        meta = PdfReader(io.BytesIO(conteudo)).metadata or {}
    except Exception as erro:
        raise FichaIlegivel("o anexo não abriu como PDF") from erro
    achou = MARCA_PDF.search(str(meta.get("/Keywords", "")))
    return achou.group(1) if achou else None
