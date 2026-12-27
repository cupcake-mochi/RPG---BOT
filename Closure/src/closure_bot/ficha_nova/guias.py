"""Passos específicos do Ciclo atual. Abas e campos mantêm os nomes da planilha."""
from ..recursos_publicos import FICHA_CICLO_MALDITO_2026 as CICLO, FICHA_ERA_REVOLUCAO as ERA

COPIA = (
    ("Faça sua cópia", f"Abra o [Ciclo Maldito]({CICLO}) ou a cópia indicada pelo mestre. "
     "No computador, clique em **Arquivo → Fazer uma cópia**. No celular, abra no Planilhas Google e use "
     "**⋮ → Compartilhar e exportar → Fazer uma cópia**. Dê um nome e abra a sua cópia. "
     "Se estiver disponível, `/personagem criar` faz a cópia no seu Drive.\n\n"
     f"Vai jogar [Era da Revolução]({ERA})? Use o modelo desse mundo. Os passos a seguir são do Ciclo."),
    ("Make a copy", f"Open [Ciclo Maldito]({CICLO}) or the version your GM provided. "
     "On desktop, choose **File → Make a copy**. In the Google Sheets mobile app, use "
     "**⋮ → Share & export → Make a copy**. Name and open your copy. "
     "If available, `/character create` makes the copy in your Drive.\n\n"
     f"Playing [Era da Revolução]({ERA})? Use its own template. These steps are for Ciclo."))
NIVEL = (
    ("Confira o nível", "Veja o nível no alto da **Ficha Principal**. A oficial começa no 2. "
     "Se a mesa começa no 10 e você já vê 10, siga adiante. Se ainda vê 2, confirme com o mestre e "
     "ponha **10** em **Configurações!I50**, na coluna Campanha. Espere recalcular. "
     "Em **Missões e XP**, registre cada missão concluída. O nível sobe conforme os custos em uso da campanha."),
    ("Check your level", "Check the level at the top of **Ficha Principal**. The official template starts at 2. "
     "If your table starts at 10 and you already see 10, continue. If you see 2, confirm with your GM and "
     "enter **10** in **Configurações!I50** under Campanha. Wait for recalculation. "
     "Record completed missions in **Missões e XP**. Progression uses your campaign’s XP costs."))
BASE = (
    ("Monte a base", "Na **Ficha Principal**, escreva o nome em **AO25** e complete os dados logo abaixo. "
     "Escolha Caminho, Trilha, Origem e Grau na linha 6. Distribua seus pontos em **Base**, de AQ33 a AQ37. "
     "Marque os treinos e confira os avisos de pontos e escolhas.\n\n"
     "No nível 10, escolha os marcos de 6 e 10 em **BL59 e BL60**. Escolheu Corpo? Indique o atributo ao lado. "
     "Os bônus desses marcos ficam separados dos pontos da criação."),
    ("Build your character", "In **Ficha Principal**, enter your character’s name at **AO25** and fill in the details below. "
     "Choose Caminho, Trilha, Origem and Grau on row 6. Assign your starting points in **Base**, AQ33 through AQ37. "
     "Tick your training choices and check the point and selection warnings.\n\n"
     "At level 10, choose both the level 6 and 10 milestones at **BL59 and BL60**. "
     "For Corpo, choose the attribute next to it. These bonuses are separate from your starting points."))
ABAS = (
    ("Complete as outras abas", "Na **Ficha Pessoal**, escolha as capacidades de Origem em **C60, C84 e C106** "
     "conforme sua rota. Anote os itens, indique o que está em uso e confira a carga.\n\n"
     "Na **Ficha de Habilidades**, abra o + do nível para ler suas habilidades. "
     "Na **Ficha Amaldiçoada**, descreva a técnica e preencha seus feitiços. "
     "As aptidões de Refino aparecem automaticamente. Use a lista ao lado do número para uma escolha extra. "
     "Em **Invocações**, abra o quarteto desejado com o sinal **+**. Em cópias anteriores, procure "
     "**A3 · Talentos ao lado** ou **Fichas de Invocações** se faltar uma dessas guias. "
     "Use **Configurações** para opções próprias aprovadas pelo mestre. "
     "Volte à Principal e confira vida, energia, Integridade e Defesa."),
    ("Fill in the other tabs", "In **Ficha Pessoal**, choose your Origin abilities at **C60, C84 and C106** "
     "as required by your route. Record your gear, select what’s equipped and check your load.\n\n"
     "In **Ficha de Habilidades**, click the + by your level to read your abilities. "
     "Describe your technique and spells in **Ficha Amaldiçoada**. Refinement abilities appear automatically. "
     "Use the dropdown beside the number for additional abilities. In **Invocações**, expand a group with **+**. "
     "If a tab is missing in an older copy, look for **A3 · Talentos ao lado** or **Fichas de Invocações**. "
     "Use **Configurações** for GM-approved custom options. "
     "Return to the main tab and check health, energy, Integrity and Defense."))
ANALISE = (
    ("Peça a análise", "Para manter a planilha privada, use `/personagem cadastrar`, selecione sua cópia no Google "
     "e use `/personagem analisar` quando a Carteira estiver disponível.\n\n"
     "Se aceitar que qualquer pessoa com o link veja a ficha, dê acesso de **Leitor** pelo link. "
     "Use `/ficha analisar` com o link ou `GC:ficha LINK`. Quem lê o canal vê o painel e, no atalho, também o link. "
     "A ficha nova dispensa exportação e não é lida por anexo."),
    ("Request a review", "To keep the sheet private, use `/character register`, select your copy in Google, "
     "then use `/character analyse` if the wallet is available.\n\n"
     "If you’re happy for anyone with the link to see the sheet, give **Viewer** access by link. "
     "Use `/ficha analisar` with the link or post `GC:ficha LINK`. Anyone reading the channel can see the panel and the shortcut’s link. "
     "The new sheet needs no export and cannot be reviewed as an attachment."))
REVISAO = (
    ("Revise com o mestre", "Abra o menu do painel. Corrija os erros, leia as pendências e mostre as notas ao mestre. "
     "Confira as fontes dos bônus, as escolhas dos marcos, os custos de XP e o conteúdo próprio. "
     "Avisos de magia e invocações vêm da planilha. A análise é parcial e a aprovação cabe ao mestre.\n\n"
     "Se uma aba estiver fora do lugar, restaure o nome, as linhas e as colunas. Espere a planilha calcular e peça nova análise."),
    ("Review with your GM", "Open the panel menu. Fix errors, read the pending checks and show the notes to your GM. "
     "Verify bonus sources, milestones, XP costs and custom content. Magic and summon warnings come from the sheet. "
     "The review is partial. The GM decides approval.\n\n"
     "If a tab has moved fields, restore its name, rows and columns. Wait for recalculation and request a new review."))
EMISSAO = (
    ("Emita a carteira", "Depois da revisão, confira o nome e marque **Emitir carteira** em **Ficha Principal!AS29** "
     "na sua planilha. Espere aparecer a data e confira o salário em **Missões e XP**. "
     "Se a carteira já foi emitida, preserve a data. Se não aparecer, confira com o mestre antes de tentar de novo."),
    ("Issue the wallet", "After review, check the name and tick **Emitir carteira** at **Ficha Principal!AS29** "
     "in your spreadsheet. Wait for the date and check your salary in **Missões e XP**. "
     "Keep the original date if already issued. If no date appears, ask your GM before trying again."))


def textos_novos(tema, ingles):
    passos = {"criar": (COPIA, NIVEL, BASE, ABAS, ANALISE, REVISAO, EMISSAO),
              "planilha": (COPIA, NIVEL, BASE, ABAS, EMISSAO),
              "ficha": (ANALISE, REVISAO), "mestre": (REVISAO, NIVEL, BASE, ABAS, EMISSAO)}
    return [(f"{i}. {par[ingles][0]}", par[ingles][1]) for i, par in enumerate(passos.get(tema, ()), 1)]
