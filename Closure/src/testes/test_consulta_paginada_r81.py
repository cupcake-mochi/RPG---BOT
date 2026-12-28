"""Regressões das Guias nas perguntas do Era e na consulta por página."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from closure_bot.consulta_livro import consultar, finalizar, responder
from closure_bot.fontes_resposta import renderizar, limpar_contexto
from closure_bot.indice_livro import indice, normal
from closure_bot.contas_livro import calcular, medida


class ConsultaR81(unittest.TestCase):
    def test_todo_pdf_e_todas_secoes(self):
        i = indice()
        self.assertEqual(set(i.mapa), set(i.secoes))
        self.assertEqual(len(i.secoes), 617)
        self.assertTrue(all(i.mapa.values()))
        self.assertEqual(len(i.paginas), 592)
        for n, pagina in i.paginas.items():
            with self.subTest(n=n):
                self.assertTrue(pagina.strip())
                self.assertEqual(consultar(f'O que diz a página {n}?', '').paginas[n], pagina)

    def test_titulo_longo_vence_homonimo(self):
        for nome in ('Eco de Remodelagem', 'Eco de Modulação'):
            c = consultar('Como funciona '+nome+'?', '[Livro, âncora catalogo--cat-passivas-2-recursos]')
            self.assertEqual(next(iter(c.paginas)),186)
            self.assertIn(nome, c.paginas[186])
        self.assertIn(125, consultar('Quais origens permitem Sem Técnica?', '').paginas)

    def test_conversa(self):
        self.assertIsNone(consultar('Bom dia pessoal!', ''))
        self.assertIn(552, consultar('Me refiro a como pegar expansão nela?', '', 'domada').paginas)
        self.assertNotIn('kokusen', consultar('É possível pro Vanguarda?', '', 'kokusen').texto)
        self.assertIn(93, consultar('No meu caso sou um Receptáculo de Coexistência', '', 'aptidão por refino').paginas)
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
        self.assertEqual(finalizar('[[L186|Cada novo Eco substitui o anterior]] Cada novo Eco substitui o anterior.', c, 'pt-BR'),
                         'R82 · p. 186 — Cada novo Eco substitui o anterior.')
        for invalida in ('Texto [[186, 999]]', 'Texto [[999]]', '[[L186|fato inventado]] Texto',
                         '[[L999|Cada novo Eco substitui o anterior]] Texto', '[[L186]] Texto'):
            self.assertIsNone(renderizar(invalida, c))
        self.assertNotIn('BUSCAR', finalizar('[[BUSCAR]]', c, 'pt-BR'))

    def test_capitulo_e_indice(self):
        for q, alvo in [('no capítulo Fundamento, como funciona Formas?', {328,329}),
                        ('no capítulo Índice, como funciona Índice de assuntos?', {587,588}),
                        ('no índice do livro onde estão ruptura e sangra?', {589,437,399}),
                        ('onde acho versado e vida temporária no índice do livro?', {590,143,62})]:
            with self.subTest(q=q):
                self.assertLessEqual(alvo, set(consultar(q,'').paginas))

    def test_mistas(self):
        c = consultar('como subir de grau pelo livro e pelo Era?', '', era=True)
        self.assertTrue(c.comparar)
        i = next(i for i,t in enumerate(c.era,1) if 'promoção de grau' in t.lower())
        livro = '[[L306|O mestre ou a guilda comunica a promoção]] A guilda ou o mestre comunica a promoção.'
        era = f'[[E{i}]] Normalmente começa com uma recomendação.'
        nota = '[[NOTA]] Não localizei uma via exclusiva nos trechos consultados.'
        s = renderizar('\n'.join([era,livro,nota]),c)
        self.assertTrue(s.startswith('Era · '))
        self.assertEqual(s.count('p. 306'),1)
        self.assertIn('R82 · p. 306 — A guilda',s)
        self.assertIn('Observação — Não localizei',s)
        recuperada = finalizar(livro+' Não exige indicação de jogador.\n'+era,c,'pt-BR')
        self.assertIn('“O mestre ou a guilda comunica a promoção e anota o novo Grau junto com o feito que a motivou.”',recuperada)
        self.assertNotIn('indicação de jogador',recuperada)
        for errado in (livro,era, livro+' No Era é obrigatório.\n'+era,
                       livro+' Exige indicação de outro jogador.\n'+era,
                       livro+f'\n[[E{i}]] Exige recomendação.',livro+'\n'+era+' (p. 306)',
                       livro+'\n[[E999]] Errado.',livro+'\n'+era+' [[306]]'):
            self.assertIsNone(renderizar(errado,c))

    def test_proveniencia_fora_de_patentes(self):
        c = consultar('xp pro nv 11 pelo livro e pelo era?', '', era=True)
        self.assertTrue(c.comparar)
        i = next(i for i,t in enumerate(c.era.values(),1) if '700' in t)
        s = renderizar(f'[[L296|8 a 10 | 700]] São 700 XP.\n[[E{i}]] São 700 XP.',c)
        self.assertIn('R82 · p. 296 — São 700 XP.\n\nEra · ',s)
        self.assertNotIn('p. 296',s.split('Era · ')[1])
        self.assertIsNone(renderizar(f'[[L296|8 a 10 | 700]] Ganha XP enquanto aguarda promoção.\n[[E{i}]] São 700 XP.',c))
        self.assertFalse(consultar('xp pro nv 11 pelo livro?', '', era=True).era)
        self.assertFalse(consultar('xp pro nv 11 pelo era?', '', era=False).era)
        self.assertEqual(limpar_contexto('[Fontes da Era da Revolução: x]\n800\n[Mensagem]800'),
                         '[Mensagem]800')


class Conversa(unittest.IsolatedAsyncioTestCase):
    async def perguntar(self, q, falas, partes=None, ativo=lambda: True):
        self.modelo = SimpleNamespace(responder=AsyncMock(side_effect=[SimpleNamespace(texto=t) for t in falas]))
        self.pedido = [{'role':'user','content':'perfil'}, {'role':'user','content':q,'midias':partes or []}]
        return await responder(self.modelo,self.pedido,q,'',True,False,'pt-BR',ativo,persona='kaltsit',gatilho='teste')

    async def test_segunda_busca(self):
        q = 'Como funciona o Eco de Remodelagem?'
        resposta = await self.perguntar(q, ['O livro não traz essa regra.',
            '[[L186|só deixa de pagar os PE adicionais de Remodelar]] Só dispensa os PE adicionais.'])
        self.assertIn('p. 186', resposta)
        self.assertEqual(self.modelo.responder.await_count, 2)
        self.assertIn('Segunda conferência', self.pedido[-1]['content'])
        self.assertNotIn('não existe', await self.perguntar(q, ['[[BUSCAR]]','Essa regra não existe no livro.']))

    async def test_imagem_nao_reenviada(self):
        foto = [{'inlineData':{'mimeType':'image/jpeg','data':'bytes'}}]
        fala = await self.perguntar('Quanto vou gastar?', ['4 pilhas de reserva\n1 mochila', '[[L274|Pilhas de reserva]] ¥7.000'], foto)
        self.assertIn('p. 274',fala)
        self.assertIn('¥7.000', self.pedido[-1]['content'])
        self.assertNotIn('midias',self.pedido[-1])
        self.assertTrue(all(c.kwargs['so_pagos'] for c in self.modelo.responder.await_args_list))
        self.assertIn('quantidades', await self.perguntar('Quanto vou gastar?', ['ILEGIVEL'], foto))
        self.assertEqual(self.modelo.responder.await_count,1)

    async def test_cancelamento(self):
        self.assertEqual(await self.perguntar('Kokusen?', [], ativo=lambda:False),'')
        self.modelo.responder.assert_not_called()
