# Modelos de ficha

## Modelo oficial atual · 27/12/2026

O Mizuki confirmou em 27/12/2026 que existe **uma** ficha oficial. O Era da
Revolução usa a mesma, no nível 2, e não tem modelo próprio.

| Nome mostrado | Planilha |
|---|---|
| Ficha · Ciclo Maldito (atual) | [10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI](https://docs.google.com/spreadsheets/d/10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI/edit) |
| Ficha · Ciclo Maldito (anterior) | [1pgLDZOYpUJrqTcwomaQl8Bjn-AuAcu_Aowd30G7YiJw](https://docs.google.com/spreadsheets/d/1pgLDZOYpUJrqTcwomaQl8Bjn-AuAcu_Aowd30G7YiJw/edit) |

A atual vale em qualquer servidor desde 27/12/2026: basta `FICHA_NOVA_SERVIDORES`
ter algum servidor ou `FICHA_NOVA` ser `todos`. A anterior só aparece com as duas
vazias, no teste por conta. No servidor do Era e em pedidos que citam a Era da
Revolução, o link é sempre o da atual.

A `1MQqhHbIzzyoMQY5zLKOciiT5k9Y6AMI4MCSrPhu8V_k`, antiga ficha própria do Era, não
é mais oferecida. O endereço continua no código para o bot reconhecer o arquivo e
nunca escrever nele.

A antiga `1u0zWQFVaRTTc_VlrAJsabgAiJ1D4rTYhzG7QQWof1ro` é **histórica**: aparece
só em relatórios antigos e em testes que usam o link como exemplo de formato.
Não deve voltar a ser oferecida como modelo.

## Versões que não se confundem

| O que | Valor em 25/10/2026 | Onde aparece |
|---|---|---|
| Versão pública da ficha | **1.0** | `FICHA!H4` e número da carteira (`CARTEIRA!AH2`) |
| Contrato técnico da ficha | R53, ANALISE 12 / montagem esquema 2 | metadados de DADOS e ANALISE, lidos pelo bot |
| Versão do bot (Guias do Ciclo) | 1.0.3 publicada; código do Git à frente | `README.md`, `CHANGELOG.md`, `docs/FILA-ATUAL.txt` |
| Revisão do livro | Publicada: R57 (v0.367, 25/10). Lida pelo bot: R53 (v0.366) | `dados/sistema/MANIFESTO.json`, `/ping`; pendência em `docs/FICHAS-OFICIAIS-1.0.md` |

O rótulo 1.0 é só apresentação e não acompanha as revisões do livro. Ele não
significa que regras de uma edição nova entraram na ficha ou no bot. O leitor do
bot continua conferindo `formato.versao` 12 e os metadados R53; nenhum endereço
ou tipo do contrato mudou com o PR #17 da ficha.

## Manutenção

Os modelos são somente leitura para a manutenção do bot. Ensaios de
preenchimento usam cópias descartáveis, nunca fichas de jogadores. Em 24/10 a
`1MQqh…` tinha sido registrada só como base técnica do servidor; esse registro
foi substituído pela confirmação de 25/10 acima.

## Conferência de 26/10/2026

As duas oficiais mantêm as 18.393 chaves, referências e partes do contrato conferido em 25/10. A atualização de inventário libera os dois últimos nomes de equipáveis guardados e os nomes de itens guardados; os guias PT/EN acompanham essa orientação. Cópias antigas não recebem a mudança automaticamente. Fontes, validações nativas e limites da conferência: [relatório](../../docs/REVISAO-FICHA-2026-10-26.md). Não houve publicação do bot nesta rodada; a consulta R57 segue no PR 75 separado.

Atualização de publicação (26/10): PRs 75 e 76 publicados em `a7afebb`; consulta R57/v0.367 e mecânica R53. O registro anterior de PR pendente foi superado. Veja [publicação](../../docs/PUBLICACAO-R57-2026-10-26.md).
