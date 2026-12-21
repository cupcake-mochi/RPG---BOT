"""Regressões das Guias nas perguntas do Era e na consulta por página."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from closure_bot.consulta_livro import consultar, finalizar, responder
from closure_bot.indice_livro import indice, normal
from closure_bot.contas_livro import calcular, medida


class ConsultaR80(unittest.TestCase):
    def test_todo_pdf_e_todas_secoes(self):
        i = indice()
        self.assertEqual(set(i.mapa), set(i.secoes))
        self.assertEqual(len(i.secoes), 577)
        self.assertTrue(all(i.mapa.values()))
        self.assertEqual(len(i.paginas), 612)
        for n, pagina in i.paginas.items():
            with self.subTest(n=n):
                self.assertTrue(pagina.strip())
                self.assertEqual(consultar(f'O que diz a página {n}?', '').paginas[n], pagina)

    def test_titulo_longo_vence_homonimo(self):
        for nome in ('Eco de Remodelagem', 'Eco de Modulação'):
            c = consultar('Como funciona '+nome+'?', '[Livro, âncora catalogo--cat-passivas-2-recursos]')
            self.assertEqual(next(iter(c.paginas)),190)
            self.assertIn(nome, c.paginas[190])
        self.assertIn(129, consultar('Quais origens permitem Sem Técnica?', '').paginas)

    def test_conversa(self):
        self.assertIsNone(consultar('Bom dia pessoal!', ''))
        self.assertIn(571, consultar('Me refiro a como pegar expansão nela?', '', 'domada').paginas)
        self.assertNotIn('kokusen', consultar('É possível pro Vanguarda?', '', 'kokusen').texto)
        self.assertIn(460, consultar('No meu caso sou um Receptáculo de Coexistência', '', 'aptidão por refino').paginas)
        self.assertIn('60 × 3 m', consultar('tem como aumentar a largura?', '', 'Linha classe 3 com Maior 3 degraus').contas)

    def test_servidor(self):
        for t, esperado in [('como registro aparência?', 'AC:registrar'), ('qual nv inicial aqui no Era?', '0 XP')]:
            self.assertIn(esperado, consultar(t, '', era=True).orientacao)
            outra = consultar(t, '')
            self.assertFalse(outra and esperado in outra.orientacao)
        self.assertIn('recorte', consultar('orçamento estourado?', '', 'espada longa').orientacao)
        self.assertIn('aviso citado', consultar('orçamento estourado?', '', painel=True).orientacao)

    def test_calculos(self):
        self.assertTrue(medida('Linha', 3, 3).endswith('60 × 3 m. Origem sem Longe: 18 m.'))
        self.assertIn('60 × 4,5 m', medida('Linha', 7, 6))
        self.assertIn('3 m → 4,5 m', medida('Cone', 0, 1))
        self.assertIn('4,5 m → 6 m', medida('Explosão', 6, 1))
        for e in range(7):
            texto = f'Liberação Máxima Essência {e} rodada 1'
            self.assertIn(f'na {7-e//2}.', calcular(normal(texto))[1])
        for q, esperado in [('Pugilista nível 16', '1d8'), ('Técnica Máxima nível 28', '26d8'),
                            ('Técnica Máxima nível 18','24d8'), ('Manejo classe 2 dano', '6 pontos'),
                            ('pontos da especial de invocação','7 → 21/16')]:
            self.assertIn(esperado, calcular(normal(q))[1])

    def test_itens(self):
        q = ('comprar telefone, mochila, corda, lanterna elétrica, 4 pilhas de reserva, '
             '4 baterias portáteis, 4 rações de viagem, cantil, gazuas, algema')
        self.assertIn('¥66.500', calcular(normal(q))[1])
        self.assertIn('¥54.000', calcular('preco de uma katana e uma espada longa com 150 mil')[1])
        self.assertIn('¥90.000', calcular('comprar 3 telefones')[1])

    def test_citacao(self):
        c = consultar('Como funciona o Eco de Remodelagem?', '')
        self.assertEqual(finalizar('Texto [[190, 999]]', c, 'pt-BR'), 'Texto\n\nR80 · p. 190')
        self.assertEqual(finalizar('Texto [[999]]', c, 'pt-BR'), 'Texto')
        self.assertNotIn('BUSCAR', finalizar('[[BUSCAR]]', c, 'pt-BR'))


class Conversa(unittest.IsolatedAsyncioTestCase):
    async def perguntar(self, q, falas, partes=None, ativo=lambda: True):
        self.modelo = SimpleNamespace(responder=AsyncMock(side_effect=[SimpleNamespace(texto=t) for t in falas]))
        self.pedido = [{'role':'user','content':'perfil'}, {'role':'user','content':q,'midias':partes or []}]
        return await responder(self.modelo,self.pedido,q,'',True,False,'pt-BR',ativo,persona='kaltsit',gatilho='teste')

    async def test_segunda_busca(self):
        q = 'Como funciona o Eco de Remodelagem?'
        resposta = await self.perguntar(q, ['O livro não traz essa regra.', 'Só dispensa os PE adicionais. [[190]]'])
        self.assertIn('p. 190', resposta)
        self.assertEqual(self.modelo.responder.await_count, 2)
        self.assertIn('Segunda conferência', self.pedido[-1]['content'])
        self.assertNotIn('não existe', await self.perguntar(q, ['[[BUSCAR]]','Essa regra não existe no livro.']))

    async def test_imagem_nao_reenviada(self):
        foto = [{'inlineData':{'mimeType':'image/jpeg','data':'bytes'}}]
        fala = await self.perguntar('Quanto vou gastar?', ['4 pilhas de reserva\n1 mochila', '¥7.000 [[276]]'], foto)
        self.assertIn('p. 276',fala)
        self.assertIn('¥7.000', self.pedido[-1]['content'])
        self.assertNotIn('midias',self.pedido[-1])
        self.assertTrue(all(c.kwargs['so_pagos'] for c in self.modelo.responder.await_args_list))
        self.assertIn('quantidades', await self.perguntar('Quanto vou gastar?', ['ILEGIVEL'], foto))
        self.assertEqual(self.modelo.responder.await_count,1)

    async def test_cancelamento(self):
        self.assertEqual(await self.perguntar('Kokusen?', [], ativo=lambda:False),'')
        self.modelo.responder.assert_not_called()
