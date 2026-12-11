"""Ficha nova em PDF (`/ficha_pdf` e `GC:pdf`), ligada em 11/12/2026 depois da aprovação do molde pelo Mizuki.

Entra o link da planilha aberta pra leitura, o .xlsx baixado dela ou um PDF que o bot já fez (o link vai gravado no PDF,
e o bot lê a planilha de novo). Sai o PDF preenchível, na cor escolhida na ficha, só pra quem pediu: na barra a resposta
é efêmera; no GC:pdf vai por mensagem direta. Atualizar reescreve tudo pela planilha, e a fala avisa isso.

Um PDF por vez (fila) e um pedido por pessoa a cada minuto: montar o PDF leva uns 2 a 3 segundos de CPU.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import time
import unicodedata
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from ..ficha_leitor import FichaIlegivel
from ..plantao import CLOSURE, FUSO, KALTSIT, de_plantao

log = logging.getLogger(__name__)

ESPERA_POR_PESSOA = 60      # segundos entre dois pedidos da mesma pessoa
MAX_NA_FILA = 6             # passou disso, pede pra tentar daqui a pouco
LIMITE_ANEXO = 15_000_000   # a ficha em .xlsx tem uns 1,5 MB; o PDF do bot uns 600 KB

FALA = {
    KALTSIT: "Aqui está a ficha de {nome} em PDF, na cor {paleta}.",
    CLOSURE: "Prontinho, a ficha de {nome} virou PDF, na cor {paleta}.",
}
AVISO = ("Os campos do PDF podem ser editados. Quando você pedir pra atualizar, o bot lê a planilha de novo e "
         "reescreve tudo, então o que foi mudado só no PDF se perde.")
ATUALIZAR = {
    "link": "Pra atualizar depois, mande este PDF em `/ficha_pdf`: o link da planilha está guardado nele.",
    "xlsx": ("Este PDF saiu do .xlsx, então não guarda o link da planilha. Pra atualizar, mande o link ou o .xlsx novo."),
}
SEM_LINK = ("Esse PDF não guarda o link da planilha, então eu não sei de onde ele veio. "
            "Mande o link da ficha aberta pra leitura (ou o .xlsx) que eu faço um novo.")


def devolver_memoria() -> None:
    """O PDF usa uns 60 MB de pico (leitura das abas + montagem). No Linux da Discloud, o malloc_trim devolve ao sistema."""
    import ctypes
    import gc
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


class Pedido(Exception):
    """Recusa com a explicação pra pessoa."""


def nome_do_arquivo(personagem: str, paleta: str) -> str:
    def slug(texto: str) -> str:
        texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", "-", texto).strip("-")[:40]
    # "Mizuki · Escuro · ameixa e rosa" -> "mizuki-escuro"
    cor = slug(" ".join(paleta.split(" · ")[:2])) or "original"
    return f"ficha-{slug(personagem) or 'personagem'}-{cor}.pdf"


class FichaPDF(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.fila = asyncio.Semaphore(1)
        self.na_fila = 0
        self.ultimo: dict[int, float] = {}

    def _liberar(self, usuario: int) -> None:
        agora = time.monotonic()
        falta = ESPERA_POR_PESSOA - (agora - self.ultimo.get(usuario, -ESPERA_POR_PESSOA))
        if falta > 0:
            raise Pedido(f"Você pediu um PDF agora há pouco. Espere {int(falta) + 1} s e mande de novo.")
        if self.na_fila >= MAX_NA_FILA:
            raise Pedido("Tem muita ficha na fila agora. Tenta de novo daqui a um minuto.")
        self.ultimo[usuario] = agora

    async def _origem(self, link: str | None, arquivo: discord.Attachment | None):
        """(dados, extras, link gravado no PDF ou "", de onde veio)."""
        from ..ficha_pdf import de_link, de_xlsx, link_do_pdf
        if arquivo is not None:
            nome = arquivo.filename.lower()
            if arquivo.size > LIMITE_ANEXO or not nome.endswith((".xlsx", ".pdf")):
                raise Pedido("O anexo precisa ser a ficha em .xlsx ou um PDF que eu fiz.")
            conteudo = await arquivo.read()
            if nome.endswith(".pdf"):
                link = await asyncio.to_thread(link_do_pdf, conteudo)
                if not link:
                    raise Pedido(SEM_LINK)
            else:
                dados, extras = await asyncio.to_thread(de_xlsx, conteudo)
                return dados, extras, "", "xlsx"
        dados, extras, limpo = await de_link(link)
        return dados, extras, limpo, "link"

    async def produzir(self, *, usuario: int, link: str | None = None,
                       arquivo: discord.Attachment | None = None) -> tuple[discord.Embed | None, discord.File | None, str]:
        """(embed, arquivo, texto). Sem arquivo, o texto é o motivo da recusa."""
        from ..ficha_pdf import gerar
        from ..ficha_pdf.desenho import Tema
        try:
            self._liberar(usuario)
        except Pedido as recusa:
            return None, None, str(recusa)
        try:
            self.na_fila += 1
            try:
                dados, extras, gravado, veio = await self._origem(link, arquivo)
                async with self.fila:
                    pdf = await asyncio.to_thread(gerar, dados, extras, gravado)
                await asyncio.to_thread(devolver_memoria)
            finally:
                self.na_fila -= 1
        except Pedido as recusa:
            self.ultimo.pop(usuario, None)  # anexo errado ou PDF sem link não gasta o minuto
            return None, None, str(recusa)
        except FichaIlegivel as erro:
            self.ultimo.pop(usuario, None)  # não conta o minuto quando a planilha não abriu
            return None, None, f"Não deu pra ler a ficha: {erro}."
        personagem = str(dados.get("nome") or "").strip() or "personagem"
        paleta = Tema(extras.get("paleta")).nome
        persona = self.bot.personas[de_plantao(datetime.now(FUSO))]
        fala = FALA.get(persona.chave, FALA[KALTSIT]).format(nome=personagem, paleta=paleta)
        embed = discord.Embed(description=f"{fala}\n\n{AVISO}\n{ATUALIZAR[veio]}", color=0xB5446E)
        embed.set_author(name=persona.nome, icon_url=persona.avatar_url or None)
        log.info("ficha em PDF: %d KB, de %s", len(pdf) // 1024, veio)
        return embed, discord.File(io.BytesIO(pdf), filename=nome_do_arquivo(personagem, paleta)), ""

    @app_commands.command(name="ficha_pdf", description="Transforma a ficha nova da planilha num PDF preenchível, na cor da ficha.")
    @app_commands.describe(link="Link da ficha nova no Google Planilhas, aberta pra leitura",
                           arquivo="A ficha em .xlsx, ou um PDF que o bot já fez, pra atualizar")
    async def ficha_pdf(self, interacao: discord.Interaction, link: str | None = None,
                        arquivo: discord.Attachment | None = None) -> None:
        if (link is None) == (arquivo is None):
            await interacao.response.send_message("Mande o link da ficha, o .xlsx ou o PDF antigo: um dos três.", ephemeral=True)
            return
        await interacao.response.defer(ephemeral=True, thinking=True)
        embed, arquivo_pdf, texto = await self.produzir(usuario=interacao.user.id, link=link, arquivo=arquivo)
        if arquivo_pdf is None:
            await interacao.followup.send(texto, ephemeral=True)
        else:
            await interacao.followup.send(embed=embed, file=arquivo_pdf, ephemeral=True)

    async def pelo_chat(self, mensagem: discord.Message, resto: str, responder) -> None:
        """GC:pdf LINK, ou com o .xlsx/PDF anexo. O PDF vai por mensagem direta."""
        anexo = next((a for a in mensagem.attachments if a.filename.lower().endswith((".xlsx", ".pdf"))), None)
        link = resto.split()[0] if resto and anexo is None else None
        if anexo is None and not link:
            await responder("Escreva `GC:pdf` com o link da ficha, ou anexe o .xlsx ou o PDF antigo na mesma mensagem.")
            return
        async with mensagem.channel.typing():
            embed, arquivo_pdf, texto = await self.produzir(usuario=mensagem.author.id, link=link, arquivo=anexo)
        if arquivo_pdf is None:
            await responder(texto)
            return
        try:
            await mensagem.author.send(embed=embed, file=arquivo_pdf)
        except discord.HTTPException:
            await responder("Não consegui mandar o PDF na sua mensagem direta (ela está fechada pra mim). "
                            "Use `/ficha_pdf`, que a resposta aparece só pra você.")
            return
        await responder("Mandei o PDF na sua mensagem direta.")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(FichaPDF(bot))
