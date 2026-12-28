"""Consulta local paginada. Complementa a seleção temática do site sem gravar perguntas."""
from collections import Counter, defaultdict
from functools import lru_cache
from math import log
from pathlib import Path
import json
import re
import unicodedata

DADOS = Path(__file__).resolve().parents[2] / 'dados/sistema'
IGNORAR = set('a o os as a um uma e de do da das dos para ou em sem com por que qual quais quanto como quando funciona no na nos nas meu minha posso pode tem usa usar eu se ao um uma esse essa isso bom dia livro sobre me pra pro so ja entao r80 r81'.split())


def normal(texto):
    s = unicodedata.normalize('NFKD', texto.casefold()).encode('ascii', 'ignore').decode()
    return ' '.join(re.findall(r'[a-z0-9]+', s))


def termos(s):
    return {t for t in s.split() if len(t) > 1 and t not in IGNORAR}


class Indice:
    def __init__(self):
        d = json.loads(Path(__file__).with_name('paginas_livro.json').read_text('utf8'))
        m = json.loads((DADOS / 'MANIFESTO.json').read_text('utf8'))
        if (d['edicao'], d['pdf']) != (m['edicao_livro'], m['fonte_livro']['pdf_sha256']):
            raise ValueError('Atualize o índice do PDF antes da publicação')
        self.edicao = m['edicao_livro']
        self.paginas = dict(enumerate(d['paginas'], 1))
        self.textos = {}
        self.palavras = defaultdict(dict)
        self.titulos = defaultdict(set)
        self.capitulos = {}
        self.remissoes = defaultdict(list)
        self.indice = []
        self.secoes = {}
        self.mapa = d['secoes']
        for n, texto in self.paginas.items():
            t = normal(texto)
            self.textos[n] = ' ' + t + ' '
            if 'ÍNDICE DE ASSUNTOS' in texto.splitlines()[:6]:
                self.indice.append(n)
                linhas = texto.splitlines()
                for termo, destino in zip(linhas, linhas[1:]):
                    if destino.isdigit() and termos(normal(termo)) and int(destino) in self.paginas:
                        self.remissoes[normal(termo)].append((n, int(destino)))
            for palavra, vezes in Counter(t.split()).items():
                self.palavras[palavra][n] = vezes
        for linha in (DADOS / 'livro.jsonl').read_text('utf8').splitlines():
            b = json.loads(linha)
            chave = b['ancora']
            self.capitulos[chave] = normal(b['capitulo_titulo'])
            self.secoes[chave] = b['texto']
            for nome in [b['titulo'], *b['titulos']]:
                t = normal(nome)
                if t and 'continuacao' not in t:
                    self.titulos[t].add(chave)

    def nomes(self, q):
        # O nome composto mais longo precede homônimos e palavras dentro dele.
        s = ' ' + q + ' '
        achados = [t for t in self.titulos if ' '+t+' ' in s and termos(t)]
        return sorted(achados, key=lambda t: (-len(t.split()), -len(t), t))

    def buscar(self, pergunta, ancoras=(), ampla=False):
        q = normal(pergunta)
        pedido = re.search(r'\b(?:pagina|pag|p)\s+(\d{1,3})\b', q)
        pesos = Counter()
        if pedido and int(pedido[1]) in self.paginas:
            pesos[int(pedido[1])] = 1000
        for termo in termos(q):
            formas = {termo}
            if ampla:
                formas.update([termo.removesuffix('s'), termo+'s', re.sub('oes$', 'ao', termo)])
            for forma in formas:
                docs = self.palavras.get(forma, {})
                idf = log((len(self.paginas)+1)/(len(docs)+1))
                for p, n in docs.items():
                    pesos[p] += idf * 2*n/(1+n) * (1 if forma == termo else .65)
        nomes = self.nomes(q)
        for nome in nomes[:6]:
            if any(' '+nome+' ' in ' '+outro+' ' for outro in nomes if len(outro)>len(nome)):
                continue
            bonus = 26 if ' ' in nome else 6
            for k in self.titulos[nome]:
                for p in self.mapa.get(k, ()):
                    pesos[p] += bonus if ' '+nome+' ' in self.textos[p] else bonus/4
        for i,k in enumerate(ancoras[:4]):
            for p in self.mapa.get(k, ())[:2]:
                pesos[p] += (12-i*2) if not ampla else 4
        return [n for n,v in pesos.most_common() if v>2.2]

    def localizar(self, q):
        """Preserva páginas contíguas da mesma seção. A navegação do índice é alfabética."""
        if 'indice' in q.split():
            entradas = sorted((t for t in self.remissoes if ' '+t+' ' in ' '+q+' '),
                              key=lambda t: (-len(t), t))
            alvos = [par for termo in entradas for par in self.remissoes[termo]]
            if alvos:
                return [p for p, _ in alvos] + [destino for _, destino in alvos]
            return self.indice
        # Um capítulo citado não é o assunto se a pergunta nomeia uma seção dele.
        capitulos = {c for c in set(self.capitulos.values()) if ' '+c+' ' in ' '+q+' '}
        for nome in self.nomes(q):
            if nome in capitulos:
                continue
            candidatos = [k for k in self.titulos[nome] if self.capitulos[k] in capitulos]
            if len(candidatos) == 1:
                return self.mapa[candidatos[0]][:2]
        return []

    def recortes(self, q, ancoras, prioridade, anteriores=()):
        busca = self.buscar(q, ancoras, ampla=bool(anteriores))
        localizar = self.localizar(q)
        ordem = dict.fromkeys([*prioridade, *localizar, *busca])
        limite = 5 if anteriores else 4
        if localizar == self.indice and localizar:
            # Não truncar a cauda de uma lista alfabética que partilha o mesmo título.
            limite = len(self.indice)
        paginas = {}
        for n in ordem:
            if n in anteriores or n not in self.paginas:
                continue
            if len(paginas) >= limite:
                break
            paginas[n] = self.paginas[n]
        return paginas


@lru_cache(maxsize=1)
def indice():
    return Indice()
