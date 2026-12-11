"""Desenho da ficha do Ciclo Maldito em PDF preenchível, na paleta da planilha (protótipo aprovado em 11/12/2026).

Entrada: `dados` (chave -> valor, as chaves do leitor do bot, ficha_nova.leitor) e `extras`
(jogador, paleta, kanji e as habilidades da Ficha de Habilidades). Saída: bytes do PDF.

O desenho segue o PDF de referência (Mizuki Escuro, R53): faixa no topo, painéis com aba inclinada e
sombra na cor de acento, hexágonos nos atributos e raios no fundo. As cores saem das três cores da
paleta (papel, texto e acento); claro e escuro se resolvem sozinhos.

Os campos são de formulário (AcroForm) e continuam editáveis. O texto longo é quebrado aqui, porque o
gerador de aparência do reportlab não quebra linha sozinho, e a fonte encolhe até um mínimo.
"""
from __future__ import annotations

import io
import json
import math
import re
from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

AQUI = Path(__file__).resolve().parent
FONTES = AQUI / "fontes"
W, H = 595.28, 841.89
M = 24  # margem
CW = W - 2 * M
VERSAO_MOLDE = "Ficha nova"

PALETAS = json.loads((AQUI / "paletas.json").read_text(encoding="utf-8"))
PALETA_PADRAO = "Mizuki · Escuro · ameixa e rosa"  # o magenta do molde de referência
PALETA_ORIGINAL = "Original da ficha"

_fontes_ok = False


def _registrar_fontes():
    global _fontes_ok
    if _fontes_ok:
        return
    for nome, arq in [("Osw", "Oswald-Regular.ttf"), ("OswM", "Oswald-Medium.ttf"), ("OswSB", "Oswald-SemiBold.ttf"),
                      ("OswB", "Oswald-Bold.ttf"), ("Yuji", "YujiSyuku-Regular.ttf")]:
        pdfmetrics.registerFont(TTFont(nome, str(FONTES / arq)))
    _fontes_ok = True


# ── cores ─────────────────────────────────────────────────────────────────────────────────────────

def _rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def _lum(c):
    def canal(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _col(c, alfa=1.0):
    return Color(*c, alpha=alfa)


class Tema:
    def __init__(self, nome: str | None):
        nome = (nome or "").strip()
        if not nome:
            nome = PALETA_ORIGINAL  # célula vazia: a planilha está na cor original
        elif nome not in PALETAS:
            nome = PALETA_PADRAO    # nome que não está na tabela: o magenta do molde
        self.nome = nome
        p = PALETAS[nome]
        P, T, A = _rgb(p["papel"]), _rgb(p["texto"]), _rgb(p["acento"])
        self.escuro = _lum(P) < 0.25
        preto, branco = (0, 0, 0), (1, 1, 1)
        self.fundo = P
        self.texto = T
        self.acento = A
        self.painel = _mix(P, T, 0.055)
        self.linha = _mix(T, P, 0.12)                       # contorno dos painéis
        self.campo = _mix(P, preto, 0.35) if self.escuro else _mix(P, branco, 0.78)
        self.campo_borda = _mix(A, P, 0.25 if self.escuro else 0.1)
        self.rotulo = _mix(T, P, 0.28)
        self.valor = T
        self.raio = _mix(P, A, 0.10 if self.escuro else 0.16)
        self.pontilhado = _mix(P, A, 0.30)
        # faixa do topo: acento; o texto dela é o que contrastar mais
        self.faixa = A
        self.faixa_texto = T if _contraste(A, T) >= _contraste(A, P) else P
        self.aba = T                                         # aba dos painéis invertida
        self.aba_texto = P
        self.destaque = _mix(A, P, 0.15)                     # campo claro (totais)
        self.destaque_texto = T if _contraste(self.destaque, T) >= _contraste(self.destaque, P) else P


# ── texto pro formulário ──────────────────────────────────────────────────────────────────────────

_TROCAS = {"−": "-", "→": "->", "←": "<-", "≤": "<=", "≥": ">=", "✓": "v", "◆": "*", "◇": "o", "❖": "*", "\u00a0": " ",
           "—": "-", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "•": "·", "×": "x"}


def limpa(texto) -> str:
    """Valor pro campo do formulário: o reportlab só escreve latin-1 no valor. O que não cabe sai."""
    if texto is None:
        return ""
    s = str(texto)
    s = "".join(_TROCAS.get(ch, ch) for ch in s)
    fora = []
    for ch in s:
        try:
            ch.encode("latin-1")
            fora.append(ch)
        except UnicodeEncodeError:
            pass
    s = "".join(fora)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)  # parágrafo vira só quebra: na ficha o espaço é curto
    return s.strip()


# ── a página ──────────────────────────────────────────────────────────────────────────────────────

class Folha:
    """Canvas + tema + ajudantes, com coordenadas a partir do topo (top) pra ler mais fácil."""

    def __init__(self, tema: Tema):
        _registrar_fontes()
        self.t = tema
        self.buf = io.BytesIO()
        self.c = rl_canvas.Canvas(self.buf, pagesize=(W, H))
        self.nomes: set[str] = set()
        self.anexo: list[tuple[str, str]] = []   # (título, texto inteiro) do que não coube
        self.centrar: set[str] = set()           # campos de valor curto, centralizados depois

    # coordenada
    @staticmethod
    def y(top):
        return H - top

    def _nome(self, base: str) -> str:
        base = re.sub(r"[^A-Za-z0-9_.]", "_", base) or "campo"
        nome, i = base, 2
        while nome in self.nomes:
            nome, i = f"{base}_{i}", i + 1
        self.nomes.add(nome)
        return nome

    # ── fundo, faixa e rodapé ──
    def fundo(self, titulo: str, subtitulo: str, kanji_sub: str, kanji_nome: str, n: int, total: int):
        c, t = self.c, self.t
        c.setFillColor(_col(t.fundo))
        c.rect(0, 0, W, H, fill=1, stroke=0)
        # raios saindo de um ponto acima da página
        ox, oy = W * 0.78, H + 40
        c.setFillColor(_col(t.raio))
        for i, ang in enumerate(range(200, 345, 9)):
            a1 = math.radians(ang)
            a2 = math.radians(ang + (2.2 if i % 3 else 3.6))
            r = 1400
            p = c.beginPath()
            p.moveTo(ox, oy)
            p.lineTo(ox + r * math.cos(a1), oy + r * math.sin(a1))
            p.lineTo(ox + r * math.cos(a2), oy + r * math.sin(a2))
            p.close()
            c.drawPath(p, fill=1, stroke=0)
        # pontilhado nos cantos
        c.setFillColor(_col(t.pontilhado))
        for j in range(7):
            for i in range(22 - j * 3):
                c.circle(M + 4 + i * 6.2, 14 + j * 6.2, 1.05 - j * 0.12, fill=1, stroke=0)
        for j in range(5):
            for i in range(14 - j * 3):
                c.circle(W - M - 4 - i * 6.2, H - 98 - j * 6.2, 0.95 - j * 0.15, fill=1, stroke=0)
        # faixa
        c.setFillColor(_col(t.faixa))
        p = c.beginPath()
        p.moveTo(0, H)
        p.lineTo(W, H)
        p.lineTo(W, H - 62)
        p.lineTo(0, H - 74)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
        c.setStrokeColor(_col(t.texto))
        c.setLineWidth(1.6)
        c.line(0, H - 78, W, H - 66)
        c.setFillColor(_col(t.faixa_texto))
        c.setFont("Osw", 31)
        c.drawString(26, H - 44, titulo)
        c.setFont("OswM", 7.2)
        c.drawString(27, H - 60, subtitulo)
        largura = pdfmetrics.stringWidth(subtitulo, "OswM", 7.2)
        c.setFont("Yuji", 7.5)
        c.drawString(31 + largura, H - 60, f"·  {kanji_sub}")
        if kanji_nome:
            c.setFont("Yuji", 24)
            c.setFillColor(_col(t.faixa_texto, 0.55))
            c.drawRightString(W - 28, H - 44, kanji_nome)
        # rodapé
        c.setFillColor(_col(t.rotulo))
        c.setFont("OswM", 6.2)
        c.drawCentredString(W / 2, 12, f"CICLO MALDITO  ·  {VERSAO_MOLDE.upper()}  ·  {n}/{total}")

    # ── painel com aba inclinada, sombra e canto cortado ──
    def painel(self, x, top, w, h, titulo: str, direita: str = ""):
        c, t = self.c, self.t
        corte = 9

        def forma(dx=0.0, dy=0.0):
            p = c.beginPath()
            x0, y0, y1 = x + dx, self.y(top) + dy, self.y(top + h) + dy
            p.moveTo(x0, y0)
            p.lineTo(x0 + w, y0)
            p.lineTo(x0 + w, y1 + corte)
            p.lineTo(x0 + w - corte, y1)
            p.lineTo(x0, y1)
            p.close()
            return p
        c.setFillColor(_col(t.acento))
        c.drawPath(forma(3.5, -3.5), fill=1, stroke=0)
        c.setFillColor(_col(t.painel))
        c.setStrokeColor(_col(t.linha))
        c.setLineWidth(1.1)
        c.drawPath(forma(), fill=1, stroke=1)
        # aba
        c.setFont("OswM", 8.3)
        lw = pdfmetrics.stringWidth(titulo, "OswM", 8.3) + 20
        ax, ay = x + 7, self.y(top) - 5.5
        p = c.beginPath()
        p.moveTo(ax, ay)
        p.lineTo(ax + lw + 6, ay)
        p.lineTo(ax + lw, ay + 12)
        p.lineTo(ax - 4, ay + 12)
        p.close()
        c.setFillColor(_col(t.aba))
        c.drawPath(p, fill=1, stroke=0)
        c.setFillColor(_col(t.aba_texto))
        c.drawString(ax + 5, ay + 3, titulo)
        if direita:
            c.setFont("OswM", 5.8)
            c.setFillColor(_col(t.rotulo))
            c.drawRightString(x + w - 8, self.y(top) - 9, direita)

    def rotulo(self, x, top, texto, tam=5.6, cor=None, fonte="OswM"):
        self.c.setFont(fonte, tam)
        self.c.setFillColor(_col(cor or self.t.rotulo))
        self.c.drawString(x, self.y(top), texto)

    def texto(self, x, top, texto, tam=7, fonte="Osw", cor=None, centro=False, direita=False):
        self.c.setFont(fonte, tam)
        self.c.setFillColor(_col(cor or self.t.texto))
        if centro:
            self.c.drawCentredString(x, self.y(top), texto)
        elif direita:
            self.c.drawRightString(x, self.y(top), texto)
        else:
            self.c.drawString(x, self.y(top), texto)

    def _caixa(self, x, top, w, h, fundo, borda, corte=4.0):
        c = self.c
        y0, y1 = self.y(top), self.y(top + h)
        p = c.beginPath()
        p.moveTo(x, y0)
        p.lineTo(x + w, y0)
        p.lineTo(x + w, y1 + corte)
        p.lineTo(x + w - corte, y1)
        p.lineTo(x, y1)
        p.close()
        c.setFillColor(_col(fundo))
        c.setStrokeColor(_col(borda))
        c.setLineWidth(0.6)
        c.drawPath(p, fill=1, stroke=1)

    # ── campo de formulário ──
    def campo(self, nome, x, top, w, h, valor="", rotulo=None, multi=False, tam=7.5, destaque=False,
              centro=None, minimo=None, anexo=None):
        t = self.t
        if rotulo:
            self.rotulo(x + 0.5, top - 2.2, rotulo)
        fundo = t.destaque if destaque else t.campo
        cor_txt = t.destaque_texto if destaque else t.valor
        self._caixa(x, top, w, h, fundo, t.campo_borda, corte=min(4.0, h / 3))
        texto = limpa(valor)
        tam_f, texto_f, cortou = self._ajusta(texto, w, h, multi, tam, minimo)
        if cortou:
            self.anexo.append((anexo or (rotulo or nome).capitalize(), texto))
        nome = self._nome(nome)
        if centro or (centro is None and not multi and w <= 62):
            self.centrar.add(nome)
        self.c.acroForm.textfield(
            name=nome, value=texto_f, x=x + 0.6, y=self.y(top + h) + 0.6, width=w - 1.2, height=h - 1.2,
            fontName="Helvetica", fontSize=tam_f, textColor=_col(cor_txt), fillColor=None, borderColor=None,
            borderWidth=0, fieldFlags="multiline" if multi else "", annotationFlags="print",
            maxlen=None, **({"forceBorder": False}))

    def _ajusta(self, texto, w, h, multi, tam, minimo):
        largura = w - 5
        if not texto:
            return tam, "", False
        if not multi:
            texto = texto.replace("\n", " · ")
            minimo = minimo or 5.0
            t_ = tam
            while t_ > minimo and pdfmetrics.stringWidth(texto, "Helvetica", t_) > largura:
                t_ -= 0.25
            t_ = min(t_, max(5.0, h - 5))
            return t_, texto, False
        minimo = minimo or 5.2
        t_ = tam
        while True:
            linhas = []
            for par in texto.split("\n"):
                linhas += simpleSplit(par, "Helvetica", t_, largura) or [""]
            cabe = int((h - 3) / (t_ * 1.2))
            if len(linhas) <= cabe:
                return t_, "\n".join(linhas), False
            if t_ <= minimo:
                fica = linhas[:max(cabe - 1, 0)] + ["(continua no anexo)"]
                return t_, "\n".join(fica), True
            t_ -= 0.25

    def caixa_marcar(self, nome, x, top, marcado, tam=8.0):
        t = self.t
        self.c.acroForm.checkbox(name=self._nome(nome), checked=bool(marcado), x=x, y=self.y(top + tam), size=tam,
                                 buttonStyle="check", fillColor=_col(t.campo), textColor=_col(t.acento),
                                 borderColor=_col(t.campo_borda), borderWidth=0.6, annotationFlags="print")

    def losango(self, x, top, tam, cor):
        c = self.c
        cx, cy = x + tam / 2, self.y(top + tam / 2)
        p = c.beginPath()
        p.moveTo(cx, cy + tam / 2)
        p.lineTo(cx + tam / 2, cy)
        p.lineTo(cx, cy - tam / 2)
        p.lineTo(cx - tam / 2, cy)
        p.close()
        c.setStrokeColor(_col(cor))
        c.setLineWidth(0.7)
        c.drawPath(p, fill=0, stroke=1)

    def hexagono(self, cx, ctop, r, preenche, borda, larg=1.2):
        c = self.c
        cy = self.y(ctop)
        p = c.beginPath()
        for i in range(6):
            a = math.radians(90 + 60 * i)
            (p.moveTo if i == 0 else p.lineTo)(cx + r * math.cos(a), cy + r * math.sin(a))
        p.close()
        c.setFillColor(_col(preenche))
        c.setStrokeColor(_col(borda))
        c.setLineWidth(larg)
        c.drawPath(p, fill=1, stroke=1)

    def tag(self, cx, top, texto, w=34):
        c, t = self.c, self.t
        y0 = self.y(top)
        p = c.beginPath()
        p.moveTo(cx - w / 2 + 3, y0)
        p.lineTo(cx + w / 2 + 3, y0)
        p.lineTo(cx + w / 2 - 3, y0 - 11)
        p.lineTo(cx - w / 2 - 3, y0 - 11)
        p.close()
        c.setFillColor(_col(t.aba))
        c.drawPath(p, fill=1, stroke=0)
        c.setFillColor(_col(t.aba_texto))
        c.setFont("OswSB", 7.2)
        c.drawCentredString(cx, y0 - 8.4, texto)

    def pontilhada(self, x1, x2, top):
        c = self.c
        c.setStrokeColor(_col(self.t.campo_borda, 0.55))
        c.setLineWidth(0.5)
        c.setDash(1, 2)
        c.line(x1, self.y(top), x2, self.y(top))
        c.setDash()

    def proxima(self):
        self.c.showPage()


# ── dados ─────────────────────────────────────────────────────────────────────────────────────────

class Dados:
    def __init__(self, dados: dict, extras: dict):
        self.d = dados
        self.e = extras

    def __call__(self, chave, padrao=""):
        v = self.d.get(chave, padrao)
        if v is None:
            return padrao
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else f"{v:g}".replace(".", ",")
        return str(v)

    def caixa(self, chave):
        v = self.d.get(chave, 0)
        return v in (1, True, "1", "TRUE")

    def cheio(self, *chaves):
        return any(self(k).strip() not in ("", "—") for k in chaves)


PERICIAS = [("atletismo", "Atletismo"), ("acrobacia", "Acrobacia"), ("furtividade", "Furtividade"), ("pontaria", "Pontaria"),
            ("prestidigitacao", "Prestidigitação"), ("investigacao", "Investigação"), ("intuicao", "Intuição"),
            ("ocultismo", "Ocultismo"), ("religiao", "Religião"), ("historia", "História"), ("hierarquia", "Hierarquia"),
            ("sobrevivencia", "Sobrevivência"), ("natureza", "Natureza"), ("lidar_com_animais", "Lidar com Animais"),
            ("tecnologia", "Tecnologia"), ("medicina", "Medicina"), ("sentir_energia", "Sentir Energia"),
            ("percepcao", "Percepção"), ("persuasao", "Persuasão"), ("enganacao", "Enganação"),
            ("intimidacao", "Intimidação"), ("atuacao", "Atuação"), ("provocar", "Provocar")]
OFICIOS = [("conducao", "Condução"), ("arrombamento", "Arrombamento"), ("herbalismo", "Herbalismo"), ("forja", "Forja"),
           ("caligrafia", "Caligrafia"), ("burocracia", "Burocracia"), ("entalhador", "Entalhador"), ("alfaiate", "Alfaiate"),
           ("culinaria", "Culinária"), ("jogatina", "Jogatina"), ("instrumento", "Instrumento")]
TESTES = [("fisico", "Físico"), ("vigor", "Vigor"), ("intelecto", "Intelecto"), ("espirito", "Espírito")]
ATRIBUTOS = [("forca", "FOR", "FORÇA"), ("destreza", "DES", "DESTREZA"), ("constituicao", "CON", "CONSTITUIÇÃO"),
             ("inteligencia", "INT", "INTELIGÊNCIA"), ("essencia", "ESS", "ESSÊNCIA")]
FAMILIAS = [("alcance", "Alcance"), ("area", "Área"), ("mira", "Mira"), ("controle", "Controle"), ("auxiliares", "Auxiliares"),
            ("castigo", "Castigo"), ("tempo", "Tempo"), ("marca", "Marca"), ("amparo", "Amparo")]


def _abrev(attr):
    return {"Força": "FOR", "Destreza": "DES", "Constituição": "CON", "Inteligência": "INT", "Essência": "ESS"}.get(attr, attr)


# ── páginas ───────────────────────────────────────────────────────────────────────────────────────

def pag_principal(f: Folha, d: Dados):
    # FEITICEIRO
    f.painel(M, 92, CW, 74, "FEITICEIRO")
    x0, top = M + 10, 92 + 20
    for chave, rot, w in [("nome", "NOME", 140), ("extra.jogador", "JOGADOR", 100), ("origem", "ORIGEM", 95),
                          ("nivel", "NÍVEL", 38), ("grau", "GRAU", 62), ("xp", "XP", 60)]:
        valor = d.e.get("jogador", "") if chave == "extra.jogador" else d(chave)
        f.campo(chave, x0, top, w, 15, valor, rot, tam=8.5)
        x0 += w + 6
    x0, top = M + 10, 92 + 47
    for chave, rot, w in [("caminho", "CAMINHO", 112), ("trilha", "TRILHA", 112), ("tecnica.nome", "TÉCNICA", 165),
                          ("maestria", "MAESTRIA", 50), ("treinos_disponiveis", "TREINOS", 52)]:
        f.campo(chave, x0, top, w, 15, d(chave), rot, tam=8.5)
        x0 += w + 6

    # ATRIBUTOS
    top = 178
    passo = CW / 5
    for i, (slug, sig, nome) in enumerate(ATRIBUTOS):
        cx = M + passo * (i + 0.5)
        f.hexagono(cx, top + 33, 31, f.t.campo, f.t.linha, 1.4)
        f.hexagono(cx, top + 33, 25, f.t.campo, f.t.campo_borda, 0.6)
        nome_hex = f._nome(f"atributo.{slug}.total")
        f.centrar.add(nome_hex)
        f.c.acroForm.textfield(name=nome_hex, value=limpa(d(f"atributo.{slug}.total")),
                               x=cx - 17, y=f.y(top + 44), width=34, height=22, fontName="Helvetica-Bold", fontSize=16,
                               textColor=_col(f.t.valor), fillColor=None, borderColor=None, borderWidth=0,
                               annotationFlags="print")
        f.tag(cx, top + 68, sig)
        f.texto(cx, top + 87, nome, 6.2, "OswM", f.t.rotulo, centro=True)
        bx = cx - 45
        for parte, rot in [("base", "BASE"), ("corpo", "CORPO"), ("ajuste", "±")]:
            f.campo(f"atributo.{slug}.{parte}", bx, top + 97, 26, 12, d(f"atributo.{slug}.{parte}"), rot, tam=7)
            bx += 32

    # RECURSOS
    top = 330
    wl = 300
    f.painel(M, top, wl, 112, "RECURSOS")
    for j, rot in enumerate(["ATUAL", "MÁXIMO", "TEMP."]):
        f.rotulo(M + 92 + j * 62, top + 17, rot)
    for i, (slug, nome) in enumerate([("vida", "VIDA"), ("energia", "ENERGIA"), ("integridade", "INTEGRIDADE")]):
        tt = top + 21 + i * 22
        f.texto(M + 12, tt + 11, nome, 9, "OswM")
        f.campo(f"{slug}_atual", M + 92, tt, 56, 16, d(f"{slug}_atual"), tam=9)
        f.campo(f"{slug}_max", M + 154, tt, 56, 16, d(f"{slug}_max"), tam=9, destaque=True)
        f.campo(f"{slug}_temporaria", M + 216, tt, 44, 16, d(f"{slug}_temporaria"), tam=9)
    tt = top + 92
    f.campo("exaustao", M + 12, tt, 150, 13, d("exaustao"), "EXAUSTÃO", tam=7)
    f.campo("sequela.quantidade", M + 168, tt, 44, 13, d("sequela.quantidade"), "SEQUELAS", tam=7)
    f.campo("danos_no_chao", M + 218, tt, 72, 13, d("danos_no_chao"), "DANOS NO CHÃO", tam=7)

    # COMBATE
    xc, wc = M + wl + 12, CW - wl - 12
    f.painel(xc, top, wc, 112, "COMBATE")
    itens = [("defesa", "DEFESA"), ("protecao", "PROTEÇÃO"), ("bloqueio", "BLOQUEIO"),
             ("corpo_a_corpo", "CORPO A CORPO"), ("a_distancia", "À DISTÂNCIA"), ("conjuracao", "CONJURAÇÃO"),
             ("cd_de_feitico", "CD DE FEITIÇO"), ("iniciativa", "INICIATIVA"), ("deslocamento", "DESLOCAMENTO")]
    cw = (wc - 20 - 12) / 3
    for k, (chave, rot) in enumerate(itens):
        i, j = divmod(k, 3)
        valor = d(chave) + (" m" if chave == "deslocamento" and d(chave) else "")
        f.campo(chave, xc + 10 + j * (cw + 6), top + 22 + i * 30, cw, 16, valor, rot, tam=8.5, destaque=(i == 0))

    # PERÍCIAS · TESTES · OFÍCIOS
    top = 456
    f.painel(M, top, CW, 358, "PERÍCIAS  ·  RESISTÊNCIAS  ·  OFÍCIOS")
    colw = (CW - 30) / 2

    def cabecalho(x, tt):
        f.rotulo(x, tt, "T")
        f.rotulo(x + 118, tt, "ATR.")
        f.rotulo(x + 146, tt, "ESP.")
        f.rotulo(x + colw - 52, tt, "TOTAL")

    def linha(x, tt, pref, slug, nome, esp=True):
        f.caixa_marcar(f"{pref}.{slug}.treino", x, tt, d.caixa(f"{pref}.{slug}.treino"), 7.5)
        f.texto(x + 12, tt + 6.8, nome, 7.4, "Osw")
        f.texto(x + 118, tt + 6.6, _abrev(d(f"{pref}.{slug}.atributo")), 6.2, "OswM", f.t.rotulo)
        if esp:
            f.caixa_marcar(f"{pref}.{slug}.especialista", x + 149, tt, d.caixa(f"{pref}.{slug}.especialista"), 7.5)
        f.pontilhada(x + 165, x + colw - 56, tt + 7)
        f.campo(f"{pref}.{slug}.bonus", x + colw - 52, tt - 1, 46, 10.5, d(f"{pref}.{slug}.bonus"), tam=7.2, destaque=True)

    xs = [M + 10, M + 20 + colw]
    cabecalho(xs[0], top + 18)
    cabecalho(xs[1], top + 18)
    for k, (slug, nome) in enumerate(PERICIAS):
        col, row = (0, k) if k < 12 else (1, k - 12)
        linha(xs[col], top + 23 + row * 13, "pericia", slug, nome)
    base = top + 23 + 12 * 13 + 12
    f.texto(xs[0], base, "TESTES DE RESISTÊNCIA", 7.6, "OswSB")
    f.texto(xs[1], base, "OFÍCIOS", 7.6, "OswSB")
    for k, (slug, nome) in enumerate(TESTES):
        linha(xs[0], base + 6 + k * 13, "tr", slug, nome, esp=False)
    for k, (slug, nome) in enumerate(OFICIOS):
        linha(xs[1], base + 6 + k * 13, "oficio", slug, nome)
    # em uso, embaixo dos testes
    eu = base + 6 + 4 * 13 + 14
    f.texto(xs[0], eu, "EM USO", 7.6, "OswSB")
    for k, (chave, rot) in enumerate([("em_uso.principal", "MÃO PRINCIPAL"), ("em_uso.secundaria", "MÃO SECUNDÁRIA"),
                                      ("em_uso.vestindo", "VESTINDO")]):
        f.campo(chave, xs[0], eu + 12 + k * 24, 80, 13, d(chave), rot, tam=7.2)
        f.campo(chave + ".detalhe", xs[0] + 86, eu + 12 + k * 24, colw - 90, 13, d(chave + ".detalhe"), tam=6.6)


def pag_habilidades(f: Folha, d: Dados):
    # MARCOS
    f.painel(M, 92, CW, 74, "MARCOS DE PROGRESSÃO", "ATRIBUTO DE CORPO, LEQUE OU APTIDÃO")
    niveis = [6, 10, 14, 18, 22, 26, 30]
    cw = (CW - 20 - 6 * 5) / 7
    for i, nv in enumerate(niveis):
        x = M + 10 + i * (cw + 5)
        f.texto(x, 92 + 17, f"NÍVEL {nv}", 7, "OswSB", f.t.acento)
        f.campo(f"marco_nivel.{nv}.escolha", x, 92 + 22, cw, 14, d(f"marco_nivel.{nv}.escolha"), tam=7.4)
        f.campo(f"marco_nivel.{nv}.detalhe", x, 92 + 42, cw, 14, d(f"marco_nivel.{nv}.detalhe"), tam=7)
    f.rotulo(M + 10, 92 + 66, f"REFINO {d('marco.refino')}   ·   CORPO {d('marco.corpo')}   ·   LEQUE {d('marco.leque')}",
             6.2, f.t.rotulo)

    # CAMINHO e TRILHA
    hab = d.e.get("habilidades", {})
    wl = (CW - 12) / 2
    for k, (lado, nome) in enumerate([("caminho", d("caminho")), ("trilha", d("trilha"))]):
        x = M + k * (wl + 12)
        rotulo = f"{'CAMINHO' if lado == 'caminho' else 'TRILHA'}  ·  {nome.upper()}" if nome else lado.upper()
        f.painel(x, 178, wl, 326, rotulo)
        entradas = hab.get(lado, [])
        for i in range(4):
            e = entradas[i] if i < len(entradas) else {}
            tt = 178 + 18 + i * 77
            alc = e.get("alcancado")
            f.losango(x + 10, tt, 7, f.t.acento if alc else f.t.rotulo)
            f.texto(x + 22, tt + 6.5, (e.get("nivel") or "").upper(), 7.2, "OswSB", f.t.acento if alc else f.t.rotulo)
            f.campo(f"hab.{lado}.{i + 1}.nome", x + 70, tt - 2, wl - 80, 12, e.get("nome", "") if alc else "", tam=7.6)
            f.campo(f"hab.{lado}.{i + 1}.texto", x + 10, tt + 14, wl - 20, 56, e.get("texto", "") if alc else "",
                    multi=True, tam=6.8, minimo=5.6,
                    anexo=f"{'Caminho' if lado == 'caminho' else 'Trilha'} · {e.get('nivel', '')} · {e.get('nome', '')}")

    # APTIDÕES
    top = 516
    f.painel(M, top, CW, 298, "APTIDÕES", f"REFINO {d('refino.valor')}")
    cw = (CW - 30) / 2
    for i in range(12):
        col, row = divmod(i, 6)
        x, tt = M + 10 + col * (cw + 10), top + 18 + row * 46
        n = i + 1
        f.texto(x, tt + 9, f"{n:02d}", 8, "OswSB", f.t.acento)
        f.campo(f"aptidao.{n}.nome", x + 16, tt, cw - 100, 12, d(f"aptidao.{n}.nome"), tam=7.6)
        f.campo(f"aptidao.{n}.categoria", x + cw - 80, tt, 80, 12, d(f"aptidao.{n}.categoria"), tam=6.6)
        efeito = d(f"aptidao.{n}.efeito")
        txt = d(f"aptidao.{n}.texto")
        if txt and txt != "—":
            efeito = (efeito + "\n" + txt).strip()
        extra = " · ".join(f"{r}: {v}" for r, v in (("Requisito", d(f"aptidao.{n}.requisito")), ("Escala", d(f"aptidao.{n}.escala")))
                           if v and v != "—")
        if extra:
            efeito = (efeito + "\n" + extra).strip()
        f.campo(f"aptidao.{n}.efeito", x + 16, tt + 15, cw - 16, 26, efeito, multi=True, tam=6.6, minimo=4.6,
                anexo=f"Aptidão {n:02d} · {d(f'aptidao.{n}.nome')}")


def pag_tecnica(f: Folha, d: Dados):
    top = 92
    f.painel(M, top, CW, 166, "FUNDAMENTO")
    x0 = M + 10
    for chave, rot, w in [("tecnica.nome", "NOME DA TÉCNICA", 190), ("tecnica.tipo_de_dano", "TIPO DE DANO", 110),
                          ("tecnica.atributo", "ATRIBUTO", 80), ("tecnica.conjuracao", "CONJURAÇÃO", 70),
                          ("tecnica.cd", "CD", 51)]:
        f.campo(chave, x0, top + 20, w, 15, d(chave), rot, tam=8.5, destaque=chave in ("tecnica.conjuracao", "tecnica.cd"))
        x0 += w + 6
    x0 = M + 10
    for chave, rot, w in [("tecnica.rota", "ROTA", 150), ("tecnica.regra_propria", "REGRA PRÓPRIA", 182),
                          ("tecnica.regra_propria.categoria", "CATEGORIA", 100), ("tecnica.regra_propria.espacos", "ESPAÇOS", 69)]:
        f.campo(chave, x0, top + 48, w, 14, d(chave), rot, tam=7.6)
        x0 += w + 6
    meio = (CW - 26) / 2
    f.campo("tecnica.regra", M + 10, top + 76, meio, 48, d("tecnica.regra"), "REGRA", multi=True, tam=7.2)
    f.campo("tecnica.descricao", M + 16 + meio, top + 76, meio, 48, d("tecnica.descricao"), "DESCRIÇÃO",
            multi=True, tam=7.2)
    f.campo("tecnica.selo", M + 10, top + 136, meio, 20, d("tecnica.selo"), "SELO", multi=True, tam=7)
    f.campo("tecnica.expressao", M + 16 + meio, top + 136, meio, 20, d("tecnica.expressao"), "EXPRESSÃO DA TÉCNICA",
            multi=True, tam=7)

    # FAMÍLIAS · ORÇAMENTO · REFINO
    top = 270
    f.painel(M, top, CW, 124, "FAMÍLIAS  ·  ORÇAMENTO  ·  REFINO", d("familia.contagem").upper())
    cw = (CW - 20 - 8 * 4) / 9
    for i, (slug, rot) in enumerate(FAMILIAS):
        f.campo(f"familia.{slug}", M + 10 + i * (cw + 4), top + 20, cw, 13, d(f"familia.{slug}"), rot.upper(), tam=6.8)
    itens = [("orcamento.maior_classe", "MAIOR CLASSE"), ("orcamento.espacos", "ESPAÇOS"), ("orcamento.gratis", "GRÁTIS"),
             ("orcamento.feiticos", "EM FEITIÇOS"), ("orcamento.talentos", "EM TALENTOS"), ("orcamento.dominio", "NO DOMÍNIO"),
             ("orcamento.invocacoes", "EM INVOCAÇÕES"), ("orcamento.livres", "LIVRES")]
    cw = (CW - 20 - 7 * 5) / 8
    for i, (chave, rot) in enumerate(itens):
        f.campo(chave, M + 10 + i * (cw + 5), top + 52, cw, 14, d(chave), rot, tam=8, destaque=chave == "orcamento.livres")
    x0 = M + 10
    f.campo("refino.valor", x0, top + 86, 40, 14, d("refino.valor"), "REFINO", tam=8, destaque=True)
    f.caixa_marcar("refino.voto", x0 + 48, top + 89, d.caixa("refino.voto"), 8)
    f.rotulo(x0 + 59, top + 95.5, "VOTO DO INICIANTE", 5.8)
    x0 += 120
    for chave, rot, w in [("refino.cartas", "CARTAS USADAS", 60), ("refino.cobrir", "COBRIR-SE", 82),
                          ("refino.canalizar", "CANALIZAR", 120), ("refino.reacao", "REAÇÃO DE COBRIR-SE", 133)]:
        f.campo(chave, x0, top + 86, w, 14, d(chave), rot, tam=7.2)
        x0 += w + 6

    # TALENTOS
    top = 406
    talentos = _talentos(d)
    if len(talentos) > 8:
        for t_ in talentos[8:]:
            f.anexo.append((f"Talento · {t_['nome']} · {t_['custo']}", t_["texto"] or "—"))
    f.painel(M, top, CW, 230, "TALENTOS", "PAGOS E GRÁTIS")
    cw = (CW - 30) / 2
    for i in range(8):
        t_ = talentos[i] if i < len(talentos) else {}
        col, row = divmod(i, 4)
        x, tt = M + 10 + col * (cw + 10), top + 18 + row * 52
        f.hexagono(x + 7, tt + 7, 7, f.t.acento if t_ else f.t.campo, f.t.campo_borda, 0.6)
        f.campo(f"talento.slot.{i + 1}.nome", x + 18, tt, cw - 90, 13, t_.get("nome", ""), tam=7.8)
        f.campo(f"talento.slot.{i + 1}.custo", x + cw - 66, tt, 66, 13, t_.get("custo", ""), tam=6.6)
        f.campo(f"talento.slot.{i + 1}.texto", x + 18, tt + 16, cw - 18, 30, t_.get("texto", ""), multi=True, tam=6.6,
                minimo=4.6, anexo=f"Talento · {t_.get('nome', '')}")

    # CLASSE 0
    top = 648
    f.painel(M, top, CW, 166, "CLASSE 0", d("classe0.contagem").upper())
    cols = [("nome", "NOME", 140), ("forma", "FORMA", 82), ("melhoria", "MELHORIA LEVE", 100),
            ("restricao", "RESTRIÇÃO LEVE", 100), ("dano", "DANO", 42), ("alcance", "ALCANCE", 41)]
    x0 = M + 10
    for _, rot, w in cols:
        f.rotulo(x0, top + 17, rot)
        x0 += w + 4
    for n in range(1, 8):
        x0 = M + 10
        for slug, _, w in cols:
            f.campo(f"classe0.{n}.{slug}", x0, top + 20 + (n - 1) * 20, w, 15, d(f"classe0.{n}.{slug}"), tam=7.2)
            x0 += w + 4


def _talentos(d: Dados):
    saida = []
    for pref, n in (("talento", 5), ("talento_gratis", 9)):
        for i in range(1, n + 1):
            if d.cheio(f"{pref}.{i}.nome"):
                texto = d(f"{pref}.{i}.texto")
                mec = d(f"{pref}.{i}.mecanica")
                corpo = "\n".join(x for x in (mec, texto) if x and x != "—")
                custo = d(f"{pref}.{i}.custo") or ("grátis" if pref == "talento_gratis" else "")
                saida.append({"nome": d(f"{pref}.{i}.nome"), "custo": custo, "texto": corpo})
    return saida


def _cartao_feitico(f: Folha, d: Dados, n: int, x, top, w, h):
    t = f.t
    f.painel(x, top, w, h, f"FEITIÇO  Nº {n:02d}")
    k = f"feitico.{n}"
    ix, iw = x + 9, w - 18
    f.campo(f"{k}.nome", ix, top + 19, iw - 84, 15, d(f"{k}.nome"), "NOME", tam=9)
    f.campo(f"{k}.classe", ix + iw - 78, top + 19, 32, 15, d(f"{k}.classe"), "CLASSE", tam=9, destaque=True)
    f.campo(f"{k}.pe", ix + iw - 40, top + 19, 40, 15, d(f"{k}.pe"), "PE", tam=8.5, destaque=True)
    x0 = ix
    for slug, rot, ww in [("forma", "FORMA", 66), ("acao", "AÇÃO", 66), ("alcance", "ALCANCE", 52), ("dano", "DANO / CURA", iw - 66 * 2 - 52 - 18)]:
        f.campo(f"{k}.{slug}", x0, top + 47, ww, 13, d(f"{k}.{slug}"), rot, tam=7.4)
        x0 += ww + 6
    f.campo(f"{k}.resumo", ix, top + 73, 66, 13, d(f"{k}.resumo"), "TIPO", tam=7.4)
    f.campo(f"{k}.funcao", ix + 72, top + 73, 66, 13, d(f"{k}.funcao"), "FUNÇÃO", tam=7.4)
    f.caixa_marcar(f"{k}.inescapavel", ix + 146, top + 75, d.caixa(f"{k}.inescapavel"), 8)
    f.rotulo(ix + 157, top + 81.5, "INESCAPÁVEL", 5.8)
    f.caixa_marcar(f"{k}.certeiro", ix + 196, top + 75, d.caixa(f"{k}.certeiro"), 8)
    f.rotulo(ix + 207, top + 81.5, "CERTEIRO", 5.8)

    def lista(tipo, qtd):
        itens = []
        for i in range(1, qtd + 1):
            nome = d(f"{k}.{tipo}.{i}")
            if nome:
                peso = d(f"{k}.{tipo}.{i}.peso")
                itens.append(f"{nome} ({peso.lower()})" if peso else nome)
        return "\n".join(itens)
    meio = (iw - 6) / 2
    f.campo(f"{k}.melhorias", ix, top + 99, meio, 34, lista("melhoria", 4), "MELHORIAS", multi=True, tam=6.8, minimo=4.8,
            anexo=f"Feitiço {n:02d} · melhorias")
    f.campo(f"{k}.restricoes", ix + meio + 6, top + 99, meio, 34, lista("restricao", 2), "RESTRIÇÕES", multi=True,
            tam=6.8, minimo=4.8)
    f.campo(f"{k}.descricao", ix, top + 145, iw, h - 145 - 26, d(f"{k}.descricao"), "COMO É", multi=True, tam=7.2,
            minimo=4.8, anexo=f"Feitiço {n:02d} · {d(f'{k}.nome')}")
    f.campo(f"{k}.conta", ix, top + h - 21, iw, 11, d(f"{k}.conta"), tam=6.2)
    _ = t


def pag_feiticos(f: Folha, d: Dados, primeiro: int):
    cw = (CW - 12) / 2
    ch = (842 - 92 - 26 - 2 * 10) / 3
    for i in range(6):
        col, row = i % 2, i // 2
        _cartao_feitico(f, d, primeiro + i, M + col * (cw + 12), 92 + row * (ch + 10), cw, ch)


def pag_poderes(f: Folha, d: Dados):
    # TÉCNICA MÁXIMA
    top = 92
    f.painel(M, top, CW, 150, "TÉCNICA MÁXIMA", "AÇÃO COMPLETA  ·  1 POR CENA")
    x0 = M + 10
    for chave, rot, w in [("tecnica_maxima.nome", "NOME", 200), ("tecnica_maxima.forma", "FORMA", 100),
                          ("tecnica_maxima.pe", "PE", 60), ("tecnica_maxima.montagem", "MONTAGEM", 149)]:
        f.campo(chave, x0, top + 20, w, 15, d(chave), rot, tam=8.5, destaque=chave == "tecnica_maxima.pe")
        x0 += w + 6
    x0 = M + 10
    for slug, rot in [("dano", "DANO"), ("cura", "CURA"), ("pv", "PV TEMP."), ("sem_dano", "SEM DANO")]:
        f.caixa_marcar(f"tecnica_maxima.{slug}", x0, top + 47, d.caixa(f"tecnica_maxima.{slug}"), 8)
        f.rotulo(x0 + 11, top + 53.5, rot, 6)
        x0 += 58
    for chave, rot in [("tecnica_maxima.dados_dano", "DADOS · DANO"), ("tecnica_maxima.dados_cura", "DADOS · CURA"),
                       ("tecnica_maxima.dados_pv", "DADOS · PV")]:
        f.campo(chave, x0, top + 45, 90, 13, d(chave), rot, tam=7.4)
        x0 += 96
    mw = (CW - 20 - 18) / 4
    for i in range(4):
        f.campo(f"tecnica_maxima.melhoria.{i + 1}", M + 10 + i * (mw + 6), top + 74, mw, 13,
                d(f"tecnica_maxima.melhoria.{i + 1}"), "MELHORIAS (ATÉ 4)" if i == 0 else None, tam=7.2)
    f.campo("tecnica_maxima.descricao", M + 10, top + 100, CW - 20, 42, d("tecnica_maxima.descricao"), "COMO É",
            multi=True, tam=7.2)

    # EXPANSÃO DE DOMÍNIO
    top = 254
    f.painel(M, top, CW, 232, "EXPANSÃO DE DOMÍNIO", "ABRIR: AÇÃO COMPLETA E SELO")
    x0 = M + 10
    for chave, rot, w in [("dominio.degrau", "DEGRAU", 100), ("dominio.nome", "NOME DO DOMÍNIO", 205),
                          ("dominio.refino", "REFINO", 40), ("dominio.custa", "CUSTA", 60), ("dominio.na_corrida", "NA CORRIDA", 96)]:
        f.campo(chave, x0, top + 20, w, 15, d(chave), rot, tam=8)
        x0 += w + 6
    f.campo("dominio.requisito", M + 10, top + 48, CW - 20, 13, d("dominio.requisito"), "REQUISITO", tam=7)
    cols = [("pe", "PE", 40), ("dura", "DURA", 70), ("raio", "RAIO", 66), ("desconto", "DESCONTO", 60),
            ("barreira", "BARREIRA", 100), ("acerto", "ACERTO", 80)]
    x0 = M + 90
    for _, rot, w in cols:
        f.rotulo(x0, top + 76, rot)
        x0 += w + 4
    for i, (slug, nome) in enumerate([("incompleta", "INCOMPLETA"), ("completa", "COMPLETA"), ("sem_barreira", "SEM BARREIRAS")]):
        tt = top + 80 + i * 17
        f.texto(M + 12, tt + 9.5, nome, 7.2, "OswSB", f.t.acento)
        x0 = M + 90
        for c_, _, w in cols:
            f.campo(f"dominio.{slug}.{c_}", x0, tt, w, 13, d(f"dominio.{slug}.{c_}"), tam=7)
            x0 += w + 4
    tt = top + 140
    terco = (CW - 20 - 12) / 3
    for i, (chave, rot) in enumerate([("dominio.acerto", "ACERTO"), ("dominio.efeito", "EFEITO"),
                                      ("dominio.descricao", "DESCRIÇÃO DO DOMÍNIO")]):
        f.campo(chave, M + 10 + i * (terco + 6), tt + 8, terco, 76, d(chave), rot, multi=True, tam=7, minimo=4.8)

    # LIBERAÇÕES MÁXIMAS
    top = 498
    f.painel(M, top, CW, 156, "LIBERAÇÕES MÁXIMAS", "RODADA INTEIRA")
    terco = (CW - 20 - 16) / 3
    for i in range(3):
        n = i + 1
        k = f"liberacao.{n}"
        x = M + 10 + i * (terco + 8)
        f.campo(f"{k}.nome", x, top + 20, terco - 40, 14, d(f"{k}.nome"), f"LIBERAÇÃO {n}", tam=8)
        f.campo(f"{k}.classe", x + terco - 34, top + 20, 34, 14, d(f"{k}.classe"), "CLASSE", tam=8, destaque=True)
        meio = (terco - 6) / 2
        for j, (slug, rot) in enumerate([("forma", "FORMA"), ("acao", "AÇÃO"), ("dano", "DANO"), ("pe", "PE")]):
            col, lin = j % 2, j // 2
            f.campo(f"{k}.{slug}", x + col * (meio + 6), top + 47 + lin * 25, meio, 13, d(f"{k}.{slug}"), rot, tam=7)
        mods = [f"Alcance: {d(f'{k}.alcance')}" if d.cheio(f"{k}.alcance") else ""]
        for tipo, rot, qtd in (("melhoria", "Melhorias", 4), ("restricao", "Restrições", 2)):
            nomes = [d(f"{k}.{tipo}.{j}") + (f" ({d(f'{k}.{tipo}.{j}.peso').lower()})" if d.cheio(f"{k}.{tipo}.{j}.peso") else "")
                     for j in range(1, qtd + 1) if d.cheio(f"{k}.{tipo}.{j}")]
            mods.append(f"{rot}: {', '.join(nomes)}" if nomes else "")
        como = "\n".join(x for x in [d(f"{k}.descricao"), *mods] if x)
        f.campo(f"{k}.descricao", x, top + 99, terco, 49, como, "COMO É", multi=True, tam=7, minimo=4.8,
                anexo=f"Liberação {n} · {d(f'{k}.nome')}")

    # PACTOS
    top = 666
    f.painel(M, top, CW, 148, "PACTOS", ("VAGAS " + d("pacto.vagas")).upper())
    terco = (CW - 20 - 16) / 3
    for i in range(3):
        n = i + 1
        k = f"pacto.{n}"
        x = M + 10 + i * (terco + 8)
        f.campo(f"{k}.nome", x, top + 20, terco, 13, d(f"{k}.nome"), f"PACTO {n}", tam=7.8)
        meio = (terco - 6) / 2
        f.campo(f"{k}.tipo", x, top + 45, meio, 12, d(f"{k}.tipo"), "TIPO", tam=7)
        f.campo(f"{k}.alvo", x + meio + 6, top + 45, meio, 12, d(f"{k}.alvo"), "COM QUEM", tam=7)
        f.campo(f"{k}.dou", x, top + 69, meio, 30, d(f"{k}.dou"), "O QUE EU DOU", multi=True, tam=6.6, minimo=4.6)
        f.campo(f"{k}.recebo", x + meio + 6, top + 69, meio, 30, d(f"{k}.recebo"), "O QUE EU RECEBO", multi=True, tam=6.6,
                minimo=4.6)
        f.campo(f"{k}.clausula", x, top + 110, terco, 30, d(f"{k}.clausula"), "CLÁUSULA", multi=True, tam=6.6, minimo=4.6)


def pag_perfil(f: Folha, d: Dados):
    t = f.t
    top = 92
    f.painel(M, top, CW, 196, "APARÊNCIA")
    # retrato (a ficha guarda a foto dentro da célula, e ela não sai na leitura: fica o espaço)
    rx, rt, rw, rh = M + 10, top + 16, 122, 170
    f._caixa(rx, rt, rw, rh, t.campo, t.linha, corte=12)
    f.texto(rx + rw / 2, rt + rh / 2 - 4, "RETRATO", 8, "OswM", t.rotulo, centro=True)
    f.texto(rx + rw / 2, rt + rh / 2 + 16, "顔", 18, "Yuji", t.rotulo, centro=True)
    x0 = rx + rw + 12
    largura = M + CW - 10 - x0
    terco = (largura - 12) / 3
    for i, (chave, rot) in enumerate([("pessoal.idade", "IDADE"), ("pessoal.altura", "ALTURA"), ("pessoal.genero", "GÊNERO"),
                                      ("pessoal.olhos", "OLHOS"), ("pessoal.cabelo", "CABELO"), ("pessoal.pele", "PELE")]):
        col, row = i % 3, i // 3
        f.campo(chave, x0 + col * (terco + 6), top + 20 + row * 27, terco, 14, d(chave), rot, tam=8)
    f.campo("pessoal.traco", x0, top + 74, largura, 14, d("pessoal.traco"), "TRAÇO", tam=7.6)
    f.campo("pessoal.aparencia", x0, top + 100, largura, 44, d("pessoal.aparencia"), "APARÊNCIA", multi=True, tam=7)
    f.campo("pessoal.cicatrizes", x0, top + 156, largura, 30, d("pessoal.cicatrizes"), "CICATRIZES", multi=True, tam=7)

    # PERSONALIDADE e HISTÓRIA
    top = 300
    wl = (CW - 12) / 2
    f.painel(M, top, wl, 182, "PERSONALIDADE E LAÇOS")
    f.campo("pessoal.personalidade", M + 10, top + 20, wl - 20, 70, d("pessoal.personalidade"), "PERSONALIDADE",
            multi=True, tam=7)
    f.campo("pessoal.lacos", M + 10, top + 104, wl - 20, 70, d("pessoal.lacos"), "LAÇOS E ANOTAÇÕES", multi=True, tam=7)
    f.painel(M + wl + 12, top, wl, 182, "HISTÓRIA")
    f.campo("pessoal.historia", M + wl + 22, top + 20, wl - 20, 154, d("pessoal.historia"), "HISTÓRIA E MOTIVAÇÃO",
            multi=True, tam=7, minimo=4.6)

    # ORIGEM
    top = 494
    f.painel(M, top, CW, 74, "ORIGEM", d("origem.rota").upper()[:90])
    x0 = M + 10
    for chave, rot, w in [("origem", "ORIGEM", 96), ("origem.marcante", "MARCANTE", 136), ("origem.menor_1", "MENOR 1", 136),
                          ("origem.menor_2", "MENOR 2", 133)]:
        f.campo(chave, x0, top + 20, w, 14, d(chave), rot, tam=7.8)
        x0 += w + 6
    meio = (CW - 26) / 2
    f.campo("pessoal.legados", M + 10, top + 47, meio, 18, d("pessoal.legados"), "LEGADOS DE HISTÓRIA", multi=True, tam=7)
    f.campo("treino_em_armas", M + 16 + meio, top + 47, meio, 18, _treinos(d), "TREINO EM ARMAS", multi=True, tam=6.8,
            minimo=4.6)

    # EQUIPAMENTO
    top = 580
    f.painel(M, top, CW, 234, "EQUIPAMENTO", f"CARGA {d('carga')}".upper())
    cols = [("nome", "EQUIPÁVEL", 120), ("quantidade", "QTD.", 26), ("categoria", "CATEGORIA", 74), ("dado", "DADO", 34),
            ("propriedades", "PROPRIEDADES", 174), ("volume", "VOL.", 30), ("desgaste", "DESGASTE", 45)]
    x0 = M + 10
    for _, rot, w in cols:
        f.rotulo(x0, top + 17, rot)
        x0 += w + 4
    equipaveis = _equipaveis(d, [slug for slug, _, _ in cols])
    for n in range(1, 9):
        linha = equipaveis[n - 1] if n <= len(equipaveis) else {}
        x0 = M + 10
        for slug, _, w in cols:
            f.campo(f"equipavel.slot.{n}.{slug}", x0, top + 20 + (n - 1) * 15, w, 12, linha.get(slug, ""), tam=6.8)
            x0 += w + 4
    if len(equipaveis) > 8:
        f.anexo.append(("Equipáveis (continuação)", "\n".join(
            " · ".join(x for x in (e["nome"], e.get("quantidade") and f"x{e['quantidade']}", e.get("categoria"), e.get("dado"),
                                   e.get("propriedades")) if x) for e in equipaveis[8:])))
    tt = top + 20 + 8 * 15 + 12
    f.texto(M + 10, tt, "ITENS", 7.6, "OswSB")
    f.campo("ienes.saldo", M + CW - 130, tt - 10, 120, 13, _ienes(d("ienes.saldo")), "IENES", tam=8, destaque=True)
    itens = _itens(d)
    cw = (CW - 30) / 2
    for i in range(10):
        col, row = divmod(i, 5)
        it = itens[i] if i < len(itens) else ("", "")
        x = M + 10 + col * (cw + 10)
        f.campo(f"item.slot.{i + 1}.nome", x, tt + 6 + row * 15, cw - 40, 12, it[0], tam=6.8)
        f.campo(f"item.slot.{i + 1}.quantidade", x + cw - 36, tt + 6 + row * 15, 36, 12, it[1], tam=6.8)
    if len(itens) > 10:
        f.anexo.append(("Itens (continuação)", "\n".join(f"{nome} · x{qtd}" if qtd else nome for nome, qtd in itens[10:])))
    efeitos = _efeitos(d)
    if efeitos:
        f.anexo.append(("Efeitos na ficha", "\n".join(efeitos)))


def _equipaveis(d: Dados, colunas):
    saida = []
    for pref, n in (("equipavel", 8), ("equipavel_livre", 6)):
        for i in range(1, n + 1):
            if d.cheio(f"{pref}.{i}.nome"):
                saida.append({c: d(f"{pref}.{i}.{c}") for c in colunas})
    return saida


def _efeitos(d: Dados):
    """Os efeitos (buffs e debuffs) que a pessoa escreveu na ficha, ligados ou não."""
    linhas = []
    for i in range(1, 31):
        if not d.cheio(f"efeito.{i}.fonte", f"efeito.{i}.como", f"efeito.{i}.valor"):
            continue
        partes = [d(f"efeito.{i}.fonte"), d(f"efeito.{i}.tipo_de_fonte"), d(f"efeito.{i}.como"), d(f"efeito.{i}.valor"),
                  d(f"efeito.{i}.caixa")]
        estado = "ligado" if d.caixa(f"efeito.{i}.ligado") else "desligado"
        linhas.append(" · ".join(x for x in partes if x and x != "—") + f" ({estado})")
    return linhas


def _ienes(v):
    try:
        n = int(str(v).replace(".", ""))
        return f"¥ {n:,}".replace(",", ".")
    except ValueError:
        return v


def _itens(d: Dados):
    saida = []
    for pref, n in (("item", 12), ("item_livre", 20)):
        for i in range(1, n + 1):
            if d.cheio(f"{pref}.{i}.nome"):
                saida.append((d(f"{pref}.{i}.nome"), d(f"{pref}.{i}.quantidade")))
    return saida


def _treinos(d: Dados):
    nomes = []
    for k, v in d.d.items():
        if k.startswith(("treino_grupo.", "treino_arma.")) and v in (1, True, "1"):
            nomes.append(k.split(".", 1)[1].replace("_", " ").capitalize())
    return ", ".join(nomes)


# ── montagem ──────────────────────────────────────────────────────────────────────────────────────

def _vazios(dados: dict) -> dict:
    """A planilha preenche padrão (forma Projétil, classe 1, ação Padrão) em espaço que ninguém usou.
    No PDF, espaço sem nome fica em branco."""
    d = dict(dados)

    def cheio(k):
        v = d.get(k)
        return v not in (None, "", "—", "-")

    def zera(pref):
        for k in [k for k in d if k.startswith(pref)]:
            d[k] = ""
    for n in range(1, 37):
        if not (cheio(f"feitico.{n}.nome") or cheio(f"feitico.{n}.descricao")):
            zera(f"feitico.{n}.")
    for n in range(1, 8):
        if not cheio(f"classe0.{n}.nome"):
            zera(f"classe0.{n}.")
    for n in range(1, 4):
        if not cheio(f"liberacao.{n}.nome"):
            zera(f"liberacao.{n}.")
        if not cheio(f"pacto.{n}.nome"):
            zera(f"pacto.{n}.")
    if not cheio("tecnica_maxima.nome"):
        zera("tecnica_maxima.")
    if not (cheio("dominio.nome") or cheio("dominio.degrau")):
        zera("dominio.")
    for n in range(1, 13):
        if not cheio(f"aptidao.{n}.nome"):
            zera(f"aptidao.{n}.")
    return d


def _feitico_cheio(d: Dados, n):
    return d.cheio(f"feitico.{n}.nome", f"feitico.{n}.descricao")


def pag_anexo(f: Folha, itens: list[tuple[str, str]]):
    """Uma página de anexo; devolve o que sobrou pra próxima."""
    top, fim = 92, H - 30
    largura = CW - 20
    while itens:
        titulo, texto = itens[0]
        linhas = []
        for par in texto.split("\n"):
            linhas += simpleSplit(par, "Helvetica", 7.2, largura - 5) or [""]
        h_campo = len(linhas) * 7.2 * 1.2 + 6
        h = h_campo + 26
        if top + h > fim and top > 92:
            break
        f.painel(M, top, CW, h, titulo.upper()[:80])
        f.campo(f"anexo.{titulo}", M + 10, top + 16, largura, h_campo, texto, multi=True, tam=7.2, minimo=7.2)
        top += h + 16
        itens.pop(0)
    return itens


def _montar(d: Dados, tema: Tema, kanji: str, link: str, total_anexo: int) -> tuple[bytes, Folha]:
    f = Folha(tema)
    paginas = [
        ("CICLO MALDITO", "FICHA DE PERSONAGEM", "呪術師", lambda: pag_principal(f, d)),
        ("HABILIDADES", "MARCOS  ·  CAMINHO  ·  TRILHA  ·  APTIDÕES", "技能", lambda: pag_habilidades(f, d)),
        ("TÉCNICA", "FUNDAMENTO  ·  FAMÍLIAS  ·  TALENTOS  ·  CLASSE 0", "術式", lambda: pag_tecnica(f, d)),
        ("REPERTÓRIO", "FEITIÇOS 01 A 06", "術式", lambda: pag_feiticos(f, d, 1)),
        ("REPERTÓRIO", "FEITIÇOS 07 A 12", "術式", lambda: pag_feiticos(f, d, 7)),
    ]
    for ini in range(13, 37, 6):  # páginas extras só com feitiço preenchido
        if any(_feitico_cheio(d, n) for n in range(ini, ini + 6)):
            paginas.append(("REPERTÓRIO", f"FEITIÇOS {ini:02d} A {ini + 5:02d}", "術式",
                            (lambda i=ini: pag_feiticos(f, d, i))))
    paginas += [
        ("PODERES AVANÇADOS", "TÉCNICA MÁXIMA  ·  EXPANSÃO DE DOMÍNIO  ·  LIBERAÇÃO  ·  PACTOS", "領域展開", lambda: pag_poderes(f, d)),
        ("PERFIL", "APARÊNCIA  ·  HISTÓRIA  ·  ORIGEM  ·  EQUIPAMENTO", "人物", lambda: pag_perfil(f, d)),
    ]
    total = len(paginas) + total_anexo
    for i, (tit, sub, kj, desenha) in enumerate(paginas, 1):
        f.fundo(tit, sub, kj, kanji, i, total)
        desenha()
        f.proxima()
    # anexo: o texto inteiro do que não coube no lugar dele
    restante, n, usadas = list(f.anexo), len(paginas), 0
    while restante:
        n += 1
        usadas += 1
        f.fundo("ANEXO", "TEXTO INTEIRO DO QUE NÃO COUBE NO LUGAR", "付録", kanji, n, max(total, n))
        restante = pag_anexo(f, restante)
        f.proxima()
    f.paginas_anexo = usadas
    nome = d("nome") or "personagem"
    f.c.setTitle(f"Ficha · {nome}")
    f.c.setAuthor("Guias do Ciclo")
    f.c.setSubject(f"Ciclo Maldito · ficha de personagem · paleta {tema.nome}")
    f.c.setKeywords(f"ciclo-maldito-ficha; planilha={link}" if link else "ciclo-maldito-ficha")
    f.c.setCreator("Guias do Ciclo · ficha em PDF")
    f.c.save()
    return f.buf.getvalue(), f


def _acabamento(pdf: bytes, centrar: set[str]) -> bytes:
    """Ajusta a aparência dos campos de uma linha: texto no meio da altura e, nos curtos, no meio da largura.
    Também grava o tamanho de fonte exato no /DA (o reportlab arredonda pra inteiro) e o /Q de alinhamento."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, NumberObject, TextStringObject
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    feitos = set()
    for pagina in w.pages:
        for ref in pagina.get("/Annots") or []:
            a = ref.get_object()
            if a.get("/FT") != "/Tx":
                continue
            nome = str(a.get("/T", ""))
            valor = str(a.get("/V", ""))
            multi = int(a.get("/Ff", 0)) & 4096
            ap = a["/AP"]["/N"]
            st = ap.get_object()
            dado = st.get_data().decode("latin-1")
            m = re.search(r"/(\w+) ([\d.]+) Tf", dado)
            if m:
                fs = float(m.group(2))
                a[NameObject("/DA")] = TextStringObject(re.sub(r"/(\w+) \d+ Tf", f"/\\1 {fs:g} Tf", str(a.get("/DA", ""))))
            if multi or not valor or not m:
                continue
            x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
            larg, alt = x1 - x0, y1 - y0
            centro = nome in centrar
            if centro:
                a[NameObject("/Q")] = NumberObject(1)
            chave = (ap.idnum if hasattr(ap, "idnum") else id(st), centro)
            if chave in feitos:
                continue
            feitos.add(chave)
            tx = (larg - pdfmetrics.stringWidth(valor, "Helvetica", fs)) / 2 if centro else 2
            ty = (alt - fs * 0.70) / 2
            dado = re.sub(r"1 0 0 1 [\d.\-]+ [\d.\-]+ Tm", f"1 0 0 1 {tx:.2f} {ty:.2f} Tm", dado, count=1)
            st.set_data(dado.encode("latin-1"))
    saida = io.BytesIO()
    w.write(saida)
    return saida.getvalue()


def gerar(dados: dict, extras: dict, link: str = "", paleta: str | None = None) -> bytes:
    d = Dados(_vazios(dados), extras)
    tema = Tema(paleta if paleta is not None else extras.get("paleta"))
    kanji = extras.get("kanji", "")
    pdf, f = _montar(d, tema, kanji, link, 0)
    if f.paginas_anexo:  # segunda passada, agora com o total de páginas certo no rodapé
        pdf, f = _montar(d, tema, kanji, link, f.paginas_anexo)
    return _acabamento(pdf, f.centrar)
