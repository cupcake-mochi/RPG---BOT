"""Origens próprias. Mesmo mapa e CSV dos testes da ficha de 30/11."""
import unittest
from copy import deepcopy

from closure_bot.ficha_nova.conferencia import _especializacoes_ativas, conferir_nova
from closure_bot.ficha_nova.leitor import CORPORAL, SEM_ENERGIA, de_abas, origem_efetiva
from closure_bot.ficha_nova.registros import Bonus
from test_ficha_nova_conferencia import REF, cheia
from test_ficha_nova_registros import com


def cadastro(base, rota="Fundamento", nome="Retorno", numero=25):
    prefixo = f"cadastro.{numero}."
    return {"origem": nome, prefixo + "tipo": "Origem", prefixo + "nome": nome,
            prefixo + "rotulo.5": "Rota", prefixo + "campo.5": rota,
            prefixo + "rotulo.6": "Base do livro", prefixo + "campo.6": base,
            prefixo + "situacao": "", prefixo + "visto": "FALSE"}


class OrigensProprias(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.abas = cheia()

    def ler(self, valores):
        return de_abas(com(valores, deepcopy(self.abas)))

    def test_especialidade_antiga_com_duas_vidas_e_nivel(self):
        dados = {**cadastro("Encarnado", nome="Retorno · Sem Técnica"),
                 "origem.marcante": "Duas Vidas", "origem.menor_2": "Especialidade Antiga",
                 "pericia.acrobacia.especialista": "TRUE", "pericia.atletismo.bonus": "6"}
        lida = self.ler(dados)
        self.assertEqual(origem_efetiva(lida.ficha).base, "Encarnado")
        self.assertFalse(_especializacoes_ativas(lida.ficha, 9, Bonus()))
        self.assertTrue(_especializacoes_ativas(lida.ficha, 10, Bonus()))
        resultado = conferir_nova(lida, REF)
        self.assertNotIn("pericia.atletismo:", str(resultado.nao_conferido))
        self.assertTrue(any(p.campo == "origem" and "Retorno" in p.encontrado for p in resultado.pendencias))
        self.assertEqual(lida.ficha["origem"].valor, "Retorno · Sem Técnica")
        for chave, valor in (("origem.marcante", ""), ("cadastro.25.campo.6", "Nenhuma"),
                             ("cadastro.25.rotulo.6", "Propriedade 3"), ("cadastro.25.tipo", "Menor"),
                             ("cadastro.25.situacao", "Origem inválida"), ("cadastro.25.situacao", "#REF!"),
                             ("origem", "Outra"), ("origem", "Latente")):
            with self.subTest(chave=chave, valor=valor):
                f = self.ler({**dados, chave: valor}).ficha
                self.assertFalse(_especializacoes_ativas(f, 10, Bonus()))

    def test_rota_sem_energia_e_carga_sao_independentes(self):
        for base, limite in ((SEM_ENERGIA, "13"), ("Nenhuma", "11")):
            lida = self.ler({**cadastro(base, "Técnica Marcial sem energia"),
                             "origem.menor_1": "Porte Incomum", "carga": "7,1 de " + limite,
                             "pericia.sentir_energia.bonus": "—", "pericia.sentir_energia.treino": "TRUE"})
            self.assertEqual(lida.ficha["pericia.sentir_energia.bonus"].valor, "")
            self.assertEqual(lida.ficha["pericia.sentir_energia.treino"].valor, 1)
            self.assertIn("Carga 7,1 de " + limite, conferir_nova(lida, REF).conferidos)
        f = self.ler({**cadastro("Híbrido", numero=1), "origem.menor_1": "Bolsa Orgânica",
                      "carga": "7,1 de 13", "pericia.sentir_energia.bonus": "—"})
        self.assertIn("pericia.sentir_energia.bonus", f.invalidos)
        self.assertIn("Carga 7,1 de 13", conferir_nova(f, REF).conferidos)

    def test_nucleo_dependente_dois_marcos_e_essencia_tres(self):
        dados = {**cadastro("Corpo Amaldiçoado"), "origem.menor_1": "Núcleo Dependente",
                 "atributo.essencia.base": "3", "atributo.essencia.total": "3", "energia_max": "55", "integridade_max": "0"}
        r = conferir_nova(self.ler(dados), REF)
        self.assertIn("PE 55 (com bônus)", r.conferidos)
        self.assertIn("Integridade 0 (pela Origem)", r.conferidos)
        r = conferir_nova(self.ler({**dados, "cadastro.25.campo.6": "Nenhuma"}), REF)
        self.assertTrue({"energia_max", "integridade_max"} <= {p.campo for p in r.pendencias})

    def test_restricao_corporal_metade_da_vida_apos_bonus_e_defesa_zero(self):
        dados = {**cadastro(CORPORAL), "origem.marcante": "Corpo Quebradiço", "origem.menor_2": "Reserva Excedente",
                 "defesa": "0", "energia_max": "52", "vida_max": "37", "efeito.6.ligado": "TRUE",
                 "efeito.6.caixa": "Vida máxima", "efeito.6.como": "somar", "efeito.6.valor": "1",
                 "efeito.6.tipo_de_fonte": "Item", "efeito.6.fonte": "Teste"}
        r = conferir_nova(self.ler(dados), REF)
        self.assertIn("PE 52 (com bônus)", r.conferidos)
        self.assertIn("Vida 37 (pela Origem)", r.conferidos)
        self.assertIn("Defesa 0 (pela Origem)", r.conferidos)
        r = conferir_nova(self.ler({**dados, "efeito.6.como": "trocar por", "efeito.6.valor": "55", "vida_max": "55"}), REF)
        self.assertNotIn("vida_max", {p.campo for p in r.pendencias})

    def test_casco_so_na_rota_e_com_requisitos(self):
        dados = {**cadastro("Nenhuma", "Técnica Marcial sem energia"), "atributo.constituicao.base": "4",
                 "atributo.constituicao.total": "4", "refino.valor": "7", "aptidao.12.nome": "Casco",
                 "vida_max": "98", "tr.vigor.bonus": "7"}
        r = conferir_nova(self.ler(dados), REF)
        self.assertIn("Vida 98 (com bônus)", r.conferidos)
        self.assertNotIn("tr.vigor:", str(r.nao_conferido))
        for chave, valor in (("refino.valor", "6"), ("cadastro.25.campo.5", "Fundamento")):
            r = conferir_nova(self.ler({**dados, chave: valor}), REF)
            self.assertIn("vida_max", {p.campo for p in r.pendencias})
            self.assertIn("tr.vigor:", str(r.nao_conferido))
