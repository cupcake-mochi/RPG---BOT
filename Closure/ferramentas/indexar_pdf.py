"""Atualiza o texto paginado usando o PDF aprovado no manifesto. Requer PyMuPDF só na edição."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from collections import Counter, defaultdict
import re
import unicodedata


def frases(texto):
    texto = re.sub(r'\]\(#[^)]*\)', ' ', texto)
    texto = unicodedata.normalize('NFKD', texto.lower()).encode('ascii', 'ignore').decode()
    palavras = re.findall('[a-z0-9]+', texto)
    return set(zip(*(palavras[i:] for i in range(5))))


def mapear(paginas, arquivo):
    por_frase = defaultdict(list)
    for n, pagina in enumerate(paginas, 1):
        for f in frases(pagina):
            por_frase[f].append(n)
    mapa = {}
    for linha in arquivo.read_text('utf8').splitlines():
        b = json.loads(linha)
        votos = Counter(n for f in frases(b['texto']) if len(por_frase.get(f, ())) <= 3
                        for n in por_frase.get(f, ()))
        mapa[b['ancora']] = [n for n, v in sorted(votos.items(), key=lambda x: (-x[1], x[0]))[:5] if v >= 3]
        if not mapa[b['ancora']]:
            # Entradas curtas e índice remissivo não têm cinco palavras em sequência.
            nomes = re.findall(r'\[([^]]+)\]\(#', b['texto']) or [b['titulo']]
            candidatos = Counter()
            for n, pagina in enumerate(paginas, 1):
                if len(nomes)>1 and 'ÍNDICE DE ASSUNTOS' not in pagina:
                    continue
                linhas = set(pagina.lower().splitlines())
                candidatos[n] = sum(nome.lower() in linhas for nome in nomes)
            mapa[b['ancora']] = [n for n, v in sorted(candidatos.items(), key=lambda x: (-x[1], x[0]))[:3] if v]
    return mapa


def gerar(pdf):
    import pymupdf
    raiz = Path(__file__).resolve().parents[1]
    meta = json.loads((raiz / 'dados/sistema/MANIFESTO.json').read_text('utf8'))
    with pdf.open('rb') as f:
        digest = sha256()
        for bloco in iter(lambda: f.read(1048576), b''):
            digest.update(bloco)
    if digest.hexdigest() != meta['fonte_livro']['pdf_sha256']:
        raise ValueError('PDF diferente da edição em uso')
    limpo = pdf.parents[2] / 'PAGINAS.json'
    if limpo.is_file():
        # A entrega traz as páginas já na ordem de leitura, sem os hífens de fim de linha.
        dados = json.loads(limpo.read_text('utf8'))
        if dados['pdf_sha256'] != digest.hexdigest():
            raise ValueError('PAGINAS.json é de outro PDF')
        paginas = dados['paginas']
        exatas = dados.get('secoes', {})
    else:
        exatas = {}
        with pymupdf.open(pdf) as doc:
            paginas = [p.get_text() for p in doc]
    destino = raiz / 'src/closure_bot/paginas_livro.json'
    secoes = mapear(paginas, raiz / 'dados/sistema/livro.jsonl')
    # As páginas de cada trecho, quando a entrega informa, vêm antes das achadas por semelhança.
    secoes = {a: [*dict.fromkeys([*exatas.get(a, []), *p])][:5] for a, p in secoes.items()}
    registro = dict(edicao=meta['edicao_livro'], pdf=digest.hexdigest(), paginas=paginas, secoes=secoes)
    destino.write_text(json.dumps(registro, ensure_ascii=False, indent=1) + '\n', 'utf8', newline='\n')
    print(destino, len(paginas))


if __name__ == '__main__':
    gerar(Path(sys.argv[1]))
