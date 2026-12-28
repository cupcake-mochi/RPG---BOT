"""Notas pedidas expressamente no texto de talentos da Ficha Amaldiçoada."""
from __future__ import annotations

import io
import logging
import re
import zipfile

from ..ficha_nova import leitor
from .retrato import _alvo, _PASTA, _rid, _xml


log = logging.getLogger(__name__)
# Pares na ordem do mapa de edição. A aba de cálculo e o painel usam endereços distintos.
_CAMPOS = {
    "talento": (("C94", "I94", "O94", "C102", "I102"),
                ("AL13", "AL31", "AL38", "AL61", "AL82")),
    "talento_gratis": (("C112", "I112", "O112", "C120", "I120", "O120", "C128", "I128", "O128"),
                       ("AN101", "AN105", "AL111", "AN117", "AN121", "AL127", "AN131", "AN135", "AL141")),
}
_PEDIDO = re.compile(
    r"\b(?:veja|vejam|ver|vide|leia|ler|consulte|consultar|confira|conferir|olhe|olhar|est[áa]|t[áa]|descriç[ãa]o|efeito|texto)"
    r"(?:\s+(?:a|as|na|nas|em|uma|esta|essa|minha|aqui|abaixo|da|de|c[ée]lula|completo|completa))*"
    r"\s+not(?:a|inha)s?\b", re.I,
)


def _texto(s):
    return " ".join(str(s or "").split())


def referencias(dados: dict, grades: dict) -> dict[str, tuple[str, str]]:
    """Devolve somente as células cujo texto também passou na leitura validada."""
    painel = "a3_v2" in grades
    grade = grades.get("a3_v2" if painel else "amaldicoada") or []
    resultado = {}
    for grupo, colunas in _CAMPOS.items():
        for n, cel in enumerate(colunas[int(painel)], 1):
            chave = f"{grupo}.{n}.texto"
            texto = _texto(dados.get(chave))
            if not _PEDIDO.search(texto):
                continue
            l, c = leitor.posicao(cel)
            if l < len(grade) and c < len(grade[l]) and _texto(grade[l][c]) == texto:
                resultado[cel] = (chave, texto)
    return resultado


def de_xlsx(conteudo: bytes, dados: dict, grades: dict) -> dict[str, str]:
    """Lê as notas da aba indicada pelo título, sem abrir a planilha inteira outra vez."""
    alvos = referencias(dados, grades)
    if not alvos:
        return {}
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            abas = _xml(z, _PASTA).findall("{*}sheets/{*}sheet")
            nomes = {s.get("name") for s in abas}
            renomeada = leitor.CALCULO_TECNICA in nomes
            # Na transição, a aba de cálculo antiga ainda tinha o título do
            # painel atual. O leitor distingue as duas edições pelos títulos.
            if renomeada and ("a3_v2" not in grades or leitor.GUIAS["a3_v2"][2] in nomes):
                return {}
            chave_aba = "a3_v2" if "a3_v2" in grades else "amaldicoada"
            titulo = leitor.titulos_leitura(renomeada)[chave_aba]
            aba, = [s for s in abas if s.get("name") == titulo]
            planilha = _alvo(z, _PASTA, "worksheet", _rid(aba))
            comentarios = _xml(z, _alvo(z, planilha, "comments"))
        saida = {}
        vistas = set()
        for nota in comentarios.findall("{*}commentList/{*}comment"):
            cel = nota.get("ref", "").upper()
            if cel not in alvos:
                continue
            chave, valor = alvos[cel]
            if cel in vistas:
                saida.pop(chave, None)
                continue
            vistas.add(cel)
            texto = "".join(t.text or "" for t in nota.findall("{*}text//{*}t")).strip()
            if texto and len(texto) <= 32767 and _texto(texto) != valor:
                saida[chave] = texto
        return saida
    except Exception as erro:
        # Ausência, relações externas e XML inválido nunca impedem a ficha de abrir.
        log.debug("Notas de talentos indisponíveis (%s)", type(erro).__name__)
        return {}
