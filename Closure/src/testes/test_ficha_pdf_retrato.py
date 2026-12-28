"""Provas locais com imagens artificiais e respostas HTTP em memória."""
import asyncio
import io
import unittest
from unittest.mock import AsyncMock, patch
import importlib.util

from PIL import Image
from openpyxl import Workbook
from openpyxl.drawing.image import Image as Figura
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from closure_bot.ficha_pdf import retrato


def foto(cor="green"):
    dados = io.BytesIO()
    Image.new("RGB", (120, 180), cor).save(dados, "PNG")
    dados.seek(0)
    return dados


def planilha(*celulas):
    if importlib.util.find_spec("xlsxwriter"):
        # Sem arquivos temporários até em ambiente somente leitura.
        import xlsxwriter
        dados = io.BytesIO()
        with xlsxwriter.Workbook(dados, {"in_memory": True}) as livro:
            outra = livro.add_worksheet("Invocações")
            outra.insert_image("AJ9", "entidade.png", {"image_data": foto("red")})
            ficha = livro.add_worksheet("Ficha Principal")
            ficha.merge_range("AJ9:BC24", "")
            ficha.insert_image("B1", "artes.png", {"image_data": foto("blue")})
            for i, c in enumerate(celulas):
                ficha.insert_image(c, "personagem.png", {"image_data": foto("purple" if i else "green")})
        return dados.getvalue()
    wb = Workbook()
    outra = wb.active
    outra.title = "Invocações"
    outra.add_image(Figura(foto("red")), "AJ9")
    ficha = wb.create_sheet("Ficha Principal")
    ficha.merge_cells("AJ9:BC24")
    ficha.add_image(Figura(foto("blue")), "B1")
    for i, c in enumerate(celulas):
        ficha.add_image(Figura(foto("purple" if i else "green")), c)
    dados = io.BytesIO()
    wb.save(dados)
    return dados.getvalue()


def recorte(dois=False, texto=False):
    dados = io.BytesIO()
    pdf = Canvas(dados)
    pdf.drawImage(ImageReader(foto()), 10, 10)
    if dois:
        pdf.drawImage(ImageReader(foto("red")), 140, 10)
    if texto:
        pdf.drawString(20, 200, "FICHA PRINCIPAL")
    pdf.save()
    return dados.getvalue()


class Resposta:
    def __init__(self, dados, status=200, destino=None):
        self.dados, self.status = dados, status
        self.content = self
        self.headers = {"Location": destino}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def iter_chunked(self, n):
        yield self.dados


class Sessao:
    def __init__(self, *respostas):
        self.respostas = iter(respostas)
        self.chamadas = []

    def get(self, url, **opcoes):
        self.chamadas.append((url, opcoes))
        return next(self.respostas)


class TestRetrato(unittest.TestCase):
    def verificar(self, conteudo):
        self.assertIsNotNone(conteudo)
        with Image.open(io.BytesIO(conteudo)) as im:
            self.assertEqual(im.size, (120, 180))
            self.assertEqual(im.convert("RGB").getpixel((0, 0)), (0, 128, 0))

    def test_ancora(self):
        self.verificar(retrato.de_xlsx(planilha("AJ9")))

    def test_ancora_ausente_ou_dupla(self):
        self.assertIsNone(retrato.de_xlsx(planilha("AJ10", "AK9")))
        self.assertIsNone(retrato.de_xlsx(planilha("AJ8", "AI9")))
        self.assertIsNone(retrato.de_xlsx(planilha("AJ9", "AJ9")))

    def test_arquivo_ilegivel(self):
        self.assertIsNone(retrato.de_xlsx(b"zip quebrado"))
        self.assertIsNone(retrato.de_pdf_recorte(b"resposta em html"))
        with patch.object(retrato, "_MAX_PIXELS", 8):
            self.assertIsNone(retrato.de_xlsx(planilha("AJ9")))

    @unittest.skipUnless(importlib.util.find_spec("xlsxwriter"), "XlsxWriter só é usado na prova")
    def test_imagem_de_celula(self):
        import xlsxwriter
        buf = io.BytesIO()
        with xlsxwriter.Workbook(buf, {"in_memory": True}) as wb:
            folha = wb.add_worksheet("Ficha Principal")
            folha.embed_image("A1", "detalhe.png", {"image_data": foto("red")})
            folha.embed_image("AJ9", "ficha.png", {"image_data": foto()})
        self.verificar(retrato.de_xlsx(buf.getvalue()))

    def test_pdf(self):
        self.verificar(retrato.de_pdf_recorte(recorte()))
        self.assertIsNone(retrato.de_pdf_recorte(recorte(dois=True)))
        self.assertIsNone(retrato.de_pdf_recorte(recorte(texto=True)))

    def test_requisicao_de_uma_celula(self):
        s = Sessao(Resposta(b"", 302, "https://doc-a-sheets.googleusercontent.com/foto"),
                   Resposta(recorte()))
        self.verificar(asyncio.run(retrato.de_link(s, "ficha_02-teste")))
        self.assertEqual(len(s.chamadas), 2)
        url, kw = s.chamadas[0]
        self.assertIn("format=pdf&gid=811202&r1=8&c1=35&r2=9&c2=36", url)
        self.assertEqual(kw, {"allow_redirects": False})

    def test_isolar_falhas(self):
        for resposta in [Resposta(b"", 403), Resposta(b"html"),
                         Resposta(b"", 302, "https://example.org/arquivo")]:
            s = Sessao(resposta)
            self.assertIsNone(asyncio.run(retrato.de_link(s, "teste")))
            self.assertEqual(len(s.chamadas), 1)
        s = Sessao()
        self.assertIsNone(asyncio.run(retrato.de_link(s, "coisa/fora")))
        self.assertFalse(s.chamadas)
        with patch.object(retrato, "_recorte", AsyncMock(side_effect=asyncio.TimeoutError)):
            self.assertIsNone(asyncio.run(retrato.de_link(s, "teste")))


if __name__ == "__main__":
    unittest.main()
