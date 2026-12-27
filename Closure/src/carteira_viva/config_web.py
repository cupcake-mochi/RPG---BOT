"""Configuração exclusiva do serviço web. Não carrega o .env das Guias."""
from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlsplit

from .segredos import Cifra, ErroCarteira


@dataclass(frozen=True)
class ConfigWeb:
    origem: str
    banco: Path
    chaves: tuple[bytes, ...] = field(repr=False)
    servico_token: str = field(repr=False)
    discord_id: str
    discord_secret: str = field(repr=False)
    discord_bot_token: str = field(repr=False)
    google_id: str
    google_secret: str = field(repr=False)
    projeto_google: str
    picker_key: str = field(repr=False)
    servidores: frozenset[str]
    desenvolvimento: bool = False
    dados_livro: Path | None = None
    campanhas: Path | None = None
    # Quem pode criar ficha pelo bot: vazio = ninguém; {"todos"} = qualquer membro; ou IDs do Discord.
    criar: frozenset[str] = frozenset()
    # Quem pode preencher a própria ficha pelo site; mesma regra.
    preencher: frozenset[str] = frozenset()
    ficha_nova: frozenset[str] = frozenset()
    atualizar: frozenset[str] = frozenset()
    migracao_servidores: frozenset[str] = frozenset()

    def __post_init__(self):
        u = urlsplit(self.origem)
        loopback = u.hostname in ("127.0.0.1", "localhost", "::1")
        if (u.username or u.password or u.path or u.query or u.fragment or not u.netloc or
                (u.scheme != "https" and not (self.desenvolvimento and loopback and u.scheme == "http"))):
            raise ErroCarteira("Use uma origem HTTPS; HTTP só é permitido no loopback de desenvolvimento.")
        if len(self.servico_token) < 32 or not self.servidores:
            raise ErroCarteira("Configure segredo de serviço e servidores de teste permitidos.")
        if not self.migracao_servidores <= self.servidores:
            raise ErroCarteira("Autorize a migração apenas em servidores atendidos pela Carteira.")
        for valor in (self.discord_id, self.discord_secret, self.discord_bot_token,
                      self.google_id, self.google_secret, self.projeto_google, self.picker_key):
            if not isinstance(valor, str) or not valor.strip():
                raise ErroCarteira("Falta configuração de login/Picker.")
        Cifra(self.chaves)
        if (self.dados_livro is None) != (self.campanhas is None):
            raise ErroCarteira("Configure juntos o livro e o cadastro confiável de campanhas.")

    def pode_criar(self, usuario):
        return "todos" in self.criar or usuario in self.criar

    def pode_preencher(self, usuario):
        return "todos" in self.preencher or usuario in self.preencher

    # A ficha atual e a atualização valem em qualquer servidor do bot (Mizuki, 27/12/2026). CARTEIRA_MIGRACAO_GUILDS
    # deixou de escolher servidores: preenchida, liga o recurso para todos; vazia, volta ao teste por conta.
    def pode_ficha_nova(self, usuario, servidor=None):
        return (bool(self.migracao_servidores)
                or "todos" in self.ficha_nova or usuario in self.ficha_nova)

    def pode_atualizar(self, usuario, servidor=None):
        return (bool(self.migracao_servidores)
                or (self.pode_ficha_nova(usuario) and usuario in self.atualizar and usuario != "todos"))

    @property
    def segura(self):
        return urlsplit(self.origem).scheme == "https"

    @classmethod
    def do_ambiente(cls):
        def env(nome):
            valor = os.getenv("CARTEIRA_" + nome, "").strip()
            if not valor:
                raise ErroCarteira("Falta CARTEIRA_" + nome + ".")
            return valor
        return cls(origem=env("PUBLIC_ORIGIN"), banco=Path(env("DATABASE_PATH")),
                   chaves=tuple(x.strip().encode() for x in env("ENCRYPTION_KEYS").split(",")),
                   servico_token=env("SERVICE_TOKEN"), discord_id=env("DISCORD_CLIENT_ID"),
                   discord_secret=env("DISCORD_CLIENT_SECRET"), discord_bot_token=env("DISCORD_BOT_TOKEN"),
                   google_id=env("GOOGLE_CLIENT_ID"), google_secret=env("GOOGLE_CLIENT_SECRET"),
                   projeto_google=env("GOOGLE_PROJECT_NUMBER"), picker_key=env("PICKER_API_KEY"),
                   servidores=frozenset(x.strip() for x in env("GUILDS").split(",") if x.strip()),
                   criar=frozenset(x.strip() for x in os.getenv("CARTEIRA_CRIAR", "").split(",") if x.strip()),
                   preencher=frozenset(x.strip() for x in os.getenv("CARTEIRA_PREENCHER", "").split(",") if x.strip()),
                   ficha_nova=frozenset(x.strip() for x in os.getenv("CARTEIRA_FICHA_NOVA", "").split(",") if x.strip()),
                   atualizar=frozenset(x.strip() for x in os.getenv("CARTEIRA_ATUALIZAR", "").split(",") if x.strip()),
                   migracao_servidores=frozenset(x.strip() for x in
                       os.getenv("CARTEIRA_MIGRACAO_GUILDS", "").split(",") if x.strip()),
                   desenvolvimento=os.getenv("CARTEIRA_DEV") == "1",
                   dados_livro=Path(os.environ["CARTEIRA_BOOK_DATA"]) if os.getenv("CARTEIRA_BOOK_DATA") else None,
                   campanhas=Path(os.environ["CARTEIRA_CAMPAIGNS_PATH"]) if os.getenv("CARTEIRA_CAMPAIGNS_PATH") else None)
