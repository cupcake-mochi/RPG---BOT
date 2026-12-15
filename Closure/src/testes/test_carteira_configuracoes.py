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
