"""O voto do iniciante (Ficha---RPG-JJK, 28/11/2026): a caixinha da FICHA AMALDIÇOADA sai na ANALISE como
`aptidao.voto_iniciante` (1 ou 0), no fim da aba. Marcada, o Domínio Simples vale com Refino 4 (R68, Domínio Simples:
"Refino 5, ou Refino 4 com o voto do iniciante"). Ficha mais velha, sem a chave, segue como sem o voto."""
import unittest

from closure_bot.ficha_corretor import conferir
from closure_bot.ficha_leitor import Campo
from test_b47_integracao import trocar
from test_r53 import REF, completa_r53
from test_ritual_tecnica import avisos_tecnica

VOTO = 'aptidao.voto_iniciante'
REFINO = 'Aptidão 1: nível ou Refino/Lapidação insuficiente'


def dominio(nivel, voto=None):
    f = completa_r53()
    trocar(f, nivel=nivel, aptidao__1='Domínio Simples')
    if voto is not None:
        f[VOTO] = Campo(voto, "'FICHA AMALDIÇOADA'!T439", 'entrada')
    return f


def refino(f):
    _, _, r = avisos_tecnica(f)
    return [p.esperado for p in r.problemas if p.esperado == REFINO]


class VotoDoIniciante(unittest.TestCase):
    def test_refino_4_sem_o_voto_continua_recusado(self):
        self.assertEqual(refino(dominio(14)), [REFINO])
        self.assertEqual(refino(dominio(14, 0)), [REFINO])

    def test_refino_4_com_o_voto_vale(self):
        for nivel in (14, 17):
            self.assertEqual(refino(dominio(nivel, 1)), [], nivel)

    def test_o_voto_nao_baixa_abaixo_do_refino_4(self):
        self.assertEqual(refino(dominio(10, 1)), [REFINO])

    def test_a_chave_e_reconhecida(self):
        r = conferir(dominio(14, 1), REF)
        self.assertFalse([n for n in r.nao_conferido if VOTO in n], r.nao_conferido)

    def test_ficha_sem_a_chave_nao_fica_incompleta(self):
        f = dominio(14)
        self.assertNotIn(VOTO, f)
        r = conferir(f, REF)
        self.assertFalse([n for n in r.nao_conferido if 'Exportação incompleta' in n])


if __name__ == '__main__':
    unittest.main()
