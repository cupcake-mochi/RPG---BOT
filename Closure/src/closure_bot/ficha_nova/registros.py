"""Missões, inventário e Configurações da ficha nova: o bot refaz a conta e aponta o que não bate.

Nada daqui reprova: bônus, regra de campanha e conteúdo próprio são decisão do mestre, e "Visto do mestre" é só uma
caixa que qualquer pessoa marca. Conta que não bate vira pendência.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from ..ficha_configuracao import PADRAO
from ..ficha_corretor import Problema, Resultado
from ..ficha_equipamento import conferir_uso
from .leitor import Leitura, SEM_ENERGIA, converter, origem_efetiva

REGRA = "registro"
TETO_DE_LINHAS = 8
MISSAO_XP = {"Curta": 50, "Padrão": 100, "Longa": 200, "Final de arco": 300, "Solo simples": 75, "Solo complexa": 150}
MISSAO_ADICIONAL = {"": Decimal(1), "1,25x": Decimal("1.25"), "1,50x": Decimal("1.5"), "2x": Decimal(2)}
MISSAO_DESCONTO = {"": "1", "3ª · 50%": "0.5", "4ª · 25%": "0.25", "5ª · 12,5%": "0.125", "6ª · 6,25%": "0.0625", "7ª ou mais": "0", "Falha · metade": "0.5",
                   "3ª · 50% · falha": "0.25", "4ª · 25% · falha": "0.125", "5ª · 12,5% · falha": "0.0625", "6ª · 6,25% · falha": "0.03125"}
CAIXAS = ("Vida máxima", "PE máximo", "Integridade máxima", "Defesa", "Proteção", "Iniciativa", "CD de feitiço", "Conjuração", "Corpo a corpo", "À distância",
          "Deslocamento", "Limite de carga", "Talentos grátis", "Feitiços fora dos espaços", "Invocações · teto de ativas", "Invocações · famílias da trilha")
# A ficha de 30/11/2026 aceita estas três, mas nenhuma conta dela usa (pente fino, item A6).
SEM_EFEITO = ("Talentos grátis", "Feitiços fora dos espaços", "Invocações · famílias da trilha")
FONTES = ("Pacto", "Origem", "Origem custom", "Item", "Técnica", "Decisão do mestre")
TREINOS_EXTRAS = {"Perícia extra": 23, "Ofício extra": 11, "Especialização extra": 34}
CADASTROS = (("cadastro", 25, "Cadastro"), ("forma_propria", 5, "Forma própria"), ("familia_propria", 10, "Família própria"), ("dano_proprio", 10, "Tipo de dano próprio"),
             ("aptidao_propria", 10, "Aptidão ou bênção própria"), ("talento_proprio", 10, "Talento próprio"), ("tipo_entidade", 10, "Tipo de entidade"),
             ("talento_entidade", 20, "Talento de entidade"), ("caminho_proprio", 0, "Caminho próprio"), ("trilha_propria", 0, "Trilha própria"))
DE_FABRICA = ("", 0, "Nenhuma", "Não", "Todas")


@lru_cache(maxsize=1)
def _livro() -> dict:
    return json.loads((Path(__file__).parents[1] / "recursos/b47-livro.json").read_text(encoding="utf-8"))


def _valor(ficha):
    def v(chave, padrao=""):
        return ficha[chave].valor if chave in ficha else padrao
    return v


def _num(x) -> Decimal:
    return Decimal(str(x))


def _pt(n) -> str:
    return f"{_num(n).normalize():f}".replace(".", ",")


def _inteiro(x):
    return x if isinstance(x, int) else int(x) if isinstance(x, str) and re.fullmatch(r"\d+", x) else None


class _Avisos:
    """Junta as linhas de um assunto e corta no teto, pra 500 missões não virarem 500 linhas."""
    def __init__(self, r, assunto):
        self.r, self.assunto, self.pendencias, self.notas = r, assunto, [], []

    def diz(self, campo, texto, *, nota=False):
        (self.notas if nota else self.pendencias).append(Problema(REGRA, campo, "", str(texto)[:300]))

    def fecha(self):
        for linhas, destino in ((self.pendencias, self.r.pendencias), (self.notas, self.r.notas)):
            destino += linhas[:TETO_DE_LINHAS]
            if len(linhas) > TETO_DE_LINHAS:
                destino.append(Problema(REGRA, self.assunto, "", f"e mais {len(linhas) - TETO_DE_LINHAS} linha(s)"))


# ---------- Missões e XP ----------
def xp_da_missao(tipo, adicional, desconto) -> int | None:
    """Conta da ficha. Abaixo de 25 vale 0 (decisão de 12/11/2026, fora do livro). None se a opção não existe."""
    if tipo not in MISSAO_XP or adicional not in MISSAO_ADICIONAL or desconto not in MISSAO_DESCONTO:
        return None
    pontos = int((MISSAO_XP[tipo] * MISSAO_ADICIONAL[adicional] * Decimal(MISSAO_DESCONTO[desconto])).quantize(Decimal("0.0001"), ROUND_HALF_UP))
    return pontos if pontos >= 25 else 0


def nivel_pelas_missoes(xps, inicial, piso, custos, marco) -> int:
    """Um nível por missão; do 20 só passa com o feito (marco = quantas missões já tinham saído; None sem feito)."""
    degraus, soma = [], 0
    for n in range(piso, 30):
        if not isinstance(custos.get(n), int):
            break
        soma += custos[n]
        degraus.append(soma)

    def por_xp(total):
        return piso + sum(d <= total for d in degraus)

    def corre(nivel, missoes, acum):
        for xp in missoes:
            acum += xp
            nivel = min(nivel + 1, por_xp(acum))
        return nivel

    partida = por_xp(inicial)
    livre = corre(partida, xps, inicial)
    if partida > 20:
        return livre
    if marco is None:
        return min(20, livre)
    marco = max(0, min(len(xps), marco))
    if corre(partida, xps[:marco], inicial) < 20:
        return livre
    acum = inicial + sum(xps[:marco])
    return corre(por_xp(acum), xps[marco:], acum)  # no feito, o XP guardado sai de uma vez


def conferir_missoes(leitura: Leitura, r) -> None:
    f = leitura.ficha
    v = _valor(f)
    fora = [k for k in (*leitura.invalidos, *leitura.erros_da_ficha) if k.startswith(("missoes.", "xp."))]
    if fora or any(b.startswith("missões ") or b == "xp" for b in leitura.recusados):
        r.nao_conferido.append("Missões: não refiz a soma, porque parte do caderno não foi lida")
        return
    avisos, xps = _Avisos(r, "Missões"), []
    reinicio = _inteiro(v("xp.reinicio.nivel"))
    corte = _inteiro(v("xp.reinicio.linha")) if reinicio is not None else 0
    if corte is None:
        r.nao_conferido.append("Missões: faltou a linha da última missão anterior ao reinício")
        return
    historico = 0
    for b in range(1, 21):
        for i in range(1, 26):
            nome, tipo, adicional, desconto, xp = (v(f"missoes.{b}.{i}.{k}") for k in ("nome", "tipo", "adicional", "desconto", "xp"))
            if not any((nome, tipo, adicional, desconto, xp != "")):
                continue
            # S3 guarda uma linha da aba, e há um cabeçalho entre os blocos de 25.
            if 8 + (b - 1) * 26 + i <= corte:
                historico += 1
                continue
            campo = f"Missão {(b - 1) * 25 + i:03}" + (f" ({nome[:40]})" if nome else "")
            if xp != "":
                xps.append(xp)
            if not tipo:
                avisos.diz(campo, f"tem {xp} de XP sem tipo de missão" if xp != "" else "sem tipo: não dá XP")
                continue
            if not nome:
                avisos.diz(campo, "sem nome")
            esperado = xp_da_missao(tipo, adicional, desconto)
            if esperado is None:
                avisos.diz(campo, f"opção que não existe no menu: {' · '.join(x for x in (tipo, adicional, desconto) if x)}")
            elif xp != esperado:
                avisos.diz(campo, f"está com {xp if xp != '' else 'XP vazio'}, a conta dá {esperado}")
    anterior, total = v("xp.anterior") or 0, v("xp.total")
    if reinicio is not None:
        anterior = 0
        resumo = "1 missão anterior" if historico == 1 else f"{historico} missões anteriores"
        avisos.diz("Reinício de nível", f"Começou no nível {reinicio}. Histórico até a linha {corte} com {resumo}. "
                   "Só as missões posteriores entram no XP atual.", nota=True)
    if total != anterior + sum(xps):
        if reinicio is not None:
            avisos.diz("XP total", f"está {total}, a soma das missões depois do reinício dá {sum(xps)}")
        else:
            avisos.diz("XP total", f"está {total}, a soma das missões com o XP anterior dá {anterior + sum(xps)}")
    elif xps or anterior:
        r.conferidos.append(f"XP {total}: {len(xps)} missão(ões) somada(s)" + (f" e {anterior} de antes" if anterior else ""))
    if anterior:
        avisos.diz("XP anterior", f"{anterior} de XP vieram de antes do caderno: confira na carteira", nota=True)
    feito, marco = v("xp.feito"), v("xp.feito.missao")
    if feito and marco == "":
        avisos.diz("Limiar", "o feito está marcado, mas a ficha não anotou em que missão foi")
    elif feito:
        avisos.diz("Limiar", f"feito marcado na missão {marco}: quem confirma é o mestre", nota=True)
    piso = reinicio if reinicio is not None else _inteiro(v("regra.nivel_inicial"))
    custos = {n: _inteiro(v(f"regra.xp.{n}")) for n in range(1, 30)}
    if piso is None or not 1 <= piso <= 30 or any(custos[n] is None or custos[n] <= 0 for n in range(piso, 30)):
        r.nao_conferido.append("Nível pelas missões: o nível inicial ou a tabela de XP da campanha está incompleta")
    else:
        nivel = nivel_pelas_missoes(xps, anterior, piso, custos, marco if feito and isinstance(marco, int) else None)
        if nivel != v("nivel"):
            avisos.diz("Nível", f"está {v('nivel')}, pelas missões dá {nivel}")
        elif xps:
            r.conferidos.append(f"Nível {nivel} pelas missões")
    if xps:
        r.nao_conferido.append("Missões: o desconto da semana depende do dia em que cada uma terminou; a ficha não guarda essa data")
    avisos.fecha()


# ---------- Inventário ----------
def volumes_proprios(v) -> dict[str, Decimal]:
    """Volume por unidade do que foi cadastrado nas Configurações (arma, escudo, uniforme, item, ferramenta)."""
    saida = {}
    for n in range(1, 26):
        nome = v(f"cadastro.{n}.nome")
        for i in range(1, 14):
            if nome and v(f"cadastro.{n}.rotulo.{i}") == "Volume" and re.fullmatch(r"\d+(?:[,.]\d+)?", v(f"cadastro.{n}.campo.{i}")):
                saida[nome] = _num(v(f"cadastro.{n}.campo.{i}").replace(",", "."))
    return saida


def conferir_inventario(leitura: Leitura, ref, r, bonus) -> None:
    f = leitura.ficha
    v = _valor(f)
    _uso(f, v, ref, r)
    ruins = [b for b in leitura.recusados if b in ("em_uso", "carga", "equipáveis", "equipáveis livres", "itens", "itens livres", "atributos")]
    fora = [k for k in (*leitura.invalidos, *leitura.erros_da_ficha) if k.startswith(("equipavel", "item", "carga", "em_uso", "atributo.forca"))]
    if ref.equipamento is None or ruins or fora:
        r.nao_conferido.append("Carga: não refiz a soma, porque parte do inventário não foi lida")
        return
    avisos, soma, sem_tabela, guardados = _Avisos(r, "Inventário"), Decimal(0), [], Counter()
    proprios = volumes_proprios(v)

    def quantidade(x, inteira):
        return Decimal(1) if x == "" else Decimal(max(0, math.floor(x))) if inteira else _num(x)

    for grupo, total, rotulo, catalogo in (("equipavel", 8, "Equipável", {n: e.volume for n, e in ref.equipamento.pecas.items()}),
                                           ("item", 12, "Item", ref.equipamento.itens)):
        for n in range(1, total + 1):
            nome, q, volume = (v(f"{grupo}.{n}.{k}") for k in ("nome", "quantidade", "volume"))
            campo = f"{rotulo} {n}" + (f" ({nome[:40]})" if nome else "")
            if not nome:
                if q not in ("", 0):
                    avisos.diz(campo, f"quantidade {_pt(q)} sem nome")
                continue
            q = quantidade(q, grupo == "equipavel")
            guardados[nome] += q
            unidade = catalogo.get(nome, proprios.get(nome))
            if unidade is None:
                sem_tabela.append(nome)
            elif volume == "" or _num(volume) != q * unidade:
                avisos.diz(campo, f"Volume {_pt(volume) if volume != '' else 'vazio'}, a conta dá {_pt(q * unidade)}")
            soma += _num(volume) if volume != "" else 0
    livres = [k for k, c in f.items() if k.startswith(("equipavel_livre.", "item_livre.")) and c.valor not in ("", 0)]
    for grupo, total, rotulo in (("equipavel_livre", 6, "Equipável livre"), ("item_livre", 20, "Item livre")):
        for n in range(1, total + 1):
            base = f"{grupo}.{n}."
            nome, q, volume = (v(base + k) for k in ("nome", "quantidade", "volume"))
            campo = f"{rotulo} {n}" + (f" ({nome[:40]})" if nome else "")
            if not nome:
                if any(k.startswith(base) for k in livres):
                    avisos.diz(campo, "preenchido sem nome")
                continue
            q = quantidade(q, grupo == "equipavel_livre")
            guardados[nome] += q
            if volume != "":
                avisos.diz(campo, f"Volume {_pt(volume)} escrito à mão: confirme com o mestre", nota=True)
            elif grupo == "equipavel_livre":
                avisos.diz(campo, "sem Volume")
                volume = 0
            else:
                volume = "0.1"  # item livre sem Volume pesa 0,1 na ficha
            soma += q * _num(volume)
    for k in ("principal", "secundaria"):
        nome = v("em_uso." + k)
        if nome not in ("", "—", "Soco") and not guardados[nome]:
            avisos.diz("Em uso", f"{nome} está na mão e não está guardado nos Equipáveis")
    vestindo = v("em_uso.vestindo")
    if vestindo not in ("", "—", "Sem uniforme"):
        peca = ref.equipamento.pecas.get(vestindo)
        if peca is None and vestindo not in proprios:
            sem_tabela.append(vestindo)
        soma += peca.volume if peca else proprios.get(vestindo, 0)
    if sem_tabela:
        r.nao_conferido.append("Carga: usei o Volume da própria ficha em " + ", ".join(dict.fromkeys(sem_tabela))[:200] + " (não está na minha tabela do livro)")
    m = re.fullmatch(r"(\d+(?:,\d+)?) de (-?\d+(?:,\d+)?)(?: · acima)?", str(v("carga")))
    if v("atributo.forca.total") == "":
        pass  # ficha ainda sem atributos: conferir_uso já avisou que falta a Força
    elif m is None:
        r.nao_conferido.append("Carga: a ficha não mostrou o total")
    else:
        _limite(v, r, bonus, avisos, soma, *(_num(x.replace(",", ".")) for x in m.groups()),
                origem=origem_efetiva(f).base)
    avisos.fecha()


def _limite(v, r, bonus, avisos, soma, total, limite, *, origem) -> None:
    capacidades = (v("origem.menor_1"), v("origem.menor_2"))
    base = 5 + _num(v("atributo.forca.total")) + _num(v("carga.ajuste_limite") or 0)
    porte = origem == SEM_ENERGIA and "Porte Incomum" in capacidades
    bolsa = origem == "Híbrido" and "Bolsa Orgânica" in capacidades
    maestria = _num(v("maestria") or 0) if bolsa or porte else 0
    esperado = bonus.aplicar("Limite de carga", base + maestria)
    if esperado is None:
        r.nao_conferido.append("Carga: duas trocas ligadas no Limite de carga")
    elif porte and limite != esperado and limite == bonus.aplicar("Limite de carga", base):
        avisos.diz("Carga", f"Porte Incomum soma a Maestria ({maestria}) no limite. Confira se já a incluiu em Ajuste de carga antes de somar.")
    elif limite != esperado:
        avisos.diz("Carga", f"limite {_pt(limite)}, a conta dá {_pt(esperado)}")
    if soma.quantize(Decimal("0.01")) != total:
        avisos.diz("Carga", f"total {_pt(total)}, a soma dá {_pt(soma)}")
    elif limite == esperado:
        r.conferidos.append(f"Carga {_pt(total)} de {_pt(limite)}")
    if total > limite:
        avisos.diz("Carga", "acima do dobro do limite: sem deslocamento" if total > 2 * limite else "acima do limite: metade do deslocamento e desvantagem em TR Físico")
    if v("carga.ajuste_limite"):
        texto = f"Confira a origem do ajuste de {_pt(v('carga.ajuste_limite'))} no limite."
        if porte and maestria and limite == esperado and limite != bonus.aplicar("Limite de carga", base):
            texto += " Porte Incomum já entrou no cálculo. Veja se o ajuste repete esse bônus e preserve os de outras fontes."
        avisos.diz("Carga", texto, nota=True)


def _uso(f, v, ref, r) -> None:
    """Força e patente pelo livro; treino é o que a ficha mostra."""
    uso = Resultado("pendente")
    conferir_uso(f, ref.equipamento, uso)
    r.pendencias += uso.problemas + uso.pendencias
    r.notas += uso.notas
    r.conferidos += uso.conferidos
    r.nao_conferido += [x for x in uso.nao_conferido if "ANALISE" not in x]
    for k, nome in (("principal", "Mão principal"), ("secundaria", "Mão secundária")):
        if str(v(f"em_uso.{k}.treino")).startswith("Sem treino"):
            r.notas.append(Problema(REGRA, nome, "", f"{v('em_uso.' + k)} · {v(f'em_uso.{k}.treino')}"))
    marcados = [k.partition(".")[2].replace("_", " ") for k, c in f.items() if k.startswith(("treino_arma.", "treino_grupo.")) and c.valor == 1]
    if marcados:
        r.notas.append(Problema(REGRA, "Treino em armas", "", f"marcado à mão: {', '.join(marcados)}"[:250] + ". Confirme de onde veio"))


# ---------- Configurações ----------
class Bonus:
    """Bônus ligados e completos. aplicar devolve None quando duas trocas brigam pela mesma caixa."""
    def __init__(self):
        self.somas, self.trocas = {}, {}
        self.reserva_identificada = Decimal(0)

    def __contains__(self, caixa):
        return caixa in self.somas or caixa in self.trocas

    def aplicar(self, caixa, base):
        trocas = self.trocas.get(caixa, [])
        if len(trocas) > 1:
            return None
        return _num(trocas[0]) if trocas else _num(base) + sum(map(_num, self.somas.get(caixa, [])))


def conferir_bonus(leitura: Leitura, r) -> Bonus:
    f, bonus = leitura.ficha, Bonus()
    v = _valor(f)
    if "bônus" in leitura.recusados:
        return bonus
    alvos = set(CAIXAS) | TREINOS_EXTRAS.keys() | {f"{t} · {n}" for t, k in (("Perícia", "pericias"), ("Ofício", "oficios"), ("TR", "trs")) for n in _livro()[k]}
    avisos, vistos = _Avisos(r, "Bônus"), set()
    ligados = [n for n in range(1, 31) if v(f"efeito.{n}.ligado") == 1]
    motivos = {n: (str(v(f"efeito.{n}.caixa")).lower(), " ".join(str(v(f"efeito.{n}.fonte")).lower().split()))
               for n in ligados}
    for n in ligados:
        caixa, como, valor, tipo, fonte = linha = tuple(v(f"efeito.{n}.{k}") for k in ("caixa", "como", "valor", "tipo_de_fonte", "fonte"))
        campo = f"Bônus {n:02}" + (f" ({caixa})" if caixa else "")
        faltam = [nome for nome, ok in (("caixa", caixa), ("operação", como in ("somar", "trocar por")), ("valor", valor != ""), ("tipo de fonte", tipo in FONTES),
                                        ("fonte ou motivo", fonte)) if not ok]
        if faltam:
            avisos.diz(campo, "ligado sem " + ", ".join(faltam) + ": a ficha não aplica")
            continue
        if caixa in TREINOS_EXTRAS:
            quantidade = _num(valor)
            if como != "somar" or quantidade <= 0 or quantidade != quantidade.to_integral_value():
                avisos.diz(campo, "Escolha somar e informe um inteiro positivo. A ficha não aplica essa linha.")
                continue
            if quantidade > TREINOS_EXTRAS[caixa]:
                avisos.diz(campo, f"O limite por linha é {TREINOS_EXTRAS[caixa]}.")
                continue
            if sum(m == motivos[n] for m in motivos.values()) > 1:
                avisos.diz(campo, "O motivo está repetido para o mesmo benefício. Revise as linhas ativas.")
                continue
            if caixa == "Especialização extra" and (_inteiro(v("nivel")) or 0) < 10:
                avisos.diz(campo, "Especialização extra exige nível 10 e treino.")
                continue
        (bonus.somas if como == "somar" else bonus.trocas).setdefault(caixa, []).append(valor)
        # B74 de Listas da Ficha Amaldiçoada desconta as somas antigas com
        # essa procedência quando a Reserva Profunda automática está ativa.
        if caixa == "PE máximo" and como == "somar" and "reserva profunda" in fonte.casefold():
            bonus.reserva_identificada += _num(valor)
        texto = f"{como} {_pt(valor)} · {tipo}: {fonte}. O mestre confirma"
        if caixa not in alvos:
            texto += "; essa caixa não é da lista que eu conheço"
        elif caixa in SEM_EFEITO and "talento_gratis.contagem" not in f:
            texto += "; a conta da ficha pode não usar essa caixa"
        elif caixa == "Invocações · famílias da trilha":
            texto += ". Este bônus ajusta o limite de famílias abertas entre 0 e 9."
        if linha in vistos:
            texto += "; linha igual a outra ligada, pode estar contando duas vezes"
        vistos.add(linha)
        avisos.diz(campo, texto)
    for caixa, trocas in bonus.trocas.items():
        if len(trocas) > 1:
            avisos.diz(f"Bônus ({caixa})", "duas trocas ligadas na mesma caixa: a ficha não aplica nenhuma")
    avisos.fecha()
    if ligados:
        r.conferidos.append(f"{len(ligados)} bônus ligado(s) lido(s)")
    return bonus


def _igual(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, abs_tol=5e-4)  # 33,33% na tela é 1/3 no livro
    return a == b


def conferir_regras(leitura: Leitura, regras, r) -> bool:
    """Compara com a campanha cadastrada no bot (sem cadastro, o livro). Devolve se a vida é rolada."""
    f = leitura.ficha
    v = _valor(f)
    avisos, mudou = _Avisos(r, "Regras de campanha"), False

    def mostra(chave, x):
        return f"{_pt(round(x * 100, 2))}%" if chave.startswith("morrendo_") and isinstance(x, float) else x if isinstance(x, str) else _pt(x)

    for chave, padrao in {**PADRAO, **{f"xp.{n}": x for n, x in _livro()["xp"].items()}}.items():
        base = f"regra.{chave}"
        if not {base, base + ".livro", base + ".campanha"} <= f.keys():
            mudou = True
            continue
        rotulo = "Regra · " + (f"XP do nível {chave[3:]}" if chave.startswith("xp.") else chave.replace("_", " "))
        certo = "Sim" if chave == "vida_rolada" and regras.vida_por_nivel == "rolada" else regras.valores.get(chave, padrao)
        em_uso = v(base + ".campanha") if v(base + ".campanha") != "" else padrao
        if not _igual(v(base + ".livro"), padrao):
            mudou = True
            avisos.diz(rotulo, f"a coluna do livro foi mexida: está {mostra(chave, v(base + '.livro')) or 'vazia'}, era {mostra(chave, padrao) or 'vazia'}")
        # O valor em uso é texto mesmo para as colunas de número e porcentagem.
        # Uma substituição na fórmula dessa coluna não muda a escolha da mesa.
        tipo = "porcento" if isinstance(padrao, float) else "numero" if isinstance(padrao, int) else "texto"
        try:
            exibido = converter(str(v(base)), tipo)
        except ValueError:
            exibido = None
        if "Revisar" in str(v(base)) or v(base + ".motivo") in ("Revisar limites", "Confira o total"):
            mudou = True
            avisos.diz(rotulo, "a própria ficha pede revisão desse valor")
        elif not _igual(exibido, em_uso):
            mudou = True
            termo = "custo" if chave.startswith("xp.") else "valor"
            avisos.diz(rotulo, f"confira o {termo} em uso ({v(base) if v(base) != '' else 'vazio'}) e o valor escolhido ({mostra(chave, em_uso)})")
        if not _igual(em_uso, certo):
            mudou = True
            motivo = v(base + ".motivo")
            avisos.diz(rotulo, f"a ficha usa {mostra(chave, em_uso) or 'vazio'}, a referência é {mostra(chave, certo) or 'vazio'}" + (f" (motivo: {motivo[:80]})" if motivo else ""))
    avisos.fecha()
    if not mudou and not any(b in leitura.recusados for b in ("regras de campanha", "XP por nível", "famílias de invocações", "limites de famílias da técnica")):
        r.conferidos.append(f"Regras da campanha iguais às de referência ({regras.nome})")
    return v("regra.vida_rolada.campanha") == "Sim" or regras.vida_por_nivel == "rolada"


def conferir_cadastros(leitura: Leitura, r) -> set[tuple[str, str]]:
    """Devolve as opções de identidade com seu tipo. O visto cabe ao mestre."""
    f = leitura.ficha
    v = _valor(f)
    avisos, nomes = _Avisos(r, "Conteúdo próprio"), set()
    prefixos = tuple(prefixo + "." for prefixo, _, _ in CADASTROS)
    preenchidos = [k for k, c in f.items() if c.parte == "entrada" and c.valor not in DE_FABRICA and k.startswith(prefixos)]
    for prefixo, total, titulo in CADASTROS:
        for base, numero in ([(f"{prefixo}.{n}", f" {n:02}") for n in range(1, total + 1)] if total else [(prefixo, "")]):
            if base + ".nome" not in f:
                continue
            nome, situacao = v(base + ".nome"), v(base + ".situacao")
            campo = titulo + numero + (f" · {v(base + '.tipo')}" if prefixo == "cadastro" and v(base + ".tipo") else "") + (f" ({nome[:40]})" if nome else "")
            if not nome:
                if any(k.startswith(base + ".") for k in preenchidos):
                    avisos.diz(campo, "preenchido sem nome")
                continue
            if prefixo in ("caminho_proprio", "trilha_propria"):
                nomes.add((prefixo.partition("_")[0], nome))
            elif prefixo == "cadastro" and v(base + ".tipo") == "Origem":
                nomes.add(("origem", nome))
            tem_visto = base + ".visto" in f
            if not tem_visto:
                texto = "conteúdo próprio: o mestre confirma"
            elif v(base + ".visto"):
                texto = "com a caixa do visto marcada; quem aprova é o mestre, no chat"
            else:
                texto = "sem visto do mestre"
            avisos.diz(campo, texto + (f". A ficha diz: {situacao}" if situacao else ""), nota=not situacao and (not tem_visto or v(base + ".visto") == 1))
    avisos.fecha()
    return nomes
