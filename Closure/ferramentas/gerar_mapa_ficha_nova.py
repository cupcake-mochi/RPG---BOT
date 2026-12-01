"""Gera src/closure_bot/ficha_nova/mapa.json: cada célula que o bot lê da ficha nova (30/11/2026), com o rótulo.

Uso: python ferramentas/gerar_mapa_ficha_nova.py [pasta com principal.csv, pessoal.csv e missoes.csv]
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
ABAS = {"principal": ("Ficha Principal", 811202), "pessoal": ("Ficha Pessoal", 811203), "missoes": ("Missões e XP", 815140)}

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
            ("trilha", "P6", "P5", "Trilha", "texto", "entrada"), ("origem", "AH6", "AH5", "Origem", "texto", "entrada"),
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
}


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
        erros += [f"âncora {aba}!{c}: esperava {t!r}, li {lido(aba, c)!r}" for c, t in marcas.items() if lido(aba, c) != t]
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
    if erros:
        sys.exit("\n".join(erros))
    texto = json.dumps(dict(esquema=1, abas={k: dict(titulo=t, gid=g) for k, (t, g) in ABAS.items()}, ancoras=ANCORAS, campos=campos),
                       ensure_ascii=False, indent=0)
    SAIDA.write_text(texto + "\n", encoding="utf-8", newline="\n")
    print(len(campos), "campos")


if __name__ == "__main__":
    main()
