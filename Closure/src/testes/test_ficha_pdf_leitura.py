"""Leitura do quinto marco e integração do retrato opcional sem tráfego externo."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
from closure_bot import ficha_pdf
from closure_bot.ficha_pdf import leitura, notas_link, notas, retrato

LINK = "https://docs.google.com/spreadsheets/d/" + "a" * 44


def marcos(sinal="◆", nivel="Nível 30", nome="Última habilidade"):
    linhas = [[""] * 13 for _ in range(192)]
    linhas[148][2:5] = (sinal, nivel, nome)
    linhas[149][3] = "Texto do último marco"
    linhas[148][10:13] = ("◆", "Trilha", "Escolhas da Trilha")
    linhas[149][11] = "Escolhas particulares"
    linhas[190][2:5] = ("◆", "Caminho", "Anotações")
    linhas[191][3] = "Anotações particulares"
    return leitura.extras({"principal": [], "habilidades": linhas})["habilidades"]


class LeituraPrevia(unittest.TestCase):
    def test_quinto_marco(self):
        h = marcos()
        self.assertEqual(len(h["caminho"]), 5)
        self.assertEqual(h["caminho"][4], {"alcancado": True, "nivel": "Nível 30",
                         "nome": "Última habilidade", "texto": "Texto do último marco"})
        self.assertEqual(len(h["trilha"]), 4)
        self.assertNotIn("particulares", str(h))
        self.assertFalse(marcos("◇")["caminho"][4]["alcancado"])

    def test_ignora_linha_sem_marco_valido(self):
        for variacao in ({"nome": ""}, {"nome": "Anotações"}, {"nome": "Escolhas da Trilha"},
                         {"nivel": "Nível 27"}, {"sinal": "x"}, {"nivel": "Caminho"}):
            with self.subTest(**variacao):
                self.assertEqual(len(marcos(**variacao)["caminho"]), 4)

    def test_foto_xlsx(self):
        foto = SimpleNamespace(de_xlsx=Mock(side_effect=[b"foto", None, ValueError("imagem inválida")]))
        with (patch.object(ficha_pdf, "retrato", foto, create=True),
              patch.object(leitura, "grades_do_xlsx", return_value={}),
              patch.object(leitura, "_montar", side_effect=lambda _: ({"nome": "Sol"}, {}))):
            for retrato in [b"foto", None, None]:
                dados, extras = leitura.de_xlsx(b"arquivo")
                self.assertEqual(dados["nome"], "Sol")
                self.assertEqual(extras.get("retrato"), retrato)

    def test_foto_por_link_e_sessao_sem_rede(self):
        foto = SimpleNamespace(de_link=AsyncMock(side_effect=[b"foto", None, asyncio.TimeoutError()]))
        async def prova():
            with (patch.object(ficha_pdf, "retrato", foto, create=True),
                  patch.object(notas_link, "de_link", new=AsyncMock(return_value=None)),
                  patch.object(leitura.leitor, "_baixar", new=AsyncMock(return_value="")),
                  patch.object(leitura.leitor, "completar", new=AsyncMock()),
                  patch.object(leitura, "_montar", side_effect=lambda _: ({"nome":"Sol"}, {}))):
                dados, extras, _ = await leitura.de_link(LINK, sessao=object())
                foto.de_link.assert_not_awaited()
                async with aiohttp.ClientSession() as sessao:
                    for retrato in [b"foto", None, None]:
                        dados, extras, link = await leitura.de_link(LINK, sessao=sessao)
                        self.assertEqual((dados["nome"], link), ("Sol", LINK))
                        self.assertEqual(extras.get("retrato"), retrato)
                        self.assertFalse(sessao.closed)
                self.assertEqual(foto.de_link.await_count, 3)
        asyncio.run(prova())

    def test_recuperacao_xlsx_uma_vez(self):
        async def prova(pedido, imagem):
            inicio = asyncio.Event()
            async def recorte(*args):
                if pedido:
                    await asyncio.wait_for(inicio.wait(), 1)
                return imagem
            async def arquivo(*args):
                inicio.set()
                return b"livro"
            with (patch.object(leitura.leitor, "_baixar", new=AsyncMock(return_value="")),
                  patch.object(leitura.leitor, "completar", new=AsyncMock()),
                  patch.object(leitura, "_montar", return_value=({}, {})),
                  patch.object(notas, "referencias", return_value=pedido),
                  patch.object(notas, "de_xlsx", return_value={"campo": "texto"}),
                  patch.object(retrato, "de_link", side_effect=recorte),
                  patch.object(retrato, "de_xlsx", return_value=b"do arquivo") as foto,
                  patch.object(notas_link, "de_link", side_effect=arquivo) as baixar):
                _, extras, _ = await leitura.de_link(LINK, sessao=Mock(spec=aiohttp.ClientSession))
                self.assertEqual(baixar.await_count, int(pedido or not imagem))
                self.assertEqual(foto.call_count, int(not imagem))
                self.assertEqual(extras["retrato"], imagem or b"do arquivo")
                self.assertEqual("notas" in extras, pedido)
        for pedido in (True, False):
            for imagem in (b"do recorte", None):
                asyncio.run(prova(pedido, imagem))


if __name__ == "__main__":
    unittest.main()
