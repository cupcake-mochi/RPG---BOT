# Publicar o site da Carteira viva

Preparado em 21/11/2026, antes do upgrade da Discloud. Tudo daqui pra baixo
espera o plano **Platinum** (R$ 10,99/mês, conferido em discloud.com/plans em
21/11/2026), que é o primeiro plano com site. Contratar é com o Mizuki.

O site é um **app novo** na Discloud, `TYPE=site`, separado do app das Guias.
O bot continua no app dele e só passa a chamar o site.

## Situação em 21/11/2026, 22h

O site está no ar em **https://guias-carteira.discloud.dev**: app `guias-carteira`,
512 MB, ao lado do bot (512 MB), do Arquivista (256 MB) e da Servidora (128 MB).
Os 4 somam 1,4 GB dos 2 GB do Platinum. Medido em casa, o site parado com o
motor carregado usa uns 60 MB; o bot ficou em uns 150 MB no dia todo.

| Passo | Situação |
|---|---|
| 1. Subdomínio | Feito. A Discloud deu `.discloud.dev`, não `.app` |
| 2. `.env` do site | Feito, com chave, segredo de serviço, token do bot, Client ID e servidores |
| 3. Discord | Feito. Retorno `.dev` cadastrado e Client Secret novo, gravado direto no `.env` |
| 4. Google | Feito. Cliente OAuth web "Carteira de personagens - Site", chave do Picker liberada pro site, tela de consentimento com início, privacidade e termos, app **Em produção** (só `drive.file`, sem verificação) |
| 5 e 6. Pacote e app do site | Feito, com todos os segredos. Avatar do app: `/static/guias.png` (Kal'tsit e Closure) |
| 7. Ligar o bot | Feito, com backup antes (21h20) e depois (21h23). `/personagem`, `/personagens`, `/character` e `/characters` registrados |
| 8. Teste | Feito às 21h55, no computador, com uma cópia descartável do modelo da Era da Revolução: cadastro, `/personagens`, análise, galeria web e `/personagem excluir`. O teste achou o site recusando o formato 13 da ficha atual, corrigido na PR #127. Falta repetir no celular |

### O que o teste de 21/11 mostrou

- **Brave:** com o escudo ligado, o seletor do Google pede "Sign in" e abre numa janela à parte que não devolve a ficha pro site. Desligando o escudo só pro site, funciona. Quem usa Brave ou Safari precisa desse aviso. **Ajustado (PR #129):** a página de conexão mostra essa dica embaixo de "Escolher minha ficha".
- **Tela de consentimento do Google:** aparece "discloud.dev" no lugar do nome do app, porque a marca não foi verificada. Não impede o cadastro. **Verificado em 22/11:** só sai com domínio próprio. O Google exige provar no Search Console a posse do domínio privado de topo das URLs do app, e `discloud.dev` não está na Public Suffix List, então o domínio que conta é o `discloud.dev` inteiro, da Discloud. Caminho: comprar um domínio, ligar na aba Domínios da Discloud, trocar a origem do site (bot, `.env` e redirecionamentos do Google), verificar no Search Console com a conta do projeto e pedir a verificação da marca (2 a 3 dias úteis).
- **Tempo:** `/personagens` e a análise levavam uns 20 segundos. **Ajustado em 22/11 (PRs #131 a #134), medido em produção com uma ficha de teste:** o cartão do `/personagens` aparece em 2 s (era de 14 a 19 s). O bot mostra a última leitura salva e troca pelo cartão relido quando a releitura termina (uns 10 a 16 s depois, em segundo plano); `/personagem ver` faz o mesmo. Do que sobra na releitura: grade da ANALISE no Google de 3,5 a 7,7 s, decodificação 2 s, token 0,6 a 1 s, gravação 1,4 s e checagens de membro no Discord uns 2 s (conexão reaproveitada, as três consultas juntas, 429 esperado; continua sem cache). A análise privada leva uns 21 s porque relê a ficha de propósito (não aceita a leitura de 60 s) e roda o motor. O diário do site registra `Galeria lenta`, `Leitura da ficha levou` e `ANALISE no Google levou` com as etapas.
- **Autocompletar:** `/personagem excluir` (e os outros com personagem) só sugere nomes vistos num `/personagens` do último minuto. Sem isso, aparece "Nenhuma opção". **Ajustado (PR #129):** sem nomes guardados, o bot busca a lista do próprio jogador no site (prazo de 2,5 s; se demorar, a próxima tecla já acha).
- **Modelo do servidor:** `/personagem modelo_configurar` exigia o formato 12. **Ajustado (PR #129):** aceita 12 e 13.

### Situação em 27/12/2026

- O site atende qualquer servidor em que o bot está. A lista vem do próprio Discord; `CARTEIRA_GUILDS` só garante os
  servidores que continuam atendidos se essa consulta falhar. Cargos, revisores e modelo continuam por servidor.
- `CARTEIRA_MIGRACAO_GUILDS` com qualquer servidor liga a ficha atual e a atualização em todos. Vazia, volta ao teste
  por conta.
- `CARTEIRA_PREENCHER=todos` está nas variáveis do painel da Discloud, que vencem o `.env`.
- O código desta pasta é o mesmo que está no ar. Antes disso o GitHub estava semanas atrás da Discloud.

### Trocar um texto da ficha oficial

O `GC:atualizar` compara a planilha oficial com as assinaturas de `edicao_paineis.json`. Mudar uma célula sem avisar o
site faz a atualização parar para todos. Para trocar só textos, sem mexer na estrutura:

1. Calcule a assinatura nova das abas e preencha `textos_do_livro`: `valores` (assinatura nova de cada aba), `antes`
   (resumo do que havia em cada célula) e `marca` (a célula que diz a edição do livro).
2. Publique o site. Ele aceita a planilha com o texto antigo e com o novo.
3. Troque os textos na oficial, deixando a célula de `marca` por último.
4. Quem já tem cópia recebe os textos novos pelo `GC:atualizar`.

Para voltar atrás, a ordem é a inversa: primeiro a planilha, depois o site.

### Migração da ficha no Era (06/12/2026)

- Na Discloud, a variável `CARTEIRA_MIGRACAO_GUILDS` do site contém somente
  `1361766037405564988`. Isso libera cadastro e leitura da ficha atual no Era e
  permite ao dono do cartão preparar, conferir e confirmar a migração.
- Use somente IDs já presentes em `CARTEIRA_GUILDS`. Para suspender a migração,
  remova o ID da variável e faça o rebuild do site. Se já houver jogadores com
  fichas migradas, preserve a leitura da ficha nova ao alterar a liberação.
- O teste em produção migrou uma ficha antiga de nível 10 e confirmou o novo
  link, a leitura, a análise no site e a análise privada no Discord.

### Criar ficha vazia, liberada pra todos (24/11/2026)

- `/personagem criar` (PR #140) foi testado em 24/11 pelo Mizuki e por um jogador convidado, os dois com sucesso.
  Desistir no consentimento e no seletor do Google também foi conferido.
- `CARTEIRA_CRIAR=todos` no `.env` do site. Continua valendo só pros servidores de `CARTEIRA_GUILDS` que usam a
  oficial do Ciclo. Servidor com a Era ou modelo próprio recebe o aviso e faz a cópia pela planilha.
- Pra fechar de novo: esvaziar `CARTEIRA_CRIAR`, montar o pacote e publicar o site. O bot não precisa de publicação.
- Sem teste: Brave com o escudo ligado. O aparelho usado pelo jogador convidado não foi anotado.

### Preencher a ficha pelo site (publicado em 27/12/2026)

- Sem `CARTEIRA_PREENCHER`, a rota nega e os botões não aparecem. Hoje está em `todos`.
- Ordem: publicar o site com o ID de quem vai testar, preencher uma ficha de teste inteira pela página, exportar na
  caixa "Bot:" e conferir a análise; só depois `todos`. O bot não precisa de publicação.
- Pra fechar de novo: esvaziar a variável, montar o pacote e publicar o site.

## O que já está pronto no código

| Peça | Onde |
|---|---|
| Arquivo de início do site, porta 8080 em 0.0.0.0 | `iniciar_carteira.py` |
| Pacote do site, com `discloud.config` de site | `ferramentas/empacotar_carteira.py` |
| `.env` do site com chave e segredo sorteados | `empacotar_carteira.py --gerar-env` |
| Páginas públicas: início, privacidade e termos | `/`, `/privacidade`, `/termos` |
| Excluir personagem e apagar todos os dados | `/personagem excluir`, `/personagem apagar_meus_dados` (e `/character delete`, `/character delete_my_data`) |
| Ponte no bot, ligada só com o site configurado | `CARTEIRA_API_URL` e `CARTEIRA_SERVICE_TOKEN` no `.env` do bot |

## Passo a passo

### 1. Subdomínio (Mizuki, no painel da Discloud)

Registrar um subdomínio, por exemplo `guias-carteira`. A Discloud escolhe, na hora de publicar, se
fica em `.discloud.app` ou `.discloud.dev`. A origem do site é o endereço
completo com `https://`, sem barra no fim. Nos exemplos abaixo:
`https://guias-carteira.discloud.dev`.

### 2. `.env` do site (eu rodo, sem mostrar segredo)

```sh
python3 ferramentas/empacotar_carteira.py --gerar-env ~/.local/share/guias-ciclo/carteira-site.env
```

- O arquivo já sai com `CARTEIRA_ENCRYPTION_KEYS` e `CARTEIRA_SERVICE_TOKEN`
  sorteados. Os outros campos ficam em branco, cada um com uma linha dizendo
  de onde vem.
- O arquivo fica no disco do sistema, fora do git e fora do HD externo.
- Guardar uma cópia da chave de cifra **longe dos backups do app**. Sem ela, o
  banco do site não abre.
- O pacote recusa `.env` com campo obrigatório vazio, linha que não seja
  `CARTEIRA_*` ou `CARTEIRA_DEV`.

### 3. Discord (Mizuki faz o login, eu guio)

No Developer Portal, app **Guias do Ciclo** → OAuth2:

- acrescentar o retorno `https://guias-carteira.discloud.dev/oauth/discord/retorno`;
- copiar o Client ID e o Client Secret pro `.env` do site;
- `CARTEIRA_DISCORD_BOT_TOKEN` é o mesmo token do bot (o `DISCORD_TOKEN` do
  `.env` dele). O site usa só pra conferir membro e cargo, sem Gateway.

### 4. Google (Mizuki faz o login, eu guio)

No projeto `guias-ciclo-fichas` (número `1015676492327`):

- **Cliente OAuth novo, tipo web, de produção.** O atual é o "Piloto local",
  com retorno em `127.0.0.1`.
  - Origem JavaScript: `https://guias-carteira.discloud.dev`.
  - Retorno: `https://guias-carteira.discloud.dev/oauth/google/retorno`.
- **Chave do Picker:** acrescentar o referenciador
  `https://guias-carteira.discloud.dev/*`, mantendo só a API do Picker.
- **Tela de consentimento:**
  - página inicial `https://guias-carteira.discloud.dev/`;
  - privacidade `…/privacidade`;
  - termos `…/termos`;
  - o escopo continua só `drive.file`.
- **Status de publicação: passar de "Em teste" para "Em produção".** Em teste,
  a autorização de quem não é usuário de teste não funciona, e a renovação
  vence em 7 dias.
- **Domínio autorizado:** o Google pode pedir que o domínio do site seja
  verificado no Search Console. Com subdomínio da Discloud, conferir na hora o
  que a tela pede. `drive.file` é escopo não sensível, então o app não precisa
  da verificação formal de escopo. Isso foi conferido antes; a parte do
  domínio ainda não.

### 5. Pacote do site (eu rodo)

Pegar o cadastro das campanhas do backup mais recente do app das Guias
(`src/var/ficha-campanhas.json` dentro do zip) e montar:

```sh
python3 ferramentas/empacotar_carteira.py --subdominio guias-carteira \
    --campanhas CAMINHO/ficha-campanhas.json --env ~/.local/share/guias-ciclo/carteira-site.env
```

- Sai em `src/var/carteira-site.zip`.
- Com o `.env` dentro, o zip não pode ser compartilhado.
- Sem `--campanhas`, o site sobe com a análise desligada; cartão, galeria e
  cadastro funcionam.
- `RAM=512` é o mínimo que a Discloud pede pra site. A RAM é decisão do
  Mizuki; `--ram` muda o valor.
- O banco nunca vai no zip. Ele nasce em `var/carteira.sqlite3` no disco do
  app e continua lá entre um envio e outro.

### 6. Subir o site (eu faço, com o ok do Mizuki)

- Criar o app novo com o zip. **Não** usar o Commit do app das Guias.
- Conferir os logs e abrir `https://guias-carteira.discloud.dev/saude`, que
  responde `{"servico": "carteira-viva", "estado": "online"}`.
- Conferir `/`, `/privacidade` e `/termos`.

### 7. Ligar o bot (eu faço, com backup antes e depois)

- No `.env` do bot, acrescentar:

  ```text
  CARTEIRA_API_URL=https://guias-carteira.discloud.dev
  CARTEIRA_SERVICE_TOKEN=<o mesmo do .env do site>
  ```

- Montar o pacote do bot (`ferramentas/empacotar.py --com-env`) e mandar pelo
  Commit do app das Guias, como nos registros anteriores. O pacote já leva os
  4 arquivos da ponte.
- No arranque, o bot registra `/personagem`, `/personagens`, `/character` e
  `/characters` em todos os servidores. Sem as duas variáveis, nada disso
  aparece.

### 8. Teste em produção

1. `/personagem cadastrar` com uma cópia descartável da ficha, no computador.
2. Repetir no celular, com navegador externo.
3. `/personagens`, editar o cartão, marcar Vida/PE/Defesa e abrir a galeria
   web pelo título do cartão.
4. `/personagem analisar` (só com o cadastro das campanhas no pacote).
5. `/personagem excluir` e `/personagem apagar_meus_dados` com a conta de teste.
6. Revogar o acesso em myaccount.google.com/permissions e conferir que o
   cartão pede reconexão.

## Depois de publicado

- **Cadastro das campanhas:** o site usa uma cópia. Quando o mestre aprova
  algo no bot, o `ficha-campanhas.json` dele muda, e a cópia do site só
  acompanha quando o site recebe o arquivo de novo.
  - Hoje: montar o pacote com o arquivo novo e mandar pelo Commit do app do
    site.
  - Sincronizar sozinho fica como trabalho futuro.
- **Backup:** o backup da Discloud do app do site leva o banco cifrado. A chave
  fica só no `.env` e na cópia separada. Restaurar segue
  [BANCO.md](BANCO.md); cópia com mais de 30 dias é recusada.
- **Atualizar o site:** o mesmo pacote, pelo Commit do app do site. O disco do
  app, com o banco e as imagens, continua.
