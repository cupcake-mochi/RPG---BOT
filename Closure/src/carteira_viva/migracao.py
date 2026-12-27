"""Migração de edições da ficha. Só escreve na cópia nova."""
from collections import Counter
from dataclasses import dataclass, field, replace
import hashlib
import json
from pathlib import Path
import re

from closure_bot.ficha_nova.leitor import mapa, posicao
from .segredos import ErroCarteira
from . import paineis

BASE, PACOTE, COM_PORTE = "30/11", "04/12", "04/12 + Porte"
COM_TIPOS = "04/12 + Porte + entidades"
COM_TREINO = "04/12 + Porte + treinos"
COM_TIPOS_TREINO = "04/12 + Porte + entidades + treinos"
COM_EXTRAS = "04/12 + treinos extras"
COM_EVOCADOR = "04/12 + trilhas de Evocador"
COM_REVISAO = "04/12 + revisão de uso"
COM_AJUSTES = "05/12 + histórico de ajustes"
COM_DESTAQUES = "13/12 + destaques"
COM_TREINOS_CAMINHO = "13/12 + treinos do Caminho"
COM_CADASTROS = "14/12 + cadastros"
COM_REQUISITOS = "14/12 + requisitos"
COM_HERANCA = "14/12 + herança de origens"
COM_REINICIO = "19/12 + reinício de progressão"
COM_TREINO_POR_CATEGORIA = "19/12 + treino por categoria"
COM_APTIDOES_DOS_MARCOS = "20/12 + aptidões dos marcos"
COM_APTIDOES_UNICAS = "20/12 + aptidões sem repetição"
ATUAL = "20/12 + vínculos entre fichas"
MODELOS_COM_EXTRAS = (COM_APTIDOES_DOS_MARCOS, COM_APTIDOES_UNICAS, ATUAL)
EXPANDIDA = "04/12 + quartetos antigos"
INV = "Fichas de Invocações"
PRINCIPAL = "Ficha Principal"
PESSOAL = "Ficha Pessoal"
LISTAS = "Listas de Configurações"
AJUSTES = "Histórico de ajustes"
MISSOES = "Missões e XP"
AMALDICOADA = "Ficha Amaldiçoada"
MARCADOR_APTIDOES = ("Listas da Ficha Amaldiçoada", "A88")
ABAS_VISUAIS = ("Ciclo Maldito - Capa", "Guia da Ficha", PRINCIPAL, PESSOAL,
                "Ficha de Habilidades", INV, "Ficha Amaldiçoada", MISSOES, "Configurações")
FONTE_VISUAL = ("fontFamily", "fontSize", "underline", "strikethrough")
FORMATO_VISUAL = ("horizontalAlignment", "verticalAlignment", "wrapStrategy",
                  "padding", "textDirection", "textRotation")
ARTES_EXTERNAS = "importFunctionsExternalUrlAccessAllowed"
# As caixas ampliadas usam as alturas atuais do modelo como mínimo na migração.
# Os números abaixo são linhas da guia, com início e fim inclusivos.
FAIXAS_TEXTO_TECNICA = (
    (14, 19), (22, 30), (32, 34), (37, 40), (244, 244),
    (47, 47), (49, 54), (66, 66), (72, 76), (82, 83),
    (91, 95), (99, 104), (109, 114), (117, 121), (125, 129),
)
LINHAS_NOME_FEITICOS = (134, 156, 178, 200, 224, 246, 268, 290, 314, 336, 358, 380)
LINHAS_NOME_APTIDOES = (142, 162, 225, 245)
ENTRADAS_APTIDOES = {
    f"{titulo}{linha}": f"{entrada}{linha - 1}"
    for linha in LINHAS_NOME_APTIDOES
    for titulo, entrada in (("T", "U"), ("Z", "AA"), ("AF", "AG"))
}
MESCLAS_APTIDOES = {entrada: (1, 4) for entrada in ENTRADAS_APTIDOES.values()}
MESCLAS_APTIDOES.update({"T30": (1, 3), "W30": (1, 5)})
ROTULOS_APTIDOES = {"T30", *(f"{col}{linha - 1}"
                             for linha in LINHAS_NOME_APTIDOES for col in ("T", "Z", "AF"))}
# Texto da capacidade marcante e das duas menores, em blocos de quatro linhas.
LINHAS_TEXTO_ORIGEM = frozenset(n - 1 for inicio, fim in ((66, 81), (85, 103), (107, 123))
                                for n in range(inicio, fim + 1))
LINHAS_MINIMAS_TECNICA = frozenset(n - 1 for n in (
    11, 12, 14, 15, 89, 97, 105, 107, 115, 123, 136, 141, 161, 224, 244,
)) | frozenset(
    linha
    for inicio, fim in (
        *FAIXAS_TEXTO_TECNICA,
        *(faixa for n in LINHAS_NOME_FEITICOS for faixa in ((n, n), (n + 2, n + 7), (n + 18, n + 19))),
        *(faixa for n in LINHAS_NOME_APTIDOES for faixa in ((n + 1, n + 2), (n + 17, n + 18))),
    )
    for linha in range(inicio - 1, fim)
)
FORMATO_DATA_MISSAO = {"type": "DATE", "pattern": "dd/mm/yyyy"}
PORTE = ("Acervo pessoal", "CZ41")
ASSINATURAS = [(PRINCIPAL, "AF11"), (PRINCIPAL, "BM10"), (LISTAS, "S2"),
               ("Listas da Ficha Amaldiçoada", "AK22"), PORTE, (PRINCIPAL, "C34")]
# As entradas de Campanha (inclusive o nível inicial) nunca são assinatura.
ASSINATURAS += [(INV, c + str(linha)) for vida, talisma in
                (("H", "J"), ("AJ", "AL"), ("BL", "BN"), ("CN", "CP"))
                for c, linha in ((vida, 37), (vida, 39), (talisma, 20), (vida, 42))]
ASSINATURAS += [(PRINCIPAL, "Q89"), (LISTAS, "K2"), (LISTAS, "K31")]
ASSINATURAS += [(INV, "L7"), (INV, "S7"), ("Ficha Amaldiçoada", "P62"),
                (LISTAS, "IW2"), (LISTAS, "IX2"), (LISTAS, "IY2")]
ASSINATURAS += [(PRINCIPAL, "AF26"), (PRINCIPAL, "BO8"), (PRINCIPAL, "BQ29"),
                ("Ficha Amaldiçoada", "C149"), ("Acervo pessoal", "BD65"),
                (INV, "AB44"), (INV, "J16"), (INV, "X14"),
                (LISTAS, "W2"), (LISTAS, "IT2"), (LISTAS, "IV2")]
ASSINATURAS += [("Configurações", "C14"), ("Configurações", "I13")]
ASSINATURAS.append((LISTAS, "V19"))
HISTORICO = ("anteriores_recentes", "antes_dos_extras", "antes_do_evocador", "antes_da_revisao", "antes_dos_ajustes", "antes_do_caminho")
HISTORICO += ("antes_dos_cadastros", "antes_dos_requisitos", "antes_da_heranca", "antes_do_reinicio",
              "antes_do_treino_por_categoria", "antes_das_aptidoes_dos_marcos", "aptidoes_vinculo_provisorio",
              "antes_das_aptidoes_unicas", "antes_dos_vinculos")
FOTO = json.loads(Path(__file__).with_name("edicoes_ficha.json").read_text(encoding="utf-8"))


class Incompativel(ErroCarteira):
    def __init__(self, lugar):
        self.lugar = lugar
        super().__init__("Confira o formato da ficha antes de migrar.")


class LancamentoPendente(Incompativel):
    """O saldo só pode viajar após a conclusão do onEdit."""


def resumo(obj):
    texto = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(texto.encode()).hexdigest()


def endereco(linha, coluna):
    letras = ""
    coluna += 1
    while coluna:
        coluna, resto = divmod(coluna - 1, 26)
        letras = chr(65 + resto) + letras
    return f"{letras}{linha + 1}"


def faixa(gid, linha, coluna, altura=1, largura=1):
    return dict(sheetId=gid, startRowIndex=linha, endRowIndex=linha + altura,
                startColumnIndex=coluna, endColumnIndex=coluna + largura)


def linha_de_missao(linha):
    """Índice zero-based das 500 missões, excluindo o título de cada bloco."""
    return 8 <= linha <= 526 and (linha - 8) % 26 < 25


def dados(c, *, data_missao=False):
    # {} em userEnteredValue significa imagem. Não confundir com célula vazia.
    d = {k: c[k] for k in ("userEnteredValue", "note", "textFormatRuns") if k in c}
    estilo = c.get("userEnteredFormat", {})
    formato = estilo.get("textFormat", {})
    for chave in ("bold", "italic"):
        if formato.get(chave):
            d[chave] = True
    if data_missao and "numberValue" in d.get("userEnteredValue", {}):
        numero = estilo.get("numberFormat", {})
        if numero.get("type") in {"DATE", "DATE_TIME"}:
            d["numberFormat"] = numero
    return d


@dataclass
class Aba:
    gid: int
    tamanho: tuple
    mesclas: dict
    celulas: dict
    alertas: list = field(default_factory=list)
    formatos: dict = field(default_factory=dict)
    alturas: dict = field(default_factory=dict)
    larguras: dict = field(default_factory=dict)
    oculta: bool = False
    titulo: str | None = None
    grupos: list = field(default_factory=list)

    def valor(self, a):
        return self.celulas.get(a, {}).get("userEnteredValue")

    def valores(self):
        return {a: d["userEnteredValue"] for a, d in self.celulas.items() if d.get("userEnteredValue")}


class Ficha(dict):
    artes_externas = False


def valor_com_aparencia(valor):
    return bool(valor) and "boolValue" not in valor


def formato_visual(estilo):
    formato = {k: estilo[k] for k in FORMATO_VISUAL if k in estilo}
    if "padding" in formato:
        formato["padding"] = {k: estilo["padding"].get(k, 0) for k in ("top", "right", "bottom", "left")}
    fonte = estilo.get("textFormat", {})
    atributos = {k: fonte[k] for k in FONTE_VISUAL if k in fonte}
    if atributos:
        formato["textFormat"] = atributos
    return formato


def abas(resposta):
    saida = {}
    for s in resposta["sheets"]:
        fisicas = s["properties"]
        p = {**fisicas, "title": paineis.nome_interno(fisicas)}
        g = p.get("gridProperties")
        if not g or p["title"] in saida:
            raise Incompativel(p["title"])
        aba = Aba(p.get("sheetId", 0), (g["rowCount"], g["columnCount"]), {}, {},
                  oculta=p.get("hidden") is True, titulo=fisicas["title"])
        if p["title"] == PRINCIPAL:
            aba.grupos = sorted([[x["range"].get("startIndex", 0), x["range"]["endIndex"],
                                  x["depth"], bool(x.get("collapsed"))]
                                 for x in s.get("columnGroups", ())])
        for m in s.get("merges", []):
            i, j = m.get("startRowIndex", 0), m.get("startColumnIndex", 0)
            aba.mesclas[endereco(i, j)] = (m["endRowIndex"] - i, m["endColumnIndex"] - j)
        visual = p["title"] in ABAS_VISUAIS or p["title"] in paineis.DESTINOS.values()
        # A caixa vazia no painel já tem tamanho de fonte e alinhamento próprios.
        # A releitura após preencher a caixa precisa produzir a mesma assinatura.
        entradas = set()
        if p["title"] in paineis.DESTINOS.values() and paineis.ARQUIVO.is_file():
            nome = next(n for n,t in paineis.DESTINOS.items() if p["title"] == t)
            entradas = {posicao(a) for a in paineis.contrato()["mapa"][nome].values()}
        if p["title"] in (INV, paineis.DESTINOS[INV]) and paineis.ARQUIVO.is_file():
            # As caixas reservadas para fórmulas estão vazias no modelo leve.
            # A conferência visual da cópia preenchida precisa do formato inicial.
            entradas.update(posicao(a) for a in paineis.contrato()["adiadas"][p["title"]])
        if p["title"] == paineis.DESTINOS[INV] and paineis.ARQUIVO.is_file():
            # As caixas "Seu texto" não existiam no leiaute de dezembro.
            # Capturar seu formato também quando vazias para conferir o retorno.
            entradas.update(posicao(corpo) for _,corpo,_,_ in paineis.campos_talentos_inv())
        for bloco in s.get("data", []):
            if visual:
                for medidas, chave, desloc in ((aba.alturas, "rowMetadata", "startRow"),
                                               (aba.larguras, "columnMetadata", "startColumn")):
                    medidas.update({i: d["pixelSize"] for i, d in
                                    enumerate(bloco.get(chave, []), bloco.get(desloc, 0))
                                    if d.get("pixelSize", 0) > 0})
            for i, linha in enumerate(bloco.get("rowData", []), bloco.get("startRow", 0)):
                for j, c in enumerate(linha.get("values", []), bloco.get("startColumn", 0)):
                    d = dados(c, data_missao=p["title"] == MISSOES and j == 18 and linha_de_missao(i))
                    if d:
                        a = endereco(i, j)
                        aba.celulas[a] = d
                    if visual and (valor_com_aparencia(d.get("userEnteredValue")) or (i,j) in entradas):
                        regra = c.get("dataValidation", {}).get("condition", {}).get("type")
                        if regra != "BOOLEAN":
                            aba.formatos[endereco(i,j)] = formato_visual(c.get("userEnteredFormat", {}))
                    if c.get("effectiveValue", {}).get("errorValue") or fora_do_menu(c):
                        aba.alertas.append(endereco(i, j))
        saida[p["title"]] = aba
    return saida


def fora_do_menu(c):
    valor = c.get("userEnteredValue")
    if not valor or "formulaValue" in valor:
        return False
    regra = c.get("dataValidation", {}).get("condition", {})
    if regra.get("type") == "ONE_OF_LIST":
        return str(next(iter(valor.values()))) not in {v.get("userEnteredValue") for v in regra.get("values", [])}
    if regra.get("type") == "CUSTOM_FORMULA":
        # Campos numéricos antigos aceitam texto na origem. Preservar e avisar, sem converter.
        for item in regra.get("values", []):
            if re.fullmatch(r"=OR\(ISBLANK\(([A-Z]+[0-9]+)\);ISNUMBER\(\1\)\)", item.get("userEnteredValue", "")):
                return "numberValue" not in valor
    return False


def linha_de_ajuste(a):
    i, j = posicao(a)
    return 5 <= i < 35 and 0 <= j < 9


def conferir_historico(ficha, versao):
    ref = FOTO["abas"][AJUSTES]
    for nome, aba in ficha.items():
        if nome != AJUSTES and (aba.gid == ref["id"] or nome.casefold() == AJUSTES.casefold()):
            raise Incompativel(nome)
    historico = ficha.get(AJUSTES)
    if versao not in (COM_AJUSTES, COM_DESTAQUES, COM_TREINOS_CAMINHO, COM_CADASTROS, COM_REQUISITOS,
                      COM_HERANCA, COM_REINICIO, COM_TREINO_POR_CATEGORIA, *MODELOS_COM_EXTRAS):
        # Nas edições de 18 abas este nome pode ser uma criação particular.
        if historico is not None:
            raise Incompativel(AJUSTES)
        return
    if historico is None:
        raise Incompativel(AJUSTES)
    fixos = {}
    for a, c in historico.celulas.items():
        if "userEnteredValue" not in c:
            continue
        v = c["userEnteredValue"]
        if not v or "formulaValue" in v:
            raise Incompativel(f"{AJUSTES}!{a}")
        if not linha_de_ajuste(a):
            fixos[a] = v
    if resumo(fixos) != ref["valores"]:
        raise Incompativel(AJUSTES)


def edicao(ficha):
    if paineis.MARCADOR[0] in ficha:
        versao_painel = paineis.reconhecer(ficha)
        if versao_painel:
            # Cada assinatura de painel já verifica TODOS os IDs e dimensões.
            # A v4 ganhou colunas à direita e a guia do índice.
            conferir_historico(ficha, ATUAL)
            return versao_painel
    for nome, ref in FOTO["abas"].items():
        aba = ficha.get(nome)
        if nome == AJUSTES and aba is None:
            continue
        if aba is None or list(aba.tamanho) != ref["tamanho"] or aba.gid != ref["id"]:
            raise Incompativel(nome)
    assinaturas = [resumo(ficha[n].valor(a)) for n, a in ASSINATURAS]
    for versao, esperadas in FOTO["edicoes"].items():
        if esperadas == assinaturas:
            # O reinício altera apenas a progressão de XP. Preservar a
            # identificação das edições anteriores à tabela da campanha.
            if versao == COM_HERANCA and resumo(ficha["Missões e XP"].valor("F5")) == FOTO.get("progresso_com_reinicio"):
                versao = COM_REINICIO
                if resumo(ficha["Guia da Ficha"].valor("F25")) == FOTO.get("guia_treino_por_categoria"):
                    versao = COM_TREINO_POR_CATEGORIA
                    aba, celula = MARCADOR_APTIDOES
                    marcador = resumo(ficha[aba].valor(celula))
                    if marcador == FOTO["vinculos"]:
                        versao = ATUAL
                    elif marcador == FOTO["aptidoes_unicas"]:
                        versao = COM_APTIDOES_UNICAS
                    elif marcador == FOTO["aptidoes_dos_marcos"]:
                        versao = COM_APTIDOES_DOS_MARCOS
            conferir_historico(ficha, versao)
            # Uma edição no primeiro quarteto não atualiza as cópias já expandidas.
            if versao in (COM_TREINO_POR_CATEGORIA, *MODELOS_COM_EXTRAS) and any(
                posicao(a)[0] >= 220 and resumo(ficha[INV].valor(a)) == original
                for conjunto in HISTORICO
                for a, original in FOTO[conjunto].get(INV, {}).items()
            ):
                return EXPANDIDA
            return versao
    raise Incompativel(" / ".join(f"{n}!{a}" for n, a in ASSINATURAS))


def conferir_modelo(ficha):
    versao = edicao(ficha)
    if versao in paineis.MODELOS:
        return paineis.conferir_modelo(ficha, versao)
    if versao not in MODELOS_COM_EXTRAS or ficha.keys() != FOTO["abas"].keys():
        raise Incompativel("Ciclo Maldito")
    for nome, aba in ficha.items():
        esperado = FOTO["abas"][nome]["valores"]
        if versao in (COM_APTIDOES_DOS_MARCOS, COM_APTIDOES_UNICAS):
            esperado = FOTO["modelo_antes_dos_vinculos"].get(nome, esperado)
        if versao == COM_APTIDOES_DOS_MARCOS:
            esperado = FOTO["modelo_antes_das_aptidoes_unicas"].get(nome, esperado)
        if resumo(aba.valores()) != esperado:
            raise Incompativel(nome)


def quartetos(aba):
    encontrados = []
    for i in (1, 2, 3):
        cab = 9 + 212 * i
        marcas = [aba.valor(f"{col}{cab+2}") for col in ("F", "AH", "BJ", "CL")]
        if all(v and "formulaValue" in v for v in marcas) and not aba.valor(f"X{cab}"):
            encontrados.append(i)
        elif any(marcas) or not aba.valor(f"X{cab}"):
            raise Incompativel(f"{INV}!F{cab}")
    return encontrados


def criar_quartetos(aba, grupos):
    """Reproduz o cabeçalho do Apps Script sobre o primeiro quarteto ainda vazio."""
    pedidos = []
    for grupo in grupos:
        cab = 8 + 212 * grupo
        pedidos.extend([
            {"unmergeCells": {"range": faixa(aba.gid, cab, 5, 1, 26)}},
            {"copyPaste": {"source": faixa(aba.gid, 8, 0, 211, 117),
                           "destination": faixa(aba.gid, cab, 0, 211, 117), "pasteType": "PASTE_NORMAL"}},
            {"updateCells": {"range": faixa(aba.gid, cab, 5), "fields": "userEnteredValue",
                             "rows": [{"values": [{"userEnteredValue": aba.valor(endereco(cab, 5))}]}]}},
            {"updateCells": {"range": faixa(aba.gid, cab, 4), "fields": "note",
                             "rows": [{"values": [{"note": aba.celulas.get(endereco(cab, 4), {}).get("note", "")}]}]}},
        ])
        for j in range(4):
            for l in (cab + 2, cab + 37):
                pedidos.append({"findReplace": {"range": faixa(aba.gid, l, 5 + 28*j),
                    "find": f"Invocação {j+1:02}", "replacement": f"Invocação {grupo*4+j+1:02}",
                    "includeFormulas": True}})
    return pedidos


def assinatura(ficha):
    # A cópia de aba própria recebe outro gid. Valores calculados podem mudar sem edição.
    return resumo({n: resumo([s.tamanho, s.mesclas, s.celulas]) for n, s in ficha.items()})


def assinatura_visual(ficha):
    dados = {n: [aba.oculta, aba.alturas, aba.larguras,
                       {a: f for a, f in aba.formatos.items() if f and valor_com_aparencia(aba.valor(a))}]
             for n, aba in ficha.items() if n in ABAS_VISUAIS or n in paineis.DESTINOS.values()}
    if PRINCIPAL in dados and ficha[PRINCIPAL].grupos:
        dados[PRINCIPAL].append(ficha[PRINCIPAL].grupos)
    return resumo(dados)


@dataclass
class Plano:
    pedidos: list = field(default_factory=list)
    imagens: dict = field(default_factory=dict)
    proprias: list = field(default_factory=list)
    contagem: Counter = field(default_factory=Counter)
    revisar: list = field(default_factory=list)
    retratos_novos: dict = field(default_factory=dict)
    ids_imagens: dict = field(default_factory=dict)
    paineis: bool = False


def valor_anterior(nome, a, versao, v):
    if versao == ATUAL:
        return False
    for conjunto in HISTORICO:
        antigo = FOTO[conjunto].get(nome, {}).get(a)
        if antigo is not None and antigo == resumo(v):
            return True
    if versao != BASE and not (versao == PACOTE and (nome, a) == PORTE):
        return False
    anterior = FOTO["antes"].get(nome, {}).get(a)
    if anterior is not None:
        return anterior == resumo(v)
    # As invocações adicionais repetiam o número da arte e os 8 PV iniciais.
    if nome == INV:
        i, j = posicao(a)
        if i > 219 and i % 212 in (9, 30):
            return FOTO["antes"].get(INV, {}).get(endereco(i % 212, j)) == resumo(v)
    return False


def faixas_de_cor(gid, linhas):
    """Combina trechos iguais em retângulos. Não copia validações ou fórmulas."""
    pedidos = []
    anteriores = {}
    for i, linha in enumerate(linhas):
        atuais = {}
        j = 0
        while j < len(linha):
            fim = j + 1
            while fim < len(linha) and linha[fim] == linha[j]:
                fim += 1
            estilo = linha[j]
            if estilo:
                chave = (j, fim)
                anterior = anteriores.get(chave)
                if anterior and anterior["cell"]["userEnteredFormat"] == estilo:
                    anterior["range"]["endRowIndex"] = i + 1
                    atuais[chave] = anterior
                else:
                    bloco = {"range": faixa(gid, i, j, 1, fim-j),
                             "cell": {"userEnteredFormat": estilo},
                             "fields": "userEnteredFormat(backgroundColorStyle,textFormat.foregroundColorStyle)"}
                    pedidos.append({"repeatCell": bloco})
                    atuais[chave] = bloco
            j = fim
        anteriores = atuais
    return pedidos


def copiar_medidas(gid, dimensao, anteriores, atuais, *, manter_minimo=()):
    blocos = []
    for indice, tamanho in sorted(anteriores.items()):
        if indice in manter_minimo:
            tamanho = max(tamanho, atuais.get(indice, 0))
        if atuais.get(indice) == tamanho:
            continue
        atuais[indice] = tamanho
        if blocos and blocos[-1][1] == indice and blocos[-1][2] == tamanho:
            blocos[-1][1] = indice + 1
        else:
            blocos.append([indice, indice + 1, tamanho])
    return [{"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": dimensao, "startIndex": inicio, "endIndex": fim},
        "properties": {"pixelSize": tamanho}, "fields": "pixelSize"}}
        for inicio, fim, tamanho in blocos]


def copiar_aparencia(origem, destino, plano):
    campos = ",".join([*("userEnteredFormat." + k for k in FORMATO_VISUAL),
                       *("userEnteredFormat.textFormat." + k for k in FONTE_VISUAL)])
    for nome in ABAS_VISUAIS:
        if plano.paineis and nome in paineis.DESTINOS:
            continue
        if nome not in origem or nome not in destino:
            continue
        antes, depois = origem[nome], destino[nome]
        minimo = LINHAS_MINIMAS_TECNICA if nome == "Ficha Amaldiçoada" else ()
        if nome == PESSOAL:
            # A ficha antiga cortava a quarta linha de cada bloco.
            minimo = LINHAS_TEXTO_ORIGEM
        if nome == "Guia da Ficha":
            # Cada revisão pode ampliar as instruções ou os tutoriais ilustrados.
            minimo = set(depois.alturas)
        if nome == PRINCIPAL:
            minimo = range(70) if paineis.INDICE in destino else (65,)
        plano.pedidos.extend(copiar_medidas(depois.gid, "ROWS", antes.alturas, depois.alturas,
                                           manter_minimo=minimo))
        larguras = antes.larguras
        if nome == PRINCIPAL and paineis.INDICE in destino:
            larguras = {i: w for i,w in larguras.items() if i < paineis.INICIO_CONSULTA}
        plano.pedidos.extend(copiar_medidas(depois.gid, "COLUMNS", larguras, depois.larguras))
        if antes.oculta != depois.oculta:
            depois.oculta = antes.oculta
            plano.pedidos.append({"updateSheetProperties": {
                "properties": {"sheetId": depois.gid, "hidden": antes.oculta}, "fields": "hidden"}})
        for a, formato in antes.formatos.items():
            if nome == PRINCIPAL and paineis.INDICE in destino and posicao(a)[1] >= paineis.INICIO_CONSULTA:
                continue
            # Guias, rótulos e regras que mudaram continuam com o estilo do modelo novo.
            if antes.valor(a) != depois.valor(a) or formato == depois.formatos.get(a):
                continue
            depois.formatos[a] = formato
            plano.pedidos.append({"updateCells": {
                "range": faixa(depois.gid, *posicao(a)), "fields": campos,
                "rows": [{"values": [{"userEnteredFormat": formato}]}]}})
    if plano.paineis:
        # Os campos extras da primeira A3 (descrições de Classe 0, B/D e
        # escolhas da campanha) podem estar vazios no modelo. A leitura de
        # retorno passa a incluir seu formato assim que recebem um valor.
        for nome in paineis.DESTINOS.values():
            if nome not in origem:
                continue
            antes, depois = origem[nome], destino[nome]
            for a, formato in antes.formatos.items():
                valor = antes.valor(a)
                if (not valor_com_aparencia(valor) or "formulaValue" in valor
                        or a in depois.formatos or valor != depois.valor(a) or not formato):
                    continue
                depois.formatos[a] = formato
                plano.pedidos.append({"updateCells": {
                    "range": faixa(depois.gid,*posicao(a)), "fields": campos,
                    "rows": [{"values": [{"userEnteredFormat":formato}]}]}})
    if getattr(origem, "artes_externas", False) and not getattr(destino, "artes_externas", False):
        destino.artes_externas = True
        plano.pedidos.append({"updateSpreadsheetProperties": {
            "properties": {ARTES_EXTERNAS: True}, "fields": ARTES_EXTERNAS}})


def treinos_do_caminho(destino, plano):
    """A gravação pela API não dispara o onEdit da cópia."""
    def texto(aba, a):
        return (destino[aba].valor(a) or {}).get("stringValue", "").strip().casefold()

    caminho = texto(PRINCIPAL, "C6")
    config = "Configurações"
    linha = next((i for i in range(11, 17) if texto(LISTAS, f"S{i}") == caminho), None)
    fixas, modo = set(), ""
    if caminho and linha:
        fixas = {texto(LISTAS, f"{c}{linha}") for c in "TU"}
        modo = texto(LISTAS, f"V{linha}")
    elif caminho and caminho == texto(config, "C537"):
        fixas = {texto(config, "F544"), texto(config, "F545")}
        modo = texto(config, "F547")

    def gravar(nome, caixa, valor):
        aba = destino[nome]
        aba.celulas.setdefault(caixa, {})["userEnteredValue"] = valor
        plano.pedidos.append({"updateCells": {
            "range": faixa(aba.gid, *posicao(caixa)), "fields": "userEnteredValue",
            "rows": [{"values": [{"userEnteredValue": valor}]}]}})
        plano.contagem[nome] += 1

    def marcar(nome, caixa, formula):
        if destino[nome].valor(caixa) in (None, {"boolValue": False}):
            gravar(nome, caixa, {"formulaValue": formula})

    for i in range(10, 33):
        nome = texto(PRINCIPAL, f"C{i}")
        if nome and nome in fixas:
            marcar(PRINCIPAL, f"M{i}", f"='{LISTAS}'!S{i+10}")
    categorias = {"arma de fogo", "balestra"} if modo == "fogo e balestra" else set()
    if modo == "categorias selecionadas":
        categorias = {texto(config, f"F{i}") for i in range(548, 561)}
    grupos = (("AA38", 46), ("AA47", 50), ("AE38", 45), ("AE46", 50),
              ("AI38", 43), ("AI44", 47), ("AI48", 50),
              ("AM38", 43), ("AM44", 47), ("AM48", 50),
              ("AR38", 43), ("AR44", 47), ("AR48", 50))
    pessoal = destino[PESSOAL]
    for i, (caixa, ultima) in enumerate(grupos, 20):
        linha, coluna = posicao(caixa)
        nome = texto(PESSOAL, endereco(linha, coluna + 1))
        fixa = modo == "todas" or (nome and nome in categorias)
        auto = f"='{LISTAS}'!V{i}"
        if fixa:
            marcar(PESSOAL, caixa, auto)
        valor = pessoal.valor(caixa) or {}
        if "formulaValue" in valor and valor["formulaValue"] != auto:
            # A cópia calculará fórmulas próprias; o migrador não tenta avaliá-las.
            continue
        ativa = valor.get("boolValue") is True or (valor.get("formulaValue") == auto and fixa)
        letras = caixa.rstrip("0123456789")
        formula = f"=${letras}${linha + 1}"
        for r in range(linha + 2, ultima + 1):
            arma = f"{letras}{r}"
            if ativa:
                marcar(PESSOAL, arma, formula)
            elif pessoal.valor(arma) == {"formulaValue": formula}:
                gravar(PESSOAL, arma, {"boolValue": False})


def nomes_das_aptidoes(velha, nova):
    """Mantém o título calculado e leva a escolha anterior ao campo editável."""
    celulas = dict(velha.celulas)
    for titulo, entrada in ENTRADAS_APTIDOES.items():
        anterior = celulas.get(titulo, {})
        valor = anterior.get("userEnteredValue") or {}
        if "formulaValue" not in (nova.valor(titulo) or {}) or not valor:
            continue
        formula = valor.get("formulaValue", "")
        if formula.startswith("=IFERROR(INDEX(FILTER('Ficha Principal'!$BR$59:$BR$65;"):
            # Vínculo provisório anterior à publicação no modelo.
            valor = {}
        if valor and celulas.get(entrada, {}).get("userEnteredValue") not in (None, valor):
            raise Incompativel(f"{AMALDICOADA}!{entrada}")
        if valor:
            celulas[entrada] = {**celulas.get(entrada, {}), "userEnteredValue": valor}
            if "stringValue" in valor and "textFormatRuns" in anterior:
                celulas[entrada]["textFormatRuns"] = anterior["textFormatRuns"]
        celulas[titulo] = {k: v for k, v in anterior.items() if k not in ("userEnteredValue", "textFormatRuns")}
    return replace(velha, celulas=celulas)


def celula_guia(a, src, dst, plano, versao):
    """O valor da instrução vem do modelo. Conservar observações e textos particulares."""
    ref = paineis.contrato()["guia_v7" if versao in paineis.COM_BASE else "guia_v6"].get(a)
    if ref is None:
        return src
    nota = src.get("note") or ""
    ajuda = dst.get("note") or ""
    anterior = ref.get("ajuda")
    if anterior and anterior != ajuda and ajuda and anterior in nota:
        nota = nota.replace(anterior, "").strip()
    valor = src.get("userEnteredValue")
    if valor and valor != dst.get("userEnteredValue") and resumo(valor) not in ref["origens"]:
        # Uma anotação digitada sobre uma antiga instrução não pode substituir
        # o novo link ou fórmula de revisão, nem desaparecer silenciosamente.
        original = "Conteúdo anterior de " + a + "\n" + str(next(iter(valor.values())))
        if original not in nota:
            nota = "\n\n".join(filter(None, (nota, original)))
        plano.revisar.append(f"Guia da Ficha!{a}")
    if ajuda and ajuda not in nota:
        nota = "\n\n".join(filter(None, (ajuda, nota)))
    cel = dict(dst)
    if nota:
        cel["note"] = nota
    return cel


def nota_atualizada(nome, a, recebida, anterior, nova):
    """Troca apenas a instrução de fábrica, preservando o texto do jogador."""
    recebida, nova = recebida or "", nova or ""
    if not recebida or recebida in (nova, anterior):
        return nova
    if resumo(recebida) in FOTO["notas_anteriores"].get(nome, {}).get(a, ()):
        return nova
    # Uma atualização anterior pode ter unido a instrução e a anotação.
    # Só retirar blocos exatos. Uma palavra dentro de um relato não é uma ajuda.
    ajudas = sorted(set((anterior, nova)) - {"", None}, key=len, reverse=True)
    while recebida:
        antes = recebida
        for ajuda in ajudas:
            if recebida.startswith(ajuda + "\n"):
                recebida = recebida[len(ajuda):].lstrip("\n")
            if recebida.endswith("\n" + ajuda):
                recebida = recebida[:-len(ajuda)].rstrip("\n")
            if recebida == ajuda:
                recebida = ""
        if recebida == antes:
            break
    if not recebida or recebida in (nova, anterior):
        return nova
    return "\n\n".join(filter(None, (nova, recebida)))


def planejar(origem, destino):
    """Devolve os pedidos e transforma a leitura do destino no estado esperado."""
    versao = edicao(origem)
    versao_destino = edicao(destino)
    novo = versao_destino in paineis.MODELOS
    textos = versao == versao_destino == paineis.VERSAO and paineis.precisa_textos(origem, destino)
    reparo = textos or versao == versao_destino == paineis.VERSAO and paineis.precisa_talentos_inv(origem)
    sob_demanda = (versao_destino in paineis.COM_BASE and paineis.BASE in destino
                   and (versao != versao_destino or reparo))
    if (versao == paineis.VERSAO and versao_destino != versao
            or versao == paineis.V7 and versao_destino not in paineis.COM_BASE
            or versao == paineis.V6 and versao_destino not in paineis.COM_GUIA_V6
            or versao == paineis.V5 and versao_destino not in paineis.COM_GUIA
            or versao == paineis.V4 and versao_destino not in paineis.COM_CONSULTA
            or versao == paineis.V3 and versao_destino not in paineis.COM_NOMES_NOVOS):
        raise Incompativel(versao_destino)
    if versao_destino in paineis.COM_NOMES_NOVOS and any(
            nome.casefold() == paineis.MOTOR.casefold() for nome in origem):
        raise Incompativel(paineis.MOTOR)
    consulta = versao_destino in paineis.COM_CONSULTA and paineis.INDICE in destino
    if consulta and versao not in paineis.COM_CONSULTA and any(
            nome.casefold() == paineis.INDICE.casefold() for nome in origem):
        raise Incompativel(paineis.INDICE)
    origem_painel = versao in paineis.EDICOES
    if sob_demanda and versao not in paineis.COM_BASE and any(n.casefold() == paineis.BASE.casefold() for n in origem):
        raise Incompativel(paineis.BASE)
    if not novo and (origem_painel or versao_destino not in MODELOS_COM_EXTRAS
            or (versao == ATUAL and versao_destino != ATUAL)
            or quartetos(origem[INV]) != quartetos(destino[INV])):
        raise Incompativel(INV)
    plano = Plano(paineis=novo)
    if sob_demanda:
        painel = paineis.DESTINOS[INV]
        iniciais = destino[painel].celulas.copy()
        reservadas = set(paineis.contrato()["adiadas"][painel])
    if novo and not origem_painel:
        paineis.transferir(origem, destino, plano, versao)
    if origem_painel:
        paineis.pendencias(origem)
        fotos = paineis.fotos()
        saldos = {paineis.contrato()["mapa"][INV][chave]
                  for chave in paineis.contrato()["substituiveis"].get(INV, [])}
    m = mapa()
    abertas = {a["titulo"] for a in m["abas"].values()}
    if novo:
        abertas.update(paineis.DESTINOS.values())
    rotulos = {(m["abas"][aba]["titulo"], a) for provas in m["blocos"].values() for aba, a in provas}
    rotulos.update((AMALDICOADA, a) for a in ROTULOS_APTIDOES)
    for nome, velha in origem.items():
        if sob_demanda and nome == paineis.BASE:
            continue
        if consulta and nome == paineis.INDICE:
            continue
        if novo and nome in paineis.DESTINOS:
            continue
        if nome not in destino:
            plano.proprias.append(nome)
            destino[nome] = velha
            continue
        nova = destino[nome]
        if velha.gid != nova.gid:
            plano.ids_imagens[nome] = nova.gid
        novas_mesclas = nova.mesclas
        if sob_demanda and versao not in paineis.COM_BASE and nome == painel:
            # Só mudam as três legendas dos interruptores na linha 12.
            novas_mesclas = {a: d for a, d in nova.mesclas.items() if a not in ("D12", "Q12", "AD12")}
        if consulta and nome == PRINCIPAL and versao not in paineis.COM_CONSULTA:
            # Mesclas da nova área não têm correspondência nas fichas anteriores.
            # Exigir igualdade no retângulo de origem, inclusive na borda CH.
            novas_mesclas = {a: d for a,d in nova.mesclas.items() if posicao(a)[1] < paineis.INICIO_CONSULTA}
        # A edição com extras já tem entradas próprias. Seus títulos são fórmulas,
        # nunca escolhas a transferir para os menus manuais.
        if nome == AMALDICOADA and versao not in MODELOS_COM_EXTRAS and not all(
                a in velha.mesclas for a in MESCLAS_APTIDOES):
            if all(novas_mesclas.get(a) == dimensao for a, dimensao in MESCLAS_APTIDOES.items()):
                novas_mesclas = {a: d for a, d in novas_mesclas.items() if a not in MESCLAS_APTIDOES}
            velha = nomes_das_aptidoes(velha, nova)
        if (velha.mesclas != nova.mesclas and velha.mesclas != novas_mesclas
                and not (origem_painel and paineis.mesclas_compativeis(versao,nome,velha,nova))):
            raise Incompativel(nome)
        notas_revisadas = (paineis.contrato().get("notas_v8", {}).get(nome, {})
                           if novo and versao_destino == paineis.VERSAO else {})
        enderecos = velha.celulas.keys() | nova.celulas.keys()
        if origem_painel and nome == paineis.DESTINOS[INV]:
            enderecos.update(fotos & velha.mesclas.keys())
        for a in sorted(enderecos):
            if consulta and nome == PRINCIPAL and posicao(a)[1] >= paineis.INICIO_CONSULTA:
                continue
            src = velha.celulas.get(a, {})
            dst = nova.celulas.get(a, {})
            if sob_demanda:
                if nome == painel and a in reservadas and "formulaValue" in (src.get("userEnteredValue") or {}):
                    # O quarteto não deve ser ativado só porque a v6 calculava os 16.
                    src = dict(src)
                    src.pop("userEnteredValue")
                if (versao not in paineis.COM_BASE or nome == PRINCIPAL) and paineis.fixo_v7(nome, a):
                    src = paineis.fabrica_v7(nome, a, src, dst, plano)
            if versao_destino == paineis.VERSAO and nome == paineis.DESTINOS[paineis.TEC]:
                # O conteúdo digitado nos cabeçalhos antigos não deve sobrepor os menus.
                if a in paineis.contrato()["titulos_pactos"]:
                    anotacao = src.get("note", "")
                    anterior = src.get("userEnteredValue")
                    padroes = paineis.contrato()["padroes_v8"][nome][a]
                    if anterior and resumo(anterior) not in padroes and anterior != dst.get("userEnteredValue"):
                        anotacao = "\n\n".join(filter(None,(anotacao, "Conteúdo anterior de "+a+"\n"+str(next(iter(anterior.values()))))))
                        plano.revisar.append(f"{nome}!{a}")
                    src = {**dst, "note": anotacao} if anotacao else {k:v for k,v in dst.items() if k != "note"}
            if versao_destino in paineis.COM_GUIA and nome == "Guia da Ficha":
                if versao_destino in paineis.COM_GUIA_V6:
                    src = celula_guia(a, src, dst, plano, versao_destino)
                if a in ("N10", "C36", "C39") and dst.get("note"):
                    ajuda = dst["note"]
                    nota = src.get("note") or ""
                    if a == "C39":
                        if sob_demanda:
                            nota = nota.replace(paineis.contrato()["legenda_v6"], "").strip()
                        antiga = ("A caixa Criar invocações cria o grupo. O + à esquerda abre o quarteto "
                                  "e o + acima da grade abre as colunas laterais.")
                        # Durante a implantação a Oficial ainda pode conter o texto anterior.
                        if antiga not in ajuda and antiga in nota:
                            nota = nota.replace(antiga, "").strip()
                    if not nota.strip():
                        nota = ajuda
                    elif ajuda not in nota:
                        nota = ajuda + "\n\n" + nota
                    src = {**src, "note": nota}
                # Preservar a imagem nativa da Oficial, mesmo se a leitura omitir
                # userEnteredValue de apenas um dos lados. C42 pode não ter nota.
                if (a in ("C16", "C19", "C22", "C30", "C36", "C39", "C42", "C46", "C54", "C58")
                        and not src.get("userEnteredValue")
                        and not dst.get("userEnteredValue")):
                    src = dict(src)
                    if "userEnteredValue" in dst:
                        src["userEnteredValue"] = dst["userEnteredValue"]
                    else:
                        src.pop("userEnteredValue", None)
            revisada = a in notas_revisadas
            if revisada:
                nova_nota = nota_atualizada(nome, a, src.get("note"), notas_revisadas[a], dst.get("note"))
                src = dict(src)
                if nova_nota:
                    src["note"] = nova_nota
                else:
                    src.pop("note", None)
            if textos and paineis.texto_antigo(nome, a, src):
                # O texto do livro fica com a versão da Oficial. Uma anotação na célula continua sendo do jogador.
                if src.get("note") == dst.get("note"):
                    continue
                src = {**dst, "note": src.get("note", "")} if src.get("note") else {k: v for k, v in dst.items() if k != "note"}
            if novo and versao != versao_destino and paineis.mudanca_modelo(nome, a, src, versao, versao_destino):
                if not revisada or src.get("note") == dst.get("note"):
                    continue
                src = {**dst, "note": src["note"]}
            # Uma capa personalizada pode ter a sua própria imagem nativa.
            # Na capa padrão o vínculo com AJ9 continua sendo o do modelo novo.
            foto_capa = (nome, a) == ("Ciclo Maldito - Capa", "M5") and not src.get("userEnteredValue")
            retrato = (nome, a) == (PRINCIPAL, "AJ9") or foto_capa
            foto_inv = nome == INV and re.fullmatch(r"(F|AH|BJ|CL)(12|224|436|648)", a)
            if origem_painel and nome == paineis.DESTINOS[INV] and a in fotos:
                foto_inv = True
            # A API pode omitir userEnteredValue ao ler uma imagem na célula.
            # Transferir o intervalo nativo preserva tanto a imagem quanto o vazio.
            if (retrato or foto_inv) and a in velha.mesclas and not src.get("userEnteredValue"):
                plano.imagens.setdefault(nome, []).append(a)
                if src:
                    nova.celulas[a] = dict(src)
                else:
                    nova.celulas.pop(a, None)
                plano.contagem[nome] += 1
                continue
            v, padrao = src.get("userEnteredValue"), dst.get("userEnteredValue")
            formato_data = None
            if nome == MISSOES and re.fullmatch(r"S[0-9]+", a) and "numberValue" in (v or {}):
                if linha_de_missao(int(a[1:]) - 1):
                    formato_data = src.get("numberFormat", FORMATO_DATA_MISSAO)
            if src == dst and (formato_data is None or dst.get("numberFormat") == formato_data):
                continue
            edita = nome in abertas or (nome, a) == (LISTAS, "IZ2") or (nome == AJUSTES and linha_de_ajuste(a))
            if (nome, a) == ("_CORES", "E1") and (v or {}).get("stringValue", "").startswith("cor: "):
                edita = True
            proteger = not retrato and (not edita or (nome, a) in rotulos or padrao and "formulaValue" in padrao)
            if (novo and origem_painel and nome == paineis.DESTINOS[INV]
                    and "numberValue" in (v or {}) and a in saldos):
                proteger = False
            # Campos livres nas edições antigas. Só uma entrada manual explícita
            # tem precedência sobre o vínculo novo, nunca uma fórmula da origem.
            familia = nome == "Ficha Amaldiçoada" and re.fullmatch(r"(B|M)(4[7-9]|5[0-6])", a)
            origem_manual = nome == PESSOAL and a in ("C57", "K57")
            # Grau, Estigma e Desgaste são sugestões do catálogo. A ficha permite
            # sobrescrever apenas esses três resultados com uma escolha manual.
            if (nome == PESSOAL and re.fullmatch(r"(?:AP|AR|AU)2[1-8]", a)
                    and "formulaValue" in (padrao or {})
                    and ("numberValue" in (v or {}) or (v or {}).get("stringValue", "").strip())):
                proteger = False
            if (familia or origem_manual) and (v or {}).get("stringValue", "").strip():
                proteger = False
            mudou = v != padrao
            if mudou and versao == COM_DESTAQUES and nome == "Guia da Ficha" and a == "F25" and resumo(v) == FOTO["guia_destaques"]:
                mudou = False
            if mudou and nome == AMALDICOADA and a in ENTRADAS_APTIDOES and not v:
                mudou = False
            # O seletor antigo de CD e o texto da armadura deram lugar a
            # vínculos. Guardar as escolhas divergentes junto do campo novo.
            if ((versao_destino == ATUAL or novo) and nome in (PRINCIPAL, AMALDICOADA)
                    and ((nome == PRINCIPAL and a in ("BN32", "BR21"))
                         or (nome == AMALDICOADA and a in ("B15", "H15", "N15")))
                    and "formulaValue" in (padrao or {}) and v and "formulaValue" not in v):
                igual = a == "BN32" and v == velha.valor("BN31")
                if not igual:
                    antes = next(iter(v.values()))
                    aviso = f"Antes da atualização, {a} continha {antes}. Confira a escolha atual."
                    src = {**src, "note": "\n\n".join(filter(None, [src.get("note"), aviso]))}
                    plano.revisar.append(f"{nome}!{a}")
                mudou = False
            if mudou and not origem_painel and valor_anterior(nome, a, versao, v):
                # O 8 de fábrica também pode ser a vida real de uma entidade nomeada.
                i, j = posicao(a)
                mudou = nome == INV and i % 212 == 30 and bool(velha.valor(endereco(i - 21, j)))
            if mudou and proteger:
                plano.revisar.append(f"{nome}!{a}")
                mudou = False
            if mudou and v == {}:
                plano.imagens.setdefault(nome, []).append(a)
                nova.celulas[a] = dict(src)
            else:
                campos, celula, esperado = [], {}, dict(dst)
                if not proteger and formato_data is not None and formato_data != dst.get("numberFormat"):
                    campos.append("userEnteredFormat.numberFormat")
                    celula.setdefault("userEnteredFormat", {})["numberFormat"] = formato_data
                    esperado["numberFormat"] = formato_data
                for k in ("userEnteredValue", "textFormatRuns", "note", "bold", "italic"):
                    if k == "note" and not revisada and a in FOTO["notas_anteriores"].get(nome, {}):
                        nota = src.get(k, "")
                        if not nota or resumo(nota) in FOTO["notas_anteriores"][nome][a]:
                            continue
                        if dst.get(k) and nota != dst[k]:
                            # Conserva a orientação atual e a anotação particular.
                            unida = nota_atualizada(nome, a, nota, "", dst[k])
                            if unida == dst[k]:
                                continue
                            esperado[k] = celula[k] = unida
                            campos.append(k)
                            continue
                    if k == "userEnteredValue" and not mudou:
                        continue
                    if k == "textFormatRuns" and not mudou and v != padrao:
                        continue
                    if k in ("bold", "italic") and (proteger or not v and not padrao):
                        continue
                    if src.get(k) == dst.get(k) and not (k == "textFormatRuns" and mudou and k in src):
                        continue
                    esperado.pop(k, None)
                    if k in src:
                        esperado[k] = src[k]
                    if k in ("bold", "italic"):
                        campos.append("userEnteredFormat.textFormat." + k)
                        celula.setdefault("userEnteredFormat", {}).setdefault("textFormat", {})[k] = src.get(k, False)
                    else:
                        campos.append(k)
                        if k in src:
                            celula[k] = src[k]
                if not campos:
                    continue
                plano.pedidos.append({"updateCells": {"range": faixa(nova.gid, *posicao(a)),
                    "rows": [{"values": [celula]}], "fields": ",".join(campos)}})
                if esperado:
                    nova.celulas[a] = esperado
                else:
                    nova.celulas.pop(a, None)
            plano.contagem[nome] += 1
    if versao_destino == paineis.VERSAO:
        # Os cadastros e as anotações particulares já chegaram neste ponto.
        paineis.ajustar_talentos_inv(destino, plano)
    if sob_demanda:
        ativos = set()
        if versao in paineis.COM_BASE:
            for grupo, (caixa, _) in paineis.CONTROLES.items():
                if origem[painel].valor(caixa) == {"boolValue": True}:
                    ativos.add(grupo)
        paineis.ativar_usados(destino, iniciais, plano, ativos)
    treinos_do_caminho(destino, plano)
    copiar_aparencia(origem, destino, plano)
    if novo and origem_painel and (versao != versao_destino or reparo):
        for nome in paineis.DESTINOS.values():
            antes, depois = origem[nome], destino[nome]
            for eixo, chave in (("ROWS", "alturas"), ("COLUMNS", "larguras")):
                minimo = getattr(depois,chave)
                plano.pedidos.extend(copiar_medidas(depois.gid, eixo, getattr(antes,chave), minimo,
                                                    manter_minimo=set(minimo)))
    if novo and (versao != versao_destino or reparo):
        paineis.acomodar_textos(destino, plano)
    return plano
