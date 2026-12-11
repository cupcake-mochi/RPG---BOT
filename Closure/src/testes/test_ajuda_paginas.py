"""/ajuda de quem cuida do servidor passou de 6.000 caracteres com os comandos da Carteira (10/12/2026) e o Discord
recusava a resposta inteira. A página de comandos agora se reparte."""
import unittest
from types import SimpleNamespace as NS

import discord

from closure_bot.cogs.admin import Admin, LIMITE_EMBED, _dividir_ajuda, _numerar
from closure_bot.idiomas import usar
from closure_bot.plantao import KALTSIT, CLOSURE


def _comando(nome, descricao, admin=False):
    return NS(name=nome, description=descricao, default_permissions=object() if admin else None, binding=None)


def _bot(n):
    # parecido com produção: dezenas de comandos com descrição longa e menção clicável
    cmds = [_comando(f"comando_{i:02d}", "Descrição comprida de um comando qualquer, como as da Carteira de personagens." * 1,
                     admin=i % 3 == 0) for i in range(n)]
    return NS(config=NS(canais=set(), politica_url="", termos_url=""),
              personas={KALTSIT: NS(nome="Kal'tsit"), CLOSURE: NS(nome="Closure")},
              tree=NS(get_commands=lambda: cmds), user=None,
              mencoes={c.name: f"</{c.name}:1580741031526269119>" for c in cmds})


class AjudaReparte(unittest.TestCase):
    def test_lista_grande_vira_varias_paginas_dentro_do_limite(self):
        for idioma in ("pt-BR", "en"):
            with usar(idioma):
                embed = Admin(_bot(70)).painel_de_ajuda(cuida_do_servidor=True, dono=True)
                self.assertGreater(len(embed), 6000)  # o caso que quebrava
                paginas = _dividir_ajuda(embed)
                self.assertGreater(len(paginas), 1)
                for p in paginas:
                    self.assertLessEqual(len(p), LIMITE_EMBED)
                    self.assertLessEqual(len(p.fields), 25)
                    self.assertTrue(all(len(f.value) <= 1024 for f in p.fields))
                # nenhum campo some nem se repete
                self.assertEqual([f.name for p in paginas for f in p.fields], [f.name for f in embed.fields])
                self.assertEqual(paginas[0].description, embed.description)

    def test_lista_pequena_fica_numa_pagina_so(self):
        embed = Admin(_bot(5)).painel_de_ajuda(cuida_do_servidor=False, dono=False)
        self.assertEqual(_dividir_ajuda(embed), [embed])

    def test_rodape_renumerado_e_rotulo_do_seletor(self):
        with usar("pt-BR"):
            paginas = _dividir_ajuda(Admin(_bot(70)).painel_de_ajuda(cuida_do_servidor=True, dono=True))
            abrev = discord.Embed(title="Abreviações").set_footer(text="Página 2 de 2 · Abreviações · GC:ajuda")
            todas = [*paginas, abrev]
            _numerar(todas)
            n = len(todas)
            self.assertTrue(todas[0].footer.text.startswith(f"Página 1 de {n} · Comandos disponíveis"))
            self.assertTrue(todas[-1].footer.text.startswith(f"Página {n} de {n} · Abreviações"))
            # PaginasFicha monta o rótulo com o 2º pedaço do rodapé
            self.assertEqual(todas[1].footer.text.split(" · ")[1], "Comandos disponíveis")
