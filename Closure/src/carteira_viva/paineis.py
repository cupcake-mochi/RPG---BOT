"""Contrato de leitura da edição com os dois painéis. O motor antigo fica oculto."""
from functools import lru_cache
from dataclasses import replace
import json
from pathlib import Path
import re
import textwrap

VERSAO = "A3 + Invocações v8"
V7 = "A3 + Invocações v7"
COM_BASE = frozenset((V7, VERSAO))
V6 = "A3 + Invocações v6"
V5 = "A3 + Invocações v5"
V4 = "A3 + Invocações v4"
V3 = "A3 + Invocações v3"
V2 = "A3 + Invocações v2"
ANTERIOR = "A3 + Invocações v1"
HOMOLOGACAO = "A3 + Invocações v2 · homologação"
COM_GUIA_V6 = COM_BASE | {V6}
COM_GUIA = COM_GUIA_V6 | {V5}
COM_CONSULTA = COM_GUIA | {V4}
COM_NOMES_NOVOS = COM_CONSULTA | {V3}
MODELOS = COM_NOMES_NOVOS | {V2}
EDICOES = MODELOS | {ANTERIOR, HOMOLOGACAO}
INDICE = "Índice da consulta"
BASE = "Base dos quartetos"
CONTROLES = {2: ("C12", "D12"), 3: ("P12", "Q12"), 4: ("AC12", "AD12")}
INICIO_CONSULTA = 86  # CI, após a margem CH
MARCADOR = ("Listas da Ficha Amaldiçoada", "B88")
INV = "Fichas de Invocações"
TEC = "Ficha Amaldiçoada"
DESTINOS = {INV: "Invocações", TEC: "A3 · Talentos ao lado"}
MOTOR = "Cálculo da Técnica"
NOMES_V3 = {TEC: MOTOR, DESTINOS[TEC]: TEC}
IDENTIDADES = {(815121, MOTOR): TEC, (1910957374, TEC): DESTINOS[TEC]}
ARQUIVO = Path(__file__).with_name("edicao_paineis.json")


def nome_interno(propriedades):
    """A mesma faixa tem um nome estável no mapa. Os títulos físicos mudaram na v3."""
    titulo = propriedades["title"]
    return IDENTIDADES.get((propriedades.get("sheetId"), titulo), titulo)


def nome_real(nome, versao):
    return NOMES_V3.get(nome, nome) if versao in COM_NOMES_NOVOS else nome


def rotulo_real(chave, versao):
    nome, sep, celula = chave.partition("!")
    return nome_real(nome, versao) + sep + celula


@lru_cache(maxsize=1)
def contrato():
    from . import migracao as mg
    if not ARQUIVO.is_file():
        raise mg.Incompativel(VERSAO)
    c = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    if (c.get("versao") != VERSAO or set(c["mapa"]) != set(DESTINOS)
            or set(c["abas"]) != set(mg.FOTO["abas"]) | set(DESTINOS.values()) | {INDICE, BASE}
            or len(c.get("grupos", ())) != 13
            or not c.get("guia_v6") or not c.get("guia_v7") or V6 not in c.get("anteriores", {})
            or set(c.get("adiadas", {})) != {INV, DESTINOS[INV]}):
        raise mg.Incompativel(VERSAO)
    for nome, mapa in c["mapa"].items():
        if not mapa or len(mapa) != len(set(mapa.values())):
            raise mg.Incompativel(nome)
    return c


def reconhecer(ficha):
    """Não inferir a edição só pelo título de uma aba particular do jogador."""
    from . import migracao as mg
    aba, cel = MARCADOR
    marcador = ficha[aba].valor(cel)
    nomes = {k.casefold() for k in DESTINOS.values()}
    if not any(marcador == {"stringValue": v} for v in (*MODELOS, ANTERIOR)):
        if any(n.casefold() in nomes for n in ficha):
            raise mg.Incompativel(VERSAO)
        return False
    c = contrato()
    for versao, registro in [(VERSAO,c), *c.get("anteriores",{}).items()]:
        if versao not in EDICOES or marcador["stringValue"] != registro.get("marcador",VERSAO):
            continue
        esperadas = set(c["abas"])
        if versao not in COM_BASE:
            esperadas.discard(BASE)
        if versao not in COM_CONSULTA:
            esperadas.discard(INDICE)
        if set(registro["abas"]) != esperadas:
            raise mg.Incompativel(versao)
        for nome, ref in registro["abas"].items():
            antiga = ficha.get(nome)
            if (not antiga or antiga.gid != ref["id"] or list(antiga.tamanho) != ref["tamanho"]
                    or (antiga.titulo is not None and antiga.titulo != nome_real(nome, versao))
                    or any(mg.resumo(antiga.valor(k)) != v for k, v in ref.get("provas", {}).items())):
                break
        else:
            return versao
    raise mg.Incompativel(VERSAO)


def conferir_modelo(ficha, versao=VERSAO):
    from . import migracao as mg
    abas = (contrato() if versao == VERSAO else contrato()["anteriores"][versao])["abas"]
    if set(ficha) != set(abas):
        raise mg.Incompativel(VERSAO)
    if BASE in abas and not ficha[BASE].oculta:
        raise mg.Incompativel(BASE)
    # O jogador pode deixar a consulta aberta. Só exigimos o estado inicial
    # no modelo de fábrica e na cópia recém-criada, antes da transferência.
    if versao in COM_CONSULTA and INDICE in abas and (
            not ficha[INDICE].oculta or ficha[mg.PRINCIPAL].grupos != contrato()["grupos"]):
        raise mg.Incompativel(INDICE)
    for nome, ref in abas.items():
        aceitos = [ref["valores"]]
        if versao == VERSAO:
            textos = textos_do_livro()
            aceitos += [textos["valores"].get(nome), *textos["aceitos"].get(nome, ())]
        if mg.resumo(ficha[nome].valores()) not in aceitos:
            raise mg.Incompativel(nome)
        if nome in DESTINOS and not ficha[nome].oculta:
            raise mg.Incompativel(nome)
        if nome in DESTINOS.values() and ficha[nome].oculta:
            raise mg.Incompativel(nome)


def textos_do_livro():
    """Textos de habilidade trocados sem mudar a grade.

    "valores" traz a assinatura nova das abas; "aceitos", as das edições anteriores, que a Oficial ainda pode ter
    durante a troca; "antes", tudo o que o livro já pôs em cada célula.
    """
    return contrato().get("textos_do_livro", {"marca": None, "valores": {}, "aceitos": {}, "antes": {}})


def texto_antigo(nome, a, src):
    """A célula ainda traz o texto de uma edição anterior do livro. Não é anotação do jogador."""
    from . import migracao as mg
    antes = textos_do_livro()["antes"].get(nome, {})
    return a in antes and mg.resumo(src.get("userEnteredValue")) in antes[a]


def precisa_textos(origem, modelo=None):
    """A cópia está na estrutura atual, mas com os textos de uma edição anterior do livro.

    Sem o modelo, responde só pela cópia. Com ele, exige que a Oficial já tenha o texto novo:
    durante a troca, não adianta copiar um modelo que ainda está com o texto antigo.
    """
    marca = textos_do_livro()["marca"]
    if not marca:
        return False
    nome, cel = marca
    aba = origem.get(nome)
    if aba is None or not texto_antigo(nome, cel, aba.celulas.get(cel, {})):
        return False
    return modelo is None or not texto_antigo(nome, cel, modelo[nome].celulas.get(cel, {}))


def mudanca_modelo(nome, a, src, versao=None, destino=VERSAO):
    from . import migracao as mg
    atual = contrato()
    if destino == V2:
        atual = atual["destino_v2"]
    elif destino == V3:
        atual = atual["destino_v3"]
    antigo = atual.get("anteriores", {}).get(versao, atual)
    if destino == VERSAO and texto_antigo(nome, a, src):
        return True
    if destino == VERSAO:
        anteriores = atual.get("padroes_v8", {}).get(nome, {}).get(a)
        if anteriores and mg.resumo(src.get("userEnteredValue")) in anteriores:
            return True
    ref = antigo["alteracoes"].get(nome, {}).get(a)
    return ref is not None and mg.resumo(src.get("userEnteredValue")) == ref


def mesclas_compativeis(versao, nome, velha, nova):
    from . import migracao as mg
    # Só trocar o leiaute dos rótulos dos dois últimos pactos. As entradas ficam no lugar.
    antes = mg.resumo(velha.mesclas)
    depois = mg.resumo(nova.mesclas)
    layout = contrato().get("geometria_pactos", {})
    if nome == DESTINOS[TEC] and depois == layout.get("nova"):
        if antes == layout["anterior"]:
            return True
        # Modelos mais antigos podem ter outra geometria. Comparar em duas etapas.
        trocas = contrato().get("anteriores",{}).get(versao,{}).get("mesclas",{}).get(nome)
        return bool(trocas and trocas == [antes,layout["anterior"]])
    trocas = contrato().get("anteriores",{}).get(versao,{}).get("mesclas",{}).get(nome)
    if not trocas:
        return False
    return [mg.resumo(velha.mesclas),mg.resumo(nova.mesclas)] == trocas


def fotos():
    return {dest for a,dest in contrato()["mapa"][INV].items()
            if re.fullmatch(r"(F|AH|BJ|CL)(12|224|436|648)", a)}


@lru_cache(maxsize=1)
def _fixos():
    return {nome: frozenset(lista) for nome, lista in contrato()["fixos_v7"].items()}


def fixo_v7(nome, a):
    return a in _fixos().get(nome, ())


def fabrica_v7(nome, a, src, dst, plano):
    """Não restaurar a antiga galeria, os mapas de pintura e os ornamentos."""
    from . import migracao as mg
    nota = src.get("note") or ""
    if nome == mg.PRINCIPAL:
        antiga = contrato()["nota_ajuste"]
        nota = nota.replace(antiga, "").strip()
    elif nome == DESTINOS[INV] and a.endswith("12") and src.get("userEnteredValue"):
        # A linha era espaçadora. Se foi usada para anotações, preservá-las.
        nota = "\n\n".join(filter(None, (nota, "Conteúdo anterior de " + a + "\n" +
                                         str(next(iter(src["userEnteredValue"].values()))))))
        plano.revisar.append(f"{nome}!{a}")
    ajuda = dst.get("note", "")
    if ajuda and ajuda not in nota:
        nota = "\n\n".join(filter(None, (ajuda, nota)))
    return {**dst, "note": nota} if nota else dst


def _formulas(base, grupo):
    """A Base já foi validada pela assinatura integral do modelo de destino."""
    from . import migracao as mg
    for i, nome in enumerate((INV, DESTINOS[INV])):
        linha = str(2 * (grupo - 2) + 1 + i)
        def ler(col):
            return (base.valor(col + linha) or {}).get("stringValue", "")
        if ler("A") != ("old", "front")[i] + str(grupo):
            raise mg.Incompativel(BASE)
        textos, enderecos = json.loads("".join(ler(col)[1:] for col in "BCDEF"))
        for a, indice, *args in enderecos:
            partes = textos[indice].split("§")
            if len(partes) != len(args) + 1 or not partes[0].startswith("="):
                raise mg.Incompativel(BASE)
            yield nome, a, partes[0] + "".join(x + y for x, y in zip(args, partes[1:]))


def ativar_usados(destino, iniciais, plano, ativos=()):
    """A transferência pelo Sheets não dispara onEdit. Abrir só grupos preenchidos."""
    from . import migracao as mg
    painel = destino[DESTINOS[INV]]
    usados = set(ativos)
    for a in iniciais.keys() | painel.celulas.keys():
        linha, _ = mg.posicao(a)
        if not 315 <= linha < 1224:
            continue
        antes = iniciais.get(a, {})
        atual = painel.celulas.get(a, {})
        if any(atual.get(k) != antes.get(k) for k in ("userEnteredValue", "note")):
            usados.add(2 + (linha - 315) // 303)
    if not usados:
        return
    adiadas = {n: frozenset(aa) for n, aa in contrato()["adiadas"].items()}
    for grupo in sorted(usados):
        for nome, a, texto in _formulas(destino[BASE], grupo):
            # Os 588 espelhos booleanos permanecem ativos mesmo em grupos vazios.
            if a not in adiadas[nome]:
                continue
            aba = destino[nome]
            if aba.valor(a) is not None:
                continue
            _entrada(aba, a, {}, {"formulaValue": texto}, None, plano)
        caixa, rotulo = CONTROLES[grupo]
        faixa = f"Ativo  ·  {grupo * 4 - 3:02}–{grupo * 4:02}"
        _entrada(painel, caixa, {}, {"boolValue": True}, None, plano)
        _entrada(painel, rotulo, {}, {"stringValue": faixa}, None, plano)


def coordenada_base(nome, a):
    from . import migracao as mg
    if nome != INV:
        return a
    i, j = mg.posicao(a)
    if 220 <= i < 856:
        return mg.endereco((i - 8) % 212 + 8, j)
    return a


def valor_de_uma_escolha(aba, a, valor):
    """Classe 1, ação Padrão e Físico por Força também são escolhas válidas."""
    from . import migracao as mg
    i, j = mg.posicao(a)
    if not 9 <= i < 856 or j < 5:
        return False
    q, linha = divmod(i - 9, 212)
    inicio = 9 + q * 212
    entidade = 5 + 28 * ((j - 5) // 28)
    if valor == {"numberValue": 0} and linha < 40:
        return bool(aba.valor(mg.endereco(inicio, entidade)))
    if (linha, j) in ((21, entidade), (31, entidade + 4)):
        return bool(aba.valor(mg.endereco(inicio, entidade)))
    if linha < 40:
        return False
    carta, campo = divmod(linha - 40, 29)
    coluna = entidade + 9 * ((j - entidade) // 9)
    if (campo, j - coluna) not in ((0, 2), (9, 0)):
        return False
    if valor not in ({"numberValue": 1}, {"stringValue": "Atuação básica"}, {"stringValue": "Padrão"}):
        return False
    return bool(aba.valor(mg.endereco(inicio + 40 + 29 * carta, coluna)))


def pendencias(ficha):
    """Não copiar lançamentos do onEdit no meio de uma transação."""
    from . import migracao as mg
    for a in ("BZ10", "BZ14", "BZ18"):
        if mg.PRINCIPAL in ficha and ficha[mg.PRINCIPAL].valor(a) not in (None, {"stringValue": ""}):
            raise mg.LancamentoPendente(a)
    if DESTINOS[INV] in ficha:
        aba = ficha[DESTINOS[INV]]
        caixas = (mg.endereco(20 + 303 * i + n, 37 + 41 * j)
                  for i in range(4) for j in range(4) for n in range(3))
    else:
        aba = ficha[INV]
        caixas = (mg.endereco(30 + 212 * i, 11 + 28 * j) for i in range(4) for j in range(4))
    for a in caixas:
        if aba.valor(a) not in (None, {"stringValue": ""}):
            raise mg.LancamentoPendente(a)


def _entrada(aba, a, src, valor, nota, plano):
    """Modifica somente o conteúdo. A caixa, cores, validação e estilos são os do painel."""
    from . import migracao as mg
    atual = aba.celulas.get(a, {})
    esperado = dict(atual)
    campos = []
    if valor is not None and valor != atual.get("userEnteredValue"):
        esperado["userEnteredValue"] = valor
        campos.append("userEnteredValue")
    if nota and nota != atual.get("note"):
        esperado["note"] = "\n\n".join(filter(None, [atual.get("note"), nota]))
        campos.append("note")
    if "stringValue" in (valor or {}) and src.get("textFormatRuns"):
        esperado["textFormatRuns"] = src["textFormatRuns"]
        campos.append("textFormatRuns")
    if not campos:
        return
    if "userEnteredValue" in campos and "textFormatRuns" not in campos:
        esperado.pop("textFormatRuns", None)
    aba.celulas[a] = esperado
    plano.pedidos.append({"updateCells": {"range": mg.faixa(aba.gid, *mg.posicao(a)),
                          "fields": ",".join(campos),
                          "rows": [{"values": [{k: esperado[k] for k in campos}]}]}})



# A lista de entidade e a dos três talentos da Trilha usam o mesmo menu IN2:IN60.
# Em técnicas, Talento Próprio tem CE explícita. Nunca inferir esse custo aqui.
PROPRIO_INV = "Talento Próprio"


def _normalizar(s):
    import unicodedata
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def _literal(aba, a):
    return ((aba.valor(a) or {}).get("stringValue") or "").strip() if aba else ""


@lru_cache(maxsize=1)
def campos_talentos_inv():
    from . import migracao as mg
    campos = []
    mapa = contrato()["mapa"][INV]
    for grupo in range(4):
        for lateral, col in enumerate(("AC", "BE", "CG", "DI")):
            nome = mg.endereco(16 + 303*grupo, 2 + 41*lateral)
            for n in (*range(31,39),40,41,42):
                cel = mapa[f"{col}{n + 212*grupo}"]
                i, j = mg.posicao(cel)
                corpo = mg.endereco(i+4,j) if n>=40 else mg.endereco(i+3,j+1)
                campos.append((cel, corpo, mg.endereco(i+1,j-3), nome))
    return tuple(campos)


def _catalogo_inv(ficha):
    # A primeira linha contém LET. No modelo v8 a lista é exatamente o livro,
    # a escolha própria e as duas colunas de talentos registrados pelo jogador.
    apoio = ficha.get(MARCADOR[0])
    config = ficha.get("Configurações")
    nomes = [_literal(apoio, "AQ"+str(r)) for r in range(72,84)]
    if not all(nomes) or config is None:
        from . import migracao as mg
        raise mg.Incompativel(MARCADOR[0]+"!AQ72")
    nomes.append(PROPRIO_INV)
    for r in range(1264,1517,28):
        for col in ("C","K"):
            campo = col+str(r)
            if "formulaValue" in (config.valor(campo) or {}):
                # A leitura normal do GC só carrega fórmulas, não seus resultados.
                # Não reclassificar um cadastro quando seu nome for indeterminado.
                return None
            if nome := _literal(config,campo):
                nomes.append(nome)
    lista = {}
    for nome in nomes:
        lista.setdefault(_normalizar(nome), " ".join(nome.split()))
    return lista


def _nota_arma_ego(ficha, nome, entidade, nota):
    # Só usar uma descrição de equipamento se o título identifica a natureza
    # da escolha, a arma for única e o próprio texto identificar a entidade.
    from . import migracao as mg
    pessoal = ficha.get(mg.PESSOAL)
    if not pessoal or not entidade or _normalizar(nota) not in ("arma-ego","arma ego"):
        return ""
    itens = [r for r in (*range(21,29), *range(30,36))
             if _normalizar(_literal(pessoal,"AA"+str(r)))==_normalizar(nome)]
    if len(itens)!=1:
        return ""
    desc = (pessoal.celulas.get("AR"+str(itens[0]),{}).get("note") or "").strip()
    s = _normalizar(desc)
    return desc if re.search(r"(?<!\w)"+re.escape(_normalizar(entidade))+r"(?!\w)",s) and re.search(r"\barma[- ]ego\b",s) else ""


def _mudancas_inv(ficha):
    aba = ficha.get(DESTINOS[INV])
    if not aba:
        return
    lista = _catalogo_inv(ficha)
    if lista is None:
        return
    for a,cel,espelho,ent in campos_talentos_inv():
        nome = _literal(aba,a)
        if not nome:
            continue
        valido = lista.get(_normalizar(nome))
        if valido is not None:
            if (aba.valor(a) or {}).get("stringValue") != valido:
                yield a, valido, None, None, None
            continue
        anterior = aba.celulas.get(cel,{})
        bruto = anterior.get("userEnteredValue")
        if bruto is not None and "stringValue" not in bruto:
            yield a, None, cel, None, None
            continue
        texto = (bruto or {}).get("stringValue","")
        nota = (aba.celulas.get(a,{}).get("note") or "").strip()
        if not texto.strip():
            texto = (_nota_arma_ego(ficha,nome,_literal(aba,ent),nota) or nota)
        # Conservar o texto exatamente como estava. Não prefixar duas vezes.
        tem_nome = re.match(r"^\s*"+re.escape(nome)+r"(?:\s*$|\s*[\n:·–—]|\s+-\s+)",texto,re.I)
        prefixo = "" if tem_nome else nome + ("\n" if texto else "")
        if len((prefixo+texto).encode("utf-16-le"))>100000:
            yield a, None, cel, None, None
            continue
        runs = anterior.get("textFormatRuns",[])
        if prefixo and runs:
            offset=len(prefixo.encode("utf-16-le"))//2
            runs=[{**r,"startIndex":offset+r.get("startIndex",0)} for r in runs]
        yield a, PROPRIO_INV, cel, prefixo+texto, runs


def precisa_talentos_inv(ficha):
    return any(novo is not None for _,novo,*_ in _mudancas_inv(ficha))


def ajustar_talentos_inv(ficha, plano):
    aba = ficha[DESTINOS[INV]]
    for a,novo,cel,texto,runs in _mudancas_inv(ficha):
        if novo is None:
            plano.revisar.append(f"{DESTINOS[INV]}!{a}")
            continue
        if cel:
            _entrada(aba,cel,{"textFormatRuns":runs},{"stringValue":texto},None,plano)
        _entrada(aba,a,{},{"stringValue":novo},None,plano)



def acomodar_textos(ficha, plano):
    """Amplia, sem encolher, caixas com parágrafos ou quebras explícitas."""
    from . import migracao as mg
    for novo_nome in DESTINOS.values():
        aba = ficha[novo_nome]
        originais = dict(aba.alturas)
        espelhos = {}
        if novo_nome == DESTINOS[INV]:
            espelhos = {exibicao: _literal(aba, texto)
                        for a,texto,exibicao,_ in campos_talentos_inv()
                        if _literal(aba,a)==PROPRIO_INV}
        for a, (altura, largura) in aba.mesclas.items():
            texto = espelhos.get(a) or (aba.valor(a) or {}).get("stringValue", "")
            if len(texto) < 80 and "\n" not in texto:
                continue
            i, j = mg.posicao(a)
            linhas = range(i, i+altura)
            colunas = range(j, j+largura)
            if not all(k in aba.alturas for k in linhas) or not all(k in aba.larguras for k in colunas):
                continue
            pixels = sum(aba.larguras[k] for k in colunas)
            if pixels < 190:
                continue
            pts = min(18, max(10, aba.formatos.get(a, {}).get("textFormat", {}).get("fontSize", 11)))
            capacidade = max(1, int((pixels-18) / (pts*.69)))
            n = sum(max(1, len(textwrap.wrap(p, capacidade))) for p in texto.split("\n"))
            falta = n * round(pts * 1.8) + 10 - sum(aba.alturas[k] for k in linhas)
            if falta <= 0:
                continue
            for k in sorted(linhas, key=aba.alturas.get, reverse=True):
                ajuste = min(max(0, 400 - aba.alturas[k]), falta)
                aba.alturas[k] += ajuste
                falta -= ajuste
                if falta == 0:
                    break
            if falta:
                plano.revisar.append(f"{novo_nome}!{a}")
        plano.pedidos.extend(mg.copiar_medidas(aba.gid, "ROWS", aba.alturas, originais))


# Nas fichas sem painéis havia um nome livre ao lado do seletor de talento
# e outro junto de cada pacto. Esses nomes não substituem a escolha do menu.
NOMES_LIVRES = {
    f"{coluna}{linha}": f"{texto}{linha+5}"
    for linha in (89, 97, 107, 115, 123)
    for coluna, texto in (("D", "C"), ("J", "I"), ("P", "O"))
    if (coluna, linha) != ("P", 97)
}
NOMES_LIVRES.update({f"U{linha}": f"T{linha+7}" for linha in (92, 102, 112)})


def _juntar_notas(*partes):
    resultado = []
    for trecho in partes:
        if trecho and trecho not in resultado:
            resultado.append(trecho)
    return "\n\n".join(resultado)


def incorporar_nomes(velha, plano):
    """Leva os títulos livres para o início da descrição sem alterar a origem."""
    from . import migracao as mg
    c = contrato()
    mapa, notas = c["mapa"][TEC], c["notas"][TEC]
    celulas = dict(velha.celulas)
    for titulo, corpo in NOMES_LIVRES.items():
        if titulo not in celulas or titulo in mapa:
            continue
        origem = celulas[titulo]
        nome = origem.get("userEnteredValue")
        nota = origem.get("note")
        if nota and mg.resumo(nota) == notas.get(titulo):
            nota = None
        if nome is None and not nota:
            continue
        if corpo not in mapa or nome == {}:
            raise mg.Incompativel(f"{TEC}!{titulo}")
        caixa = dict(celulas.get(corpo, {}))
        valor = caixa.get("userEnteredValue")
        texto = (valor or {}).get("stringValue", "")
        anterior = caixa.get("note")
        if anterior and mg.resumo(anterior) == notas.get(corpo):
            anterior = None
            caixa.pop("note", None)
        livre = (nome or {}).get("stringValue", "")
        if nome and (not livre or valor is not None and "stringValue" not in valor
                     or len(livre) + 1 + len(texto) > 50000):
            # Nunca transformar uma fórmula em texto de descrição nem substituir
            # uma fórmula ou imagem que o jogador já tinha na caixa.
            nota = _juntar_notas("Nome em " + titulo + "\n" + str(next(iter(nome.values()))), nota)
            plano.revisar.append(f"{DESTINOS[TEC]}!{mapa[corpo]}")
        elif livre and not (texto == livre or texto.startswith(livre + "\n")):
            prefixo = livre + ("\n" if texto else "")
            caixa["userEnteredValue"] = {"stringValue": prefixo + texto}
            # Google Planilhas mede o início de cada trecho em unidades UTF-16.
            runs = list(origem.get("textFormatRuns", []))
            antigos = caixa.get("textFormatRuns", [])
            if texto and (runs or antigos):
                inicio = len(prefixo.encode("utf-16-le")) // 2
                if runs and (not antigos or antigos[0].get("startIndex", 0) > 0):
                    runs.append({"startIndex": inicio, "format": {}})
                runs.extend({**r, "startIndex": inicio + r.get("startIndex", 0)} for r in antigos)
            if runs:
                caixa["textFormatRuns"] = runs
        if nota:
            caixa["note"] = _juntar_notas(nota, anterior)
        celulas[corpo] = caixa
        del celulas[titulo]
    return replace(velha, celulas=celulas)


def transferir(origem, destino, plano, versao):
    """Remapeia as entradas dos 16 blocos sem gravar nas guias legadas."""
    from . import migracao as mg
    c = contrato()
    pendencias(origem)
    if set(origem) & set(DESTINOS.values()):
        raise mg.Incompativel(VERSAO)
    for nome, painel in DESTINOS.items():
        velha, nova = origem[nome], destino[painel]
        mapa = c["mapa"][nome]
        if nome == TEC and versao not in mg.MODELOS_COM_EXTRAS:
            velha = mg.nomes_das_aptidoes(velha, destino[nome])
        if nome == TEC:
            velha = incorporar_nomes(velha, plano)
        # Imagens nativas podem vir sem userEnteredValue e sem nota.
        caixas = set(velha.celulas)
        if nome == INV:
            caixas.update(a for a in velha.mesclas if re.fullmatch(r"(F|AH|BJ|CL)(12|224|436|648)", a))
        for a in sorted(caixas):
            src = velha.celulas.get(a, {})
            pos = coordenada_base(nome, a)
            valor = src.get("userEnteredValue")
            fabrica = c["padroes"][nome].get(pos)
            nota = src.get("note")
            if nota and mg.resumo(nota) == c["notas"][nome].get(pos):
                nota = None
            if valor is not None and (mg.resumo(valor) == fabrica or mg.valor_anterior(nome, a, versao, valor)):
                if nome != INV or a not in mapa or not valor_de_uma_escolha(velha, a, valor):
                    valor = None
            if a not in mapa:
                # Nas primeiras edições o título de uma escolha da Trilha podia
                # receber um nome. Guarde-o junto da escolha, sem alterar o menu.
                if nome == INV and re.fullmatch(r"(?:AB|BD|CF|DH)4[0-2]", pos) and (valor or nota):
                    i,j = mg.posicao(a)
                    alvo = mapa.get(mg.endereco(i,j+1))
                    if not alvo or valor == {}:
                        raise mg.Incompativel(f"{nome}!{a}")
                    titulo = str(next(iter(valor.values()))) if valor else ""
                    recado = _juntar_notas(titulo, nota)
                    if recado:
                        antes = len(plano.pedidos)
                        _entrada(nova, alvo, {}, None, recado, plano)
                        plano.contagem[painel] += len(plano.pedidos)-antes
                    continue
                # Os títulos e cálculos seguem o modelo atual. Um texto extra sem
                # destino não deve desaparecer sob uma atualização bem-sucedida.
                if valor and "formulaValue" not in valor and fabrica is None:
                    if nome == INV and re.fullmatch(r"(?:X|AE)(?:221|433|645)", a):
                        continue
                    if nome == TEC and a in mg.ROTULOS_APTIDOES:
                        continue
                    raise mg.Incompativel(f"{nome}!{a}")
                continue
            para = mapa[a]
            retrato = nome == INV and re.fullmatch(r"(F|AH|BJ|CL)(12|224|436|648)", a)
            if retrato and not src.get("userEnteredValue") and a in velha.mesclas:
                plano.imagens.setdefault(nome, []).append(a)
                alvo = nova.celulas.setdefault(para, {})
                if "userEnteredValue" not in src:
                    alvo.pop("userEnteredValue", None)
                else:
                    alvo["userEnteredValue"] = {}
                if not alvo:
                    nova.celulas.pop(para)
                plano.retratos_novos[a] = (nova.gid, para, nova.mesclas.get(para, (1, 1)), alvo.get("note"))
                valor = None
            if nome == INV and valor == {"stringValue": "Atuação básica"}:
                valor = {"stringValue": "Básica"}
            if nome == INV and re.fullmatch(r"(Y|BA|CC|DE)(40|252|464|676)", a):
                if "formulaValue" in (valor or {}) and re.fullmatch(
                        r'=IF\(([A-Z]+[0-9]+)="";"";\1\)', valor["formulaValue"]):
                    valor = None
            if valor is not None and "formulaValue" in (nova.valor(para) or {}):
                if a not in c["substituiveis"].get(nome, []):
                    raise mg.Incompativel(f"{painel}!{para}")
            if valor == {} and not retrato:
                raise mg.Incompativel(f"{nome}!{a}")
            if valor is None and not nota:
                continue
            antes = len(plano.pedidos)
            _entrada(nova, para, src, valor, nota, plano)
            if retrato and a in plano.retratos_novos:
                plano.retratos_novos[a] = (*plano.retratos_novos[a][:3], nova.celulas.get(para, {}).get("note"))
            plano.contagem[painel] += len(plano.pedidos) - antes
