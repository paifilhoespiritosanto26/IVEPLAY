"use strict";
(()=>{
 const dialog=$("messagesWindow"),contact=$("messagesContact"),history=$("messagesHistory"),status=$("messagesStatus"),input=$("messagesText"),send=$("messagesSend"),bubble=$("messagesBubble");
 let serial=0,sending=false,refreshing=false;
 const unreadBadge=element("span");
 unreadBadge.hidden=true;
 unreadBadge.style.cssText="position:absolute;top:0;right:0;background:#c62828;color:white;border-radius:999px;padding:2px 6px;font-size:12px;line-height:1.3;pointer-events:none";
 bubble.append(unreadBadge);
 const privateButton=$("chatPrivate"), privateLabel=privateButton.textContent;
 window.setPanelMessageUnread=count=>{
  const n=Number.isSafeInteger(count)&&count>0?count:0;
  unreadBadge.textContent=String(n);
  unreadBadge.hidden=!n;
  bubble.setAttribute("aria-label",n?"Chat: "+n+" avisos de mensagens não lidos":"Chat");
  privateButton.textContent=privateLabel+(n?" ("+n+")":"");
 };
 const pendingBar=element("div");
 pendingBar.hidden=true;
 pendingBar.style.cssText="flex:0 0 auto;max-height:18vh;overflow:auto;padding:2px 8px;background:#171717;color:#efc66c;border-bottom:1px solid #9a783b";
 history.parentNode.insertBefore(pendingBar,history);
 let pendingBusy=false,pendingEpoch=0,pendingItems=[];
 async function loadPending(){
  if(pendingBusy||!token||!dialog.open||document.hidden)return;
  const g=generation,epoch=pendingEpoch;
  pendingBusy=true;
  try{
   const out=await api("/api/notifications/inbox");
   if(g!==generation||epoch!==pendingEpoch||!dialog.open)return;
   if(!Array.isArray(out.items)||out.items.length>50)return;
   pendingItems=out.items.filter(row=>!row.read&&row.category==="messages");
   window.setPanelMessageUnread?.(out.items.filter(row=>!row.read&&(row.category==="messages"||row.title==="Nova mensagem")).length);
   renderPending();
  }catch{}finally{if(epoch===pendingEpoch)pendingBusy=false;}
 }
 function renderPending(){
  const groups=new Map();
  for(const row of pendingItems){
   if(typeof row.peer_id!=="string"||!Array.from(contact.options).some(o=>o.value===row.peer_id))continue;
   if(!groups.has(row.peer_id))groups.set(row.peer_id,[]);
   groups.get(row.peer_id).push(row.id);
  }
  pendingBar.replaceChildren();
  pendingBar.hidden=!groups.size;
  if(!groups.size)return;
  for(const [peer,ids] of groups){
   const opt=Array.from(contact.options).find(o=>o.value===peer);
   const line=element("div");
   line.style.cssText="display:flex;align-items:center;gap:6px;min-height:30px;padding:2px 0";
   const label=element("span",opt.textContent.split(" — ")[0]+" • "+ids.length+(ids.length===1?" nova":" novas"));
   label.title=opt.textContent;
   label.style.cssText="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px";
   const btn=element("button","Abrir ›");
   btn.type="button";
   btn.setAttribute("aria-label","Abrir conversa com "+opt.textContent);
   btn.style.cssText="flex:0 0 auto;width:auto;min-width:0;min-height:30px;margin:0;padding:3px 9px;font-size:12px;line-height:1.2;white-space:nowrap";
   btn.onclick=async()=>{
    if(sending||!dialog.open||!token)return;
    if(input.value.trim()&&contact.value!==peer&&!confirm("Trocar de conversa e descartar o texto não enviado?"))return;
    const g=generation,epoch=pendingEpoch;
    if(contact.value!==peer){contact.value=peer;clearComposer();}
    if(!await refresh()||g!==generation||epoch!==pendingEpoch||!dialog.open||contact.value!==peer)return;
    try{
     await api("/api/notifications/read","POST",{ids});
     if(g!==generation||epoch!==pendingEpoch)return;
     pendingItems=pendingItems.filter(row=>!ids.includes(row.id));
     renderPending();
     await loadPending();
    }catch{if(g===generation&&epoch===pendingEpoch)status.textContent="Conversa aberta. Não foi possível marcar o aviso como lido.";}
   };
   line.append(label,btn);
   pendingBar.append(line);
  }
 }
 function resizeComposer(){
  input.style.height="auto";
  const limit=Math.max(64,Math.min(180,Math.floor(window.innerHeight*.28)));
  input.style.height=Math.min(limit,input.scrollHeight+2)+"px";
 }
 input.addEventListener("input",resizeComposer);
 function clearComposer(){input.value="";input.style.height="";}

 function clear(){serial++;sending=false;refreshing=false;pendingEpoch++;pendingBusy=false;pendingItems=[];pendingBar.replaceChildren();pendingBar.hidden=true;$("chatChoices").hidden=true;bubble.setAttribute("aria-expanded","false");contact.disabled=false;contact.replaceChildren(new Option("Selecionar contato",""));history.replaceChildren();clearComposer();send.disabled=true;status.textContent="";if(dialog.open)dialog.close();}
 window.clearPanelMessages=clear;
 function valid(s,g){return s===serial&&g===generation&&!!token&&dialog.open;}
 async function refresh(quiet=false){
  if(quiet&&(refreshing||sending||!dialog.open||!contact.value||document.hidden))return;
  const s=++serial,g=generation,peer=contact.value;
  refreshing=true;
  if(!quiet){history.replaceChildren();send.disabled=true;}
  if(!peer){refreshing=false;status.textContent="Selecione um contato.";return;}
  if(!quiet)status.textContent="Carregando conversa...";
  try{
   const out=await api("/api/messages/"+encodeURIComponent(peer));
   if(!valid(s,g))return;
   const atBottom=history.scrollHeight-history.scrollTop-history.clientHeight<60;
   const oldTop=history.scrollTop;
   const rows=out.messages.map(m=>element("p",m.text,m.mine?"mine":"theirs"));
   history.replaceChildren(...rows);
   if(!quiet||atBottom)history.scrollTop=history.scrollHeight;else history.scrollTop=oldTop;
   status.textContent=out.messages.length?"":"Nenhuma mensagem nesta conversa.";
   send.disabled=sending;
   return true;
  }catch{if(valid(s,g)&&!quiet)status.textContent="Conversa indisponível.";}
  finally{if(s===serial)refreshing=false;}
 }
 const choices=$("chatChoices");
 bubble.onclick=()=>{if(!token||dialog.open)return;choices.hidden=!choices.hidden;bubble.setAttribute("aria-expanded",String(!choices.hidden));};
 $("chatHelp").onclick=()=>{choices.hidden=true;bubble.setAttribute("aria-expanded","false");openPanelHelp();};
 async function openPrivate(peer=""){
  choices.hidden=true;
  if(!token||dialog.open)return;
  clear();dialog.showModal();bubble.setAttribute("aria-expanded","true");
  const s=++serial,g=generation;status.textContent="Carregando contatos...";
  try{
   const out=await api("/api/messages");
   if(!valid(s,g))return;
   for(const c of out.contacts)contact.append(new Option(c.username+" — "+(titles[c.role]||c.role),c.id));
   status.textContent=out.contacts.length?"Selecione um contato.":"Nenhum contato autorizado disponível.";
   if(peer&&out.contacts.some(c=>c.id===peer)){contact.value=peer;await refresh();}
   if(g===generation&&dialog.open)void loadPending();
  }catch{if(valid(s,g))status.textContent="Central de mensagens indisponível.";}
 }
 $("chatPrivate").onclick=()=>openPrivate();
 function openNotificationChat(peer=""){if(!token)return false;if(!dialog.open)void openPrivate(peer);else if(peer&&Array.from(contact.options).some(o=>o.value===peer)){contact.value=peer;clearComposer();void refresh();}return true;}
 window.openNotificationChat=openNotificationChat;
 navigator.serviceWorker?.addEventListener("message",event=>{if(event.data?.kind==="iveplay_open_chat"){if(!openNotificationChat())location.hash="messages";}});
 dialog.addEventListener("close",()=>{bubble.setAttribute("aria-expanded","false");if(!dialog.open)clear();});
 $("messagesClose").onclick=()=>dialog.close();
 $("helpClose").addEventListener("click",()=>bubble.focus());
 contact.onchange=()=>{clearComposer();refresh();};
 $("messagesRefresh").onclick=()=>refresh();
 setInterval(()=>{if(token&&dialog.open&&contact.value&&!document.hidden)void refresh(true);},5000);
 setInterval(()=>{if(token&&dialog.open&&!document.hidden)void loadPending();},15000);
 $("messagesForm").onsubmit=async e=>{
  e.preventDefault();const peer=contact.value,text=input.value.trim(),g=generation;
  if(!token||!peer||!text||sending||send.disabled)return;
  sending=true;send.disabled=true;contact.disabled=true;
  try{await api("/api/messages/"+encodeURIComponent(peer),"POST",{text});if(g===generation&&dialog.open&&contact.value===peer){clearComposer();await refresh();}}
  catch{if(g===generation&&dialog.open)status.textContent="Envio não confirmado. Atualize a conversa antes de tentar novamente.";}
  finally{if(g===generation){sending=false;contact.disabled=false;send.disabled=!dialog.open||!contact.value;}}
 };
})();
