"""Retrato da Ficha Principal. Sem foto ou com origem ambígua, deixa a moldura livre."""
from __future__ import annotations

import asyncio
import io
import posixpath
import re
import zipfile
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

_MAX_IMAGEM = 8 * 1024 * 1024
_MAX_XLSX = 25 * 1024 * 1024  # O arquivo gerado pelo Google inclui a galeria.
_MAX_PIXELS = 8_000_000
_PRINCIPAL = 811202
_PASTA = "xl/workbook.xml"


def _limpar(dados: bytes) -> bytes | None:
    if not dados or len(dados) > _MAX_IMAGEM:
        return None
    with Image.open(io.BytesIO(dados), formats=("JPEG", "PNG", "WEBP", "GIF")) as im:
        if im.width * im.height > _MAX_PIXELS or getattr(im, "n_frames", 1) != 1:
            return None
        alfa = "A" in im.mode or "transparency" in im.info
        foto = ImageOps.exif_transpose(im).convert("RGBA" if alfa else "RGB")
        foto.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        foto.info.clear()
        saida = io.BytesIO()
        # O PDF já pode trazer JPEG. Evita recomprimir e embaçar os contornos.
        foto.save(saida, "PNG", compress_level=3)
        return saida.getvalue() if saida.tell() <= _MAX_IMAGEM else None


def _parte(z, nome, limite):
    # XlsxWriter grava a relação de richValueRel com uma barra inicial.
    nome, = [k for k in (nome, "/" + nome) if k in z.NameToInfo]
    if z.getinfo(nome).file_size > limite:
        raise ValueError("Parte excessiva")
    with z.open(nome) as f:
        dados = f.read(limite + 1)
    if len(dados) > limite:
        raise ValueError("Parte excessiva")
    return dados


def _xml(z, nome):
    dados = _parte(z, nome, 4 * 1024 * 1024)
    if b"<!DOCTYPE" in dados or b"\x00" in dados:
        raise ValueError("XML inesperado")
    return ET.fromstring(dados)


def _rid(no, campo="id"):
    valor, = [v for k, v in no.attrib.items() if k.endswith("}" + campo)]
    return valor


def _alvo(z, origem, tipo, rid=None):
    """Resolve apenas partes do próprio pacote OOXML. Nada sai do ZIP."""
    raiz, nome = posixpath.split(origem)
    rels = _xml(z, f"{raiz}/_rels/{nome}.rels")
    rel, = [r for r in rels if r.get("Type", "").endswith("/" + tipo)
            and (rid is None or r.get("Id") == rid)]
    alvo = rel.attrib["Target"]
    if rel.get("TargetMode", "Internal") != "Internal" or ":" in alvo or "\\" in alvo:
        raise ValueError("Relação externa")
    parte = posixpath.normpath(posixpath.join(raiz, alvo)).lstrip("/")
    if not parte.startswith("xl/"):
        raise ValueError("Fora da planilha")
    return parte


def _item(raiz, marca, indice, base=0):
    n = int(indice) - base
    if n < 0:
        raise ValueError("Índice negativo")
    return raiz.findall("{*}" + marca)[n]


def _imagem_de_celula(z, vm):
    # vm identifica um registro de metadados, não a posição em xl/media.
    meta = _xml(z, _alvo(z, _PASTA, "sheetMetadata"))
    bk = _item(meta.find("{*}valueMetadata"), "bk", vm, base=1)
    rc, = [r for r in bk.findall("{*}rc")
           if _item(meta.find("{*}metadataTypes"), "metadataType", r.get("t"), base=1).get("name") == "XLRICHVALUE"]
    futuro, = [f for f in meta.findall("{*}futureMetadata") if f.get("name") == "XLRICHVALUE"]
    rvb = _item(futuro, "bk", rc.get("v")).find(".//{*}rvb")
    valor = _item(_xml(z, _alvo(z, _PASTA, "rdRichValue")), "rv", rvb.get("i"))
    estrutura = _item(_xml(z, _alvo(z, _PASTA, "rdRichValueStructure")), "s", valor.get("s"))
    if estrutura.get("t") != "_localImage":
        raise ValueError("Valor que não é imagem")
    indice, = [i for i, k in enumerate(estrutura.findall("{*}k")) if k.get("n") == "_rvRel:LocalImageIdentifier"]
    origem = _alvo(z, _PASTA, "richValueRel")
    rel = _item(_xml(z, origem), "rel", _item(valor, "v", indice).text)
    return _alvo(z, origem, "image", _rid(rel))


def _figura(z, parte, pic):
    img = pic.find("{*}blipFill/{*}blip")
    return _alvo(z, parte, "image", _rid(img, "embed"))


def _candidatas(z):
    principal, = [s for s in _xml(z, _PASTA).findall("{*}sheets/{*}sheet")
                  if s.get("name") == "Ficha Principal"]
    arquivo = _alvo(z, _PASTA, "worksheet", _rid(principal))
    aba = _xml(z, arquivo)
    referencia=False
    for cel in aba.findall("{*}sheetData/{*}row/{*}c[@r='AJ9']"):
        if cel.get("vm"):
            yield _imagem_de_celula(z, cel.get("vm"))
        expr = cel.findtext("{*}f") or ""
        if re.fullmatch(r"=?'Dados da capa'![$]?R[$]?8",expr.strip(),re.I):
            referencia=True
        ref = re.fullmatch(r'=?(_xlfn\.)?DISPIMG\("([^"]+)"\s*[,;]\s*[01]\)', expr, re.I)
        if ref:
            parte = "xl/cellimages.xml"
            pic, = [p for p in _xml(z, parte).findall(".//{*}pic")
                    if p.find("{*}nvPicPr/{*}cNvPr").get("name") == ref[2]]
            yield _figura(z, parte, pic)
    if referencia:
        # Apenas a referência exata do modelo. Não procurar imagens nas outras guias.
        dados, = [s for s in _xml(z, _PASTA).findall("{*}sheets/{*}sheet")
                  if s.get("name") == "Dados da capa"]
        arquivo = _alvo(z, _PASTA, "worksheet", _rid(dados))
        aba = _xml(z,arquivo)
        for cel in aba.findall("{*}sheetData/{*}row/{*}c[@r='R8']"):
            if cel.get("vm"):
                yield _imagem_de_celula(z,cel.get("vm"))
    posicao = ("17","7") if referencia else ("35","8")
    for desenho in aba.findall("{*}drawing"):
        parte = _alvo(z, arquivo, "drawing", _rid(desenho))
        for ancora in _xml(z, parte):
            if (ancora.findtext("{*}from/{*}col"), ancora.findtext("{*}from/{*}row")) == posicao:
                for pic in ancora.findall("{*}pic"):
                    yield _figura(z, parte, pic)


def de_xlsx(conteudo: bytes) -> bytes | None:
    """Aceita imagem embutida em AJ9 ou ancorada nessa célula. Nunca segue URLs de fórmulas."""
    if not conteudo or len(conteudo) > _MAX_XLSX:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            if len(z.filelist) > 4096 or len(z.filelist) != len(z.NameToInfo):
                return None
            arquivo, = set(_candidatas(z))
            return _limpar(_parte(z, arquivo, _MAX_IMAGEM))
    except Exception:
        # Uma foto inválida não deve impedir o restante da ficha de sair.
        return None


def de_pdf_recorte(conteudo: bytes) -> bytes | None:
    """Somente o PDF de AJ9 produzido pelo Planilhas. Não varre anexos de jogadores."""
    if not conteudo or len(conteudo) > _MAX_IMAGEM or not conteudo.startswith(b"%PDF-"):
        return None
    try:
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(conteudo))
        if len(pdf.pages) != 1:
            return None
        pagina = pdf.pages[0]
        if pagina.extract_text().strip():
            return None
        recursos = pagina["/Resources"]["/XObject"].get_object()
        imagem, = [obj.get_object() for obj in recursos.values()]
        if imagem.get("/Subtype") != "/Image":
            return None
        w, h = int(imagem["/Width"]), int(imagem["/Height"])
        if min(w, h) < 1 or w * h > _MAX_PIXELS:
            return None
        if imagem.get("/Filter") == "/DCTDecode" and "/SMask" not in imagem:
            return _limpar(imagem.get_data())
        foto, = pagina.images
        return _limpar(foto.data)
    except Exception:
        return None


async def _recorte(sessao, pid):
    # Índices com início inclusivo e fim exclusivo. A origem é sempre AJ9 (coluna 36, linha 9).
    url = (f"https://docs.google.com/spreadsheets/d/{pid}/export?format=pdf&gid={_PRINCIPAL}"
           "&r1=8&c1=35&r2=9&c2=36&scale=4&gridlines=false&sheetnames=false"
           "&printtitle=false&pagenum=UNDEFINED&fzr=false&fzc=false")
    for _ in range(3):
        async with sessao.get(url, allow_redirects=False) as resposta:
            if resposta.status in (301, 302, 303, 307, 308):
                url = resposta.headers["Location"]
                destino = urlsplit(url)
                host = destino.hostname or ""
                if (destino.scheme != "https" or destino.username is not None
                        or destino.port not in (None, 443) or not host.endswith(".googleusercontent.com")):
                    return None
                continue
            if resposta.status != 200:
                return None
            dados = bytearray()
            async for parte in resposta.content.iter_chunked(65536):
                if len(dados) + len(parte) > _MAX_IMAGEM:
                    return None
                dados.extend(parte)
            return await asyncio.to_thread(de_pdf_recorte, bytes(dados))
    return None


async def de_link(sessao, pid: str) -> bytes | None:
    """Pede só a célula do retrato. Sem permissão, erro ou demora, retorna sem foto."""
    if not isinstance(pid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", pid):
        return None
    try:
        return await asyncio.wait_for(_recorte(sessao, pid), timeout=8)
    except Exception:
        return None
