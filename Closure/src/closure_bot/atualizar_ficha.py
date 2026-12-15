"""GC:atualizar. Só a ponte recebe o ID da ficha. A autorização e a cópia chegam por DM."""
from __future__ import annotations

import asyncio
import re

import discord

from .idiomas import atual
from .recursos_publicos import FICHA_CICLO_MALDITO_2026

PLANILHA = re.compile(
    r"https://docs\.google\.com/spreadsheets/(?:u/[0-9]+/)?d/([a-zA-Z0-9_-]{20,200})"
    r"(?:/(?:edit|view|copy|preview)?)?(?:[?#][^\s<>]*)?"
)
PRAZO = 15 * 60
INTERVALO = 5
MODELO = FICHA_CICLO_MALDITO_2026.split("/d/")[1].split("/")[0]


def _t(pt: str, en: str) -> str:
    return en if atual() == "en" else pt


def _botao(rotulo, url):
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label=rotulo, url=url))
    return view


async def _acompanhar(api, chave, arquivo, dm):
    from carteira_viva.cliente_discord import FalhaCarteira

    dados = await api.pedir(*chave, "atualizar", arquivo=arquivo)
    protocolo = dados.get("protocolo")
    anterior = None
    falhas = 0
    while True:
        estado = dados.get("estado")
        aviso = dados.get("aviso")
        extra = "\n" + aviso[:1300] if isinstance(aviso, str) and aviso else ""
        url = dados.get("url")
        view = None
        if estado == "aguardando":
            if anterior != estado:
                if not isinstance(url, str) or not re.fullmatch(re.escape(api.origem) + r"/atualizar/[A-Za-z0-9_-]{43}", url):
                    raise FalhaCarteira()
                view = _botao(_t("Confirmar atualização", "Confirm update"), url)
                texto = _t(
                    "Abra o botão abaixo com esta conta do Discord. Entre na conta Google **dona da ficha** "
                    "e confirme a atualização. Você não precisa cadastrar personagem na carteira. "
                    "A original fica intacta. Vou colocar o link da cópia aqui. Não compartilhe este botão.",
                    "Use the button below with this Discord account. Sign in to the Google account that **owns the sheet** "
                    "and confirm the update. No character registration is needed. Your original stays intact. "
                    "I'll put the copy here. Keep this button private.")
        elif estado == "processando":
            texto = _t("Estou atualizando e conferindo a cópia. Acompanhe por aqui.",
                       "I'm updating and checking your copy. Watch this message for the result.")
        elif estado == "conferida":
            link = PLANILHA.fullmatch(url) if isinstance(url, str) else None
            if not link or link[1] in (arquivo, MODELO):
                raise FalhaCarteira()
            view = _botao(_t("Abrir cópia atualizada", "Open updated copy"),
                          f"https://docs.google.com/spreadsheets/d/{link[1]}/edit")
            texto = _t("Cópia atualizada e conferida. Sua ficha original continua intacta.",
                       "Your updated copy has been checked. Your original sheet is unchanged.")
        elif estado == "atual":
            texto = _t("Sua ficha já está na versão atual.", "Your sheet is already up to date.")
        elif estado == "erro":
            texto = _t("Não consegui concluir a atualização.", "I couldn't complete the update.")
        else:
            raise FalhaCarteira()

        if estado != anterior:
            await dm.edit(content=texto + extra, view=view, allowed_mentions=discord.AllowedMentions.none())
            anterior = estado
        if estado in ("conferida", "atual", "erro"):
            return
        if not isinstance(protocolo, str) or not protocolo:
            raise FalhaCarteira()
        while True:
            await asyncio.sleep(INTERVALO)
            try:
                dados = await api.pedir(*chave, "atualizar", protocolo=protocolo)
                falhas = 0
                break
            except FalhaCarteira as erro:
                # Só repete consultas. Nunca repete o pedido para criar a cópia.
                falhas += 1
                if erro.codigo != "temporario" or falhas >= 3:
                    raise


async def atualizar(mensagem, resto, ponte, pendentes):
    async def publico(texto):
        # Uma resposta com referência à mensagem original repetiria a prévia do link no canal.
        await mensagem.channel.send(texto, allowed_mentions=discord.AllowedMentions.none())

    link = resto[1:-1] if resto.startswith("<") and resto.endswith(">") else resto
    ficha = PLANILHA.fullmatch(link)
    if not ficha:
        await publico(_t("Escreva `GC:atualizar` seguido do link da sua ficha do Google Planilhas.",
                         "Type `GC:atualizar` followed by your Google Sheets link."))
        return
    if ficha[1] == MODELO:
        await publico(_t("Use o link da sua cópia pessoal. O modelo oficial já está atualizado.",
                         "Send the link to your personal copy. The official template is up to date."))
        return
    if ponte is None:
        await publico(_t("A atualização está indisponível agora.", "Updates are currently unavailable."))
        return
    from carteira_viva.cliente_discord import FalhaCarteira

    chave = (mensagem.guild.id, mensagem.author.id)
    if chave in pendentes:
        await publico(_t("Já há um pedido em andamento. Confira suas mensagens diretas.",
                         "An update is already in progress. Check your DMs."))
        return
    pendentes.add(chave)
    try:
        try:
            dm = await mensagem.author.send(_t("Vou verificar o pedido de atualização. Acompanhe esta mensagem.",
                                              "I'm checking your update request. Watch this message."))
        except discord.HTTPException:
            await publico(_t("Libere as mensagens diretas deste servidor e envie o comando de novo.",
                             "Allow DMs from this server and try again."))
            return
        try:
            await publico(_t("Confira suas mensagens diretas para continuar.", "Check your DMs to continue."))
        except discord.HTTPException:
            pass  # O canal pode ser só de leitura para o bot. A conversa privada já está aberta.
        try:
            await asyncio.wait_for(_acompanhar(ponte.api, chave, ficha[1], dm), timeout=PRAZO)
        except asyncio.TimeoutError:
            await dm.edit(view=None, content=_t(
                "O acompanhamento terminou após 15 minutos. Se já confirmou, confira o Drive antes de repetir o comando.",
                "Tracking ended after 15 minutes. If you confirmed, check Drive before trying again."))
        except FalhaCarteira as erro:
            aviso = {
                "acesso": _t("A atualização não está disponível para esta conta ou servidor.",
                             "Updates aren't available for this account or server."),
                "limite": _t("Aguarde alguns minutos antes de repetir o comando.", "Wait a few minutes before trying again."),
                "conflito": _t("Já existe um pedido em andamento. Confira o Drive.", "An update is in progress. Check Drive."),
            }.get(erro.codigo, _t("Não consegui confirmar o resultado. Confira o Drive antes de repetir o comando.",
                                   "I couldn't confirm the result. Check Drive before trying again."))
            await dm.edit(view=None, content=aviso)
    finally:
        pendentes.discard(chave)
