"""Notas de talentos lidas do .xlsx só quando o texto da célula pede."""
import io
import unittest
from unittest.mock import patch
from openpyxl import Workbook
from openpyxl.comments import Comment
from closure_bot.ficha_pdf import leitura, notas


def montar():
    wb = Workbook()
    outra = wb.active
    outra.title = "Ficha Principal"
    outra["AL13"].comment = Comment("Segredo de outra guia", "A")
    wb.create_sheet("Cálculo da Técnica")
    aba = wb.create_sheet("Ficha Amaldiçoada")
    dados = {}
    for chave, cel, valor, texto in [
        ("talento.1.texto", "AL13", "Veja a Notinha", "Descrição um"),
        ("talento.2.texto", "AL31", "ver nota.", "Descrição dois\nFim."),
        ("talento.3.texto", "AL38", "Efeito normal", "Privado"),
        ("talento.4.texto", "AL61", "ver nota", "Outra nota privada"),
        ("talento_gratis.9.texto", "AL141", "Vide a nota", "Descrição grátis"),
        ("feitico.1.texto", "AL15", "Ver nota", "Nota fora do grupo"),
    ]:
        dados[chave] = valor
        aba[cel] = valor
        aba[cel].comment = Comment(texto, "sem autor no PDF")
    dados["talento.4.texto"] = "Veja a notinha"
    grades = {"a3_v2": list(aba.values)}
    arq = io.BytesIO()
    wb.save(arq)
    wb.close()
    return arq.getvalue(), dados, grades


class TestNotas(unittest.TestCase):
    def test_titulo_antigo_e_ambiguo(self):
        from openpyxl import load_workbook
        arq, dados, grades = montar()
        wb = load_workbook(io.BytesIO(arq))
        antigo = notas.leitor.GUIAS["a3_v2"][2]
        wb["Ficha Amaldiçoada"].title = antigo
        wb.create_sheet("Ficha Amaldiçoada")["AL13"].comment = Comment("Outra aba", "A")
        f = io.BytesIO()
        wb.save(f)
        self.assertEqual(notas.de_xlsx(f.getvalue(), dados, grades), {})
        del wb["Cálculo da Técnica"]
        f = io.BytesIO()
        wb.save(f)
        wb.close()
        self.assertEqual(notas.de_xlsx(f.getvalue(), dados, grades)["talento.1.texto"], "Descrição um")

    def test_apenas_com_pedido_e_valor_conferido(self):
        arq, dados, grades = montar()
        esperado = {"talento.1.texto": "Descrição um", "talento.2.texto": "Descrição dois\nFim.",
                    "talento_gratis.9.texto": "Descrição grátis"}
        self.assertEqual(notas.de_xlsx(arq, dados, grades), esperado)
        with patch.object(leitura, "grades_do_xlsx", return_value=grades), \
                patch.object(leitura, "_montar", return_value=(dados, {})):
            valores, extras = leitura.de_xlsx(arq)
        self.assertEqual(extras["notas"], esperado)
        self.assertEqual(valores["talento.1.texto"], "Veja a Notinha")

    def test_falha_e_opcional(self):
        _, dados, grades = montar()
        self.assertEqual(notas.de_xlsx(b"zip quebrado", dados, grades), {})
        with patch.object(notas.zipfile, "ZipFile", side_effect=AssertionError) as abrir:
            self.assertEqual(notas.de_xlsx(b"", {}, grades), {})
            abrir.assert_not_called()


if __name__ == "__main__":
    unittest.main()
