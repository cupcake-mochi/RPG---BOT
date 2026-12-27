"""Criação no Ciclo 2026. O navegador nunca escolhe células nem fontes de menu."""
import hashlib
from urllib.parse import urlencode

from closure_bot.ficha_nova.leitor import mapa, posicao
from . import criacao_plano as cp
from .provedores import ErroProvedor
from .segredos import json_bytes

IDENTIDADE = dict(zip(
    "idade altura genero olhos cabelo pele traco aparencia cicatrizes personalidade lacos historia legados".split(),
    ("Idade", "Altura", "Gênero", "Olhos", "Cabelo", "Pele", "Traço", "Aparência", "Cicatrizes",
     "Personalidade", "Laços", "História", "Legados")))
GRADES = {"principal": "A1:BF50", "pessoal": "A1:T106"}
ORIGEM_ATUAL = "'Acervo pessoal'!FS2:FS39"
ATRIBUTOS_ATUAL = "'Listas de Configurações'!IL2:IL245"
# Perícias que o Caminho já treina (uma linha por perícia, na ordem de M10:M32) e o recado da própria ficha
# sobre as escolhas da criação. Só leitura, e só para mostrar: quem decide continua sendo a planilha.
FIXAS = "'Listas de Configurações'!S19:S42"
RECADO = "'Ficha Principal'!C34"
FONTES = {"caminho": "'Listas de Configurações'!AT2:AT8",
          "trilha": "'Ficha Principal'!K78:K98",
          "atributos": "'Listas de Configurações'!IL2:IL31",
          "origem.marcante": "'Acervo pessoal'!CP2:CP160",
          "origem.menor_1": "'Acervo pessoal'!CQ2:CQ160",
          "origem.menor_2": "'Acervo pessoal'!CQ2:CQ160"}


def grupo(c):
    k = c["chave"]
    if c["parte"] != "entrada" or c["aba"] not in GRADES:
        return None
    if k in ("nome", "tecnica.nome", "grau") or k.startswith("pessoal.") and k[8:] in IDENTIDADE:
        return "identidade"
    if k in ("caminho", "trilha"):
        return "caminho"
    if k == "origem":
        return "origem"
    if k.startswith("origem.") and k in FONTES:
        return "capacidades"
    if k.startswith("atributo.") and k.endswith(".base"):
        return "atributos"
    if k.startswith(("tr.", "oficio.", "pericia.")) and k.endswith(".treino"):
        return "treinos"


def _aponta_para(cond, fonte):
    itens = cond.get("values", [])
    return bool(fonte and cond.get("type") == "ONE_OF_RANGE" and len(itens) == 1
                and str(itens[0].get("userEnteredValue", "")).removeprefix("=").replace("$", "") == fonte)


def _menu(cond, k, g, listas):
    itens = [v.get("userEnteredValue") for v in cond.get("values", [])]
    if cond.get("type") == "ONE_OF_LIST" and all(type(v) is str for v in itens):
        return itens
    fontes = [ORIGEM_ATUAL] if k == "origem" else [FONTES.get(k, FONTES.get(g))]
    if g == "atributos":
        fontes.append(ATRIBUTOS_ATUAL)
    return next((listas.get(f, []) for f in fontes if _aponta_para(cond, f)), [])


class Nova:
    def __init__(self, leitura, versao, grades, listas, fixas=frozenset(), recado=""):
        self.versao, self.recado = versao, recado
        self.abas = {a["titulo"]: a["gid"] for a in mapa()["abas"].values()}
        self.grupos, self.valores = {}, {}
        for c in mapa()["campos"]:
            g = grupo(c)
            if not g:
                continue
            k, a, cel = c["chave"], c["aba"], c["celula"]
            if k not in leitura.ficha:
                raise ErroProvedor("formato")
            nome = mapa()["abas"][a]["titulo"]
            y, x = posicao(cel)
            try:
                celula = grades[nome][y].get("values", [])[x]
            except IndexError:
                celula = {}
            bruto = celula.get("userEnteredValue", {})
            if set(bruto) - {"stringValue", "boolValue", "numberValue"}:
                raise cp.Recusa(f"{nome}!{cel} contém uma fórmula. Confira a cópia na planilha.")
            v = next(iter(bruto.values()), "")
            if type(v) is float and v.is_integer():
                v = int(v)
            self.valores[nome, cel] = v
            campo = {"chave": k, "aba": nome, "celula": cel, "tipo": c["tipo"], "valor": v,
                     "rotulo": IDENTIDADE[k[8:]] if k.startswith("pessoal.") else next(iter(c["provas"].values()))}
            cond = celula.get("dataValidation", {}).get("condition", {})
            if g == "treinos":
                if cond.get("type") != "BOOLEAN":
                    raise ErroProvedor("formato")
                if a == "principal" and cel in fixas:
                    campo["fixa"] = True
            elif g != "identidade" or k == "grau":
                campo["menu"] = _menu(cond, k, g, listas)
            self.grupos.setdefault(g, {})[k] = campo
        # Só os valores do passo. A versão do arquivo sobe sozinha quando a planilha recalcula, e as listas
        # também se refazem depois de um passo; nada disso é alguém mexendo na ficha.
        self.bases = {g: hashlib.sha256(json_bytes([[k, c["valor"]] for k, c in campos.items()])).hexdigest()[:32]
                      for g, campos in self.grupos.items()}

    def descrever(self, arquivo):
        return {"nova": self.grupos, "bases": self.bases, "recado_treinos": self.recado,
                "arquivo": f"https://docs.google.com/spreadsheets/d/{arquivo}/edit"}

    def planejar(self, passo, dados, confirmados):
        campos = self.grupos[passo]
        if type(dados) is not dict or set(dados) - campos.keys():
            raise cp.Recusa("Escolha apenas os campos deste passo.")
        plano, ocupados = cp.Plano(), []
        for k, v in dados.items():
            c = campos[k]
            if c["tipo"] == "caixa":
                valido = type(v) is bool
            elif c["tipo"] == "inteiro":
                valido = type(v) is int
            else:
                valido = type(v) is str and len(v) <= (4000 if k.startswith("pessoal.") else 100)
            if not valido:
                raise cp.Recusa(f"Confira o valor em {c['rotulo']}.")
            if v == c["valor"]:
                continue
            if "menu" in c and str(v) not in c["menu"]:
                raise cp.Recusa(f"Escolha um valor do menu de {c['rotulo']}.")
            if c["valor"] != "" and c["valor"] is not False and k not in confirmados:
                ocupados.append(k)
            plano.escritas.append(cp.Escrita(c["aba"], c["celula"], v))
        if passo == "caminho" and len(plano.escritas) > 1:
            raise cp.Recusa("Salve o Caminho primeiro. Depois escolha a Trilha na lista atualizada.")
        if ocupados:
            raise cp.JaPreenchido(ocupados)
        return plano


def _fixas(linhas):
    """Células de Treinado das perícias do Caminho. Outra edição da ficha, sem este título, não marca nenhuma."""
    coluna = [str(r[0]).strip() if r else "" for r in linhas]
    if not coluna or coluna[0] != "Perícia do Caminho":
        return frozenset()
    return frozenset(f"M{n}" for n, v in enumerate(coluna[1:], 10) if v.upper() in ("TRUE", "VERDADEIRO"))


def _recado(linhas):
    texto = str(linhas[0][0]).strip() if linhas and linhas[0] else ""
    return texto if 5 <= len(texto) <= 400 and not texto.startswith("#") else ""


async def ler(p, acesso, arquivo):
    leitura, versao = await p.ler_nova(acesso, arquivo)
    url = "https://sheets.googleapis.com/v4/spreadsheets/" + arquivo
    faixas = [(mapa()["abas"][a]["titulo"], f) for a, f in GRADES.items()]
    campos = "spreadsheetId,sheets(properties(title,sheetId),data(startRow,startColumn,rowData(values(userEnteredValue,dataValidation))))"
    query = urlencode([("fields", campos), *(("ranges", f"'{a}'!{f}") for a, f in faixas)])
    bruto = await p._json(url + "?" + query, acesso, limite=8*1024*1024)
    grades = {}
    ids = {mapa()["abas"][k]["titulo"]: mapa()["abas"][k]["gid"] for k in GRADES}
    for aba in bruto.get("sheets", []):
        props, dados = aba["properties"], aba.get("data", [])
        if (ids.get(props["title"]) != props["sheetId"] or len(dados) != 1
                or dados[0].get("startRow") or dados[0].get("startColumn")):
            raise ErroProvedor("formato")
        grades[props["title"]] = dados[0].get("rowData", [])
    fontes = list(dict.fromkeys(FONTES.values()))
    # Na edição anterior a Origem era uma lista literal e a lista dos atributos era
    # menor. Só consultar o intervalo fixo da nova edição se a validação da ficha apontar para ele.
    principal = grades.get(mapa()["abas"]["principal"]["titulo"], [])
    for campo in mapa()["campos"]:
        fonte = ORIGEM_ATUAL if campo["chave"] == "origem" else ATRIBUTOS_ATUAL if grupo(campo) == "atributos" else None
        if fonte is None or fonte in fontes:
            continue
        y, x = posicao(campo["celula"])
        linha = principal[y].get("values", []) if len(principal) > y else []
        cond = linha[x].get("dataValidation", {}).get("condition", {}) if len(linha) > x else {}
        if _aponta_para(cond, fonte):
            fontes.append(fonte)
    fontes += [FIXAS, RECADO]
    query = urlencode([("ranges", f) for f in fontes])
    obj = await p._json(url + "/values:batchGet?" + query, acesso)
    if (obj.get("spreadsheetId") != arquivo or bruto.get("spreadsheetId") != arquivo
            or set(grades) != set(ids) or len(obj.get("valueRanges", [])) != len(fontes)):
        raise ErroProvedor("formato")
    listas, extras = {}, {}
    for f, lista in zip(fontes, obj["valueRanges"]):
        if lista.get("range") != f or lista.get("majorDimension", "ROWS") != "ROWS":
            raise ErroProvedor("formato")
        if f in (FIXAS, RECADO):
            extras[f] = lista.get("values", [])
            continue
        listas[f] = list(dict.fromkeys(str(r[0]) for r in lista.get("values", [])
                                      if r and str(r[0]).strip() and not str(r[0]).startswith("#")))
    if versao != await p.versao_arquivo(acesso, arquivo):
        raise ErroProvedor("alterada")
    return Nova(leitura, versao, grades, listas, _fixas(extras[FIXAS]), _recado(extras[RECADO]))
