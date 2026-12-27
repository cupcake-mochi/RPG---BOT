"""Interações Discord locais usando a leitura do modelo atual."""
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

from closure_bot import guias, recursos_publicos as links
from closure_bot.idiomas import usar
from testes.test_ficha_nova import de_abas, abas
from testes.test_ficha_painel import RAIZ, PERSONA


class Comandos(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from closure_bot.cogs.ficha import Ficha
        from closure_bot.cogs.guias import Guias
        self.bot = NS(config=NS(dados=RAIZ / "dados", le_ficha_nova=lambda uid, guild=None: uid == 1),
                      personas={"closure": PERSONA, "kaltsit": PERSONA})
        self.cog = Ficha(self.bot)
        self.bot.get_cog = {"Ficha": self.cog, "Guias": Guias(self.bot)}.get
        self.user = NS(id=1)

    async def test_barra_e_atalho_leem_a_nova_e_identificam_revisao_parcial(self):
        from closure_bot.cogs.atalho import Atalho
        leitura = de_abas(abas())
        url = links.FICHA_CICLO_MALDITO_2026
        for lingua, esperado in (("pt-BR", "dispensa exportação"), ("en", "No export is needed")):
            with usar(lingua), patch("closure_bot.cogs.ficha.de_link_novo", return_value=leitura) as ler:
                envio = AsyncMock()
                interacao = NS(user=self.user, guild_id=1, response=NS(defer=AsyncMock()), followup=NS(send=envio))
                await self.cog.analisar.callback(self.cog, interacao, link=url)
                self.assertIn(esperado, str(envio.call_args.kwargs["embed"].to_dict()))
                envio.call_args.kwargs["view"].stop()
                msg = NS(author=self.user, guild=NS(id=1), channel=MagicMock(send=envio), attachments=[])
                await Atalho(self.bot)._atender(msg, "ficha", url)
                self.assertIn(esperado, str(envio.call_args.kwargs["embed"].to_dict()))
                envio.call_args.kwargs["view"].stop()
                self.assertEqual(ler.await_count, 2)

    async def test_anexo_grande_orienta_privacidade(self):
        anexo = NS(filename="ficha.xlsx", size=32*1024*1024, read=AsyncMock())
        for lingua, comando in (("pt-BR", "/personagem cadastrar"), ("en", "/character register")):
            with usar(lingua):
                texto = await self.cog.analisar_fonte(arquivo=anexo, usuario=1)
            self.assertIn(comando, texto)
            self.assertNotIn("ANALISE", texto)
        anexo.read.assert_not_awaited()

    async def test_leitura_por_servidor_e_fallback_para_legado(self):
        from closure_bot.config import carregar
        era = 1361766037405564988
        cfg = carregar(RAIZ / "nao-existe-teste.env", {"FICHA_NOVA_SERVIDORES": str(era)})
        self.assertTrue(cfg.le_ficha_nova(987, era))
        self.assertTrue(cfg.le_ficha_nova(987, 999))  # vale em qualquer servidor desde 27/12/2026
        self.bot.config = cfg
        url = links.FICHA_CICLO_MALDITO_2026
        with patch("closure_bot.cogs.ficha.de_link_novo", return_value=de_abas(abas())) as nova:
            await self.cog.analisar_fonte(link=url, usuario=987, servidor=era)
            nova.assert_awaited_once_with(url)
        from closure_bot.ficha_leitor import FichaIlegivel
        with (
            patch("closure_bot.cogs.ficha.de_link_novo", return_value=None) as nova,
            patch.object(self.cog, "_ler_estavel", side_effect=FichaIlegivel("legado de teste")) as legado,
        ):
            await self.cog.analisar_fonte(link=url, usuario=987, servidor=era)
            await self.cog.analisar_fonte(link=url, usuario=987, servidor=999)
            self.assertEqual(nova.await_count, 2)  # o servidor de fora também tenta a ficha atual primeiro
            self.assertEqual(legado.await_count, 2)

    async def test_guia_e_links_seguem_o_servidor_liberado(self):
        """A análise lia a ficha nova no servidor liberado, mas o /guia e os links ainda ensinavam a antiga."""
        from closure_bot.cogs.atalho import Atalho
        from closure_bot.config import carregar
        era, outro = 1361766037405564988, 999  # um só listado já libera todos (27/12/2026)
        self.bot.config = carregar(RAIZ / "nao-existe-teste.env", {"FICHA_NOVA_SERVIDORES": str(era)})
        cog = self.bot.get_cog("Guias")
        for servidor, modelo in ((era, links.FICHA_CICLO_MALDITO_2026), (outro, links.FICHA_CICLO_MALDITO_2026)):
            with self.subTest(servidor=servidor):
                texto = links.resposta("manda o link das fichas oficiais", self.bot.config, "closure", "pt-BR", 987, servidor)
                self.assertIn(modelo, texto)
                self.assertEqual(links.links(self.bot.config, 987, servidor)["character_template_ciclo_maldito"], modelo)
                resposta = NS(send_message=AsyncMock())
                interacao = NS(user=NS(id=987), guild_id=servidor, response=resposta, original_response=AsyncMock())
                await cog.pela_barra(interacao, "criar")
                view = resposta.send_message.call_args.kwargs["view"]
                self.assertIn(modelo, view.paginas[0].description)
                view.stop()
                envio = AsyncMock()
                msg = NS(author=NS(id=987), guild=NS(id=servidor), channel=NS(send=envio))
                await Atalho._atender(NS(bot=self.bot), msg, "guia", "criar")
                view = envio.call_args.kwargs["view"]
                self.assertIn(modelo, view.paginas[0].description)
                view.stop()

    def test_link_da_ficha_digital_com_o_nome_delas(self):
        """No Discord quase todo pedido começa pelo nome; antes ele ia para o modelo, que respondia sem o link."""
        def pede(texto, idioma="pt-BR"):
            return links.resposta(texto, self.bot.config, "closure", idioma, 1)
        for texto in ("Closure, manda o link da ficha digital?", "Kal'tsit, qual é o link da ficha digital?",
                      "kaltsit me passa o link da ficha digital pfvr", "Oi Closure, pode me mandar o link da ficha digital?",
                      "cadê o link da ficha digital, Closure?", "manda o link da ficha digital do Ciclo Maldito"):
            with self.subTest(texto=texto):
                self.assertIn(links.FICHA_CICLO_MALDITO_2026, pede(texto) or "")
        self.assertIn(links.FICHA_CICLO_MALDITO_2026, pede("Closure, can you send me the link to the digital character sheet?", "en") or "")
        for texto in ("Closure, manda o link da ficha digital da Ana", "Closure, não manda o link da ficha digital",
                      "Closure, o link da ficha digital quebrou", "Ana, manda o link da ficha digital"):
            with self.subTest(texto=texto):
                self.assertIsNone(pede(texto))

    async def test_guia_e_links_do_usuario(self):
        for idioma in ("pt-BR", "en"):
            with usar(idioma):
                for uid, modelo in ((1, links.FICHA_CICLO_MALDITO_2026), (2, links.FICHA_CICLO_MALDITO)):
                    texto = links.resposta("manda o link das fichas oficiais", self.bot.config, "closure", idioma, uid)
                    self.assertIn(modelo, texto)
                    self.assertIn(modelo, links.resposta("Qual é o link da ficha digital?", self.bot.config, "closure", idioma, uid))
                    self.assertIsNone(links.resposta("Qual é o link da ficha digital da Ana?", self.bot.config, "closure", idioma, uid))
                    self.assertNotIn(links.FICHA_ERA_REVOLUCAO, texto)
                    envio = AsyncMock()
                    await self.bot.get_cog("Guias").enviar(envio, "criar", uid)
                    view = envio.call_args.kwargs["view"]
                    self.assertIn(modelo, view.paginas[0].description)
                    view.stop()
                textos = str([e.to_dict() for tema in guias.ASSUNTOS for e in guias.paginas(tema, idioma, nova=True)])
                self.assertIn("AS29", textos)
                self.assertIn("I50", textos)
                for antigo in ("CARTEIRA", "ANALISE", "AT3", "1pgLD", "O39"):
                    self.assertNotIn(antigo, textos)
