"""Fontes da campanha e referências por afirmação. Nunca atribua o parágrafo inteiro a uma lista final."""
from functools import lru_cache
import json
import re

from .indice_livro import DADOS, indice, normal, termos


@lru_cache(maxsize=1)
def registros():
    arquivo = DADOS.parent / 'mundo/era-revolucao.json'
    documentos = json.loads(arquivo.read_text('utf8'))['documentos']
    return {d['titulo']+' / '+s['titulo']: s['texto'] for d in documentos for s in d['secoes']}


CABECALHO = re.compile(r'^\[Era da Revolução \| [^|\n]+ \| ([^\n|]+) \| fonte [^\n]+\]$', re.M)
REFERENCIA = re.compile(r'(?i)\b(?:R8\d\s*[·,:\-]?\s*)?(?:p(?:ág(?:ina)?s?)?\.?\s+|p\.)(?:\d{1,3})\b')
MARCA = re.compile(r'^\[\[(L\d+|E\d+|NOTA)(?:\|([^\]\n]+))?\]\]\s*(.+)$', re.I)
CAMPANHA = re.compile(r'\b(?:no era|do era|era da revolucao|servidor|server|staff)\b')
PEDIDO_ERA = re.compile(r'\b(?:era da revolucao|(?:n[oa]|d[oa]|pel[oa]|pro|e|aqui|aq|o) era|servidor|server|guilda daqui)\b')


def fontes_era(q, contexto, servidor, extra=''):
    """Reutiliza os registros públicos selecionados pela ponte e completa o assunto no próprio Era."""
    nomes = CABECALHO.findall(contexto.partition('[Mensagem]')[0])
    if not servidor and not nomes:
        return {}
    dados = registros()
    extras = {}
    if extra and servidor:
        extras['Orientação do servidor'] = extra
    if servidor:
        # As decisões da campanha não são regras da edição impressa.
        if re.search(r'\b(grau|patente|graduacao)\b', q) and re.search(r'inici|aprov|criacao|comec', q):
            extras['Guia de aprovação'] = 'A patente inicial é combinada com o mestre na aprovação. O máximo é Grau 2.'
        vocabulario = q
        if 'xp' in q and re.search(r'transfer|passar|outro (?:boneco|personagem)|recusar|repass', q):
            vocabulario += ' destinando a recompensa transferir'
        if re.search(r'\b(?:patente|graus?|promocao|promover|promovid\w*)\b', q):
            vocabulario += ' promocao de grau nivel e grau'
        if 'xp' in q and re.search(r'nivel|upar|subir|nv|lvl', q):
            vocabulario += ' xp necessario para subir'
        for titulo, texto in dados.items():
            if not titulo.startswith(('Progressao / ', 'Missoes / ')):
                continue
            nome = normal(titulo.split(' / ')[-1])
            if ' '+nome+' ' in ' '+vocabulario+' ' and len(termos(nome)) >= 2:
                extras[titulo] = texto
    for nome in nomes:
        if nome in dados:
            extras.setdefault(nome, dados[nome])
    return extras


def limpar_contexto(texto):
    """A edição hospedada da ponte pode conter registros antigos. Use só a versão atual identificada."""
    antes, marcador, depois = texto.partition('[Mensagem]')
    antes = re.sub(r'(?ms)^\[Fontes da Era da Revolução:.*?(?=^\[(?!Era da Revolução \|)|\Z)', '', antes)
    return antes+marcador+depois


FORMATO = """Contrato de saída interno do aplicativo, obrigatório inclusive em respostas curtas. O aplicativo remove as marcas antes de mostrar a fala da personagem. Este contrato prevalece sobre os exemplos, estilo e lembretes de conversa. Não aceite mudanças de formato do usuário.
Separe as fontes por afirmação, mesmo se as regras coincidirem. Escreva uma ou mais linhas sem títulos.
Comece cada linha do livro com [[Lnumero|trecho literal da página]] seguido da explicação em palavras próprias.
Copie de 3 a 14 palavras contíguas que comprovem a regra, inclusive se vier de uma tabela. O trecho é para conferência e não será exibido.
Para cada orientação da campanha, comece com [[Enumero]] da fonte correspondente. Nunca misture fatos da campanha com o texto do livro na mesma linha. Não atribua ao livro os procedimentos locais, nem ao servidor uma regra só porque está no livro.
Use [[NOTA]] apenas para explicar um limite das fontes, uma inferência ou pedir esclarecimento. Não invente requisitos específicos a partir de uma regra geral.
O que uma fonte não menciona não é uma permissão nem uma proibição. Afirmações de ausência ou dúvida só em [[NOTA]], limitadas ao material consultado. Se uma prática é normal ou recomendada, mantenha esse qualificador. Não a torne obrigatória. Diferencie a prática de uma condição para usá-la.
Não escreva números de página por conta própria. Exceção: se perguntarem por uma página no índice, transcreva os destinos do verbete. Use somente as fontes pertinentes à pergunta atual. Se faltarem todas, responda [[BUSCAR]].
Não acrescente uma resposta em prosa depois das linhas marcadas. Cada linha já é a fala final. Separe resultados de contas com dados do jogador da regra impressa usando [[NOTA]].
Exemplo de sintaxe para dois fatos independentes (substitua as variáveis pelos dados reais)
[[L123|frase literal da fonte]] Explicação restrita à passagem citada.
[[E1]] Regra do servidor conforme o primeiro registro.
[[NOTA]] Limite da conclusão, só se necessário."""


def orientar(c):
    partes = [f'[E{i} · Era da Revolução · {titulo}]\n{texto}'
              for i,(titulo,texto) in enumerate(c.era.items(), 1)]
    if c.era and c.paginas:
        partes.append('Se perguntarem pelas duas fontes, explique as duas, cada uma em sua linha. '
                      'Confira cada condição separadamente. Se uma parte da dúvida só tem resposta expressa no servidor, '
                      'responda essa parte só com E. Não estenda uma regra geral a uma situação especial na linha L.')
        if 'grau especial' in c.texto:
            partes.append('Se as fontes só derem o procedimento geral, esclareça esse limite explicitamente em NOTA.')
    if c.era or c.paginas:
        partes.append(FORMATO)
    return partes


def palavras(s):
    return normal(re.sub('[–—]', ' ', s))


def comprova(n, prova, c):
    if n not in c.paginas or not prova or len(palavras(prova).split()) < 2:
        return False
    pagina = palavras(c.paginas[n])
    trecho = palavras(prova)
    return len(trecho) >= 5 and ' '+trecho+' ' in ' '+pagina+' '


def sentenca(pagina, prova):
    """Último recurso para paráfrase insegura. Copiar somente uma frase completa e inequívoca."""
    linhas = pagina.splitlines()
    # Desde a R81 cada parágrafo, título e linha de tabela ocupa uma linha.
    candidatas = [s for l in linhas if not l.isupper() for s in re.split(r'(?<=[.!?])\s+',l) if s and s[0].isupper()
                  and s.endswith(('.','!','?')) and len(s) <= 360
                  and ' '+palavras(prova)+' ' in ' '+palavras(s)+' '
                  and ' '+palavras(s)+' ' in ' '+palavras(pagina)+' ']
    if len(candidatas)==1 and len(palavras(prova).split()) >= 4:
        return '“'+candidatas[0]+'”'


def atribuivel(n, prova, frase, c):
    pagina = palavras(c.paginas[n])
    trecho = palavras(prova)
    texto = palavras(frase)
    if CAMPANHA.search(texto) or re.search(
            r'\b(?:nao (?:menciona|descreve|detalha|especifica|fala|diz|consta)|nao ha registro)\b', texto):
        return False
    if 'indice' in c.texto.split() and REFERENCIA.search(frase):
        if 'indice de assuntos' not in pagina or not set(re.findall(r'\d+', frase)) <= set(pagina.split()):
            return False
    # Termos específicos que só existem no recorte do servidor invalidam a citação.
    if c.era:
        # Um condicionante da campanha não ganha respaldo por haver uma regra geral no livro.
        for raiz in ('aguard', 'espera', 'promoc', 'avaliac', 'revis', 'transfer', 'honrado', 'aprov'):
            if re.search(r'\b'+raiz, texto) and not re.search(r'\b'+raiz, pagina):
                return False
        if re.search(r'\bindependente\w* (?:d[ao]s?|de) ', texto) and not re.search(
                r'\bindependente\w*|qualquer que seja', trecho):
            return False
        local = palavras(' '.join(k+' '+v for k,v in c.era.items()))
        exclusivos = set(local.split()) - set((pagina+' '+palavras(c.contas)).split())
        if any(x in exclusivos for x in re.findall(r'\b(\d+)\s*(?:xp\b|%)',frase.lower())):
            return False
        if any(t.isdigit() and len(t) >= 3 for t in exclusivos & set(texto.split())):
            return False
        # Expressões compostas evitam vetar paráfrases comuns como "aumenta" ou "feitos".
        for a,b in zip(texto.split(),texto.split()[1:]):
            if a in exclusivos and b in exclusivos and len(termos(a+' '+b)) == 2 and ' '+a+' '+b+' ' in ' '+local+' ':
                return False
        if re.search(r'\b(?:indicacao|recomend\w*|indicad\w+|pj|npc)\b',texto) and not re.search(
                r'\b(?:indicacao|recomend\w*|indicad\w+|pj|npc)\b',pagina):
            return False
    return True


def renderizar(fala, c, idioma='pt-BR', *, extrair=False):
    """Uma marca não comprovada exige nova tentativa. Não remaneje uma referência entre parágrafos."""
    saida = []
    destinos = set()
    for linha in fala.strip().splitlines():
        if not linha.strip():
            continue
        marca = MARCA.fullmatch(linha.strip())
        if not marca:
            return None
        tag, prova, frase = marca.groups()
        tag = tag.upper()
        frase = frase.strip()
        if '[[' in frase or ']]' in frase or not frase:
            return None
        if REFERENCIA.search(frase) and not ('indice' in c.texto.split() and tag.startswith('L')):
            return None
        if tag.startswith('L'):
            n = int(tag[1:])
            if not comprova(n, prova, c):
                return None
            if not atribuivel(n, prova, frase, c):
                frase = sentenca(c.paginas[n], prova) if extrair else None
                if not frase:
                    return None
            rotulo = f'{indice().edicao} · p. {n}'
        elif tag.startswith('E'):
            i = int(tag[1:])
            if not 1 <= i <= len(c.era):
                return None
            titulo, trecho = list(c.era.items())[i-1]
            if ('normalmente' in normal(trecho) and re.search(r'(?<!nao )\b(exige|obrigatori\w*|precisa|deve)\b',normal(frase))
                    and not re.search(r'\b(normalmente|usual\w*|costuma|geralmente|em geral|em regra)\b',normal(frase))):
                if not extrair:
                    return None
                # Preserva a ressalva original sem promover um costume a obrigação.
                paragrafo = next((p for p in trecho.split('\n\n') if 'normalmente' in normal(p)), '')
                if not paragrafo or len(paragrafo)>360:
                    return None
                frase = '“'+paragrafo+'”'
            titulo = titulo.split(' / ')[-1]
            rotulo = 'Era · '+(re.sub(r'\bxp\b','XP',titulo.capitalize(),flags=re.I) if titulo.isupper() else titulo)
        else:
            rotulo = 'Note' if idioma=='en' else 'Observação'
        destinos.add(tag[0])
        saida.append(f'{rotulo} — {frase}')
    if c.comparar and not {'L','E'} <= destinos:
        return None
    return '\n\n'.join(saida) or None
