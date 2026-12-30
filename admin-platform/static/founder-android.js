"use strict";
// Native WebMessagePort posted only to the HTTPS panel. The browser receives
// a pairing fingerprint, never the private credential used by the service.
(()=>{
 if(!/IVEPLAYFounderNative\/1\.4\b/.test(navigator.userAgent)||!navigator.userAgent.includes("IveAlerts/1"))return;
 let port, events;
 window.addEventListener("message",e=>{
  if(e.data!=="iveplay.alerts.v1"||!e.ports?.length||e.source)return;
  port=e.ports[0];
  port.onmessage=msg=>{
   try{events?.(JSON.parse(msg.data));}catch{}
  };
  port.start();
  port.postMessage("status");
 });
 window.iveAndroidSetup=({section,form,save,enabled,fields,status,g})=>{
  let disposed=false, confirmed=false, attempts=0, retry, deadline, fetching=false, reloadNeeded=false;
  const panelRole=role;
  const endpoint=panelRole==="super_admin"?"/api/founder/android":"/api/notifications/android";
  const account=()=>!disposed&&g===generation&&role===panelRole&&!!token;
  const info=element("p","Conectando ao Android…"),allow=element("button","Ativar avisos do Android");
  const reconnect=element("button","Reconectar ao Android");
  reconnect.type="button";reconnect.hidden=true;
  const verify=element("button","Enviar aviso de conferência"),stop=element("button","Desvincular este celular");
  const delayed=element("button","Testar com tela bloqueada • 5 s");
  delayed.type="button";
  let ticker=null;
  const settings=element("button","Abrir permissões do Android");
  const quick=element("button","Ligar monitor contínuo");
  let registered=false, permitted=false, digest="", watching=false, waiting=false, test="", timeout;
  for(const b of [allow,verify,stop,settings,quick])b.type="button";
  section.classList.add("android-alerts");
  info.setAttribute("role","status");
  const helper=element("small","O monitor contínuo mantém um aviso fixo e consulta a cada 2 minutos. Sem ele, o Android agenda consultas a partir de 15 minutos e pode adiá-las para poupar bateria.");
  const banner=element("button","Configurar avisos do Android");
  banner.type="button";banner.className="phone-warning";banner.hidden=true;
  banner.onclick=()=>{openPanelView("settingsSection");window.iveReveal?.("mobileNotificationSettings");section.scrollIntoView({block:"start"});};
  if(panelRole==="super_admin")$("top").after(banner);
  section.append(element("h3","Notificações do Android • 1.4"),info,
    element("small","Autorize por 90 dias apenas no seu celular. A ativação substitui o aparelho anterior desta conta. O Chrome continua separado."),
    reconnect,allow,settings,verify,delayed,status,quick,helper,form,stop);
  $("settingsSection").prepend(section);window.iveRefreshMenu?.();
  function sync(){
   for(const i of Object.values(fields))i.disabled=!enabled.checked;
   allow.hidden=!confirmed;
   allow.disabled=waiting||!digest||save.disabled||!confirmed;
   reconnect.disabled=waiting||fetching;
   stop.disabled=waiting||fetching;
   quick.disabled=waiting||fetching;
   allow.textContent=registered?"Renovar avisos por 90 dias":"Ativar avisos do Android";
   verify.hidden=quick.hidden=!registered||!permitted;
   quick.textContent=watching?"Pausar monitor contínuo":"Ligar monitor contínuo";
   stop.hidden=!registered;
   settings.hidden=permitted;
   delayed.hidden=verify.hidden||!navigator.userAgent.includes("IVEPLAYFounderNative/1.4.2");
   delayed.disabled=verify.disabled=!!test||waiting||ticker!==null;
   banner.hidden=!confirmed||(registered&&permitted);
   banner.textContent=registered?"Permitir notificações no Android":"Ativar avisos do Android";
  }
  const call=action=>api(endpoint,"POST",{action,device:digest});
  function apply(r){
   clearTimeout(retry);clearTimeout(deadline);
   attempts=0;confirmed=true;reloadNeeded=false;reconnect.hidden=true;
   registered=!!r.connected;
   info.textContent=registered?(permitted?"Avisos vinculados até "+new Date(r.expires_at*1000).toLocaleDateString("pt-BR")+".":"Avisos bloqueados nas configurações do Android."):
    r.other?"Outro celular está vinculado. Ative aqui para trocar.":"Toque em Ativar avisos do Android e permita as notificações.";
   try{
    if(registered&&permitted)port.postMessage("paired");
    else if(!registered)port.postMessage("unpaired");
   }catch{bridgeLost();}
   sync();
  }
  const execute=async fn=>{
   if(!account()||waiting)return;
   waiting=true;sync();
   try{await fn();}catch(e){
    if(account())status.textContent=e.httpStatus===429?"Aguarde um minuto entre conferências.":e.httpStatus===403?"Entre novamente no painel.":e.httpStatus===409?"Salve as preferências e vincule novamente.":"Falha de conexão. Tente novamente.";
   }finally{waiting=false;if(account())sync();}
  };
  function savePrefs(){
   return api("/api/notifications/preferences","PUT",{enabled:enabled.checked,categories:Object.fromEntries(Object.entries(fields).map(([k,i])=>[k,i.checked]))});
  }
  async function pair(){
   enabled.checked=true;
   await savePrefs();if(!account())return;
   const r=await call("authorize_90_days");if(!account())return;
   apply(r);status.textContent="Autorização salva. Envie a conferência e ligue o monitor contínuo para receber mais rápido.";
  }
  function bridgeLost(){
   if(!account())return;
   clearTimeout(retry);
   reconnect.hidden=false;
   reloadNeeded=attempts>=3;
   reconnect.textContent=reloadNeeded?"Reabrir painel":"Reconectar ao Android";
   info.textContent=reloadNeeded?"O Android não respondeu. Reabra o painel para tentar novamente.":"Verificando a comunicação com o aplicativo…";
   if(!reloadNeeded)retry=setTimeout(probe,1500);
   sync();
  }
  function probe(){
   if(!account()||waiting||fetching||document.hidden)return;
   clearTimeout(retry);
   attempts++;
   retry=setTimeout(bridgeLost,3500);
   try{port?.postMessage("status");}catch{bridgeLost();}
  }
  async function bounded(promise){
   try{
    return await Promise.race([promise,new Promise((_,reject)=>{
     deadline=setTimeout(()=>reject(new Error("timeout")),12000);
    })]);
   }finally{clearTimeout(deadline);}
  }
  async function refreshLink(){
   if(!account()||waiting||fetching||save.disabled||!digest)return;
   clearTimeout(retry);
   fetching=true;waiting=true;sync();
   try{
    const r=await bounded(call("refresh"));
    if(account()&&typeof r?.connected==="boolean")apply(r);
    else throw new Error("response");
   }catch(e){
    if(!account())return;
    reconnect.hidden=false;
    const denied=[401,403].includes(e.httpStatus);
    info.textContent=denied?"Entre novamente no painel para consultar os avisos.":"Não foi possível confirmar o vínculo agora. A autorização foi preservada no aplicativo.";
    if(!denied&&attempts<3)retry=setTimeout(probe,2500);
   }finally{waiting=false;fetching=false;if(account())sync();}
  }
  function resume(){
   if(!account()||document.hidden||waiting||save.disabled)return;
   attempts=0;clearTimeout(retry);retry=setTimeout(probe,400);
  }
  document.addEventListener("visibilitychange",resume);
  window.addEventListener("pageshow",resume);
  reconnect.onclick=()=>{
   if(!account()||waiting)return;
   if(reloadNeeded){window.location.reload();return;}
   attempts=0;
   if(save.disabled)void loadPreferences();else probe();
  };
  events=data=>{
   if(!account())return;
   if(data.kind==="status"||data.kind==="permission"){
    if(!/^[a-f0-9]{64}$/.test(data.device))return;
    clearTimeout(retry);
    reloadNeeded=false;reconnect.textContent="Reconectar ao Android";
    digest=data.device;permitted=!!data.allowed;watching=!!data.running;
    sync();
    if(data.kind==="permission"){
     if(permitted)void execute(pair);
     else status.textContent="Permita notificações do Chef Alertas nas configurações do Android.";
    }else if(!save.disabled)void refreshLink();
   }else if(data.kind==="watch"){
    watching=!!data.running;
    status.textContent=watching?"Monitor contínuo ligado. Pode fechar o painel.":"Monitor contínuo pausado. As consultas agendadas continuam.";
    sync();
   }else if(data.kind==="shown"&&test&&data.id===test){
    clearTimeout(timeout);test="";status.textContent="O Android confirmou o aviso na barra de notificações.";sync();
   }else if(data.kind==="error")status.textContent="O Android não confirmou a entrega. Confira a internet e as permissões.";
  };
  allow.onclick=()=>{if(!waiting&&digest)port.postMessage("permission");};
  settings.onclick=()=>port?.postMessage("settings");
  quick.onclick=()=>port?.postMessage(watching?"pause":"start");
  delayed.onclick=()=>execute(async()=>{
   if(ticker!==null||test||!registered||!permitted)return;
   status.textContent="Agendando no servidor…";
   let r;
   const start=Date.now();
   try{r=await call("verify_5s");}catch(e){
    if(e.httpStatus!==409)throw e;
    if(account())status.textContent="Confira a autorização e aguarde o registro do celular. Tente novamente em instantes.";
    return;
   }
   if(!account()||!r.scheduled)return;
   status.textContent="Bloqueie a tela agora. O servidor fará o envio automaticamente.";
   const tick=()=>{
    const left=Math.ceil((start+5000-Date.now())/1000);
    if(left>0&&account()){
     delayed.textContent="Aviso em "+left+" s • Bloqueie a tela";
     return;
    }
    clearInterval(ticker);ticker=null;
    delayed.textContent="Testar com tela bloqueada • 5 s";
    if(account()){
     sync();
     if(registered)status.textContent="Contagem encerrada. Confira se o aviso chegou com a tela bloqueada.";
    }
   };
   ticker=setInterval(tick,200);tick();
  });
  verify.onclick=()=>execute(async()=>{
   const r=await call("verify");if(!account())return;
   test=r.check;status.textContent="Aguardando a confirmação do Android…";
   port.postMessage("check:"+test);
   timeout=setTimeout(()=>{test="";if(account()){sync();status.textContent="Entrega ainda não confirmada. Veja a barra do Android."; }},30000);
  });
  stop.onclick=()=>execute(async()=>{
   await call("disconnect");if(!account())return;
   apply({});status.textContent="Este aparelho foi desvinculado.";
  });
  enabled.onchange=sync;
  form.onsubmit=e=>{e.preventDefault();void execute(async()=>{
   const r=await savePrefs();if(!account())return;
   if(!r.enabled)apply({});
   status.textContent=r.enabled?"Preferências salvas.":"Avisos desativados.";
  });};
  sync();
  async function loadPreferences(){
   if(!account()||fetching)return;
   fetching=true;sync();
   try{
    const r=await bounded(api("/api/notifications/preferences"));
    if(!account())return;
    enabled.checked=r.enabled;
    for(const [k,i] of Object.entries(fields))i.checked=r.categories?.[k]===true;
    save.disabled=false;status.textContent="";sync();
   }catch{
    if(account()){
     info.textContent="Não foi possível consultar as preferências. Toque em Reconectar ao Android.";
     reconnect.hidden=false;
    }
    return;
   }finally{fetching=false;if(account())sync();}
   if(digest)void refreshLink();else probe();
  }
  void loadPreferences();
  return ()=>{disposed=true;clearTimeout(deadline);clearTimeout(retry);document.removeEventListener("visibilitychange",resume);window.removeEventListener("pageshow",resume);clearInterval(ticker);clearTimeout(timeout);events=null;banner.remove();};
 };
 window.iveAndroidExit=()=>port?.postMessage("unpaired");
})();
