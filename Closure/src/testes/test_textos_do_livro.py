"""Troca dos textos de habilidade na Oficial (R82), sem mudar a estrutura da ficha."""
from types import SimpleNamespace as NS
import unittest

from carteira_viva import migracao as mg, paineis as pn

NOME, CEL = pn.textos_do_livro()["marca"]
ANTIGO, ANTERIOR, NOVO = ({"stringValue": f"Fonte: Ciclo Maldito · Livro de Regras {e}, capítulo 6."}
                          for e in ("R71", "R81", "R82"))


def ficha(valor, **extra):
    return {NOME: mg.Aba(1, (150, 24), {}, {CEL: {"userEnteredValue": valor, **extra}})}


class Textos(unittest.TestCase):
    def test_so_atualiza_quando_a_oficial_ja_tem_o_texto_novo(self):
        for velho in (ANTIGO, ANTERIOR):
            self.assertTrue(pn.precisa_textos(ficha(velho)))
            self.assertTrue(pn.precisa_textos(ficha(velho), ficha(NOVO)))
            self.assertFalse(pn.precisa_textos(ficha(velho), ficha(velho)))
        self.assertFalse(pn.precisa_textos(ficha(ANTIGO), ficha(ANTERIOR)))
        self.assertFalse(pn.precisa_textos(ficha(NOVO), ficha(NOVO)))

    def test_texto_do_jogador_nao_e_confundido_com_o_do_livro(self):
        self.assertFalse(pn.precisa_textos(ficha({"stringValue": "Meu texto"})))
        self.assertFalse(pn.texto_antigo(NOME, CEL, {"userEnteredValue": {"stringValue": "Meu texto"}}))
        self.assertFalse(pn.texto_antigo("Diário", "A1", {"userEnteredValue": ANTIGO}))
        self.assertTrue(pn.mudanca_modelo(NOME, CEL, {"userEnteredValue": ANTIGO}, pn.V7))

    def test_modelo_aceito_com_o_texto_antigo_e_com_o_novo(self):
        textos, abas = pn.textos_do_livro(), pn.contrato()["abas"]
        self.assertEqual(set(textos["valores"]), set(textos["antes"]))
        self.assertEqual(set(textos["valores"]), set(textos["aceitos"]))
        for aba, assinatura in textos["valores"].items():
            self.assertIn(aba, abas)
            self.assertNotEqual(assinatura, abas[aba]["valores"])
            self.assertNotIn(assinatura, textos["aceitos"][aba])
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
