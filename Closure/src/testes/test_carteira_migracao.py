from copy import deepcopy
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from carteira_viva import migracao as mg, migracao_servico as svc
from carteira_viva.copias_google import DestinoCopia
from carteira_viva.segredos import AcessoNegado, Conflito
from carteira_viva.sessoes import Sessoes
from testes.test_carteira_banco import Fixtures


def por(ficha, nome, endereco, **valor):
    ficha[nome].celulas[endereco] = {"userEnteredValue": valor}


def modelos():
    modelo = {n: mg.Aba(v["id"], tuple(v["tamanho"]), {}, {}) for n, v in mg.FOTO["abas"].items()}
    for i in (221, 433, 645):
        por(modelo, mg.INV, f"X{i}", stringValue="Criar invocações")
    modelo[mg.PRINCIPAL].mesclas["AJ9"] = (15, 22)
    por(modelo, mg.PRINCIPAL, "AJ9", formulaValue="='Dados da capa'!R8")
    por(modelo, mg.PRINCIPAL, "AF11", formulaValue="=2")
    por(modelo, mg.PRINCIPAL, "AF12", formulaValue="=3")
    velha = deepcopy(modelo)
    del velha[mg.AJUSTES]
    por(velha, mg.PRINCIPAL, "AF11", formulaValue="=1")
    foto = deepcopy(mg.FOTO)
    for n, aba in modelo.items():
        foto["abas"][n]["valores"] = mg.resumo(aba.valores())
    foto["edicoes"] = {v: [mg.resumo(f[n].valor(a)) for n, a in mg.ASSINATURAS]
                       for v, f in ((mg.BASE, velha), (mg.ATUAL, modelo))}
    foto["antes"] = {mg.PRINCIPAL: {"AF11": mg.resumo(velha[mg.PRINCIPAL].valor("AF11"))}}
    return velha, modelo, foto


class Plano(TestCase):
    def setUp(self):
        self.velha, self.modelo, foto = modelos()
        self.enterContext(patch.object(mg, "FOTO", foto))

    def test_historico_novo_e_aba_particular(self):
        self.velha["Diário"] = mg.Aba(203, (10, 2), {}, {})
        por(self.velha, "Diário", "A1", stringValue="Recordação")
        plano = mg.planejar(self.velha, self.modelo)
        self.assertEqual(plano.proprias, ["Diário"])
        self.assertIn(mg.AJUSTES, self.modelo)
        self.assertEqual(self.modelo["Diário"].valor("A1"), {"stringValue": "Recordação"})

    def test_conflito_de_nome_ou_id_na_origem_nao_altera_o_destino(self):
        original = deepcopy(self.modelo)
        gid = mg.FOTO["abas"][mg.AJUSTES]["id"]
        for nome, ident in [(mg.AJUSTES, gid), (mg.AJUSTES, 200), (mg.AJUSTES.lower(), 200), ("Diário", gid)]:
            v = deepcopy(self.velha)
            v[nome] = mg.Aba(ident, (40, 9), {}, {})
            with self.assertRaises(mg.Incompativel):
                mg.planejar(v, self.modelo)
            self.assertEqual(self.modelo, original)

    def test_preserva_o_historico_existente_e_recusa_formula_ou_estrutura_alterada(self):
        v = deepcopy(self.modelo)
        por(v, mg.AJUSTES, "A6", stringValue="05/12/2026")
        por(v, mg.AJUSTES, "I35", stringValue="=anotação literal")
        self.assertEqual(mg.edicao(v), mg.ATUAL)
        with self.assertRaises(mg.Incompativel):
            mg.conferir_modelo(v)  # O destino de fábrica precisa estar vazio.
        self.assertFalse(mg.planejar(v, self.modelo).revisar)
        self.assertEqual(v[mg.AJUSTES].valores(), self.modelo[mg.AJUSTES].valores())
        for cel, valor in [("B7", {"formulaValue": "=1"}), ("B5", {"stringValue": "Outro"}),
                            ("A36", {"numberValue": 1})]:
            alterada = deepcopy(v)
            por(alterada, mg.AJUSTES, cel, **valor)
            with self.assertRaises(mg.Incompativel):
                mg.edicao(alterada)
        del v[mg.AJUSTES]
        with self.assertRaises(mg.Incompativel):
            mg.edicao(v)

    def test_campanha_e_notas_do_jogador_com_as_orientacoes_novas(self):
        v, n = self.velha, self.modelo
        por(v, "Configurações", "I50", numberValue=10)
        por(v, "Configurações", "N50", stringValue="Conforme a mesa")
        treino = {"C16": {"boolValue": True}, "D16": {"stringValue": "Especialização extra"},
                  "G16": {"stringValue": "somar"}, "I16": {"numberValue": 1},
                  "L16": {"stringValue": "Item"}, "N16": {"stringValue": "Medalha"}}
        for celula, valor in treino.items():
            por(v, "Configurações", celula, **valor)
        n[mg.PRINCIPAL].celulas["AA36"] = {"note": "Nova regra"}
        v[mg.PRINCIPAL].celulas["AA36"] = {"note": "Regra anterior"}
        mg.FOTO["notas_anteriores"][mg.PRINCIPAL]["AA36"] = [mg.resumo("Regra anterior")]
        n[mg.PRINCIPAL].celulas["C34"] = {"note": "Orientação nova"}
        v[mg.PRINCIPAL].celulas["C34"] = {"note": "Recordação"}
        plano = mg.planejar(v, n)
        self.assertFalse(plano.revisar)
        self.assertEqual(n["Configurações"].valor("I50"), {"numberValue": 10})
        self.assertEqual(n["Configurações"].valor("N50"), {"stringValue": "Conforme a mesa"})
        self.assertEqual({c: n["Configurações"].valor(c) for c in treino}, treino)
        self.assertEqual(n[mg.PRINCIPAL].celulas["AA36"]["note"], "Nova regra")
        self.assertEqual(n[mg.PRINCIPAL].celulas["C34"]["note"], "Orientação nova\n\nRecordação")

    def test_primeiro_quarteto_atual_e_demais_com_formulas_antigas(self):
        v, n = deepcopy(self.modelo), self.modelo
        antigas = mg.FOTO["anteriores_recentes"][mg.INV]
        for i in (1, 2, 3):
            for f in (v, n):
                del f[mg.INV].celulas[f"X{9+212*i}"]
                for c in ("F", "AH", "BJ", "CL"):
                    por(f, mg.INV, f"{c}{11+212*i}", formulaValue='="Identidade"')
        for cel in antigas:
            if mg.posicao(cel)[0] < 220:
                continue
            por(v, mg.INV, cel, formulaValue="=1")
            por(n, mg.INV, cel, formulaValue="=2")
            antigas[cel] = mg.resumo({"formulaValue": "=1"})
        por(v, mg.INV, "CL646", stringValue="Corvo")
        por(v, mg.INV, "CN673", formulaValue="=999")
        self.assertEqual(mg.edicao(v), mg.EXPANDIDA)
        plano = mg.planejar(v, n)
        self.assertEqual(plano.revisar, [mg.INV+"!CN673"])
        self.assertEqual(n[mg.INV].valor("CL646"), {"stringValue": "Corvo"})
        self.assertEqual(mg.edicao(n), mg.ATUAL)

    def test_expansao_anterior_conserva_talento_e_orientacao_atual(self):
        n = self.modelo
        del n[mg.INV].celulas["X221"]
        for c in ("F", "AH", "BJ", "CL"):
            por(n, mg.INV, c + "223", formulaValue='="Invocação"')
        por(n, mg.INV, "AB237", formulaValue="=2")
        n[mg.INV].celulas["L243"] = {"note": "Um lançamento por vez."}
        v = deepcopy(n)
        por(v, mg.INV, "AB237", formulaValue="=COUNTA(O349;X349;F378)")
        por(v, mg.INV, "AC252", stringValue="Instinto")
        v[mg.INV].celulas["L243"] = {"note": "Lembrete da mesa"}
        self.assertEqual(mg.edicao(v), mg.EXPANDIDA)
        plano = mg.planejar(v, n)
        self.assertFalse(plano.revisar)
        self.assertEqual(n[mg.INV].valor("AB237"), {"formulaValue": "=2"})
        self.assertEqual(n[mg.INV].valor("AC252"), {"stringValue": "Instinto"})
        self.assertEqual(n[mg.INV].celulas["L243"]["note"], "Um lançamento por vez.\n\nLembrete da mesa")
        self.assertEqual(mg.edicao(n), mg.ATUAL)

    def test_preserva_texto_em_campo_agora_numerico_e_avisa(self):
        v, n = self.velha, self.modelo
        por(v, mg.INV, "S26", stringValue="2 PE")
        mg.planejar(v, n)
        self.assertEqual(n[mg.INV].valor("S26"), {"stringValue": "2 PE"})
        campo = {"dataValidation": {"condition": {
            "type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": "=OR(ISBLANK(S26);ISNUMBER(S26))"}]}}}
        self.assertTrue(mg.fora_do_menu(dict(campo, userEnteredValue=n[mg.INV].valor("S26"))))
        for valor in ({}, {"numberValue": 0}, {"numberValue": -1.5}, {"formulaValue": "=2"}):
            self.assertFalse(mg.fora_do_menu(dict(campo, userEnteredValue=valor)))

    def test_notas_padrao_de_duas_edicoes_nao_viram_anotacao_do_jogador(self):
        nomes = ("Primeira orientação", "Orientação intermediária")
        mg.FOTO["notas_anteriores"]["Configurações"]["D15"] = [mg.resumo(n) for n in nomes]
        for antiga in nomes:
            self.modelo["Configurações"].celulas["D15"] = {"note": "Atual"}
            self.velha["Configurações"].celulas["D15"] = {"note": antiga}
            mg.planejar(self.velha, self.modelo)
            self.assertEqual(self.modelo["Configurações"].celulas["D15"]["note"], "Atual")

    def test_tipos_dados_ocultos_e_retrato(self):
        v, n = self.velha, self.modelo
        por(v, mg.PRINCIPAL, "AO25", stringValue="=007")
        v[mg.PRINCIPAL].celulas["AO25"].update(note="Recordação", bold=True)
        por(v, mg.PRINCIPAL, "AJ9")
        por(v, mg.PRINCIPAL, "AQ33", formulaValue="=1+2")
        por(v, mg.PRINCIPAL, "AF12", numberValue=999)
        por(v, mg.LISTAS, "IZ2", numberValue=46360)
        por(v, "Missões e XP", "S5", numberValue=0)
        por(v, "Missões e XP", "S527", numberValue=46361)
        por(v, mg.PESSOAL, "AH15", numberValue=2)
        v["Laços"] = mg.Aba(101, (10, 2), {}, {})
        original = mg.assinatura(v)
        p = mg.planejar(v, n)
        self.assertEqual(mg.assinatura(v), original)
        self.assertEqual(p.revisar, ["Ficha Principal!AF12"])
        self.assertEqual(n[mg.PRINCIPAL].valor("AF12"), {"formulaValue": "=3"})
        self.assertEqual(p.imagens, {mg.PRINCIPAL: ["AJ9"]})
        self.assertEqual(p.proprias, ["Laços"])
        for nome, a in [(mg.PRINCIPAL, "AO25"), (mg.PRINCIPAL, "AQ33"), (mg.PESSOAL, "AH15"),
                        (mg.LISTAS, "IZ2"), ("Missões e XP", "S5")]:
            self.assertEqual(n[nome].celulas[a], v[nome].celulas[a])
        self.assertEqual(n[mg.MISSOES].celulas["S527"], {
            "userEnteredValue": {"numberValue": 46361}, "numberFormat": mg.FORMATO_DATA_MISSAO,
        })

    def test_formato_da_data_das_missoes_e_conferido_apos_migrar(self):
        v, n = self.velha, self.modelo
        nome = mg.MISSOES
        gid = n[nome].gid
        data_hora = {"type": "DATE_TIME", "pattern": "dd/mm/yyyy hh:mm"}
        bruto = {"userEnteredValue": {"numberValue": 46375.5},
                 "userEnteredFormat": {"numberFormat": data_hora, "backgroundColorStyle": {"themeColor": "ACCENT1"}}}
        linhas = mg.abas({"sheets": [{"properties": {"sheetId": gid, "title": nome,
            "gridProperties": {"rowCount": 530, "columnCount": 19}}, "data": [
                {"startRow": 4, "startColumn": 18, "rowData": [{"values": [bruto]}]},
                {"startRow": 8, "startColumn": 17, "rowData": [{"values": [bruto, bruto]}]},
                {"startRow": 33, "startColumn": 18, "rowData": [{"values": [bruto]}]},
            ]}]})[nome]
        assert "numberFormat" in linhas.celulas["S9"]
        for a in ("S5", "R9", "S34"):
            self.assertNotIn("numberFormat", linhas.celulas[a])
        v[nome].celulas.update(linhas.celulas)
        lote = mg.planejar(v, n)
        pedidos_data = [p["updateCells"] for p in lote.pedidos
                        if p["updateCells"]["range"] == mg.faixa(gid, 8, 18)]
        self.assertEqual(len(pedidos_data), 1)
        self.assertEqual(set(pedidos_data[0]["fields"].split(",")),
                         {"userEnteredValue", "userEnteredFormat.numberFormat"})
        self.assertEqual(pedidos_data[0]["rows"][0]["values"][0], {
            "userEnteredValue": {"numberValue": 46375.5},
            "userEnteredFormat": {"numberFormat": data_hora},
        })
        assinatura = mg.assinatura(n)
        self.assertEqual(n[nome].celulas["S9"], linhas.celulas["S9"])
        n[nome].celulas["S9"].pop("numberFormat")
        self.assertNotEqual(mg.assinatura(n), assinatura)

    def test_dimensoes_mesclas_e_modelo_alterados(self):
        mg.conferir_modelo(self.modelo)
        por(self.modelo, mg.PESSOAL, "AH15", numberValue=2)
        with self.assertRaises(mg.Incompativel):
            mg.conferir_modelo(self.modelo)
        self.velha[mg.PRINCIPAL].mesclas.clear()
        with self.assertRaises(mg.Incompativel):
            mg.planejar(self.velha, self.modelo)
        self.velha[mg.PRINCIPAL].tamanho = (101, 86)
        with self.assertRaises(mg.Incompativel):
            mg.edicao(self.velha)

    def test_preserva_fonte_tamanho_e_acesso_as_artes_da_ficha(self):
        nome = "Ficha Amaldiçoada"
        velha = mg.Ficha(self.velha)
        nova = mg.Ficha(self.modelo)
        velha.artes_externas = True
        origem, destino = velha[nome], nova[nome]
        for ficha in (velha, nova):
            por(ficha, nome, "B91", formulaValue="=B90")
        origem.formatos["B91"] = {"textFormat": {"fontSize": 10}}
        destino.formatos["B91"] = {"textFormat": {"fontSize": 12}}
        a = {
            "properties": {"title": nome, "sheetId": origem.gid, "hidden": True,
                           "gridProperties": dict(zip(("rowCount", "columnCount"), origem.tamanho))},
            "data": [{"startRow": 31, "startColumn": 27,
                      "rowMetadata": [{"pixelSize": 32}, {"pixelSize": 32}],
                      "columnMetadata": [{"pixelSize": 65}],
                      "rowData": [{"values": [{"userEnteredValue": {"stringValue": "Chão no Ar"},
                          "userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "TOP",
                              "textFormat": {"fontSize": 9, "fontFamily": "Arial", "bold": True},
                              "backgroundColorStyle": {"themeColor": "ACCENT1"}}}]}]}],
        }
        lida = mg.abas({"sheets": [a]})[nome]
        origem.celulas.update(lida.celulas)
        origem.formatos.update(lida.formatos)
        origem.alturas, origem.larguras, origem.oculta = lida.alturas, lida.larguras, lida.oculta
        destino.alturas = {31: 15, 32: 15}
        destino.larguras = {27: 47}
        visual_antes = mg.assinatura_visual(nova)
        plano = mg.planejar(velha, nova)
        self.assertEqual(destino.valor("AB32"), {"stringValue": "Chão no Ar"})
        self.assertEqual(destino.formatos["AB32"], {"wrapStrategy": "WRAP", "verticalAlignment": "TOP",
                                                  "textFormat": {"fontSize": 9, "fontFamily": "Arial"}})
        self.assertEqual(destino.formatos["B91"], {"textFormat": {"fontSize": 10}})
        self.assertEqual((destino.alturas, destino.larguras, destino.oculta),
                         ({31: 32, 32: 32}, {27: 65}, True))
        alturas = next(p["updateDimensionProperties"] for p in plano.pedidos
                       if p.get("updateDimensionProperties", {}).get("range", {}).get("dimension") == "ROWS")
        self.assertEqual((alturas["range"]["startIndex"], alturas["range"]["endIndex"]), (31, 33))
        self.assertTrue(nova.artes_externas)
        self.assertIn({"updateSpreadsheetProperties": {
            "properties": {mg.ARTES_EXTERNAS: True}, "fields": mg.ARTES_EXTERNAS}}, plano.pedidos)
        self.assertNotEqual(mg.assinatura_visual(nova), visual_antes)

    def test_atualizacao_nao_encolhe_as_caixas_de_mecanica_do_modelo(self):
        nome = "Ficha Amaldiçoada"
        self.velha[nome].alturas = {89: 17, 90: 20, 91: 20, 92: 40, 98: 20, 99: 20, 100: 20}
        self.modelo[nome].alturas = {89: 20, 90: 34, 91: 34, 92: 34, 98: 34, 99: 34, 100: 34}
        mg.planejar(self.velha, self.modelo)
        self.assertEqual(self.modelo[nome].alturas,
                         {89: 17, 90: 34, 91: 34, 92: 40, 98: 34, 99: 34, 100: 34})

    def test_atualizacao_preserva_as_alturas_minimas_dos_feiticos_e_aptidoes(self):
        nome = "Ficha Amaldiçoada"
        # Descrição do primeiro feitiço, requisito e anotação de aptidão e último aviso.
        antigas = {135: 20, 142: 22, 158: 100, 398: 20, 400: 12}
        modelo = {135: 46, 142: 49, 158: 88, 398: 93, 400: 20}
        self.velha[nome].alturas = antigas.copy()
        self.modelo[nome].alturas = modelo.copy()
        mg.planejar(self.velha, self.modelo)
        self.assertEqual(self.modelo[nome].alturas, {**modelo, 158: 100, 400: 12})

    def test_preserva_oito_pv_se_invocacao_tem_nome(self):
        for ficha in (self.velha, self.modelo):
            del ficha[mg.INV].celulas["X645"]
            for col in ("F", "AH", "BJ", "CL"):
                por(ficha, mg.INV, col + "647", formulaValue='="Invocação"')
        pv = {"numberValue": 8}
        mg.FOTO["antes"][mg.INV] = {c + "31": mg.resumo(pv) for c in ("F", "AH")}
        por(self.velha, mg.INV, "F646", stringValue="Corvo")
        for a in ("F667", "AH667"):
            por(self.velha, mg.INV, a, **pv)
        mg.planejar(self.velha, self.modelo)
        self.assertEqual(self.modelo[mg.INV].valor("F667"), pv)
        self.assertIsNone(self.modelo[mg.INV].valor("AH667"))

    def test_grupo_fora_de_ordem_e_grupo_parcial(self):
        aba = self.velha[mg.INV]
        del aba.celulas["X645"]
        for col in ("F", "AH", "BJ", "CL"):
            por(self.velha, mg.INV, col + "647", formulaValue='="Invocação"')
        self.assertEqual(mg.quartetos(aba), [3])
        pedidos = mg.criar_quartetos(self.modelo[mg.INV], [3])
        self.assertEqual(pedidos[1]["copyPaste"]["destination"]["startRowIndex"], 644)
        del aba.celulas["BJ647"]
        with self.assertRaises(mg.Incompativel):
            mg.quartetos(aba)


class Anexos(IsolatedAsyncioTestCase):
    async def test_retrato_mesclado_so_remove_a_aba_temporaria(self):
        origem, _, _ = modelos()
        origem["Notas"] = mg.Aba(101, (10, 2), {}, {})
        plano = mg.Plano(proprias=["Notas"], imagens={mg.PRINCIPAL: ["AJ9"]})
        google = SimpleNamespace(copiar_aba=AsyncMock(side_effect=[102, 103]))
        await svc.anexos(google, "antiga", "nova", origem, plano, AsyncMock())
        titulo, copiar, remover = plano.pedidos
        self.assertEqual(titulo["updateSheetProperties"]["properties"], {"sheetId": 102, "title": "Notas"})
        self.assertEqual(copiar["copyPaste"]["source"], mg.faixa(103, 8, 35, 15, 22))
        self.assertEqual(copiar["copyPaste"]["destination"]["sheetId"], origem[mg.PRINCIPAL].gid)
        self.assertEqual(remover, {"deleteSheet": {"sheetId": 103}})


class Diario(Fixtures, TestCase):
    def test_candidata_exige_comparacao_do_mesmo_modelo_e_conteudo(self):
        self.c.config_web = SimpleNamespace(pode_ficha_nova=lambda uid, gid: uid == self.m.usuario)
        fonte = self.c.contexto_preencher(self.m, self.criar(arquivo="o"*25)["id"])
        ref = self.c.preparar_copia_modelo(self.m, conexao=fonte.conexao, modelo=svc.CICLO_2026, pedido="teste")
        self.c.fixar_versao_copia(self.m, ref, "7")
        self.c.armar_envio_copia(self.m, ref)
        def destino(v):
            return DestinoCopia("c"*25, v, ref.operacao, svc.ID_CICLO_2026)
        self.c.registrar_candidata_copia(self.m, ref, destino("1"))
        candidata = self.c.contexto_copia(self.m, ref)["candidata"]
        for modelo, copia in [("8", "b"*64), ("7", "a"*64)]:
            with self.assertRaises(Conflito):
                self.c.registrar_destino_copia(self.m, ref, destino("2"),
                    comparacao=(candidata, modelo, "b"*64, copia))
        self.c.registrar_destino_copia(self.m, ref, destino("2"), comparacao=(candidata, "7", "b"*64, "b"*64))
        self.assertEqual(self.c.contexto_copia(self.m, ref)["versao_destino"], "2")

    def test_dono_cas_e_troca_de_fonte(self):
        self.c.config_web = SimpleNamespace(pode_ficha_nova=lambda uid, gid: uid == self.m.usuario)
        p = self.criar(arquivo="o"*25)
        fonte = self.c.contexto_preencher(self.m, p["id"])
        ref = self.c.preparar_copia_modelo(self.m, conexao=fonte.conexao, modelo=svc.CICLO_2026, pedido="um")
        self.c.fixar_versao_copia(self.m, ref, "7")
        self.c.armar_envio_copia(self.m, ref)
        d = DestinoCopia("c"*25, "1", ref.operacao, svc.ID_CICLO_2026)
        self.c.registrar_candidata_copia(self.m, ref, d)
        self.c.registrar_destino_copia(self.m, ref, d)
        self.c.registrar_migracao(self.m, fonte, ref, None, {"estado": "preparando"})
        with self.assertRaises(Conflito):
            self.c.registrar_migracao(self.m, fonte, ref, None, {"estado": "preparando"})
        with self.assertRaises(AcessoNegado):
            self.c.contexto_preencher(self.admin, p["id"])
        self.c.trocar_arquivo(self.m, p["id"], arquivo=d.arquivo, conexao=fonte.conexao,
                              contrato=svc.VERSAO, revisao=fonte.revisao, pedido=ref.operacao)
        with self.assertRaises(Conflito):
            self.c.conferir_preencher(self.m, fonte)

    def test_seletor_preserva_sessao_e_usa_estado_uma_vez(self):
        from dataclasses import replace
        m = replace(self.m, usuario="222")
        pid = self.criar(m)["id"]
        s = Sessoes(self.c)
        cookie = "a"*43
        sessao = s._gravar(cookie, usuario=m.usuario)
        with self.assertRaises(AcessoNegado):
            s.pedir_modelo(cookie, "outro", m, pid)
        o = s.pedir_modelo(cookie, sessao["csrf"], m, pid)
        r = s.consumir_modelo(cookie, o["estado"])
        self.assertEqual(r["personagem"], pid)
        self.assertEqual(s.identidade(cookie), m.usuario)
        with self.assertRaises(AcessoNegado):
            s.consumir_modelo(cookie, o["estado"])


class Acompanhamento(IsolatedAsyncioTestCase):
    async def test_consulta_lenta_sem_reenvio_ou_acesso_cruzado(self):
        import asyncio
        from carteira_viva.web_carteira import acompanhar
        fim = asyncio.Event()
        iniciar = AsyncMock(side_effect=fim.wait)
        jobs = {}
        r = await acompanhar(jobs, "A", None, iniciar, espera=0)
        self.assertEqual(r["estado"], "andamento")
        with self.assertRaises(Conflito):
            await acompanhar(jobs, "B", r["consulta"], iniciar)
        fim.set()
        self.assertTrue(await acompanhar(jobs, "A", r["consulta"], iniciar))
        self.assertFalse(jobs)
        iniciar.assert_awaited_once()


class Servico(IsolatedAsyncioTestCase):
    def setUp(self):
        velha, modelo, foto = modelos()
        self.enterContext(patch.object(mg, "FOTO", foto))
        por(velha, mg.PRINCIPAL, "AO25", stringValue="Lia")
        self.fonte = SimpleNamespace(arquivo="a"*25, conexao="teste", revisao=1)
        self.ref = SimpleNamespace(operacao="b"*64)
        self.d = dict(origem=svc.ID_CICLO_2026, destino="c"*25, estado="identificada", versao_destino="1")
        self.fichas = {self.fonte.arquivo: velha, self.d["destino"]: modelo}
        self.google = SimpleNamespace(antes=AsyncMock(), destino=AsyncMock(return_value="1"),
            fonte=AsyncMock(return_value=svc.MetadadosOrigem("2", "2026-12-05T12:00:00Z", ("Mestre",))),
            ler=AsyncMock(side_effect=lambda f: deepcopy(self.fichas[f])),
            lote=AsyncMock(side_effect=self.gravar))
        self.enterContext(patch.object(svc, "Google", return_value=self.google))
        self.m = SimpleNamespace(servidor="1", usuario="2")
        self.s = SimpleNamespace(_membro=AsyncMock(return_value=self.m), _banco=AsyncMock(side_effect=self.banco),
            _renovar_google=AsyncMock(return_value=(SimpleNamespace(conta="c"), SimpleNamespace(acesso="t"))),
            provedores=SimpleNamespace(versao_arquivo=AsyncMock(return_value="3")))
        self.trocada = False

    def banco(self, metodo, membro, *args, **kwargs):
        if metodo == "contexto_copia" and args[0].operacao != self.ref.operacao:
            raise Conflito("Outra operação")
        if metodo == "registrar_migracao":
            self.assertEqual(args[2], self.d.get("migracao"))
            self.d["migracao"] = args[3]
        if metodo == "trocar_arquivo":
            self.trocada = True
        return {"contexto_preencher": self.fonte, "preparar_copia_modelo": self.ref,
                "contexto_copia": self.d}.get(metodo)

    def gravar(self, arquivo, pedidos):
        self.assertEqual(arquivo, self.d["destino"])
        req = pedidos[0]["updateCells"]
        a = mg.endereco(req["range"]["startRowIndex"], req["range"]["startColumnIndex"])
        self.fichas[arquivo][mg.PRINCIPAL].celulas[a] = req["rows"][0]["values"][0]

    async def rodar(self, confirmar=None):
        return await svc.migrar(self.s, self.m, "personagem", confirmar, sessao=AsyncMock())

    async def test_confirmacao_separada_e_releitura(self):
        r = await self.rodar()
        self.assertFalse(self.trocada)
        self.assertEqual(r["estado"], "conferida")
        with self.assertRaises(Conflito):
            await self.rodar("outro")
        self.assertEqual((await self.rodar(r["operacao"]))["estado"], "trocada")
        self.assertTrue(self.trocada)
        self.google.lote.assert_awaited_once()

    async def test_versao_avancou_apos_criar_copia(self):
        self.google.destino.return_value = "3"
        self.google.sem_edicao = AsyncMock(return_value=False)
        with self.assertRaises(Conflito):
            await self.rodar()
        self.google.lote.assert_not_awaited()
        self.google.sem_edicao.return_value = True
        self.assertEqual((await self.rodar())["estado"], "conferida")
        self.google.lote.assert_awaited_once()

    async def test_candidata_estabiliza_durante_comparacao(self):
        arquivo = self.d["destino"]
        self.d.update(estado="enviada", versao_origem="3",
                      candidata={"arquivo": arquivo, "versao": "1"})
        self.fichas[svc.ID_CICLO_2026] = deepcopy(self.fichas[arquivo])
        self.s.copiar_modelo = AsyncMock(side_effect=Conflito("Candidata mudou"))
        def registrar(metodo, membro, *args, **kwargs):
            if metodo == "registrar_destino_copia":
                _, modelo, original, copia = kwargs["comparacao"]
                self.assertEqual(modelo, "3")
                self.assertEqual(original, copia)
                self.d.update(estado="identificada", versao_destino=args[1].versao)
                return
            return self.banco(metodo, membro, *args, **kwargs)
        self.s._banco.side_effect = registrar
        self.google.destino.return_value = "4"
        obs = [DestinoCopia(arquivo, v, self.ref.operacao, svc.ID_CICLO_2026) for v in ("2","3","4","4")]
        with patch.object(svc, "observar", AsyncMock(side_effect=obs)):
            self.assertEqual((await self.rodar())["estado"], "conferida")
        self.s.copiar_modelo.assert_awaited_once()
        self.google.lote.assert_awaited_once()

    async def test_versao_avancou_durante_leitura(self):
        self.google.destino.side_effect = ["1"] + ["2"] * 12
        self.google.sem_edicao = AsyncMock(return_value=True)
        self.assertEqual((await self.rodar())["estado"], "conferida")
        self.google.sem_edicao.assert_awaited_once_with(self.d["destino"], "2")
        self.google.lote.assert_awaited_once()

    async def test_arquivo_recente_exige_assinatura_integral_do_modelo(self):
        destino = self.d["destino"]
        origem = self.fichas[self.fonte.arquivo]
        oficial = mg.assinatura(self.fichas[destino])
        async def copiar():
            return await svc.transferir(self.google, self.fonte.arquivo, self.google.fonte.return_value,
                origem, mg.edicao(origem), [], self.ref, self.d, "pedido", AsyncMock(),
                assinatura_modelo=oficial)
        aba = self.fichas[destino][mg.PRINCIPAL]
        aba.celulas["AF11"]["note"] = "Minha nota"
        with self.assertRaisesRegex(Conflito, "diverge"):
            await copiar()
        self.google.lote.assert_not_awaited()
        del aba.celulas["AF11"]["note"]
        self.google.destino.side_effect = ["1", "2", "2", "3"] + ["3"] * 12
        self.assertEqual((await copiar())["estado"], "conferida")
        self.google.lote.assert_awaited_once()

    async def test_copyto_avanca_duas_vezes_sem_nova_escrita(self):
        destino = self.d["destino"]
        base = mg.assinatura(self.fichas[destino])
        validar = AsyncMock(side_effect=["2", "3", "4", "4"])
        versao = await svc.conferir_anexos(self.google, destino, validar, base)
        self.assertEqual(versao, "4")
        self.assertEqual(self.google.ler.await_count, 3)
        self.google.lote.assert_not_awaited()

    async def test_copyto_nao_aceita_mudanca_no_anexo(self):
        destino = self.d["destino"]
        grade = deepcopy(self.fichas[destino])
        base = mg.assinatura(grade)
        grade["Extra"] = mg.Aba(123, (5, 5), {}, {})
        nova = deepcopy(grade)
        por(nova, "Extra", "A1", stringValue="Mudou")
        self.google.ler.side_effect = [grade, nova]
        with self.assertRaisesRegex(Conflito, "anexos"):
            await svc.conferir_anexos(self.google, destino, AsyncMock(side_effect=["2", "3"]), base)
        self.google.lote.assert_not_awaited()

    async def test_versao_avanca_durante_preparacao_sem_edicao(self):
        self.google.destino.side_effect = ["1", "1"] + ["2"] * 12
        self.google.sem_edicao = AsyncMock(return_value=True)
        self.assertEqual((await self.rodar())["estado"], "conferida")
        self.google.sem_edicao.assert_awaited_once_with(self.d["destino"], "2")
        self.google.lote.assert_awaited_once()

    async def test_mudanca_de_conteudo_apesar_de_horario_igual(self):
        self.google.destino.side_effect = ["1", "1"] + ["2"] * 12
        async def alterar(*_):
            por(self.fichas[self.d["destino"]], mg.PRINCIPAL, "AO25", stringValue="Outra")
            return True
        self.google.sem_edicao = AsyncMock(side_effect=alterar)
        with self.assertRaises(Conflito):
            await self.rodar()
        self.google.lote.assert_not_awaited()

    async def test_releitura_estavel_apos_gravacao(self):
        versoes = iter(["2", "3", "3"])
        self.google.destino.side_effect = lambda *_: next(versoes) if self.google.lote.await_count else "1"
        self.assertEqual((await self.rodar())["estado"], "conferida")
        self.google.lote.assert_awaited_once()

    async def test_perda_da_resposta_final(self):
        def perder(*args):
            self.gravar(*args)
            raise TimeoutError
        self.google.lote.side_effect = perder
        self.assertEqual((await self.rodar())["estado"], "conferida")
        self.google.lote.assert_awaited_once()

    async def test_interrupcao_ao_copiar_aba_nao_repete_nem_troca(self):
        self.fichas[self.fonte.arquivo]["Notas"] = mg.Aba(101, (10, 2), {}, {})
        self.google.copiar_aba = AsyncMock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            await self.rodar()
        self.assertEqual((await self.rodar())["estado"], "incompleta")
        self.google.copiar_aba.assert_awaited_once()
        self.google.lote.assert_not_awaited()
        self.assertFalse(self.trocada)

    async def test_falha_antes_de_gravar_lote_bloqueia_confirmacao(self):
        self.google.lote.side_effect = TimeoutError
        with patch.object(svc.asyncio, "sleep", AsyncMock()):
            self.assertEqual((await self.rodar())["estado"], "incompleta")
        self.assertEqual((await self.rodar(self.ref.operacao))["estado"], "incompleta")
        self.google.lote.assert_awaited_once()
        self.assertFalse(self.trocada)

    async def test_drive_muda_a_versao_da_origem_depois_da_gravacao(self):
        async def gravar(*args):
            self.gravar(*args)
            dado = self.google.fonte.return_value
            self.google.fonte.return_value = svc.MetadadosOrigem("3", dado.modificado, dado.acessos)
        self.google.lote.side_effect = gravar
        r = await self.rodar()
        self.assertEqual(r["estado"], "conferida")
        self.assertEqual((await self.rodar(r["operacao"]))["estado"], "trocada")
        self.google.lote.assert_awaited_once()

    async def test_versao_nova_sem_horario_novo_ainda_exige_conteudo_identico(self):
        async def gravar(*args):
            self.gravar(*args)
            dado = self.google.fonte.return_value
            self.google.fonte.return_value = svc.MetadadosOrigem("3", dado.modificado, dado.acessos)
            por(self.fichas[self.fonte.arquivo], mg.PRINCIPAL, "AO25", stringValue="Editado")
        self.google.lote.side_effect = gravar
        with self.assertRaisesRegex(Conflito, "conteúdo"):
            await self.rodar()
        self.assertEqual((await self.rodar(self.ref.operacao))["estado"], "incompleta")
        self.assertFalse(self.trocada)
        self.google.lote.assert_awaited_once()

    async def test_mudanca_real_de_permissao_exige_nova_conferencia(self):
        async def gravar(*args):
            self.gravar(*args)
            dado = self.google.fonte.return_value
            self.google.fonte.return_value = svc.MetadadosOrigem(
                "3", dado.modificado, dado.acessos, (("m", "user", "writer"),))
        self.google.lote.side_effect = gravar
        with self.assertRaisesRegex(Conflito, "origem mudou"):
            await self.rodar()
        self.assertFalse(self.trocada)
        self.google.lote.assert_awaited_once()

    async def test_edicao_em_qualquer_ficha_impede_troca(self):
        await self.rodar()
        for ficha in self.fichas.values():
            por(ficha, mg.PRINCIPAL, "AO25", stringValue="Outra")
            self.assertEqual((await self.rodar(self.ref.operacao))["estado"], "incompleta")
            self.assertFalse(self.trocada)
            por(ficha, mg.PRINCIPAL, "AO25", stringValue="Lia")
