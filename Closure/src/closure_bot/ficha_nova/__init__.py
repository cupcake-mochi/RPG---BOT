"""Ficha nova do Ciclo Maldito (oficial de 30/11/2026), lida direto das células, sem a aba ANALISE.

`mapa.json` é o único lugar com endereço de célula (gerado por ferramentas/gerar_mapa_ficha_nova.py). Valor só é usado
depois que o rótulo ao lado foi conferido: se a ficha mudou de lugar, o bot recusa em vez de ler a célula errada.
"""
from .leitor import Leitura, de_abas, de_link_novo

__all__ = ["Leitura", "de_abas", "de_link_novo"]
