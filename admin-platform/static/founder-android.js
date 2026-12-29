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
  const account=()=>g===generation&&role==="super_admin"&&!!token;
  const info=element("p","Conectando ao Android…"),allow=element("button","Ativar avisos do Android");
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
  $("top").after(banner);
  section.append(element("h3","Notificações do Android • 1.4"),info,
    element("small","Uma autorização de 90 dias para o celular do fundador. Ativar aqui substitui o outro aparelho do Chef 1.4. O Chrome continua separado."),
    allow,settings,verify,delayed,status,quick,helper,form,stop);
  $("settingsSection").prepend(section);window.iveRefreshMenu?.();
  function sync(){
   for(const i of Object.values(fields))i.disabled=!enabled.checked;
   allow.disabled=waiting||!digest||save.disabled;
   allow.textContent=registered?"Renovar avisos por 90 dias":"Ativar avisos do Android";
   verify.hidden=quick.hidden=!registered||!permitted;
   quick.textContent=watching?"Pausar monitor contínuo":"Ligar monitor contínuo";
   stop.hidden=!registered;
   settings.hidden=permitted;
   delayed.hidden=verify.hidden||!navigator.userAgent.includes("IVEPLAYFounderNative/1.4.2");
   delayed.disabled=verify.disabled=!!test||waiting||ticker!==null;
   banner.hidden=registered&&permitted;
   banner.textContent=registered?"Permitir notificações no Android":"Ativar avisos do Android";
  }
  const call=action=>api("/api/founder/android","POST",{action,device:digest});
  function apply(r){
   registered=!!r.connected;
   info.textContent=registered?(permitted?"Avisos vinculados até "+new Date(r.expires_at*1000).toLocaleDateString("pt-BR")+".":"Avisos bloqueados nas configurações do Android."):
    r.other?"Outro celular está vinculado. Ative aqui para trocar.":"Toque em Ativar avisos do Android e permita as notificações.";
   if(registered&&permitted)port.postMessage("paired");
   else if(!registered)port.postMessage("unpaired");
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
  events=data=>{
   if(!account())return;
   if(data.kind==="status"||data.kind==="permission"){
    if(!/^[a-f0-9]{64}$/.test(data.device))return;
    digest=data.device;permitted=!!data.allowed;watching=!!data.running;
    sync();
    if(data.kind==="permission"){
     if(permitted)void execute(pair);
     else status.textContent="Permita notificações do Chef Fundador nas configurações do Android.";
    }else if(!save.disabled)void execute(async()=>{const r=await call("refresh");if(account())apply(r);});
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
  void (async()=>{
   try{
    const r=await api("/api/notifications/preferences");
    if(!account())return;
    enabled.checked=r.enabled;
    for(const [k,i] of Object.entries(fields))i.checked=r.categories?.[k]===true;
    save.disabled=false;status.textContent="";sync();
    port?.postMessage("status");
    if(!port)info.textContent="Aguardando o aplicativo. Se demorar, atualize o painel.";
   }catch{status.textContent="Entre novamente para configurar os avisos.";}
  })();
  return ()=>{clearInterval(ticker);clearTimeout(timeout);events=null;banner.remove();};
 };
 window.iveAndroidExit=()=>port?.postMessage("unpaired");
})();
