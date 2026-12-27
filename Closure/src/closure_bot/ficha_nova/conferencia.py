"""Conferência da ficha nova sobre o que o leitor provou. Parcial de propósito: nunca devolve "aprovada".

Feitiços, invocações e o resto da Ficha Amaldiçoada são lidos, mas a conta deles é a da própria ficha: o bot repassa o
aviso, não refaz. Missões, inventário e Configurações ficam em registros.py. Conta que não bate vira pendência: o bot
refaz com os bônus ligados, mas quem diz se o bônus vale é o mestre.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from decimal import Decimal

from ..ficha_corretor import (ANCORA, DEFESA_ZERO, LIVRO, ROTULO, Problema, Referencias, RegrasDaCampanha, Resultado, classificar_aviso,
                              conferir_contas, conferir_nomes)
from ..ficha_testes import ATRIBUTOS, atributo
from .leitor import CORPORAL, Leitura, origem_efetiva
from .registros import Bonus, _valor, conferir_bonus, conferir_cadastros, conferir_inventario, conferir_missoes, conferir_regras

FALTA_LER = ("Ienes e salário: ainda não confiro na ficha nova",
             "Conteúdo próprio e textos criados com o mestre: leio, mas só o mestre aprova")
TR_LIVRES = 2
CAIXA_DO_BONUS = {"vida_max": "Vida máxima", "energia_max": "PE máximo", "integridade_max": "Integridade máxima", "protecao": "Proteção", "defesa": "Defesa"}


def conferir_nova(leitura: Leitura, ref: Referencias, regras: RegrasDaCampanha = LIVRO) -> Resultado:
    f = leitura.ficha
    r = Resultado("pendente")

    def v(chave):
        return f[chave].valor if chave in f else None

    for bloco, motivo in leitura.recusados.items():
        r.nao_conferido.append(f"{bloco}: não li nada desse bloco, porque a ficha está fora do lugar ({motivo})")
    for chave, onde in leitura.erros_da_ficha.items():
        r.nao_conferido.append(f"{chave}: a própria ficha está com erro de conta ({onde}); não é culpa do preenchimento")
    for chave, onde in leitura.invalidos.items():
        r.pendencias.append(Problema("formato", chave, "valor do tipo certo", onde))

    proprios = conferir_cadastros(leitura, r)
    for p in conferir_nomes(f, ref, r.conferidos):
        if p.regra == "nome" and (p.campo, p.encontrado) in proprios:
            r.pendencias.append(Problema("registro", p.campo, "", f"{p.encontrado} é cadastro próprio: só vale com o ok do mestre"))
        else:
            r.problemas.append(p)
    # Sem a lista de Trilhas do Caminho escolhido, o verificador comum não
    # consegue testar a combinação. Não a anuncie como conferida.
    if v("caminho") not in ref.caminhos and v("trilha"):
        r.conferidos[:] = [item for item in r.conferidos if item != f"Trilha {v('trilha')}"]
        if ("caminho", v("caminho")) in proprios:
            r.pendencias.append(Problema("registro", "trilha", "",
                                        "O mestre precisa confirmar a Trilha escolhida para este Caminho próprio."))
    bonus = conferir_bonus(leitura, r)
    rolada = conferir_regras(leitura, regras, r)
    nivel = v("nivel")
    if "nivel" in f and isinstance(nivel, int) and 1 <= nivel <= 30:
        _contas(leitura, ref, replace(regras, vida_por_nivel="rolada") if rolada else regras, r, bonus)
        _treinos(f, ref, r, nivel, bonus)
        _marcos(f, r, nivel)
    else:
        r.nao_conferido.append("contas: nível vazio ou fora de 1 a 30")
    conferir_missoes(leitura, r)
    conferir_inventario(leitura, ref, r, bonus)
    for chave in ("aviso.pontos_disponiveis", "aviso.escolhas_de_pericia"):
        if v(chave) and (tipo := classificar_aviso(chave, v(chave))):
            if chave == "aviso.escolhas_de_pericia" and tipo == "nota" and str(v(chave)).startswith(
                ("Revise o bônus", "Especialização extra", "Marque ", "Este Caminho", "Falta ", "Há mais marcos",
                 "Sem Energia impede Sentir Energia")
            ):
                tipo = "pendente"
            destino = {"erro": r.problemas, "pendente": r.pendencias, "nota": r.notas}[tipo]
            destino.append(Problema("aviso", chave, "", str(v(chave))))
    for chave, campo in f.items():
        if re.search(r"\.ajuste$|^(?:aumento|reducao)\.", chave) and campo.valor not in ("", 0):
            r.notas.append(Problema("buff", chave, "", str(campo.valor)))
    _avisos_da_ficha(f, r)
    _escolhas_extras(f, r)
    _extras_da_campanha(f, r)
    r.nao_conferido += FALTA_LER
    if r.problemas:
        r.veredito = "reprovada"
    return r


def _escolhas_extras(f, r):
    """Valida o destino de cada seletor sem somar escolhas ao total calculado."""
    def nome(chave):
        campo = f.get(chave)
        return " ".join(str(campo.valor).split()).casefold() if campo else ""

    chaves = [f"aptidao.{i}.nome" for i in range(1, 13)]
    if not all(k in f for k in chaves):
        return  # os blocos recusados já constam no resultado
    efetivas = {}
    for i, k in enumerate(chaves, 1):
        if not (carta := nome(k)):
            continue
        if carta in efetivas:
            r.pendencias.append(Problema("registro", f"Aptidão {i:02}", "",
                                        f"{str(f[k].valor)[:60]} também aparece na carta {efetivas[carta]:02}."))
        efetivas.setdefault(carta, i)
    # A ficha atual compõe a lista efetiva com os marcos, a semente e os
    # seletores extras. O nome pode mudar de posição quando uma vaga se abre.
    nivel = f.get("nivel")
    if nivel and isinstance(nivel.valor, int) and 1 <= nivel.valor <= 30 and "talento_gratis.contagem" in f:
        for nv in range(6, nivel.valor + 1, 4):
            base = f"marco_nivel.{nv}."
            if nome(base + "escolha") != "refino":
                continue
            escolhido = nome(base + "detalhe")
            if escolhido and escolhido not in efetivas:
                rotulo = str(f[base + "detalhe"].valor)[:60]
                r.pendencias.append(Problema("registro", f"Refino do nível {nv}", "",
                                            f"{rotulo} não apareceu na Ficha Amaldiçoada. Confira a rota e os requisitos."))
    escolhas = {}
    for n in range(1, 13):
        extra = nome(f"selecao_aptidao.{n}.extra")
        if not extra:
            continue
        if extra in escolhas:
            r.pendencias.append(Problema("registro", f"Escolha extra {n:02}", "",
                                        f"A mesma aptidão já foi selecionada na carta {escolhas[extra]:02}."))
        elif extra not in efetivas:
            r.pendencias.append(Problema("registro", f"Escolha extra {n:02}", "",
                                        "A seleção não apareceu entre as aptidões da técnica. Confira a rota e a lista permitida."))
        escolhas.setdefault(extra, n)


def _extras_da_campanha(f, r):
    """As concessões de campanha não consomem vagas normais de talento ou ação."""
    registros = {}
    for k, valor in f.items():
        if not k.startswith("campanha.extra."):
            continue
        _, _, n, campo = k.split(".", 3)
        registros.setdefault(int(n), {})[campo] = valor.valor
    registrados = 0
    for n, dados in registros.items():
        registrado = dados.get("invocacao")
        faltam = [rotulo for k, rotulo in (("tipo", "concessão"), ("nome", "nome"), ("origem", "origem ou autorização"),
                                          ("efeito", "efeito")) if not dados.get(k)]
        nome = f.get(f"invocacao.{registrado}.nome")
        if not nome or not nome.valor:
            faltam.append("invocação preenchida")
        if faltam:
            r.pendencias.append(Problema("registro", f"Extra de campanha {n:02}", "",
                                        "Confira " + ", ".join(faltam)))
        else:
            registrados += 1
    if registrados:
        quantidade = "1 concessão de campanha registrada" if registrados == 1 else f"{registrados} concessões de campanha registradas"
        r.nao_conferido.append(f"{quantidade} fora da progressão. O mestre valida a autorização.")


def _contas(leitura, ref, regras, r, bonus) -> None:
    f = leitura.ficha
    precisa = [f"atributo.{a}.{p}" for a in ATRIBUTOS for p in ("base", "corpo")] + [
        "em_uso.principal", "em_uso.secundaria", "em_uso.vestindo", "vida_max", "energia_max", "integridade_max", "defesa", "protecao"]
    faltam = [k for k in precisa if k not in f]
    if faltam:
        r.nao_conferido.append("vida, PE, Integridade e Defesa: faltou ler " + ", ".join(faltam[:3]))
        return
    if any(f[f"atributo.{a}.base"].valor == "" for a in ATRIBUTOS):
        r.nao_conferido.append("vida, PE, Integridade e Defesa: faltam atributos por distribuir")
        return
    if any(f.get(f"{g}.{k}") and f[f"{g}.{k}"].valor not in ("", 0) for g in ("aumento", "reducao") for k in ("defesa", "protecao")) or any(
            f.get(f"atributo.{a}.ajuste") and f[f"atributo.{a}.ajuste"].valor not in ("", 0) for a in ATRIBUTOS):
        r.nao_conferido.append("vida, PE, Integridade e Defesa: há ajuste escrito à mão; confira com o mestre")
        return
    certos = []
    # O corretor comum usa apenas o nome das capacidades antigas. Na ficha nova a
    # base também precisa bater e a ordem dos bônus importa (p.ex. Corpo Quebradiço).
    normal = f.copy()
    for k in ("origem.marcante", "origem.menor_1", "origem.menor_2"):
        normal.pop(k, None)
    contas, pulou = conferir_contas(normal, ref, regras, certos, r.pendencias)
    r.nao_conferido += pulou
    erros = {p.campo: p for p in contas}
    r.conferidos += _com_bonus(f, erros, certos, bonus, r, ref.marcos, ref.magia)
    for p in erros.values():
        r.pendencias.append(Problema(p.regra, p.campo, p.esperado + " pela conta do livro com os bônus ligados", p.encontrado, p.ancora))


def _casco(f):
    """Listas da Ficha Amaldiçoada!AK23. A mesma bênção soma uma única vez."""
    v = _valor(f)
    return (origem_efetiva(f).sem_energia and (v("refino.valor") or 0) >= 7
            and (v("atributo.constituicao.total") or 0) >= 4
            and any(v(f"aptidao.{n}.nome") == "Casco" for n in range(1, 13)))


def _com_bonus(f, erros, certos, bonus, r, marcos, magia=None) -> list[str]:
    """Refaz com o bônus as caixas que têm um. O bônus de Proteção também anda a Defesa, que soma a Proteção."""
    v = _valor(f)
    origem = origem_efetiva(f).base
    nivel = v("nivel")
    essencia = v("atributo.essencia.base") + (v("atributo.essencia.corpo") or 0)
    menores = (v("origem.menor_1"), v("origem.menor_2"))
    marcante = v("origem.marcante") if origem == CORPORAL else ""
    nucleo = origem == "Corpo Amaldiçoado" and "Núcleo Dependente" in menores
    extras = {}
    if nucleo:
        extras["energia_max"] = essencia + sum(n <= nivel for n in marcos) * (essencia // 2)
    elif origem == CORPORAL and "Reserva Excedente" in menores:
        extras["energia_max"] = 2 * essencia
    # A edição com saldo de talentos aplica Reserva Profunda (CE 3, nível
    # 13) uma única vez. Uma vaga grátis só é válida se o total couber.
    saldo = re.match(r"TALENTOS GRÁTIS · (\d+) de (\d+) usados\b", str(v("talento_gratis.contagem")))
    if saldo and magia and nivel >= 13:
        def reserva(grupo, total):
            return any(str(v(f"{grupo}.{i}.nome")).strip().casefold() == "reserva profunda"
                       for i in range(1, total + 1))
        if reserva("talento", 5) or (int(saldo[1]) <= int(saldo[2]) and reserva("talento_gratis", 9)):
            acrescimo = 3 * magia.classe_maxima(nivel) - bonus.reserva_identificada
            extras["energia_max"] = extras.get("energia_max", 0) + acrescimo
    if _casco(f):
        extras["vida_max"] = nivel // 2
    da_protecao = 0
    for chave, caixa in CAIXA_DO_BONUS.items():
        zero = (chave == "defesa" and marcante in DEFESA_ZERO) or (chave == "integridade_max" and nucleo)
        metade = chave == "vida_max" and marcante == "Corpo Quebradiço"
        if not (zero or metade or chave in extras or caixa in bonus or chave == "defesa" and da_protecao != 0):
            continue
        rotulo = ROTULO.get(chave, chave)
        feito = [c for c in certos if re.fullmatch(re.escape(rotulo) + r" -?\d+", c)]
        base = feito[0].rpartition(" ")[2] if feito else erros[chave].esperado if chave in erros else ""
        certos = [c for c in certos if c not in feito]
        erros.pop(chave, None)
        if zero:
            com = Decimal(0)
        elif chave == "defesa" and da_protecao is None:
            r.nao_conferido.append("Defesa depende da Proteção, que ficou sem conferência")
            continue
        elif not re.fullmatch(r"-?\d+", base):
            r.nao_conferido.append(f"{rotulo}: faltou a conta de base para conferir os bônus")
            continue
        else:
            com = bonus.aplicar(caixa, int(base) + (da_protecao if chave == "defesa" else extras.get(chave, 0)))
        if com is None:
            if chave == "protecao":
                da_protecao = None
            r.nao_conferido.append(f"{rotulo}: duas trocas ligadas na mesma caixa")
            continue
        if chave == "protecao":
            da_protecao = com - int(base)
        if metade and not bonus.trocas.get(caixa):
            com = max(Decimal(1), com // 2)
        if f[chave].valor == com:
            motivo = "pela Origem" if zero or metade else "com bônus"
            certos.append(f"{rotulo} {f[chave].valor} ({motivo})")
        else:
            erros[chave] = Problema("conta", chave, f"{com.normalize():f}", str(f[chave].valor) or "vazio", ANCORA.get(chave, ""))
    return certos


def _slug(texto) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")


def _especializacoes_ativas(f, nivel, bonus):
    """Q78 e Q86 da Principal. No excesso, todas as linhas voltam ao bônus de treino."""
    if nivel < 10:
        return False

    def v(chave):
        return f[chave].valor if chave in f else None

    corpo = sum(1 for chave, campo in f.items() if chave.startswith("marco_nivel.")
                and chave.endswith(".escolha") and campo.valor == "Corpo"
                and int(chave.split(".")[1]) <= nivel)
    antiga = (origem_efetiva(f).base == "Encarnado"
              and v("origem.marcante") == "Duas Vidas"
              and "Especialidade Antiga" in (v("origem.menor_1"), v("origem.menor_2")))
    usadas = sum(1 for chave, campo in f.items()
                 if chave.startswith(("pericia.", "oficio.")) and chave.endswith(".especialista") and campo.valor)
    return usadas <= corpo + int(antiga) + bonus.aplicar("Especialização extra", 0)


def _treinos(f, ref, r, nivel, bonus) -> None:
    do_bonus = {f"{_slug(tipo)}.{_slug(nome)}": caixa for caixa in {*bonus.somas, *bonus.trocas} for tipo, _, nome in [caixa.partition(" · ")] if nome}
    maestria = ref.magia.maestria[nivel] if ref.magia else None
    if maestria is None or "maestria" not in f:
        r.nao_conferido.append("perícias, ofícios e TR: faltou a Maestria")
        return
    if f["maestria"].valor != maestria:
        r.pendencias.append(Problema("testes", "maestria", str(maestria), str(f["maestria"].valor), "geral--pericias"))
    tr = 0
    divergentes = []
    ativas = _especializacoes_ativas(f, nivel, bonus)
    for base in sorted({k.rpartition(".")[0] for k in f if re.fullmatch(r"(?:pericia|oficio|tr)\.[a-z_]+\.bonus", k)}):
        pecas = {p: f[f"{base}.{p}"].valor for p in ("treino", "especialista", "atributo", "ajuste", "bonus") if f"{base}.{p}" in f}
        if not {"treino", "atributo", "bonus"} <= pecas.keys():
            r.nao_conferido.append(f"{base}: faltou célula")
            continue
        if base.startswith("tr."):
            tr += pecas["treino"]
        if pecas.get("especialista") and not pecas["treino"]:
            r.problemas.append(Problema("testes", base + ".especialista", "treino antes da especialização", "especialista sem treino", "geral--pericias"))
        if pecas.get("especialista") and nivel < 10:
            r.problemas.append(Problema("testes", base + ".especialista", "especialização a partir do nível 10", f"nível {nivel}", "progressao--prog-marcos"))
        total = f.get(f"atributo.{atributo(pecas['atributo'])}.total")
        if total is None or total.valor == "" or pecas["bonus"] == "":
            continue
        esperado = total.valor + (pecas.get("ajuste") or 0)
        if base == "tr.vigor" and _casco(f):
            esperado += 1
        if pecas["treino"]:
            esperado += maestria + (maestria // 2 if ativas and pecas.get("especialista") else 0)
        if base in do_bonus:
            esperado = bonus.aplicar(do_bonus[base], esperado)
            if esperado is None:
                continue
        if pecas["bonus"] != esperado:
            divergentes.append(f"{base}: a ficha mostra {pecas['bonus']}, a conta dá {esperado}")
    if divergentes:
        # A oficial de 30/11 soma a Maestria só na 1ª linha de cada bloco (pente fino): não é erro de quem preencheu.
        r.nao_conferido.append("perícias, ofícios e TR com total diferente (confira a Maestria nas cópias antigas): "
                               + "; ".join(divergentes))
    if tr > TR_LIVRES:
        r.problemas.append(Problema("testes", "tr", f"{TR_LIVRES} treinos de TR", str(tr), "geral--pericias"))


def _marcos(f, r, nivel) -> None:
    for chave, campo in f.items():
        m = re.fullmatch(r"marco_nivel\.(\d+)\.escolha", chave)
        if not m:
            continue
        n = int(m[1])
        if campo.valor and n > nivel:
            r.problemas.append(Problema("marco", chave, f"nível {n} ou mais", f"nível {nivel}", "progressao--prog-marcos"))
        elif not campo.valor and n <= nivel:
            r.pendencias.append(Problema("marco", chave, f"escolher o marco do nível {n}", "vazio", "progressao--prog-marcos"))
        elif campo.valor and campo.valor not in ("Refino", "Corpo", "Leque"):
            r.problemas.append(Problema("marco", chave, "Refino, Corpo ou Leque", str(campo.valor), "progressao--prog-marcos"))
        elif campo.valor == "Corpo" and not f.get(f"marco_nivel.{n}.detalhe", campo).valor:
            r.pendencias.append(Problema("marco", f"marco_nivel.{n}.detalhe", "escolher o atributo do marco de Corpo", "vazio", "progressao--prog-marcos"))


# ---------- o que a própria ficha calculou (Ficha Amaldiçoada e Fichas de Invocações) ----------
LIMPO = "Dentro das regras que a ficha confere"
# O orçamento da oficial de 30/11 erra em dois casos conhecidos (Múltiplas Invocações e Coexistência): nada daqui reprova.
CARTAS = re.compile(r"(?:bas|esp|ext)\.\d+")
TITULOS = {"feitico": "Feitiço", "liberacao": "Liberação Máxima", "talento": "Talento", "aptidao": "Aptidão", "invocacao": "Invocação",
           "talento_gratis": "Talento grátis", "refino": "Refino",
           "familia": "Famílias", "orcamento": "Espaços livres", "classe0": "Classe 0", "pacto": "Pactos", "tecnica": "Regra própria",
           "tecnica_maxima": "Técnica Máxima", "dominio": "Domínio"}
PARTES = {"bas": "Básica", "esp": "Especial", "ext": "Escolha da trilha", "lib": "Liberação Máxima", "tm": "Técnica Máxima", "dom": "Domínio",
          "treinadas": "perícias treinadas", "pontos": "pontos de atributo", "volume": "Volume", "especiais": "Especiais", "familias": "Famílias",
          "talentos": "Talentos", "trilha": "Trilha", "aviso_aquisicao": "aquisição", "aviso_nivel": "nível de obtenção", "aviso_talisma": "talismã"}


def _titulo(chave, v) -> str:
    grupo, *resto = chave.split(".")
    if not resto or not resto[0].isdigit():
        return TITULOS[grupo]
    rotulo = "Classe 0 · carta" if grupo == "classe0" else TITULOS[grupo]
    texto, nome = f"{rotulo} {int(resto[0]):02}", v(f"{grupo}.{resto[0]}.nome")
    if nome and grupo not in ("talento", "talento_gratis", "aptidao"):
        texto += f" ({str(nome)[:40]})"
    if len(resto) > 1 and resto[1] in PARTES:
        texto += " · " + PARTES[resto[1]] + (f" {resto[2]}" if len(resto) > 2 and resto[2].isdigit() else "")
    return texto


def _avisos_da_ficha(f, r) -> None:
    def v(chave):
        return f[chave].valor if chave in f else ""

    def diz(chave, texto, forte):
        (r.pendencias if forte else r.notas).append(Problema("aviso_da_ficha", _titulo(chave, v), "", str(texto)[:300]))

    contagem = {}
    for grupo, nome, total in (("feitico", "feitiço(s)", 36), ("liberacao", "Liberação Máxima", 3)):
        com_nome = [n for n in range(1, total + 1) if v(f"{grupo}.{n}.nome")]
        contagem[nome] = len(com_nome)
        for n in range(1, total + 1):
            base, situacao = f"{grupo}.{n}", v(f"{grupo}.{n}.situacao")
            if not v(base + ".nome"):
                if situacao:  # "Dê um nome": tem peça escrita num cartão sem nome
                    diz(base + ".nome", situacao, True)
                elif v(base + ".ampliacoes"):
                    diz(base + ".nome", "Há uma ampliação escrita, mas falta o nome do feitiço.", True)
                continue
            if f"{base}.avisos" not in f:
                r.nao_conferido.append(f"{base}: não consegui ler o aviso da ficha")
            elif v(base + ".avisos") != LIMPO:
                diz(base, v(base + ".avisos") or "sem aviso calculado: abra a ficha e espere recalcular", "⚠" in str(v(base + ".avisos")) or not v(base + ".avisos"))
            elif "⚠" in str(situacao):
                diz(base, f"{situacao} · o resumo e os detalhes divergem. Aguarde o recálculo e confira novamente.", True)
            elif grupo == "feitico":
                classe, teto = v(base + ".classe"), v("orcamento.maior_classe")
                if isinstance(classe, int) and isinstance(teto, int) and not 1 <= classe <= teto:
                    diz(base, f"Classe {classe}. A ficha mostra o limite de Classe {teto}. Confira com o mestre.", True)
    for n in range(1, 8):
        base = f"classe0.{n}"
        if base + ".nome" in f and not v(base + ".nome") and v(base + ".descricao"):
            diz(base, "Há uma descrição escrita, mas falta o nome do feitiço.", True)
    saldo = str(v("refino.cartas"))
    if re.search(r"Sem espaço|Revise extras|Repetição|Falta semente|Faltam \d+|⚠", saldo):
        diz("refino", saldo, True)
    if "⚠" in str(v("talento_gratis.contagem")):
        diz("talento_gratis", v("talento_gratis.contagem"), True)
    for chave in ("familia.contagem", "orcamento.livres", "classe0.contagem", "pacto.vagas", "tecnica.regra_propria.espacos"):
        texto = str(v(chave))
        if "⚠" in texto or "Revisar" in texto or "excedido" in texto or "exigem" in texto:
            diz(chave, texto, True)
    if v("tecnica_maxima.nome") and "⚠" in str(v("tecnica_maxima.montagem")):
        diz("tecnica_maxima", v("tecnica_maxima.montagem"), True)
    if v("dominio.degrau") and "⚠" in str(v("dominio.requisito")):
        diz("dominio", v("dominio.requisito"), True)
    por_invocacao = {}
    for chave, campo in f.items():
        if chave.startswith("invocacao."):
            _, numero, resto = chave.split(".", 2)
            por_invocacao.setdefault(numero, {})[resto] = campo.valor
            continue
        if re.fullmatch(r"talento(?:_gratis)?\.\d+\.custo", chave) and campo.valor == "Revisar":
            diz(chave[:-6], f"“{v(chave[:-6] + '.nome')}” não está na lista de talentos", True)
        elif re.fullmatch(r"talento_gratis\.\d+\.mecanica", chave) and str(campo.valor).startswith("Revise o talento") and v(chave[:-9]+".custo") != "Revisar":
            diz(chave[:-9], campo.valor, True)
        elif re.fullmatch(r"aptidao\.\d+\.requisito", chave) and v(chave[:-10] + ".nome") and str(campo.valor).startswith(("⚠", "Confira o cadastro")):
            diz(chave[:-10], f"{v(chave[:-10] + '.nome')}: {campo.valor}", True)
    invocacoes = 0
    for n in range(1, 17):
        base = f"invocacao.{n}."
        if base + "nome" not in f:
            continue
        dados = por_invocacao[str(n)]
        if not v(base + "nome"):
            escrita = v(base + "tipo") or v(base + "aquisicao") or any(
                valor and (k.endswith(".nome") or re.fullmatch(r"talento\.(?:trilha\.)?\d+", k))
                for k, valor in dados.items())
            if escrita:
                diz(base + "nome", "invocação preenchida sem nome", True)
            continue
        invocacoes += 1
        for chave in ("aviso_aquisicao", "aviso_nivel", "aviso_talisma", "familias.contagem", "talentos.contagem"):
            texto = str(v(base + chave))
            if "⚠" in texto or "fora da" in texto or "★" in texto:
                diz(base + chave, texto, "⚠" in texto)
        for resto, valor in dados.items():
            chave = base + resto
            if resto.endswith(".limite") and CARTAS.fullmatch(resto[:-7]):
                partes = str(valor).split(" · ", 2)
                nome = v(chave[:-7] + ".nome")
                if "⚠" in str(valor) or (nome and len(partes) > 2):
                    aviso = partes[2] if len(partes) > 2 and "⚠" not in "".join(partes[:2]) else str(valor)
                    diz(chave[:-7], f"{nome}: {aviso}" if nome else aviso, "⚠" in aviso)
            elif resto.endswith(".situacao") and "⚠" in str(valor):
                diz(chave[:-9], valor, True)
        for chave in ("treinadas", "pontos", "volume"):
            m = re.fullmatch(r"(-?\d+(?:,\d+)?) / (-?\d+(?:,\d+)?)", str(v(base + chave)))
            if m and float(m[1].replace(",", ".")) > float(m[2].replace(",", ".")):
                diz(base + chave, v(base + chave), True)
        m = re.fullmatch(r"(\d+) \+ (\d+) de (\d+)", str(v(base + "especiais")))
        if m and int(m[1]) + int(m[2]) > int(m[3]):
            diz(base + "especiais", v(base + "especiais"), True)
        escolhas, limite = v(base + "trilha.escolhas"), v(base + "trilha.limite")
        if isinstance(escolhas, int) and isinstance(limite, int) and escolhas > limite:
            diz(base + "trilha", f"{escolhas} escolhas da trilha, limite {limite}", True)
        elif isinstance(limite, int):
            for slot in range(1, 4):
                if slot > limite and v(f"{base}ext.{slot}.nome"):
                    diz(base + "trilha", f"Escolha da trilha {slot} ainda não liberada", True)
    contagem["invocação(ões)"] = invocacoes
    feitas = ", ".join(f"{q} {nome}" for nome, q in contagem.items() if q)
    if feitas:
        r.nao_conferido.append(f"Magia e invocações: li {feitas} e repasso os avisos que a própria ficha calcula; não refaço essas contas")
