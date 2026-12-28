"""Formatação editorial não muda a regra nem desliga as guardas do corretor."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from closure_bot.ficha_corretor import (
    DEFESA_ZERO, PE_EXTRA, SEM_INTEGRIDADE,
    TEXTO_ANTERIOR, TREINO_EXTRA, VIDA_METADE, VIDA_METADE_TEXTO, Referencias,
)

RAIZ = Path(__file__).resolve().parents[2]


class GuardasEditoriais(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dados = Path(self.tmp.name)
        shutil.copytree(RAIZ / 'dados/sistema', self.dados / 'sistema')
        self.arquivo = self.dados / 'sistema/livro.jsonl'
        self.blocos = list(map(json.loads, self.arquivo.read_text().splitlines()))

    def alterar(self, ancora, antes, depois):
        novos = [dict(b) for b in self.blocos]
        bloco = next(b for b in novos if b['ancora'] == ancora)
        self.assertIn(antes, bloco['texto'])
        bloco['texto'] = bloco['texto'].replace(antes, depois)
        self.arquivo.write_text(''.join(json.dumps(b, ensure_ascii=False) + '\n' for b in novos))

    def test_r80_com_link_carrega_referencias(self):
        texto = next(b['texto'] for b in self.blocos if b['ancora'] == 'origens--encarnado-beneficios')
        self.assertIn('mesmo que não escolha a opção Corpo nesse [Marco de progressão](#progressao--prog-marcos)', texto)
        self.assertEqual(Referencias.do_livro(self.dados).refino_maximo, 10)

    def test_corpo_com_negrito_continua_aceito(self):
        atual = Referencias.do_livro(self.dados)
        self.alterar('origens--encarnado-beneficios', 'opção Corpo', 'opção **Corpo**')
        self.assertEqual(Referencias.do_livro(self.dados), atual)

    def test_ramos_e_treinos_r68_e_r80(self):
        atual = Referencias.do_livro(self.dados)
        for ancora, r68, r80, alterado in (
            ('origens--origem-restricao', '**Sem Energia**', '**[Sem Energia](#origens--restricao-sem-energia).**',
             '**[Sem Energia](#origens--restricao-corpo).**'),
            ('origens--origem-restricao', '**Restrição corporal**', '**[Restrição corporal](#origens--restricao-corpo).**',
             '**[Outro ramo](#origens--restricao-corpo).**'),
            ('construcao--entidades-atributos', '**4 + metade da Inteligência**, arredondada para baixo',
             '**4 perícias mais metade da Inteligência dela**, arredondada para baixo',
             '**4 perícias mais metade da Inteligência dela**, arredondada para cima'),
        ):
            with self.subTest(regra=r68):
                texto = next(b['texto'] for b in self.blocos if b['ancora'] == ancora)
                antes, depois = (r68, r80) if r68 in texto else (r80, r68)
                self.alterar(ancora, antes, depois)
                self.assertEqual(Referencias.do_livro(self.dados), atual)
                self.alterar(ancora, antes, alterado)
                with self.assertRaisesRegex(ValueError, 'o livro mudou'):
                    Referencias.do_livro(self.dados)

    def test_mudanca_no_requisito_ou_nome_ainda_bloqueia(self):
        for antes, depois in (
            ('mesmo que não escolha a opção Corpo', 'precisa escolher **Corpo**'),
            ('mesmo que não escolha a opção Corpo', 'mesmo que não escolha a opção Mente'),
            ('Especialidade Antiga', 'Outra capacidade'),
        ):
            with self.subTest(depois=depois):
                self.alterar('origens--encarnado-beneficios', antes, depois)
                with self.assertRaisesRegex(ValueError, 'mudou a capacidade Especialidade Antiga'):
                    Referencias.do_livro(self.dados)

    def test_texto_da_edicao_anterior_ainda_carrega(self):
        atual = Referencias.do_livro(self.dados)
        ancoras = {PE_EXTRA['Núcleo Dependente'][1]: PE_EXTRA['Núcleo Dependente'][0],
                   VIDA_METADE_TEXTO: VIDA_METADE['Corpo Quebradiço']}
        self.assertEqual(set(ancoras), set(TEXTO_ANTERIOR))
        for novo, antigo in TEXTO_ANTERIOR.items():
            with self.subTest(antigo=antigo):
                self.assertNotEqual(novo, antigo)
                self.alterar(ancoras[novo], novo, antigo)
                self.assertEqual(Referencias.do_livro(self.dados), atual)

    def test_demais_guardas_conservam_comparacao_literal(self):
        guardas = {**TREINO_EXTRA, **{k: (0, *v) for k, v in PE_EXTRA.items()},
                   **{k: (0, a, 'Defesa 0. Você não pode Bloquear.') for k, a in DEFESA_ZERO.items()},
                   **{k: (0, a, VIDA_METADE_TEXTO) for k, a in VIDA_METADE.items()},
                   **{k: (0, *v) for k, v in SEM_INTEGRIDADE.items()}}
        self.assertNotIn('Especialidade Antiga', guardas)
        for nome, (_, ancora, trecho) in guardas.items():
            for antes, depois in ((trecho, 'REGRA ALTERADA'), (nome, 'CAPACIDADE RENOMEADA')):
                with self.subTest(nome=nome, antes=antes):
                    self.alterar(ancora, antes, depois)
                    with self.assertRaisesRegex(ValueError, 'mudou a capacidade'):
                        Referencias.do_livro(self.dados)


if __name__ == '__main__':
    unittest.main()
