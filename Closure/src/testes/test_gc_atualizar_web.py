"""Fluxo HTTP do comando, sem chamar o Discord nem o Google."""
import asyncio
from html import unescape
import re
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from carteira_viva import atualizar_discord as gc
from carteira_viva.provedores import ErroProvedor
from testes.test_carteira_web import WebFixture, F1, F2


class TesteAtualizarGC(WebFixture, IsolatedAsyncioTestCase):
    async def abrir_cliente(self):
        self.cfg = replace(self.cfg, migracao_servidores=frozenset({"111"}))
        self.prov.versao_arquivo = AsyncMock(return_value="1")
        await super().abrir_cliente()

    async def api(self, uid="222", **d):
        return await self.client.post("/interno/galeria/acao/atualizar",
            json=dict(servidor="111", usuario=uid, **d),
            headers={"Authorization": "Bearer " + self.cfg.servico_token})

    async def inicio(self, arquivo=F1):
        r = await self.api(arquivo=arquivo)
        self.assertEqual(r.status, 200, await r.text())
        dados = await r.json()
        self.cod = dados["protocolo"]
        self.assertEqual(dados["estado"], "aguardando")
        self.assertNotIn(arquivo, dados["url"])
        self.uri = urlsplit(dados["url"]).path
        return await self.client.get(self.uri, allow_redirects=False)

    async def seguir(self, r, provedor, arquivo=None):
        url = r.headers.get("Location", "")
        if url.startswith("/atualizar/"):  # a página que explica a segunda ida ao Google
            r = await self.client.get(url, allow_redirects=False)
            url = ""
        if not url:
            self.assertEqual(r.status, 200, await r.text())
            url = unescape(re.search(r'class="botao" href="([^"]+)"', await r.text())[1])
        params = parse_qs(urlsplit(url).query)
        self.assertIn("code_challenge", params)
        if provedor == "google":
            self.assertEqual(params["file_ids"], [arquivo])
            self.assertEqual(params["access_type"], ["online"])
        self.cb = f"/oauth/{provedor}/retorno?state={params['state'][0]}&code=teste"
        return await self.client.get(self.cb, allow_redirects=False)

    async def resultado(self):
        for _ in range(20):
            resp = await (await self.api(protocolo=self.cod)).json()
            if resp["estado"] != "processando":
                return resp
            await asyncio.sleep(.01)
        self.fail("O pedido não terminou")

    async def test_sem_carteira(self):
        r = await self.inicio()
        self.assertEqual((await self.api("333", protocolo=self.cod)).status, 403)
        self.assertEqual((await self.api(arquivo=F2)).status, 409)
        self.assertEqual((await (await self.api(arquivo=F1)).json())["protocolo"], self.cod)
        r = await self.seguir(r, "discord")
        self.assertEqual((await self.client.get(self.cb)).status, 410)
        self.prov.versao_arquivo.side_effect = ["1", ErroProvedor("acesso"), "1", "1"]
        r = await self.seguir(r, "google", F1)
        with patch.object(gc, "copiar", return_value=dict(estado="conferida", arquivo=F2,
                                                        revisar=[], alertas=[])) as mock:
            r = await self.seguir(r, "google", gc.MODELO)
            self.assertEqual(r.status, 200)
            self.assertIn("Tudo autorizado", await r.text())
            res = await self.resultado()
            self.assertEqual(res["estado"], "conferida")
            self.assertIn(F2, res["url"])
            self.assertIsNone(mock.await_args.args[2].refresh)
            self.assertEqual((await self.client.get(self.cb)).status, 410)
            self.assertEqual((await self.client.get(self.uri)).status, 410)
            self.assertEqual(mock.await_count, 1)
        self.assertEqual(await self.scalar("SELECT COUNT(*) FROM personagens"), 0)
        self.assertEqual(await self.scalar("SELECT COUNT(*) FROM fontes"), 0)

    async def test_conta_google_diferente(self):
        r = await self.seguir(await self.inicio(), "discord")
        self.prov.versao_arquivo.side_effect = ["1", ErroProvedor("acesso")]
        r = await self.seguir(r, "google", F1)
        self.prov.conta = "outra"
        with patch.object(gc, "copiar") as mock:
            await self.seguir(r, "google", gc.MODELO)
            self.assertEqual((await self.resultado())["estado"], "erro")
            mock.assert_not_awaited()

    async def test_discord_diferente(self):
        self.prov.usuario = "777"
        await self.seguir(await self.inicio(), "discord")
        self.assertEqual((await self.resultado())["estado"], "erro")
        self.assertEqual(self.prov.logins_google, 0)

    async def test_recusa_sem_cookie(self):
        r = await self.inicio()
        self.client.session.cookie_jar.clear()
        self.assertEqual((await self.seguir(r, "discord")).status, 403)

    async def test_sem_privilegio_de_troca(self):
        self.assertEqual((await self.api(arquivo=gc.MODELO)).status, 400)
        self.assertEqual((await self.api(arquivo=F1, confirmar="sim")).status, 400)
        self.assertEqual((await self.api(arquivo="https://exemplo.org")).status, 400)
        self.prov.presente = False
        self.assertEqual((await self.api(arquivo=F1)).status, 403)

    async def test_sem_acesso_nao_cria_copia(self):
        with patch.object(gc.Google, "fonte", side_effect=gc.AcessoNegado("sem acesso")), patch.object(gc, "enviar") as enviar:
            r = await self.seguir(await self.inicio(), "discord")
            await self.seguir(r, "google", F1)
            self.assertEqual((await self.resultado())["estado"], "erro")
            enviar.assert_not_awaited()
