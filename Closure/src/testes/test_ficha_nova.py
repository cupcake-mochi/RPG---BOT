"""Ficha nova (30/11/2026): mapa de células com rótulo. As fixtures são as abas da oficial limpa, em CSV."""
import asyncio
import copy
import csv
import os
import random
import unittest
from pathlib import Path

from closure_bot.ficha_leitor import FichaIlegivel
from closure_bot.ficha_nova import leitor
from closure_bot.ficha_nova.leitor import converter, de_abas, de_link_novo, mapa, posicao

PASTA = Path(__file__).parent / "fixtures" / "ficha_nova"
OFICIAL = "https://docs.google.com/spreadsheets/d/10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI/edit"


def abas():
    saida = {}
    for nome in mapa()["abas"]:
        with (PASTA / f"{nome}.csv").open(encoding="utf-8", newline="") as f:
            saida[nome] = list(csv.reader(f))
    return saida


def por(a, aba, celula, valor):
    l, c = posicao(celula)
    while len(a[aba]) <= l:
        a[aba].append([])
    a[aba][l] += [""] * (c + 1 - len(a[aba][l]))
    a[aba][l][c] = valor
    return a


CAMPOS = {c["chave"]: c for c in mapa()["campos"]}
AMOSTRA = {"texto": "Texto {i}", "inteiro": "{i}", "numero": "{i},5", "rolagem": "d20 + {i}", "metros": "{i} metros", "dinheiro": "¥ {i}.000", "caixa": "TRUE"}


class Mapa(unittest.TestCase):
    def test_sem_celula_nem_chave_repetida_e_rotulo_sempre_preenchido(self):
        campos = mapa()["campos"]
        self.assertEqual(len({c["chave"] for c in campos}), len(campos))
        self.assertEqual(len({(c["aba"], c["celula"]) for c in campos}), len(campos))
        self.assertTrue(all(c["provas"] and all(c["provas"].values()) and c["celula"] not in c["provas"] for c in campos))
        self.assertEqual(sum(k.startswith("pericia.") and k.endswith(".treino") for k in CAMPOS), 23)
        self.assertEqual(sum(k.startswith("oficio.") and k.endswith(".treino") for k in CAMPOS), 11)
        self.assertEqual(sum(k.startswith(("treino_arma.", "treino_grupo.")) for k in CAMPOS), 65)

    def test_oficial_limpa(self):
        r = de_abas(abas())
        self.assertEqual((r.recusados, r.invalidos, r.erros_da_ficha), ({}, {}, {}))
        f = {k: c.valor for k, c in r.ficha.items()}
        # A Miwa é só o exemplo da capa: ficha vazia não tem nome, Grau, Caminho nem atributo.
        for k in ("nome", "grau", "caminho", "origem", "atributo.forca.base", "vida_max"):
            self.assertEqual(f[k], "", k)
        self.assertEqual((f["nivel"], f["xp"], f["integridade_max"], f["defesa"], f["protecao"]), (2, 0, 25, 11, 1))
        self.assertEqual((f["bloqueio"], f["corpo_a_corpo"], f["iniciativa"], f["deslocamento"]), ("2d10 + 0", "d20 + 1", "d20", 9))
        self.assertEqual((f["em_uso.principal"], f["em_uso.vestindo"], f["ienes.saldo"]), ("Soco", "Traje 1", 0))
        self.assertNotIn("Kasumi Miwa", [c.valor for c in r.ficha.values()])

    def test_cada_campo_le_a_propria_celula(self):
        """Um valor diferente em cada célula: ler a vizinha aparece na hora."""
        a, esperado = abas(), {}
        for i, c in enumerate(mapa()["campos"], 1):
            if c["chave"] in ("nivel", "xp", "xp.nivel", "xp.total"):
                continue
            bruto = AMOSTRA[c["tipo"]].format(i=i)
            por(a, c["aba"], c["celula"], bruto)
            esperado[c["chave"]] = converter(bruto, c["tipo"])
        f = de_abas(a).ficha
        self.assertEqual({k: f[k].valor for k in esperado}, esperado)

    def test_caixas_uma_por_uma(self):
        for c in (c for c in mapa()["campos"] if c["tipo"] == "caixa"):
            marcadas = {k for k, v in de_abas(por(abas(), c["aba"], c["celula"], "TRUE")).ficha.items()
                        if CAMPOS.get(k, {}).get("tipo") == "caixa" and v.valor == 1}
            self.assertEqual(marcadas, {c["chave"]})


class Recusa(unittest.TestCase):
    def test_todo_rotulo_trocado_derruba_o_bloco_ou_a_ficha(self):
        ancoras = {(a, c) for a, m in mapa()["ancoras"].items() for c in m}
        for aba, celula in sorted({(c["aba"], p) for c in mapa()["campos"] for p in c["provas"]}):
            a = por(abas(), aba, celula, "Outra coisa")
            if (aba, celula) in ancoras:
                with self.assertRaises(FichaIlegivel, msg=(aba, celula)):
                    de_abas(a)
                continue
            r = de_abas(a)
            for c in mapa()["campos"]:
                if c["aba"] == aba and celula in c["provas"]:
                    self.assertIn(c["bloco"], r.recusados)
                    self.assertNotIn(c["chave"], r.ficha)

    def test_linha_inserida_ou_apagada_nunca_muda_valor_em_silencio(self):
        base = {k: c.valor for k, c in de_abas(abas()).ficha.items()}
        for aba in mapa()["abas"]:
            for n in range(len(abas()[aba])):
                for acao in ("inserir", "apagar"):
                    a = abas()
                    a[aba].insert(n, []) if acao == "inserir" else a[aba].pop(n)
                    try:
                        r = de_abas(a)
                    except FichaIlegivel:
                        continue
                    for k, c in r.ficha.items():
                        self.assertEqual(c.valor, base[k], (aba, n, acao, k))

    def test_coluna_inserida(self):
        base = {k: c.valor for k, c in de_abas(abas()).ficha.items()}
        for aba in mapa()["abas"]:
            for n in range(0, 80):
                a = abas()
                for l in a[aba]:
                    if len(l) > n:
                        l.insert(n, "")
                try:
                    r = de_abas(a)
                except FichaIlegivel:
                    continue
                for k, c in r.ficha.items():
                    self.assertEqual(c.valor, base[k], (aba, n, k))

    def test_embaralhar_linhas(self):
        sorteio = random.Random(30112026)
        for _ in range(30):
            a = abas()
            for aba in a:
                sorteio.shuffle(a[aba])
            with self.assertRaises(FichaIlegivel):
                de_abas(a)

    def test_outra_planilha(self):
        with self.assertRaisesRegex(FichaIlegivel, "não reconheci"):
            de_abas({"principal": [["a", "b"]], "pessoal": [], "missoes": []})

    def test_abas_trocadas_entre_si(self):
        a = abas()
        a["principal"], a["pessoal"] = a["pessoal"], a["principal"]
        with self.assertRaises(FichaIlegivel):
            de_abas(a)

    def test_tipo_errado_nao_vira_valor(self):
        r = de_abas(por(abas(), "principal", "AQ33", "três"))
        self.assertIn("atributo.forca.base", r.invalidos)
        self.assertNotIn("atributo.forca.base", r.ficha)
        self.assertIn("pericia.atletismo.treino", de_abas(por(abas(), "principal", "M10", "x")).invalidos)

    def test_erro_de_formula_e_da_ficha_e_nao_do_jogador(self):
        r = de_abas(por(abas(), "principal", "CB23", "#REF!"))
        self.assertIn("defesa", r.erros_da_ficha)
        self.assertNotIn("defesa", r.ficha)

    def test_abas_que_nao_batem_entre_si(self):
        with self.assertRaisesRegex(FichaIlegivel, "não batem"):
            de_abas(por(abas(), "missoes", "F5", "3"))

    def test_marcos_so_ate_o_nivel(self):
        a = abas()
        for celula, valor in (("BP6", "10"), ("BL59", "Corpo"), ("BL60", "Refino"), ("BL61", "Corpo")):
            por(a, "principal", celula, valor)
        f = de_abas(por(a, "missoes", "F5", "10")).ficha
        self.assertEqual([f["marco." + k].valor for k in ("corpo", "refino", "leque")], [1, 1, 0])


class Tipos(unittest.TestCase):
    def test_converter(self):
        for texto, tipo, valor in (("d20 − 1", "rolagem", "d20 - 1"), ("+1", "rolagem", 1), ("9 metros", "metros", 9), ("4,5 m", "metros", 4.5),
                                   ("¥ 150.000", "dinheiro", 150000), ("¥ -50", "dinheiro", -50), ("−2", "inteiro", -2), ("", "inteiro", ""),
                                   ("VERDADEIRO", "caixa", 1), ("007", "texto", "007")):
            self.assertEqual(converter(texto, tipo), valor)
        for texto, tipo in (("", "caixa"), ("1,5", "inteiro"), ("Defesa", "rolagem"), ("9", "metros"), ("abc", "dinheiro")):
            with self.assertRaises(ValueError, msg=(texto, tipo)):
                converter(texto, tipo)


class _Resposta:
    def __init__(self, status, corpo):
        self.status, self._corpo, self.content = status, corpo, self

    async def iter_chunked(self, _n):
        yield self._corpo

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class _Sessao:
    """Google de mentira: gid -> (status, corpo)."""
    def __init__(self, respostas):
        self.respostas, self.pedidos = respostas, []

    def get(self, url):
        self.pedidos.append(url)
        return _Resposta(*self.respostas[int(url.rsplit("=", 1)[1])])


class Link(unittest.TestCase):
    def ler(self, trocas=None):
        respostas = {a["gid"]: (200, (PASTA / f"{n}.csv").read_bytes()) for n, a in mapa()["abas"].items()}
        respostas.update(trocas or {})
        s = _Sessao(respostas)
        return asyncio.run(de_link_novo(OFICIAL, sessao=s)), s

    def test_usa_export_por_gid_e_nunca_gviz(self):
        r, s = self.ler()
        self.assertEqual(r.ficha["nivel"].valor, 2)
        self.assertTrue(all("/export?format=csv&gid=" in u and "gviz" not in u for u in s.pedidos))

    def test_ficha_antiga_devolve_none(self):
        self.assertIsNone(self.ler({a["gid"]: (400, b"") for a in mapa()["abas"].values()})[0])

    def test_aba_apagada(self):
        with self.assertRaisesRegex(FichaIlegivel, "Missões e XP"):
            self.ler({815140: (400, b"")})

    def test_link_fechado(self):
        for resposta in ((401, b""), (403, b""), (200, b"<!DOCTYPE html><html>login</html>")):
            with self.assertRaisesRegex(FichaIlegivel, "não está aberta"):
                self.ler({811202: resposta})

    def test_aba_gigante(self):
        with self.assertRaisesRegex(FichaIlegivel, "grande demais"):
            self.ler({811202: (200, b"x" * (leitor.LIMITE_BYTES + 1))})

    @unittest.skipUnless(os.environ.get("FICHA_ONLINE") == "1", "só com FICHA_ONLINE=1")
    def test_oficial_de_verdade(self):
        r = asyncio.run(de_link_novo(OFICIAL))
        self.assertEqual((r.recusados, r.invalidos, r.erros_da_ficha), ({}, {}, {}))


if __name__ == "__main__":
    unittest.main()
