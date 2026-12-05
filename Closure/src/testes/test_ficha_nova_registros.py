"""Missões, inventário e Configurações da ficha nova (01/12/2026), em cima da mesma cópia preenchida."""
import itertools
import unittest
from decimal import Decimal

from closure_bot.ficha_corretor import RegrasDaCampanha
from closure_bot.ficha_leitor import FichaIlegivel
from closure_bot.ficha_nova import registros
from closure_bot.ficha_nova.conferencia import conferir_nova
from closure_bot.ficha_nova.leitor import de_abas, mapa
from closure_bot.ficha_nova.registros import MISSAO_ADICIONAL, MISSAO_DESCONTO, MISSAO_XP, nivel_pelas_missoes, xp_da_missao
from test_ficha_nova import abas, por
from test_ficha_nova_conferencia import REF, cheia

ONDE = {}


def onde(chave):
    """Aba e célula de qualquer campo, inclusive os que nascem de molde."""
    if not ONDE:
        ONDE.update({c["chave"]: (c["aba"], c["celula"]) for c in mapa()["campos"]})
    return ONDE[chave]


def com(trocas, base=None):
    a = base or cheia()
    for chave, valor in trocas.items():
        por(a, *onde(chave), valor)
    return a


def conferir(trocas=None, base=None, regras=None):
    a = com(trocas or {}, base)
    return conferir_nova(de_abas(a), REF, regras) if regras else conferir_nova(de_abas(a), REF)


def ditos(r, inicio=""):
    return {p.campo: p.encontrado for p in r.notas + r.pendencias if p.campo.startswith(inicio)}


class Leitura(unittest.TestCase):
    def test_valores_digitados_na_copia(self):
        r = de_abas(cheia())
        self.assertEqual((r.recusados, r.invalidos, r.erros_da_ficha), ({}, {}, {}))
        f = {k: c.valor for k, c in r.ficha.items()}
        esperado = {"missoes.1.1.tipo": "Padrão", "missoes.1.1.xp": 100, "missoes.1.2.tipo": "Longa", "missoes.1.2.adicional": "1,50x",
                    "missoes.1.2.desconto": "3ª · 50%", "missoes.1.2.xp": 150, "missoes.1.3.desconto": "6ª · 6,25%", "missoes.1.3.xp": 0,
                    "missoes.1.4.nome": "", "missoes.1.4.xp": 75, "missoes.1.5.nome": "Só o nome", "missoes.1.5.xp": "",
                    "missoes.20.25.nome": "Missão Quinhentos", "missoes.20.25.xp": 100, "missoes.20.24.nome": "", "xp.total": 4125,
                    "em_uso.principal": "Katana", "equipavel.1.nome": "Katana", "equipavel_livre.1.nome": "Cajado do Teste", "equipavel_livre.1.volume": 1.5,
                    "item.1.nome": "Corda", "item.1.quantidade": 2, "item.12.nome": "Cantil", "item.12.quantidade": "", "item_livre.1.nome": "Diário",
                    "item_livre.1.volume": 0.2, "item_livre.20.nome": "Amuleto velho", "carga": "7,1 de 11", "carga.ajuste_limite": 1,
                    "efeito.1.ligado": 1, "efeito.1.caixa": "Defesa", "efeito.1.fonte": "Broche do teste", "efeito.4.ligado": 0, "efeito.5.caixa": "Limite de carga",
                    "efeito.30.ligado": 0, "regra.deslocamento_base.campanha": 12, "regra.xp.20.campanha": 1400, "regra.morrendo_insistir_1.campanha": 0.4,
                    "cadastro.1.nome": "Lança do Teste", "cadastro.1.visto": 1, "cadastro.2.visto": 0, "cadastro.25.nome": "Menor do Teste",
                    "caminho_proprio.nome": "Andarilho", "trilha_propria.nome": "Trilha do Vento", "forma_propria.2.nome": "Espiral",
                    "familia_propria.1.nome": "Família do Teste", "dano_proprio.10.nome": "Dano do Teste",
                    "aptidao_propria.10.nome": "Aptidão do Teste", "talento_proprio.10.nome": "Talento do Cadastro",
                    "tipo_entidade.10.nome": "Boneco do Teste", "talento_entidade.20.nome": "Talento de Boneco"}
        self.assertEqual({k: f[k] for k in esperado}, esperado)
        self.assertEqual(sum(k.endswith(".xp") and k.startswith("missoes.") for k in f), 500)

    def test_bloco_de_missoes_fora_do_lugar_nao_soma(self):
        a = cheia()
        prova = next(iter(next(c for c in mapa()["campos"] if c["chave"] == "missoes.20.25.nome")["provas"]))
        r = conferir_nova(de_abas(por(a, "missoes", prova, "outra coisa")), REF)
        self.assertIn("Missões: não refiz a soma, porque parte do caderno não foi lida", r.nao_conferido)
        self.assertFalse([c for c in r.conferidos if c.startswith(("XP ", "Nível "))])


class Missoes(unittest.TestCase):
    def test_tabela_inteira(self):
        fator = {"": 1, "3ª": Decimal("0.5"), "4ª": Decimal("0.25"), "5ª": Decimal("0.125"), "6ª": Decimal("0.0625"), "7ª ou mais": 0, "Falha": Decimal("0.5")}
        for tipo, extra, desconto in itertools.product(MISSAO_XP, MISSAO_ADICIONAL, MISSAO_DESCONTO):
            base = MISSAO_XP[tipo] * MISSAO_ADICIONAL[extra] * fator[desconto if desconto == "7ª ou mais" else desconto.split(" ")[0]]
            if desconto.endswith("· falha"):
                base /= 2
            self.assertEqual(xp_da_missao(tipo, extra, desconto), int(base) if int(base) >= 25 else 0, (tipo, extra, desconto))
        self.assertIsNone(xp_da_missao("Épica", "", ""))
        self.assertIsNone(xp_da_missao("Curta", "3x", ""))

    def test_um_nivel_por_missao_e_trava_do_20(self):
        custos = {n: 100 for n in range(1, 30)}
        self.assertEqual(nivel_pelas_missoes([], 0, 2, custos, None), 2)
        self.assertEqual(nivel_pelas_missoes([1000], 0, 2, custos, None), 3)      # sobra XP, sobe um só
        self.assertEqual(nivel_pelas_missoes([1000, 0], 0, 2, custos, None), 4)   # a próxima missão solta mais um
        self.assertEqual(nivel_pelas_missoes([50, 50], 0, 2, custos, None), 3)
        self.assertEqual(nivel_pelas_missoes([], 1000, 2, custos, None), 12)      # XP anterior entra inteiro
        self.assertEqual(nivel_pelas_missoes([100] * 25, 0, 2, custos, None), 20)
        self.assertEqual(nivel_pelas_missoes([100] * 20, 0, 2, custos, 20), 22)   # feito depois: o guardado sai de uma vez
        self.assertEqual(nivel_pelas_missoes([100] * 20, 0, 2, custos, 5), 22)    # feito antes do 20
        self.assertEqual(nivel_pelas_missoes([100] * 60, 0, 2, custos, 18), 30)

    def test_xp_adulterado(self):
        r = conferir({"missoes.1.1.xp": "900"})
        self.assertEqual(ditos(r, "Missão 001"), {next(iter(ditos(r, "Missão 001"))): "está com 900, a conta dá 100"})
        self.assertIn("está 4125, a soma das missões com o XP anterior dá 4925", ditos(r)["XP total"])
        self.assertEqual(r.problemas, [])
        r = conferir({"xp.anterior": "0"})
        self.assertIn("XP total", ditos(r))

    def test_nivel_adulterado(self):
        a = cheia()
        for aba, celula in (("principal", "BP6"), ("missoes", "F5"), ("invocacoes", "F5")):
            por(a, aba, celula, "11")
        self.assertEqual(ditos(conferir_nova(de_abas(a), REF))["Nível"], "está 11, pelas missões dá 10")

    def test_custo_de_campanha_para_sair_do_nivel_10(self):
        trocas = {"regra.xp.10.campanha": "400", "regra.xp.10": "400", "nivel": "11", "xp.nivel": "11", "invocador.nivel": "11"}
        regras = RegrasDaCampanha(valores={"xp.10": 400})
        r = conferir(trocas, regras=regras)
        self.assertIn("Nível 11 pelas missões", r.conferidos)
        self.assertNotIn("Regra · XP do nível 10", ditos(r))
        r = conferir(trocas)
        self.assertIn("Regra · XP do nível 10", ditos(r))
        self.assertNotIn("Nível", ditos(r))
        self.assertEqual(r.problemas, [])
        r = conferir({"regra.xp.10": "650"})
        self.assertIn("custo em uso", ditos(r)["Regra · XP do nível 10"])

    def test_linha_pela_metade(self):
        d = ditos(conferir())
        self.assertEqual((d["Missão 004"], d["Missão 005 (Só o nome)"]), ("sem nome", "sem tipo: não dá XP"))
        self.assertIn("opção que não existe", ditos(conferir({"missoes.1.1.tipo": "Épica"}), "Missão 001").popitem()[1])

    def test_teto_de_linhas(self):
        r = conferir({f"missoes.{b}.{i}.xp": "7" for b in (3, 4) for i in range(1, 26)})
        linhas = [p for p in r.pendencias if p.campo.startswith(("Missão", "Missões", "XP total"))]
        self.assertEqual(len(linhas), registros.TETO_DE_LINHAS + 1)
        self.assertTrue(linhas[-1].encontrado.startswith("e mais "))

    def test_feito_do_limiar(self):
        r = conferir({"xp.feito": "TRUE"})
        self.assertIn("não anotou em que missão", ditos(r)["Limiar"])
        self.assertIn("feito marcado na missão 3", ditos(conferir({"xp.feito": "TRUE", "xp.feito.missao": "3"}))["Limiar"])


class Inventario(unittest.TestCase):
    def test_confere(self):
        r = conferir()
        self.assertIn("Carga 7,1 de 11", r.conferidos)

    def test_volume_e_total_adulterados(self):
        r = conferir({"equipavel.1.volume": "0"})
        self.assertIn("a conta dá 1", ditos(r, "Equipável 1 ").popitem()[1])
        self.assertIn("total 7,1, a soma dá", ditos(r)["Carga"])
        self.assertEqual(ditos(conferir({"carga": "5 de 11"}))["Carga"], "total 5, a soma dá 7,1")
        r = conferir({"carga": "7,1 de 99"})
        self.assertIn("limite 99, a conta dá 11", [p.encontrado for p in r.pendencias])
        self.assertEqual(r.problemas, [])

    def test_bolsa_organica_e_porte_incomum(self):
        def carga(origem, menor, limite):
            return [p.encontrado for p in conferir({"origem": origem, "origem.menor_1": menor, "carga": f"7,1 de {limite}"}).pendencias if p.campo == "Carga"]
        hibrido = "Híbrido"
        self.assertEqual(carga(hibrido, "Bolsa Orgânica", 13), [])
        self.assertEqual(carga(hibrido, "Bolsa Orgânica", 11), ["limite 11, a conta dá 13"])
        self.assertEqual(carga("Latente", "Bolsa Orgânica", 11), [])
        self.assertIn("Porte Incomum soma a Maestria (2)", carga("Restrição Celestial · Sem Energia", "Porte Incomum", 11)[0])
        self.assertEqual(carga("Restrição Celestial · Sem Energia", "Porte Incomum", 13), [])
        self.assertEqual(carga("Latente", "Porte Incomum", 11), [])
        r = conferir({"origem": "Restrição Celestial · Sem Energia", "origem.menor_2": "Porte Incomum", "carga": "7,1 de 13"})
        self.assertIn("Porte Incomum já entrou", ditos(r)["Carga"])

    def test_sobrecarga(self):
        for n, trecho in ((15, "metade do deslocamento"), (30, "sem deslocamento")):
            r = conferir({"equipavel_livre.1.volume": str(n), "carga": f"{_soma(n)} de 11"})
            self.assertTrue(any(trecho in p.encontrado for p in r.pendencias), n)

    def test_na_mao_sem_guardar_e_linhas_soltas(self):
        r = conferir({"equipavel.1.nome": "", "item.5.quantidade": "3", "item_livre.7.volume": "2"})
        d = ditos(r)
        self.assertIn("não está guardado", d["Em uso"])
        self.assertEqual(d["Item 5"], "quantidade 3 sem nome")
        self.assertEqual(d["Item livre 7"], "preenchido sem nome")

    def test_volume_de_item_cadastrado(self):
        f = de_abas(cheia()).ficha
        v = registros._valor(f)
        rotulos = [v(f"cadastro.1.rotulo.{i}") for i in range(1, 14)]
        self.assertIn("Volume", rotulos)
        i = rotulos.index("Volume") + 1
        volumes = registros.volumes_proprios(registros._valor(de_abas(com({f"cadastro.1.campo.{i}": "1,5"})).ficha))
        self.assertEqual(volumes, {"Lança do Teste": Decimal("1.5"), "Amuleto do Teste": Decimal("0.2")})

    def test_treino_marcado_a_mao(self):
        chave = next(c["chave"] for c in mapa()["campos"] if c["chave"].startswith("treino_arma."))
        self.assertIn("marcado à mão", ditos(conferir({chave: "TRUE"}))["Treino em armas"])
        self.assertEqual(ditos(conferir())["Mão principal"], "Katana · Sem treino: desvantagem")


def _soma(n):
    return f"{Decimal('7.1') - Decimal('1.5') + n}".replace(".", ",")


class Bonus(unittest.TestCase):
    def test_treinos_extras_exigem_soma_positiva_e_procedencia(self):
        caixa = "Especialização extra"
        dados = {**self.liga(6, "Perícia extra", valor="1"),
                 **self.liga(7, "Ofício extra", valor="2"),
                 **self.liga(8, caixa, valor="3", tipo="Decisão do mestre", fonte="Campanha"),
                 **self.liga(9, caixa, valor="0"),
                 **self.liga(10, caixa, valor="-1"),
                 **self.liga(11, caixa, valor="2,5"),
                 **self.liga(12, caixa, como="trocar por"),
                 **self.liga(13, caixa, tipo="Inventado"),
                 **self.liga(14, caixa, fonte="   "),
                 **self.liga(15, caixa, fonte="Campanha"), "efeito.15.ligado": "FALSE",
                 **self.liga(16, caixa, fonte="  Evento  Um "),
                 **self.liga(17, caixa, fonte="EVENTO UM"),
                 **self.liga(18, "Ofício extra", valor="12", fonte="Professor"),
                 "aviso.escolhas_de_pericia": "Marque 1 especialização."}
        leitura = de_abas(com(dados))
        r = conferir_nova(leitura, REF)
        d = ditos(r)
        self.assertIn("mestre confirma", d["Bônus 08 (Especialização extra)"])
        self.assertNotIn("lista", d["Bônus 08 (Especialização extra)"])
        self.assertIn("Marque 1 especialização.", [p.encontrado for p in r.pendencias])
        b = registros.conferir_bonus(leitura, r)
        self.assertEqual([b.aplicar(k, 0) for k in registros.TREINOS_EXTRAS], [1, 2, 3])
        self.assertNotIn(caixa, b.trocas)

    def liga(self, n, caixa, como="somar", valor="1", tipo="Item", fonte="Teste"):
        return {f"efeito.{n}.ligado": "TRUE", f"efeito.{n}.caixa": caixa, f"efeito.{n}.como": como, f"efeito.{n}.valor": valor,
                f"efeito.{n}.tipo_de_fonte": tipo, f"efeito.{n}.fonte": fonte}

    def test_defesa_da_copia_bate_com_o_bonus(self):
        self.assertIn("Defesa 16 (com bônus)", conferir().conferidos)
        self.assertIn("16 pela conta do livro com os bônus ligados", [p.esperado for p in conferir({"defesa": "15"}).pendencias if p.campo == "defesa"])
        self.assertTrue([p for p in conferir({"efeito.1.ligado": "FALSE"}).pendencias if p.campo == "defesa"])

    def test_protecao_tambem_anda_a_defesa(self):
        r = conferir({**self.liga(6, "Proteção", valor="2"), "protecao": "3", "defesa": "18"})
        self.assertIn("Proteção 3 (com bônus)", r.conferidos)
        self.assertIn("Defesa 18 (com bônus)", r.conferidos)

    def test_soma_e_troca_nas_caixas(self):
        for caixa, campo, velho in (("Vida máxima", "vida_max", 73), ("PE máximo", "energia_max", 50), ("Integridade máxima", "integridade_max", 74)):
            for como, valor, novo in (("somar", "5", velho + 5), ("trocar por", "40", 40), ("somar", "-3", velho - 3)):
                r = conferir({**self.liga(6, caixa, como, valor), campo: str(novo)})
                self.assertFalse([p for p in r.pendencias if p.campo == campo], (caixa, como, valor))
                r = conferir(self.liga(6, caixa, como, valor))
                self.assertEqual([p.encontrado for p in r.pendencias if p.campo == campo], [str(velho)], (caixa, como))
                self.assertEqual(r.problemas, [])

    def test_troca_vence_a_soma_e_duas_trocas_brigam(self):
        r = conferir({**self.liga(6, "Vida máxima", "trocar por", "40"), **self.liga(7, "Vida máxima", "somar", "9"), "vida_max": "40"})
        self.assertIn("Vida 40 (com bônus)", r.conferidos)
        r = conferir({**self.liga(6, "Vida máxima", "trocar por", "40"), **self.liga(7, "Vida máxima", "trocar por", "50")})
        self.assertIn("duas trocas", ditos(r)["Bônus (Vida máxima)"])
        self.assertFalse([c for c in r.conferidos if c.startswith("Vida ")])
        self.assertFalse([p for p in r.pendencias if p.campo == "vida_max"])
        r = conferir({**self.liga(6, "Proteção", "trocar por", "2"), **self.liga(7, "Proteção", "trocar por", "3")})
        self.assertFalse([c for c in r.conferidos if c.startswith(("Proteção ", "Defesa "))])
        self.assertIn("Defesa depende da Proteção, que ficou sem conferência", r.nao_conferido)

    def test_incompleto_repetido_e_caixa_estranha(self):
        d = ditos(conferir({**self.liga(6, "Iniciativa"), **self.liga(7, "Iniciativa"), **self.liga(8, "Sorte"), **self.liga(9, "Defesa", como="dobrar")}))
        self.assertIn("ligado sem valor, tipo de fonte, fonte ou motivo", d["Bônus 03 (Vida máxima)"])
        self.assertIn("linha igual", d["Bônus 07 (Iniciativa)"])
        self.assertIn("não é da lista", d["Bônus 08 (Sorte)"])
        self.assertIn("ligado sem operação", d["Bônus 09 (Defesa)"])
        self.assertIn("pode não usar", d["Bônus 02 (Talentos grátis)"])
        self.assertNotIn("Bônus 04 (PE máximo)", d)

    def test_pericia_e_tr(self):
        r = conferir({**self.liga(6, "Perícia · Atletismo", valor="3")})
        self.assertIn("pericia.atletismo: a ficha mostra", " ".join(r.nao_conferido))  # a ficha não somou
        velho = de_abas(cheia()).ficha["pericia.atletismo.bonus"].valor
        r = conferir({**self.liga(6, "Perícia · Atletismo", valor="3"), "pericia.atletismo.bonus": str(velho + 3)})
        self.assertNotIn("pericia.atletismo:", " ".join(r.nao_conferido))

    def test_alvo_com_acento_acha_a_chave_do_mapa(self):
        from closure_bot.ficha_nova.conferencia import _slug
        chaves = {c["chave"] for c in mapa()["campos"]}
        for tipo, k in (("Perícia", "pericias"), ("Ofício", "oficios"), ("TR", "trs")):
            for nome in registros._livro()[k]:
                self.assertIn(f"{_slug(tipo)}.{_slug(nome)}.bonus", chaves)


class Configuracoes(unittest.TestCase):
    def test_heranca_do_evocador_pede_revisao_da_trilha_sem_reprovar_a_entidade(self):
        for base in ("Parceria", "Invocação Principal", "Múltiplas Invocações"):
            escolhas = "1" if base == "Invocação Principal" else "0"
            r = conferir({"caminho": "Evocador", "trilha": "Estudo",
                          "trilha_propria.nome": "Estudo", "trilha_propria.caminho": "Evocador",
                          "trilha_propria.base": base, "trilha_propria.visto": "TRUE",
                          "invocador.ativas": "2 · 4 em combate" if base == "Múltiplas Invocações" else "2",
                          "invocacao.1.trilha.escolhas": escolhas, "invocacao.1.trilha.limite": escolhas})
            self.assertFalse(r.problemas)
            self.assertIn("ok do mestre", ditos(r)["trilha"])
            self.assertFalse(any("limite" in p.encontrado and "trilha" in p.encontrado for p in r.pendencias))

    def test_regras_diferentes_do_livro(self):
        d = ditos(conferir(), "Regra · ")
        self.assertEqual(d, {"Regra · deslocamento base": "a ficha usa 12, a referência é 9 (motivo: Campanha rápida)",
                             "Regra · morrendo insistir 1": "a ficha usa 40%, a referência é 33,33%", "Regra · XP do nível 20": "a ficha usa 1400, a referência é 1500"})

    def test_campanha_cadastrada_com_os_mesmos_numeros_nao_avisa(self):
        regras = RegrasDaCampanha(valores={"deslocamento_base": 12, "morrendo_insistir_1": 0.4, "xp.20": 1400})
        r = conferir(regras=regras)
        self.assertEqual(ditos(r, "Regra · "), {})
        self.assertTrue([c for c in r.conferidos if c.startswith("Regras da campanha iguais")])

    def test_coluna_do_livro_mexida(self):
        self.assertIn("coluna do livro foi mexida: está 8", ditos(conferir({"regra.deslocamento_base.livro": "8"}), "Regra · deslocamento base").popitem()[1] +
                      " ".join(p.encontrado for p in conferir({"regra.deslocamento_base.livro": "8"}).pendencias))

    def test_vida_rolada_nao_reprova(self):
        r = conferir({"regra.vida_rolada.campanha": "Sim"})
        self.assertEqual(r.problemas, [])
        self.assertIn("Regra · vida rolada", ditos(r))

    def test_cadastro_nunca_aprova_nem_reprova(self):
        r = conferir()
        d = ditos(r)
        self.assertIn("quem aprova é o mestre", d["Cadastro 01 · Arma (Lança do Teste)"])
        self.assertEqual(d["Cadastro 02 · Item comum (Amuleto do Teste)"], "sem visto do mestre")
        self.assertEqual((r.veredito, r.problemas), ("pendente", []))
        # o visto sozinho não tira o aviso
        self.assertIn("quem aprova é o mestre", ditos(conferir({"cadastro.2.visto": "TRUE"}))["Cadastro 02 · Item comum (Amuleto do Teste)"])
        self.assertIn("Cadastro 02 · Item comum", ditos(conferir({"cadastro.2.nome": ""})))

    def test_caminho_proprio_vira_pendencia_e_nome_inventado_segue_problema(self):
        r = conferir({"caminho": "Andarilho", "trilha": "Trilha do Vento"})
        self.assertEqual([p.campo for p in r.problemas], [])
        self.assertIn("cadastro próprio", ditos(r)["caminho"])
        self.assertIn("caminho", [p.campo for p in conferir({"caminho": "Ninja"}).problemas])
        self.assertIn("caminho", [p.campo for p in conferir({"caminho": "Lança do Teste"}).problemas])
        r = conferir({"cadastro.25.tipo": "Origem", "origem": "Menor do Teste"})
        self.assertIn("cadastro próprio", ditos(r)["origem"])

    def test_ficha_limpa_sem_ruido(self):
        r = conferir_nova(de_abas(abas()), REF)
        self.assertEqual([p for p in r.pendencias + r.notas if p.regra == "registro"], [])
        self.assertTrue([c for c in r.conferidos if c.startswith("Regras da campanha iguais")])

    def test_qualquer_campo_mexido_nunca_reprova(self):
        """Nada das três partes vira problema: no máximo pendência."""
        alvos = [c for c in mapa()["campos"] if c["chave"].startswith(("missoes.1.1.", "efeito.1.", "cadastro.1.", "equipavel.1.", "item.1.", "regra.", "carga", "xp."))]
        for c in alvos[::3]:
            valor = {"texto": "Coisa", "inteiro": "7", "numero": "7,5", "caixa": "TRUE", "porcento": "7%"}.get(c["tipo"], "7")
            if c["chave"] in ("xp.total", "xp.nivel"):
                with self.assertRaisesRegex(FichaIlegivel, "recalculando"):
                    conferir({c["chave"]: valor})
                continue
            r = conferir({c["chave"]: valor})
            self.assertEqual(r.problemas, [], c["chave"])


if __name__ == "__main__":
    unittest.main()
