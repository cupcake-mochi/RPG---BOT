"""Gera src/closure_bot/ficha_nova/mapa.json: cada célula que o bot lê da ficha nova (30/11/2026), com o rótulo.

Uso: python ferramentas/gerar_mapa_ficha_nova.py [pasta com um CSV por aba]
O rótulo esperado está escrito AQUI (ou vem da lista fixa do livro); o CSV da oficial só confirma. Um rótulo que não
bate para a geração, pra célula trocada nunca entrar no mapa em silêncio.
"""
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTA = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "src/testes/fixtures/ficha_nova"
SAIDA = RAIZ / "src/closure_bot/ficha_nova/mapa.json"
ABAS = {"principal": ("Ficha Principal", 811202), "pessoal": ("Ficha Pessoal", 811203), "missoes": ("Missões e XP", 815140),
        "amaldicoada": ("Ficha Amaldiçoada", 815121), "invocacoes": ("Fichas de Invocações", 815107),
        "configuracoes": ("Configurações", 816281)}

PERICIAS = ("Atletismo Acrobacia Furtividade Pontaria Prestidigitação Investigação Intuição Ocultismo Religião História "
            "Hierarquia Sobrevivência Natureza Lidar·com·Animais Tecnologia Medicina Sentir·Energia Percepção Persuasão "
            "Enganação Intimidação Atuação Provocar").split()
OFICIOS = "Condução Arrombamento Herbalismo Forja Caligrafia Burocracia Entalhador Alfaiate Culinária Jogatina Instrumento".split()
ATRIBUTOS = "Força Destreza Constituição Inteligência Essência".split()
# Ficha Pessoal, linhas 38 a 50: (caixa, rótulo, de cima pra baixo). Maiúscula inicial repetida de propósito ("Machado"
# é grupo na linha 47 e arma na 49): o que identifica é a célula com o rótulo, nunca o rótulo sozinho.
ARMAS = {
    ("AA", "AB"): "Lâmina longa|Espada Longa|Espadão|Katana|Machete|Nodachi|Odachi|Rapieira|Wakizashi|Machado|Machadinha|Machado|Machado de Guerra",
    ("AE", "AF"): "Arma de fogo|Espingarda|Metralhadora Pesada|Pistola|Revólver|Rifle|Rifle de Precisão|Submetralhadora|Arremesso|Chakram|Kunai|Shuriken|Tessen",
    ("AI", "AJ"): "Porrete|Bastão|Bō|Cassetete|Nunchaku|Tonfa|Ceifa|Foice|Kama|Kusarigama|Balestra|Besta|Besta de Uma Mão",
    ("AM", "AN"): "Lâmina curta|Canivete|Faca|Punhal|Sai|Tanto|Flexível|Chicote|Corrente|Manriki|Manopla|Soqueira|Tekko",
    ("AR", "AS"): "Massa|Kanabō|Marreta|Maul|Maça|Taco|Armas longas|Lança|Naginata|Yari|Yumi|Daikyū|Hankyū",
}
GRUPOS = set("Lâmina longa|Machado#47|Arma de fogo|Arremesso|Porrete|Ceifa|Balestra|Lâmina curta|Flexível|Manopla|Massa|Armas longas|Yumi".split("|"))


def slug(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")


def posicao(celula):
    letras, linha = re.fullmatch(r"([A-Z]+)(\d+)", celula).groups()
    coluna = 0
    for letra in letras:
        coluna = coluna * 26 + ord(letra) - 64
    return int(linha) - 1, coluna - 1


def itens():
    """(chave, aba, bloco, célula, célula do rótulo, rótulo, tipo, parte)"""
    P, S, M = "principal", "pessoal", "missoes"
    for chave, c, r, rotulo, tipo, parte in (
            ("nome", "AO25", "AJ25", "Nome", "texto", "entrada"), ("caminho", "C6", "C5", "Caminho", "texto", "entrada"),
            ("trilha", "P6", "P5", "Trilha", "texto", "entrada"),
            ("tecnica.nome", "AS27", "AJ27", "Nome da técnica", "texto", "entrada"), ("origem", "AH6", "AH5", "Origem", "texto", "entrada"),
            ("grau", "BF6", "BF5", "Grau", "texto", "entrada"), ("nivel", "BP6", "BP5", "Nível", "inteiro", "resultado"),
            ("xp", "BX6", "BX5", "XP", "inteiro", "resultado")):
        yield chave, P, "identidade", c, r, rotulo, tipo, parte
    for i, nome in enumerate(ATRIBUTOS):
        l = 33 + i
        for sufixo, coluna, tipo, parte in (("base", "AQ", "inteiro", "entrada"), ("corpo", "AT", "inteiro", "resultado"),
                                            ("ajuste", "AX", "inteiro", "entrada"), ("total", "BB", "inteiro", "resultado")):
            yield f"atributo.{slug(nome)}.{sufixo}", P, "atributos", f"{coluna}{l}", f"AJ{l}", nome, tipo, parte
    yield "maestria", P, "atributos", "AX38", "AJ38", "Maestria", "inteiro", "resultado"
    yield "aviso.pontos_disponiveis", P, "atributos", "AX39", "AJ39", "Pontos a distribuir", "texto", "aviso"
    for nomes, inicio, grupo in ((PERICIAS, 10, "pericia"), (OFICIOS, 40, "oficio")):
        for i, nome in enumerate(nomes):
            nome, l = nome.replace("·", " "), inicio + i
            base = f"{grupo}.{slug(nome)}"
            for sufixo, coluna, tipo, parte in (("treino", "M", "caixa", "entrada"), ("atributo", "R", "texto", "entrada"),
                                                ("ajuste", "V", "inteiro", "entrada"), ("especialista", "Y", "caixa", "entrada"),
                                                ("bonus", "AF", "rolagem", "resultado")):
                yield f"{base}.{sufixo}", P, grupo + "s", f"{coluna}{l}", f"C{l}", nome, tipo, parte
    yield "aviso.escolhas_de_pericia", P, "pericias", "C34", "C9", "Nome", "texto", "aviso"
    yield "trocou_por_arma", P, "pericias", "AA36", "C36", "Troca por armas", "texto", "entrada"
    for i, nome in enumerate("Físico Vigor Intelecto Espírito".split()):
        l = 43 + i
        for sufixo, coluna, tipo, parte in (("treino", "AO", "caixa", "entrada"), ("atributo", "AT", "texto", "entrada"),
                                            ("ajuste", "AZ", "inteiro", "entrada"), ("bonus", "BC", "rolagem", "resultado")):
            yield f"tr.{slug(nome)}.{sufixo}", P, "testes", f"{coluna}{l}", f"AJ{l}", nome, tipo, parte
    for chave, l, nome in (("vida", 10, "Vida"), ("energia", 14, "Energia"), ("integridade", 18, "Integridade")):
        for sufixo, coluna, rotulo, parte in (("atual", "BG", "Atual", "entrada"), ("max", "BM", "Máximo", "resultado"),
                                              ("temporaria", "BS", "Temporário", "entrada")):
            yield f"{chave}_{sufixo}", P, "recursos", f"{coluna}{l}", f"{coluna}{l - 1}", rotulo, "inteiro", parte
    for chave, l, nome in (("defesa", 23, "Defesa"), ("protecao", 24, "Proteção"), ("bloqueio", 25, "Bloqueio")):
        yield chave, P, "combate", f"CB{l}", f"BG{l}", nome, "inteiro" if chave != "bloqueio" else "rolagem", "resultado"
        yield f"reducao.{chave}", P, "combate", f"BR{l}", f"BG{l}", nome, "inteiro", "entrada"
        yield f"aumento.{chave}", P, "combate", f"BW{l}", f"BG{l}", nome, "inteiro", "entrada"
    for chave, l, nome, tipo in (("corpo_a_corpo", 29, "Corpo a corpo", "rolagem"), ("a_distancia", 30, "À distância", "rolagem"),
                                 ("conjuracao", 31, "Conjuração", "rolagem"), ("cd_de_feitico", 32, "CD de feitiço", "inteiro"),
                                 ("iniciativa", 33, "Iniciativa", "rolagem"), ("deslocamento", 34, "Deslocamento", "metros")):
        yield chave, P, "rolagens", f"CB{l}", f"BG{l}", nome, tipo, "resultado"
    yield "exaustao", P, "estado", "BM37", "BG37", "Exaustão", "inteiro", "entrada"
    yield "sequela.quantidade", P, "estado", "C60", "C59", "Sequelas", "inteiro", "entrada"
    yield "danos_no_chao", P, "estado", "K60", "K59", "Danos no chão", "inteiro", "entrada"
    for i, n in enumerate((6, 10, 14, 18, 22, 26, 30)):
        l = 59 + i
        yield f"marco_nivel.{n}.escolha", P, "marcos", f"BL{l}", f"BG{l}", str(n), "texto", "entrada"
        yield f"marco_nivel.{n}.detalhe", P, "marcos", f"BR{l}", f"BG{l}", str(n), "texto", "entrada"
    yield "ienes.saldo", P, "ienes", "BG55", "BG54", "Saldo atual", "dinheiro", "resultado"

    for chave, c, r, rotulo in (("em_uso.principal", "AA7", "AA6", "Mão principal"), ("em_uso.secundaria", "AH7", "AH6", "Mão secundária"),
                                ("em_uso.vestindo", "AO7", "AO6", "Vestindo")):
        yield chave, S, "em_uso", c, r, rotulo, "texto", "entrada"
    yield "carga", S, "carga", "AA15", "AA14", "Carga / limite", "texto", "resultado"
    yield "carga.ajuste_limite", S, "carga", "AH15", "AH14", "Ajuste de carga", "numero", "entrada"
    for chave, c, r, rotulo in (("origem.conferida", "C53", "C52", "Origem"), ("origem.rota", "Q53", "Q52", "Rota de criação"),
                                ("origem.oficio_compativel", "C57", "C56", "Ofício de reparo"),
                                ("origem.ce4", "K57", "K56", "Talento de Categoria de Efeito 4"),
                                ("origem.marcante", "C60", "D59", "Marcante"), ("origem.menor_1", "C84", "D83", "Menor 1"),
                                ("origem.menor_2", "C106", "D105", "Menor 2")):
        yield chave, S, "origem", c, r, rotulo, "texto", "resultado" if chave in ("origem.conferida", "origem.rota") else "entrada"
    for (caixa, rot), nomes in ARMAS.items():
        for i, nome in enumerate(nomes.split("|")):
            l = 38 + i
            grupo = nome in GRUPOS or f"{nome}#{l}" in GRUPOS
            yield ("treino_grupo." if grupo else "treino_arma.") + slug(nome), S, "treino_em_armas", f"{caixa}{l}", f"{rot}{l}", nome, "caixa", "entrada"
    for chave, c, r, rotulo in (("xp.anterior", "C5", "C4", "XP anterior"), ("xp.total", "E5", "E4", "XP total"), ("xp.nivel", "F5", "F4", "Nível atual")):
        yield chave, M, "xp", c, r, rotulo, "inteiro", "entrada" if chave == "xp.anterior" else "resultado"


# Rótulo da linha não basta: linha ou coluna nova ENTRE o rótulo e o valor passaria. Cabeçalho da coluna do valor e, onde
# o valor fica embaixo do rótulo, o próximo rótulo de baixo. (aba, bloco, coluna do valor) -> {célula: texto}
PROVAS = {}
for _bloco, _linha in (("pericias", 9), ("oficios", 39)):
    for _c, _t in (("M", "Treinado"), ("R", "Atributo"), ("V", "Extra"), ("Y", "Especialista"), ("AF", "Total")):
        PROVAS["principal", _bloco, _c] = {f"{_c}{_linha}": _t}
PROVAS["principal", "pericias", "AA"] = {"Y39": "Especialista", "AF39": "Total"}
for _c, _t in (("AQ", "Base"), ("AT", "Corpo"), ("AX", "±"), ("BB", "Total")):
    PROVAS["principal", "atributos", _c] = {f"{_c}32": _t}
for _c, _t in (("AO", "Treinado"), ("AT", "Atributo"), ("AZ", "Extra"), ("BC", "Total")):
    PROVAS["principal", "testes", _c] = {f"{_c}42": _t}
for _c, _t in (("BR", "Redução"), ("BW", "Aumento"), ("CB", "Resultado")):
    PROVAS["principal", "combate", _c] = {f"{_c}22": _t}
PROVAS["principal", "rolagens", "CB"] = {"CB28": "Resultado"}
PROVAS["principal", "identidade", "AO"] = {"AO42": "Treinado"}
PROVAS["principal", "identidade", "AS"] = {"AT42": "Atributo"}
PROVAS["principal", "estado", "BM"] = {"BM17": "Máximo"}
PROVAS["principal", "estado", "C"] = {"C61": "Conduta atual"}
PROVAS["principal", "estado", "K"] = {"K61": "Cura acumulada"}
PROVAS["principal", "marcos", "BL"] = {"BL58": "Marco"}
PROVAS["principal", "marcos", "BR"] = {"BL58": "Marco"}  # BR58 é texto longo, com quebra de linha
PROVAS["principal", "ienes", "BG"] = {"BG58": "Nível"}
for _c in ("AA", "AH", "AO"):
    PROVAS["pessoal", "em_uso", _c] = {"AA14": "Carga / limite"}
for _c in ("AA", "AH"):
    PROVAS["pessoal", "carga", _c] = {"AA20": "Equipável"}
for _c in ("C", "K", "Q"):
    PROVAS["pessoal", "origem", _c] = {"C56": "Ofício de reparo", "D59": "Marcante", "D83": "Menor 1", "D105": "Menor 2"}
for _c in ("C", "E", "F"):
    PROVAS["missoes", "xp", _c] = {"C6": "Caderno de campo"}

ANCORAS = {
    "principal": {"C5": "Caminho", "P5": "Trilha", "AH5": "Origem", "BF5": "Grau", "BP5": "Nível", "BX5": "XP", "C9": "Nome", "AJ8": "Retrato",
                  "AJ25": "Nome", "AJ26": "Nome do jogador", "AJ33": "Força", "AJ37": "Essência", "BG22": "Valor", "BG28": "Ação",
                  "C40": "Condução", "BG58": "Nível"},
    "pessoal": {"AA6": "Mão principal", "AO6": "Vestindo", "J10": "Idade", "AA20": "Equipável", "C52": "Origem", "AB38": "Lâmina longa", "AS50": "Hankyū"},
    "missoes": {"C4": "XP anterior", "E4": "XP total", "F4": "Nível atual", "C7": "Missão", "H7": "XP recebido"},
    "amaldicoada": {"B5": "Fundamento", "B7": "NOME DA TÉCNICA", "B61": "MAIOR CLASSE", "B133": "Feitiço 01", "R150": "Certeiro", "N199": "Feitiço 12",
                    "B223": "Feitiço 13", "N289": "Feitiço 24", "B313": "Feitiço 25", "N379": "Feitiço 36", "T44": "LIBERAÇÃO MÁXIMA", "AJ63": "Certeiro",
                    "T92": "PACTO 1", "AF158": "ESCALA"},
    "invocacoes": {"F4": "Nível do invocador", "F9": "Quarteto 1*", "J12": "Tipo", "AL12": "Tipo", "BN12": "Tipo", "CP12": "Tipo",
                   "F46": "Cartas · Invocação 01", "Y193": "Expansão de domínio", "F221": "Quarteto 2*", "F433": "Quarteto 3*", "F645": "Quarteto 4*"},
    "configuracoes": {"C13": "Bônus e mudanças", "C15": "Usar", "C47": "Regras de campanha", "C65": "XP por nível", "C99": "Registro de vida rolada",
                      "C133": "Famílias de invocações", "C144": "Famílias da técnica", "C152": "Cadastros gerais", "C530": "Caminho e Trilha",
                      "C590": "Formas", "C636": "Famílias*", "C709": "Tipos de dano", "C852": "Aptidões e Bênçãos", "C990": "Talentos",
                      "C1118": "Tipos de entidade", "C1259": "Talentos de entidade", "B1540": "◇"},
}

# ---------- moldes: bloco que se repete (feitiço, invocação...). Escrito na 1ª cópia; as outras são deslocamento. ----------
FAMILIAS = (("alcance", "B"), ("area", "C"), ("mira", "D"), ("controle", "E"), ("auxiliares", "H"), ("castigo", "I"), ("tempo", "J"), ("marca", "K"),
            ("amparo", "N"))
E, R, A = "entrada", "resultado", "aviso"
# Prova é só texto fixo da oficial (rótulo que vira link ou
# fórmula, como "O QUE FAZ" e "REFINO", não serve de prova). Texto com * no fim vale pelo começo.


def coluna(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def anda(celula, dl, dc):
    l, c = posicao(celula)
    return f"{coluna(c + 1 + dc)}{l + 1 + dl}"


def campos_de(texto):
    """"sufixo CELULA tipo parte" por linha; parte é E, R ou A."""
    for linha in texto.strip().splitlines():
        sufixo, celula, tipo, parte = linha.split()
        yield sufixo, celula, tipo, {"E": E, "R": R, "A": A}[parte]


def provas_de(texto):
    """"CEL=texto | CEL=texto"."""
    return dict(x.strip().split("=", 1) for x in texto.split("|"))


def unico(nome, aba, bloco, campos, provas):
    return dict(nome=nome, aba=aba, campos=campos, provas=provas, copias=[dict(prefixo="", bloco=bloco, n="", dl=0, dc=0)])


def feitico():
    campos = list(campos_de("""
classe B134 inteiro E
nome C134 texto E
situacao E134 texto A
descricao B136 texto E
forma B141 texto E
dano C141 texto E
pe D141 texto R
resumo E141 texto R
acao B142 texto E
alcance C142 texto E
funcao E142 texto E
conta C149 texto R
inescapavel C150 caixa E
certeiro E150 caixa E
limite C151 texto R
avisos C152 texto A"""))
    for grupo, linhas in (("melhoria", range(143, 147)), ("restricao", range(147, 149))):
        for i, l in enumerate(linhas, 1):
            campos += [(f"{grupo}.{i}", f"C{l}", "texto", E), (f"{grupo}.{i}.peso", f"E{l}", "texto", E)]
    provas = provas_de("B133=Feitiço {n} | B135=Descrição | B143=MELHORIAS | B147=RESTRIÇÕES | B149=CONTA | B150=MARCAS | D150=Inescapável | "
                       "F150=Certeiro | B151=LIMITE | B152=AVISOS")
    copias = []
    for i in range(36):
        topo = (133, 223, 313)[i // 12] + 22 * (i % 12 // 3)
        copias.append(dict(prefixo=f"feitico.{i + 1}", bloco=f"feitiço {i + 1:02}", n=f"{i + 1:02}", dl=topo - 133, dc=6 * (i % 3)))
    return dict(nome="feitico", aba="amaldicoada", campos=campos, provas=provas, copias=copias)


def liberacao():
    campos = list(campos_de("""
classe T47 inteiro E
nome U47 texto E
situacao W47 texto A
descricao T49 texto E
forma T54 texto E
dano U54 texto E
pe V54 texto R
resumo W54 texto R
acao T55 texto E
alcance U55 texto E
conta U62 texto R
inescapavel U63 caixa E
certeiro W63 caixa E
limite U64 texto R
avisos U65 texto A"""))
    for grupo, linhas in (("melhoria", range(56, 60)), ("restricao", range(60, 62))):
        for i, l in enumerate(linhas, 1):
            campos += [(f"{grupo}.{i}", f"U{l}", "texto", E), (f"{grupo}.{i}.peso", f"W{l}", "texto", E)]
    provas = provas_de("T48=Descrição | T56=MELHORIAS | T60=RESTRIÇÕES | T62=CONTA | T63=MARCAS | V63=Inescapável | X63=Certeiro | T64=LIMITE | T65=AVISOS")
    return dict(nome="liberacao", aba="amaldicoada", campos=campos, provas=provas,
                copias=[dict(prefixo=f"liberacao.{i + 1}", bloco=f"Liberação Máxima {i + 1}", n="", dl=0, dc=6 * i) for i in range(3)])


def amaldicoada():
    F = "amaldicoada"
    yield unico("fundamento", F, "fundamento", list(campos_de("""
tecnica.tipo_de_dano H8 texto E
tecnica.atributo J8 texto R
tecnica.conjuracao N8 rolagem R
tecnica.cd P8 inteiro R
tecnica.rota B12 texto R
tecnica.regra B18 texto E
tecnica.descricao B22 texto E
tecnica.selo J22 texto E
tecnica.expressao J25 texto E
tecnica.regra_propria B29 texto E
tecnica.regra_propria.categoria N29 texto E
tecnica.regra_propria.espacos P29 texto A""")), provas_de(
        "B7=NOME DA TÉCNICA | H7=TIPO DE DANO | J7=ATRIBUTO DA TÉCNICA | N7=CONJURAÇÃO | P7=CD | B11=ROTA | B17=REGRA | B21=DESCRIÇÃO | J21=SELO | "
        "J24=EXPRESSÃO DA TÉCNICA | B28=REGRA PRÓPRIA | N28=CATEGORIA | P28=ESPAÇOS"))
    campos = [(f"familia.{k}", f"{c}33", "texto", E) for k, c in FAMILIAS] + [("familia.contagem", "O33", "texto", A)]
    for i in range(10):
        campos += [(f"familia.propria.{i + 1}.nome", f"B{47 + i}", "texto", E), (f"familia.propria.{i + 1}.estado", f"M{47 + i}", "texto", E)]
    yield unico("familias", F, "famílias", campos, provas_de(
        "B32=ALCANCE | C32=ÁREA | D32=MIRA | E32=CONTROLE | H32=AUXILIARES | I32=CASTIGO | J32=TEMPO | K32=MARCA | N32=AMPARO | "
        "O32=LIVRES · FECHADAS | B44=FAMÍLIAS CUSTOM · CONFIGURAÇÃO | B59=ORÇAMENTO"))
    yield unico("orcamento", F, "orçamento", list(campos_de("""
orcamento.maior_classe B62 inteiro R
orcamento.espacos D62 inteiro R
orcamento.gratis H62 inteiro R
orcamento.feiticos J62 inteiro R
orcamento.talentos N62 texto R
orcamento.dominio O62 texto R
orcamento.invocacoes P62 texto R
orcamento.livres Q62 texto A""")), provas_de(
        "B61=MAIOR CLASSE | D61=ESPAÇOS | H61=GRÁTIS | J61=EM FEITIÇOS | N61=EM TALENTOS | O61=NO DOMÍNIO | P61=EM INVOCAÇÕES | Q61=LIVRES | B65=PREÇOS DA"))
    campos = [("classe0.contagem", "B77", "texto", A)]
    for i, l in enumerate((72, 73, 74, 75, 76, 82, 83), 1):
        campos += [(f"classe0.{i}.{k}", f"{c}{l}", "texto", p) for k, c, p in (("nome", "B", E), ("forma", "D", E), ("melhoria", "H", E), ("restricao", "J", E),
                                                                             ("dano", "N", R), ("alcance", "P", R))]
    yield unico("classe0", F, "Classe 0", campos, provas_de(" | ".join(
        f"{c}{l}={t}" for l in (71, 81) for c, t in (("B", "NOME"), ("D", "FORMA"), ("H", "MELHORIA LEVE"), ("J", "RESTRIÇÃO LEVE"), ("N", "DANO"),
                                                     ("P", "ALCANCE"))) + " | B79=CLASSE 0 · VAGAS ADICIONAIS DE PRÁTICA COTIDIANA | B86=TALENTOS"))
    copias = [dict(prefixo=f"talento.{i + 1}", bloco="talentos", n="", dl=8 * (i // 3), dc=6 * (i % 3)) for i in range(5)]
    copias += [dict(prefixo=f"talento_gratis.{i + 1}", bloco="talentos", n="", dl=18 + 8 * (i // 3), dc=6 * (i % 3)) for i in range(9)]
    yield dict(nome="talento", aba=F, campos=list(campos_de("""
nome B89 texto E
custo E89 texto A
mecanica B91 texto R
texto C94 texto E""")), provas=provas_de("B90=MECÂNICA | B94=SEU TEXTO"), copias=copias)
    yield dict(nome="pacto", aba=F, campos=list(campos_de("""
nome U92 texto E
tipo AB92 texto E
alvo AF92 texto E
dou T94 texto E
recebo AB94 texto E
tamanho AF97 texto E
clausula T99 texto E""")), provas=provas_de("T92=PACTO {n} | T93=O QUE EU DOU | AB93=O QUE EU RECEBO | AB97=TAMANHO DO GANHO | T98=CLÁUSULA*"),
               copias=[dict(prefixo=f"pacto.{i + 1}", bloco=f"pacto {i + 1}", n=str(i + 1), dl=10 * i, dc=0) for i in range(3)])
    yield unico("pactos", F, "pactos", [("pacto.vagas", "T89", "texto", A)], provas_de("T88=VAGAS | T92=PACTO 1"))
    yield unico("tecnica_maxima", F, "Técnica Máxima", list(campos_de("""
tecnica_maxima.nome T8 texto E
tecnica_maxima.forma Z8 texto E
tecnica_maxima.dano AB8 caixa E
tecnica_maxima.cura AC8 caixa E
tecnica_maxima.pv AD8 caixa E
tecnica_maxima.sem_dano AJ8 caixa E
tecnica_maxima.dados_dano AB9 texto R
tecnica_maxima.dados_cura AC9 texto R
tecnica_maxima.dados_pv AD9 texto R
tecnica_maxima.pe AF8 texto R
tecnica_maxima.montagem AH8 texto A
tecnica_maxima.melhoria.1 Z11 texto E
tecnica_maxima.melhoria.2 AB11 texto E
tecnica_maxima.melhoria.3 AF11 texto E
tecnica_maxima.melhoria.4 AH11 texto E
tecnica_maxima.descricao T14 texto E""")), provas_de(
        "T7=NOME | Z7=FORMA | AB7=DANO | AC7=CURA | AD7=PV TEMP. | AF7=PE | AH7=MONTAGEM | AJ7=SEM DANO | T11=MELHORIAS* | T13=Descrição | T20=EXPANSÃO DE DOMÍNIO"))
    campos = list(campos_de("""
dominio.degrau T23 texto E
dominio.custa V23 texto R
dominio.requisito Z23 texto A
dominio.refino AF23 texto R
dominio.na_corrida AH23 texto R
dominio.nome AF27 texto E
dominio.acerto T32 texto E
dominio.efeito AB32 texto E
dominio.descricao T37 texto E"""))
    for l, degrau in ((27, "incompleta"), (28, "completa"), (29, "sem_barreira")):
        campos += [(f"dominio.{degrau}.{k}", f"{c}{l}", "texto", R) for k, c in (("pe", "V"), ("dura", "W"), ("raio", "Z"), ("desconto", "AA"), ("barreira", "AB"),
                                                                               ("acerto", "AC"))]
    yield unico("dominio", F, "domínio", campos, provas_de(
        "T22=DEGRAU | V22=CUSTA | Z22=REQUISITO | AF22=REFINO | AH22=NA CORRIDA | T26=AO ABRIR | V26=PE | W26=DURA | Z26=RAIO | AA26=DESCONTO | AB26=BARREIRA | "
        "AC26=ACERTO | AF26=NOME DO DOMÍNIO | T27=Incompleta* | T28=Completa* | T29=Sem barreira* | T31=ACERTO | AB31=EFEITO | T36=Descrição do Domínio"))
    yield liberacao()
    yield feitico()
    yield unico("refino", F, "refino", list(campos_de("""
refino.valor T136 inteiro R
refino.voto T137 caixa E
refino.cartas V136 texto R
refino.cobrir Z136 texto R
refino.canalizar AB136 texto R
refino.reacao AF136 texto R
refino.estimulo.pericia T140 texto E
refino.estimulo.resistencia Z140 texto E""")), provas_de("V135=CARTAS USADAS | U137=Voto do iniciante | T158=ESCALA | AF158=ESCALA"))
    yield dict(nome="aptidao", aba=F, campos=list(campos_de("""
nome T142 texto E
categoria W142 texto R
requisito T143 texto A
efeito T146 texto R
escala U158 texto R
texto U159 texto E""")), provas=provas_de("T158=ESCALA | T159=SEU TEXTO"), copias=[
        dict(prefixo=f"aptidao.{i + 1}", bloco=f"aptidão {i + 1}", n="", dl=(0, 20, 83, 103)[i // 3], dc=6 * (i % 3)) for i in range(12)])


CARTAS = [("bas.1", 47, 0, "Básica 1"), ("esp.1", 47, 9, "Especial 1"), ("esp.2", 47, 18, "Especial 2 · Nv. 4"), ("bas.2", 76, 0, "Básica 2 · Nv. 11"),
          ("esp.3", 76, 9, "Especial 3 · Nv. 8"), ("esp.4", 76, 18, "Especial 4 · Nv. 12"), ("esp.5", 105, 0, "Especial 5 · Nv. 16"),
          ("esp.6", 105, 9, "Especial 6 · Nv. 20"), ("esp.7", 105, 18, "Especial 7 · Nv. 24"), ("esp.8", 134, 0, "Especial 8 · Nv. 28"),
          ("ext.1", 134, 9, "Escolha da trilha 1"), ("ext.2", 134, 18, "Escolha da trilha 2"), ("ext.3", 163, 0, "Escolha da trilha 3")]
MAXIMAS = [("lib.1", 163, 9, "Liberação máxima 1"), ("lib.2", 163, 18, "Liberação máxima 2"), ("lib.3", 192, 0, "Liberação máxima 3"),
           ("tm", 192, 9, "Técnica máxima"), ("dom", 192, 18, "Expansão de domínio")]


def invocacao():
    campos = list(campos_de("""
nome F10 texto E
grau AC10 texto E
nivel R10 inteiro R
classe V10 inteiro R
maestria AA10 inteiro R
estrela M11 caixa E
tipo J13 texto E
autonomia J15 texto E
aviso_aquisicao J16 texto A
aquisicao J17 texto E
aviso_nivel J18 texto A
obtida_no_nivel J19 inteiro E
aviso_talisma J20 texto A
talisma J21 texto E
oficio J23 texto E
corpo J25 texto E
treinadas O26 texto R
treinadas.bd S26 inteiro E
especiais AB23 texto R
dado_da_basica AB24 texto R
trilha.escolhas AB25 inteiro R
trilha.limite AB26 inteiro R
vida_atual F31 inteiro E
vida_max H31 inteiro R
vida_temporaria J31 inteiro E
combate.ataque H33 inteiro R
combate.cd H34 inteiro R
combate.defesa H35 inteiro R
combate.deslocamento H36 numero R
combate.vida H37 inteiro R
combate.ataque.ajuste I33 inteiro E
combate.cd.ajuste I34 inteiro E
combate.defesa.ajuste I35 inteiro E
combate.deslocamento.ajuste I36 numero E
combate.vida.ajuste I37 inteiro E
deslocamento_extra L37 texto E
entrada_pe H39 inteiro R
retorno_pe H40 inteiro R
reserva_pe H41 inteiro E
reserva_max H42 inteiro R
tr_treinado J39 texto E
atributo_de_acerto J40 texto E
fisico_usa J41 texto E
condicoes F44 texto E
volume Q39 texto R
definicao O41 texto E
familias.proprias S41 texto E
familias.contagem S45 texto A
pontos X37 texto R
alma Y39 texto E
integridade_atual Y40 inteiro E
integridade_max Y41 inteiro R
estagio Y42 texto R
anotacoes X44 texto E
talentos.contagem AB44 texto A"""))
    esquerda = "Atletismo Acrobacia Furtividade Pontaria Prestidigitação Investigação Intuição Ocultismo Religião História Hierarquia Medicina".split()
    direita = "Sobrevivência|Natureza|Lidar com Animais|Tecnologia|Sentir Energia|Percepção|Persuasão|Enganação|Intimidação|Atuação|Provocar".split("|")
    provas = provas_de(
        "O10=Nível da entidade | S10=Classe | X10=Maestria | AB10=Grau | J12=Tipo | J14=Autonomia | J16=Aquisição* | J18=Obtida no nível* | J20=Talismã* | "
        "J22=Ofício compatível | J24=Corpo, sentidos e comunicação | O25=Treinadas / limite | S25=B/D do limite | X23=Especiais + domínio | "
        "X24=Dado da básica | X25=Repertório da trilha | X26=Limite da trilha | F30=Vida atual | H30=Vida máx. | J30=Temporária | F32=Combate | H32=Total | "
        "I32=B/D | J32=Resistência | L32=Total | M32=B/D | F33=Ataque | F34=CD | F35=Defesa | F36=Deslocamento | F37=Vida máxima | J33=Físico | J34=Vigor | "
        "J35=Intelecto | J36=Espírito | J37=Deslocamento em metros | F39=Entrada · PE | F40=Retorno · PE | F41=Reserva de PE | F42=Reserva máxima | "
        "L39=TR treinado | L40=Atributo de acerto | L41=Físico usa | F43=Condições e usos gastos | O30=Espaço | P30=Item | R30=Vol. | S30=Família | T30=Escolha | "
        "O31=Mão 1 | O38=Guardado 5 | O39=Volume / limite | O40=Definição da invocação | S40=Famílias customizadas | X30=Atributo | Y30=Pts. | Z30=B/D | "
        "AA30=Total | X31=FOR | X32=DES | X33=CON | X34=INT | X35=ESS | X36=Pontos gastos / disponíveis | X39=Alma | X40=Integridade atual | "
        "X41=Integridade máxima | X42=Estágio | X43=Anotações | AB30=Talento | AC30=Escolha | AB31=Nível 1 · CE 1 | AB38=Nível 30 · CE 3 | AB40=Escolha 1 | "
        "AB42=Escolha 3 | AB43=Talentos da entidade | F46=Cartas · Invocação {n} | O12=Perícia | P12=Atr. | Q12=Tr. | R12=Total | S12=Perícia | T12=Atr. | "
        "U12=Tr. | V12=Total")
    for nomes, c, a, t, b in ((esquerda, "O", "P", "Q", "R"), (direita, "S", "T", "U", "V")):
        for i, nome in enumerate(nomes):
            provas[f"{c}{13 + i}"] = nome
            campos += [(f"pericia.{slug(nome)}.atributo", f"{a}{13 + i}", "texto", E), (f"pericia.{slug(nome)}.treino", f"{t}{13 + i}", "caixa", E),
                       (f"pericia.{slug(nome)}.bonus", f"{b}{13 + i}", "inteiro", R)]
    for i, tr in enumerate(("fisico", "vigor", "intelecto", "espirito")):
        campos += [(f"tr.{tr}.bonus", f"L{33 + i}", "inteiro", R), (f"tr.{tr}.ajuste", f"M{33 + i}", "inteiro", E)]
    for i, a in enumerate(ATRIBUTOS):
        campos += [(f"atributo.{slug(a)}.base", f"Y{31 + i}", "inteiro", E), (f"atributo.{slug(a)}.ajuste", f"Z{31 + i}", "numero", E),
                   (f"atributo.{slug(a)}.total", f"AA{31 + i}", "inteiro", R)]
    for i, espaco in enumerate(("mao_1", "mao_2", "veste", "guardado_1", "guardado_2", "guardado_3", "guardado_4", "guardado_5")):
        campos += [(f"item.{espaco}", f"P{31 + i}", "texto", E), (f"item.{espaco}.volume", f"R{31 + i}", "numero", E)]
    for i in range(9):
        campos += [(f"familia.{i + 1}", f"T{31 + i}", "texto", E), (f"familia.{i + 1}.vaga", f"S{31 + i}", "texto", R)]
    for i, n in enumerate((1, 6, 10, 14, 18, 22, 26, 30)):
        campos.append((f"talento.{n}", f"AC{31 + i}", "texto", E))
    campos += [(f"talento.trilha.{i + 1}", f"AC{40 + i}", "texto", E) for i in range(3)]
    for chave, topo, dc, titulo in CARTAS:
        def c(col, dl):
            return anda(f"{col}{topo + dl}", 0, dc)
        for dl, textos in ((0, (("F", titulo),)), (2, (("F", "Nome"), ("H", "Classe"), ("K", "PE"))), (4, (("F", "Descrição"),)), (7, (("F", "Forma"), ("J", "Função"))),
                           (9, (("F", "Dano"), ("J", "Tipo de dano"))), (11, (("F", "Ação"), ("J", "Alcance e área"))), (13, (("F", "Melhorias"), ("K", "Peso"))),
                           (18, (("F", "Restrições"), ("K", "Peso"))), (21, (("F", "Inescapável"), ("J", "Certeiro"))), (22, (("F", "Conta"),)), (23, (("F", "Limite"),)),
                           (24, (("F", "Resolução e efeitos"),))):
            provas.update({c(col, dl): t for col, t in textos})
        for k, col, dl, tipo, parte in (("nome", "F", 3, "texto", E), ("classe", "H", 3, "inteiro", E), ("pe", "K", 3, "inteiro", R), ("descricao", "F", 5, "texto", E),
                                        ("forma", "F", 8, "texto", E), ("funcao", "J", 8, "texto", E), ("dano", "F", 10, "texto", E), ("tipo_de_dano", "J", 10, "texto", E),
                                        ("acao", "F", 12, "texto", E), ("alcance", "J", 12, "texto", E), ("inescapavel", "I", 21, "caixa", E), ("certeiro", "M", 21, "caixa", E),
                                        ("conta", "J", 22, "texto", R), ("limite", "J", 23, "texto", A), ("efeitos", "F", 25, "texto", E)):
            campos.append((f"{chave}.{k}", c(col, dl), tipo, parte))
        for grupo, base, total in (("melhoria", 14, 4), ("restricao", 19, 2)):
            for i in range(total):
                campos += [(f"{chave}.{grupo}.{i + 1}", c("F", base + i), "texto", E), (f"{chave}.{grupo}.{i + 1}.peso", c("K", base + i), "texto", E)]
    for chave, topo, dc, titulo in MAXIMAS:
        def c(col, dl):
            return anda(f"{col}{topo + dl}", 0, dc)
        d = chave == "dom"
        for dl, textos in ((1, (("G", titulo),)), (2, (("F", "Nome"), ("H", "Classe"), ("K", "PE"))), (4, (("F", "Descrição"),)), (7, (("F", "Efeito"),)),
                           (11, (("F", "Degrau" if d else "Dano / dados"), ("J", "Acerto" if d else "Pontos"))), (13, (("F", "Espaços" if d else "Ação"),)),
                           (14, (("F", "Alcance e área"),)), (17, (("F", "Melhorias e efeitos"),)), (22, (("F", "Limites e condições"),))):
            provas.update({c(col, dl): t for col, t in textos})
        for k, col, dl, tipo, parte in (("situacao", "F", 0, "texto", A), ("nome", "F", 3, "texto", E), ("classe", "H", 3, "texto", R if chave in ("tm", "dom") else E),
                                        ("pe", "K", 3, "texto", R), ("descricao", "F", 5, "texto", E), ("efeito", "F", 8, "texto", E),
                                        ("degrau" if d else "dano", "F", 12, "texto", E), ("acerto" if d else "pontos", "J", 12, "texto", R),
                                        ("espacos" if d else "acao", "J", 13, "texto", R if d else E), ("alcance", "F", 15, "texto", E), ("melhorias", "F", 18, "texto", E),
                                        ("limites", "F", 23, "texto", E)):
            campos.append((f"{chave}.{k}", c(col, dl), tipo, parte))
    return dict(nome="invocacao", aba="invocacoes", campos=campos, provas=provas, copias=[
        dict(prefixo=f"invocacao.{i + 1}", bloco=f"invocação {i + 1:02}", n=f"{i + 1:02}", dl=212 * (i // 4), dc=28 * (i % 4), **({"opcional": True} if i > 3 else {}))
        for i in range(16)])


def pessoal():
    S = "pessoal"
    em_uso = provas_de("AA6=Mão principal | AH6=Mão secundária | AO6=Vestindo | AA14=Carga / limite | AM14=Força exigida | AR14=Situação do traje | AA20=Equipável")
    yield unico("em_uso", S, "em_uso", list(campos_de("""
em_uso.principal.detalhe AA8 texto R
em_uso.principal.treino AA10 texto A
em_uso.principal.forca AA11 texto A
em_uso.secundaria.detalhe AH8 texto R
em_uso.secundaria.treino AH10 texto A
em_uso.secundaria.forca AH11 texto A
em_uso.vestindo.detalhe AO8 texto R
em_uso.vestindo.grau AO10 texto A
em_uso.vestindo.forca AO11 texto A
em_uso.situacao_do_traje AR15 texto E
carga.forca_exigida AM15 texto A""")), em_uso)
    colunas = (("nome", "AA", "texto", E), ("quantidade", "AD", "numero", E), ("categoria", "AF", "texto", R), ("maos", "AH", "texto", R), ("dado", "AI", "texto", R),
               ("propriedades", "AJ", "texto", R), ("forca", "AN", "texto", R), ("volume", "AO", "numero", R), ("grau", "AP", "texto", E), ("estigma", "AR", "texto", E),
               ("desgaste", "AU", "texto", E))
    cabecalho = ("AA20=Equipável | AD20=Quantidade | AF20=Categoria | AH20=Mãos | AI20=Dado | AJ20=Propriedades | AN20=Força | AO20=Volume | AP20=Grau | AR20=Estigma | "
                 "AU20=Desgaste | AA29=Equipáveis de escrita livre")
    yield unico("equipaveis", S, "equipáveis", [(f"equipavel.{i + 1}.{k}", f"{c}{21 + i}", t, p) for i in range(8) for k, c, t, p in colunas], provas_de(cabecalho))
    yield unico("equipaveis_livres", S, "equipáveis livres", [(f"equipavel_livre.{i + 1}.{k}", f"{c}{30 + i}", t, E) for i in range(6) for k, c, t, p in colunas],
                provas_de(cabecalho + " | AA36=Ler propriedades"))
    itens = provas_de("AB52=Itens do catálogo | AJ52=Itens de escrita livre | AA53=Item | AE53=Quantidade | AF53=Volume | AI53=Item ou descrição | AM53=Quantidade | "
                      "AN53=Volume por unidade | AP53=Item ou descrição | AT53=Quantidade | AU53=Volume por unidade | C56=Ofício de reparo | D59=Marcante | D83=Menor 1")
    yield unico("itens", S, "itens", [(f"item.{i + 1}.{k}", f"{c}{54 + i}", t, p) for i in range(12)
                                      for k, c, t, p in (("nome", "AA", "texto", E), ("quantidade", "AE", "inteiro", E), ("volume", "AF", "numero", R))], itens)
    yield unico("itens_livres", S, "itens livres", [(f"item_livre.{i + 1 + 10 * j}.{k}", f"{c}{54 + i}", t, E) for j, cs in enumerate((("AI", "AM", "AN"), ("AP", "AT", "AU")))
                                                    for i in range(10) for k, c, t in zip(("nome", "quantidade", "volume"), cs, ("texto", "inteiro", "numero"))], itens)
    yield unico("identidade_pessoal", S, "identidade", list(campos_de("""
pessoal.idade J11 texto E
pessoal.altura O11 texto E
pessoal.genero T11 texto E
pessoal.olhos J15 texto E
pessoal.cabelo O15 texto E
pessoal.pele T15 texto E
pessoal.traco J18 texto E
pessoal.aparencia C22 texto E
pessoal.cicatrizes N22 texto E
pessoal.personalidade C27 texto E
pessoal.lacos N27 texto E
pessoal.historia C36 texto E
pessoal.legados C46 texto E""")), provas_de("J10=Idade | O10=Altura | T10=Gênero | J14=Olhos | O14=Cabelo | T14=Pele | J17=Traço | D21=Aparência | O21=Cicatrizes | "
                                           "D26=Personalidade | O26=Laços e anotações | D35=História | D45=Legados de história | C52=Origem"))


def missoes():
    campos = [(f"{i + 1}.{k}", f"{c}{9 + i}", t, p) for i in range(25) for k, c, t, p in (
        ("nome", "C", "texto", E), ("tipo", "E", "texto", E), ("adicional", "F", "texto", E), ("desconto", "G", "texto", E), ("xp", "H", "inteiro", R), ("data", "S", "texto", E))]
    faixas = [f"{25 * b + 1:03}–{25 * b + 25:03}" for b in range(20)]
    topo = {"C7": "Missão", "E7": "Tipo de missão", "F7": "Adicional", "G7": "Desconto", "H7": "XP recebido", "S8": "Data · salário"}
    yield dict(nome="missoes", aba="missoes", campos=campos, provas={"C8": "Missões {n}"}, copias=[
        dict(prefixo=f"missoes.{b + 1}", bloco=f"missões {faixas[b]}", n=faixas[b], dl=26 * b, dc=0,
             provas={**topo, **({f"C{34 + 26 * b}": f"Missões {faixas[b + 1]}"} if b < 19 else {"B529": "◇"})}) for b in range(20)])
    yield unico("limiar", "missoes", "xp", list(campos_de("""
xp.falta G5 texto A
xp.feito H5 caixa E
xp.feito.missao S5 inteiro E""")), provas_de("C4=XP anterior | E4=XP total | F4=Nível atual | S4=Feito · missão | C6=Caderno de campo"))


REGRAS = (("nivel_inicial", "Nível inicial", "inteiro"), ("atributos_pontos", "Pontos de atributo iniciais", "inteiro"), ("atributos_teto_criacao", "Teto de atributo · criação", "inteiro"),
          ("atributos_teto", "Teto de atributo · progressão", "inteiro"), ("pericias_com_oficio", "Perícias · com ofícios", "inteiro"), ("oficios_criacao", "Ofícios · criação", "inteiro"),
          ("pericias_sem_oficio", "Perícias · sem ofícios", "inteiro"), ("deslocamento_base", "Deslocamento base", "numero"), ("morrendo_aguentar", "Morrendo · Aguentar", "porcento"),
          ("morrendo_insistir_1", "Morrendo · Insistir · 1ª vez", "porcento"), ("morrendo_insistir_2", "Morrendo · Insistir · seguintes", "porcento"),
          ("morrendo_teto", "Morrendo · teto de Insistir", "inteiro"), ("morrendo_prazo", "Morrendo · prazo", "inteiro"), ("vida_rolada", "Vida rolada", "texto"))
FAMILIAS_INVOCACAO = (("invocacao_familias_abertas_padrao", "Abertas · Autônoma · padrão"), ("invocacao_familias_livres_padrao", "Livres · Autônoma · padrão"),
                      ("invocacao_familias_abertas_parceria", "Abertas · Parceria / Múltiplas"), ("invocacao_familias_livres_parceria", "Livres · Parceria / Múltiplas"),
                      ("invocacao_familias_abertas_principal", "Abertas · Invocação Principal"), ("invocacao_familias_livres_principal", "Livres · Invocação Principal"),
                      ("invocacao_familias_livres_nao_autonoma", "Não autônoma · Livres adicionais"))
FAMILIAS_TECNICA = (("familias_livres", "Famílias Livres"), ("familias_fechadas", "Famílias Fechadas"))


def cartao(nome, titulo, topo, passo, total, campos, provas, largura=2):
    """Cartão das Configurações: duas colunas (C e K), de cima pra baixo. {n} é o número com dois dígitos."""
    return dict(nome=nome, aba="configuracoes", campos=list(campos_de(campos)), provas={f"C{topo}": titulo + " {n}", **provas_de(provas)}, copias=[
        dict(prefixo=f"{nome}.{i + 1}", bloco=f"{titulo} {i + 1:02}", n=f"{i + 1:02}", dl=passo * (i // largura), dc=8 * (i % largura)) for i in range(total)])


def configuracoes():
    C = "configuracoes"
    yield unico("efeitos", C, "bônus", [(f"efeito.{i + 1}.{k}", f"{c}{16 + i}", t, E) for i in range(30) for k, c, t in (
        ("ligado", "C", "caixa"), ("caixa", "D", "texto"), ("como", "G", "texto"), ("valor", "I", "numero"), ("tipo_de_fonte", "L", "texto"), ("fonte", "N", "texto"))],
        provas_de("C15=Usar | D15=Caixa afetada | G15=Operação | I15=Valor | L15=Tipo de fonte | N15=Fonte ou motivo | C47=Regras de campanha"))
    yield unico("efeitos_resumo", C, "bônus", [("efeitos.resumo", "I13", "texto", A)], provas_de("C13=Bônus e mudanças"))
    for nome, inicio, linhas, livro in (("regras", 50, REGRAS, "Livro"), ("familias_invocacao", 136, [(*x, "inteiro") for x in FAMILIAS_INVOCACAO], "Sistema"),
                                        ("familias_tecnica", 147, [(*x, "inteiro") for x in FAMILIAS_TECNICA], "Sistema")):
        provas = {f"{c}{inicio - 1}": t for c, t in (("C", "Regra" if nome == "regras" else "Limite"), ("G", livro), ("I", "Campanha"), ("L", "Em uso"),
                                                    ("N", "Motivo" if nome == "regras" else "Conferência"))}
        campos = []
        for i, (chave, rotulo, tipo) in enumerate(linhas):
            provas[f"C{inicio + i}"] = rotulo
            campos += [(f"regra.{chave}", f"L{inicio + i}", "texto", R), (f"regra.{chave}.livro", f"G{inicio + i}", tipo, R),
                       (f"regra.{chave}.campanha", f"I{inicio + i}", tipo, E), (f"regra.{chave}.motivo", f"N{inicio + i}", "texto", E if nome == "regras" else A)]
        yield unico(nome, C, {"regras": "regras de campanha", "familias_invocacao": "famílias de invocações", "familias_tecnica": "limites de famílias da técnica"}[nome], campos, provas)
    provas = provas_de("C67=Nível | G67=Livro | I67=Campanha | L67=Custo em uso | N67=XP acumulado | C97=30")
    campos = []
    for n in range(1, 30):
        provas[f"C{67 + n}"] = str(n)
        campos += [(f"regra.xp.{n}", f"L{67 + n}", "texto", R), (f"regra.xp.{n}.livro", f"G{67 + n}", "inteiro", R), (f"regra.xp.{n}.campanha", f"I{67 + n}", "inteiro", E)]
    yield unico("xp_por_nivel", C, "XP por nível", campos, provas)
    provas = provas_de("C101=Nível | G101=Dado | I101=Rolagem | L101=Ganho | N101=Observações | C102=1")
    campos = [("vida_rolada.situacao", "I99", "texto", A)]
    for n in range(2, 31):
        provas[f"C{101 + n}"] = str(n)
        campos += [(f"vida_rolada.{n}.{k}", f"{c}{101 + n}", t, p) for k, c, t, p in (("rolagem", "I", "inteiro", E), ("ganho", "L", "texto", R), ("obs", "N", "texto", E))]
    yield unico("vida_rolada", C, "vida rolada", campos, provas)
    yield cartao("cadastro", "Cadastro", 155, 29, 25, "\n".join(
        ["tipo C157 texto E", "visto G157 caixa E", "nome C159 texto E", "texto C174 texto E", "situacao C179 texto A"]
        + [f"{k}.{i + 1} {c}{160 + i} texto {p}" for i in range(13) for k, c, p in (("rotulo", "C", "R"), ("campo", "E", "E"))]),
        "C156=Tipo | G156=Visto do mestre | C158=Nome | C173=Efeito e descrição")
    caminho = ("vida_inicial vida_por_nivel dado_de_vida pe_por_nivel atributo_natural_1 atributo_natural_2 pericia_fixa_1 pericia_fixa_2 troca_pericias_por_arma treino_de_arma").split()
    rotulos = ("Vida inicial|Vida por nível|Dado de vida|Pe por nível|Atributo natural 1|Atributo natural 2|Perícia fixa 1|Perícia fixa 2|Troca perícias por arma|"
               "Treino de arma").split("|")
    campos = [("caminho_proprio.visto", "G535", "caixa", E), ("caminho_proprio.nome", "C537", "texto", E), ("caminho_proprio.observacoes", "C565", "texto", E),
              ("caminho_proprio.situacao", "C569", "texto", A)]
    provas = provas_de("C533=Caminho próprio | C534=Tipo | G534=Visto do mestre | C535=Caminho | C536=Nome | C564=Observações | C572=Habilidades do Caminho por nível")
    for i, (k, t) in enumerate(zip(caminho, rotulos)):
        provas[f"C{538 + i}"] = t
        campos.append((f"caminho_proprio.{k}", f"F{538 + i}", "texto", E))
    for i in range(13):
        provas[f"C{548 + i}"] = f"Categoria de arma {i + 1}"
        campos.append((f"caminho_proprio.categoria_de_arma.{i + 1}", f"F{548 + i}", "texto", E))
    for l, n in ((574, 2), (577, 7), (580, 15), (583, 23), (586, 30)):
        provas[f"C{l}"] = str(n)
        campos += [(f"caminho_proprio.habilidade.{n}.nome", f"D{l}", "texto", E), (f"caminho_proprio.habilidade.{n}.texto", f"C{l + 1}", "texto", E)]
    yield unico("caminho_proprio", C, "Caminho próprio", campos, provas)
    campos = list(campos_de("""
trilha_propria.visto O535 caixa E
trilha_propria.nome K537 texto E
trilha_propria.caminho N538 texto E
trilha_propria.base N539 texto E
trilha_propria.observacoes K565 texto E
trilha_propria.situacao K569 texto A"""))
    provas = provas_de("K533=Trilha própria | K534=Tipo | O534=Visto do mestre | K535=Trilha | K536=Nome | K538=Caminho | K539=Base do livro | K564=Observações | "
                       "K572=Habilidades da Trilha por nível")
    for l, n in ((574, 2), (577, 11), (580, 19), (583, 27)):
        provas[f"K{l}"] = str(n)
        campos += [(f"trilha_propria.habilidade.{n}.nome", f"L{l}", "texto", E), (f"trilha_propria.habilidade.{n}.texto", f"K{l + 1}", "texto", E)]
    yield unico("trilha_propria", C, "Trilha própria", campos, provas)
    tipo = "C{0}=Tipo | G{0}=Visto do mestre | C{1}=Nome | "
    yield cartao("forma_propria", "Forma", 593, 14, 5, """
visto G595 caixa E
nome C597 texto E
base F598 texto E
descricao C600 texto E
situacao C604 texto A""", tipo.format(594, 596) + "C595=Forma | C598=Base do livro | C599=Descrição")
    yield cartao("familia_propria", "Família", 639, 14, 10, """
visto G641 caixa E
nome C643 texto E
estado F644 texto R
descricao C646 texto E
situacao C651 texto A""", tipo.format(640, 642) + "C641=Família | C644=Estado na ficha | C645=Descrição")
    yield cartao("dano_proprio", "Tipo de dano", 712, 28, 10, """
visto G714 caixa E
nome C714 texto E
definicao C718 texto E
efeito C725 texto E
situacao C737 texto A""", "C713=Nome | G713=Visto do mestre | C717=Definição | C724=Efeito e requisitos")
    yield cartao("aptidao_propria", "Aptidão ou bênção", 855, 27, 10, """
tipo C857 texto E
visto G857 caixa E
nome C859 texto E
base F860 texto E
categoria F861 texto E
nivel_minimo F862 texto E
refino F863 texto E
escolha F864 texto E
requisitos C867 texto E
efeito C873 texto E
situacao C879 texto A""", tipo.format(856, 858) + "C860=Base do livro | C861=Categoria de efeito | C862=Nível mínimo | C863=Refino / lapidação | C864=Escolha | C866=Requisitos | C872=Efeito")
    yield cartao("talento_proprio", "Talento", 993, 25, 10, """
visto G995 caixa E
nome C997 texto E
base F998 texto E
categoria F999 texto E
rota F1000 texto E
requisitos C1003 texto E
efeito C1009 texto E
situacao C1015 texto A""", tipo.format(994, 996) + "C995=Talento | C998=Base do livro | C999=Categoria de efeito | C1000=Rota | C1002=Requisitos | C1008=Efeito")
    yield cartao("tipo_entidade", "Tipo de entidade", 1121, 28, 10, """
nome C1123 texto E
vida F1126 texto E
talisma F1127 texto E
reserva F1129 texto E
descricao C1138 texto E""", "C1122=Nome | C1126=Vida | C1127=Talismã | C1129=Reserva de PE | C1137=Descrição")
    yield cartao("talento_entidade", "Talento de entidade", 1262, 28, 20, """
nome C1264 texto E
categoria F1267 texto E
efeito C1279 texto E""", "C1263=Nome | C1267=Categoria de efeito | C1278=Efeito")


def moldes():
    yield from pessoal()
    yield from missoes()
    yield from configuracoes()
    yield from amaldicoada()
    yield unico("invocador", "invocacoes", "invocador", list(campos_de("""
invocador.nivel F5 inteiro R
invocador.maestria L5 inteiro R
invocador.trilha S5 texto R
invocador.defesa_usa Z5 texto E
invocador.parcela_da_defesa F7 inteiro R
invocador.ativas L7 texto R
invocador.corpos_mantidos S7 texto R
invocador.repertorio_usa Z7 texto E""")), provas_de(
        "F4=Nível do invocador | L4=Maestria | S4=Trilha | Z4=Defesa usa | F6=Parcela da defesa | L6=Ativas · máximo | S6=Corpos mantidos | Z6=Repertório usa | F9=Quarteto 1*"))
    yield invocacao()


def vale(achado, esperado):
    return achado.startswith(esperado[:-1]) if esperado.endswith("*") else achado == esperado


def main():
    csvs = {}
    for aba in ABAS:
        with (PASTA / f"{aba}.csv").open(encoding="utf-8", newline="") as f:
            csvs[aba] = list(csv.reader(f))

    def lido(aba, celula):
        l, c = posicao(celula)
        return " ".join(csvs[aba][l][c].split()) if l < len(csvs[aba]) and c < len(csvs[aba][l]) else ""

    erros, campos, vistas, chaves = [], [], set(), set()
    for aba, marcas in ANCORAS.items():
        erros += [f"âncora {aba}!{c}: esperava {t!r}, li {lido(aba, c)!r}" for c, t in marcas.items() if not vale(lido(aba, c), t)]
    for chave, aba, bloco, celula, rot, rotulo, tipo, parte in itens():
        if lido(aba, rot) != rotulo:
            erros.append(f"{chave} {aba}!{rot}: esperava {rotulo!r}, li {lido(aba, rot)!r}")
        if chave in chaves:
            erros.append(f"chave repetida: {chave}")
        if (aba, celula) in vistas:
            erros.append(f"célula repetida: {aba}!{celula} ({chave})")
        chaves.add(chave)
        vistas.add((aba, celula))
        if tipo == "caixa" and lido(aba, celula) not in ("TRUE", "FALSE"):
            erros.append(f"{chave} {aba}!{celula}: não é caixa de marcar ({lido(aba, celula)!r})")
        provas = {rot: rotulo, **PROVAS.get((aba, bloco, re.match("[A-Z]+", celula)[0]), {})}
        erros += [f"{chave} {aba}!{c}: prova {t!r}, li {lido(aba, c)!r}" for c, t in provas.items() if lido(aba, c) != t]
        campos.append(dict(chave=chave, aba=aba, bloco=bloco, celula=celula, provas=provas, tipo=tipo, parte=parte))
    prontos, total = [], len(campos)
    for m in moldes():
        for copia in m["copias"]:
            dl, dc = copia["dl"], copia["dc"]
            provas = {**{anda(c, dl, dc): t.replace("{n}", copia["n"]) for c, t in m["provas"].items()}, **copia.get("provas", {})}
            celulas = [anda(c, dl, dc) for _, c, _, _ in m["campos"]]
            vazia = copia.get("opcional") and not any(lido(m["aba"], c) for c in [*provas, *celulas])
            erros += [f"{copia['bloco']} {m['aba']}!{c}: prova {t!r}, li {lido(m['aba'], c)!r}" for c, t in provas.items()
                      if not vazia and not vale(lido(m["aba"], c), t)]
            for (sufixo, _, tipo, _), celula in zip(m["campos"], celulas):
                chave = ".".join(x for x in (copia["prefixo"], sufixo) if x)
                if chave in chaves or (m["aba"], celula) in vistas or (celula in provas and not provas[celula].endswith("*")):
                    erros.append(f"repetido ou em cima de rótulo: {chave} {m['aba']}!{celula}")
                chaves.add(chave)
                vistas.add((m["aba"], celula))
                if tipo == "caixa" and not vazia and lido(m["aba"], celula) not in ("TRUE", "FALSE"):
                    erros.append(f"{chave} {m['aba']}!{celula}: não é caixa de marcar ({lido(m['aba'], celula)!r})")
                total += 1
        prontos.append(m)
    if erros:
        sys.exit("\n".join(erros))
    texto = json.dumps(dict(esquema=2, abas={k: dict(titulo=t, gid=g) for k, (t, g) in ABAS.items()}, ancoras=ANCORAS, campos=campos, moldes=prontos),
                       ensure_ascii=False, indent=0)
    SAIDA.write_text(texto + "\n", encoding="utf-8", newline="\n")
    print(len(campos), "campos fixos,", total, "com os moldes")


if __name__ == "__main__":
    main()
