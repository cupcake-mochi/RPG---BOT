"""Preços das três liberações no painel A3, por CSV ou XLSX."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from closure_bot.ficha_pdf import leitura


def painel(**campos):
    valores = {"AV55": " Liberação Máxima 01  ·  Nível 10", "AV120": "Liberação Máxima 02 · Nível 20",
               "BE120": "Liberação Máxima 03 · Nível 30", "AU63": "   Custo e consequências",
               "AU139": "Custo e consequências", "BD139": "Custo e consequências",
               "AU137": "Limites", "AU138": "Avisos", "BD137": "Limites", "BD138": "Avisos"}
    aba = [[""]*63 for _ in range(141)]
    for cel, texto in {**valores, **campos}.items():
        i, j = leitura.leitor.posicao(cel)
        aba[i][j] = texto
    return aba


class Custos(unittest.TestCase):
    def test_ancoras_e_titulos(self):
        for aba in ([], painel(), painel(AU139="CuSTo e\n consequênciaS :", BD139="CUSTO E CONSEQUENCIAS"),
                    painel(AU64="#REF!", AU140="—", BD140="FALSE"), painel(AU63="outro", AU64="nota particular"),
                    painel(AV120="Anotações", AU139="Não usar este texto", BD139="Avisos"),
                    painel(AU138="Outro campo", AU139="Não usar este texto")):
            self.assertFalse(dict(leitura._precos_liberacoes(aba)))

    def test_titulos_sobrescritos(self):
        aba = painel(AU139="Perca 1 PV.", BD139="Perca 2 PV.", BD140="Perca 3 PV.")
        self.assertEqual(dict(leitura._precos_liberacoes(aba)),
                         {"liberacao.2.preco": "Perca 1 PV.", "liberacao.3.preco": "Perca 3 PV."})

    def test_mesmos_precos_em_link_e_xlsx(self):
        conteudos = ("Perca 1 PV.", "Perca 2 PV.", "Sem conjurar\nno próximo turno.")
        aba = painel(**dict(zip(("AU64", "AU140", "BD140"), conteudos)))
        esperado = {f"liberacao.{i}.preco": t for i, t in enumerate(conteudos, 1)}
        des = "Afete um alvo. Perca 1 PV."
        esperado["liberacao.1.descricao"] = des
        ficha = SimpleNamespace(ficha={"liberacao.1.descricao": SimpleNamespace(valor=des)})

        async def completar(sessao, pid, grades):
            grades["a3_v2"] = aba

        with (patch.object(leitura.leitor, "de_abas", return_value=ficha),
              patch.object(leitura.leitor, "_baixar", new=AsyncMock(return_value="")),
              patch.object(leitura.leitor, "completar", new=completar),
              patch.object(leitura, "grades_do_xlsx", return_value={"principal": [], "a3_v2": aba})):
            dados, _ = leitura.de_xlsx(b"simulado")
            self.assertEqual(dados, esperado)
            link = "https://docs.google.com/spreadsheets/d/" + "a"*44
            dados, _, _ = asyncio.run(leitura.de_link(link, sessao=object()))
            self.assertEqual(dados, esperado)
        with patch.object(leitura.leitor, "de_abas", return_value=ficha):
            dados, _ = leitura._montar({"principal": [], "amaldicoada": aba})
            self.assertEqual(dados, {"liberacao.1.descricao": des})


if __name__ == "__main__":
    unittest.main()
