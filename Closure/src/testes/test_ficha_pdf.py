"""Ficha nova em PDF (11/12/2026): leitura extra, cobertura dos campos, paleta, anexo, link guardado e o comando.

As abas vêm das fixtures da oficial limpa (as mesmas do test_ficha_nova), mais a Ficha de Habilidades.
"""
import asyncio
import csv
import io
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pypdf import PdfReader

from closure_bot.ficha_nova.leitor import mapa, posicao
from closure_bot.ficha_pdf import desenho, gerar, leitura

PASTA = Path(__file__).parent / "fixtures" / "ficha_nova"
LINK = "https://docs.google.com/spreadsheets/d/10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI"


def abas():
    saida = {}
    for nome in [*mapa()["abas"], "habilidades"]:
        with (PASTA / f"{nome}.csv").open(encoding="utf-8", newline="") as f:
            saida[nome] = list(csv.reader(f))
    return saida


def por(a, aba, celula, valor):
    l, c = posicao(celula)
    while len(a[aba]) <= l:
        a[aba].append([])
    a[aba][l] += [""] * (c + 1 - len(a[aba][l]))
    a[aba][l][c] = valor
    return a


def campos(pdf: bytes) -> dict[str, str]:
    return {n: str(f.get("/V", "")) for n, f in PdfReader(io.BytesIO(pdf)).get_fields().items()}


class Leitura(unittest.TestCase):
    def test_oficial_limpa(self):
        dados, ext = leitura._montar(abas())
        self.assertGreater(len(dados), 9000)
        self.assertEqual(ext["kanji"], "")  # o nome da Kasumi de exemplo não vai pro PDF
        self.assertEqual(len(ext["habilidades"]["caminho"]), 4)

    def test_extras_conferem_o_rotulo(self):
        a = por(por(abas(), "principal", "AS26", "Lumi"), "principal", "AS28", "Mizuki · Claro · rosa e magenta")
        self.assertEqual(leitura.extras(a)["jogador"], "Lumi")
        self.assertEqual(leitura.extras(a)["paleta"], "Mizuki · Claro · rosa e magenta")
        por(a, "principal", "AJ28", "Outra coisa")  # ficha mexida: o extra não é lido
        self.assertEqual(leitura.extras(a)["paleta"], "")

    def test_habilidade_so_com_o_sinal_conhecido(self):
        a = abas()
        por(a, "habilidades", "C8", "◆"); por(a, "habilidades", "D8", "Nível 2"); por(a, "habilidades", "E8", "Abrir Caminho")
        por(a, "habilidades", "D9", "Texto da habilidade")
        por(a, "habilidades", "K68", "x")
        h = leitura.extras(a)["habilidades"]
        self.assertEqual(h["caminho"][0], {"alcancado": True, "nivel": "Nível 2", "nome": "Abrir Caminho", "texto": "Texto da habilidade"})
        self.assertFalse(h["trilha"][1]["alcancado"])

    def test_xlsx_le_igual_ao_csv(self):
        import openpyxl
        a = abas()
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for chave, titulo in leitura.ABAS_XLSX.items():
            ws = wb.create_sheet(titulo)
            for linha in a[chave]:
                ws.append([v if v != "" else None for v in linha])
        buf = io.BytesIO()
        wb.save(buf)
        dx, ex = leitura.de_xlsx(buf.getvalue())
        dc, ec = leitura._montar(a)
        self.assertEqual(ex, ec)
        diferentes = [k for k in dc if str(dc[k]) != str(dx.get(k))]
        self.assertFalse(diferentes, diferentes[:5])

    def test_xlsx_de_outra_planilha(self):
        import openpyxl
        buf = io.BytesIO()
        openpyxl.Workbook().save(buf)
        with self.assertRaises(leitura.FichaIlegivel):
            leitura.de_xlsx(buf.getvalue())


class Gerador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dados, cls.extras = leitura._montar(abas())

    def test_molde_vazio_so_tem_as_paginas_fixas(self):
        """Principal, Perfil, Habilidades e Técnica. Feitiços, artes avançadas e anexos dependem da ficha."""
        r = PdfReader(io.BytesIO(gerar({}, {})))
        self.assertEqual(len(r.pages), 4)
        self.assertGreater(len(r.get_fields()), 250)

    def test_cada_valor_cai_no_campo_dele(self):
        """Marca cada chave com um valor único: campo com nome de chave tem que trazer a marca dela."""
        marcas = {k: f"M{i}" for i, k in enumerate(sorted(self.dados))}
        vals = campos(gerar(marcas, self.extras))
        conferidos = [n for n in vals if n in marcas and vals[n] not in ("/Off", "/Yes")]  # caixas têm teste próprio
        self.assertGreater(len(conferidos), 600)
        errados = [(n, marcas[n], vals[n]) for n in conferidos if not vals[n].startswith(marcas[n])]
        self.assertFalse(errados, errados[:5])

    def test_caixas_marcadas(self):
        caixas = [k for k in self.dados if k.endswith((".treino", ".especialista", ".inescapavel", ".certeiro"))
                  and (not k.startswith("feitico.") or k.startswith("feitico.3."))]  # feitiço sem nome sai em branco
        d = dict(self.dados, **{k: 1 for k in caixas}, **{"feitico.3.nome": "Golpe"})
        vals = campos(gerar(d, self.extras))
        no_pdf = [k for k in caixas if k in vals]
        self.assertGreater(len(no_pdf), 70)
        self.assertFalse([k for k in no_pdf if vals[k] == "/Off"])

    def test_equipavel_livre_e_itens_entram(self):
        d = dict(self.dados, **{"equipavel_livre.1.nome": "Vara de pesca", "item_livre.3.nome": "Isca", "item_livre.3.quantidade": 4})
        vals = campos(gerar(d, self.extras))
        self.assertIn("Vara de pesca", vals.values())
        self.assertIn("Isca", vals.values())

    def test_espaco_sem_nome_nao_ganha_cartao(self):
        d = dict(self.dados, **{"feitico.2.forma": "Projétil", "feitico.2.classe": 1, "feitico.2.nome": ""})
        vals = campos(gerar(d, self.extras))
        self.assertFalse([k for k in vals if k.startswith("feitico.")])
        vals = campos(gerar(dict(d, **{"feitico.1.nome": "Corte", "feitico.3.nome": "Onda"}), self.extras))
        self.assertEqual({k.split(".")[1] for k in vals if k.startswith("feitico.")}, {"1", "3"})

    def test_paginas_extras_de_feitico_so_com_conteudo(self):
        n = len(PdfReader(io.BytesIO(gerar(self.dados, self.extras))).pages)
        d = dict(self.dados, **{"feitico.20.nome": "Peixe grelhado"})
        self.assertEqual(len(PdfReader(io.BytesIO(gerar(d, self.extras))).pages), n + 1)

    def test_texto_longo_vai_pro_anexo(self):
        longo = "Uma frase comprida sobre a técnica, repetida pra não caber. " * 80
        pdf = gerar(dict(self.dados, **{"tecnica.regra": longo}), self.extras)
        r = PdfReader(io.BytesIO(pdf))
        self.assertEqual(len(r.pages), 5)
        vals = campos(pdf)
        self.assertTrue(vals["tecnica.regra"].endswith("(continua no anexo)"))
        anexo = " ".join(v for n, v in vals.items() if n.startswith("anexo."))
        self.assertEqual(" ".join(anexo.split()), longo.strip())  # nada se perde no caminho
        self.assertIn("01 / 05", r.pages[0].extract_text())

    def test_paleta(self):
        self.assertEqual(desenho.Tema("").nome, "Original da ficha")
        self.assertEqual(desenho.Tema("Cor que não existe").nome, "Mizuki · Escuro · ameixa e rosa")
        self.assertEqual(desenho.Tema("Mizuki · Claro · rosa e magenta").nome, "Mizuki · Claro · rosa e magenta")
        self.assertEqual(len(desenho.PALETAS), 123)
        for nome in desenho.PALETAS:  # toda paleta tem as três cores e vira tema sem erro
            desenho.Tema(nome)

    def test_link_fica_guardado(self):
        pdf = gerar(self.dados, self.extras, link=LINK)
        self.assertEqual(leitura.link_do_pdf(pdf), LINK)
        self.assertIsNone(leitura.link_do_pdf(gerar(self.dados, self.extras)))
        with self.assertRaises(leitura.FichaIlegivel):
            leitura.link_do_pdf(b"isso nao e pdf")

    def test_valor_fora_do_latin1_nao_quebra(self):
        d = dict(self.dados, **{"nome": "Ryōmen — 両面宿儺 “Rei”", "pessoal.historia": "Linha 1\n\n\nLinha 2 → fim…"})
        vals = campos(gerar(d, dict(self.extras, kanji="両面宿儺")))
        self.assertNotIn("—", vals["nome"])
        self.assertEqual(vals["pessoal.historia"], "Linha 1\nLinha 2 -> fim...")


class Comando(unittest.TestCase):
    def setUp(self):
        from closure_bot.cogs.ficha_pdf import FichaPDF
        persona = SimpleNamespace(chave="kaltsit", nome="Kal'tsit", avatar_url=None)
        self.cog = FichaPDF(SimpleNamespace(personas={"kaltsit": persona, "closure": persona}))
        self.dados, self.extras = leitura._montar(abas())

    def _rodar(self, **kw):
        async def falso_link(link):
            return dict(self.dados, nome="Carlos"), dict(self.extras, paleta="Mizuki · Escuro · ameixa e rosa"), LINK
        with mock.patch("closure_bot.ficha_pdf.de_link", falso_link):
            return asyncio.run(self.cog.produzir(usuario=1, **kw))

    def test_gera_e_da_nome_ao_arquivo(self):
        embed, arquivo, texto = self._rodar(link=LINK)
        self.assertEqual(arquivo.filename, "ficha-carlos-mizuki-escuro.pdf")
        self.assertIn("Carlos", embed.description)
        self.assertIn("reescreve tudo", embed.description)

    def test_um_por_minuto(self):
        self._rodar(link=LINK)
        embed, arquivo, texto = self._rodar(link=LINK)
        self.assertIsNone(arquivo)
        self.assertIn("Espere", texto)

    def test_pdf_sem_link(self):
        pdf = gerar(self.dados, self.extras)
        anexo = SimpleNamespace(filename="ficha.pdf", size=len(pdf), read=mock.AsyncMock(return_value=pdf))
        embed, arquivo, texto = asyncio.run(self.cog.produzir(usuario=2, arquivo=anexo))
        self.assertIsNone(arquivo)
        self.assertIn("não sei de onde ele veio", texto)
        # a recusa não gasta o minuto: o pedido seguinte, com o link, sai na hora
        embed, arquivo, texto = asyncio.run(self.cog.produzir(usuario=2, arquivo=anexo))
        self.assertIn("não sei de onde ele veio", texto)

    def test_espera_continua_valendo_depois_da_recusa(self):
        self._rodar(link=LINK)
        embed, arquivo, texto = self._rodar(link=LINK)
        self.assertIn("Espere", texto)
        embed, arquivo, texto = self._rodar(link=LINK)
        self.assertIn("Espere", texto)

    def test_nome_do_arquivo(self):
        from closure_bot.cogs.ficha_pdf import nome_do_arquivo
        self.assertEqual(nome_do_arquivo("Kasumi Miwa", "Original da ficha"), "ficha-kasumi-miwa-original-da-ficha.pdf")
        self.assertEqual(nome_do_arquivo("", ""), "ficha-personagem-original.pdf")


class Atalho(unittest.TestCase):
    def test_gc_pdf(self):
        from closure_bot.cogs.atalho import separar
        self.assertEqual(separar("GC:pdf https://docs.google.com/spreadsheets/d/abc"), ("pdf", "https://docs.google.com/spreadsheets/d/abc"))
        self.assertEqual(separar("GC:fichapdf")[0], "pdf")
        self.assertEqual(separar("GC:livro")[0], "livro")


if __name__ == "__main__":
    unittest.main()
