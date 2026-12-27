"""Troca dos textos de habilidade na Oficial (R81), sem mudar a estrutura da ficha."""
from types import SimpleNamespace as NS
import unittest

from carteira_viva import migracao as mg, paineis as pn

NOME, CEL = pn.textos_do_livro()["marca"]
ANTIGO = {"stringValue": "Fonte: Ciclo Maldito · Livro de Regras R71, capítulo 6."}
NOVO = {"stringValue": "Fonte: Ciclo Maldito · Livro de Regras R81, capítulo 6."}


def ficha(valor, **extra):
    return {NOME: mg.Aba(1, (150, 24), {}, {CEL: {"userEnteredValue": valor, **extra}})}


class Textos(unittest.TestCase):
    def test_so_atualiza_quando_a_oficial_ja_tem_o_texto_novo(self):
        self.assertTrue(pn.precisa_textos(ficha(ANTIGO)))
        self.assertTrue(pn.precisa_textos(ficha(ANTIGO), ficha(NOVO)))
        self.assertFalse(pn.precisa_textos(ficha(ANTIGO), ficha(ANTIGO)))
        self.assertFalse(pn.precisa_textos(ficha(NOVO), ficha(NOVO)))

    def test_texto_do_jogador_nao_e_confundido_com_o_do_livro(self):
        self.assertFalse(pn.precisa_textos(ficha({"stringValue": "Meu texto"})))
        self.assertFalse(pn.texto_antigo(NOME, CEL, {"userEnteredValue": {"stringValue": "Meu texto"}}))
        self.assertFalse(pn.texto_antigo("Diário", "A1", {"userEnteredValue": ANTIGO}))
        self.assertTrue(pn.mudanca_modelo(NOME, CEL, {"userEnteredValue": ANTIGO}, pn.V7))

    def test_modelo_aceito_com_o_texto_antigo_e_com_o_novo(self):
        textos, abas = pn.textos_do_livro(), pn.contrato()["abas"]
        self.assertEqual(set(textos["valores"]), set(textos["antes"]))
        for aba, assinatura in textos["valores"].items():
            self.assertIn(aba, abas)
            self.assertNotEqual(assinatura, abas[aba]["valores"])
            self.assertFalse(set(textos["antes"][aba]) & set(abas[aba].get("provas", {})), aba)

    def test_altura_do_texto_da_origem_nao_volta_a_cortar(self):
        def pessoal(h):
            return {mg.PESSOAL: mg.Aba(1, (150, 24), {}, {}, alturas=h, larguras={})}
        antes, depois = pessoal({20: 60, 65: 88, 70: 140, 106: 88}), pessoal({20: 30, 65: 108, 70: 108, 106: 108})
        mg.copiar_aparencia(antes, depois, mg.Plano())
        # O texto fica com a altura da Oficial; o resto, com a que o jogador deixou.
        self.assertEqual(depois[mg.PESSOAL].alturas, {20: 60, 65: 108, 70: 140, 106: 108})


if __name__ == "__main__":
    unittest.main()
