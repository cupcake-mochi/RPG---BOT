from unittest import TestCase
from unittest.mock import patch
from carteira_viva import migracao as mg
from testes.test_carteira_migracao import modelos, por


class AtualizacaoConfiguracoes(TestCase):
    def setUp(self):
        self.velha, self.nova, foto = modelos()
        self.enterContext(patch.object(mg, 'FOTO', foto))

    def test_retrato_sem_valor_serializado_usa_transferencia_nativa(self):
        self.velha[mg.PRINCIPAL].celulas['AJ9'] = {'note': 'Retrato'}
        plano = mg.planejar(self.velha, self.nova)
        self.assertEqual(plano.imagens, {mg.PRINCIPAL: ['AJ9']})
        self.assertEqual(self.nova[mg.PRINCIPAL].celulas['AJ9'], {'note': 'Retrato'})

    def test_paleta_preserva_identificador_sem_abrir_demais_celulas(self):
        por(self.velha, '_CORES', 'E1', stringValue='cor: exemplo')
        por(self.velha, '_CORES', 'A1', stringValue='não importar')
        plano = mg.planejar(self.velha, self.nova)
        self.assertEqual(self.nova['_CORES'].valor('E1'), {'stringValue': 'cor: exemplo'})
        self.assertIn('_CORES!A1', plano.revisar)

    def test_cor_nao_troca_validacoes_e_agrupa_retangulos(self):
        estilo = {'backgroundColorStyle': {'rgbColor': {'blue': 1}}}
        lin = [None, estilo, estilo]
        pedido, = mg.faixas_de_cor(7, [lin, lin])
        self.assertEqual(pedido['repeatCell']['range'], mg.faixa(7, 0, 1, 2, 2))
        self.assertNotIn('dataValidation', pedido['repeatCell']['fields'])

    def test_familia_e_oficio_manuais(self):
        for nome, a in [('Ficha Amaldiçoada','B48'), (mg.PESSOAL,'C57')]:
            por(self.velha, nome, a, stringValue='Manual')
            por(self.nova, nome, a, formulaValue='=1')
        mg.planejar(self.velha, self.nova)
        self.assertEqual(self.nova[mg.PESSOAL].valor('C57'), {'stringValue': 'Manual'})
        self.assertEqual(self.nova['Ficha Amaldiçoada'].valor('B48'), {'stringValue': 'Manual'})

    def test_migracao_marca_armas_das_categorias_manuais_e_do_caminho(self):
        por(self.velha, mg.PRINCIPAL, "C6", stringValue="Guia")
        por(self.nova, mg.LISTAS, "S13", stringValue="Guia")
        por(self.nova, mg.LISTAS, "V13", stringValue="Fogo e Balestra")
        por(self.nova, mg.PESSOAL, "AF38", stringValue="Arma de fogo")
        por(self.nova, mg.PESSOAL, "AJ48", stringValue="Balestra")
        por(self.velha, mg.PESSOAL, "AF38", stringValue="Arma de fogo")
        por(self.velha, mg.PESSOAL, "AJ48", stringValue="Balestra")
        por(self.velha, mg.PESSOAL, "AA38", boolValue=True)
        por(self.velha, mg.PESSOAL, "AE41", boolValue=True)
        plano = mg.planejar(self.velha, self.nova)
        aba = self.nova[mg.PESSOAL]
        self.assertFalse(plano.revisar)
        self.assertEqual(aba.valor("AE38"), {"formulaValue": "='Listas de Configurações'!V22"})
        self.assertEqual(aba.valor("AE45"), {"formulaValue": "=$AE$38"})
        self.assertEqual(aba.valor("AI50"), {"formulaValue": "=$AI$48"})
        self.assertEqual(aba.valor("AA46"), {"formulaValue": "=$AA$38"})
        self.assertEqual(aba.valor("AE41"), {"boolValue": True})
        self.assertIsNone(aba.valor("AE47"))
        por(self.nova, mg.PRINCIPAL, "C6", stringValue="")
        mg.treinos_do_caminho(self.nova, mg.Plano())
        self.assertEqual(aba.valor("AE45"), {"boolValue": False})
        self.assertEqual(aba.valor("AE41"), {"boolValue": True})
        self.assertEqual(aba.valor("AA46"), {"formulaValue": "=$AA$38"})
