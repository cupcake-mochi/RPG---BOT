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
    def test_excesso_suspende_especializacoes_ate_receber_vaga_valida(self):
        a = por(cheia(), "principal", "Y11", "TRUE")
        por(a, "principal", "AF10", "5")
        self.assertNotIn("pericia.atletismo:", str(conferir(a).nao_conferido))
        for k, v in {"C16": "TRUE", "D16": "Especialização extra", "G16": "somar", "I16": "1",
                     "L16": "Item", "N16": "Medalha"}.items():
            por(a, "configuracoes", k, v)
        por(a, "principal", "AF10", "6")
        self.assertNotIn("pericia.atletismo:", str(conferir(a).nao_conferido))
        por(a, "configuracoes", "N16", "")
        self.assertIn("pericia.atletismo:", str(conferir(a).nao_conferido))
        por(a, "principal", "AH6", "Encarnado")
        por(a, "pessoal", "C60", "Duas Vidas")
        por(a, "pessoal", "C106", "Especialidade Antiga")
        self.assertNotIn("pericia.atletismo:", str(conferir(a).nao_conferido))

    def test_atributo_ausente_afeta_so_a_rolagem(self):
        r = de_abas(por(cheia(), "principal", "CB29", "Escolha atributo"))
        self.assertFalse(r.recusados)
        self.assertEqual(set(r.invalidos), {"corpo_a_corpo"})
        self.assertIn("a_distancia", r.ficha)

    def test_sentir_energia_indisponivel_preserva_a_escolha_para_revisao(self):
        a = por(cheia(), "principal", "AF26", "—")
        bonus = "pericia.sentir_energia.bonus"
        self.assertIn(bonus, de_abas(a).invalidos)
        por(a, "principal", "AH6", "Restrição Celestial · Sem Energia")
        por(a, "principal", "M26", "TRUE")
        aviso = "Sem Energia impede Sentir Energia. Desmarque Treinado e Especialista."
        por(a, "principal", "C34", aviso)
        r = de_abas(a)
        self.assertFalse(r.invalidos)
        self.assertEqual(r.ficha[bonus].valor, "")
        self.assertEqual(r.ficha["pericia.sentir_energia.treino"].valor, 1)
        conferida = conferir_nova(r, REF)
        self.assertIn(aviso, str(conferida.pendencias + conferida.problemas))

    def test_valores_digitados_na_copia(self):
        r = de_abas(cheia())
        self.assertEqual((r.recusados, r.invalidos, r.erros_da_ficha), ({}, {}, {}))
        f = {k: c.valor for k, c in r.ficha.items()}
        esperado = {"nome": "Teste do Bot", "caminho": "Guia", "trilha": "Analista", "origem": "Latente", "grau": "Grau 4", "nivel": 10, "xp": 4125,
                    "xp.anterior": 3700, "atributo.forca.base": 3, "atributo.destreza.base": 3, "atributo.constituicao.base": 2,
                    "atributo.inteligencia.base": 2, "atributo.essencia.base": 1, "atributo.destreza.corpo": 1, "atributo.destreza.total": 4,
                    "pericia.acrobacia.ajuste": 2, "pericia.atletismo.especialista": 1, "pericia.historia.treino": 0, "oficio.arrombamento.treino": 1,
                    "oficio.herbalismo.treino": 0, "tr.vigor.treino": 1, "tr.espirito.treino": 1, "tr.fisico.treino": 0, "vida_max": 73,
                    "energia_max": 50, "integridade_max": 74, "defesa": 16, "protecao": 1, "bloqueio": "2d10 + 5", "cd_de_feitico": 11,
                    "maestria": 2, "marco_nivel.6.escolha": "Corpo", "marco_nivel.6.detalhe": "Destreza", "marco_nivel.10.escolha": "Refino",
                    "marco.corpo": 1, "marco.refino": 1, "marcos.escolhidos": 2}
        self.assertEqual({k: f[k] for k in esperado}, esperado)
        self.assertEqual(sum(v for k, v in f.items() if k.startswith("pericia.") and k.endswith(".treino")), 9)

    def test_amaldicoada_e_invocacoes_digitadas_na_copia(self):
        r = de_abas(cheia())
        self.assertEqual(r.nao_criados, {f"invocação {n:02}" for n in range(9, 17)})  # a caixinha criou 05 a 08
        f = {k: c.valor for k, c in r.ficha.items()}
        esperado = {"tecnica.nome": "Técnica do Teste", "tecnica.regra": "Regra do teste", "tecnica.rota": "Fundamento", "tecnica.cd": 11,
                    "familia.alcance": "Livre", "familia.area": "Fechada", "familia.amparo": "Neutra", "orcamento.maior_classe": 3, "orcamento.espacos": 9,
                    "orcamento.feiticos": 3, "refino.valor": 4, "refino.voto": 1, "aptidao.1.nome": "Domínio Simples", "aptidao.2.nome": "",
                    "dominio.degrau": "Completa", "tecnica_maxima.nome": "Golpe Final", "tecnica_maxima.dano": 1, "tecnica_maxima.cura": 0,
                    "liberacao.1.nome": "Máxima Teste", "liberacao.1.pe": "14 PE", "classe0.1.nome": "Faísca", "classe0.1.dano": "3d8",
                    "talento.1.nome": "Talento Inventado", "pacto.1.nome": "Pacto Um", "pacto.1.tipo": "Permanente", "pacto.1.alvo": "A energia",
                    "feitico.1.nome": "Lâmina de Teste", "feitico.1.classe": 2, "feitico.1.dano": "4d8", "feitico.1.pe": "6 PE", "feitico.1.alcance": "9 m",
                    "feitico.1.funcao": "Dano", "feitico.1.melhoria.1": "Passo", "feitico.1.melhoria.1.peso": "Leve", "feitico.1.restricao.1": "Parado",
                    "feitico.2.nome": "Feitiço Impossível", "feitico.2.classe": 7, "feitico.36.nome": "Último Feitiço", "feitico.3.nome": "",
                    "invocacao.1.nome": "Rex", "invocacao.1.tipo": "Shikigami de técnica", "invocacao.1.atributo.forca.base": 3, "invocacao.1.vida_max": 52,
                    "invocacao.1.vida_atual": 20, "invocacao.1.pericia.atletismo.treino": 1, "invocacao.1.pericia.atletismo.bonus": 5,
                    "invocacao.1.tr.vigor.bonus": 4, "invocacao.1.familia.1": "Alcance", "invocacao.1.bas.1.nome": "Mordida", "invocacao.1.esp.1.nome": "Uivo",
                    "invocacao.1.esp.1.classe": 2, "invocacao.1.item.mao_1": "Colar", "invocacao.2.nome": "", "invocacao.4.nome": "Quarta",
                    "invocacao.5.nome": "Quinta", "invocacao.5.nivel": 10}
        self.assertEqual({k: f[k] for k in esperado}, esperado)

    def test_repassa_o_aviso_da_ficha_sem_reprovar(self):
        r = conferir(cheia())
        ditos = {p.campo: p.encontrado for p in r.pendencias if p.regra == "aviso_da_ficha"}
        self.assertEqual(ditos, {"Feitiço 02 (Feitiço Impossível)": "⚠ Classe 7: o nível 10 libera até a 3", "Espaços livres": "Revisar", "Pactos": "⚠ 1 de 0",
                                 "Domínio": "⚠ Nível 14 e refino 5 (você: 10 e 4)", "Talento 01": "“Talento Inventado” não está na lista de talentos"})
        self.assertIn("li 3 feitiço(s), 1 Liberação Máxima, 3 invocação(ões)", " ".join(r.nao_conferido))

    def test_cada_aviso_de_invocacao(self):
        for celula, valor, campo in (("O26", "9 / 5", "perícias treinadas"), ("X37", "12 / 11", "pontos de atributo"), ("Q39", "6,5 / 5", "Volume"),
                                     ("AB23", "4 + 0 de 3", "Especiais"), ("J16", "Aquisição · ⚠ não bate com o tipo", "aquisição"),
                                     ("S45", "Abertas 2 de 3 · Livres 0 de 1 · ⚠ Família repetida", "Famílias"), ("AB44", "2 / 1 · ⚠ repetido", "Talentos"),
                                     ("S70", "Melhorias 3 de 2 · Restrições 0 de 2 · ⚠ 3 Melhorias: aceita 2", "Especial 1"),
                                     ("O163", "Liberação máxima 1 · ⚠ nível 17", "Liberação Máxima 1")):
            r = conferir(por(cheia(), "invocacoes", celula, valor))
            self.assertIn(f"Invocação 01 (Rex) · {campo}", [p.campo for p in r.pendencias], celula)
            self.assertEqual(r.problemas, [], celula)

    def test_escolha_fora_da_faixa_mesmo_com_total_permitido(self):
        a = cheia()
        for cel, valor in (("AB25", "1"), ("AB26", "1"), ("X137", "Exemplo"),
                           ("X134", "Escolha da trilha 2 · ⚠ chega no nível 16 dela")):
            por(a, "invocacoes", cel, valor)
        r = conferir(a)
        self.assertIn("Escolha da trilha 2 ainda não liberada", [p.encontrado for p in r.pendencias])

    def test_cartao_sem_nome_e_aviso_leve(self):
        r = conferir(por(por(cheia(), "amaldicoada", "Q134", "Dê um nome"), "amaldicoada", "C152", "1 Melhoria sem peso"))
        self.assertIn(("Feitiço 03", "Dê um nome"), [(p.campo, p.encontrado) for p in r.pendencias])
        self.assertIn(("Feitiço 01 (Lâmina de Teste)", "1 Melhoria sem peso"), [(p.campo, p.encontrado) for p in r.notas])

    def test_aviso_com_erro_de_formula_nao_vira_tudo_certo(self):
        r = conferir(por(cheia(), "amaldicoada", "C152", "#REF!"))
        self.assertIn("feitico.1: não consegui ler o aviso da ficha", r.nao_conferido)

    def test_contas_batem_e_maestria_errada_nao_reprova(self):
        r = conferir(cheia())
        self.assertEqual(r.veredito, "pendente")
        self.assertEqual(r.problemas, [])
        for certo in ("Vida 73", "PE 50", "Integridade 74", "Proteção 1", "Defesa 16 (com bônus)", "Caminho Guia", "Origem Latente"):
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
