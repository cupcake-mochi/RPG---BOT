"""Exportação opcional para ler as notas ou recuperar o retrato ausente do CSV."""
from __future__ import annotations

import asyncio
import io
import re
import zipfile
from urllib.parse import urlsplit

_LIMITE = 25 * 1024 * 1024
_PRAZO = 22


def _planilha(dados: bytes) -> bytes | None:
    if not dados.startswith(b"PK\x03\x04"):
        return None
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        arquivos = z.infolist()
        if len(arquivos) > 4096 or len(arquivos) != len(z.NameToInfo):
            return None
        if sum(item.file_size for item in arquivos) > 128 * 1024 * 1024:
            return None
        if not {"[Content_Types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"} <= z.NameToInfo.keys():
            return None
    return dados


async def _baixar(sessao, pid):
    url = f"https://docs.google.com/spreadsheets/d/{pid}/export?format=xlsx"
    for _ in range(3):
        async with sessao.get(url, allow_redirects=False) as resposta:
            if resposta.status in (301, 302, 303, 307, 308):
                url = resposta.headers["Location"]
                destino = urlsplit(url)
                if (destino.scheme != "https" or destino.username is not None
                        or destino.port not in (None, 443)
                        or not (destino.hostname or "").endswith(".googleusercontent.com")):
                    return None
                continue
            if resposta.status != 200 or int(resposta.headers.get("Content-Length", 0)) > _LIMITE:
                return None
            dados = bytearray()
            async for parte in resposta.content.iter_chunked(65536):
                if len(dados) + len(parte) > _LIMITE:
                    return None
                dados.extend(parte)
            return await asyncio.to_thread(_planilha, bytes(dados))
    return None


async def de_link(sessao, pid: str) -> bytes | None:
    """Lê o XLSX público pelo ID quando faltam as notas ou o retrato."""
    if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", pid):
        return None
    try:
        return await asyncio.wait_for(_baixar(sessao, pid), timeout=_PRAZO)
    except Exception:
        # O restante do PDF continua disponível mesmo se o XLSX não puder ser lido.
        return None
