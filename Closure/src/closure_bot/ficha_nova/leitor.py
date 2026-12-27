"""Leitor da ficha nova: CSV por aba (export?format=csv&gid=), rótulo conferido, tipo conferido. Só lê.

O gviz não serve aqui: ele adivinha tipo por coluna e troca valor de lugar (30/11/2026: CB23 voltou com o Bloqueio).
A capa e os cabeçalhos mostram a Kasumi Miwa de exemplo enquanto a ficha está vazia; nenhuma célula delas está no mapa.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..ficha_leitor import Campo, FichaIlegivel, id_da_planilha

VERSAO = "ficha-2026"
URL = "https://docs.google.com/spreadsheets/d/{id}/export?format=csv&gid={gid}"
LIMITE_BYTES = 3_000_000  # a oficial limpa tem 8 a 23 KB por aba e 123 KB nas invocações (4 de 16 criadas)
ERROS = ("#REF!", "#N/A", "#N/D", "#NAME?", "#NOME?", "#VALUE!", "#VALOR!", "#DIV/0!", "#NUM!", "#NÚM!", "#NULL!", "#ERROR!",
         "#ERRO!", "#SPILL!", "#CALC!")


@lru_cache(maxsize=1)
def mapa() -> dict:
    """O mapa.json com os moldes abertos: "campos" traz todos, um por célula; "blocos" as provas de cada um, sem repetir."""
    m = json.loads((Path(__file__).parent / "mapa.json").read_text(encoding="utf-8"))
    opcionais = {}
    for molde in m["moldes"]:
        for copia in molde["copias"]:
            dl, dc = copia["dl"], copia["dc"]
            provas = {**{_anda(c, dl, dc): t.replace("{n}", copia["n"]) for c, t in molde["provas"].items()}, **copia.get("provas", {})}
            novos = [dict(chave=".".join(x for x in (copia["prefixo"], sufixo) if x), aba=molde["aba"], bloco=copia["bloco"],
                          celula=_anda(celula, dl, dc), provas=provas, tipo=tipo, parte=parte) for sufixo, celula, tipo, parte in molde["campos"]]
            m["campos"] += novos
            if copia.get("opcional"):
                opcionais[copia["bloco"]] = (molde["aba"], [*provas, *(c["celula"] for c in novos)])
    blocos: dict[str, dict[tuple[str, str], str]] = {}
    for c in m["campos"]:
        blocos.setdefault(c["bloco"], {}).update({(c["aba"], celula): t for celula, t in c["provas"].items()})
    return {**m, "blocos": blocos, "opcionais": opcionais}


def _anda(celula: str, dl: int, dc: int) -> str:
    l, c = posicao(celula)
    n, letras = c + dc + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        letras = chr(65 + r) + letras
    return f"{letras}{l + dl + 1}"


def _vale(achado: str, rotulo: str) -> bool:
    """Rótulo com * no fim vale pelo começo (a ficha completa o texto com nome ou aviso)."""
    if rotulo in ("Escolha da trilha 1", "Escolha da trilha 2", "Escolha da trilha 3"):
        nivel = 8 * int(rotulo[-1])
        return achado in (rotulo, f"{rotulo} · ⚠ chega no nível {nivel} dela",
                          f"{rotulo} · ⚠ só na invocação principal")
    return achado.startswith(rotulo[:-1]) if rotulo.endswith("*") else achado == rotulo


@dataclass
class Leitura:
    ficha: dict[str, Campo]
    recusados: dict[str, str] = field(default_factory=dict)   # bloco -> por que nada dele foi usado
    invalidos: dict[str, str] = field(default_factory=dict)   # chave -> valor fora do tipo
    erros_da_ficha: dict[str, str] = field(default_factory=dict)  # chave -> erro de fórmula (#REF! etc.), culpa da ficha
    nao_criados: set[str] = field(default_factory=set)        # blocos que a ficha ainda não criou (invocações 05 a 16)


SEM_ENERGIA = "Restrição Celestial · Sem Energia"
CORPORAL = "Restrição Celestial · Restrição corporal"
ACEITAM_SEM_TECNICA = {"Latente", "Receptáculo", "Descendente", "Encarnado", "Híbrido"}
BASES = ACEITAM_SEM_TECNICA | {"Corpo Amaldiçoado", SEM_ENERGIA, CORPORAL}


@dataclass(frozen=True)
class Origem:
    base: str
    sem_energia: bool


def origem_efetiva(ficha: dict[str, Campo]) -> Origem:
    """Espelha a base e a rota de um cadastro sem substituir o nome que o mestre precisa conferir."""
    def v(chave):
        return ficha[chave].valor if chave in ficha else ""

    nome = v("origem")
    if (curto := nome.removesuffix(" · Sem Técnica")) in ACEITAM_SEM_TECNICA:
        nome = curto
    if not nome or nome in BASES:
        return Origem(nome, nome == SEM_ENERGIA)
    for i in range(1, 26):
        p = f"cadastro.{i}."
        if (v(p + "tipo") != "Origem" or v(p + "nome") != nome
                or p + "situacao" not in ficha or v(p + "situacao")):
            continue
        # Os campos de um cadastro mudam de significado conforme o tipo escolhido.
        base = v(p + "campo.6") if v(p + "rotulo.6") == "Base do livro" else ""
        rota = v(p + "campo.5") if v(p + "rotulo.5") == "Rota" else ""
        return Origem(base if base in BASES else "", rota == "Técnica Marcial sem energia")
    return Origem("", False)


@lru_cache(maxsize=None)
def posicao(celula: str) -> tuple[int, int]:
    letras, linha = re.fullmatch(r"([A-Z]+)(\d+)", celula).groups()
    coluna = 0
    for letra in letras:
        coluna = coluna * 26 + ord(letra) - 64
    return int(linha) - 1, coluna - 1


def _celula(linhas: list[list[str]], celula: str) -> str:
    l, c = posicao(celula)
    return linhas[l][c].strip() if l < len(linhas) and c < len(linhas[l]) else ""


def _junto(texto: str) -> str:
    return " ".join(texto.split())


def converter(texto: str, tipo: str):
    """Valor no tipo do campo. "" é vazio e sempre vale, menos na caixa. ValueError se não for do tipo."""
    texto = texto.strip()
    if tipo == "texto":
        return texto
    if tipo == "caixa":
        if texto.upper() in ("TRUE", "VERDADEIRO"):
            return 1
        if texto.upper() in ("FALSE", "FALSO"):
            return 0
        raise ValueError("não é caixa de marcar")
    if texto == "":
        return ""
    plano = texto.replace("−", "-").replace("–", "-")
    if tipo == "inteiro":
        if re.fullmatch(r"[+-]?\d+", plano):
            return int(plano)
        raise ValueError("não é número inteiro")
    if tipo == "numero":
        if re.fullmatch(r"[+-]?\d+(?:[,.]\d+)?", plano):
            n = float(plano.replace(",", "."))
            return int(n) if n.is_integer() else n
        raise ValueError("não é número")
    if tipo == "porcento":  # "25,00%" -> 0.25; a campanha também pode escrever 0,25
        m = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*(%?)", plano)
        if m:
            return float(m[1].replace(",", ".")) / (100 if m[2] else 1)
        raise ValueError("não é porcentagem")
    if tipo == "rolagem":  # "d20", "d20 + 1", "d20 − 1", "2d10 + 0", "+1" ou "3": fica o texto, conferido
        if re.fullmatch(r"(?:\d*d\d+)(?:\s*[+-]\s*\d+)?|[+-]?\d+", plano):
            return plano if "d" in plano else int(plano)
        raise ValueError("não é rolagem nem bônus")
    if tipo == "metros":
        m = re.fullmatch(r"(\d+(?:[,.]\d+)?)\s*m(?:etros?)?", plano)
        if m:
            n = float(m[1].replace(",", "."))
            return int(n) if n.is_integer() else n
        raise ValueError("não é distância em metros")
    if tipo == "dinheiro":
        m = re.fullmatch(r"(-?)\s*¥?\s*(-?)(\d{1,3}(?:\.\d{3})+|\d+)", plano)
        if m:
            return int(m[3].replace(".", "")) * (-1 if m[1] or m[2] else 1)
        raise ValueError("não é valor em ienes")
    raise ValueError(f"tipo desconhecido: {tipo}")


def _ancora_valida(aba, celula, valor, rotulo):
    # B5 acompanha a rota em B12. Em branco a fórmula exibe apenas "Técnica".
    if (aba, celula, rotulo) == ("amaldicoada", "B5", "Fundamento"):
        return valor in ("Fundamento", "Técnica", "Sem Técnica · Manejos", "Técnica Marcial · Katas")
    return _vale(valor, rotulo)


def _reinicio(grade, leitura):
    """Os dois números existem apenas após um reinício manual da progressão."""
    base, corte = _celula(grade, "S2"), _celula(grade, "S3")
    if not (base or corte) or "xp" in leitura.recusados:
        return
    provas = {"Q1": "XP acumulado", "R1": "Nível", "S4": "Feito · missão"}
    if any(_junto(_celula(grade, c)) != valor for c, valor in provas.items()):
        leitura.invalidos["xp.reinicio"] = "Confira os cabeçalhos de Missões e XP!Q1:S4"
        return
    for ref, bruto in (("S2", base), ("S3", corte), ("R2", _celula(grade, "R2"))):
        if bruto.upper() in ERROS:
            leitura.erros_da_ficha["xp.reinicio"] = f"Missões e XP!{ref}: {bruto}"
            return
    try:
        piso, linha = converter(base, "inteiro"), converter(corte, "inteiro")
        if piso == "" or linha == "" or not 1 <= piso <= 30 or not 0 <= linha <= 527:
            raise ValueError("informe um nível de 1 a 30 e uma linha de corte de 0 a 527")
        if converter(_celula(grade, "R2"), "inteiro") != piso:
            raise ValueError("o início da tabela de XP em R2 diverge do nível de reinício")
    except ValueError as erro:
        leitura.invalidos["xp.reinicio"] = f"Missões e XP!S2:S3: {erro}"
        return
    leitura.ficha["xp.reinicio.nivel"] = Campo(piso, "Missões e XP!S2", "entrada")
    leitura.ficha["xp.reinicio.linha"] = Campo(linha, "Missões e XP!S3", "entrada")


def de_abas(abas: dict[str, list[list[str]]], *, renomeada: bool | None = None) -> Leitura:
    """{"principal": linhas do CSV, "pessoal": ..., e assim por diante} -> Leitura. Âncora fora do lugar derruba tudo."""
    m = mapa()
    # O CSV público é lido por GID e não traz o nome da guia. A nova revisão
    # identifica o cálculo em D1. No lote privado usamos os títulos verificados.
    if renomeada is None:
        renomeada = _junto(_celula(abas.get("amaldicoada", []), "D1")) == "記録 / CÁLCULO DA TÉCNICA"
    titulos = titulos_leitura(renomeada)
    fora = [f"{titulos[aba]}!{celula} devia ser “{rotulo}”" + (f" e está “{achado}”" if achado else " e está vazia")
            for aba, marcas in m["ancoras"].items() for celula, rotulo in marcas.items()
            if not _ancora_valida(aba, celula, achado := _junto(_celula(abas.get(aba, []), celula)), rotulo)]
    if fora:
        if len(fora) == sum(len(x) for x in m["ancoras"].values()):
            raise FichaIlegivel("não reconheci essa planilha como a ficha nova do Ciclo Maldito")
        raise FichaIlegivel("a ficha está com linha, coluna ou rótulo fora do lugar (" + "; ".join(fora[:3]) + "). Não li nada, pra não "
                            "pegar a célula errada. Desfaça a mudança ou comece de uma cópia nova da oficial")
    r = Leitura({"formato.versao": Campo(VERSAO, "", "cabeçalho"), "ficha.sistema": Campo("Ciclo Maldito", "", "cabeçalho")})
    for bloco, (aba, celulas) in m["opcionais"].items():
        if not any(_celula(abas[aba], celula) for celula in celulas):
            r.nao_criados.add(bloco)
    for bloco, provas in m["blocos"].items():
        if bloco in r.nao_criados:
            continue
        for (aba, celula), rotulo in provas.items():
            if not _vale(_junto(_celula(abas[aba], celula)), rotulo):
                r.recusados[bloco] = f"{titulos[aba]}!{celula} devia ser “{rotulo.rstrip('*')}”"
                break
    travessao = None
    for c in m["campos"]:
        if c["bloco"] in r.recusados or c["bloco"] in r.nao_criados:
            continue
        onde = f"{titulos[c['aba']]}!{c['celula']}"
        bruto = _celula(abas[c["aba"]], c["celula"])
        if bruto == "—" and c["chave"] == "pericia.sentir_energia.bonus":
            # A rota de um cadastro só é conhecida após a leitura de Configurações.
            travessao = (c["chave"], onde, c["parte"])
            continue
        if bruto.upper() in ERROS:
            r.erros_da_ficha[c["chave"]] = f"{onde}: {bruto}"
            continue
        try:
            r.ficha[c["chave"]] = Campo(converter(bruto, c["tipo"]), onde, c["parte"])
        except ValueError as erro:
            r.invalidos[c["chave"]] = f"{onde}: {erro} ({bruto[:40]})"
    if travessao:
        chave, onde, parte = travessao
        if origem_efetiva(r.ficha).sem_energia:
            r.ficha[chave] = Campo("", onde, parte)
        else:
            r.invalidos[chave] = f"{onde}: não é rolagem nem bônus (—)"
    _reinicio(abas["missoes"], r)
    # B105 era só uma legenda nas edições antigas. Na atual, indica a quantidade
    # de talentos grátis permitida e informa quando há excesso. Guardamos o
    # resumo no mesmo conjunto de campos que a Carteira arquiva para conferir.
    if "talentos" not in r.recusados:
        resumo = _junto(_celula(abas["amaldicoada"], "B105"))
        onde = f"{titulos['amaldicoada']}!B105"
        if re.match(r"TALENTOS GRÁTIS · \d+ de \d+ usados\b", resumo):
            r.ficha["talento_gratis.contagem"] = Campo(resumo, onde, "aviso")
        elif resumo.upper() in ERROS:
            r.erros_da_ficha["talento_gratis.contagem"] = f"{onde}: {resumo}"
    # As seis guias continuam sendo a fonte dos totais. Os painéis só acrescentam
    # entradas sem equivalente nas guias de cálculo.
    incorporar(abas, r, titulos)
    _derivar(r)
    return r


def _derivar(r: Leitura) -> None:
    """Contagem dos marcos (a ficha antiga exportava o total) e provas cruzadas entre abas."""
    def v(chave):
        return r.ficha[chave].valor if chave in r.ficha else None
    for a, b, aba in (("nivel", "xp.nivel", "Missões e XP"), ("xp", "xp.total", "Missões e XP"), ("nivel", "invocador.nivel", "Fichas de Invocações")):
        if a in r.ficha and b in r.ficha and v(a) != v(b):
            raise FichaIlegivel(f"a Ficha Principal e {aba} não batem em {a} ({v(a)} e {v(b)}): a planilha pode estar "
                                "recalculando. Espere uns segundos e mande de novo")
    nivel = v("nivel")
    if isinstance(nivel, int) and "marcos" not in r.recusados:
        escolhas = [c.valor for k, c in r.ficha.items() if re.fullmatch(r"marco_nivel\.\d+\.escolha", k) and int(k.split(".")[1]) <= nivel]
        for chave, nome in (("refino", "Refino"), ("corpo", "Corpo"), ("leque", "Leque")):
            r.ficha["marco." + chave] = Campo(escolhas.count(nome), "Ficha Principal!BL59:BL65", "entrada")
        r.ficha["marcos.escolhidos"] = Campo(sum(1 for e in escolhas if e), "Ficha Principal!BL59:BL65", "entrada")


def linhas_csv(texto: str) -> list[list[str]]:
    if texto.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        raise FichaIlegivel("a planilha não está aberta pra leitura pelo link")
    try:
        return list(csv.reader(io.StringIO(texto), strict=True))
    except csv.Error as erro:
        raise FichaIlegivel("o Google devolveu uma aba fora do formato") from erro


async def _baixar(sessao, pid: str, gid: int) -> str | None:
    """O CSV da aba; None se a planilha não tem esse gid (o Google responde 400)."""
    async with sessao.get(URL.format(id=pid, gid=gid)) as resposta:
        if resposta.status == 400:
            return None
        if resposta.status != 200:
            raise FichaIlegivel("a planilha não está aberta pra leitura pelo link"
                                if resposta.status in (401, 403, 404) else f"o Google respondeu {resposta.status}")
        corpo = b""
        async for pedaco in resposta.content.iter_chunked(65536):
            corpo += pedaco
            if len(corpo) > LIMITE_BYTES:
                raise FichaIlegivel("a aba da ficha é grande demais")
    return corpo.decode("utf-8", errors="replace")


async def de_link_novo(link: str, *, sessao=None, espera: float = 60) -> Leitura | None:
    """Lê a ficha nova pelo link aberto. None quando a planilha não é a ficha nova (aí vale o leitor antigo)."""
    import aiohttp

    pid = id_da_planilha(link)
    propria = sessao is None
    sessao = sessao or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=espera))
    abas = mapa()["abas"]
    try:
        textos = await asyncio.gather(*(_baixar(sessao, pid, a["gid"]) for a in abas.values()))
        if all(t is not None for t in textos):
            grades = {nome: linhas_csv(t) for nome, t in zip(abas, textos)}
            await completar(sessao, pid, grades)
            return de_abas(grades)
    except (aiohttp.ClientError, asyncio.TimeoutError) as erro:
        raise FichaIlegivel("não deu pra baixar a planilha agora") from erro
    finally:
        if propria:
            await sessao.close()
    if all(t is None for t in textos):
        return None
    faltam = [a["titulo"] for a, t in zip(abas.values(), textos) if t is None]
    raise FichaIlegivel("a ficha está sem a aba " + ", ".join(faltam) + ": comece de uma cópia nova da oficial")


# Interfaces opcionais da ficha de 16 invocações.
GUIAS = {
    "inv_v2": ("A1", "CM-INV-V2", "Invocações"),
    "a3_v2": ("A2", "CM-A3-V2", "A3 · Talentos ao lado"),
}
CALCULO_TECNICA = "Cálculo da Técnica"


def titulos_leitura(renomeada):
    """Os dados de cálculo continuam no GID 815121. Não mudar o mapa em cache."""
    titulos = {k: v["titulo"] for k, v in mapa()["abas"].items()}
    titulos.update({k: v[2] for k, v in GUIAS.items()})
    if renomeada:
        titulos["a3_v2"] = titulos["amaldicoada"]
        titulos["amaldicoada"] = CALCULO_TECNICA
    return titulos


def manifesto(abas):
    """O GID é local à cópia. Um marcador ausente mantém a leitura anterior."""
    ids = {}
    fixos = {v["gid"] for v in mapa()["abas"].values()} | {815131}
    grade = abas.get("invocacoes", [])
    for chave, (celula, prefixo, titulo) in GUIAS.items():
        valor = _celula(grade, celula)
        if not valor.startswith("CM-"):
            continue
        marca = re.fullmatch(re.escape(prefixo) + r":([0-9]{1,10})", valor)
        if not marca or int(marca[1]) > 2147483647 or int(marca[1]) in fixos | set(ids.values()):
            raise FichaIlegivel(f"Identificador inválido de {titulo} em Fichas de Invocações!{celula}")
        ids[chave] = int(marca[1])
    return ids


async def completar(sessao, pid, abas):
    ids = manifesto(abas)
    if not ids:
        return
    textos = await asyncio.gather(*(_baixar(sessao, pid, gid) for gid in ids.values()))
    for chave, texto in zip(ids, textos):
        if texto is not None:
            abas[chave] = linhas_csv(texto)


@lru_cache(maxsize=1)
def pericias():
    """Reutiliza os 23 nomes oficiais da primeira entidade, em ordem de leitura."""
    saida = []
    for c in mapa()["campos"]:
        k = c["chave"]
        if not (k.startswith("invocacao.1.pericia.") and k.endswith(".bonus")):
            continue
        rotulo = c["celula"].replace("R", "O").replace("V", "S")
        saida.append((k.split(".")[3], c["provas"][rotulo]))
    if len(saida) != 23:
        raise ValueError("Mudou o mapa de perícias")
    return tuple(saida)


def blocos_a3():
    titulos = {"B7": "NOME DA TÉCNICA", "U5": "Feitiços de Classe 0",
               "U16": "Descrições de Classe 0", "AM5": "Talentos da técnica"}
    yield "Classe 0", titulos, [
        (f"classe0.{i}.descricao", f"X{i + 16}", "texto") for i in range(1, 8)
    ]
    # A ordem de exibição intercala os cartões da esquerda e da direita.
    # A fonte manual fica separada da lista efetiva, que também inclui os marcos.
    for i, linha in enumerate((58, 77, 99, 115, 122, 129)):
        for j, (numero, coluna) in enumerate((("B", "C"), ("K", "L"))):
            n = 2 * i + j + 1
            yield f"Seleção de aptidão {n:02}", {**titulos, f"{numero}{linha}": f"{n:02}"}, [
                (f"selecao_aptidao.{n}.extra", f"{coluna}{linha}", "texto")
            ]
    # As três primeiras duplas têm posições próprias antes do índice.
    duplas = [(26, 36), (56, 60), (77, 81)] + [
        (147 + grupo * 66 + par * 21, 151 + grupo * 66 + par * 21)
        for grupo in range(5) for par in range(3)
    ]
    for i, (inicio, linha) in enumerate(duplas):
        for lado, col in enumerate(("T", "AC")):
            n = 1 + 2 * i + lado
            yield f"Ampliações do feitiço {n:02}", {
                **titulos, f"{col}{inicio}": f"{n:02}", f"{col}{linha}": "Ampliações e variações",
            }, [(f"feitico.{n}.ampliacoes", f"{col}{linha + 1}", "texto")]


def blocos_inv():
    # As colunas e linhas abaixo são relativas à primeira ficha.
    cartas = ("bas.1", "esp.1", "esp.2", "bas.2", "esp.3", "esp.4", "esp.5", "esp.6",
              "esp.7", "esp.8", "ext.1", "ext.2", "ext.3")
    for j in range(16):
        def pos(a1):
            return _anda(a1, j // 4 * 303, j % 4 * 41)

        provas = {"C15": f"{j + 1:02}", "C16": "Nome da invocação", "D19": "Perícias",
                  "J20": "Tr.", "K20": "B/D", "M20": "Total", "AJ20": "Temp.",
                  "AC22": "Energia", "AC23": "Integridade", "E47": "Ações da invocação",
                  "E200": "Talentos da entidade", "E221": "Talentos da trilha",
                  "W188": "Anotações da trilha", "AC245": "Condições de uso",
                  "C298": "Barreira", "W299": "Efeitos na cena"}
        campos = [("reserva_temporaria", "AJ22", "inteiro"),
                  ("integridade_temporaria", "AJ23", "inteiro"),
                  ("trilha.anotacoes", "W189", "texto"), ("equipamento.condicoes", "AC246", "texto"),
                  ("dom.barreira", "H298", "texto"), ("dom.condicoes", "W296", "texto"),
                  ("dom.cena", "W300", "texto")]
        for linha, (slug, legenda) in enumerate(pericias(), 21):
            provas[f"C{linha}"] = legenda
            campos.append((f"pericia.{slug}.ajuste", f"K{linha}", "numero"))
        for i, chave in enumerate(cartas):
            l = (50, 71, 93, 114, 135, 157, 178)[i // 2]
            p, a, d, amp = ("W", "AD", "AJ", "Z") if i % 2 else ("C", "I", "P", "F")
            provas.update({f"{p}{l+7}": "Família", f"{a}{l+7}": "Invocador usa",
                           f"{d}{l+7}": "Duração", f"{p}{l+19}": "Ampliação"})
            for nome, col, dl in (("familia", p, 8), ("invocador_usa", a, 8),
                                  ("duracao", d, 8), ("ampliacao", amp, 19)):
                campos.append((f"{chave}.{nome}", f"{col}{l+dl}", "texto"))
        for i, nv in enumerate((1, 6, 10, 14, 18, 22, 26, 30)):
            l = 201 + 5 * (i // 2)
            p, uso, req, alc = ("W","AK","AA","AL") if i % 2 else ("C","Q","G","R")
            provas.update({f"{p}{l+2}": "Requisitos", f"{p}{l+3}": "Seu texto"})
            for nome, col, dl in (("uso", uso, 0), ("requisitos", req, 2),
                                  ("alcance", alc, 2), ("texto", req, 3)):
                campos.append((f"talento.{nv}.{nome}", f"{col}{l+dl}", "texto"))
        for n, (p, uso, alc, req) in enumerate((("C","F","L","G"),("P","S","Y","T"),("AC","AF","AL","AG")), 1):
            provas.update({f"{p}224": "Uso", f"{p}225": "Requisito", f"{p}226": "Seu texto"})
            for nome, col, l in (("uso", uso, 224), ("alcance", alc, 224), ("requisitos", req, 225), ("texto", uso, 226)):
                campos.append((f"talento.trilha.{n}.{nome}", f"{col}{l}", "texto"))
        for nome, col, l in (("lib.1","C",278), ("lib.2","W",278), ("lib.3","C",292), ("tm","W",292), ("dom","C",306)):
            provas[f"{col}{l}"] = "Notas"
            campos.append((f"{nome}.notas", f"{'G' if col == 'C' else 'AA'}{l}", "texto"))
        yield f"Complementos da invocação {j+1:02}", {pos(c): v for c,v in provas.items()}, [
            (f"invocacao.{j+1}.{nome}", pos(c), tipo) for nome, c, tipo in campos]

    cab = {"E1225": "Extras de campanha", "C1227": "Nº", "E1227": "Concessão",
           "K1227": "Nome", "T1227": "Origem ou autorização", "AD1227": "Classe",
           "AH1227": "PE", "AL1227": "CE"}
    for j in range(18):
        l = 1228 + j * 12
        provas = {**cab, f"C{l+2}": "Ação", f"C{l+3}": "Forma", f"P{l+3}": "Função",
                  f"C{l+4}": "Melhorias", f"V{l+4}": "Restrições",
                  f"C{l+9}": "Gatilho ou requisito", f"C{l+10}": "Descrição e limites",
                  f"C{l+11}": "Ampliações"}
        campos = [("invocacao","C",0), ("tipo","E",0), ("nome","K",0), ("origem","T",0),
                  ("classe","AD",0), ("pe","AH",0), ("ce","AL",0), ("efeito","K",1),
                  ("acao","G",2), ("alcance","T",2), ("duracao","AG",2), ("forma","G",3),
                  ("funcao","T",3), ("dado","AG",3), ("inescapavel","V",7), ("certeiro","AF",7),
                  ("gatilho","I",9), ("descricao","I",10), ("ampliacoes","I",11)]
        for nome, col, peso, n in (("melhoria","C","P",4), ("restricao","V","AI",2)):
            for i in range(n):
                campos.extend([(f"{nome}.{i+1}", col, 5+i), (f"{nome}.{i+1}.peso", peso, 5+i)])
        yield f"Extra de campanha {j+1:02}", provas, [
            (f"campanha.extra.{j+1}.{nome}", f"{col}{l+dl}",
             "caixa" if nome in ("inescapavel","certeiro") else "inteiro" if nome == "invocacao" else "texto")
            for nome, col, dl in campos]


def incorporar(abas, leitura, titulos=None):
    titulos = titulos or titulos_leitura(False)
    for chave in manifesto(abas):
        titulo = titulos[chave]
        if not abas.get(chave):
            leitura.recusados[titulo] = "a guia anunciada no modelo não pôde ser lida"
            continue
        grade = abas[chave]
        for bloco, provas, campos in (blocos_inv() if chave == "inv_v2" else blocos_a3()):
            erro = next((ref for ref, rotulo in provas.items()
                         if _junto(_celula(grade, ref)) != rotulo), None)
            if erro is not None:
                leitura.recusados[bloco] = f"{titulo}!{erro} devia ser “{provas[erro]}”"
                continue
            for k, ref, tipo in campos:
                if k in leitura.ficha:
                    raise FichaIlegivel(f"Campo duplicado no mapeamento novo ({k})")
                bruto = _celula(grade, ref)
                if not bruto:
                    continue
                onde = f"{titulo}!{ref}"
                if bruto.upper() in ERROS:
                    leitura.erros_da_ficha[k] = f"{onde}: {bruto}"
                    continue
                try:
                    valor = converter(bruto, tipo)
                    if k.endswith(".invocacao") and not 1 <= valor <= 16:
                        raise ValueError("o número da invocação deve estar entre 1 e 16")
                    if tipo != "caixa" or valor:
                        leitura.ficha[k] = Campo(valor, onde, "entrada")
                except ValueError as e:
                    leitura.invalidos[k] = f"{onde}: {e}"
