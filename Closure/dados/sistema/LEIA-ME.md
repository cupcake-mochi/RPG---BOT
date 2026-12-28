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

## Fontes da R82

São 617 trechos em 21 capítulos. As âncoras que o bot usa continuam no texto, e os
trechos longos foram divididos. O bot e a conferência de fichas encontram as
páginas por âncora, por isso nenhum número de página fica escrito no código.

Use a entrega aprovada `livro-diagramado-r82` com `LIVRO-COMPLETO.md`,
`PAGINAS.json`, `LEIA-ME-R82.md` e `output/pdf/Ciclo-Maldito-R82.pdf`. Confira
os hashes em `fonte_livro` no manifesto. O texto é local e `commit_livro` fica
vazio. Para os catálogos, use o commit indicado em `commit_catalogos`.

## Atualizar

```bash
cd Closure
python ferramentas/sincronizar.py --repo CAMINHO_DO_CLONE_DO_JJK---Project --entrega-livro CAMINHO/livro-diagramado-r82
python ferramentas/indexar_pdf.py CAMINHO/livro-diagramado-r82/output/pdf/Ciclo-Maldito-R82.pdf
python ferramentas/prompt_do_site/site_prompt.py --atualizar
cd src
python -m unittest discover -s testes
```

Precisa de Python 3 e Node. O script recusa o clone velho (o que não tem
`## Nove lições` no README) e falha sem gravar nada se o livro mudar de forma.
Depois de rodar, confira se o `MANIFESTO.json` tem a versão que você esperava.

Na v0.379, a lista `ORIGENS` do catálogo ainda tem cinco entradas, incluindo
Feto. Consulte as âncoras `origens--*` do livro para as regras vigentes.
