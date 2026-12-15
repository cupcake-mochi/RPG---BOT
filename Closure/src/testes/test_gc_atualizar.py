"""Fluxo privado GC:atualizar sem interações reais com Discord, Google ou a ponte."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, call, patch

import discord

from carteira_viva.cliente_discord import ClienteCarteira, FalhaCarteira
from closure_bot import atalhos
from closure_bot.cogs.atalho import Atalho, separar
from closure_bot.recursos_publicos import FICHA_CICLO_MALDITO_2026

ID = "A" * 44
FICHA = f"https://docs.google.com/spreadsheets/d/{ID}/edit?gid=811202#gid=811202"
COPIA = f"https://docs.google.com/spreadsheets/d/{'B' * 44}/edit"
SITE = "https://carteira.example"
LOGIN = SITE + "/atualizar/" + "x" * 43
INICIO = dict(estado="aguardando", protocolo="protocolo-secreto", url=LOGIN)
PROGRESSO = dict(estado="processando", protocolo="protocolo-secreto")
FIM = dict(estado="conferida", protocolo="protocolo-secreto", url=COPIA)


class Atualizar(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = NS(origem=SITE, pedir=AsyncMock())
        self.bot = MagicMock()
        self.bot.get_cog.side_effect = lambda cog: NS(api=self.api) if cog == "ConectarFicha" else None
        self.bot.registro.atalhos_servidor.return_value = {}
        self.bot.registro.opcoes_servidor.return_value.idioma = "pt-BR"
        self.cog = Atalho(self.bot)
        self.dm = NS(edit=AsyncMock())
        self.msg = NS(guild=NS(id=11), author=NS(bot=False, id=55, send=AsyncMock(return_value=self.dm)),
                      channel=NS(send=AsyncMock()), webhook_id=None, content=f"GC:atualizar <{FICHA}>")
        espera = patch("closure_bot.atualizar_ficha.INTERVALO", 0)
        espera.start()
        self.addCleanup(espera.stop)

    def canal_sem_dados(self):
        publicos = str(self.msg.channel.send.await_args_list)
        for dado in (ID, "protocolo-secreto", "https://", "carteira.example", "privado"):
            self.assertNotIn(dado, publicos)

    def test_reservado_e_disponivel(self):
        with self.assertRaises(ValueError):
            atalhos.validar("atualizar", "livro")
        self.assertEqual(separar("gc:atualizar LINK", {"atualizar": "livro"}), ("atualizar", "LINK"))
        self.assertEqual(separar("gc:migrar LINK", {"migrar": "atualizar"}), ("atualizar", "LINK"))

    async def test_login_progresso_copia_sem_carteira(self):
        self.api.pedir.side_effect = [INICIO, dict(estado="aguardando"), PROGRESSO, PROGRESSO, FIM]
        await self.cog.on_message(self.msg)
        self.msg.author.send.assert_awaited_once()
        self.assertEqual(self.api.pedir.await_args_list, [call(11, 55, "atualizar", arquivo=ID)] +
                         [call(11, 55, "atualizar", protocolo="protocolo-secreto")] * 4)
        login, andamento, final = [c.kwargs for c in self.dm.edit.await_args_list]
        self.assertEqual(login["view"].children[0].url, LOGIN)
        for parte in ("Discord", "Google", "dona", "carteira"):
            self.assertIn(parte, login["content"])
        self.assertIsNone(andamento["view"])
        self.assertEqual(final["view"].children[0].url, COPIA)
        self.assertFalse(self.cog.atualizacoes)
        self.canal_sem_dados()

    async def test_dm_fechada_nao_inicia_pedido(self):
        self.msg.author.send.side_effect = discord.Forbidden(NS(status=403, reason="Forbidden"), "DM")
        await self.cog.on_message(self.msg)
        self.api.pedir.assert_not_awaited()
        self.assertIn("diretas", self.msg.channel.send.await_args.args[0])
        self.assertFalse(self.cog.atualizacoes)
        self.canal_sem_dados()

    async def test_destino_e_argumentos_invalidos(self):
        for link in ("", FICHA.replace("docs.", "naodocs."), FICHA + " " + COPIA, ID, FICHA_CICLO_MALDITO_2026):
            await self.cog._atender(self.msg, "atualizar", link)
        self.api.pedir.assert_not_awaited()
        self.msg.author.send.assert_not_awaited()
        for retorno in (dict(INICIO, url=LOGIN.replace(SITE, SITE + ".invalid")),
                        dict(INICIO, url=LOGIN + "?redirect=evil"), dict(FIM, url=FICHA),
                        dict(FIM, url=COPIA.replace("google.com", "google.com.invalid"))):
            self.api.pedir.return_value = retorno
            await self.cog.on_message(self.msg)
            self.assertIsNone(self.dm.edit.await_args.kwargs["view"])
        self.canal_sem_dados()

    async def test_em_curso_nao_duplica(self):
        self.cog.atualizacoes.add((11, 55))
        await self.cog.on_message(self.msg)
        self.api.pedir.assert_not_awaited()
        self.msg.author.send.assert_not_awaited()
        self.canal_sem_dados()

    async def test_erro_atual_e_retentativa_sem_recriar(self):
        self.api.pedir.side_effect = [INICIO, FalhaCarteira(), dict(estado="erro", aviso="aviso privado"),
                                     dict(estado="atual"), FalhaCarteira("acesso")]
        await self.cog.on_message(self.msg)
        self.assertIn("aviso privado", self.dm.edit.await_args.kwargs["content"])
        self.assertIsNone(self.dm.edit.await_args.kwargs["view"])
        self.assertEqual(self.api.pedir.await_args_list[1:], [call(11, 55, "atualizar", protocolo="protocolo-secreto")] * 2)
        await self.cog.on_message(self.msg)
        self.assertIn("já está", self.dm.edit.await_args.kwargs["content"])
        await self.cog.on_message(self.msg)
        self.assertIn("conta", self.dm.edit.await_args.kwargs["content"])
        self.canal_sem_dados()

    async def test_prazo_limpa_botao_e_libera_novo_pedido(self):
        self.api.pedir.return_value = INICIO
        with patch("closure_bot.atualizar_ficha.PRAZO", 0):
            await self.cog.on_message(self.msg)
        self.assertFalse(self.cog.atualizacoes)
        self.assertIn("15 minutos", self.dm.edit.await_args.kwargs["content"])
        self.assertIsNone(self.dm.edit.await_args.kwargs["view"])
        self.canal_sem_dados()

    async def test_cliente_enfileira_acao_sem_personagem(self):
        async def resposta(tamanho):
            yield b'{"estado":"atual"}'
        client = MagicMock()
        client.post.return_value.__aenter__.return_value = NS(
            status=200, content_type="application/json", content=NS(iter_chunked=resposta))
        with patch("carteira_viva.cliente_discord.aiohttp.ClientSession") as sessao:
            sessao.return_value.__aenter__.return_value = client
            api = ClienteCarteira(SITE, "a" * 32)
            self.assertEqual(await api.pedir(11, 55, "atualizar", arquivo=ID), {"estado": "atual"})
            self.assertEqual(client.post.call_args.args, (SITE + "/interno/galeria/acao/atualizar",))
            self.assertEqual(client.post.call_args.kwargs["json"], {"usuario":"55", "servidor":"11", "arquivo":ID})
            with self.assertRaises(FalhaCarteira):
                await api.pedir(11, 55, "atualizar", personagem="a" * 32)

    async def test_contrato_com_servico_da_carteira_em_memoria(self):
        from carteira_viva import atualizar_discord as web
        cfg = NS(servidores={"11"}, pode_atualizar=lambda u, s: u == "55", origem=SITE)
        app = {web.CFG: cfg, web.CONSULTAS: NS(_membro=AsyncMock()), web.PEDIDOS: {}}

        async def pedir(s, u, acao, **dados):
            self.assertEqual(acao, "atualizar")
            if "protocolo" in dados:
                p = app[web.PEDIDOS][dados["protocolo"]]
                p.finalizar("conferida", "Confira a cópia.", COPIA)
            return await web.pedir(app, str(s), str(u), dados)

        self.api.pedir.side_effect = pedir
        await self.cog.on_message(self.msg)
        self.assertEqual(len(app[web.PEDIDOS]), 1)
        login, fim = [c.kwargs for c in self.dm.edit.await_args_list]
        self.assertTrue(login["view"].children[0].url.startswith(SITE + "/atualizar/"))
        self.assertEqual(fim["view"].children[0].url, COPIA)
        self.assertIn("Confira a cópia.", fim["content"])
        self.canal_sem_dados()
