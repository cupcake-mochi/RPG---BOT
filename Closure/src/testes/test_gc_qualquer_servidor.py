"""GC:atualizar em qualquer servidor do bot. A posse da ficha continua conferida no Google."""
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from carteira_viva import atualizar_discord as gc
from carteira_viva.provedores import Provedores
from carteira_viva.segredos import AcessoNegado
from testes.test_carteira_web import F1, F2
from testes.test_gc_atualizar_web import TesteAtualizarGC as Base

FORA = "999"  # o bot está lá, mas a Carteira não atende esse servidor


class QualquerServidor(Base):
    async def abrir_cliente(self):
        await super().abrir_cliente()
        self.membros = {("111", "222"), (FORA, "222"), ("111", "333")}

        async def json(url, token, **k):
            if url.endswith("/guilds?limit=200&after=0"):
                return [{"id": g} for g in ("111", FORA)]
            if "/members/" not in url:
                return [] if url.endswith("/roles") else {"owner_id": "1"}
            _, _, resto = url.partition("/guilds/")
            servidor, _, usuario = resto.partition("/members/")
            if not self.prov.presente or (servidor, usuario) not in self.membros:
                raise AcessoNegado("Membro indisponível")
            return {"user": {"id": usuario}, "roles": []}
        self.prov._json = json
        self.prov.membro = Provedores.membro.__get__(self.prov)

    async def api_em(self, servidor, uid="222", **d):
        return await self.client.post("/interno/galeria/acao/atualizar", json=dict(servidor=servidor, usuario=uid, **d),
                                      headers={"Authorization": "Bearer " + self.cfg.servico_token})

    async def test_atualiza_de_servidor_fora_da_carteira(self):
        self.assertNotIn(FORA, self.cfg.servidores)
        r = await self.api_em(FORA, arquivo=F1)
        self.assertEqual(r.status, 200, await r.text())
        dados = await r.json()
        self.cod = dados["protocolo"]
        r = await self.client.get(dados["url"].removeprefix(self.cfg.origem), allow_redirects=False)
        r = await self.seguir(r, "discord")
        with patch.object(gc, "copiar", return_value=dict(estado="conferida", arquivo=F2, revisar=[], alertas=[])):
            r = await self.seguir(r, "google", F1)
            self.assertEqual(r.status, 200, await r.text())
            for _ in range(40):
                res = await (await self.api_em(FORA, protocolo=self.cod)).json()
                if res["estado"] != "processando":
                    break
                await gc.asyncio.sleep(.01)
        self.assertEqual(res["estado"], "conferida")
        self.assertEqual(await self.scalar("SELECT COUNT(*) FROM personagens"), 0)
        self.assertEqual(await self.scalar("SELECT COUNT(*) FROM servidores"), 0)

    async def test_quem_nao_esta_no_servidor_e_recusado(self):
        self.assertEqual((await self.api_em(FORA, uid="444", arquivo=F1)).status, 403)
        self.assertEqual((await self.api_em("888", arquivo=F1)).status, 403)

    async def test_ficha_de_outra_pessoa_e_recusada(self):
        r = await self.api_em(FORA, arquivo=F1)
        dados = await r.json()
        self.cod = dados["protocolo"]
        r = await self.client.get(dados["url"].removeprefix(self.cfg.origem), allow_redirects=False)
        r = await self.seguir(r, "discord")
        with patch.object(gc.Google, "fonte", side_effect=gc.AcessoNegado("não é dona")), patch.object(gc, "enviar") as enviar:
            await self.seguir(r, "google", F1)
            for _ in range(40):
                res = await (await self.api_em(FORA, protocolo=self.cod)).json()
                if res["estado"] != "processando":
                    break
                await gc.asyncio.sleep(.01)
        self.assertEqual(res["estado"], "erro")
        self.assertIn("dona da ficha", res["aviso"])
        enviar.assert_not_called()

    def test_desligado_sem_servidor_de_migracao(self):
        with self.assertRaises(AcessoNegado):
            gc.autorizar(replace(self.cfg, migracao_servidores=frozenset(), atualizar=frozenset()), "111", "222")


del Base
