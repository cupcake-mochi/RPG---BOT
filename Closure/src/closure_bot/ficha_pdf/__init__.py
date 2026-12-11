"""Ficha nova do Ciclo Maldito em PDF preenchível, na cor escolhida na planilha (/ficha_pdf, ligado em 11/12/2026).

`leitura` busca a ficha (link, .xlsx ou PDF antigo com o link gravado); `desenho` monta o PDF. O /ficha analisar não
depende de nada daqui.
"""
from .desenho import gerar
from .leitura import de_link, de_xlsx, link_do_pdf

__all__ = ["gerar", "de_link", "de_xlsx", "link_do_pdf"]
