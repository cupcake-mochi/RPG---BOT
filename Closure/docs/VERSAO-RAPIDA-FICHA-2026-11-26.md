# Versão rápida da ficha · o que muda na Closure (26/11/2026)

A ficha (`Ficha---RPG-JJK`, PRs 155, 156 e 157, main `85a596b`) ficou mais leve em três etapas. A ANALISE
continua com as mesmas 18.500 chaves, nas mesmas linhas e com a mesma parte. **11.202 delas agora vão em branco:**

| Etapa | Chaves em branco |
|---|---|
| 3 e 4 · cartões de preencher | `r53.<cartão>.*` (os 251 cartões). Os três cabeçalhos (`r53.montagem.esquema`, `r53.entrada.campos`, `r53.versao.campos`) continuam com valor |
| 5 · CONFIGURAÇÃO | `custom.melhoria.*`, `custom.restricao.*`, `custom.forma.*`, `aviso.custom.(melhoria\|restricao\|forma\|tipo_entidade\|talento_entidade).*`, `custom.tipo_entidade.N.(base\|mestre_viu\|definicao)`, `custom.talento_entidade.N.(base\|mestre_viu\|requisitos)` |

A lista foi tirada comparando a ANALISE gerada antes da etapa 3 (`a4a5a20^1`) com a da main. A regra do
`testes/test_versao_rapida.py` pega exatamente essas 11.202.

## O que a Closure faz agora

- **Cartões:** quando todas as chaves `r53.<cartão>.*` vêm em branco, é a versão rápida. A Closure não recalcula
  nada dos cartões, não acusa erro nem aviso, e escreve uma linha em "não conferido" se algum cartão tiver nome
  (as contas, peças e avisos dos cartões ficam com o mestre). A oficial antiga manda os menus padrão até no cartão
  vazio (Projétil, Classe 1), então continua no caminho de sempre.
- **Tipo e talento de entidade:** a caixa MESTRE VIU saiu. A chave em branco não é mais defeito nesses dois
  cadastros; nos outros (Família, Perícia, Origem…) continua sendo. A aprovação do mestre continua igual.
- **Melhorias, Restrições e Formas custom:** a linha toda vem em branco, então não vira cadastro. Nada mudou no
  código para isso.

## O que não mudou

- Fichas oficiais antigas: mesmas conferências de antes.
- PR 143 (preencher pelo site): as faixas que ela lê e escreve (CARTEIRA, FICHA, FICHA PESSOAL, DADOS_PROGRESSAO,
  DADOS_CONFIG, DADOS_CUSTOM CP:CS, ANALISE A1:B8, DADOS DL:DM) estão iguais nas duas versões. A INVOCAÇÕES (que
  ganhou 11 linhas por fileira) e a CONFIGURAÇÃO custom não são tocadas por ela.
- Os endereços que a Carteira lê na CONFIGURAÇÃO (C38:P46, K81:P90) também não andaram.

## Ficha enxuta (28/11/2026)

A ficha (Ficha---RPG-JJK, 1.1 do pente final) deixa de exportar as 11.202 chaves que a versão rápida manda sempre em
branco, sem célula. As linhas ficam vazias no mesmo lugar, e a primeira delas (a 6878, onde estava
`custom.melhoria.1.nome`) ganha `formato.enxuta` = `Sim`. Nenhuma linha anda (a A1:B8 que a PR 143 lê também não).

- O leitor (`ficha_leitor.completar_enxuta`) repõe cada uma dessas chaves vazia, com a parte do esquema. Daí pra
  frente a conferência vê a mesma ficha de antes, então nenhuma regra mudou.
- Só os grupos de `ficha_esquema.OMITIVEIS` podem faltar (exatamente as 11.202). Qualquer outra chave ausente continua
  dando "exportação incompleta", com ou sem a marca. Sem a marca, nada muda.
- **Ordem do deploy:** primeiro o bot, depois a ficha enxuta. O bot antigo lê a ficha enxuta como exportação
  incompleta.
- Teste: `test_versao_rapida.FichaEnxuta` (4).
- **Contrato:** o `auditar_contrato_b47.py` e o `ficha_analise.py chaves` recusam a ficha enxuta. O contrato sai do
  `monta.py --exportar-analise` da ficha, que ainda tem as 18.499 chaves.
- **Oficiais:** levar a enxuta pra uma oficial só depois da versão rápida, limpando A:D das 11.201 linhas no mesmo
  lote. Pôr só a marca apagaria a chave `custom.melhoria.1.nome` com valor.
