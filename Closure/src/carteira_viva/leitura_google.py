"""Adapta a grade autenticada ao leitor tipado existente, sem interpretar regras."""
from closure_bot.ficha_leitor import FichaIlegivel, de_linhas
from closure_bot.ficha_nova.leitor import (CALCULO_TECNICA, GUIAS, de_abas, manifesto, mapa,
                                          posicao, titulos_leitura)

# Arquitetura da edição 2026. Os CSVs públicos e o lote OAuth usam os mesmos
# valores formatados e passam pelo mesmo leitor de rótulos e provas cruzadas.
LIMITES_NOVA = {"principal": "CB65", "pessoal": "AU106", "missoes": "S529", "amaldicoada": "AJ398",
                "invocacoes": "DK851", "configuracoes": "O1540"}
LIMITES_EXTRAS = {"inv_v2": "FE1443", "a3_v2": "AM458"}


def faixas_nova(paineis=None):
    titulos = titulos_leitura("amaldicoada" in (paineis or {}))
    faixas = {k: f"'{titulos[k]}'!A1:{LIMITES_NOVA[k]}" for k in mapa()["abas"]}
    for k in GUIAS:
        if k in (paineis or {}):
            faixas[k] = f"'{titulos[k]}'!A1:{LIMITES_EXTRAS[k]}"
    return faixas


def formato_novo(meta, arquivo, paineis=None):
    if not isinstance(meta, dict) or meta.get("spreadsheetId") != arquivo:
        raise FichaIlegivel("o Google não retornou a ficha solicitada")
    titulos = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta["sheets"]}
    if "ANALISE" in titulos and "Ficha Principal" not in titulos:
        return False
    renomeada = CALCULO_TECNICA in titulos
    nomes = titulos_leitura(renomeada)
    if any(titulos.get(nomes[k]) != aba["gid"] for k, aba in mapa()["abas"].items()):
        raise FichaIlegivel("as abas da ficha nova estão fora do formato")
    if renomeada and (nomes["a3_v2"] not in titulos or GUIAS["a3_v2"][2] in titulos):
        raise FichaIlegivel("confira o nome da guia Ficha Amaldiçoada")
    if paineis is not None:
        paineis.update({k: titulos[nomes[k]] for k in GUIAS if nomes[k] in titulos})
        if renomeada:
            paineis["amaldicoada"] = titulos[CALCULO_TECNICA]
    return True


def do_lote_novo(obj, arquivo, paineis=None):
    faixas = faixas_nova(paineis)
    if (not isinstance(obj, dict) or obj.get("spreadsheetId") != arquivo or
            not isinstance(obj.get("valueRanges"), list) or len(obj["valueRanges"]) != len(faixas)):
        raise FichaIlegivel("o Google não retornou todas as abas da ficha")
    abas = {}
    for (nome, faixa), dados in zip(faixas.items(), obj["valueRanges"]):
        if (dados.get("range") not in (faixa, faixa.replace("'", "")) or
                dados.get("majorDimension", "ROWS") != "ROWS"):
            raise FichaIlegivel("o Google retornou uma faixa diferente da solicitada")
        linhas = dados.get("values", [])
        y, x = posicao((LIMITES_EXTRAS if nome in GUIAS else LIMITES_NOVA)[nome])
        if not isinstance(linhas, list) or len(linhas) > y + 1:
            raise FichaIlegivel("a aba excede o limite de linhas")
        abas[nome] = []
        for linha in linhas:
            if (not isinstance(linha, list) or len(linha) > x + 1 or
                    any(type(v) not in (str, int, float, bool) for v in linha)):
                raise FichaIlegivel("linha fora do formato")
            abas[nome].append([str(v) for v in linha])
    renomeada = "amaldicoada" in (paineis or {})
    ids = manifesto(abas)
    if renomeada and "a3_v2" not in ids:
        raise FichaIlegivel("a Ficha Amaldiçoada não tem identificador em Fichas de Invocações!A2")
    for chave, gid in ids.items():
        if gid != (paineis or {}).get(chave):
            raise FichaIlegivel(f"Identificador de {titulos_leitura(renomeada)[chave]} diferente do modelo da ficha")
    return de_abas(abas, renomeada=renomeada)


def da_grade(obj, arquivo):
    if not isinstance(obj, dict) or obj.get("spreadsheetId") != arquivo:
        raise FichaIlegivel("o Google não retornou a ficha solicitada")
    abas = obj.get("sheets", [])
    if len(abas) != 1 or abas[0].get("properties", {}).get("title") != "ANALISE":
        raise FichaIlegivel("a planilha não tem a aba ANALISE")
    dados = abas[0].get("data", [])
    if len(dados) != 1 or dados[0].get("startRow", 0) != 0 or dados[0].get("startColumn", 0) != 0:
        raise FichaIlegivel("a grade ANALISE está incompleta")
    linhas = dados[0].get("rowData", [])
    if isinstance(linhas, list):
        # Formatação em linhas vazias não é uma exportação com mais registros.
        linhas = list(linhas)
        while linhas and not any(c.get("effectiveValue")
                                 for c in linhas[-1].get("values", [])):
            linhas.pop()
    # A linha sentinela impede aceitar uma exportação cortada no limite.
    if not isinstance(linhas, list) or len(linhas) > 20001:
        raise FichaIlegivel("a aba ANALISE excede o limite de linhas")
    valores = []
    for n, linha in enumerate(linhas, 1):
        celulas = linha.get("values", [])
        if not isinstance(celulas, list) or len(celulas) > 4:
            raise FichaIlegivel("a grade ANALISE está fora do formato")
        saida = []
        for col, celula in enumerate(celulas):
            efetivo = celula.get("effectiveValue", {})
            if "errorValue" in efetivo:
                # Não registrar a fórmula, o texto do Google nem o conteúdo da célula.
                raise FichaIlegivel(f"erro de fórmula em ANALISE!{'ABCD'[col]}{n}")
            tipos = set(efetivo) & {"stringValue", "numberValue", "boolValue"}
            if len(tipos) > 1 or (efetivo and not tipos):
                raise FichaIlegivel("valor de célula fora do formato")
            # Sheets pode omitir effectiveValue quando o resultado é vazio.
            # Não é o cache XLSX: a API entrega resultados vivos e errorValue.
            # O leitor/motor conservam vazio e não certificam contas sem entrada.
            valor = efetivo[next(iter(tipos))] if tipos else ""
            if type(valor) not in (str, int, float, bool):
                raise FichaIlegivel("valor de célula fora do formato")
            saida.append(valor)
        valores.append(saida)
    if not valores or valores[0] != ["chave", "valor", "célula", "parte"]:
        raise FichaIlegivel("o cabeçalho da ANALISE está fora do formato")
    ficha = de_linhas(valores)
    if "formato.versao" not in ficha:
        raise FichaIlegivel("a aba ANALISE está fora do formato (falta formato.versao)")
    return ficha
