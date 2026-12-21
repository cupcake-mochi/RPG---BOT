# Acervo de regras do bot

`ferramentas/sincronizar.py` gera os dados de consulta a partir do
[repositório do sistema](https://github.com/cupcake-mochi/JJK---Project) e pode
usar uma entrega local aprovada para o livro. Corrija eventuais erros na fonte.
A próxima sincronização substitui os arquivos gerados.

| Arquivo | O que é | Vem de |
| ------- | ------- | ------ |
| `livro.jsonl` | Um trecho por linha, com âncora, capítulo, títulos, acesso e texto | `LIVRO-COMPLETO.md` indicado no manifesto |
| `catalogos.json` | Perícias, ofícios, Caminhos, Trilhas, Origens, TRs, atributos, Famílias e constantes do nível 2 | `sistema/05-material/gerador-ficha/dados.js` (conferido pelo `conferir-ficha.py` do repo) |
| `MANIFESTO.json` | Versão do sistema, edição do livro, commit, data e contagem de blocos por capítulo | o próprio sincronizador |
| `legado-r52.jsonl` | Regras históricas para conferir fichas anteriores à R53, fora da busca atual | Cópia preservada da R52 com SHA-256 no manifesto |

## Recarga da R80

A base continua na R76. Os três trechos indicados em `atualizacao_parcial` do manifesto vêm da [R80](https://github.com/cupcake-mochi/JJK---PDF---RPG/commit/7c63f31e5489bc59266032763e047e1d13647d93), páginas 366, 452 e 569. Na próxima sincronização integral use a R80 ou posterior. O comando abaixo para a R76 reproduz apenas a base histórica.

## Fontes da R76

O acervo contém 576 trechos em 21 capítulos. Construir invocações passou ao
capítulo 16 e Invocações em campo ao 17. As âncoras desses trechos continuam iguais.

Para reproduzir a entrega, use o `LIVRO-CANDIDATA.md` da R76 com SHA-256
`8cebe3630f6b85d7fdde3cd8fb91c6ab1b626201794b080188bdf2bee373afe1`.
Em uma cópia, substitua a única URL de planilha, incluindo os parâmetros antigos,
por `https://docs.google.com/spreadsheets/d/10w6qrKJu2aIZy0eEzHZ-KZMLkMLWFHA_GdUGkRLcubI/edit`.
Esse é o destino do link na página 64 dos PDFs claro e noturno da
[edição publicada](https://github.com/cupcake-mochi/JJK---PDF---RPG/blob/d2c717ac1d704e2e34a4e5de6e6084a41f8cb322/livro/EDICAO-ATUAL.json).
Preserve o restante do texto e as quebras LF.

Guarde a cópia como `livro-diagramado-r76/LIVRO-COMPLETO.md`. Nessa pasta, inclua
`LEIA-ME-R76.md` com o título `# Ciclo Maldito R76` e o PDF claro em
`output/pdf/Ciclo-Maldito-R76.pdf`. Confira os dois SHA-256 em `fonte_livro`
no manifesto. O commit do PDF identifica a publicação. O texto adaptado é local,
por isso `commit_livro` fica vazio. Para os catálogos, use o commit indicado em
`commit_catalogos`.

## Atualizar

```bash
cd Closure
python ferramentas/sincronizar.py --repo CAMINHO_DO_CLONE_DO_JJK---Project --entrega-livro CAMINHO/livro-diagramado-r76
python ferramentas/prompt_do_site/site_prompt.py --atualizar
cd src
python -m unittest testes.test_consulta_livro testes.test_referencias_editoriais testes.test_sincronizacao_entrega
```

Precisa de Python 3 e Node. O script recusa o clone velho (o que não tem
`## Nove lições` no README) e falha sem gravar nada se o livro mudar de forma.
Depois de rodar, confira se o `MANIFESTO.json` tem a versão que você esperava.

Na v0.379, a lista `ORIGENS` do catálogo ainda tem cinco entradas, incluindo
Feto. Consulte as âncoras `origens--*` do livro para as regras vigentes.
