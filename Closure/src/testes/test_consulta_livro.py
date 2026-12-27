"""Regressões de contexto: entradas completas e fontes conjuntas para contas do R53.

Monta pedidos localmente, sem chamar um modelo. Não certifica a resposta gerada no Discord.
"""
import json
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "ferramentas" / "prompt_do_site"))
import site_prompt  # noqa: E402

PRONTO = bool(site_prompt.motores()) and (site_prompt.CACHE / "nucleo.js").exists()


@unittest.skipUnless(PRONTO, "sem motor ou página montada")
class ConsultaDoLivro(unittest.TestCase):
    def test_duvidas_de_mesa_r80(self):
        casos = [
            ("Qual o dano do soco de um Pugilista nível 16?", ["incursor--inc-corpo"], "| 2 | 10 a 17 | 1d8 |"),
            ("Como mudar de arma gastando menos ações com Sem Energia?",
             ["equip--eq-manipular", "rotas--rota-passivas-marciais"], "Maldição do Inventário"),
            ("Quanto custa um uniforme 3?", ["equip--eqp-protecao"], "| Traje 3 | +3 | Sem teto | 3 | 2 | 270.000 |"),
            ("Feitiço crita?", ["geral--critico", "geral--ataques"], "Feitiços de Teste de Resistência e Automáticos não causam crítico."),
            ("Qual a diferença de pontos do fetiiço pra habilidade especial de invocação?",
             ["construcao--entidades-especiais", "fundamento--pontos"], "| 5 | 11 | 15 | 4 |"),
            ("Posso criar talentos próprios de invocação?",
             ["construcao--entidades-passivas", "construcao--entidades-passiva-propria"], "Talento Próprio"),
        ]
        for pergunta, fontes, regra in casos:
            with self.subTest(pergunta=pergunta):
                texto, _ = self.fontes(pergunta, fontes)
                self.assertIn(regra, texto)

    def test_continuacao_de_perguntas_r80(self):
        for antes, msg, fonte in [
            ("Linha com a Melhoria Maior de três degraus, como fica?", "Tem como aumentar a largura?",
             "catalogo--melhoria-maior"),
            ("Quais ações a Expansão de uma domada usa?", "Como pego expansão nela ao construir a ficha?",
             "campo--inv-dominio"),
            ("Só ganho aptidão via marco de Refino?", "No meu caso sou um Receptáculo de Coexistência",
             "origens--origem-receptaculo"),
        ]:
            with self.subTest(msg=msg):
                texto, ancoras = self.montar(msg, antes)
                self.assertIn(fonte, ancoras)
                self.assertIn(self.livro[fonte]["texto"], texto)
        _, ancoras = self.montar("Tem como aumentar a largura do quarto?", "Qual a largura da Linha com Maior?")
        self.assertNotIn("catalogo--melhoria-maior", ancoras)

    def test_recarga_compartilhada_r80(self):
        for pergunta, outras in (
            ("Quantas vezes dá pra usar Liberação Máxima?", []),
            ("Quanto dura a recarga das Rupturas?", ["rotas--rota-marcial"]),
            ("A Liberação Máxima de uma domada usa a Essência do invocador?", ["campo--inv-liberacao"]),
            ("A recarga da Liberação Máxima é igual à da Técnica Máxima?", ["fundamento--maxima"]),
        ):
            with self.subTest(pergunta=pergunta):
                texto, _ = self.fontes(pergunta, ["fundamento--liberacao", *outras])
                self.assertIn("**5 rodadas completas, menos 1 a cada 2 pontos de Essência**", texto)
                self.assertIn("A rodada do uso não conta", texto)
                self.assertIn("o personagem e as domadas dele não podem usar nenhuma Liberação", texto)
                self.assertIn("esperam as rodadas 2, 3 e 4", texto)

    def test_criacao_traz_o_link_da_ficha_do_pdf_r80(self):
        texto, _ = self.fontes("No livro, como funciona Criar um personagem?", ["ab--ab-criacao"])
        urls = re.findall(r"https://docs\.google\.com/spreadsheets/[^\s)]+", texto)
        self.assertEqual(urls, [
            "https://docs.google.com/spreadsheets/d/10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI/edit"
        ])

    def test_invocacoes_seguem_a_ordem_de_construcao_e_uso_r80(self):
        for prefixo, numero, titulo in [
            ("construcao--", 16, "Construir invocações"),
            ("campo--", 17, "Invocações em campo"),
        ]:
            capitulos = {(b["capitulo"], b["capitulo_titulo"])
                         for ancora, b in self.livro.items() if ancora.startswith(prefixo)}
            self.assertEqual(capitulos, {(numero, titulo)})
        texto, _ = self.fontes("No livro, como funciona Criar uma invocação?",
                               ["construcao--entidades-criar", "construcao--entidades-aquisicao"])
        self.assertIn("Capítulo 16 · Construir invocações", texto)

    def test_indice_entrega_numero_e_titulo_dos_capitulos_de_invocacoes(self):
        for pergunta in (
            "Closure, no livro do Ciclo Maldito, em que capítulos ficam a construção e o uso de invocações?",
            "Kal'tsit, na R80 do Ciclo Maldito, qual é a diferença entre os capítulos 16 e 17 sobre invocações?",
        ):
            with self.subTest(pergunta=pergunta):
                texto, _ = self.fontes(pergunta, ["construcao--entidades-criar", "campo--inv-campo"])
                self.assertIn("[Índice do livro]\nCapítulo 16 · Construir invocações\n"
                              "Capítulo 17 · Invocações em campo", texto)
        texto, _ = self.montar("O que você achou dos capítulos 16 e 17 da novela?")
        self.assertNotIn("[Índice do livro]", texto)

    def test_reacao_fora_do_turno_traz_esclarecimento_r80_nas_duas_lores(self):
        for persona in ('kal', 'clo'):
            for nova_terra in (False, True):
                with self.subTest(persona=persona, nova_terra=nova_terra):
                    p = site_prompt.montar(persona, 'No livro, como funciona Conjurar?',
                                          nome='Alex', hora=(14, 20),
                                          estado={'nova_terra': nova_terra})
                    texto = p['input'][-1]['content']
                    self.assertIn(self.livro['fundamento--conjurar']['texto'], texto)
                    self.assertIn('Uma Reação fora do próprio turno não entra nessa conta', texto)
                    self.assertIn('No máximo uma delas pode ser de Classe 1 ou maior', texto)
                    self.assertIn('cumprir o gatilho e os requisitos da ficha e pagar os custos', texto)

    def test_especialidade_antiga_traz_texto_editorial_r80_completo(self):
        texto, _ = self.fontes('No livro, como funciona Especialidade Antiga?',
                              ['origens--encarnado-beneficios'])
        self.assertIn('mesmo que não escolha a opção Corpo nesse [Marco de progressão](#progressao--prog-marcos)', texto)
        self.assertIn('você se torna especialista na perícia ou no Ofício de **Conhecimento Reavivado**', texto)

    def test_prenuncio_preserva_reacao_mas_nao_devolve_custos_r80(self):
        ancora = "origens--restricao-prenuncio"
        for persona in ("kal", "clo"):
            for nova_terra in (False, True):
                with self.subTest(persona=persona, nova_terra=nova_terra):
                    pedido = site_prompt.montar(
                        persona, "O Ataque sem Prenúncio devolve os PE já pagos da Reação cancelada?",
                        nome="Alex", hora=(14, 20), estado={"nova_terra": nova_terra})
                    texto = pedido["input"][-1]["content"]
                    self.assertIn(f"[Livro, âncora {ancora}]", texto)
                    self.assertIn(self.livro[ancora]["texto"], texto)
                    self.assertIn("A Reação continua disponível", texto)
                    self.assertIn("ele perde o que já pagou para usá-la, como PE.", texto)

    def test_nomes_antigos_recuperam_as_fontes_r63(self):
        casos = [
            ("Como calculo o saldo da especial de uma entidade?",
             ["construcao--entidades-especiais", "construcao--entidades-saldo"]),
            ("Como funciona Funções e saldo?", ["fundamento--funcoes"]),
            ("No livro, como funciona Saldo e limites?", ["construcao--entidades-saldo"]),
            ("Como funcionam as parcelas adicionais do Ritual?", ["ritual--rit-parcelas"]),
            ("No livro, como funcionam as parcelas adicionais?", ["ritual--rit-parcelas"]),
            ("Como funcionam as Partes adicionais do Ritual?", ["ritual--rit-parcelas"]),
            ("Quanto custa uma obra Ampliada?", ["guia--guia-obras-maiores"]),
            ("Quanto custa uma obra Extensa?", ["guia--guia-obras-maiores"]),
            ("How much does an expanded Architect construction cost?", ["guia--guia-obras-maiores"]),
            ("Como Ampliar a obra do Arquiteto?", ["guia--guia-obra-uso", "guia--guia-obras-maiores"]),
        ]
        for msg, esperadas in casos:
            with self.subTest(msg=msg):
                texto, fontes = self.fontes(msg, esperadas)
                if "guia--guia-obras-maiores" in fontes:
                    self.assertIn("| **Aumentar** | — | Da Básica, 4 PE. | Da Básica, 8 PE. Da Extensa, 4 PE. |", texto)
                self.assertNotIn("fundamento--ampliar", fontes)

    def test_regras_r80_chegam_com_o_texto_atual(self):
        casos = [
            ("Na Técnica Máxima a Forma sai dos dados-base ou dos pontos de montagem?",
             "fundamento--maxima", "a Forma e a função são pagas com dados e os pontos servem só para as Melhorias"),
            ("A Técnica Máxima pode dar vida temporária?",
             "fundamento--maxima", "| Vida temporária individual | Leve | 3 de vida temporária. Exige Amparo |"),
            ("A Técnica Máxima sem dano recebe o reforço de Controle?",
             "fundamento--controle", "na Técnica Máxima, só a aplicação sem dano pode recebê-los"),
            ("Quantos dados sobram na Técnica Máxima da domada com Explosão?",
             "campo--inv-maxima", "ou 14d8 com Explosão, que custa 5 dados."),
            ("A Ação Combinada do Evocador é uma vez por cena ou por combate?",
             "evocador--ev-combinada", "Uma vez por cena · Participantes a até 18 m."),
            ("Posso manter concentração com Guarda Aberta?",
             "geral--concentracao", "não impede o personagem de se manter concentrado"),
        ]
        for persona in ("kal", "clo"):
            for msg, ancora, trecho in casos:
                with self.subTest(persona=persona, msg=msg):
                    texto = site_prompt.montar(persona, msg, nome="Alex", hora=(14, 20))["input"][-1]["content"]
                    self.assertIn(f"[Livro, âncora {ancora}]", texto)
                    self.assertIn(self.livro[ancora]["texto"], texto)
                    self.assertIn(trecho, texto)
        texto, _ = self.fontes("Como funciona a Técnica Máxima?", ["fundamento--maxima"])
        self.assertNotIn("A quantidade de dados permanece igual ao valor indicado na tabela", texto)
        self.assertNotIn("Uma vez por combate · Participantes", self.livro["evocador--ev-combinada"]["texto"])

    def test_ampliar_feitico_e_parcela_do_cotidiano_nao_usam_aliases_de_obra_ou_ritual(self):
        _, fontes = self.fontes("Como ampliar um feitiço?", ["fundamento--ampliar"])
        self.assertNotIn("guia--guia-obras-maiores", fontes)
        for msg in ("Posso ampliar uma obra em casa?", "Quando vencem as parcelas adicionais do meu cartão?",
                    "Como funciona o saldo e limites do banco?"):
            with self.subTest(msg=msg):
                _, fontes = self.montar(msg)
                self.assertFalse({"guia--guia-obras-maiores", "guia--guia-obra-uso",
                                  "ritual--rit-parcelas", "construcao--entidades-saldo"} & set(fontes))

    def test_mais_um_nome_com_palavras_de_parada_tem_fonte_propria(self):
        texto, _ = self.fontes('No livro, como funciona Mais Um?', ['catalogo--melhoria-mais-um'])
        self.assertIn('mantendo o total de cada um. Cura não vira dano.', texto)
        _, fontes = self.montar('Você conta mais um caso engraçado?')
        self.assertNotIn('catalogo--melhoria-mais-um', fontes)

    @classmethod
    def setUpClass(cls):
        cls.livro = {b["ancora"]: b for b in map(json.loads, (RAIZ / "dados/sistema/livro.jsonl").read_text().splitlines())}

    def montar(self, msg, anterior=None, **extra):
        turnos = [{"de": "user", "nome": "Alex", "texto": anterior}] if anterior else []
        p = site_prompt.montar("kal", msg, nome="Alex", hora=(14, 20), turnos=turnos, **extra)
        texto = p["input"][-1]["content"]
        return texto, re.findall(r"\[Livro, âncora ([^\]]+)\]", texto)

    def fontes(self, msg, esperadas, anterior=None, **extra):
        texto, ancoras = self.montar(msg, anterior, **extra)
        self.assertEqual(ancoras[:len(esperadas)], esperadas, msg)
        self.assertLessEqual(len(ancoras), 3)
        self.assertEqual(len(ancoras), len(set(ancoras)))
        for a in esperadas:
            self.assertIn(self.livro[a]["texto"], texto, a)
        return texto, ancoras

    def test_requisitos_reversa_incluem_origem_da_excecao(self):
        texto, _ = self.fontes("quais os requisitos para se ter energia reversa?",
                              ["aptidoes--apt-reversa", "rotas--rota-sem-tecnica"])
        self.assertIn("Refino 7 e nível 14", texto)
        self.assertIn("no nível 2", texto)
        self.assertIn("só os requisitos de nível e Refino deixam de valer", texto)

    def test_pergunta_real_cura_classe_cinco_tem_orcamento_e_limite(self):
        texto, ancoras = self.fontes("Qual é o máximo que um feitiço de classe 5 pode fornecer de cura?",
                                    ["fundamento--pontos", "fundamento--funcoes"])
        self.assertIn("| 5 | 17 | 15 | 15 | 3 | 5 | 8 | Até 4 |", texto)
        self.assertIn("2 × Classe em d8", texto)
        self.assertIn("| 5 | 10d8 | 7 pontos |", texto)
        self.assertIn("Cada ponto serve a uma só função", texto)
        self.assertNotIn("rotas--rota-cura", ancoras)
        self.assertFalse(any(a.startswith("aptidoes--") for a in ancoras))

    def test_variacoes_de_cura_e_apoio_em_todas_as_classes(self):
        for classe in range(1, 8):
            for forma in ("cura", "vida temporária"):
                with self.subTest(classe=classe, forma=forma):
                    self.fontes(f"quanto de {forma} um feitiço de classe {classe} fornece?",
                                ["fundamento--pontos", "fundamento--funcoes"])

    def test_conta_de_dano_tem_orcamento_e_tetos(self):
        self.fontes("quanto dano faz um feitiço de classe 5?",
                    ["fundamento--pontos", "fundamento--danolimites"])

    def test_pecas_nomeadas_tem_definicao_e_preco_da_classe(self):
        for nome, ancora in (("Longe", "catalogo--melhoria-longe"), ("Fura", "catalogo--melhoria-fura")):
            with self.subTest(nome=nome):
                _, ancoras = self.fontes(f"quanto custa a Melhoria {nome} na classe 5?", [ancora, "fundamento--pontos"])
                self.assertFalse(any(a.startswith("construcao--") for a in ancoras))

    def test_formas_nomeadas_tambem_trazem_sua_regra(self):
        for forma in ("Cura", "Apoio"):
            with self.subTest(forma=forma):
                self.fontes(f"como funciona a Forma {forma}?", ["fundamento--pontos", "fundamento--funcoes"])

    def test_habilidade_especial_usa_orcamento_da_entidade(self):
        texto, ancoras = self.fontes("quanto cura a especial da minha invocação de classe 5?",
                                    ["construcao--entidades-especiais", "construcao--entidades-saldo"])
        self.assertNotIn("fundamento--pontos", ancoras)
        self.assertFalse(any(a.startswith("aptidoes--") for a in ancoras))
        self.assertIn("| 5 | 6 | 3 |", texto)

    def test_melhorias_da_tecnica_maxima_tem_fonte_propria_r80(self):
        for pergunta in ("Que Melhorias posso comprar na Técnica Máxima?", "A Técnica Máxima aceita Remate?"):
            with self.subTest(pergunta=pergunta):
                texto, fontes = self.montar(pergunta)
                self.assertIn("fundamento--melhorias-maxima", fontes)
                self.assertIn(self.livro["fundamento--melhorias-maxima"]["texto"], texto)

    def test_tecnica_maxima_tem_tabela_propria_e_excecao(self):
        texto, _ = self.fontes("qual a cura máxima da Técnica Máxima?",
                              ["fundamento--maxima"])
        # R67: a Forma e a base da função saem dos dados-base; os pontos pagam só as Melhorias.
        self.assertIn("Cada ponto do custo da Forma e da base da função retira 1d8 dos dados-base.", texto)
        self.assertIn("Os limites de cura dos feitiços comuns não se aplicam à Máxima.", texto)

    def test_classe_zero_tem_proibicao_de_cura(self):
        texto, _ = self.fontes("pode usar Forma Cura num feitiço de classe 0?",
                              ["fundamento--classezero", "fundamento--funcoes"])
        self.assertIn("Um feitiço de Classe 0 não pode curar, conceder vida temporária nem beneficiar um grupo.", texto)

    def test_explicacoes_de_aptidoes_tem_complemento(self):
        for msg, esperadas in [
            ("como funciona energia reversa?", ["aptidoes--apt-reversa", "aptidoes--apt-energia-positiva"]),
            ("como funciona domínio simples?", ["aptidoes--apt-simples", "aptidoes--apt-simples-duracao"]),
            ("o que faz Cobrir-se de Energia?", ["aptidoes--apt-cobrir"]),
            ("me explique Canalizar em Golpe", ["aptidoes--apt-canalizar"]),
        ]:
            with self.subTest(msg=msg):
                self.fontes(msg, esperadas)

    def test_custo_pontual_nao_forca_complemento_da_explicacao(self):
        _, ancoras = self.fontes("quanto custa usar energia reversa?", ["aptidoes--apt-reversa"])
        self.assertNotIn("aptidoes--apt-energia-positiva", ancoras)

    def test_descanso_curto_nao_e_confundido_com_forma_cura(self):
        _, ancoras = self.montar("quanto PE um feitiço me deixa recuperar no descanso curto?")
        self.assertIn("dano--descansos", ancoras)
        self.assertNotIn("fundamento--funcoes", ancoras)

    def test_valores_e_definicoes_de_outros_capitulos(self):
        casos = [
            ("quanto custa uma katana?", ["equip--eqa-laminas"]),
            ("qual a proteção e o preço de um revestimento 3?", ["equip--eqp-protecao", "equip--eqp-escudo"]),
            ("quanto custa um traje de proteção 2?", ["equip--eqp-protecao"]),
            ("tenho 10 PE máximos e 1 atual, quanto recupero no descanso curto?", ["dano--descansos"]),
            ("quanto consigo saltar com Força 3?", ["geral--saltos"]),
            ("qual a carga que posso carregar com Força 3?", ["geral--carga"]),
            ("quanto dano eu tomo numa queda de 6 metros?", ["geral--quedas"]),
            ("como recupero Integridade no descanso longo?", ["dano--descansos", "dano--integridade"]),
            ("quanto XP custa passar do nível 9 para o 10?", ["progressao--prog-xp"]),
            ("qual a vida e defesa de uma invocação nível 6 com Constituição 2?", ["construcao--entidades-vida-defesa"]),
            ("quanto PE custa manifestar minha invocação?", ["campo--inv-entrada"]),
            ("qual o preço em PE para retornar uma entidade caída?", ["campo--inv-retorno"]),
            ("como calculo o teste de Ritual?", ["ritual--rit-teste"]),
            ("como funciona crítico com dados adicionais de arma?", ["geral--critico"]),
            ("qual a duração do Domínio Simples?", ["aptidoes--apt-simples-duracao"]),
            ("o que faz Fluxo?", ["catalogo--cat-passivas-2-recursos"]),
            ("como funciona Passo Rápido?", ["incursor--inc-fluidez"]),
            ("o que faz Pétala?", ["aptidoes--apt-petala"]),
            ("como funciona Concentração?", ["geral--concentracao"]),
        ]
        for msg, esperadas in casos:
            with self.subTest(msg=msg):
                texto, ancoras = self.montar(msg)
                for a in esperadas:
                    self.assertIn(a, ancoras)
                    self.assertIn(self.livro[a]["texto"], texto)

    def test_cruza_campos_de_tabela_por_nivel_sem_decorar_os_valores(self):
        for nivel in (1, 14, 16, 30):
            with self.subTest(nivel=nivel):
                _, ancoras = self.montar(f"qual o refino e a maestria no nível {nivel}?")
                tabela = "progressao--prog-tabela-" + ("inicial" if nivel <= 15 else "avancada")
                self.assertIn(tabela, ancoras)

    def test_lista_de_aptidoes_traz_catalogo(self):
        self.fontes("quais são as aptidões?", ["aptidoes--apt-catalogo", "aptidoes--apt-refino"])

    def test_explicar_melhor_herda_assunto_e_fontes(self):
        for msg in ("me explica melhor", "pode aprofundar?", "quanto custa?"):
            with self.subTest(msg=msg):
                self.fontes(msg, ["fundamento--pontos", "fundamento--funcoes"],
                            anterior="quanto cura um feitiço de classe 5?")
        self.fontes("me explica melhor", ["aptidoes--apt-reversa", "aptidoes--apt-energia-positiva"],
                    anterior="como funciona energia reversa?")

    def test_mudanca_de_assunto_nao_herda_regra(self):
        for msg, anterior in (("me explica café", "quanto cura um feitiço de classe 5?"),
                              ("me explica melhor", "você gosta de café?")):
            texto, ancoras = self.montar(msg, anterior)
            self.assertEqual(ancoras, [])
            self.assertNotIn("[Consulta do livro:", texto)

    def test_regra_com_carga_alta_preserva_explicacao_e_duvida_pontual(self):
        texto, _ = self.montar("como funciona energia reversa?", estado={
            "bloco": "[Estado agora: plantão; carga 2.]",
            "lembretes": ["Carga alta: uma frase."]})
        self.assertGreater(texto.index("[Consulta do livro:"), texto.index("[Carga alta:"))
        self.assertIn("Os avisos de brevidade não devem cortar regras necessárias", texto)
        self.assertIn("Numa dúvida pontual, responda só ao aspecto pedido", texto)

    @unittest.skipUnless(len(site_prompt.motores()) == 2, "precisa dos dois motores")
    def test_novas_fontes_e_seguimento_sao_iguais_nos_dois_motores(self):
        for msg, ant in (("quanto cura um feitiço de classe 5?", None),
                         ("qual a cura máxima da Técnica Máxima?", None),
                         ("como funciona energia reversa?", None),
                         ("me explica melhor", "quanto cura um feitiço de classe 5?")):
            with self.subTest(msg=msg):
                self.assertEqual(self.montar(msg, ant, motor="quickjs"), self.montar(msg, ant, motor="node"))


if __name__ == "__main__":
    unittest.main()
