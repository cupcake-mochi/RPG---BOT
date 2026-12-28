"""Ficha preenchível em A4 com páginas dimensionadas pelo conteúdo da planilha."""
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
        self.linha = _mix(T, P, 0.34)                       # contorno dos painéis
        self.campo = _mix(P, preto, 0.35) if self.escuro else _mix(P, branco, 0.78)
        self.campo_borda = _mix(A, P, 0.36 if self.escuro else 0.43)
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
        self.estilos={}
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
    def fundo(self, titulo, subtitulo, kanji_sub, kanji_nome, n, total):
        c, t = self.c, self.t
        c.bookmarkPage("folha_%d" % n)
        indice=titulo.title() if titulo not in ("HABILIDADES","REPERTÓRIO","ARTES AVANÇADAS") else titulo.title()+"   /   "+subtitulo.title()
        c.addOutlineEntry(f"{n:02d}   {indice}", "folha_%d" % n, level=0)
        c.setFillColor(_col(t.fundo))
        c.rect(0, 0, W, H, fill=1, stroke=0)
        # Faixa de ondas seigaiha gravada no papel.
        def ondas(x0, x1, y0, linhas, passo, cor, traco):
            c.setLineWidth(traco)
            c.setStrokeColor(_col(cor))
            for r in range(linhas):
                y = y0 - r * passo * .48
                x = x0 - (r % 2) * passo
                while x <= x1:
                    for pct in (1, .78, .56, .34):
                        a = passo * pct
                        c.arc(x-a, y-a, x+a, y+a, 0, 180)
                    x += passo * 2
        c.saveState()
        p = c.beginPath()
        p.rect(0, 22, W, H-94)
        c.clipPath(p, stroke=0)
        ondas(-4, W+22, H-114, 26, 58, _mix(t.fundo, t.acento, .080), .55)
        c.restoreState()

        # Tinta, selo circular e título. Mantém as três cores do jogador.
        fundo = _mix(t.aba, t.acento, .24) if not t.escuro else _mix(t.fundo, t.acento, .23)
        claro = (1, .984, .94)
        if _contraste(fundo, claro) < 5:
            fundo = _mix(fundo, (0,0,0), .5)
        cobre = (.906, .722, .456)
        c.setFillColor(_col(fundo))
        c.rect(0, H-72, W, 72, stroke=0, fill=1)
        c.saveState()
        p = c.beginPath()
        p.moveTo(W*.43,H+1)
        p.lineTo(W,H+1)
        p.lineTo(W,H-72)
        p.lineTo(W*.55,H-72)
        p.close()
        c.clipPath(p, stroke=0)
        c.setFillColor(_col(_mix(fundo,t.acento,.36)))
        c.rect(0,H-72,W,72,stroke=0,fill=1)
        ondas(W*.4,W+28,H-22,8,22,_mix(fundo,t.acento,.67),.52)
        c.restoreState()
        c.setFillColor(_col(t.acento))
        c.rect(0,H-74,W,2,stroke=0,fill=1)
        cx, cy = M+23, H-36
        c.setLineCap(1)
        c.setStrokeColor(_col(cobre))
        c.setLineWidth(1.25)
        c.arc(cx-22,cy-22,cx+22,cy+22,18,318)
        c.setLineWidth(.6)
        c.arc(cx-19.7,cy-19.7,cx+19.7,cy+19.7,71,303)
        for a in (0,120,240):
            ang=math.radians(a)
            self.losango(cx+22*math.cos(ang)-1.6,36-22*math.sin(ang)-1.6,3.2,cobre)
        self.texto(cx,43,"呪",22,"Yuji",claro,centro=True)
        self.texto(M+58,18,"C I C L O   M A L D I T O" if n!=1 else "F I C H A   D E   P E R S O N A G E M",7.2,"OswM",cobre)
        self.texto(M+57,44,titulo,22 if len(titulo)>14 else 24,"OswSB",claro)
        self.texto(M+58,59,subtitulo,8.2,"Osw",claro)
        nome = self.titular or "Ciclo Maldito"
        y = 33 if kanji_nome else 40
        tam = min(19, 197*19/max(1,pdfmetrics.stringWidth(nome,"OswM",19)))
        self.texto(W-M,y,nome,tam,"OswM",claro,direita=True)
        if kanji_nome:
            tam = min(12,196*12/max(1,pdfmetrics.stringWidth(kanji_nome,"Yuji",12)))
            self.texto(W-M,53,kanji_nome,tam,"Yuji",cobre,direita=True)
        # Rodapé com navegação interna, inclusive nos leitores sem painel de marcadores.
        links = self.indice
        x=M
        for rotulo, pagina in links:
            w = pdfmetrics.stringWidth(rotulo,"OswM",7.3)
            realce = pagina <= n < min((j for _, j in links if j>pagina),default=total+1)
            self.texto(x,832,rotulo,7.3,"OswM",t.acento if realce else t.rotulo)
            if realce:
                c.setFillColor(_col(t.acento))
                c.rect(x,6,w,1.2,stroke=0,fill=1)
            c.linkRect("", "folha_%d" % pagina,(x-2,4,x+w+3,19),relative=0,thickness=0)
            x+=w+16
        self.texto(W-M,832,f"{n:02d} / {total:02d}",8.1,"OswSB",t.texto,direita=True)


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
        c.drawPath(forma(2.1, -2.1), fill=1, stroke=0)
        c.setFillColor(_col(t.painel))
        c.setStrokeColor(_col(t.linha))
        c.setLineWidth(.74)
        c.drawPath(forma(), fill=1, stroke=1)
        # aba
        c.setFont("OswM", 9.1)
        lw = pdfmetrics.stringWidth(titulo, "OswM", 9.1) + 20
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
            c.setFont("OswM", 6.8)
            c.setFillColor(_col(t.rotulo))
            c.drawRightString(x + w - 8, self.y(top) - 9, direita)

    def rotulo(self, x, top, texto, tam=6.4, cor=None, fonte="OswM"):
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
        if nome in self.estilos:
            tam_f,texto_f,cortou=tam,texto,False
        else:
            tam_f, texto_f, cortou = self._ajusta(texto, w, h, multi, tam, minimo)
        if multi and not texto and h>48:
            self.c.saveState()
            self.c.setStrokeColor(_col(_mix(t.campo,t.campo_borda,.39)))
            self.c.setLineWidth(.35)
            for linha in range(17,int(h)-5,17):
                self.c.line(x+5,self.y(top+linha),x+w-6,self.y(top+linha))
            self.c.restoreState()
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

    @staticmethod
    def linhas(texto, largura, tam):
        # Não deixar links ou palavras sem espaços ultrapassarem o campo.
        ret=[]
        for p in texto.split("\n"):
            for linha in simpleSplit(p,"Helvetica",tam,largura) or [""]:
                if len(linha)*tam > largura and pdfmetrics.stringWidth(linha,"Helvetica",tam)>largura:
                    pedaco, px = [], 0
                    for ch in linha:
                        novo=pdfmetrics.stringWidth(ch,"Helvetica",tam)
                        if px+novo>largura and pedaco:
                            ret.append("".join(pedaco))
                            pedaco,px=[],0
                        pedaco.append(ch)
                        px+=novo
                    linha="".join(pedaco)
                ret.append(linha)
        return ret

    def _ajusta(self, texto, w, h, multi, tam, minimo):
        largura=max(1,w-7)
        if not texto:
            return tam,"",False
        if not multi:
            texto=texto.replace("\n"," · ")
            minimo = min(minimo or 5.2, h-4)
            t_=min(tam,max(5.5,h-4))
            while t_>minimo and pdfmetrics.stringWidth(texto,"Helvetica",t_)>largura:
                t_=max(minimo,t_-.25)
            if pdfmetrics.stringWidth(texto,"Helvetica",t_)>largura:
                linhas=self.linhas(texto,max(2,largura-2*t_),t_)
                return t_,linhas[0].rstrip()+"...",True
            return t_,texto,False
        t_=tam
        minimo=min(minimo or 6.0,t_)
        while True:
            linhas=self.linhas(texto,largura,t_)
            cabe=max(1, int((h-6)/(1.22*t_)))
            if len(linhas)<=cabe:
                return t_, "\n".join(linhas),False
            if t_<=minimo:
                aviso="(continua no anexo)"
                if pdfmetrics.stringWidth(aviso,"Helvetica",t_)>largura:
                    aviso="(anexo)"
                return t_,"\n".join(linhas[:cabe-1]+[aviso]),True
            t_=max(minimo,t_-.25)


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
        return any(self(k).strip() not in ("", "—","-","–") for k in chaves)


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


def _marcos(f: Folha, d: Dados):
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


def _blocos_hab(d):
    for n in range(1,13):
        k=f"aptidao.{n}"
        if not d.cheio(k+".nome", k+".efeito", k+".texto"):
            continue
        partes = list(dict.fromkeys(d(k+"."+s) for s in ("efeito","texto") if d.cheio(k+"."+s)))
        for s, rot in [("requisito","Requisito"),("escala","Escala")]:
            if d.cheio(k+"."+s):
                partes.append(rot + ": " + d(k+"."+s))
        yield (k, f"APTIDÃO  {n:02d}", d(k+".nome"), d(k+".categoria"), "\n".join(partes))
    for lado in ("caminho", "trilha"):
        for i,entrada in enumerate(d.e.get("habilidades",{}).get(lado, []), 1):
            if entrada.get("alcancado") and (entrada.get("nome") or entrada.get("texto")):
                yield (f"hab.{lado}.{i}",lado.upper()+"   ·   "+str(entrada.get("nivel","")).upper(),
                       entrada.get("nome",""), d(lado), entrada.get("texto",""))


def _paragrafos(conteudo,fonte):
    """Quebra as linhas com a largura da fonte que será impressa."""
    linhas=[]
    for p in limpa(conteudo).split("\n"):
        titulo=bool(re.fullmatch(r"[a-zA-ZÀ-ÿ][^.,:;·!?]{0,50}",p))
        prefixo=re.match(r"^([^.:·,]{1,30}\. |[^.·]{2,77} · )",p)
        inicio=p if titulo else prefixo[0] if prefixo else ""
        margem=pdfmetrics.stringWidth(inicio,"Helvetica-Bold",fonte)-pdfmetrics.stringWidth(inicio,"Helvetica",fonte)
        for j,l in enumerate(Folha.linhas(p,CW-36-max(margem,0),fonte)):
            negrito=(len(inicio) if not j and l.startswith(inicio.rstrip()) else 0)
            linhas.append((l,negrito,not j,titulo))
    return linhas


def _fluxo(blocos, inicio=92, fonte=9.35):
    """Mantém as habilidades curtas juntas e evita separar um subtítulo do seu texto."""
    paginas=[[]]
    top=inicio
    for k,rot,nome,cat,conteudo in blocos:
        linhas=_paragrafos(conteudo,fonte)
        parte=1
        while linhas:
            margem=34 if nome and parte==1 else 14
            alturas=[0.]
            for j,(_,_,parag,titulo) in enumerate(linhas):
                espaco=(5 if titulo else 2.4) if j and parag else 0
                alturas.append(alturas[-1]+fonte*1.255+espaco)
            teto=814-top-margem-21
            qtd=sum(a<=teto for a in alturas[1:])
            if qtd<min(6,len(linhas)) or (len(linhas)<=22 and len(linhas)>qtd and top>92):
                paginas.append([])
                top=92
                continue
            if qtd<len(linhas):
                qtd=min(qtd,len(linhas)-min(5,len(linhas)//3))
                for j in range(qtd,max(3,qtd-7),-1):
                    if linhas[j][3]:
                        qtd=j
                        break
                for j in range(qtd,max(3,qtd-9),-1):
                    if linhas[j][2] and not linhas[j-1][3]:
                        qtd=j
                        break
                while qtd>1 and linhas[qtd-1][3]:
                    qtd-=1
            campo=math.ceil(alturas[qtd])+10
            altura=campo+margem+10
            paginas[-1].append((k,rot,nome,cat,linhas[:qtd],parte,top,altura,margem,campo,fonte))
            linhas=linhas[qtd:]
            top+=altura+16
            parte+=1
    return paginas


def _desenha_fluxo(f, grupos):
    for k,rot,nome,cat,conteudo,parte,top,altura,margem,campo,fonte in grupos:
        titulo=rot if parte==1 else f"{rot}   /   {nome[:53]}   ·   CONTINUAÇÃO"
        apt=k.startswith("aptidao.")
        f.painel(M,top,CW,altura,titulo,cat.upper()[:42] if not apt and parte==1 else "")
        if nome and parte==1:
            f.campo(k+".nome",M+10,top+12,CW-(119 if apt else 20),16,nome,tam=10)
            if apt:
                f.campo(k+".categoria",M+CW-103,top+12,93,16,cat,tam=8.6,centro=True,destaque=True)
        chave = k + (".efeito" if apt else ".texto")
        if parte!=1:
            chave+=f".parte{parte}"
        f.estilos[chave]=(conteudo,fonte)
        f.campo(chave,M+10,top+margem,CW-20,campo,"\n".join(l[0] for l in conteudo),multi=True,tam=fonte,minimo=fonte)


def pag_habilidades(f,d,i,grupos):
    if not i:
        _marcos(f,d)
    _desenha_fluxo(f,grupos)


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
    f.painel(M, top, CW, 105, "FAMÍLIAS  ·  ORÇAMENTO  ·  REFINO", d("familia.contagem").upper())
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
    f.campo("refino.valor", x0, top + 81, 40, 14, d("refino.valor"), "REFINO", tam=8, destaque=True)
    f.caixa_marcar("refino.voto", x0 + 48, top + 84, d.caixa("refino.voto"), 8)
    f.rotulo(x0 + 59, top + 90.5, "VOTO DO INICIANTE", 5.8)
    x0 += 120
    for chave, rot, w in [("refino.cartas", "CARTAS USADAS", 60), ("refino.cobrir", "COBRIR-SE", 82),
                          ("refino.canalizar", "CANALIZAR", 120), ("refino.reacao", "REAÇÃO DE COBRIR-SE", 133)]:
        f.campo(chave, x0, top + 81, w, 14, d(chave), rot, tam=7.2)
        x0 += w + 6

def _paginas_tecnica(d):
    """Preserva a ordem e os números das cartas, inclusive espaços vazios na ficha."""
    talentos = [("talento", par) for par in enumerate(_talentos(d), 1)]
    zeros = [("classe0", n) for n in range(1, 8)
             if d.cheio(f"classe0.{n}.nome", f"classe0.{n}.descricao")]

    def pares(cartas):
        return [cartas[i:i+2] for i in range(0, len(cartas), 2)]

    # A primeira página também contém o fundamento e o refino.
    primeira, demais = 3, 5
    linhas = pares(talentos) + pares(zeros)
    sobra = len(linhas) - primeira
    if sobra > 0 and sobra % demais == 1 and len(talentos) % 2 and len(zeros) % 2:
        # Só misture as categorias se a dupla eliminar uma página.
        linhas = pares(talentos + zeros)
    paginas = [linhas[:primeira]]
    paginas.extend(linhas[j:j+demais] for j in range(primeira, len(linhas), demais))
    if len(paginas) > 1 and len(paginas[-1]) == 1:
        # Se ainda faltar espaço, leve também a dupla anterior para a continuação.
        paginas[-1].insert(0, paginas[-2].pop())
    return paginas


def _metricas_zero(d, n, largura):
    """Transfere dano e alcance para uma linha própria se o valor não couber."""
    k = f"classe0.{n}"
    def medida(campo):
        valor = limpa(d(k + "." + campo))
        return pdfmetrics.stringWidth(valor, "Helvetica", 7.6) + 8

    folga = largura - 18
    dano, alcance = max(36, medida("dano")), max(40, medida("alcance"))
    # Os rótulos de melhoria e restrição admitem a fonte compacta original.
    ajuste = max(medida("melhoria"), medida("restricao"))
    if dano + alcance + 2 * max(62, 8 + (ajuste - 8) * 6.2 / 7.6) <= folga:
        return False, dano, alcance
    soma = largura - 6
    w = max(50, min(soma - 50, soma * dano / (dano + alcance)))
    return True, w, soma - w


def _carta_zero(f, d, n, x, top, w, altura, alinhar=False):
    k = f"classe0.{n}"
    iw = w - 20
    nome = d(k + ".nome")
    f.painel(x, top, w, altura, f"CLASSE 0   /   {n:02d}")
    separar, dano, alcance = _metricas_zero(d, n, iw)
    if alinhar and not separar:
        separar = True
        dano = (iw - 6) / 2
        alcance = iw - 6 - dano
    meio = (iw - 6 if separar else iw - dano - alcance - 18) / 2
    ajustes = [("melhoria", "MELHORIA LEVE", meio), ("restricao", "RESTRIÇÃO LEVE", meio)]
    valores = [("dano", "DANO", dano), ("alcance", "ALCANCE", alcance)]
    linhas = [(20, [("nome", "NOME", iw - 82), ("forma", "FORMA", 76)])]
    if separar:
        linhas.extend([(46, ajustes), (72, valores)])
    else:
        linhas.append((48, ajustes + valores))
    desc = 76
    for dy, linha in linhas:
        px = x + 10
        for slug, rot, largura in linha:
            chave = k + "." + slug
            valor = d(chave)
            multi = separar and linha is valores and pdfmetrics.stringWidth(limpa(valor), "Helvetica", 7.3) > largura - 7
            h = 24 if multi else 15
            f.campo(chave, px, top + dy, largura, h, valor, rot, tam=8.6 if slug=="nome" else 7.6,
                    multi=multi, minimo=6.8 if multi else 6.2, anexo=f"Classe 0 {n:02d} · {rot} · {nome}")
            desc = max(desc, dy + h + 10)
            px += largura + 6
    f.campo(k + ".descricao", x + 10, top + desc, iw, altura - desc - 9, d(k + ".descricao"),
            "DESCRIÇÃO", multi=True, tam=8.5, minimo=7, anexo=f"Classe 0 {n:02d} · {nome}")


def _cartas_tecnica(f,d,linhas,primeira):
    if primeira:
        pag_tecnica(f,d)
    if not linhas:
        return
    top=390 if primeira else 92
    # Reserve mais altura para os efeitos escritos pelo jogador.
    disponivel=814-top-15*(len(linhas)-1)
    alturas = []
    largas = []
    for linha in linhas:
        iw = (CW + 14) / len(linha) - 34
        larga = any(tipo == "classe0" and _metricas_zero(d, elem, iw)[0] for tipo, elem in linha)
        largas.append(larga)
        alturas.append(130 if larga else max(108 if tipo == "classe0" else 110 for tipo, _ in linha))
    for i, linha in enumerate(linhas):
        if any(tipo == "talento" and len(elem[1]["texto"]) > 330 for tipo, elem in linha):
            alturas[i]+=min(84,max(0,disponivel-sum(alturas)))
    extra=max(0,disponivel-sum(alturas))/len(linhas)
    for idx, elementos in enumerate(linhas):
        altura=min(230,alturas[idx]+extra)
        w=(CW+14)/len(elementos)-14
        for j, (tipo, elem) in enumerate(elementos):
            x=M+j*(w+14)
            ix,iw=x+10,w-20
            if tipo=="talento":
                n,tal=elem
                k=f"talento.slot.{n}"
                f.painel(x,top,w,altura,f"TALENTO  {n:02d}",tal["tipo"])
                f.campo(k+".nome",ix,top+21,iw-56,16,tal["nome"],"NOME",tam=9.2)
                f.campo(k+".custo",ix+iw-50,top+21,50,16,tal["custo"],"CUSTO",destaque=True,tam=8.5)
                f.campo(k+".texto",ix,top+50,iw,altura-60,tal["texto"],"MECÂNICA E ESCOLHAS",multi=True,tam=8.6,
                        minimo=6.8,anexo=f"Talento {n:02d} · {tal['nome']}")
            else:
                _carta_zero(f, d, elem, x, top, w, altura, alinhar=largas[idx])
        top+=altura+15


def _talentos(d: Dados):
    saida = []
    for pref, n in (("talento", 5), ("talento_gratis", 9)):
        for i in range(1, n + 1):
            if d.cheio(f"{pref}.{i}.nome", f"{pref}.{i}.texto"):
                texto = d(f"{pref}.{i}.texto")
                mec = d(f"{pref}.{i}.mecanica")
                nome=d(f"{pref}.{i}.nome")
                nota=d.e.get("notas",{}).get(f"{pref}.{i}.texto","").strip()
                tipo=""
                personalizado=d.e.get("titulos_proprios",{}).get(f"{pref}.{i}.texto")
                if personalizado:
                    tipo,nome=nome.upper(),personalizado
                if nota:
                    texto=re.sub(r"(?im)^\s*(?:veja|ver|vide|ler|leia|olhe)\s+(?:a\s+)?not(?:a|inha)\s*[.!]?\s*$","",texto).strip()
                    if texto and len(texto)<=64 and "\n" not in texto and "próprio" in nome.casefold():
                        tipo,nome,texto=nome.upper(),texto,""
                corpo="\n".join(dict.fromkeys(x for x in (texto,nota,mec) if x and x not in ("—","-")))
                custo=d(f"{pref}.{i}.custo") or ("grátis" if pref=="talento_gratis" else "")
                saida.append({"nome":nome,"tipo":tipo,"custo":custo,"texto":corpo})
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
    f.campo(f"{k}.melhorias", ix, top + 99, meio, 41, lista("melhoria", 4), "MELHORIAS", multi=True, tam=7.6, minimo=6.4,
            anexo=f"Feitiço {n:02d} · melhorias")
    f.campo(f"{k}.restricoes", ix + meio + 6, top + 99, meio, 41, lista("restricao", 2), "RESTRIÇÕES", multi=True,
            tam=7.6, minimo=6.4)
    ampliacoes=d(k+".ampliacoes")
    desc=d(k+".descricao")
    disp=h-153-41
    passo=disp*(.5 if len(ampliacoes)>len(desc)*.65 else .68)
    f.campo(k+".descricao",ix,top+153,iw,passo,desc,"DESCRIÇÃO",multi=True,tam=8.8,
            minimo=7.2,anexo=f"Feitiço {n:02d} · {d(k+'.nome')}")
    f.campo(k+".ampliacoes",ix,top+167+passo,iw,disp-passo,ampliacoes,"AMPLIAÇÕES E VARIAÇÕES",multi=True,
            tam=8.4,minimo=7,anexo=f"Ampliações · {d(k+'.nome')}")
    f.campo(k+".conta",ix,top+h-22,iw,13,d(k+".conta"),tam=7.1)


def pag_feiticos(f,d,numeros):
    for i,n in enumerate(numeros):
        w=(CW-16)/2 if len(numeros)>1 else CW
        if i==2 and len(numeros)==3:
            w=CW
        _cartao_feitico(f,d,n,M+(i%2)*(w+16),92+(i//2)*369,w,353 if len(numeros)>2 else 482)


def _ativos(d,prefixo,n,campos):
    return [i for i in range(1,n+1) if d.cheio(*(f"{prefixo}.{i}.{s}" for s in campos.split()))]


def _partes_liberacao(d, n):
    k = f"liberacao.{n}"
    nome, descricao, preco = (d(k + "." + s) for s in ("nome", "descricao", "preco"))
    # Alguns jogadores também terminam a descrição com o preço escrito na caixa própria.
    if preco.strip() and preco.strip() in descricao:
        descricao = descricao.replace(preco.strip(), "", 1).strip()
    mods = []
    if d.cheio(k + ".alcance"):
        mods.append("Alcance: " + d(k + ".alcance"))
    for tipo, rot, qtd in (("melhoria", "Melhorias", 4), ("restricao", "Restrições", 2)):
        escolhas = []
        for j in range(1, qtd + 1):
            chave = f"{k}.{tipo}.{j}"
            if d.cheio(chave):
                peso = d(chave + ".peso").lower()
                escolhas.append(d(chave) + (f" ({peso})" if peso else ""))
        if escolhas:
            mods.append(rot + ": " + ", ".join(escolhas))
    mods.extend(d(f"{k}.{s}") for s in ("resumo", "conta") if d.cheio(f"{k}.{s}"))
    for s, rot in (("inescapavel", "Inescapável"), ("certeiro", "Certeiro")):
        if d.caixa(f"{k}.{s}"):
            mods.append(rot)
    corpo = "\n".join(v for v in (descricao, *mods) if v)
    return nome, corpo, preco


def _altura_texto(valor, largura, fonte=8.5):
    linhas = Folha.linhas(limpa(valor), largura - 7, fonte)
    return 7 + math.ceil(len(linhas) * fonte * 1.22)


def _largura_coluna(nums):
    return (CW - 20 - 8 * (len(nums) - 1)) / len(nums)


def _alturas_liberacao(d, nums):
    largura = _largura_coluna(nums)
    partes = [_partes_liberacao(d, n) for n in nums]
    corpo = max(_altura_texto(texto, largura) for _, texto, _ in partes)
    custo = max(_altura_texto(preco, largura) for _, _, preco in partes)
    return max(46, corpo), max(32, custo)


def _alturas_pactos(d, nums):
    largura = _largura_coluna(nums)
    colunas = len(nums) == 3
    def medir(campo):
        w = largura if colunas or campo == "clausula" else (largura - 6) / 2
        return max(32, max(_altura_texto(d(f"pacto.{n}.{campo}"), w) for n in nums))
    dou, recebo, clausula = (medir(c) for c in ("dou", "recebo", "clausula"))
    return [dou, recebo, clausula] if colunas else [max(dou, recebo), clausula]


def _avancados(d):
    blocos = []
    if (d.cheio("tecnica_maxima.nome", "tecnica_maxima.descricao",
                *(f"tecnica_maxima.melhoria.{n}" for n in range(1, 5)))
            or any(d.caixa("tecnica_maxima." + s) for s in ("dano", "cura", "sem_dano", "pv"))):
        h = 108 + _altura_texto(d("tecnica_maxima.descricao"), CW - 20, 9)
        blocos.append((_maxima, max(150, h), []))
    if d.cheio("dominio.degrau", "dominio.nome", "dominio.descricao", "dominio.acerto", "dominio.efeito"):
        h = 156 + max(_altura_texto(d("dominio." + s), (CW - 32) / 3, 9)
                      for s in ("acerto", "efeito", "descricao"))
        blocos.append((_dominio, max(232, h), []))
    lib = _ativos(d, "liberacao", 3, "nome descricao preco melhoria.1 melhoria.2 melhoria.3 melhoria.4 restricao.1 restricao.2")
    if lib:
        blocos.append((_liberacoes, 120 + sum(_alturas_liberacao(d, lib)), lib))
    pactos = _ativos(d, "pacto", 3, "nome tipo alvo dou recebo clausula")
    if pactos:
        alturas = _alturas_pactos(d, pactos)
        blocos.append((_pactos, 77 + 12*(len(alturas)-1) + sum(alturas), pactos))
    return blocos


def _paginas_avancadas(d):
    blocos = _avancados(d)
    if not blocos:
        return []
    def altura(lote):
        return sum(h for _, h, _ in lote) + 14 * (len(lote) - 1)
    if len(blocos) == 1 or altura(blocos) <= 722:
        return [blocos]
    # Preserve a ordem. Com as quatro seções, a máxima e o domínio ficam juntos.
    corte = 2 if len(blocos) == 4 else min(
        range(1, len(blocos)), key=lambda i: max(altura(blocos[:i]), altura(blocos[i:])))
    return [blocos[:corte], blocos[corte:]]


def _distribuir(alturas, disponivel, minimos):
    """Reserva espaço para os campos curtos antes de mandar o excedente ao anexo."""
    total = sum(alturas)
    if total <= disponivel:
        extra = (disponivel - total) / len(alturas)
        return [h + extra for h in alturas]
    livre = disponivel - sum(minimos)
    excesso = total - sum(minimos)
    return [m + livre * (h - m) / excesso for h, m in zip(alturas, minimos)]


def pag_poderes(f, d, blocos):
    top = 92
    bases = {_maxima: 150, _dominio: 232, _liberacoes: 185, _pactos: 180}
    disponivel = 722 - 14 * (len(blocos) - 1)
    if len(blocos) == 1:
        disponivel = min(disponivel, max(blocos[0][1] + 144, 292))
    alturas = _distribuir([h for _, h, _ in blocos], disponivel,
                          [min(bases[func], h) for func, h, _ in blocos])
    for (render, _, nums), altura in zip(blocos, alturas):
        render(f, d, top, altura, nums)
        top += altura + 14


def _maxima(f,d,top,altura,nums):
    f.painel(M, top, CW, altura, "TÉCNICA MÁXIMA", "AÇÃO COMPLETA  ·  1 POR CENA")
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
    f.campo("tecnica_maxima.descricao", M + 10, top + 100, CW - 20, altura-108, d("tecnica_maxima.descricao"), "DESCRIÇÃO",
            multi=True, tam=9)

def _dominio(f,d,top,altura,nums):
    f.painel(M, top, CW, altura, "EXPANSÃO DE DOMÍNIO", "ABRIR: AÇÃO COMPLETA E SELO")
    x0 = M + 10
    for chave, rot, w in [("dominio.degrau", "DEGRAU", 100), ("dominio.nome", "NOME DO DOMÍNIO", 205),
                          ("dominio.refino", "REFINO", 40), ("dominio.custa", "CUSTA", 60), ("dominio.na_corrida", "NA CORRIDA", 96)]:
        f.campo(chave, x0, top + 20, w, 15, d(chave), rot, tam=8)
        x0 += w + 6
    f.campo("dominio.requisito", M + 10, top + 48, CW - 20, 13, d("dominio.requisito"), "REQUISITO", tam=7)
    cols = [("pe", "PE", 40), ("dura", "DURA", 70), ("raio", "RAIO", 66), ("desconto", "REDUÇÃO DE CUSTO", 60),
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
        f.campo(chave, M + 10 + i * (terco + 6), tt + 8, terco, altura-156, d(chave), rot, multi=True, tam=9, minimo=7)

def _liberacoes(f, d, top, altura, nums):
    f.painel(M, top, CW, altura, "LIBERAÇÕES MÁXIMAS", "RODADA INTEIRA")
    largura = _largura_coluna(nums)
    estimadas = _alturas_liberacao(d, nums)
    corpo, custo = _distribuir(estimadas, altura - 120, [39, 26])
    for i, n in enumerate(nums):
        k = f"liberacao.{n}"
        x = M + 10 + i * (largura + 8)
        nome, descricao, preco = _partes_liberacao(d, n)
        tag = f"Liberação {n:02d}"
        f.campo(k + ".nome", x, top + 20, largura - 40, 14, nome, tag.upper(), tam=8.5, anexo=tag+" · Nome")
        f.campo(k + ".classe", x + largura - 34, top + 20, 34, 14, d(k + ".classe"), "CLASSE", tam=8, destaque=True)
        meio = (largura - 6) / 2
        for j, (slug, rot) in enumerate([("forma", "FORMA"), ("acao", "AÇÃO"), ("dano", "DANO"), ("pe", "PE")]):
            col, lin = j % 2, j // 2
            f.campo(f"{k}.{slug}", x + col * (meio + 6), top + 47 + lin * 25, meio, 13,
                    d(f"{k}.{slug}"), rot, tam=8, anexo=f"{tag} · {rot} · {nome}")
        f.campo(k + ".descricao", x, top + 99, largura, corpo, descricao, "DESCRIÇÃO", multi=True, tam=8.5,
                minimo=7.2, anexo=f"{tag} · {nome}")
        f.campo(k + ".preco", x, top + 112 + corpo, largura, custo, preco,
                "CUSTO E CONSEQUÊNCIAS", multi=True, tam=8.5, minimo=7.2,
                anexo=f"{tag} · Custo e consequências · {nome}")


def _pactos(f, d, top, altura, nums):
    f.painel(M, top, CW, altura, "PACTOS", ("VAGAS " + d("pacto.vagas")).upper())
    largura = _largura_coluna(nums)
    estimadas = _alturas_pactos(d, nums)
    espaco = altura - 77 - 12 * (len(estimadas) - 1)
    alturas = _distribuir(estimadas, espaco, [24] * len(estimadas))
    for i, n in enumerate(nums):
        k = f"pacto.{n}"
        x = M + 10 + i * (largura + 8)
        meio = (largura - 6) / 2
        tag = f"Pacto {n:02d}"
        nome = d(k + ".nome")
        def titulo(rotulo):
            return " · ".join(v for v in (tag, rotulo, nome) if v)
        f.campo(k + ".nome", x, top + 20, largura, 13, nome, tag.upper(), tam=8, anexo=tag+" · Nome")
        f.campo(k + ".tipo", x, top + 45, meio, 12, d(k + ".tipo"), "TIPO", tam=8.4, anexo=titulo("Tipo"))
        f.campo(k + ".alvo", x + meio + 6, top + 45, meio, 12, d(k + ".alvo"), "O QUE MUDA",
                tam=8.4, anexo=titulo("O que muda"))
        for j, (slug, rot) in enumerate([("dou", "O QUE EU DOU"), ("recebo", "O QUE EU RECEBO"), ("clausula", "CLÁUSULA")]):
            par = len(alturas) == 2 and j < 2
            linha = j if len(alturas) == 3 else int(j == 2)
            y = top + 69 + sum(alturas[:linha]) + 12 * linha
            px = x + (meio + 6 if par and j == 1 else 0)
            f.campo(f"{k}.{slug}", px, y, meio if par else largura, alturas[linha], d(f"{k}.{slug}"),
                    rot, multi=True, tam=8.5, minimo=7.2, anexo=titulo(rot))


def pag_perfil(f: Folha, d: Dados):
    t = f.t
    top = 92
    f.painel(M, top, CW, 196, "APARÊNCIA")
    rx, rt, rw, rh = M + 10, top + 16, 122, 170
    f._caixa(rx, rt, rw, rh, t.campo, t.campo_borda, corte=4)
    foto=d.e.get("retrato")
    if foto:
        try:
            from reportlab.lib.utils import ImageReader
            img=ImageReader(io.BytesIO(foto))
            f.c.drawImage(img,rx+2, f.y(rt+rh-2),rw-4,rh-4,mask="auto",preserveAspectRatio=True,anchor="c")
        except (ValueError,OSError,TypeError):
            foto=None
    if not foto:
        f.texto(rx+rw/2,rt+rh/2-4,"顔",23,"Yuji",t.rotulo,centro=True)
        f.texto(rx+rw/2,rt+rh/2+14,"RETRATO",8,"OswM",t.rotulo,centro=True)
    x0 = rx + rw + 12
    largura = M + CW - 10 - x0
    terco = (largura - 12) / 3
    for i, (chave, rot) in enumerate([("pessoal.idade", "IDADE"), ("pessoal.altura", "ALTURA"), ("pessoal.genero", "GÊNERO"),
                                      ("pessoal.olhos", "OLHOS"), ("pessoal.cabelo", "CABELO"), ("pessoal.pele", "PELE")]):
        col, row = i % 3, i // 3
        f.campo(chave, x0 + col * (terco + 6), top + 20 + row * 27, terco, 14, d(chave), rot, tam=8)
    f.campo("pessoal.traco", x0, top + 74, largura, 14, d("pessoal.traco"), "TRAÇO", tam=7.6)
    f.campo("pessoal.aparencia", x0, top + 100, largura, 44, d("pessoal.aparencia"), "APARÊNCIA", multi=True, tam=8.7)
    f.campo("pessoal.cicatrizes", x0, top + 156, largura, 30, d("pessoal.cicatrizes"), "CICATRIZES", multi=True, tam=8.7)

    # PERSONALIDADE e HISTÓRIA
    top = 300
    wl = (CW - 12) / 2
    f.painel(M, top, wl, 182, "PERSONALIDADE E LAÇOS")
    f.campo("pessoal.personalidade", M + 10, top + 20, wl - 20, 70, d("pessoal.personalidade"), "PERSONALIDADE",
            multi=True, tam=8.7)
    f.campo("pessoal.lacos", M + 10, top + 104, wl - 20, 70, d("pessoal.lacos"), "LAÇOS E ANOTAÇÕES", multi=True, tam=8.7)
    f.painel(M + wl + 12, top, wl, 182, "HISTÓRIA")
    f.campo("pessoal.historia", M + wl + 22, top + 20, wl - 20, 154, d("pessoal.historia"), "HISTÓRIA E MOTIVAÇÃO",
            multi=True, tam=8.7, minimo=6.7)

    # ORIGEM
    top = 494
    f.painel(M, top, CW, 128, "ORIGEM", d("origem.rota").upper()[:90])
    x0 = M + 10
    for chave, rot, w in [("origem", "ORIGEM", 96), ("origem.marcante", "MARCANTE", 136), ("origem.menor_1", "MENOR 1", 136),
                          ("origem.menor_2", "MENOR 2", 133)]:
        f.campo(chave, x0, top + 20, w, 14, d(chave), rot, tam=7.8)
        x0 += w + 6
    f.campo("pessoal.legados",M+10,top+48,112,69,d("pessoal.legados"),"LEGADOS DE HISTÓRIA",multi=True,tam=8)
    f.campo("treino_em_armas",M+128,top+48,CW-138,69,_treinos(d),"TREINO EM ARMAS",multi=True,tam=8,minimo=6.7)

    top=634
    f.painel(M,top,CW,180,"EQUIPAMENTO",f"CARGA {d('carga')}".upper())
    cols=[("nome","EQUIPÁVEL",111),("quantidade","QTD.",26),("categoria","CATEGORIA",82),
          ("maos","MÃOS",32),("dado","DADO",38),("propriedades","PROPRIEDADES",128),
          ("volume","VOL.",29),("desgaste","DESGASTE",53)]
    equips=_equipaveis(d, [s for s,_,_ in cols]+["grau","estigma"])
    qtd=min(max(len(equips),1),3)
    for i in range(qtd):
        linha=equips[i] if i<len(equips) else {}
        x0=M+10
        for slug,rot,w in cols:
            f.campo(f"equipavel.slot.{i+1}.{slug}",x0,top+22+19*i,w,15,linha.get(slug,""),rot if i==0 else None,tam=8.1)
            x0+=w+4
    tt=top+22+19*qtd+10
    detalhes=[]
    for i,e in enumerate(equips,1):
        if i<=qtd:
            partes=[e.get("grau"), e.get("estigma")]
            if any(partes):
                detalhes.append(e["nome"]+"   /   "+"  ·  ".join(s for s in partes if s))
        else:
            partes=[f"{r.capitalize()} {e[s]}" for s,r,_ in cols[1:] if e.get(s)]+[e.get("grau"),e.get("estigma")]
            f.anexo.append((f"Equipamento {i:02d}",e["nome"]+"   /   "+"  ·  ".join(s for s in partes if s)))
    f.campo("equipamentos.detalhes",M+10,tt,CW-159,17,"   /   ".join(detalhes),"GRAU E ESTIGMA",tam=8.6)
    f.campo("ienes.saldo",M+CW-140,tt,130,17,_ienes(d("ienes.saldo")),"IENES",tam=9,destaque=True)
    itens=_itens(d)
    tt+=32
    cw=(CW-30)/2
    limite=int((805-tt+3)/18)
    for i in range(2*limite):
        col,row=i%2,i//2
        it=itens[i] if i<len(itens) else ("","")
        x=M+10+col*(cw+10)
        f.campo(f"item.slot.{i+1}.nome",x,tt+row*18,cw-44,15,it[0],"ITENS" if not row else None,tam=8)
        f.campo(f"item.slot.{i+1}.quantidade",x+cw-39,tt+row*18,39,15,it[1],"QTD." if not row else None,tam=8)
    if len(itens)>2*limite:
        f.anexo.append(("Itens adicionais","\n".join(f"{nome} · x{qtd}" if qtd else nome for nome,qtd in itens[2*limite:])))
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

def _vazios(dados):
    # Depois da validação do modelo, descarte o que não pertence à edição PDF.
    return {k:v for k,v in dados.items() if not k.startswith(("invocacao.","invocador.","missoes.","campanha.extra."))
            and not re.fullmatch(r"pacto\.\d+\.tamanho",k)}


def _montar(d,tema,kanji,link,total_anexo):
    f=Folha(tema)
    f.titular=d("nome")
    paginas=[]
    def incluir(grupo,titulo,sub,desenhar):
        paginas.append((grupo,titulo,sub,desenhar))
    incluir("PRINCIPAL","CICLO MALDITO","ATRIBUTOS   /   RECURSOS   /   COMBATE   /   PERÍCIAS",lambda:pag_principal(f,d))
    incluir("PERFIL","PERFIL","APARÊNCIA   /   HISTÓRIA   /   ORIGEM   /   EQUIPAMENTO",lambda:pag_perfil(f,d))
    habilidades=_fluxo(_blocos_hab(d),inicio=183)
    for i,g in enumerate(habilidades):
        tipos=["PROGRESSÃO"] if i==0 else []
        for linha in g:
            tag=linha[1].split()[0]
            label="APTIDÕES" if tag=="APTIDÃO" else tag
            if label not in tipos:tipos.append(label)
        incluir("HABILIDADES","HABILIDADES","   /   ".join(tipos),
                lambda i=i,g=g:pag_habilidades(f,d,i,g))
    for i, lote in enumerate(_paginas_tecnica(d)):
        tipos = {tipo for linha in lote for tipo, _ in linha}
        sub=[] if i else ["FUNDAMENTO","REFINO"]
        if "talento" in tipos:sub.append("TALENTOS")
        if "classe0" in tipos:sub.append("CLASSE 0")
        incluir("TÉCNICA","TÉCNICA","   /   ".join(sub),lambda i=i,lote=lote:_cartas_tecnica(f,d,lote,i==0))
    feiticos=_ativos(d,"feitico",36,"nome descricao ampliacoes")
    for j in range(0,len(feiticos),4):
        lote=feiticos[j:j+4]
        incluir("FEITIÇOS","REPERTÓRIO", "FEITIÇOS     "+"   ·   ".join(f"{n:02d}" for n in lote),
                lambda lote=lote:pag_feiticos(f,d,lote))
    artes = _paginas_avancadas(d)
    rotulos = {_maxima:"TÉCNICA MÁXIMA", _dominio:"DOMÍNIO", _liberacoes:"LIBERAÇÕES", _pactos:"PACTOS"}
    for i, pagina in enumerate(artes, 1):
        sub = "   /   ".join(rotulos[func] for func, _, _ in pagina)
        if len(artes) > 1:
            sub = f"{i} DE {len(artes)}     ·     {sub}"
        incluir("AVANÇADOS", "ARTES AVANÇADAS", sub, lambda pagina=pagina: pag_poderes(f, d, pagina))
    f.indice=[]
    for n,(grupo,*_) in enumerate(paginas,1):
        if not f.indice or grupo!=f.indice[-1][0]:
            f.indice.append((grupo,n))
    if total_anexo:
        f.indice.append(("ANEXOS",len(paginas)+1))
    total=len(paginas)+total_anexo
    for n,(_,titulo,sub,render) in enumerate(paginas,1):
        f.fundo(titulo,sub,None,kanji,n,total)
        render()
        f.proxima()
    extras=[(f"anexo.{i}",rot.upper()[:86],"","",txt) for i,(rot,txt) in enumerate(f.anexo,1)]
    anexos=_fluxo(extras) if extras else []
    f.paginas_anexo=len(anexos)
    for i,lote in enumerate(anexos,1):
        n=len(paginas)+i
        f.fundo("ANEXOS","DESCRIÇÕES COMPLETAS   /   DETALHES DA FICHA",None,kanji,n,max(n,total))
        _desenha_fluxo(f,lote)
        f.proxima()
    nome = d("nome") or "personagem"
    f.c.setTitle(f"Ficha · {nome}")
    f.c.setAuthor("Guias do Ciclo")
    f.c.setSubject(f"Ciclo Maldito · ficha de personagem · paleta {tema.nome}")
    f.c.setKeywords(f"ciclo-maldito-ficha; planilha={link}" if link else "ciclo-maldito-ficha")
    f.c.setCreator("Guias do Ciclo · ficha em PDF")
    # Um único dicionário de fontes no formulário, inclusive ao editar em outro leitor.
    from reportlab.pdfbase.acroform import PDFFromString
    form=f.c.acroForm
    fontes=" ".join(f"/{k} {ref}" for k,ref in form.fonts.items())
    form.extras["DR"]=PDFFromString(f"<< /Encoding << /RLAFencoding {form.encRefStr} >> /Font << {fontes} >> >>")
    f.c.save()
    return f.buf.getvalue(), f


def _aparencia_texto(st,dado,estilo,larg,alt,fonte,cor):
    from reportlab.lib.rl_accel import escapePDF
    if not estilo:
        # Os campos comuns também precisam de margem interna.
        return re.sub(r"1 0 0 1 [\d.\-]+ [\d.\-]+ Tm",f"1 0 0 1 2.6 {alt-fonte-2.2:.2f} Tm",dado,count=1)
    linhas,tam=estilo
    from pypdf.generic import NameObject
    fonts=st["/Resources"]["/Font"]
    fonts[NameObject("/HeBo")]=cor[2]
    y=alt-4-tam
    ops=[]
    for j,(linha,negrito,parag,titulo) in enumerate(linhas):
        if j and parag:
            y-=5 if titulo else 2.4
        ops.append(f"1 0 0 1 5 {y:.2f} Tm")
        if negrito:
            ops.append(f"{cor[0]} rg /HeBo {tam} Tf ({escapePDF(linha[:negrito])}) Tj")
        if linha[negrito:]:
            ops.append(f"{cor[1]} rg /Helv {tam} Tf ({escapePDF(linha[negrito:])}) Tj")
        y-=tam*1.255
    return re.sub(r"\bBT\b.*?\bET\b",lambda m:"BT\n"+"\n".join(ops)+"\nET",dado,flags=re.S,count=1)


def _acabamento(pdf: bytes, f: Folha) -> bytes:
    """Ajusta a aparência dos campos de uma linha: texto no meio da altura e, nos curtos, no meio da largura.
    Também grava o tamanho de fonte exato no /DA (o reportlab arredonda pra inteiro) e o /Q de alinhamento."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, NumberObject, TextStringObject
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    centrar=f.centrar
    def rgb(c):
        return " ".join(f"{v:.5f}" for v in c)
    fontes=w._root_object["/AcroForm"]["/DR"]["/Font"]
    tinta=f.t.acento if _contraste(f.t.acento,f.t.campo)>4.5 else _mix(f.t.texto,f.t.acento,.22)
    cores=rgb(tinta),rgb(f.t.texto),fontes.raw_get("/HeBo")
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
            if multi and valor and m:
                left,bottom,right,top=map(float,a["/Rect"])
                novo=_aparencia_texto(st,dado,f.estilos.get(nome),right-left,top-bottom,fs,cores)
                st.set_data(novo.encode("latin-1"))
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
    return _acabamento(pdf, f)
