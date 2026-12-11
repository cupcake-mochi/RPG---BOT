"""OAuth, cópia, diário e análise usando respostas locais da ficha 2026."""
import unittest
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import httpx

from carteira_viva import criacao
from carteira_viva.consultas import Consultas
from carteira_viva.fluxos import DadosAsync
from carteira_viva.leitura_google import LIMITES_NOVA, faixas_nova
from carteira_viva.modelos import ID_CICLO_2026
from carteira_viva.motor import Motor
from carteira_viva.permissoes import Membro
from carteira_viva.provedores import ErroProvedor, Provedores
from carteira_viva.preencher import Preencher, Mudou, cp
from carteira_viva.preencher_nova import grupo, FONTES, GRADES
from closure_bot.ficha_nova.leitor import mapa, posicao, VERSAO
from testes.test_carteira_banco import Fixtures
from testes.test_carteira_criacao import COPIA, Drive
from testes.test_carteira_provedores import configuracao
from testes.test_carteira_web import ProvedorFicticio
from testes.test_ficha_nova import abas, por


class DriveNovo(Drive):
    def __init__(self):
        super().__init__()
        self.abas = abas()
        self.alterar = False
        self.celulas = {}
        for c in mapa()["campos"]:
            g = grupo(c)
            if not g:
                continue
            k = c["chave"]
            v = {}
            cond = {}
            if g == "treinos":
                cond = {"type": "BOOLEAN"}
                v = {"boolValue": False}
            elif g == "atributos" or k in FONTES:
                cond = {"type": "ONE_OF_RANGE", "values": [{"userEnteredValue": "=" + FONTES.get(k, FONTES.get(g))}]}
            elif k in ("origem", "grau"):
                cond = {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": "Latente" if k == "origem" else "Grau 4"}]}
            self.celulas[c["aba"], c["celula"]] = {"userEnteredValue": v, "dataValidation": {"condition": cond}}

    async def handle_async_request(self, r):
        if r.url.host != "sheets.googleapis.com":
            return await super().handle_async_request(r)
        self.req.append(r)
        obj = {"spreadsheetId": r.url.path.split("/")[3]}
        if r.method == "POST":
            assert r.url.path.endswith(COPIA + ":batchUpdate")
            for req in json.loads(r.content)["requests"]:
                update = req["updateCells"]
                rg = update["range"]
                aba = next(k for k, a in mapa()["abas"].items() if a["gid"] == rg["sheetId"])
                cel = cp._letras(rg["startColumnIndex"] + 1) + str(rg["startRowIndex"] + 1)
                novo = update["rows"][0]["values"][0]["userEnteredValue"]
                self.celulas[aba, cel]["userEnteredValue"] = novo
                por(self.abas, aba, cel, str(next(iter(novo.values()))))
            self.extra["version"] = str(int(self.extra.get("version", "1")) + 1)
            return httpx.Response(200, json={"spreadsheetId": COPIA})
        if "dataValidation" in r.url.params.get("fields", ""):
            obj["sheets"] = []
            for a in GRADES:
                meta = mapa()["abas"][a]
                y, x = posicao(GRADES[a].split(":")[1])
                grade = [{"values": [{} for _ in range(x+1)]} for _ in range(y+1)]
                for (aba, cel), v in self.celulas.items():
                    if aba == a:
                        l, c = posicao(cel)
                        grade[l]["values"][c] = v
                obj["sheets"].append({"properties": {"sheetId": meta["gid"], "title": meta["titulo"]},
                                      "data": [{"rowData": grade}]})
        elif r.url.path.endswith("/values:batchGet") and "valueRenderOption" not in r.url.params:
            obj["valueRanges"] = [{"range": f, "values": [["3"]]} for f in r.url.params.get_list("ranges")]
        elif r.url.path.endswith("/values:batchGet"):
            assert r.url.params["valueRenderOption"] == "FORMATTED_VALUE"
            assert r.url.params.get_list("ranges") == list(faixas_nova().values())
            if self.alterar:
                self.extra["version"] = "2"
            obj["valueRanges"] = []
            for nome, faixa in faixas_nova().items():
                y, x = posicao(LIMITES_NOVA[nome])
                obj["valueRanges"].append({"range": faixa, "values": [v[:x+1] for v in self.abas[nome][:y+1]]})
        else:
            obj["sheets"] = [{"properties": {"title": a["titulo"], "sheetId": a["gid"]}} for a in mapa()["abas"].values()]
        return httpx.Response(200, json=obj)


class ProvedorNovo(ProvedorFicticio):
    validar_arquivo = Provedores.validar_arquivo


class CarteiraNova(Fixtures, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cfg = configuracao(self.pasta / "s.sqlite3", ficha_nova=frozenset({"222"}))
        self.dados = DadosAsync(self.cfg, agora=self.agora)
        await self.dados.iniciar()
        self.p = ProvedorNovo(self.cfg, self.agora)
        self.drive = self.p.transporte = DriveNovo()
        self.s = Consultas(self.dados, self.p, agora=self.agora)
        self.m = Membro("111", "222")

    async def asyncTearDown(self):
        await self.s.fechar()
        await self.p.fechar()
        await self.dados.fechar()

    async def criar(self):
        b = self.dados.chamar
        cid = await b("cadastro.conectar", self.m, conta="conta_ficticia", cliente=self.cfg.google_id, refresh_token="r")
        ref = await b("cadastro.preparar_criacao", self.m, conexao=cid, nome="Ayla", pedido="um")
        with patch("testes.test_carteira_criacao.MODELO", ID_CICLO_2026):
            return await criacao.criar_ficha(self.s, "111", "222", ref, esperas=(0,))

    async def test_da_copia_a_analise_sem_repetir_post(self):
        self.drive.perde_resposta = True
        cartao = await self.criar()
        self.assertEqual(cartao["arquivo"], COPIA)
        self.assertTrue(cartao["ficha_nova"])
        post, = self.drive.posts()
        self.assertTrue(post.url.path.endswith(ID_CICLO_2026 + "/copy"))
        campanhas = self.pasta / "campanhas.json"
        campanhas.write_text("{}")
        self.s.motor = Motor(Path(__file__).resolve().parents[2] / "dados", campanhas)
        analise = await self.s.analisar("111", "222", cartao["id"])
        self.assertEqual(analise["mecanica"], VERSAO)
        self.assertNotEqual(analise["resultado"]["veredito"], "aprovada")
        self.p.cfg = replace(self.cfg, ficha_nova=frozenset())
        with self.assertRaises(ErroProvedor):
            await self.s.analise_salva("111", "222", cartao["id"])

    async def test_rejeita_versao_divergente(self):
        await self.criar()
        self.drive.alterar = True
        with self.assertRaises(ErroProvedor):
            await self.p.ler_nova("a", COPIA)

    async def test_modelo_sondado_nao_certifica_automacoes(self):
        with patch("testes.test_carteira_criacao.MODELO", ID_CICLO_2026):
            previa = await self.p.validar_modelo("a", ID_CICLO_2026, nova=True)
        self.assertEqual(previa["sinais"], ["automacoes_nao_verificadas"])
        self.assertFalse(self.cfg.pode_atualizar("222"))
        self.assertFalse(self.cfg.pode_ficha_nova("223"))

    async def test_preencher_relendo_o_destino_e_checando_confirmacao(self):
        cartao = await self.criar()
        preencher = Preencher(self.s, self.p)
        args = "111", "222", cartao["id"]
        st = await preencher.estado(*args)
        self.assertEqual(sum(map(len, st["nova"].values())), 65)
        self.assertEqual(st["nova"]["origem"]["origem"]["menu"], ["Latente"])
        base = st["bases"]["identidade"]
        async def salvar(b, valor, confirmados=()):
            return await preencher.salvar(*args, "identidade", base=b, dados={"nome": valor}, confirmados=confirmados)
        st = await salvar(base, "=A1")
        self.assertEqual(self.drive.celulas["principal", "AO25"]["userEnteredValue"], {"stringValue": "=A1"})
        self.assertFalse((await salvar(base, "=A1"))["gravou"])
        with self.assertRaises(Mudou):
            await salvar(base, "Bia")
        with self.assertRaises(cp.JaPreenchido):
            await salvar(st["bases"]["identidade"], "Bia")
        st = await salvar(st["bases"]["identidade"], "Bia", ["nome"])
        self.assertEqual(st["nova"]["identidade"]["nome"]["valor"], "Bia")
        st = await preencher.salvar(*args, "atributos", base=st["bases"]["atributos"], dados={"atributo.forca.base": 3})
        self.assertEqual(st["nova"]["atributos"]["atributo.forca.base"]["valor"], 3)
        self.drive.celulas["principal", "AO25"]["userEnteredValue"] = {"formulaValue": "=A1"}
        with self.assertRaises(cp.Recusa):
            await preencher.estado(*args)
