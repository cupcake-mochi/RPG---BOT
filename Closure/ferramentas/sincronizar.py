#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Copia as regras do Ciclo Maldito do repositório JJK---Project para dados/sistema/.

O Closure não é dono de regra nenhuma. O dono é o repositório do sistema; aqui só
fica uma cópia gerada, e este script é o único jeito de atualizar essa cópia.

Uso:
    python ferramentas/sincronizar.py --repo CAMINHO_DO_CLONE
    (ou defina JJK_REPO com o caminho e rode sem argumento)
    --entrega-livro PASTA_LIVRO_DIAGRAMADO_RN permite usar uma entrega local aprovada
    enquanto o repositório do sistema ainda não a incorporou; registra hashes e proveniência.
    Uma edição anterior é recusada, salvo --permitir-retrocesso explícito.

Gera, em dados/sistema/:
    livro.jsonl      um bloco do LIVRO-COMPLETO.md por linha, com a âncora
    catalogos.json   o module.exports do gerador-ficha/dados.js (precisa de Node)
    MANIFESTO.json   versão do sistema, edição do livro, commit e contagens

Falha alto (código 1, nada gravado) se o clone for o errado ou se o livro mudar de
forma, em vez de gerar uma cópia pela metade.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

AQUI = os.path.dirname(os.path.abspath(__file__))
CLOSURE = os.path.dirname(AQUI)
SAIDA = os.path.join(CLOSURE, 'dados', 'sistema')

LIVRO = os.path.join('sistema', '05-material', 'livro', 'ciclo-maldito-r41', 'LIVRO-COMPLETO.md')
LIVRO_LEIA = os.path.join('sistema', '05-material', 'livro', 'ciclo-maldito-r41', 'LEIA-ME.md')
DADOS_JS = os.path.join('sistema', '05-material', 'gerador-ficha', 'dados.js')

# Prefixos de âncora que o livro tinha em 12/10/2026 (R44); o R51 (14/10) tem os mesmos. Prefixo novo ou sumido
# quer dizer que a forma do livro mudou: confira e atualize esta lista.
PREFIXOS = {
    'ab', 'aptidoes', 'bastiao', 'campo', 'catalogo', 'construcao', 'consulta', 'dano',
    'emanador', 'equip', 'evocador', 'fabricacao', 'fundamento', 'geral', 'guia',
    'incursor', 'origens', 'pericias', 'poderes', 'progressao', 'ritual', 'rotas',
    'vanguarda',
}

# Quem pode ler cada capítulo pelo bot. O livro do jogador é aberto; o bestiário e o
# livro do mestre entram depois com 'mestre'.
ACESSO_PADRAO = 'jogador'
ACESSO_POR_CAPITULO = {}


class Falha(Exception):
    pass


def achar_repo(arg):
    repo = arg or os.environ.get('JJK_REPO')
    if not repo:
        raise Falha('diga onde está o clone: --repo CAMINHO ou a variável JJK_REPO')
    repo = os.path.abspath(os.path.expanduser(repo))
    readme = os.path.join(repo, 'README.md')
    if not os.path.isfile(readme):
        raise Falha(f'não achei README.md em {repo}')
    with open(readme, encoding='utf-8') as fh:
        texto = fh.read()
    # A mesma checagem que o README do sistema manda fazer: o clone velho (v0.27)
    # tem cara do projeto inteiro e não tem este título.
    if not re.search(r'^## Nove lições', texto, re.M):
        raise Falha(f'{repo} parece ser o clone velho do JJK---Project (sem "## Nove lições")')
    m = re.search(r'\*\*Versão (v[0-9.]+)\*\*', texto)
    if not m:
        raise Falha('não achei a linha "**Versão v...**" no README do sistema')
    return repo, m.group(1)


def edicao_do_livro(repo):
    with open(os.path.join(repo, LIVRO_LEIA), encoding='utf-8') as fh:
        texto = fh.read()
    # Desde a v0.364 o título diz a edição ("# Ciclo Maldito R41, hoje na edição R51");
    # o corpo guarda o histórico, e a primeira frase "texto desta pasta é o" pode ser velha.
    m = (re.search(r'^# Fonte corrente (R\d+)\b', texto, re.M)
         or re.search(r'^#.*hoje na edição (R\d+)', texto, re.M)
         or re.search(r'texto desta pasta é o (R\d+)', texto))
    if not m:
        raise Falha('não achei a edição do livro no LEIA-ME do ciclo-maldito-r41')
    return m.group(1)


def commit(repo):
    try:
        out = subprocess.run(['git', '-C', repo, 'log', '-1', '--format=%H %cI'],
                             capture_output=True, text=True, check=True).stdout.split()
        return out[0], out[1]
    except (OSError, subprocess.CalledProcessError, IndexError):
        return None, None


def limpa(txt):
    return re.sub(r'[*`_]', '', txt).strip()


def blocos_do_livro(repo, arquivo=None):
    with open(arquivo or os.path.join(repo, LIVRO), encoding='utf-8') as fh:
        bruto = fh.read()

    marca = re.compile(r'<a id="(capitulo-(\d+))"></a>|<a id="([a-z0-9]+)--([^"]+)"></a>')
    achadas = list(marca.finditer(bruto))
    if not achadas:
        raise Falha('o livro não tem âncora nenhuma')

    blocos, vistos, prefixos = [], set(), set()
    cap_num, cap_titulo, ultimo_titulo = None, None, None
    for i, m in enumerate(achadas):
        fim = achadas[i + 1].start() if i + 1 < len(achadas) else len(bruto)
        corpo = bruto[m.end():fim]
        if m.group(1):
            t = re.search(r'^## \d+\.\s+(.+)$', corpo, re.M)
            if not t:
                raise Falha(f'a âncora {m.group(1)} não abre com "## N. Título"')
            cap_num, cap_titulo, ultimo_titulo = int(m.group(2)), limpa(t.group(1)), None
            continue
        if cap_num is None:
            raise Falha('achei bloco antes do primeiro capítulo')
        prefixo, ancora = m.group(3), f'{m.group(3)}--{m.group(4)}'
        if ancora in vistos:
            raise Falha(f'âncora repetida: {ancora}')
        vistos.add(ancora)
        prefixos.add(prefixo)
        texto = re.sub(r'<!--.*?-->', '', corpo, flags=re.S).strip()
        titulos = [limpa(t) for t in re.findall(r'^#+\s+(.+)$', texto, re.M)]
        if re.match(r'#+\s', texto):
            titulo = titulos[0]
        elif ultimo_titulo:
            # página de continuação: abre sem título próprio
            titulo = f'{ultimo_titulo} (continuação)'
        else:
            # primeiro bloco do capítulo, antes do primeiro título
            titulo = cap_titulo
        if titulos:
            ultimo_titulo = titulos[-1]
        blocos.append({
            'ancora': ancora,
            'capitulo': cap_num,
            'capitulo_titulo': cap_titulo,
            'titulo': titulo,
            'titulos': titulos,
            'acesso': ACESSO_POR_CAPITULO.get(cap_num, ACESSO_PADRAO),
            'texto': texto,
        })

    novos, sumidos = prefixos - PREFIXOS, PREFIXOS - prefixos
    if novos or sumidos:
        raise Falha(f'o livro mudou de forma: prefixos novos {sorted(novos)}, sumidos {sorted(sumidos)}')
    vazios = [b['ancora'] for b in blocos if not b['texto']]
    if vazios:
        raise Falha(f'blocos sem texto: {vazios[:5]}')
    return blocos


def catalogos(repo):
    caminho = os.path.join(repo, DADOS_JS)
    try:
        out = subprocess.run(['node', '-e', 'console.log(JSON.stringify(require(process.argv[1])))',
                              caminho], capture_output=True, text=True, check=True).stdout
    except OSError:
        raise Falha('preciso do Node instalado para ler o dados.js')
    except subprocess.CalledProcessError as e:
        raise Falha(f'o Node não conseguiu ler o dados.js: {e.stderr.strip()}')
    dados = json.loads(out)
    for chave in ('PERICIAS', 'OFICIOS', 'CAMINHOS', 'ORIGENS', 'TRS', 'ATRIBUTOS'):
        if not dados.get(chave):
            raise Falha(f'o dados.js não exporta {chave}')
    return dados


def gravar(nome, conteudo):
    final = os.path.join(SAIDA, nome)
    tmp = final + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(conteudo)
    os.replace(tmp, final)


def nomes_de_busca(blocos, arquivo):
    """Devolve à busca o nome completo de seções que o livro encurtou. O texto continua com o nome curto."""
    if not arquivo.is_file():
        return blocos
    nomes = json.loads(arquivo.read_text(encoding='utf-8'))
    for b in blocos:
        troca = nomes.get(b['ancora'], {})
        for campo in ('titulo', 'capitulo_titulo'):
            b[campo] = troca.get(b[campo], b[campo])
        # Só a primeira vez: um subtítulo pode ter o mesmo nome curto da seção.
        falta = dict(troca)
        b['titulos'] = [falta.pop(t, t) for t in b['titulos']]
    return blocos


def ler_entrega(pasta):
    """Identifica a fonte aprovada sem publicar caminhos privados ou inventar commit."""
    pasta = Path(pasta)
    m = re.fullmatch(r'livro-diagramado-r(\d+)', pasta.name)
    if not m:
        raise Falha('a entrega deve ser uma pasta livro-diagramado-rN')
    edicao = 'R' + m[1]
    livro, leia = pasta / 'LIVRO-COMPLETO.md', pasta / f'LEIA-ME-{edicao}.md'
    pdf = pasta / 'output/pdf' / f'Ciclo-Maldito-{edicao}.pdf'
    if not all(p.is_file() for p in (livro, leia, pdf)):
        raise Falha('entrega incompleta: faltam texto, LEIA-ME ou PDF da edição')
    if not re.search(r'^#.*\b' + edicao + r'\b', leia.read_text(encoding='utf-8'), re.M):
        raise Falha('o LEIA-ME não confirma a edição da entrega')
    return {'tipo': 'entrega_local_aprovada', 'pasta': pasta.name, 'edicao': edicao,
            'texto_sha256': hashlib.sha256(livro.read_bytes()).hexdigest(),
            'pdf_sha256': hashlib.sha256(pdf.read_bytes()).hexdigest()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--repo', help='caminho do clone do JJK---Project')
    ap.add_argument('--entrega-livro', type=Path, help='entrega local aprovada (pasta livro-diagramado-rN com texto e LEIA-ME-RN); catálogos continuam do repo')
    ap.add_argument('--permitir-retrocesso', action='store_true', help='autoriza explicitamente importar uma edição anterior')
    args = ap.parse_args()
    try:
        repo, versao = achar_repo(args.repo)
        edicao = edicao_do_livro(repo)
        entrega = ler_entrega(args.entrega_livro) if args.entrega_livro else None
        if entrega:
            edicao = entrega['edicao']
        anterior = Path(SAIDA) / 'MANIFESTO.json'
        if anterior.exists() and not args.permitir_retrocesso:
            dados = json.loads(anterior.read_text(encoding='utf-8'))
            velha = dados['edicao_livro']
            parcial = dados.get('atualizacao_parcial', {}).get('edicao')
            if parcial and int(parcial[1:]) > int(velha[1:]):
                velha = parcial
            if int(edicao[1:]) < int(velha[1:]):
                raise Falha(f'a origem está em {edicao}, mas o bot já usa {velha}; não vou regredir sem --permitir-retrocesso')
        blocos = blocos_do_livro(repo, args.entrega_livro / 'LIVRO-COMPLETO.md' if entrega else None)
        cats = catalogos(repo)
    except Falha as e:
        print(f'FALHOU: {e}', file=sys.stderr)
        return 1

    blocos = nomes_de_busca(blocos, Path(SAIDA) / 'nomes_de_busca.json')
    sha, data_commit = commit(repo)
    capitulos = sorted({(b['capitulo'], b['capitulo_titulo']) for b in blocos})
    manifesto = {
        'sistema': 'Ciclo Maldito',
        'versao_sistema': versao,
        'edicao_livro': edicao,
        'commit': sha,
        'data_commit': data_commit,
        'texto_sha256': hashlib.sha256(Path(repo, LIVRO).read_bytes()).hexdigest() if not entrega else entrega['texto_sha256'],
        'sincronizado_em': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
        'blocos': len(blocos),
        'capitulos': [{'numero': n, 'titulo': t,
                       'blocos': sum(1 for b in blocos if b['capitulo'] == n)} for n, t in capitulos],
        'arquivos': {
            'livro.jsonl': LIVRO.replace(os.sep, '/'),
            'catalogos.json': DADOS_JS.replace(os.sep, '/'),
        },
    }
    legado = Path(SAIDA) / 'legado-r52.jsonl'
    if legado.exists():
        manifesto['compatibilidade'] = {'arquivo': legado.name, 'edicao': 'R52',
            'sha256': hashlib.sha256(legado.read_bytes()).hexdigest(),
            'uso': 'contas históricas dos formatos anteriores ao R53; fora da busca do livro atual'}
    if entrega:
        # Não atribua ao commit do catálogo um livro ainda não publicado nele.
        manifesto['commit_catalogos'] = sha
        manifesto['data_commit_catalogos'] = data_commit
        manifesto['commit_livro'] = None
        manifesto['commit'] = None
        manifesto['data_commit'] = None
        manifesto['fonte_livro'] = entrega
        manifesto['arquivos']['livro.jsonl'] = entrega['pasta'] + '/LIVRO-COMPLETO.md'

    os.makedirs(SAIDA, exist_ok=True)
    gravar('livro.jsonl', ''.join(json.dumps(b, ensure_ascii=False) + '\n' for b in blocos))
    gravar('catalogos.json', json.dumps(cats, ensure_ascii=False, indent=2) + '\n')
    gravar('MANIFESTO.json', json.dumps(manifesto, ensure_ascii=False, indent=2) + '\n')
    print(f'ok: Ciclo Maldito {versao} / {edicao}, {len(blocos)} blocos em '
          f'{len(capitulos)} capítulos, ' + (f'entrega local aprovada; catálogo no commit {(sha or "?")[:8]}'
                                          if entrega else f'commit {(sha or "?")[:8]}'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
