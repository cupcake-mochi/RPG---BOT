"""Criar e preencher pela ficha oficial de hoje: a cópia recalcula depois de criada e depois de cada salvamento."""
import asyncio
import unittest
from unittest.mock import patch

import httpx

from closure_bot.ficha_nova.leitor import mapa
from carteira_viva.preencher import Mudou, Preencher
from carteira_viva.preencher_nova import FIXAS, RECADO
from carteira_viva.provedores import ErroProvedor
from testes.test_carteira_criacao import COPIA
from testes.test_carteira_layout_novo import CarteiraNova as Base, DriveNovo

DORMIR = asyncio.sleep
ORIGEM = next(c["celula"] for c in mapa()["campos"] if c["chave"] == "origem")


class DriveRecalculando(DriveNovo):
    """`instavel` leituras seguidas encontram a planilha ainda recalculando."""
    instavel = 0
    coluna_fixas, recado = [], ""
    lista_atrasa = None  # leituras até a lista das capacidades trocar, contadas depois da escrita

    async def handle_async_request(self, r):
        resp = await super().handle_async_request(r)
        if r.method == "GET" and r.url.path.endswith("/values:batchGet") and "valueRenderOption" not in r.url.params:
            obj = resp.json()
            for v in obj["valueRanges"]:
                if v["range"] == FIXAS:
                    v["values"] = self.coluna_fixas
                elif v["range"] == RECADO:
                    v["values"] = [[self.recado]]
            resp = httpx.Response(200, json=obj)
        if self.lista_atrasa is not None and r.method == "GET" and r.url.path.endswith("/values:batchGet") \
                and "valueRenderOption" not in r.url.params and self.celulas["principal", ORIGEM]["userEnteredValue"]:
            if self.lista_atrasa == 0:
                obj = resp.json()
                for v in obj["valueRanges"]:
                    if "!CP2" in v["range"] or "!CQ2" in v["range"]:
                        v["values"] = [["Nova"]]
                return httpx.Response(200, json=obj)
            self.lista_atrasa -= 1
        if self.instavel and r.url.params.get("valueRenderOption") == "FORMATTED_VALUE":
            self.instavel -= 1
            self.extra["version"] = str(int(self.extra.get("version", "1")) + 1)
        return resp


class PassoAPasso(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.drive = self.p.transporte = DriveRecalculando()
        espera = patch("asyncio.sleep", lambda *_: DORMIR(0))
        espera.start()
        self.addCleanup(espera.stop)

    async def test_copia_que_ainda_recalcula_e_cadastrada(self):
        self.drive.instavel = 2
        cartao = await self.criar()
        self.assertEqual(cartao["arquivo"], COPIA)
        self.assertEqual(len(self.drive.posts()), 1)

    async def test_copia_que_nunca_assenta_nao_e_cadastrada(self):
        self.drive.instavel = 99
        with self.assertRaises(ErroProvedor) as erro:
            await self.criar()
        self.assertEqual(erro.exception.codigo, "alterada")

    async def test_salvar_espera_a_planilha_recalcular(self):
        cartao = await self.criar()
        preencher, args = Preencher(self.s, self.p), ("111", "222", cartao["id"])
        self.drive.instavel = 1
        st = await preencher.estado(*args)
        enviar = preencher._enviar

        async def enviar_e_recalcular(*a):
            r = await enviar(*a)
            self.drive.instavel = 2
            return r
        with patch.object(preencher, "_enviar", enviar_e_recalcular):
            st = await preencher.salvar(*args, "identidade", base=st["bases"]["identidade"], dados={"nome": "Ayla"})
        self.assertTrue(st["gravou"])
        self.assertEqual(st["nova"]["identidade"]["nome"]["valor"], "Ayla")

    async def test_atributos_com_a_lista_atual_da_oficial(self):
        cartao = await self.criar()
        atributos = ("AQ33", "AQ34", "AQ35", "AQ36", "AQ37")
        preencher, args = Preencher(self.s, self.p), ("111", "222", cartao["id"])
        for lista in ("$IL$2:$IL$245", "$IL$2:$IL$31"):
            with self.subTest(lista=lista):
                for cel in atributos:
                    cond = self.drive.celulas["principal", cel]["dataValidation"]["condition"]
                    cond["values"] = [{"userEnteredValue": "='Listas de Configurações'!" + lista}]
                st = await preencher.estado(*args)
                self.assertEqual({tuple(c["menu"]) for c in st["nova"]["atributos"].values()}, {("3",)})
        for cel in atributos:
            self.drive.celulas["principal", cel]["dataValidation"]["condition"]["values"] = [{"userEnteredValue": "='Outra'!A1:A9"}]
        st = await preencher.estado(*args)
        self.assertEqual({tuple(c["menu"]) for c in st["nova"]["atributos"].values()}, {()})

    async def abrir(self):
        cartao = await self.criar()
        preencher, args = Preencher(self.s, self.p), ("111", "222", cartao["id"])
        return preencher, args, await preencher.estado(*args)

    def escritas(self):
        return [r for r in self.drive.posts() if r.url.path.endswith(":batchUpdate")]

    async def test_passo_seguinte_depois_de_a_planilha_recalcular_sozinha(self):
        """Visto em produção em 27/12/2026: salvar Atributos fazia a Origem ser recusada."""
        preencher, args, st = await self.abrir()
        st = await preencher.salvar(*args, "atributos", base=st["bases"]["atributos"], dados={"atributo.forca.base": 3})
        self.drive.extra["version"] = "900"
        st = await preencher.salvar(*args, "origem", base=st["bases"]["origem"], dados={"origem": "Latente"})
        self.assertTrue(st["gravou"])
        self.assertEqual(len(self.escritas()), 2)

    async def test_edicao_de_verdade_continua_barrada(self):
        preencher, args, st = await self.abrir()
        self.drive.celulas["principal", "AO25"]["userEnteredValue"] = {"stringValue": "Escrito na planilha"}
        with self.assertRaises(Mudou):
            await preencher.salvar(*args, "identidade", base=st["bases"]["identidade"], dados={"nome": "Ayla"})
        self.assertEqual(self.escritas(), [])

    async def test_versao_sobe_entre_ler_e_escrever(self):
        preencher, args, st = await self.abrir()
        ler, vezes = preencher._ler, []

        async def ler_e_subir(*a):
            ficha = await ler(*a)
            vezes.append(1)
            if len(vezes) == 1:
                self.drive.extra["version"] = "900"
            return ficha
        with patch.object(preencher, "_ler", ler_e_subir):
            st = await preencher.salvar(*args, "identidade", base=st["bases"]["identidade"], dados={"nome": "Ayla"})
        self.assertEqual((st["nova"]["identidade"]["nome"]["valor"], len(self.escritas())), ("Ayla", 1))

    async def test_edicao_no_meio_da_repeticao_nao_e_atropelada(self):
        preencher, args, st = await self.abrir()
        ler, vezes = preencher._ler, []

        async def ler_e_editar(*a):
            ficha = await ler(*a)
            vezes.append(1)
            if len(vezes) == 1:
                self.drive.extra["version"] = "900"
                self.drive.celulas["principal", "AO25"]["userEnteredValue"] = {"stringValue": "Escrito na planilha"}
            return ficha
        with patch.object(preencher, "_ler", ler_e_editar), self.assertRaises(Mudou):
            await preencher.salvar(*args, "identidade", base=st["bases"]["identidade"], dados={"nome": "Ayla"})
        self.assertEqual(self.escritas(), [])

    async def test_origem_espera_a_lista_de_capacidades(self):
        preencher, args, st = await self.abrir()
        self.drive.lista_atrasa = 1
        st = await preencher.salvar(*args, "origem", base=st["bases"]["origem"], dados={"origem": "Latente"})
        self.assertEqual(st["nova"]["capacidades"]["origem.marcante"]["menu"], ["Nova"])
        self.assertEqual(len(self.escritas()), 1)
        # A lista que não muda não prende o passo para sempre.
        st = await preencher.salvar(*args, "caminho", base=st["bases"]["caminho"], dados={"caminho": "3"})
        self.assertTrue(st["gravou"])

    async def test_treinos_mostram_as_pericias_do_caminho(self):
        self.drive.coluna_fixas = [["Perícia do Caminho"], ["TRUE"], ["FALSE"], [], ["VERDADEIRO"]]
        self.drive.recado = "Falta escolher 7 perícias e 2 ofícios."
        preencher, args, st = await self.abrir()
        fixas = {c["celula"] for c in st["nova"]["treinos"].values() if c.get("fixa")}
        self.assertEqual(fixas, {"M10", "M13"})
        self.assertEqual(st["recado_treinos"], self.drive.recado)
        # Mostrar não é gravar: só vai para a planilha o que a pessoa marcou.
        antes = len(self.escritas())
        k = next(k for k, c in st["nova"]["treinos"].items() if c["celula"] == "M11")
        st = await preencher.salvar(*args, "treinos", base=st["bases"]["treinos"], dados={k: True})
        self.assertEqual(len(self.escritas()) - antes, 1)
        self.assertEqual(self.drive.celulas["principal", "M10"]["userEnteredValue"], {"boolValue": False})
        self.assertEqual(self.drive.celulas["principal", "M11"]["userEnteredValue"], {"boolValue": True})

    async def test_edicao_da_ficha_sem_essa_coluna_nao_marca_nada(self):
        self.drive.coluna_fixas = [["Outra coisa"], ["TRUE"]]
        self.drive.recado = "#REF!"
        _, _, st = await self.abrir()
        self.assertFalse([k for k, c in st["nova"]["treinos"].items() if "fixa" in c])
        self.assertEqual(st["recado_treinos"], "")


del Base

if __name__ == "__main__":
    unittest.main()
