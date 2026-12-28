"""Cobertura das páginas avançadas, pactos e métricas dos feitiços de Classe 0."""
import unittest
from itertools import product
from closure_bot.ficha_pdf import desenho as g


class TesteArtes(unittest.TestCase):
    def test_cobertura_de_todas_as_combinacoes(self):
        for m, d, l, p in product(range(2), range(2), range(4), range(4)):
            with self.subTest(maxima=m, dominio=d, liberacoes=l, pactos=p):
                v = {}
                if m:
                    v['tecnica_maxima.nome'] = 'Luar'
                if d:
                    v['dominio.degrau'] = 'Completa'
                for i in range(1, l+1):
                    v[f'liberacao.{i}.preco'] = 'O uso consome a guarda. ' * 4
                for i in range(1, p+1):
                    v[f'pacto.{i}.dou'] = 'O usuário perde o fôlego. ' * 6
                dados = g.Dados(v, {})
                paginas = g._paginas_avancadas(dados)
                self.assertEqual(sum(paginas, []), g._avancados(dados))
                self.assertLessEqual(len(paginas), 2)
                self.assertTrue(all(paginas))
                if not v:
                    self.assertEqual(paginas, [])
                if m and d and l and p:
                    self.assertEqual([len(x) for x in paginas], [2, 2])

    def test_preco_repetido(self):
        dados = g.Dados({"liberacao.2.descricao": "Surge a onda. Custa 1 PV.",
                         "liberacao.2.preco": "Custa 1 PV."}, {})
        self.assertEqual(g._partes_liberacao(dados, 2)[1:], ('Surge a onda.', 'Custa 1 PV.'))

    def test_rotulos_com_slots_vazios(self):
        dados = g.Dados({'pacto.3.dou':'A promessa exige que eu fique de guarda. ' * 200,
                         'pacto.3.recebo':'Abrigo.',
                         'pacto.3.clausula':'A vigília vai até o fim da noite. ' * 200}, {})
        f = g.Folha(g.Tema(None))
        g._pactos(f, dados, 92, 200, [3])
        self.assertEqual([r for r,_ in f.anexo], ['Pacto 03 · O QUE EU DOU', 'Pacto 03 · CLÁUSULA'])

    def test_dano_e_alcance_sem_reticencias(self):
        for alcance, dano in [('9 m · linha 9 × 1,5 m', '6d8'), ('9 m · cone 3 m', '6d8'),
                                ('1,5 m', '6d8 · a Restrição só devolve o dado da Melhoria')]:
            v = {'classe0.2.dano':dano, 'classe0.2.alcance':alcance, 'classe0.2.nome':'Sopro'}
            f = g.Folha(g.Tema(None))
            g._carta_zero(f, g.Dados(v, {}), 2, 24, 92, (g.CW - 14) / 2, 130)
            self.assertEqual(f.anexo, [])


if __name__ == "__main__":
    unittest.main()
