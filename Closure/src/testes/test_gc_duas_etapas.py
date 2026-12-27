"""As duas idas ao Google do GC:atualizar. Visto em 27/12/2026: a segunda parecia um erro e o pedido ficava preso."""
from unittest.mock import patch

from carteira_viva import atualizar_discord as gc
from carteira_viva.provedores import ErroProvedor
from testes.test_carteira_web import F1, F2
from testes.test_gc_atualizar_web import TesteAtualizarGC as Base

NEGADO = ErroProvedor("acesso")


class DuasEtapas(Base):
    async def ate_o_modelo(self):
        r = await self.seguir(await self.inicio(), "discord")
        self.prov.versao_arquivo.side_effect = ["1", NEGADO]
        r = await self.seguir(r, "google", F1)
        self.assertEqual((r.status, r.headers["Location"]), (302, self.uri))
        return r

    async def pagina(self, url=None, status=200):
        r = await self.client.get(url or self.uri, allow_redirects=False)
        self.assertEqual(r.status, status, await r.text())
        self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.content_type, "text/html")
        return r, await r.text()

    async def cancelar(self, r, arquivo):
        """Abre o Google pela página e fecha a janela."""
        texto = await r.text()
        estado = gc.html.unescape(texto).split("state=")[1].split("&")[0]
        return await self.client.get(f"/oauth/google/retorno?state={estado}&error=access_denied", allow_redirects=False)

    async def test_segunda_etapa_explica_e_termina(self):
        await self.ate_o_modelo()
        r, texto = await self.pagina()
        for trecho in ("Etapa 2 de 2", "Não é erro", "mesma conta", "Ficha Oficial"):
            self.assertIn(trecho, texto)
        self.assertNotIn(F1, texto)  # o link desta etapa só leva o modelo
        self.prov.versao_arquivo.side_effect = None
        with patch.object(gc, "copiar", return_value=dict(estado="conferida", arquivo=F2, revisar=[], alertas=[])):
            await self.seguir(r, "google", gc.MODELO)
            self.assertEqual((await self.resultado())["estado"], "conferida")

    async def test_fechar_o_google_nao_mata_o_pedido(self):
        await self.ate_o_modelo()
        r, _ = await self.pagina()
        r = await self.cancelar(r, gc.MODELO)
        self.assertEqual((r.status, r.headers["Location"]), (302, self.uri))
        r, texto = await self.pagina()
        self.assertIn("Etapa 2 de 2", texto)
        self.assertIn("Tente de novo", texto)
        self.assertNotIn("Tente de novo", (await self.pagina())[1])  # o recado aparece uma vez
        self.assertEqual((await self.resultado())["estado"], "aguardando")

    async def test_repetir_o_comando_volta_para_a_etapa_em_que_parou(self):
        await self.ate_o_modelo()
        dados = await (await self.api(arquivo=F1)).json()
        self.assertEqual(dados["protocolo"], self.cod)
        self.assertIn("Etapa 2 de 2", (await self.pagina(dados["url"].removeprefix(self.cfg.origem)))[1])

    async def test_outro_navegador_recomeca_pelo_discord(self):
        await self.ate_o_modelo()
        self.client.session.cookie_jar.clear()
        r, texto = await self.pagina(status=409)
        self.assertIn("Começar de novo", texto)
        self.assertNotIn("accounts.google.com", texto)
        # Só olhar o link, como a prévia do Discord faz, não derruba quem está no meio.
        self.assertEqual(next(iter(self.app[gc.PEDIDOS].values())).etapa, "modelo")
        r = await self.client.get(self.uri + "?reiniciar=1", allow_redirects=False)
        self.prov.usuario = "777"
        await self.seguir(r, "discord")
        self.assertEqual((await self.resultado())["estado"], "erro")

    async def test_conta_que_nao_abre_a_ficha_pode_tentar_de_novo(self):
        r = await self.seguir(await self.inicio(), "discord")
        self.prov.versao_arquivo.side_effect = [NEGADO]
        await self.seguir(r, "google", F1)
        r, texto = await self.pagina()
        self.assertIn("Etapa 1 de 2", texto)
        self.assertIn("conta dona", texto)
        self.prov.conta = "a_certa"
        self.prov.versao_arquivo.side_effect = None
        with patch.object(gc, "copiar", return_value=dict(estado="atual")):
            await self.seguir(r, "google", F1)
            self.assertEqual((await self.resultado())["estado"], "atual")

    async def test_modelo_esquecido_na_segunda_etapa(self):
        r = await self.ate_o_modelo()
        self.prov.versao_arquivo.side_effect = ["1", NEGADO]
        await self.seguir(r, "google", gc.MODELO)
        self.assertIn("ainda não foi liberada", (await self.pagina())[1])

    async def test_contas_diferentes_tem_aviso_proprio(self):
        r = await self.ate_o_modelo()
        self.prov.conta = "outra"
        r = await self.seguir(r, "google", gc.MODELO)
        self.assertIn("contas Google diferentes", await r.text())
        res = await self.resultado()
        self.assertEqual(res["estado"], "erro")
        self.assertIn("contas Google diferentes", res["aviso"])


del Base
