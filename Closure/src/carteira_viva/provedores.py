"""OAuth e leituras mínimas em provedores oficiais; sem escrita em planilhas."""
from contextlib import suppress
from dataclasses import dataclass, field
import asyncio
import json
import math
import logging
import re
import secrets
import time
from urllib.parse import quote, urlencode

from authlib.integrations.httpx_client import AsyncOAuth2Client
from authlib.integrations.base_client.errors import OAuthError
from authlib.oauth2.rfc6749.errors import OAuth2Error
import httpx

from .config_web import ConfigWeb
from .permissoes import Membro
from .segredos import AcessoNegado, ErroCarteira

DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"
MIME = "application/vnd.google-apps.spreadsheet"
# Mesmos formatos que o bot conhece (closure_bot.ficha_corretor.FORMATOS_CONHECIDOS);
# um teste trava os dois juntos. O 13 ficou de fora até 21/11/2026 e o site
# recusava o modelo de ficha atual.
FORMATOS_ANALISE = frozenset({1, 2, 4, 11, 12, 13})
# Modelo do servidor: R53 no formato 12 (ficha viva) ou 13 (ANALISE exportada,
# mesmas abas e as chaves analise.estado/analise.exportada_em no fim).
MODELO_CONTRATOS = ("analise-12", "analise-13")
DISCORD = "https://discord.com/api/v10"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
AUTORIZAR = {"discord": "https://discord.com/oauth2/authorize",
             "google": "https://accounts.google.com/o/oauth2/v2/auth"}
ARQUIVO = re.compile(r"[A-Za-z0-9_-]{20,200}\Z")
SNOWFLAKE = re.compile(r"[0-9]{1,22}\Z")
SERVIDORES_VALEM = 600  # segundos com a mesma lista de servidores do bot
SERVIDORES_RELER = 30  # intervalo mínimo para reler por causa de um servidor desconhecido


class ErroProvedor(ErroCarteira):
    def __init__(self, codigo="provedor"):
        self.codigo = codigo
        super().__init__("Não foi possível confirmar o acesso. Reabra a conexão ou tente novamente.")


class MembroAusente(AcessoNegado):
    codigo = 'membro_ausente'


def _espera_429(cabecalhos):
    """Segundos pedidos pelo 429, ou None se for limite global ou espera longa demais."""
    if str(cabecalhos.get("x-ratelimit-global", "")).lower() == "true":
        return None
    for nome in ("retry-after", "x-ratelimit-reset-after"):
        try:
            espera = float(cabecalhos.get(nome, ""))
        except ValueError:
            continue
        if math.isfinite(espera) and 0 <= espera <= ESPERA_429_MAX:
            return espera
        return None
    return None


MODIFICADO = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?Z')


class VersaoAlterada(ErroProvedor):
    """Dados técnicos só para o diário interno; mensagem pública permanece genérica."""
    def __init__(self, esperada, observada):
        super().__init__('alterada')
        self.esperada, self.observada = esperada, observada

    def __repr__(self):
        return '<VersaoAlterada>'


@dataclass(frozen=True)
class TokenGoogle:
    acesso: str = field(repr=False)
    refresh: str | None = field(repr=False)
    expira: float


# Discord limita GET de membro a 5 por segundo no servidor e responde 429 com o
# tempo de espera. Esperar e repetir é o que a API pede; desistir na hora virava
# "tente novamente" pro jogador. Espera longa (limite global) continua falhando.
ESPERA_429_MAX = 5.0
TENTATIVAS_429 = 3


class Provedores:
    def __init__(self, cfg: ConfigWeb, *, transporte=None, agora=time.time):
        self.cfg, self.transporte, self.agora = cfg, transporte, agora
        self._servidores_bot, self._servidores_em = frozenset(), -math.inf
        self._trava_servidores = asyncio.Lock()
        self._http = None  # (loop, transporte, cliente): conexão reaproveitada, nunca resposta

    def _cliente_http(self):
        """Pool HTTP do loop atual. Reaproveita a conexão TLS; cada GET continua novo.

        Um `/personagens` faz dezenas de GETs no Discord. Abrir conexão em cada um
        custava mais que a própria consulta (medido em 22/11/2026: 0,63 s → 0,33 s
        por GET). Não guarda resposta nem autorização: só o socket.
        """
        loop = asyncio.get_running_loop()
        if (self._http is None or self._http[0] is not loop or self._http[1] is not self.transporte or
                self._http[2].is_closed):
            # Transporte trocado (testes) ou loop novo: pool novo.
            self._http = (loop, self.transporte, httpx.AsyncClient(
                timeout=15, follow_redirects=False, trust_env=False, transport=self.transporte))
        return self._http[2]

    async def fechar(self):
        if self._http is not None and not self._http[2].is_closed:
            with suppress(RuntimeError):
                await self._http[2].aclose()
        self._http = None

    def _cliente(self, provedor, estado=None):
        google = provedor == "google"
        return AsyncOAuth2Client(
            self.cfg.google_id if google else self.cfg.discord_id,
            self.cfg.google_secret if google else self.cfg.discord_secret,
            token_endpoint_auth_method="client_secret_post", state=estado,
            scope=DRIVE_FILE if google else "identify", code_challenge_method="S256",
            redirect_uri=self.cfg.origem + f"/oauth/{provedor}/retorno",
            timeout=15, follow_redirects=False, trust_env=False, transport=self.transporte)

    def autorizar(self, provedor: str, estado: str, verificador: str, *, modelo: str | None = None,
                  temporario: bool = False) -> str:
        if provedor not in AUTORIZAR:
            raise ErroProvedor()
        # create_authorization_url não realiza rede. Fecha-se o cliente no callback
        # real; aqui usamos o núcleo OAuth sem abrir um pool HTTP.
        from authlib.oauth2.client import OAuth2Client
        google = provedor == "google"
        client = OAuth2Client(None, client_id=self.cfg.google_id if google else self.cfg.discord_id,
                              scope=DRIVE_FILE if google else "identify",
                              redirect_uri=self.cfg.origem + f"/oauth/{provedor}/retorno",
                              code_challenge_method="S256")
        extras = {"access_type": "online" if temporario else "offline", "prompt": "consent select_account",
                  "include_granted_scopes": "false"} if google else {}
        if modelo is not None:
            if not google or not ARQUIVO.fullmatch(modelo):
                raise ErroProvedor()
            # Seletor do Google por redirecionamento, filtrado no modelo: sem quadro e
            # sem cookie de terceiros (o seletor em quadro não abriu no Brave, 24/11).
            # drive.file só enxerga o modelo depois que o jogador escolhe ele ali.
            extras |= {"trigger_onepick": "true", "file_ids": modelo}
        url, _ = client.create_authorization_url(AUTORIZAR[provedor], state=estado,
                                                  code_verifier=verificador, **extras)
        return url

    async def trocar_codigo(self, provedor, *, estado, verificador, retorno):
        endpoint = GOOGLE_TOKEN if provedor == "google" else DISCORD + "/oauth2/token"
        try:
            async with self._cliente(provedor, estado) as client:
                token = await client.fetch_token(endpoint, authorization_response=retorno,
                                                  code_verifier=verificador)
        except (OAuthError, OAuth2Error) as exc:
            erro = exc.error if exc.error in {"invalid_client", "invalid_grant", "invalid_request", "invalid_scope", "access_denied", "unauthorized_client", "unsupported_grant_type"} else type(exc).__name__
            logging.getLogger(__name__).warning("Retorno OAuth %s recusado (%s)", provedor, erro)
            raise ErroProvedor("oauth") from None
        except (httpx.HTTPError, ValueError) as exc:
            logging.getLogger(__name__).warning("Retorno OAuth %s indisponível (%s)", provedor, type(exc).__name__)
            raise ErroProvedor("oauth") from None
        esperado = {DRIVE_FILE} if provedor == "google" else {"identify"}
        # O Discord inclui applications.commands já concedido pela instalação.
        # O login só pede/usa identify; nenhum outro escopo extra é aceito.
        permitido = esperado | ({"applications.commands"} if provedor == "discord" else set())
        scope = token.get("scope")
        if scope is not None and (not isinstance(scope, str) or not esperado <= set(scope.split()) <= permitido):
            valores = set(scope.split()) if isinstance(scope, str) else set()
            nomes = valores & {"identify", "applications.commands", "bot", "email", "guilds", "connections", DRIVE_FILE}
            logging.getLogger(__name__).warning("Escopo OAuth %s recusado (tipo=%s, conhecidos=%s, outros=%d)",
                                                provedor, type(scope).__name__, ",".join(sorted(nomes)), len(valores - nomes))
            raise ErroProvedor("escopo")
        if not isinstance(token.get("access_token"), str) or not token["access_token"]:
            raise ErroProvedor("oauth")
        return token

    def token_google(self, token: dict) -> TokenGoogle:
        expira = token.get("expires_at")
        if expira is None and type(token.get("expires_in")) in (int, float):
            expira = self.agora() + token["expires_in"]
        if (type(expira) not in (int, float) or not math.isfinite(expira) or
                expira <= self.agora() + 30 or not isinstance(token.get("access_token"), str)):
            raise ErroProvedor("expirado")
        refresh = token.get("refresh_token")
        if refresh is not None and (not isinstance(refresh, str) or not refresh):
            raise ErroProvedor("oauth")
        return TokenGoogle(token["access_token"], refresh, expira)

    async def _json(self, url: str, token: str, *, bot=False, limite=512 * 1024, membro=False):
        try:
            client = self._cliente_http()
            for tentativa in range(TENTATIVAS_429):
                async with client.stream("GET", url, headers={"Authorization": ("Bot " if bot else "Bearer ") + token}) as resp:
                    if resp.status_code == 429 and tentativa + 1 < TENTATIVAS_429:
                        espera = _espera_429(resp.headers)
                        if espera is not None:
                            await resp.aclose()
                            await asyncio.sleep(espera)
                            continue
                    if membro and resp.status_code == 404:
                        raise MembroAusente('Membro ausente deste servidor.')
                    if resp.status_code != 200:
                        raise ErroProvedor("acesso" if resp.status_code in (401, 403, 404) else "temporario")
                    corpo = bytearray()
                    async for bloco in resp.aiter_bytes():
                        corpo.extend(bloco)
                        if len(corpo) > limite:
                            raise ErroProvedor("tamanho")
                break
            return await asyncio.to_thread(json.loads, corpo)
        except (httpx.HTTPError, ValueError, RecursionError) as exc:
            # Aninhamento profundo dentro do teto de bytes estoura a pilha do
            # parser; recusar como resposta inválida, sem escapar do contrato.
            # MembroAusente também é ValueError; até 22/11/2026 virava "temporario"
            # e a galeria nunca registrava a saída do servidor.
            if isinstance(exc, (ErroProvedor, MembroAusente)):
                raise
            raise ErroProvedor("temporario") from None

    async def versao_arquivo(self, acesso: str, arquivo: str) -> str:
        """Observação autenticada; contador fica como texto, sem perda de precisão."""
        if not isinstance(arquivo, str) or not ARQUIVO.fullmatch(arquivo):
            raise ErroProvedor("arquivo")
        meta = await self._json("https://www.googleapis.com/drive/v3/files/" + arquivo +
                                "?fields=id,mimeType,isAppAuthorized,trashed,version", acesso)
        if (not isinstance(meta, dict) or meta.get("id") != arquivo or
                meta.get("mimeType") != MIME or meta.get("isAppAuthorized") is not True or
                meta.get("trashed") is True or not isinstance(meta.get("version"), str) or
                not re.fullmatch(r"[0-9]{1,30}", meta["version"])):
            raise ErroProvedor("arquivo")
        return meta["version"]

    async def observar_arquivo(self, acesso: str, arquivo: str):
        """Versão e modifiedTime na mesma resposta. A versão sobe sem edição (30/10)."""
        if not isinstance(arquivo, str) or not ARQUIVO.fullmatch(arquivo):
            raise ErroProvedor("arquivo")
        meta = await self._json("https://www.googleapis.com/drive/v3/files/" + arquivo +
                                "?fields=id,mimeType,isAppAuthorized,trashed,version,modifiedTime", acesso)
        if (not isinstance(meta, dict) or meta.get("id") != arquivo or
                meta.get("mimeType") != MIME or meta.get("isAppAuthorized") is not True or
                meta.get("trashed") is True or not isinstance(meta.get("version"), str) or
                not re.fullmatch(r"[0-9]{1,30}", meta["version"]) or
                not isinstance(meta.get("modifiedTime"), str) or not MODIFICADO.fullmatch(meta["modifiedTime"])):
            raise ErroProvedor("arquivo")
        return meta["version"], meta["modifiedTime"]

    async def ler_analise(self, acesso: str, arquivo: str):
        """Grade de resultados calculados; nunca exporta fórmulas ou o livro inteiro."""
        from urllib.parse import urlencode
        from .leitura_google import da_grade
        if not isinstance(arquivo, str) or not ARQUIVO.fullmatch(arquivo):
            raise ErroProvedor("arquivo")
        from .consultas import Tempos
        tempos = Tempos()
        antes = await self.versao_arquivo(acesso, arquivo)
        tempos.marcar("versao")
        query = urlencode({"ranges": "'ANALISE'!A1:D20002", "fields":
            "spreadsheetId,sheets(properties(title),data(startRow,startColumn,rowData(values(effectiveValue))))"})
        grade = await self._json("https://sheets.googleapis.com/v4/spreadsheets/" + arquivo + "?" + query,
                                 acesso, limite=16 * 1024 * 1024)
        tempos.marcar("grade")
        ficha = await asyncio.to_thread(da_grade, grade, arquivo)
        tempos.marcar("decodificar")
        depois = await self.versao_arquivo(acesso, arquivo)
        tempos.marcar("versao")
        tempos.registrar("ANALISE no Google", limite=2.0)
        if antes != depois:
            raise ErroProvedor("alterada")
        return ficha, antes

    async def usuario_discord(self, token: str) -> str:
        user = await self._json(DISCORD + "/users/@me", token)
        uid = user.get("id")
        if not isinstance(uid, str) or not SNOWFLAKE.fullmatch(uid):
            raise ErroProvedor("identidade")
        return uid

    async def membro(self, servidor: str, usuario: str) -> Membro:
        return await self._observar_membro(servidor, usuario)

    async def membro_para_leitura(self, servidor, usuario, confirmar_basico):
        """Callback interno prova acesso suficiente sem privilégios inferidos.

        Cada chamada faz GET do membro. Só o backend pode fornecer a função;
        não aceitar flag, cargo, Membro ou callback enviados pelo navegador.
        Falta de acesso básico exige a mesma observação completa de membro().
        """
        if not callable(confirmar_basico):
            raise ErroProvedor("identidade")
        return await self._observar_membro(servidor, usuario, confirmar_basico)

    async def _servidor_do_bot(self, servidor):
        """O bot está neste servidor? A lista vem do próprio Discord e fica guardada por alguns minutos.

        Substitui a lista fixa de servidores. Um ID qualquer digitado no endereço para aqui, sem virar uma
        consulta recusada no Discord. Isto não dá permissão a ninguém: cargos e dono são lidos por servidor.
        """
        if servidor in self.cfg.servidores:
            return True
        agora = time.monotonic()
        async with self._trava_servidores:
            idade = agora - self._servidores_em
            if idade >= SERVIDORES_VALEM or (servidor not in self._servidores_bot and idade >= SERVIDORES_RELER):
                vistos, depois = set(), "0"
                for _ in range(20):
                    pagina = await self._json(f"{DISCORD}/users/@me/guilds?limit=200&after={depois}",
                                              self.cfg.discord_bot_token, bot=True)
                    if (not isinstance(pagina, list) or
                            any(not isinstance(g, dict) or not isinstance(g.get("id"), str) for g in pagina)):
                        raise ErroProvedor("identidade")
                    vistos.update(g["id"] for g in pagina)
                    if len(pagina) < 200:
                        break
                    depois = max((g["id"] for g in pagina), key=int)
                self._servidores_bot, self._servidores_em = frozenset(vistos), agora
            return servidor in self._servidores_bot

    async def _observar_membro(self, servidor, usuario, confirmar_basico=None):
        if (not isinstance(servidor, str) or not SNOWFLAKE.fullmatch(servidor) or
                not isinstance(usuario, str) or not SNOWFLAKE.fullmatch(usuario) or
                not await self._servidor_do_bot(servidor)):
            raise AcessoNegado("Servidor ou usuário indisponível.")
        token = self.cfg.discord_bot_token
        url_membro = f"{DISCORD}/guilds/{servidor}/members/{usuario}"
        if confirmar_basico is None:
            # membro() sempre faz as três consultas; em paralelo custam uma ida
            # e volta em vez de três. Mesmos GETs, todos novos, sem cache.
            m, guild, roles = await asyncio.gather(
                self._json(url_membro, token, bot=True, membro=True),
                self._json(f"{DISCORD}/guilds/{servidor}", token, bot=True),
                self._json(f"{DISCORD}/guilds/{servidor}/roles", token, bot=True), return_exceptions=True)
            # A resposta do membro decide primeiro (ausente/pendente), como antes.
            for r in (m, guild, roles):
                if isinstance(r, BaseException) and not isinstance(r, Exception):
                    raise r
            if isinstance(m, Exception):
                raise m
        else:
            m = await self._json(url_membro, token, bot=True, membro=True)
        if (not isinstance(m, dict) or not isinstance(m.get("user"), dict) or
                m["user"].get("id") != usuario or m.get("pending") is True):
            raise AcessoNegado("Confirme sua participação no servidor.")
        if (type(m.get("roles")) is not list or
                any(not isinstance(c, str) or not c for c in m["roles"])):
            raise ErroProvedor("identidade")
        cargos = frozenset(m["roles"])
        nome = str(m.get("nick") or m["user"].get("global_name") or m["user"].get("username") or "")[:100]
        basico = Membro(servidor, usuario, cargos=cargos, nome=nome)
        if confirmar_basico is not None:
            confirmado = await confirmar_basico(basico)
            if type(confirmado) is not bool:
                raise ErroProvedor("identidade")
            if confirmado:
                return basico  # Admin/owner/manage continuam False, sem cache.
        if confirmar_basico is None:
            for r in (guild, roles):
                if isinstance(r, Exception):
                    raise r
        else:
            guild = await self._json(f"{DISCORD}/guilds/{servidor}", token, bot=True)
            roles = await self._json(f"{DISCORD}/guilds/{servidor}/roles", token, bot=True)
        try:
            permissoes = 0
            for role in roles:
                if role["id"] in cargos or role["id"] == servidor:
                    permissoes |= int(role["permissions"])
        except (TypeError, KeyError, ValueError):
            raise ErroProvedor("identidade") from None
        return Membro(servidor, usuario, dono_servidor=guild.get("owner_id") == usuario,
                       administrador=bool(permissoes & 8), gerenciar_servidor=bool(permissoes & 32),
                       cargos=cargos, nome=nome)

    async def conta_google(self, acesso: str) -> str:
        obj = await self._json("https://www.googleapis.com/drive/v3/about?fields=user(permissionId)", acesso)
        conta = obj.get("user", {}).get("permissionId")
        if not isinstance(conta, str) or not conta or len(conta) > 300:
            raise ErroProvedor("identidade")
        return conta

    async def renovar(self, refresh: str) -> TokenGoogle:
        try:
            async with self._cliente("google") as client:
                token = await client.refresh_token(GOOGLE_TOKEN, refresh_token=refresh)
        except (OAuthError, OAuth2Error) as exc:
            raise ErroProvedor("revogada" if exc.error == "invalid_grant" else "oauth") from None
        except (httpx.HTTPError, ValueError):
            raise ErroProvedor("temporario") from None
        scope = token.get("scope")
        if scope is not None and (not isinstance(scope, str) or set(scope.split()) != {DRIVE_FILE}):
            raise ErroProvedor("escopo")
        return self.token_google(token)

    async def _layout_novo(self, acesso, arquivo, paineis=None):
        from .leitura_google import formato_novo
        url = "https://sheets.googleapis.com/v4/spreadsheets/" + arquivo
        meta = await self._json(url + "?" + urlencode({"fields": "spreadsheetId,sheets(properties(sheetId,title))"}), acesso)
        return formato_novo(meta, arquivo, paineis)

    async def ler_nova(self, acesso, arquivo):
        from .leitura_google import do_lote_novo, faixas_nova
        antes = await self.versao_arquivo(acesso, arquivo)
        paineis = {}
        if not await self._layout_novo(acesso, arquivo, paineis):
            raise ErroProvedor("formato")
        query = urlencode([("ranges", f) for f in faixas_nova(paineis).values()] + [("valueRenderOption", "FORMATTED_VALUE")])
        obj = await self._json("https://sheets.googleapis.com/v4/spreadsheets/" + arquivo + "/values:batchGet?" + query,
                               acesso, limite=16 * 1024 * 1024)
        leitura = await asyncio.to_thread(do_lote_novo, obj, arquivo, paineis)
        if antes != await self.versao_arquivo(acesso, arquivo):
            raise ErroProvedor("alterada")
        return leitura, antes

    async def validar_arquivo(self, acesso: str, arquivo: str, *, nova=False) -> dict:
        if not isinstance(arquivo, str) or not ARQUIVO.fullmatch(arquivo):
            raise ErroProvedor("arquivo")
        meta = await self._json("https://www.googleapis.com/drive/v3/files/" + arquivo +
                                "?fields=id,name,mimeType,isAppAuthorized,trashed", acesso)
        if (meta.get("id") != arquivo or meta.get("mimeType") != MIME or
                meta.get("isAppAuthorized") is not True or meta.get("trashed") is True):
            raise ErroProvedor("arquivo")
        if nova:
            from closure_bot.ficha_leitor import FichaIlegivel
            from closure_bot.ficha_nova.leitor import VERSAO
            try:
                if await self._layout_novo(acesso, arquivo):
                    leitura, versao = await self.ler_nova(acesso, arquivo)
                    if "nome" not in leitura.ficha:
                        raise ErroProvedor("formato")
                    nome = leitura.ficha["nome"].valor
                    return {"arquivo": arquivo, "nome_arquivo": str(meta.get("name", "Planilha"))[:200],
                            "nome": nome if 0 < len(nome) <= 100 else "Novo personagem",
                            "contrato": VERSAO, "prova_parcial": True, "versao_drive": versao}
            except FichaIlegivel:
                raise ErroProvedor("formato") from None
        prova = await self._json("https://sheets.googleapis.com/v4/spreadsheets/" + arquivo +
                                 "/values/" + quote("ANALISE!A1:D32", safe="") +
                                 "?valueRenderOption=UNFORMATTED_VALUE", acesso)
        linhas = prova.get("values")
        if not isinstance(linhas, list) or len(linhas) > 32:
            raise ErroProvedor("formato")
        valores = {}
        for linha in linhas:
            if not isinstance(linha, list) or not linha or not isinstance(linha[0], str):
                raise ErroProvedor("formato")
            chave = linha[0].strip()
            if not chave or chave == "chave":
                continue
            if chave in valores:
                raise ErroProvedor("formato")
            valores[chave] = linha[1] if len(linha) > 1 else ""
        versao = valores.get("formato.versao")
        if type(versao) is str and versao in {str(v) for v in FORMATOS_ANALISE}:
            versao = int(versao)
        if type(versao) is not int or versao not in FORMATOS_ANALISE:
            raise ErroProvedor("formato")
        nome = valores.get("nome")
        nome = nome.strip() if isinstance(nome, str) else ""
        if not nome or len(nome) > 100:
            nome = "Novo personagem"
        return {"arquivo": arquivo, "nome_arquivo": str(meta.get("name", "Planilha"))[:200],
                "nome": nome, "contrato": f"analise-{versao}", "prova_parcial": True}

    async def validar_modelo(self, acesso: str, arquivo: str, *, nova=False) -> dict:
        from .sondagem_modelo import VERSAO_SONDAGEM, faixas_sondagem, sondar
        if not isinstance(arquivo, str) or not ARQUIVO.fullmatch(arquivo):
            raise ErroProvedor("arquivo")
        url = "https://www.googleapis.com/drive/v3/files/" + arquivo + "?fields=id,version,trashed,isAppAuthorized"
        antes = await self._json(url, acesso)
        previa = await self.validar_arquivo(acesso, arquivo, nova=True) if nova else await self.validar_arquivo(acesso, arquivo)
        from closure_bot.ficha_nova.leitor import VERSAO
        if previa["contrato"] == VERSAO:
            leitura, versao = await self.ler_nova(acesso, arquivo)
            if versao != antes.get("version") or versao != previa["versao_drive"]:
                raise ErroProvedor("alterada")
            if leitura.recusados or leitura.erros_da_ficha or leitura.invalidos:
                raise ErroProvedor("formato")
            sinais = ["automacoes_nao_verificadas"]
            if any(k.startswith("missoes.") and c.parte == "entrada" and c.valor != "" for k, c in leitura.ficha.items()):
                sinais.append("missoes_preenchidas")
            if leitura.ficha["ienes.saldo"].valor:
                sinais.append("estado_salarial_presente")
            return {**previa, "revisao_livro": VERSAO, "sinais": sinais, "sondagem_versao": VERSAO_SONDAGEM}
        if previa["contrato"] not in MODELO_CONTRATOS:
            raise ErroProvedor("formato")
        sheets_url = "https://sheets.googleapis.com/v4/spreadsheets/" + arquivo
        meta = await self._json(sheets_url + "?" + urlencode({"fields":
            "spreadsheetId,sheets(properties(title,gridProperties(rowCount,columnCount)))"}), acesso)
        if meta.get("spreadsheetId") != arquivo:
            raise ErroProvedor("arquivo")
        query = urlencode([("ranges", r) for r in faixas_sondagem(meta)] + [("fields",
            "spreadsheetId,sheets(properties(title),data(startRow,startColumn,rowData(values(userEnteredValue,effectiveValue,note))))")])
        obj = await self._json(sheets_url + "?" + query, acesso)
        if obj.get("spreadsheetId") != arquivo:
            raise ErroProvedor("arquivo")
        sinais = sondar(obj)
        depois = await self._json(url, acesso)
        if (antes != depois or depois.get("id") != arquivo or depois.get("trashed") is True or
                depois.get("isAppAuthorized") is not True or
                not isinstance(depois.get("version"), str) or not re.fullmatch(r"[0-9]{1,30}", depois["version"])):
            raise ErroProvedor("conflito")
        return {**previa, "versao_drive": depois["version"], "revisao_livro": "R53", "sinais": sinais,
                "sondagem_versao": VERSAO_SONDAGEM}
