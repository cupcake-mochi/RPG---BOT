"""A Carteira em qualquer servidor do bot, sem que cargo ou configuração de um servidor valha em outro."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

import httpx
from aiohttp.test_utils import TestClient, TestServer

from carteira_viva import provedores as pv
from carteira_viva.provedores import ErroProvedor, Provedores
from carteira_viva.segredos import AcessoNegado
from carteira_viva.web import DADOS, criar_app
from testes.test_carteira_provedores import configuracao

A, B, SEM_BOT = "111", "900", "800"  # A está na configuração; B só tem o bot; em SEM_BOT o bot não entrou
ADMIN_A, ADMIN_B, JOGADOR = "555", "666", "222"


class Discord:
    """Dois servidores com cargos próprios. Tudo que o site pergunta passa por aqui."""
    def __init__(self):
        self.pedidos, self.lista_falha = [], False
        self.bot = [A, B]
        self.dono = {A: "1", B: "2"}
        self.cargos = {A: [dict(id=A, permissions="0"), dict(id="10", permissions="8"), dict(id="11", permissions="0")],
                       B: [dict(id=B, permissions="0"), dict(id="20", permissions="8"), dict(id="21", permissions="0")]}
        self.membros = {(A, ADMIN_A): ["10"], (B, ADMIN_A): [], (B, ADMIN_B): ["20"], (A, ADMIN_B): [],
                        (A, JOGADOR): [], (B, JOGADOR): [], (B, "777"): ["21"], (A, "777"): []}

    def __call__(self, r):
        self.pedidos.append(r.url.path)
        p = r.url.path.removeprefix("/api/v10")
        if p == "/users/@me/guilds":
            if self.lista_falha:
                return httpx.Response(503)
            depois = int(r.url.params["after"])
            return httpx.Response(200, json=[{"id": g} for g in sorted(self.bot, key=int) if int(g) > depois][:200])
        partes = p.strip("/").split("/")
        g = partes[1]
        if g not in self.bot:
            return httpx.Response(403)
        if len(partes) == 4:
            cargos = self.membros.get((g, partes[3]))
            return httpx.Response(404) if cargos is None else httpx.Response(200, json={"user": {"id": partes[3]}, "roles": cargos})
        return httpx.Response(200, json=self.cargos[g] if len(partes) == 3 else {"owner_id": self.dono[g]})


class ServidoresDoBot(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.d = Discord()
        self.p = Provedores(configuracao(Path("nao-criar.sqlite3")), transporte=httpx.MockTransport(self.d))

    async def test_servidor_fora_da_configuracao_funciona(self):
        self.assertEqual((await self.p.membro(B, JOGADOR)).servidor, B)

    async def test_servidor_sem_o_bot_para_antes_do_discord(self):
        for _ in range(5):
            with self.assertRaises(AcessoNegado):
                await self.p.membro(SEM_BOT, JOGADOR)
        self.assertEqual(self.d.pedidos, ["/api/v10/users/@me/guilds"])

    async def test_id_invalido(self):
        for g in ("", "abc", "1/../2", "9" * 23, None, 900):
            with self.subTest(g=g), self.assertRaises(AcessoNegado):
                await self.p.membro(g, JOGADOR)
        self.assertEqual(self.d.pedidos, [])

    async def test_quem_nao_participa_continua_fora(self):
        with self.assertRaises(AcessoNegado):
            await self.p.membro(B, "444")

    async def test_admin_de_um_servidor_nao_e_admin_do_outro(self):
        self.assertTrue((await self.p.membro(A, ADMIN_A)).administrador)
        no_b = await self.p.membro(B, ADMIN_A)
        self.assertFalse(no_b.administrador or no_b.dono_servidor or no_b.gerenciar_servidor)

    async def test_mais_de_duzentos_servidores(self):
        self.d.bot += [str(n) for n in range(1000, 1450)]
        self.d.dono["1449"], self.d.cargos["1449"], self.d.membros["1449", JOGADOR] = "2", [], []
        self.assertEqual((await self.p.membro("1449", JOGADOR)).servidor, "1449")

    async def test_lista_fora_do_ar_nao_derruba_os_ja_configurados(self):
        self.d.lista_falha = True
        self.assertTrue((await self.p.membro(A, JOGADOR)).presente)
        with self.assertRaises(ErroProvedor):
            await self.p.membro(B, JOGADOR)

    async def test_bot_que_entrou_depois_aparece(self):
        self.d.bot = [A]
        with self.assertRaises(AcessoNegado):
            await self.p.membro(B, JOGADOR)
        self.d.bot = [A, B]
        self.p._servidores_em -= pv.SERVIDORES_RELER
        self.assertTrue((await self.p.membro(B, JOGADOR)).presente)


class CargosPorServidor(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Discord()
        self.cfg = replace(configuracao(Path(self.tmp.name) / "db.sqlite3"), migracao_servidores=frozenset({A}))
        self.p = Provedores(self.cfg, transporte=httpx.MockTransport(self.d))
        self.app = criar_app(self.cfg, provedores=self.p)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def b(self, metodo, *a, **k):
        return await self.app[DADOS].chamar("cadastro." + metodo, *a, **k)

    async def acao(self, acao, servidor, usuario, **k):
        return await self.client.post("/interno/galeria/acao/" + acao, json=dict(servidor=servidor, usuario=usuario, **k),
                                      headers={"Authorization": "Bearer " + self.cfg.servico_token})

    async def ficha(self, servidor, arquivo):
        m = await self.p.membro(servidor, JOGADOR)
        c = await self.b("conectar", m, conta="conta", cliente=self.cfg.google_id, refresh_token="ficticio")
        return (await self.b("cadastrar", m, conexao=c, arquivo=arquivo, nome="Exemplo", contrato="analise-12",
                             responsabilidade=True, pedido=arquivo))["id"]

    async def revisores(self, servidor):
        admin = ADMIN_A if servidor == A else ADMIN_B
        return (await self.b("configuracao_cartoes", await self.p.membro(servidor, admin)))["revisores"]

    async def test_admin_so_autoriza_cargo_no_proprio_servidor(self):
        self.assertEqual((await self.acao("cargo_revisor", B, ADMIN_A, cargo="21", permitir=True)).status, 403)
        self.assertEqual((await self.acao("cargo_revisor", A, ADMIN_B, cargo="11", permitir=True)).status, 403)
        self.assertEqual((await self.acao("cargo_revisor", B, ADMIN_B, cargo="21", permitir=True)).status, 200)
        self.assertEqual((list(await self.revisores(B)), list(await self.revisores(A))), (["21"], []))

    async def test_revisor_de_um_servidor_nao_abre_ficha_do_outro(self):
        em_a, em_b = await self.ficha(A, "a" * 24), await self.ficha(B, "b" * 24)
        self.assertEqual((await self.acao("cargo_revisor", B, ADMIN_B, cargo="21", permitir=True)).status, 200)
        await self.b("detalhes", await self.p.membro(B, "777"), em_b)
        for servidor, ficha in ((A, em_a), (B, em_a), (A, em_b)):
            with self.subTest(servidor=servidor), self.assertRaises(AcessoNegado):
                await self.b("detalhes", await self.p.membro(servidor, "777"), ficha)
        with self.assertRaises(AcessoNegado):
            await self.b("detalhes", await self.p.membro(B, ADMIN_B), em_a)

    async def test_cargo_autorizado_de_outro_servidor_nao_serve(self):
        em_a = await self.ficha(A, "a" * 24)
        # Mesmo que alguém cadastre em A o número de um cargo de B, ninguém em A tem esse cargo.
        self.assertEqual((await self.acao("cargo_revisor", A, ADMIN_A, cargo="21", permitir=True)).status, 200)
        with self.assertRaises(AcessoNegado):
            await self.b("detalhes", await self.p.membro(A, "777"), em_a)

    async def test_modelo_do_servidor_so_por_admin_dele(self):
        self.assertEqual((await self.acao("configurar_modelo", B, ADMIN_A, escolha="ciclo", revisao=0)).status, 403)
        self.assertEqual((await self.acao("configurar_modelo", B, ADMIN_B, escolha="ciclo", revisao=0)).status, 200)
        self.assertEqual((await self.b("modelos", await self.p.membro(A, ADMIN_A)))["escolha"], "oficiais")

    async def test_ninguem_preenche_ficha_dos_outros(self):
        em_b = await self.ficha(B, "b" * 24)
        for quem in (ADMIN_B, "777"):
            with self.subTest(quem=quem), self.assertRaises(AcessoNegado):
                await self.b("contexto_preencher", await self.p.membro(B, quem), em_b)

    async def test_site_e_atualizacao_em_servidor_sem_o_bot(self):
        self.assertEqual((await self.acao("atualizar", SEM_BOT, JOGADOR, arquivo="z" * 30)).status, 403)
        self.assertEqual((await self.acao("atualizar", B, JOGADOR, arquivo="z" * 30)).status, 200)
        self.assertEqual((await self.client.get("/carteira/abc")).status, 404)


class LiberadoEmTodos(unittest.TestCase):
    def test_uma_lista_preenchida_libera_todos_e_vazia_desliga(self):
        cfg = configuracao(Path("nao-criar.sqlite3"))
        self.assertFalse(cfg.pode_ficha_nova(JOGADOR, B) or cfg.pode_atualizar(JOGADOR, B))
        cfg = replace(cfg, migracao_servidores=frozenset({A}))
        self.assertTrue(cfg.pode_ficha_nova(JOGADOR, B) and cfg.pode_atualizar(JOGADOR, B))
