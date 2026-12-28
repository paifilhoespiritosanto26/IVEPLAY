"use strict";
(()=>{
 const el=element;
 const button=(title,fn)=>{
  const b=el("button",title);b.type="button";b.onclick=fn;return b;
 };
 let view=null,selection=null;
 const desk=$("streamDesk");
 const visible=(...nodes)=>nodes.filter(x=>x&&!x.hidden);
 function menu(current,keep=false){
  document.querySelectorAll("#dashboard .compact-off").forEach(n=>n.classList.remove("compact-off"));
  document.querySelectorAll("#dashboard .short-menu").forEach(n=>n.remove());
  if(!keep){desk.replaceChildren();selection=null;}
  view=current;window.iveReveal=null;
  if(!view)return;
  if(view==="streamingSection"){stream();return;}
  const section=$(view==="top"?"overview":view);
  if(!section)return;
  const children=[...section.children].filter(n=>n.tagName!=="H2");
  const groups=[];
  function group(title,...nodes){
   const parts=visible(...nodes);
   if(parts.length)groups.push({title,parts});
  }
  switch(view){
   case "settingsSection":
    group("Notificações",$("mobileNotificationSettings"));
    group("Segurança",$("sessionSection"));
    group("Listas",$("iptvOfferSection"));
    group("Operações",$("operationsSection"));break;
   case "applications":
    for(const row of $("apps").children)group((row.dataset.short||"Catálogo").replace(/^IVEPLAY /i,""),row);
    group("Cadastrar app",$("appForm"));break;
   case "clientSection":group("Meus clientes",$("clients"));group("Vincular por código",$("sellerCodeForm"));group("Vincular MAC",$("claimForm"));break;
   case "transfers":group("Movimentar",$("creditForm"));group("Histórico",$("creditHistory"));break;
   case "panelCustomers":group("Revendedores",...children);break;
   case "portalSection":group("Acessar portal",...children);break;
   case "resellers":group("Nova revenda",$("resaleTerms"),$("panelForm"));group("Convite",$("panelCustomerInviteShortcut"));break;
   case "salesSection":
    if($("walletDestinations"))group("Mercado Pago",$("salesMercadoPago"));
    group("Ativações MAC",section.querySelector(":scope > h3"),$("storeForm"),$("storeLink"));
    group("Vender painel",$("panelSalesSection"));break;
   case "financeSection":
    group("Resumo",...children);group("Carteira",$("walletSection"));break;
   case "walletSection":
    group("Mercado Pago",$("walletDestinations"));group("Saldo e extrato",$("walletMetrics"),$("walletStatus"));break;
   case "top":
    group("Ativações",$("activationChart"));group("Receitas",$("revenueChart"));group("Margem",$("marginChart"));
    group("Clientes",$("clientChart"));group("Revendas",$("resellerChart"));break;
  }
  if(!groups.length)return;
  const bar=el("div",undefined,"short-menu");
  const display=title=>{
   selection=title;
   groups.forEach(g=>{
    const open=g.title===title;
    g.b.setAttribute("aria-expanded",String(open));
    g.parts.forEach(n=>n.classList.toggle("compact-off",!open));
   });
  };
  for(const g of groups){
   g.b=button(g.title,()=>display(selection===g.title?null:g.title));bar.append(g.b);
  }
  (view==="top"?$("metrics"):section.querySelector("h2")).after(bar);
  display(selection);
  window.iveReveal=id=>{
   const g=groups.find(x=>x.parts.some(p=>p.id===id));if(g)display(g.title);
  };
 }
 window.iveCompact=menu;
 window.iveRefreshMenu=()=>{if(view&&view!=="streamingSection")menu(view,true);};
 const request=body=>api("/api/streaming/desk","POST",body);
 const when=t=>new Date(t*1000).toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"});
 const labels={trial:"Teste de canais",monthly:"Assinatura de 30 dias",calendar:"Assinatura de 1 mês",renew:"Renovação"};
 async function packages(box,kind,select){
  const g=generation;
  box.replaceChildren(el("p","Consultando pacotes…"));
  try{
   const data=await api("/api/founder/sigma/packages");
   if(!box.isConnected||generation!==g)return;
   if(data.status!=="ok"){
    box.replaceChildren(el("p",({access:"Confira packages.read e os IPs permitidos no Sigma.",limit:"Aguarde antes de consultar novamente.",subscription:"Confira sua assinatura da API.",token:"Token recusado."})[data.status]||"Catálogo indisponível."));
    return;
   }
   const items=data.items.filter(x=>!kind||kind===x.kind);
   box.replaceChildren(el("p",items.length?"1 conexão · Validade a partir da geração.":"Nenhum pacote compatível. Você ainda pode atender manualmente pelo fornecedor."));
   for(const item of items){
    const title=(item.kind==="trial"?"Teste de "+item.trial_hours+"h":item.kind==="calendar"?"1 mês":"30 dias")+" · "+item.name+" · "+item.server+" · "+item.credits+" crédito(s)";
    box.append(select?button(title,()=>select(item,title)):el("p",title));
   }
  }catch{box.replaceChildren(el("p","Não foi possível consultar os pacotes."));}
 }
 function stream(){
  const bar=el("div",undefined,"short-menu"),content=el("div");
  desk.replaceChildren(bar,content);
  const actions={pending:"Pendentes",invite:"Novo pedido",done:"Entregues",cancelled:"Cancelados"};
  if(role==="super_admin"){actions.sigma="Saldo Sigma";actions.packages="Pacotes Sigma";}
  for(const [key,title] of Object.entries(actions)){
   const b=button(title,()=>{
    const open=b.getAttribute("aria-expanded")!=="true";
    for(const item of bar.children)item.setAttribute("aria-expanded","false");
    content.replaceChildren();
    if(!open)return;
    b.setAttribute("aria-expanded","true");
    const box=el("div");content.append(box);
    if(key==="sigma")showSigma(box);
    else if(key==="packages")packages(box);
    else if(key==="invite")invite(box);else list(box,key);
   });
   b.dataset.streamAction=key;b.setAttribute("aria-expanded","false");bar.append(b);
  }
 }
 async function showSigma(box){
  const g=generation,status=el("p","Consultando saldo…");
  status.setAttribute("role","status");
  const refresh=button("Atualizar saldo",()=>showSigma(box));
  refresh.disabled=true;
  box.replaceChildren(el("h3","FSPLAY · Sigma"),status,refresh);
  const errors={
   token:"O Sigma recusou o token. Confira o cadastro no Render.",
   access:"O Sigma negou acesso. Confira a permissão de consulta do perfil e os IPs autorizados.",
   subscription:"Confira a assinatura da API de Revenda no Sigma.",
   limit:"Limite de consultas atingido. Aguarde antes de atualizar.",
   configuration:"Confira a configuração do token no Render.",
   format:"O Sigma respondeu sem um saldo reconhecido."
  };
  try{
   const data=await api("/api/founder/sigma/balance");
   if(!box.isConnected||generation!==g)return;
   if(data.status==="connected"&&Number.isSafeInteger(data.credits)){
    status.textContent=data.credits.toLocaleString("pt-BR")+(data.credits===1?" crédito":" créditos");
    box.append(el("small","Consulta em "+when(data.checked_at)+". O saldo pode levar 30 segundos para atualizar. Créditos de listas, separados dos créditos MAC."));
   }else status.textContent=errors[data.status]||"Sigma indisponível. Tente novamente mais tarde.";
  }catch(e){status.textContent=e.httpStatus===403?"Entre novamente como Chef Fundador.":"Não foi possível consultar o saldo.";}
  finally{refresh.disabled=false;}
 }
 function invite(box){
  const status=el("p");status.setAttribute("role","status");
  const create=button("Gerar link individual",async()=>{
   create.disabled=true;
   try{
    const {code}=await request({action:"invite"});
    if(!box.isConnected)return;
    const url=location.origin+"/streaming#pedido="+code;
    const field=el("input");field.readOnly=true;field.value=url;field.onclick=()=>field.select();
    const link=el("a","Abrir pedido");link.href=url;link.target="_blank";link.rel="noopener noreferrer";
    box.append(field,button("Copiar link",async()=>{
     try{await navigator.clipboard.writeText(url);status.textContent="Link copiado.";}
     catch{field.select();status.textContent="Copie o endereço selecionado.";}
    }),link);
    const share=whatsappSaleLink(url,"Olá! Use este link individual para pedir sua lista IVEPLAY. Ele vale 24 horas e aceita um pedido.");
    share.textContent="Enviar pedido por WhatsApp";
    box.append(share);
    if(navigator.share)box.append(button("Compartilhar",()=>navigator.share({title:"IVEPLAY",url}).catch(()=>{})));
    create.remove();
   }catch{status.textContent="Não foi possível gerar o link.";create.disabled=false;}
  });
  box.append(el("p","Para entregar a lista no próprio aparelho, peça ao cliente que faça o pedido no app atualizado. Este link é para entrega manual. Vale 24 horas e aceita um pedido de teste grátis de 4h, assinatura de 1 mês ou renovação de 30 dias. Cada plano pago custa R$ 25,00."),create,status);
 }
 async function list(box,state,after){
  const info=el("p","Consultando…");box.append(info);
  try{
   const {items,more}=await request({action:"list",state,after});
   if(!box.isConnected)return;
   info.textContent=items.length?"":"Nenhum pedido nesta categoria.";
   if(!after)box.prepend(button("Atualizar",()=>{const next=el("div");box.replaceWith(next);list(next,state);}));
   for(const row of items){
    const card=el("details");
    card.append(el("summary",row.name+" · "+labels[row.kind]),el("p","IVEPLAY "+row.app+" · "+row.mac),el("p",when(row.created_at)+(row.cents?" · R$ 25,00":" · Grátis")));
    if(row.mobile&&row.sigma_state==="issued"){
     if(row.review_recovered_at&&row.sigma_started){
      card.append(el("p","Lista existente recuperada sem nova emissão. Solicitação ao Sigma em "+when(row.sigma_started)+". Liberada no app em "+when(row.review_recovered_at)+"."));
     }else card.append(el("p",row.automatic?"Lista disponível no app.":"Entrega pelo aplicativo."));
    }
    if(row.expires_at)card.append(el("p",(row.expires_at<Date.now()/1000?"Venceu em ":"Vence em ")+when(row.expires_at)));
    if(state==="pending")fulfill(card,row);
    box.append(card);
   }
   if(more){const next=button("Mais pedidos",()=>{next.remove();list(box,state,items.at(-1).id);});box.append(next);}
  }catch{info.textContent="Não foi possível consultar os pedidos. Reabra a categoria ou entre novamente.";}
 }
 function fulfill(card,row){
  if(row.automatic && row.stage!=="review"){
   if(row.stage==="paid"&&row.sigma_state==="review"&&row.sigma_review_id){
    card.append(el("strong","Pix confirmado. O painel está consultando a mesma lista no Sigma."),el("p","Aguarde a entrega automática no app. Não gere outra lista."));
    return;
   }
   const line=({new:"Preparando o pedido.",resume:"Aguardando o cliente retomar o Pix no app.",pix:"Aguardando a confirmação do Pix de R$ 25,00.",paid:"Pix verificado. Preparando a lista."})[row.stage];
   card.append(el("p","Entrega automática no app. "+(line||"Verificando o pedido.")));
   return;
  }
  const paidReview=row.automatic&&row.mobile&&row.stage==="review"&&row.paid&&row.kind==="calendar";
  if(paidReview){
   card.append(el("strong","Pix confirmado. Não gere outra lista nem cobre novamente."));
   if(row.sigma_step==="response"&&[200,201].includes(row.sigma_http)&&row.sigma_error==="duration"){
    card.append(el("p","O Sigma respondeu, mas a validade da lista ficou em revisão. A entrega no app está pendente."));
   }
   if(row.sigma_started)card.append(el("p","Solicitação ao Sigma em "+when(row.sigma_started)+"."));
   card.append(el("p","Confira a emissão em Clientes no Sigma e atualize os pendentes. Se a lista já existir, preserve o acesso para recuperação."));
  }else if(row.automatic)card.append(el("p",row.kind==="trial"?"Teste grátis em verificação. Confira a emissão no Sigma antes de tentar novamente. O cliente não precisa pagar.":row.paid?"Pix confirmado. Confira a emissão no Sigma antes de concluir.":"Confira o pedido no Sigma e no Mercado Pago. Não emita outra lista nem solicite outro pagamento."));
  if(row.sigma_state==="issuing"&&Date.now()/1000<row.sigma_started+600){card.append(el("p","Emissão em andamento. Atualize os pendentes. Se persistir, confira o Sigma antes de continuar."));return;}
  const form=paidReview?el("details"):card;
  if(paidReview){
   form.append(el("summary","Registrar entrega feita fora do app"),
    el("p","Use apenas para um acesso já existente. Colar o M3U aqui permite copiar os dados para envio manual. O link não será enviado ao aplicativo."));
   card.append(form);
  }
  const status=el("p");status.setAttribute("role","status");
  function field(label,type){
   const l=el("label",label),i=el("input");i.type=type;l.prepend(i);form.append(l);return i;
  }
  const verify=(row.automatic||["issuing","review"].includes(row.sigma_state))?field(" Conferi este pedido diretamente no Sigma","checkbox"):null;
  const paid=row.cents?field(" Conferi o pagamento de R$ 25,00","checkbox"):null;
  if(row.automatic && paid){paid.checked=!!row.paid;paid.disabled=true;}
  if(!paidReview)card.append(el("p",row.mobile?"A entrega pelo Sigma disponibiliza a lista no app. O campo M3U serve apenas para copiar o acesso e enviar manualmente.":"O acesso fica apenas nesta tela. Na entrega manual, cole a lista M3U abaixo."));
  const raw=el("textarea");raw.placeholder="Mensagem ou link M3U";raw.autocomplete="off";raw.spellcheck=false;
  const hint=el("small","Vencimento informado pelo fornecedor, no horário local");
  form.append(raw,hint);
  if(paidReview)form.addEventListener("toggle",()=>{if(!form.open)raw.value="";});
  const expiry=field("","datetime-local");
  raw.oninput=()=>{
   const m=raw.value.match(/vence em\s*:?\s*(\d\d)\/(\d\d)\/(\d{4})\s+(\d\d:\d\d)/i);
   expiry.value=m?m[3]+"-"+m[2]+"-"+m[1]+"T"+m[4]:"";
  };
  const copy=button("Copiar acesso",async()=>{
   if(paid&&!paid.checked){status.textContent="Confira o pagamento primeiro.";return;}
   try{
    const u=new URL(raw.value.match(/https?:\/\/[^\s]+\/get\.php\?[^\s]+/i)?.[0]);
    const user=u.searchParams.get("username"),pass=u.searchParams.get("password");
    if(!user||!pass||u.username||u.password||/[\r\n]/.test(user+pass))throw Error();
    if(!(Date.parse(expiry.value)>Date.now())){status.textContent="Informe o vencimento correto.";return;}
    await navigator.clipboard.writeText(["IVEPLAY "+row.app,"Servidor "+u.origin,"Usuário "+user,"Senha "+pass,"Vence em "+when(Date.parse(expiry.value)/1000)].join("\n"));
    raw.value="";status.textContent="Acesso copiado. Envie em conversa privada ao cliente e confirme a entrega.";
   }catch{status.textContent="Confira o link M3U e a permissão de cópia. Você também pode entregar diretamente pelo fornecedor.";}
  });
  form.append(copy);
  const delivered=field(" Já entreguei o acesso","checkbox");
  async function finish(action){
   if(verify&&!verify.checked){status.textContent="Confira primeiro se houve emissão no Sigma.";return;}
   const end=Date.parse(expiry.value);
   if(action==="done"&&(!delivered.checked||(paid&&!paid.checked)||!(end>Date.now()))){status.textContent="Confira o vencimento e marque as confirmações.";return;}
   if(action==="cancelled"&&!confirm("Cancelar este pedido?"))return;
   done.disabled=cancel.disabled=true;
   try{
    await request({action,id:row.id,reconciled:!!verify?.checked,paid:!!paid?.checked,delivered:delivered.checked,expiry:Math.floor(end/1000)});
    card.replaceWith(el("p",action==="done"?"Entrega registrada.":"Pedido cancelado."));
   }catch{status.textContent="Confira o vencimento e atualize a lista para verificar o pedido.";done.disabled=cancel.disabled=false;}
  }
  const done=button(paidReview?"Confirmar entrega externa":"Concluir entrega",()=>finish("done")),cancel=button("Cancelar pedido",()=>finish("cancelled"));
  done.className="primary";form.append(done,cancel,status);
  if(row.automatic && row.paid)cancel.hidden=true;
  if(row.automatic && paid && !row.paid)done.hidden=copy.hidden=true;
  function issued(end){
   const d=new Date(end*1000);
   expiry.value=new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
   expiry.readOnly=true;raw.readOnly=true;raw.oninput=null;
   cancel.hidden=end>Date.now()/1000;
   if(paid){paid.checked=true;paid.disabled=true;}
  }
  if(row.sigma_state==="issued"){
   issued(row.sigma_expiry);
   status.textContent="Acesso já gerado. Recupere os dados no Sigma antes de confirmar a entrega.";
  }else if(verify){
   status.textContent="Confira o pedido no Sigma. Não gere outra lista. Registre a entrega apenas após localizar o acesso.";
  }else if(role==="super_admin"&&row.kind!=="renew"){
   const picker=el("div"),g=generation;
   let busy=false;
   const choose=button("Gerar pelo Sigma",()=>packages(picker,row.kind,async(item,title)=>{
    if(busy||!card.isConnected||g!==generation)return;
    if(paid&&!paid.checked){status.textContent="Confira o pagamento de R$ 25,00 primeiro.";return;}
    if(!confirm(title+"\nIVEPLAY "+row.app+" · "+row.mac+"\nGerar agora? A validade começa imediatamente."))return;
    busy=true;done.disabled=cancel.disabled=choose.disabled=true;
    status.textContent="Gerando… Aguarde nesta tela.";
    try{
     const data=await api("/api/founder/sigma/issue","POST",{id:row.id,package:item.id,server:item.server_id,cost:item.credits,confirmed:true,paid:!!paid?.checked});
     if(!card.isConnected||generation!==g)return;
     if(data.status==="issued" && data.mobile){
      card.replaceWith(el("p","Lista liberada no aplicativo. Vence em "+when(data.expiry)+"."));
      return;
     }
     if(data.status==="issued"){
      choose.remove();picker.remove();issued(data.expiry);raw.value=data.url;
      status.textContent="Acesso gerado! Copie e envie em conversa privada. Ao fechar, recupere os dados pelo Sigma.";
      done.disabled=false;
     }else if(["catalog","refused"].includes(data.status)){
      status.textContent=data.code===403?"Confira a permissão customers.create no Sigma.":"Emissão recusada. Confira o pacote, saldo e permissões antes de tentar de novo.";
      picker.replaceChildren();busy=false;done.disabled=cancel.disabled=choose.disabled=false;
     }else throw Error();
    }catch{
     status.textContent="Atualize os pendentes e confira o Sigma antes de qualquer nova ação. Não repita a emissão.";
    }
   }));
   raw.before(choose,picker);
   if(row.mobile){
    const manual=el("details");
    manual.append(el("summary","Entrega manual"),raw,hint,
     expiry.parentElement,copy,delivered.parentElement,done);
    manual.addEventListener("toggle",()=>{if(!manual.open)raw.value="";});
    cancel.before(status,manual);
   }
  }
  card.addEventListener("toggle",()=>{if(!card.open)raw.value="";});
 }
 window.ivePending=(done=false)=>{
  if(!token){location.hash=done===true?"streaming-done":"streaming";return;}
  openPanelView("streamingSection");
  const target=desk.querySelector(done===true?'[data-stream-action="done"]':'[data-stream-action="pending"]');
  if(target?.getAttribute("aria-expanded")==="false")target.click();
 };
 navigator.serviceWorker?.addEventListener("message",e=>{if(e.data?.kind==="iveplay_stream")window.ivePending(e.data.done===true);});
})();
