"""Verificação do fluxo das cartas da técnica em qualquer combinação de espaços."""
import unittest

from closure_bot.ficha_pdf.desenho import Dados, _paginas_tecnica


class TestePaginacao(unittest.TestCase):
    def montar(self, nt, nz):
        dados = {}
        for i in range(1, nt + 1):
            k = f"talento.{i}" if i <= 5 else f"talento_gratis.{i-5}"
            dados[k + ".nome"] = f"T{i}"
        for j in range(1, nz + 1):
            dados[f"classe0.{j}.nome"] = f"C{j}"
        return _paginas_tecnica(Dados(dados, {}))

    def test_combinacoes(self):
        for nt in range(15):
            for nz in range(8):
                with self.subTest(talentos=nt, classe0=nz):
                    paginas = self.montar(nt, nz)
                    self.assertEqual(len(paginas), 1 + (max(0, nt+nz-6)+9)//10)
                    self.assertLessEqual(len(paginas[0]), 3)
                    self.assertTrue(all(2 <= len(p) <= 5 for p in paginas[1:]))
                    nomes = []
                    for pagina in paginas:
                        for linha in pagina:
                            self.assertIn(len(linha), (1, 2))
                            for tipo, elem in linha:
                                nomes.append(elem[1]["nome"] if tipo == "talento" else f"C{elem}")
                    self.assertEqual(nomes, [f"T{i+1}" for i in range(nt)] + [f"C{i+1}" for i in range(nz)])

    def test_miwa(self):
        paginas = self.montar(3, 3)
        self.assertEqual(len(paginas), 1)
        self.assertEqual([t for t, _ in paginas[0][1]], ["talento", "classe0"])
        self.assertEqual(paginas[0][2], [("classe0", 2), ("classe0", 3)])

    def test_lacunas_e_descricao_sem_nome(self):
        paginas = _paginas_tecnica(Dados({"classe0.7.descricao": "Gota", "classe0.3.nome": "Corte"}, {}))
        self.assertEqual(paginas, [[[("classe0", 3), ("classe0", 7)]]])

    def test_sem_necessidade_de_misturar(self):
        self.assertEqual([len(l) for l in self.montar(1, 2)[0]], [1, 2])


if __name__ == "__main__":
    unittest.main()
