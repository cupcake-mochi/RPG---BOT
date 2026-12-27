(() => {
  'use strict';
  const $=id=>document.getElementById(id), parts=location.pathname.split('/').filter(Boolean);
  const gid=parts[1], deep=parts[2], valid=/^\d{1,22}$/.test(gid||'') && (!deep||/^[a-f0-9]{32}$/.test(deep));
  const prefix='/api/carteira/'+gid;
  let s=null,card=null,owner=null,data=null,cursors=[''],page=0,privatePage=0,privateTotal=0,privateKind=null,busy=false,epoch=0,timer;
  let lang=new URLSearchParams(location.search).get('idioma')==='en'?'en':'pt-BR', chosen=new URLSearchParams(location.search).has('idioma');
  const words={
    migrar:['Atualizar versão da ficha','Upgrade sheet version'],
    prepararCopia:['Preparar ou conferir cópia','Prepare or verify copy'],
    migrarAjuda:['Vou copiar o modelo oficial para o seu Drive e transferir os dados. Deixe as duas fichas sem edição até concluir. A troca na Carteira depende da sua escolha.','I will copy the official template to your Drive and transfer your data. Leave both sheets untouched until you finish. You decide whether to switch in the Wallet.'],
    modeloAtual:['Sua ficha já usa a versão reconhecida mais recente.','Your sheet already uses the latest supported version.'],
    escolherModelo:['Selecionar modelo no Google','Select template on Google'],
    pedirModelo:['Escolha a ficha oficial com a mesma conta Google da ficha cadastrada. Na volta, clique em Atualizar versão da ficha.','Choose the official sheet using the Google account that owns your registered sheet. When you return, select Upgrade sheet version.'],
    incompativel:['Formato ou edição desconhecida. Confira','Unknown format or edition. Check'],
    incompleta:['A transferência ficou incompleta ou uma das fichas mudou. A anterior continua em uso. Guarde as duas e peça ajuda ao mestre antes de trocar o link.','The transfer is incomplete or one of the sheets changed. The previous sheet is still in use. Keep both copies and ask the GM for help before changing the link.'],
    trocada:['A Carteira já usa a cópia nova.','The Wallet now uses the new copy.'],
    velha:['Abrir anterior','Open previous sheet'],nova:['Abrir cópia','Open copy'],
    conferirCopia:['Abra as duas fichas e compare os retratos e as abas que você criou. Imagens soltas, comentários e histórico podem ficar só na anterior.','Open both sheets and compare portraits and any tabs you added. Floating images, comments and history may remain only in the previous file.'],
    aposTroca:['Depois da troca, escolha a cor de novo em Ficha Principal!AS28. Se você já somava Porte Incomum à mão em Ficha Pessoal!AH15, retire só essa parcela. Mantenha os outros ajustes. Compartilhe o novo link com quem precisar.','After switching, reselect the colour in Ficha Principal!AS28. If you manually added Porte Incomum in Ficha Pessoal!AH15, subtract just that bonus. Keep all other adjustments. Share the new link as needed.'],
    revisarCampos:['Diferenças que ficaram só na anterior','Differences kept only in the previous sheet'],
    alertasCopia:['Revise estas fórmulas ou escolhas de menu na cópia','Review these formulas or dropdown selections in the copy'],
    compartilhada:['Acesso anterior','Previous access'],
    usarCopia:['Conferi e quero usar a cópia','I reviewed it and want to use the copy'],
    totalMigrado:['Alterações conferidas por aba','Verified changes by tab'],
    abasExtras:['Abas copiadas','Copied tabs'],
    modelos:['Modelo de ficha','Sheet template'],modeloBloqueado:['O bot só cria ficha vazia a partir da oficial Ciclo Maldito, com /personagem criar, quando a criação está liberada. Um modelo próprio do servidor ainda não entra nisso. Você pode cadastrar uma ficha existente pelo Discord.','The bot only creates empty sheets from the official Ciclo Maldito, with /character create, when creation is enabled. A server template is not used for that yet. You can register an existing sheet through Discord.'],
    modeloOficiais:['Padrão: ficha oficial do Ciclo Maldito','Default: official Ciclo Maldito sheet'],modeloServidor:['Modelo personalizado do servidor','Custom server template'],
    titulo:['Carteira de personagens','Character Wallet'],subtitulo:['Seus personagens e suas fichas, no mesmo lugar.','Your characters and sheets, together.'],idioma:['Idioma da página','Page language'],sair:['Encerrar sessão','Sign out'],demo:['Demonstração local · contas e fichas fictícias.','Local demo · fictional accounts and sheets.'],
    entrartitulo:['Entre para abrir a Carteira','Sign in to open the Wallet'],entrartexto:['Use uma conta Discord que participe deste servidor. O cartão básico fica visível aos membros; detalhes e análise exigem acesso de responsável ou equipe autorizada.','Use a Discord account that belongs to this server. Members can see basic cards; details and analysis require owner or authorised staff access.'],entrar:['Entrar com Discord','Sign in with Discord'],reabrir:['Reabrir Carteira','Reopen Wallet'],google:['Esta página não pede senha do Google. Ver e analisar não alteram a planilha.','This page does not ask for a Google password. Viewing and analysing do not edit the sheet.'],preencher:['Preencher a ficha pelo site','Fill in the sheet on the site'],
    lista:['Personagens','Characters'],meus:['Meus personagens','My characters'],escolher:['Escolha um personagem','Choose a character'],vazio:['Nenhum personagem nesta lista. Para cadastrar sua ficha, use /personagem cadastrar no Discord.','No characters in this list. To register your sheet, use /character register in Discord.'],anterior:['Anterior','Previous'],proxima:['Próxima','Next'],cartao:['CARTÃO DO PERSONAGEM','CHARACTER CARD'],responsavel:['Jogador responsável','Player'],galeriadono:['Outros personagens deste jogador','More characters from this player'],atualizar:['Atualizar dados','Refresh data'],detalhes:['Ver detalhes privados','View private details'],analisar:['Analisar ficha','Analyse sheet'],cadastro:['Cadastro e análise não aprovam a ficha. A decisão continua com o mestre.','Registration and analysis do not approve the sheet. The GM makes the decision.'],privado:['ÁREA PRIVADA · SÓ PARA SUA CONTA','PRIVATE AREA · YOUR ACCOUNT ONLY'],arquivo:['Abrir planilha · Google verifica seu acesso','Open sheet · Google checks access'],rodape:['Ver e analisar só consultam a ficha. Confira o horário da leitura no cartão. Para trocar o arquivo ou editar a apresentação, use /personagem no Discord.','Viewing and analysing only read your sheet. Check the last-read time on the card. To replace the file or edit the presentation, use /character in Discord.'],
    carregando:['Consultando…','Loading…'],nunca:['A ficha ainda não foi consultada.','The sheet has not been read yet.'],leitura:['Última leitura da ficha: ','Sheet last read: '],antigo:['Dados salvos · precisam de atualização.','Saved data · refresh needed.'],falhouAtualizar:['Não foi possível atualizar agora. Estes são os últimos dados salvos.','Could not refresh right now. These are the last saved data.'],origem:['Origem','Origin'],caminho:['Caminho','Path'],idade:['Idade','Age'],cla:['Clã','Clan'],nivel:['Nível','Level'],vida:['Vida','HP'],pe:['PE','EP'],defesa:['Defesa','Defence'],listaDe:['Personagens de ','Characters by '],lido:['lido em ','read '],naoLido:['ainda não lido','not read yet'],desatualizado:['precisa atualizar','needs refresh'],jogador:['Jogador','Player'],sessao:['Sua sessão terminou. Reabra a Carteira para entrar novamente.','Your session ended. Reopen the Wallet to sign in again.'],acesso:['Você não tem acesso a esta consulta ou o personagem não está disponível neste servidor.','You cannot access this view, or the character is unavailable in this server.'],conflito:['A fonte, campanha ou apresentação mudou. Abra uma nova consulta.','The source, campaign or presentation changed. Open a new view.'],leituraErro:['A ficha está incompleta ou recalculando. Confira a planilha e tente novamente.','The sheet is incomplete or recalculating. Check it and try again.'],temporario:['Não consegui consultar agora. Tente novamente em instantes.','Could not load this right now. Try again shortly.'],ocupado:['Há consultas demais em andamento. Tente novamente em instantes.','Too many requests are in progress. Please try again shortly.'],instrucao:['Abra o link da Carteira pelo cartão do personagem no Discord.','Open the Wallet link from a character card in Discord.'],conexao:['Não foi possível confirmar o login. Reabra a Carteira e tente novamente.','Could not confirm sign-in. Reopen the Wallet and try again.'],conectado:['Conectado como ','Signed in as '],pular:['Ir para o conteúdo','Skip to content'],galeriaPaginas:['Páginas da galeria','Gallery pages'],privadoPaginas:['Páginas da consulta privada','Private view pages']
  };
  const t=k=>(words[k]||words.temporario)[lang==='en'?1:0];
  function translate(){document.documentElement.lang=lang;document.title=t('titulo')+' · Guias do Ciclo';$('idioma').value=lang;document.querySelectorAll('[data-t]').forEach(e=>e.textContent=t(e.dataset.t));document.querySelectorAll('[data-label]').forEach(e=>e.setAttribute('aria-label',t(e.dataset.label)));if(!s)$('entrar').textContent=t('reabrir');$('identidade').textContent=s?.autenticado?t('conectado')+(s.nome||t('jogador')):'';
    $('modelos').hidden=!s?.autenticado||!s?.modelos;
    const selected=s?.modelos?.escolha;
    $('modelo-escolhido').textContent=selected?({era:'Era da Revolução (modelo antigo)',ciclo:'Ciclo Maldito',oficiais:t('modeloOficiais'),servidor:t('modeloServidor')}[selected]||''):'';
  }
  function clearPrivate(){$('revisao-modelo').replaceChildren();privateKind=null;privateTotal=0;$('privado').hidden=true;$('campos-privados').replaceChildren();for(const id of ['titulo-privado','descricao-privada','rodape-privado'])$(id).textContent='';$('arquivo').removeAttribute('href');}
  function clear(){epoch++;clearTimeout(timer);s=null;card=null;data=null;clearPrivate();$('grade').replaceChildren();$('nome').textContent='';$('frase').textContent='';$('extras').replaceChildren();$('imagem').removeAttribute('src');$('imagem').hidden=true;$('identidade').textContent='';$('area').hidden=true;$('sair').hidden=true;$('login').hidden=false;translate();}
  function fail(code){clearPrivate();if(code==='sessao')clear();$('erro').textContent=t(code==='leitura'?'leituraErro':code);$('erro').hidden=false;}
  async function api(path,body){const version=epoch;let r,value;try{r=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json','X-CSRF-Token':s?.csrf||''},body:body===undefined?undefined:JSON.stringify(body)});value=await r.json();}catch{throw new Error('temporario');}if(version!==epoch)throw new Error('sessao');if(!r.ok)throw new Error(['sessao','acesso','conflito','leitura','ocupado','limite'].includes(value.erro)?(value.erro==='limite'?'ocupado':value.erro):'temporario');const seconds=Number(r.headers.get('X-Carteira-Expira-Em'));if(seconds>0){clearTimeout(timer);timer=setTimeout(()=>fail('sessao'),seconds*1000);}return value;}
  async function action(fn){if(busy)return;busy=true;$('erro').hidden=true;$('andamento').textContent=t('carregando');const v=epoch;buttons();try{await fn();}catch(e){if(v===epoch)fail(e.message);}finally{busy=false;$('andamento').textContent='';buttons();}}
  function buttons(){$('migrar').hidden=!s?.migrar||!card?.capacidades?.preencher;document.querySelectorAll('button:not(#sair)').forEach(e=>e.disabled=busy);$('idioma').disabled=busy;$('anterior').disabled=busy||page===0;$('proxima').disabled=busy||!data?.proximo;const cap=card?.capacidades||{};$('acoes').hidden=!cap.ver_detalhes;$('detalhes').hidden=!cap.ver_detalhes;$('analisar').hidden=!cap.analisar;$('atualizar').hidden=!cap.ver_detalhes;$('preencher-linha').hidden=!s?.preencher||!cap.preencher;if(card)$('preencher').href='/carteira/'+gid+'/'+card.id+'/preencher?idioma='+lang;$('privado-anterior').disabled=busy||!privateKind||privatePage===0;$('privado-proxima').disabled=busy||!privateKind||privatePage>=privateTotal-1;}
  async function session(){s=await api(prefix+'/sessao');if(!chosen)lang=s.idioma||'pt-BR';translate();$('demo').hidden=!s.demonstracao;$('login').hidden=s.autenticado;$('area').hidden=!s.autenticado;$('sair').hidden=!s.autenticado;$('identidade').textContent=s.autenticado?t('conectado')+(s.nome||t('jogador')):'';return s.autenticado;}
  function inline(el,value){el.replaceChildren();const text=String(value||'').replace(/<t:(\d{1,12})(?::[tTdDfFR])?>/g,(_,v)=>date(Number(v))).replace(/<@!?(\d{1,22})>/g,(_,id)=>id===card?.responsavel?(card.responsavel_nome||t('jogador')):t('jogador')).replace(/\\([\\*_\[\]`])/g,'$1');for(const token of text.split(/(`[^`\n]{1,300}`|\*\*[^*\n]+\*\*)/g)){let child;if(token.startsWith('`')&&token.endsWith('`')){child=document.createElement('code');child.textContent=token.slice(1,-1);}else if(token.startsWith('**')&&token.endsWith('**')){child=document.createElement('strong');child.textContent=token.slice(2,-2);}else child=document.createTextNode(token);el.append(child);}}
  function date(value){return new Date(value*1000).toLocaleString(lang==='en'?'en-GB':'pt-BR');}
  function renderCard(){if(!card)return;const p=card.perfil;$('cartao').hidden=false;$('nome').textContent=p.nome;$('titulo-personagem').textContent=p.titulo||'';$('frase').textContent=p.frase||'';$('frase').hidden=!p.frase;$('responsavel').textContent=card.responsavel_nome||t('jogador');$('responsavel').href='https://discord.com/users/'+card.responsavel;$('extras').replaceChildren();for(const k of ['nivel','idade','cla','origem','caminho','vida','pe','defesa'])if(p[k]!==undefined&&p[k]!==''){const a=document.createElement('dt'),b=document.createElement('dd');a.textContent=t(k);b.textContent=p[k];$('extras').append(a,b);}$('faixa').querySelector('rect').setAttribute('fill','#'+Number(p.cor??0x397b77).toString(16).padStart(6,'0'));$('leitura').textContent=card.lido_em?t('leitura')+date(card.lido_em):t('nunca');$('atualizacao').hidden=!card.precisa_atualizar&&!card.aviso;$('atualizacao').textContent=card.aviso?t('falhouAtualizar'):t('antigo');$('imagem').hidden=!p.imagem_id;if(p.imagem_id){$('imagem').alt=p.nome;$('imagem').src=prefix+'/personagens/'+card.id+'/imagem?v='+Date.now();}else $('imagem').removeAttribute('src');buttons();}
  const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
  const hex=c=>'#'+Number(c??0x397b77).toString(16).padStart(6,'0');
  function tile(c){const p=c.perfil,li=el('li'),b=el('button','tile');b.type='button';b.dataset.id=c.id;b.setAttribute('aria-pressed',String(c.id===card?.id));b.style.setProperty('--cor',hex(p.cor));
    const img=el('span','tile-imagem');if(p.imagem_id){const i=el('img');i.alt='';i.loading='lazy';i.src=prefix+'/personagens/'+c.id+'/imagem';i.onerror=()=>i.remove();img.append(i);}else img.append(el('span','tile-inicial',(p.nome||'?').trim().charAt(0).toUpperCase()));if(p.nivel!==undefined)img.append(el('span','tile-nivel',t('nivel')+' '+p.nivel));
    const corpo=el('span','tile-corpo');corpo.append(el('span','tile-nome',p.nome));if(p.titulo)corpo.append(el('span','tile-titulo',p.titulo));
    const linha=[p.origem,p.caminho].filter(x=>x!==undefined&&x!=='').join(' · ');if(linha)corpo.append(el('span','tile-linha',linha));
    const nums=['vida','pe','defesa'].filter(k=>typeof p[k]==='number');if(nums.length){const g=el('span','tile-numeros');for(const k of nums){const s=el('span');s.append(el('b',null,String(p[k])),document.createTextNode(t(k)));g.append(s);}corpo.append(g);}
    const velho=c.precisa_atualizar&&c.capacidades?.ver_detalhes;corpo.append(el('span','tile-rodape'+(velho?' alerta':''),c.lido_em?t('lido')+date(c.lido_em)+(velho?' · '+t('desatualizado'):''):t('naoLido')));
    b.append(img,corpo);b.addEventListener('click',()=>action(async()=>{await openCard(c.id);$('cartao').scrollIntoView({behavior:'smooth',block:'nearest'});}));li.append(b);return li;}
  function renderList(){const grade=$('grade');const lista=card&&!data.cartoes.some(c=>c.id===card.id)?[card,...data.cartoes]:data.cartoes;grade.replaceChildren(...lista.map(tile));const dono=lista[0]?.responsavel_nome;$('galeria-titulo').textContent=dono?t('listaDe')+dono:t('lista');$('vazio').hidden=data.cartoes.length>0;grade.hidden=!lista.length;$('numero').textContent=String(page+1);buttons();}
  async function loadList(target,cursor='',go=0){clearPrivate();history.replaceState(null,'','/carteira/'+gid+'?idioma='+lang);owner=target;data=await api(prefix+'/galeria?'+new URLSearchParams({dono:target,depois:cursor}));page=go;card=null;$('cartao').hidden=true;renderList();if(data.cartoes.length)await openCard(data.cartoes[0].id);}
  async function openCard(id){clearPrivate();card=await api(prefix+'/personagens/'+id);renderCard();renderList();history.replaceState(null,'','/carteira/'+gid+'/'+id+'?idioma='+lang);if(card.precisa_atualizar&&card.capacidades.ver_detalhes){card=await api(prefix+'/personagens/'+id+'/atualizar',{});data.cartoes=data.cartoes.map(c=>c.id===card.id?card:c);renderCard();renderList();}}
  async function privateView(kind,at=0){clearPrivate();const d=await api(prefix+'/personagens/'+card.id+'/'+kind,{pagina:at,idioma:lang});privateKind=kind==='detalhes'?'detalhes':'analise';privatePage=d.pagina;privateTotal=d.total;$('privado').classList.toggle('estado-erro',d.cor===0xCC0102);$('privado').classList.toggle('estado-ok',d.cor===0x2E8B57);$('privado').classList.toggle('estado-info',d.cor===0x547D8C);$('titulo-privado').textContent=d.titulo;inline($('descricao-privada'),d.descricao);$('campos-privados').replaceChildren();for(const f of d.campos){const section=document.createElement('section'),h=document.createElement('h3'),v=document.createElement('p');section.className='campo';inline(h,f.nome);inline(v,f.valor);section.append(h,v);$('campos-privados').append(section);}inline($('rodape-privado'),d.rodape);$('pagina-privada').textContent=(d.pagina+1)+' / '+d.total;$('privado-anterior').disabled=d.pagina===0;$('privado-proxima').disabled=d.pagina>=d.total-1;const url=new URL(d.arquivo);if(url.protocol==='https:'&&url.hostname==='docs.google.com')$('arquivo').href=url.href;$('privado').hidden=false;$('titulo-privado').focus();}
  const on=(id,fn)=>$(id).addEventListener('click',()=>action(fn));
  on('entrar',async()=>{if(!s){location.reload();return;}const d=await api(prefix+'/entrar',{idioma:lang,...(deep?{personagem:deep}:{})});const u=new URL(d.url);if((u.protocol==='https:'&&u.hostname==='discord.com')||(s.demonstracao&&u.origin===location.origin))location.assign(u.href);else throw new Error('acesso');});
  $('sair').onclick=async()=>{const csrf=s?.csrf;clear();try{const r=await fetch('/api/carteira/sair',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf||''},body:'{}'});if(!r.ok)fail('temporario');}catch{fail('temporario');}};
  on('meus',async()=>{cursors=[''];await loadList(s.usuario);});on('galeria-dono',async()=>{cursors=[''];await loadList(card.responsavel);});
  for(const [id,delta] of [['anterior',-1],['proxima',1]])on(id,async()=>{const n=page+delta,c=cursors[n]??data.proximo;if(n===cursors.length)cursors.push(c);await loadList(owner,c,n);});
  on('atualizar',async()=>{clearPrivate();card=await api(prefix+'/personagens/'+card.id+'/atualizar',{});data.cartoes=data.cartoes.map(c=>c.id===card.id?card:c);renderCard();renderList();});on('detalhes',()=>privateView('detalhes'));on('analisar',()=>privateView('analisar'));
  for(const [id,delta] of [['privado-anterior',-1],['privado-proxima',1]])on(id,()=>privateView(privateKind,privatePage+delta));
  $('imagem').onerror=()=>{$('imagem').hidden=true;};$('idioma').onchange=()=>{chosen=true;lang=$('idioma').value;history.replaceState(null,'',location.pathname+'?idioma='+lang);translate();clearPrivate();renderCard();if(data)renderList();};
  async function start(){if(!valid){$('entrar').hidden=true;$('login').querySelector('p').textContent=t('instrucao');return;}if(await session()){if(deep){card=await api(prefix+'/personagens/'+deep);const target=card.responsavel;data=await api(prefix+'/galeria?'+new URLSearchParams({dono:target}));owner=target;renderList();await openCard(deep);}else await loadList(s.usuario);}if(new URLSearchParams(location.search).has('erro'))fail('conexao');}
  window.addEventListener('pageshow',e=>{if(e.persisted){clear();action(start);}});
  document.addEventListener('visibilitychange',()=>{
    if(document.visibilityState!=='visible'||!s?.autenticado)return;
    // Ao voltar da planilha, só restaura a revisão após revalidar a sessão e o cartão.
    const nodes=Array.from(review.childNodes),previous=s,id=card?.id;
    clearPrivate();
    action(async()=>{
      if(!await session()||!s.migrar||s.usuario!==previous.usuario||s.csrf!==previous.csrf)return;
      if(!nodes.length||!id||card?.id!==id)return;
      const current=await api(prefix+'/personagens/'+id);
      if(current.capacidades?.preencher)review.append(...nodes);
    });
  });
  const migrateButton=el('button','secundario');
  migrateButton.type='button';
  migrateButton.id='migrar';
  migrateButton.dataset.t='migrar';
  migrateButton.hidden=true;
  $('acoes').append(migrateButton);
  const review=el('section');
  review.id='revisao-modelo';
  review.setAttribute('aria-live','polite');
  $('acoes').after(review);

  function offer(key,body){
    const button=el('button','secundario',t(key));
    button.type='button';
    button.onclick=()=>action(()=>upgrade(body));
    review.append(button);
  }
  async function upgrade(body){
    const id=card.id;
    const path=prefix+'/personagens/'+id+'/migrar';
    let d=await api(path,body);
    while(d.estado==='andamento'){
      d=await api(path,{...body,consulta:d.consulta});
    }
    if(d.url){
      const u=new URL(d.url);
      if(u.origin!=='https://accounts.google.com')throw new Error('acesso');
      location.assign(u.href);
      return;
    }
    if(d.estado==='trocada')await openCard(id);
    review.replaceChildren();
    const write=text=>review.append(el('p','',text));
    if(d.estado==='modelo'){
      write(t('pedirModelo'));
      offer('escolherModelo',{seletor:true});
      return;
    }
    if(d.estado==='atual')return write(t('modeloAtual'));
    if(d.estado==='incompativel')return write(t('incompativel')+' '+d.lugar);
    for(const [label,file] of [['velha',d.anterior],['nova',d.arquivo]]){
      const link=el('a','',t(label));
      link.href='https://docs.google.com/spreadsheets/d/'+encodeURIComponent(file)+'/edit';
      link.target='_blank';link.rel='noopener noreferrer';
      review.append(link,document.createTextNode(' '));
    }
    if(d.estado!=='conferida'){
      write(t(d.estado));
      if(d.estado==='trocada')write(t('aposTroca'));
      return;
    }
    write(d.de+' → '+d.para);
    write(t('totalMigrado'));
    for(const [nome,n] of Object.entries(d.campos))write(nome+' · '+n);
    for(const [key,items] of [['abasExtras',d.abas],['revisarCampos',d.revisar],['alertasCopia',d.alertas],['compartilhada',d.acessos]]){
      if(!items.length)continue;
      const details=el('details');
      details.append(el('summary','',t(key)+' ('+items.length+')'),el('p','',items.join(', ')));
      review.append(details);
    }
    write(t('conferirCopia'));
    write(t('aposTroca'));
    offer('usarCopia',{usar:d.operacao});
  }
  on('migrar',()=>{
    clearPrivate();
    review.append(el('p','',t('migrarAjuda')));
    offer('prepararCopia',{});
  });
  translate();action(start);
})();
