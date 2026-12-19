from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from carteira_viva import migracao as mg
from testes.test_carteira_migracao import modelos, por


class ReinicioProgressao(TestCase):
    def test_reconhece_edicao_e_conserva_corte_do_historico(self):
        _, atual, foto = modelos()
        missoes = "Missões e XP"
        anterior = deepcopy(atual)
        por(anterior, missoes, "F5", formulaValue="=2")
        por(atual, missoes, "F5", formulaValue="=12")
        foto["edicoes"][mg.COM_HERANCA] = foto["edicoes"].pop(mg.ATUAL)
        foto["progresso_com_reinicio"] = mg.resumo(atual[missoes].valor("F5"))
        reinicio = deepcopy(atual)
        guia = "Guia da Ficha"
        por(atual, guia, "F25", stringValue="Marque o treino por categoria.")
        foto["guia_treino_por_categoria"] = mg.resumo(atual[guia].valor("F25"))
        foto["antes_do_treino_por_categoria"] = {guia: {"F25": mg.resumo(None)}}
        with patch.object(mg, "FOTO", foto):
            self.assertEqual(mg.edicao(anterior), mg.COM_HERANCA)
            self.assertEqual(mg.edicao(reinicio), mg.COM_REINICIO)
            self.assertEqual(mg.edicao(atual), mg.ATUAL)
            preenchida = deepcopy(atual)
            por(preenchida, missoes, "S2", numberValue=12)
            por(preenchida, missoes, "S3", numberValue=27)
            por(preenchida, missoes, "C27", stringValue="Missão anterior")
            self.assertFalse(mg.planejar(preenchida, atual).revisar)
            self.assertEqual(atual[missoes].valor("S2"), {"numberValue": 12})
            self.assertEqual(atual[missoes].valor("S3"), {"numberValue": 27})
            self.assertEqual(atual[missoes].valor("C27"), {"stringValue": "Missão anterior"})
