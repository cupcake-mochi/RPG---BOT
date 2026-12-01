"""Conferência da ficha nova contra uma cópia de teste preenchida (30/11/2026): Guia/Analista/Latente, nível 10."""
import asyncio
import csv
import types
import unittest
from pathlib import Path
from unittest import mock

from closure_bot.config import carregar
from closure_bot.ficha_corretor import Referencias
from closure_bot.ficha_nova.conferencia import FALTA_LER, conferir_nova
from closure_bot.ficha_nova.leitor import de_abas, mapa
from test_ficha_nova import PASTA, abas, por

REF = Referencias.do_livro(Path(__file__).resolve().parents[2] / "dados")


def cheia():
    saida = {}
    for nome in mapa()["abas"]:
        with (PASTA / "preenchida" / f"{nome}.csv").open(encoding="utf-8", newline="") as f:
            saida[nome] = list(csv.reader(f))
    return saida


def conferir(a):
    return conferir_nova(de_abas(a), REF)


class Preenchida(unittest.TestCase):
    def test_valores_digitados_na_copia(self):
        r = de_abas(cheia())
        self.assertEqual((r.recusados, r.invalidos, r.erros_da_ficha), ({}, {}, {}))
        f = {k: c.valor for k, c in r.ficha.items()}
        esperado = {"nome": "Teste do Bot", "caminho": "Guia", "trilha": "Analista", "origem": "Latente", "grau": "Grau 4", "nivel": 10, "xp": 3700,
                    "xp.anterior": 3700, "atributo.forca.base": 3, "atributo.destreza.base": 3, "atributo.constituicao.base": 2,
                    "atributo.inteligencia.base": 2, "atributo.essencia.base": 1, "atributo.destreza.corpo": 1, "atributo.destreza.total": 4,
                    "pericia.acrobacia.ajuste": 2, "pericia.atletismo.especialista": 1, "pericia.historia.treino": 0, "oficio.arrombamento.treino": 1,
                    "oficio.herbalismo.treino": 0, "tr.vigor.treino": 1, "tr.espirito.treino": 1, "tr.fisico.treino": 0, "vida_max": 73,
                    "energia_max": 50, "integridade_max": 74, "defesa": 15, "protecao": 1, "bloqueio": "2d10 + 4", "cd_de_feitico": 11,
                    "maestria": 2, "marco_nivel.6.escolha": "Corpo", "marco_nivel.6.detalhe": "Destreza", "marco_nivel.10.escolha": "Refino",
                    "marco.corpo": 1, "marco.refino": 1, "marcos.escolhidos": 2}
        self.assertEqual({k: f[k] for k in esperado}, esperado)
        self.assertEqual(sum(v for k, v in f.items() if k.startswith("pericia.") and k.endswith(".treino")), 9)

    def test_contas_batem_e_maestria_errada_nao_reprova(self):
        r = conferir(cheia())
        self.assertEqual(r.veredito, "pendente")
        self.assertEqual(r.problemas, [])
        for certo in ("Vida 73", "PE 50", "Integridade 74", "Proteção 1", "Defesa 15", "Caminho Guia", "Origem Latente"):
            self.assertIn(certo, r.conferidos)
        texto = " ".join(r.nao_conferido)
        self.assertIn("pericia.acrobacia: a ficha mostra 6, a conta dá 8", texto)
        self.assertNotIn("pericia.atletismo:", texto)  # a 1ª linha soma certo
        for falta in FALTA_LER:
            self.assertIn(falta, r.nao_conferido)

    def test_vazia_pede_escolhas_e_nunca_aprova(self):
        r = conferir(abas())
        self.assertEqual(r.veredito, "reprovada")
        self.assertEqual({p.campo for p in r.problemas}, {"caminho", "trilha", "origem"})

    def test_erros_de_preenchimento(self):
        for celula, valor, campo in (("C6", "Ninja", "caminho"), ("P6", "Muro", "trilha"), ("Y11", "TRUE", None), ("Y20", "TRUE", "pericia.hierarquia.especialista"),
                                     ("BL61", "Leque", "marco_nivel.14.escolha"), ("BL60", "Força", "marco_nivel.10.escolha")):
            r = conferir(por(cheia(), "principal", celula, valor))
            if campo is None:
                self.assertEqual(r.problemas, [])
            else:
                self.assertIn(campo, [p.campo for p in r.problemas], (celula, valor))
        self.assertIn("tr", [p.campo for p in conferir(por(cheia(), "principal", "AO43", "TRUE")).problemas])

    def test_total_adulterado_vira_pendencia(self):
        r = conferir(por(cheia(), "principal", "BM10", "99"))
        self.assertIn("vida_max", [p.campo for p in r.pendencias])
        self.assertNotIn("Vida 73", r.conferidos)

    def test_erro_de_formula_nao_culpa_o_jogador(self):
        r = conferir(por(cheia(), "principal", "CB23", "#REF!"))
        self.assertEqual(r.problemas, [])
        self.assertTrue(any("a própria ficha está com erro" in t for t in r.nao_conferido))

    def test_bloco_fora_do_lugar_nao_e_conferido(self):
        r = conferir(por(cheia(), "principal", "AX32", "outro"))
        self.assertTrue(any(t.startswith("atributos: não li nada") for t in r.nao_conferido))
        self.assertFalse(any(c.startswith("Vida") for c in r.conferidos))


class Chave(unittest.TestCase):
    def test_desligada_por_padrao(self):
        self.assertFalse(carregar(Path("nao-existe"), {}).le_ficha_nova(1))
        c = carregar(Path("nao-existe"), {"FICHA_NOVA": "11, 22"})
        self.assertEqual([c.le_ficha_nova(n) for n in (11, 22, 33, None)], [True, True, False, False])
        self.assertTrue(carregar(Path("nao-existe"), {"FICHA_NOVA": "todos"}).le_ficha_nova(None))
        for ruim in ("sim", "1,x", "0"):
            with self.assertRaises(ValueError):
                carregar(Path("nao-existe"), {"FICHA_NOVA": ruim})

    def test_comando_so_usa_o_leitor_novo_com_a_chave(self):
        try:
            from closure_bot.cogs import ficha as modulo
        except ImportError:  # pragma: no cover
            self.skipTest("sem discord.py")
        chamadas = []

        async def novo(link):
            chamadas.append("novo")
            return de_abas(cheia())

        async def antigo(self, link):
            chamadas.append("antigo")
            raise modulo.FichaIlegivel("parou no antigo")

        for ids, usuario, esperado in (("", 7, ["antigo"]), ("7", 8, ["antigo"]), ("7", 7, ["novo"])):
            chamadas.clear()
            cog = modulo.Ficha.__new__(modulo.Ficha)
            cog.bot = mock.Mock(config=carregar(Path("nao-existe"), {"FICHA_NOVA": ids}), manifesto=None)
            cog.bot.personas = {"closure": types.SimpleNamespace(nome="Closure", chave="closure")}
            cog.referencias, cog.campanhas = REF, Path("nao-existe")
            with mock.patch.object(modulo, "de_link_novo", novo), mock.patch.object(modulo.Ficha, "_ler_estavel", antigo), \
                    mock.patch.object(modulo, "de_plantao", lambda _: "closure"), mock.patch.object(modulo, "paginas", lambda r, *a: [r.veredito]), \
                    mock.patch("closure_bot.ficha_configuracao.carregar_campanha", lambda *a: (modulo.conferir_nova.__defaults__[0], None)):
                saida = asyncio.run(cog.analisar_fonte(link="https://docs.google.com/spreadsheets/d/" + "a" * 44, usuario=usuario))
            self.assertEqual(chamadas, esperado)
            self.assertEqual(saida, ["pendente"]) if esperado == ["novo"] else self.assertIn("parou no antigo", saida)


if __name__ == "__main__":
    unittest.main()
