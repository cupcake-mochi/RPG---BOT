"""Cálculos determinísticos de apoio. Não altera a ficha nem substitui exceções."""
from functools import lru_cache
import re

from .indice_livro import indice, normal


def linhas(texto):
    for linha in texto.splitlines():
        if linha.startswith('|'):
            yield [s.strip() for s in linha.strip('|').split('|')]


def moeda(n):
    return '¥' + f'{n:,}'.replace(',', '.')


@lru_cache(maxsize=1)
def catalogo():
    itens = {}
    livro = indice()
    for k, texto in livro.secoes.items():
        if not (k.startswith('equip--eqa-') or k in ('equip--eqi-itens', 'equip--eqp-protecao')):
            continue
        coluna = None
        for linha in linhas(texto):
            if 'Preço (¥)' in linha:
                coluna = linha.index('Preço (¥)')
            if coluna is None or coluna >= len(linha) or not re.fullmatch(r'\d+(?:\.\d{3})*', linha[coluna]):
                continue
            nome = linha[0].split(' (')[0]
            itens[normal(nome)] = (nome, int(linha[coluna].replace('.', '')), livro.mapa[k][0])
    return itens


def compras(q):
    q = re.sub(r'\bracoes\b', 'racao', q)
    q = re.sub(r'\bbaterias portateis\b', 'bateria portatil', q)
    q = re.sub(r'\b(?:telefone celular|celular)\b', 'telefone', q)
    q = re.sub(r'\blanterna(?! eletrica)\b', 'lanterna eletrica', q)
    q = re.sub(r'\bpilhas?(?! de reserva)\b', 'pilhas de reserva', q)
    q = re.sub(r'\bracao(?! de viagem)\b', 'racao de viagem', q)
    itens = catalogo()
    opcoes = '|'.join(map(re.escape, sorted(itens, key=len, reverse=True)))
    partes, paginas, soma = [], [], 0
    for m in re.finditer(r'\b(?:(\d{1,4})\s*(?:x\s*)?)?(' + opcoes + r')s?\b', q):
        nome, preco, p = itens[m[2]]
        qtd = int(m[1] or 1)
        if not qtd:
            continue
        paginas.append(p)
        soma += preco*qtd
        partes.append(f'{qtd} × {nome} ({moeda(preco)}) = {moeda(preco*qtd)}')
    if not partes:
        return [], ''
    conta = ', '.join(partes) + '. Soma apenas desses itens: ' + moeda(soma)
    saldo = re.search(r'\b(?:com|tenho|de|dos) (\d+) mil\b', q)
    if saldo and len(saldo[1]) <= 6:
        conta += '. Saldo após esses itens: ' + moeda(int(saldo[1])*1000-soma)
    return paginas, conta + '. Confira quantidades, pacotes e itens que ficaram de fora antes de dar o total.'


def paginas(*ancoras):
    """Página em que começa cada trecho, para citar a fonte da conta."""
    return [indice().mapa[a][0] for a in ancoras]


def medida(forma, classe, saltos):
    tabela = list(linhas(indice().secoes['fundamento--alcance']))
    coluna = 1 if classe == 0 else 2 if classe <= 5 else 3
    nome = {'Linha':'Linha', 'Cone':'Comprimento do Cone'}.get(forma, 'Raio da Explosão e da Aura')
    base = next(l for l in tabela if len(l)==4 and l[0]==nome)[coluna]
    chave = {'Linha':'Linha', 'Cone':'Cone', 'Explosão':'Raio', 'Aura':'Raio'}[forma]
    escala = next(l for l in tabela if len(l)==2 and l[0]==chave)[1].rstrip('.').split('; ')
    inicio = escala.index(base) if base in escala else -1  # Cone de Classe 0
    caminho = [base] + escala[inicio+1:inicio+1+saltos]
    origem = '' if forma=='Aura' else ' Origem sem Longe: '+next(l for l in tabela if l[0].startswith('Projétil ofensivo'))[coluna]+'.'
    return forma+' · base e avanços de Maior até o teto: '+' → '.join(caminho)+'.'+origem


def calcular(q):
    classe = re.search(r'\bclasse ([0-7])\b', q)
    nivel = re.search(r'\b(?:nivel|nv) (\d{1,2})\b', q)
    entidade = re.search(r'\b(domad\w*|invocac\w*|entidade\w*)\b', q)
    if classe and 'maior' in q and not entidade:
        saltos = re.search(r'\b(um|tres|[1-6]) degrau', q)
        forma = next((f for f in ('Linha','Cone','Explosão','Aura') if normal(f) in q.split()), None)
        if forma and saltos:
            n = {'um':1, 'tres':3}.get(saltos[1]) or int(saltos[1])
            return paginas('fundamento--alcance', 'catalogo--melhoria-maior'), medida(forma, int(classe[1]), n)
    if 'liberacao maxima' in q or 'liberacoes maximas' in q:
        e = re.search(r'\b(?:tenho |minha |com |invocador )?essencia (?:de )?([0-6])\b', q)
        rodada = re.search(r'\brodada (\d{1,3})\b', q)
        msg = 'Use a Essência do invocador. Todas as Liberações dele e das domadas compartilham a espera.'
        if e:
            desconto = int(e[1])//2
            msg += f' Se a Essência do invocador for {e[1]}, são 5 − {desconto} = {5-desconto} rodadas completas.'
            if rodada:
                msg += f' Uso na rodada {rodada[1]} → próxima possível na {int(rodada[1])+6-desconto}.'
        return paginas('fundamento--liberacao', 'campo--inv-liberacao'), msg
    if 'tecnica maxima' in q:
        faixas = []
        for ancora, quem in [('fundamento--maxima', 'Personagem'), ('campo--inv-maxima', 'Domada')]:
            for a,b,dados,pts,pe in re.findall(r'(?m)^\| (\d+) a (\d+) \| (\d+d8) \| (\d+) \| (\d+)(?: PE)? \|$', indice().secoes[ancora]):
                if not nivel or int(a)<=int(nivel[1])<=int(b):
                    faixas.append(f'{quem} {a}–{b}: {dados}, {pts} pontos, {pe} PE')
        return paginas('fundamento--maxima', 'campo--inv-maxima'), '. '.join(faixas)
    if nivel and re.search(r'\b(pugilista|corpo treinado)\b', q):
        for m, a, b, dado in re.findall(r'(?m)^\| (\d) \| (\d+) a (\d+) \| (1d\d+) \|$', indice().secoes['incursor--inc-corpo']):
            if int(a)<=int(nivel[1])<=int(b):
                return paginas('incursor--inc-corpo'), f'Níveis {a} a {b}, Maestria {m}. Por acerto desarmado: {dado} + Força ou Destreza.'
    if classe and classe[1]!='0' and 'manejo' in q and 'dano' in q:
        return paginas('rotas--rotas', 'fundamento--pontos', 'fundamento--funcoes', 'rotas--rota-espinho'), f'{3*int(classe[1])} pontos iniciais. 1d8 por ponto destinado ao dano após os custos.'
    if entidade and 'pontos' in q and 'especia' in q:
        pontos = dict(re.findall(r'(?m)^\| (\d) \| (\d+) \| \d+ \| \d+ \|$', indice().secoes['construcao--entidades-especiais']))
        return paginas('fundamento--pontos', 'construcao--entidades-especiais'), 'Pontos por Classe, feitiço / especial: ' + ', '.join(
            f'{i} → {3*i}/{pontos[str(i)]}' for i in range(1,8)) + '. PE de ambos = 3 × Classe.'
    if re.search(r'\b(preco|compr\w+|cust\w+|gast\w+|iene\w*|som\w+|dinheiro|valor|itens)\b', q):
        return compras(q)
    return [], ''
