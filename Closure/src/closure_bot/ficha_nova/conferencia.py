"""Conferência da ficha nova sobre o que o leitor provou. Parcial de propósito: nunca devolve "aprovada".

Ainda sem leitura: feitiços, invocações, Configurações (bônus e regras da campanha), missões uma a uma e inventário.
Por isso conta que não bate vira pendência: pode ser bônus das Configurações, que o bot ainda não lê.
"""
from __future__ import annotations

import re

from ..ficha_corretor import (LIVRO, Problema, Referencias, RegrasDaCampanha, Resultado, classificar_aviso, conferir_contas,
                              conferir_nomes)
from ..ficha_testes import ATRIBUTOS, atributo
from .leitor import Leitura

FALTA_LER = ("Feitiços, Classe 0, Liberação, Técnica Máxima, Domínio, aptidões, talentos e pactos: ainda não leio na ficha nova",
             "Invocações: ainda não leio na ficha nova",
             "Configurações (bônus, regras da campanha e conteúdo próprio): ainda não leio na ficha nova",
             "Missões uma a uma, equipamento guardado, itens e treino em armas: ainda não confiro na ficha nova")
TR_LIVRES = 2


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

    r.problemas += conferir_nomes(f, ref, r.conferidos)
    nivel = v("nivel")
    if "nivel" in f and isinstance(nivel, int) and 1 <= nivel <= 30:
        _contas(leitura, ref, regras, r)
        _treinos(f, ref, r, nivel)
        _marcos(f, r, nivel)
    else:
        r.nao_conferido.append("contas: nível vazio ou fora de 1 a 30")
    for chave in ("aviso.pontos_disponiveis", "aviso.escolhas_de_pericia"):
        if v(chave) and (tipo := classificar_aviso(chave, v(chave))):
            destino = {"erro": r.problemas, "pendente": r.pendencias, "nota": r.notas}[tipo]
            destino.append(Problema("aviso", chave, "", str(v(chave))))
    for chave, campo in f.items():
        if re.search(r"\.ajuste$|^(?:aumento|reducao)\.", chave) and campo.valor not in ("", 0):
            r.notas.append(Problema("buff", chave, "", str(campo.valor)))
    r.nao_conferido += FALTA_LER
    if r.problemas:
        r.veredito = "reprovada"
    return r


def _contas(leitura, ref, regras, r) -> None:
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
    contas, pulou = conferir_contas(f, ref, regras, r.conferidos, r.pendencias)
    r.nao_conferido += pulou
    for p in contas:
        r.pendencias.append(Problema(p.regra, p.campo, p.esperado + " pela conta base do livro (bônus das Configurações não entram aqui)",
                                     p.encontrado, p.ancora))


def _treinos(f, ref, r, nivel) -> None:
    maestria = ref.magia.maestria[nivel] if ref.magia else None
    if maestria is None or "maestria" not in f:
        r.nao_conferido.append("perícias, ofícios e TR: faltou a Maestria")
        return
    if f["maestria"].valor != maestria:
        r.pendencias.append(Problema("testes", "maestria", str(maestria), str(f["maestria"].valor), "geral--pericias"))
    tr = 0
    divergentes = []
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
        if pecas["treino"]:
            esperado += maestria + (maestria // 2 if pecas.get("especialista") else 0)
        if pecas["bonus"] != esperado:
            divergentes.append(f"{base}: a ficha mostra {pecas['bonus']}, a conta dá {esperado}")
    if divergentes:
        # A oficial de 30/11 soma a Maestria só na 1ª linha de cada bloco (pente fino): não é erro de quem preencheu.
        r.nao_conferido.append("perícias, ofícios e TR com total diferente (a oficial tem um erro conhecido na soma da Maestria): "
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
