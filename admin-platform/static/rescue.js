"use strict";
(()=>{
 const by=id=>document.getElementById("rescue"+id);
 const dialog=document.getElementById("rescue");
 const parts=["Net","Host","License","Channels"];
 let owner=-1, epoch=0, busy=false, cooldown=0, clock, inFlight, timer, resume, summary="";
 const monitorLabels={
  catalog:"Serviço dos aplicativos indisponível",portal:"Portal ou serviço de ativação indisponível",
  licenses:"Falha na leitura de licenças",limited:"Consultas limitadas (HTTP 429)",
  paused:"Consultas de licença pausadas",responses:"Falhas nas respostas dos aplicativos",
  storage:"Histórico temporariamente indisponível"
 };
 const when=at=>new Date(at*1000).toLocaleString("pt-BR",{timeZone:"America/Sao_Paulo",day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"});
 let monitorRequest=0;
 function paint(info,details){
  const state=info.state,failed=state==="incident",ok=state==="ok";
  by("Open").classList.toggle("attention",failed||state==="recovering");
  by("Open").setAttribute("aria-label",failed?"Socorro, alerta ativo":"Socorro");
  if(!details)return;
  by("Auto").dataset.tone=failed?"bad":ok?"ok":"warn";
  by("Signal").textContent=({ok:"Verificações normais",checking:"Confirmando possível falha",incident:"Alerta ativo",recovering:"Confirmando recuperação",starting:"Iniciando monitor",stale:"Verificação atrasada"})[state]||"Monitor sem resposta";
  const reason=monitorLabels[info.reason];
  by("Measurement").textContent=[reason,info.checked_at?"Última leitura em "+when(info.checked_at)+" (Brasília)":"",info.state==="stale"?"Use Verificar agora.":"A cada 2 min"].filter(Boolean).join(" • ");
  const rows=by("Events");rows.replaceChildren();
  for(const item of Array.isArray(info.events)?info.events.slice(0,10):[]){
   const row=document.createElement("li"),label=document.createElement("strong");
   label.textContent=item.kind==="gap"?"Intervalo sem medições":item.kind==="recovery"?"Serviço recuperado":"Alerta confirmado";
   row.dataset.kind=item.kind;
   const period=item.kind==="gap"?when(item.start)+" a "+when(item.at):when(item.at);
   row.append(label,document.createTextNode([period,monitorLabels[item.reason]].filter(Boolean).join(" • ")));
   rows.append(row);
  }
  by("Empty").hidden=!!rows.childElementCount;
  by("Empty").textContent=Array.isArray(info.events)?"Nenhum incidente registrado.":"Histórico ainda indisponível.";
 }
 async function loadMonitor(){
  if(role!=="super_admin"||!token||document.hidden)return;
  const g=generation,seq=++monitorRequest,details=dialog.open;
  const active=()=>g===generation&&seq===monitorRequest&&role==="super_admin"&&token&&dialog.open===details;
  const controller=new AbortController(),tm=setTimeout(()=>controller.abort(),8000);
  try{
   const response=await fetch(details?"/api/founder/rescue/history":"/health/monitor",{
    signal:controller.signal,credentials:"omit",cache:"no-store",redirect:"error",headers:details?{Authorization:"Bearer "+token}:{}});
   if(!response.ok)throw Error();
   const info=await response.json();
   if(active())paint(info,details);
  }catch{if(active())paint({state:"unavailable"},details);}
  finally{clearTimeout(tm);}
 }
 window.iveMonitor=loadMonitor;
 setInterval(loadMonitor,120000);
 document.addEventListener("visibilitychange",()=>{if(!document.hidden)loadMonitor();});
 function valid(n){return n===epoch&&dialog.open&&role==="super_admin"&&token&&generation===owner;}
 function set(part,tone,message){
  const target=by(part);
  target.parentElement.dataset.tone=tone;
  target.textContent=message;
 }
 function delay(seconds){cooldown=Math.max(cooldown,Date.now()+seconds*1000);}
 function controls(){
  const remaining=Math.ceil((cooldown-Date.now())/1000);
  by("Wake").disabled=by("Check").disabled=busy||remaining>0;
  by("Check").textContent=busy?"Verificando…":remaining>0?"Aguarde "+remaining+" s":summary?"Verificar recuperação":"Verificar agora";
  if(!busy&&remaining<=0)clearInterval(clock);
 }
 function cancel(){
  epoch++;busy=false;clearInterval(clock);clearTimeout(timer);
  inFlight?.abort();resume?.();resume=null;
 }
 function clear(){
  summary="";by("Copy").disabled=true;by("Copy").textContent="Copiar resumo";
  by("Summary").hidden=true;by("Summary").textContent="";by("Time").textContent="";
  for(const part of parts)set(part,"","Aguardando verificação");
 }
 window.iveCloseRescue=()=>{monitorRequest++;paint({},true);by("History").open=false;cancel();if(dialog.open)dialog.close();clear();};
 by("Open").onclick=()=>{
  if(role!=="super_admin"||!token||dialog.open)return;
  if(owner!==generation){
   clear();owner=generation;cooldown=0;
   by("Next").textContent="Verifique o painel e os serviços dos quatro apps.";
  }
  dialog.showModal();dialog.scrollTop=0;void loadMonitor();
  controls();if(cooldown>Date.now())clock=setInterval(controls,500);
 };
 by("Close").onclick=()=>dialog.close();
 dialog.addEventListener("close",()=>{if(!dialog.open)cancel();});
 function wait(ms){return new Promise(resolve=>{resume=resolve;timer=setTimeout(resolve,ms);});}
 async function read(path,ms){
  const controller=new AbortController();inFlight=controller;
  const timeout=setTimeout(()=>controller.abort(),ms);
  try{
   const response=await fetch(path,{method:"GET",cache:"no-store",redirect:"error",credentials:"omit",
    signal:controller.signal,headers:path==="/health"?{}:{Authorization:"Bearer "+token}});
   const header=response.headers.get("Retry-After");
   const seconds=header&&/^\d+$/.test(header)?Number(header):Math.ceil((Date.parse(header)-Date.now())/1000);
   if(!response.ok)throw {code:response.status,wait:seconds>0?seconds:0};
   return await response.json();
  }finally{clearTimeout(timeout);if(inFlight===controller)inFlight=null;}
 }
 function licenses(data){
  const {license,admission,last_read:last,retry_seconds:retry}=data;
  if(retry>0)delay(retry);
  if(admission==="paused"){
   set("License","bad","Consultas pausadas pelo controle do servidor.");
   return "O servidor está online. Confira o bloqueio técnico antes de tentar outra ativação.";
  }
  if(admission==="limited"){
   set("License","warn","Limite de consultas deste minuto atingido (HTTP 429).");
   return "Aguarde a contagem. Depois, toque em Verificar recuperação.";
  }
  if(admission!=="available"||license==="unavailable"||license==="unverified"){
   set("License","bad",admission!=="available"?"Não foi possível verificar o limite técnico.":"A leitura da base comercial não foi confirmada.");
   return "Servidor online, mas as licenças precisam de atenção. Tente verificar de novo antes de ativar ou cobrar.";
  }
  if(last?.code===429){
   if(last.retry_seconds>0)delay(last.retry_seconds);
   set("License","warn","Um app recebeu HTTP 429. O limite geral está disponível agora.");
   return "Respeite a espera. Consulte a ativação uma vez em um aparelho já ativo e verifique de novo.";
  }
  if(last?.code>=500){
   set("License","bad","A última consulta observada nos apps falhou (HTTP "+last.code+").");
   return "Confira a ativação em um aparelho já ativo. A recuperação ainda não foi confirmada.";
  }
  if(license!=="active_sample"){
   set("License","warn","Sem licença ativa confirmada na amostra. Confira Clientes e MACs.");
   return "Consulte a ativação em um aparelho já licenciado. Não faça outra compra.";
  }
  if(last?.code===200){
   set("License","ok","Licença ativa conferida. Uma consulta de app respondeu HTTP 200 há "+last.seconds_ago+" s.");
   return "";
  }
  set("License","warn","Licença ativa conferida na base. Ainda não vimos uma consulta recente de app neste servidor.");
  return "Em um app já ativo, toque em Consultar ativação. Depois, verifique a recuperação aqui.";
 }
 function finish(wake){
  by("Time").textContent="Última verificação em "+new Date().toLocaleString("pt-BR");
  const labels=["Conexão","Servidor","Licenças","Canais"];
  summary=["IVEPLAY • "+(wake?"Acordar servidor":"Verificação manual"),by("Time").textContent,
    ...parts.map((part,i)=>labels[i]+" • "+by(part).textContent),by("Next").textContent].join("\n");
  by("Copy").disabled=false;
 }
 async function run(wake){
  if(!valid(epoch)||busy||Date.now()<cooldown)return;
  const n=++epoch;
  busy=true;delay(5);clear();controls();clearInterval(clock);clock=setInterval(controls,500);
  let part="Host",next="";
  try{
   if(navigator.onLine===false){
    set("Net","bad","O aparelho está sem conexão.");
    by("Next").textContent="Confira o Wi-Fi ou os dados móveis e tente de novo.";return;
   }
   set("Net","","Conferindo a conexão…");
   const attempts=wake?3:1;
   let health;
   for(let i=1;i<=attempts;i++){
    by("Next").textContent=wake?"Acordando servidor… tentativa "+i+" de 3.":"Verificando servidor…";
    try{
     health=await read("/health",wake?10500:7000);
     if(!valid(n))return;
     if(health?.ok!==true||health.mode!=="panel-production")throw {code:502};
     break;
    }catch(error){
     if(!valid(n))return;
     if(i===attempts||error.code===429||error.wait||error.code<500)throw error;
     await wait(i*2500);if(!valid(n))return;
    }
   }
   set("Net","ok","Comunicação com o painel confirmada.");
   set("Host","ok","Servidor online.");
   part="License";by("Next").textContent="Verificando as licenças…";
   if(!health.catalog||!health.checkout){
    set(part,"bad","O serviço de licenças não está pronto.");
    next="O servidor respondeu parcialmente. Verifique a recuperação em instantes.";
   }else{
    try{
     const data=await read("/api/founder/rescue",15000);if(!valid(n))return;
     next=licenses(data);
    }catch(error){
     if(!valid(n))return;
     if([401,403,429].includes(error.code)||error.wait)throw error;
     set(part,"bad","Consulta indisponível. A validade não foi confirmada.");
     next="As licenças precisam de atenção. Não reinstale nem faça uma nova cobrança.";
    }
   }
   part="Channels";by("Next").textContent="Conferindo o acesso ao Sigma…";
   const sigma=await read("/api/founder/sigma/balance",11000);if(!valid(n))return;
   if(sigma?.status==="connected")set(part,"ok","Sigma conectado. A reprodução dos canais deve ser conferida no app.");
   else{
    const limited=sigma?.status==="limit";
    if(limited)delay(60);
    set(part,"warn",limited?"Limite do Sigma. Aguarde um minuto.":"A conexão com o Sigma não foi confirmada.");
    next=next||"Verifique o serviço de listas em Streaming antes de emitir outra lista.";
   }
   by("Next").textContent=next||"O servidor, a consulta de licença e o Sigma responderam. Confirme no aparelho afetado.";
  }catch(error){
   if(!valid(n))return;
   const code=error.code;
   if(part==="Host")set("Net",code?"ok":"warn",code?"Houve resposta da rede.":"Sem resposta. Confira a rede deste aparelho.");
   if(error.wait>0)delay(error.wait);
   if(code===429){
    delay(error.wait||60);set(part,"warn","Limite temporário (HTTP 429).");
    next="Aguarde a contagem antes de tentar novamente.";
   }else if(code===401||code===403){
    set(part,"warn","Acesso não confirmado.");
    next="Entre de novo com a conta Chef Fundador para conferir os serviços.";
   }else{
    set(part,"bad",code?"Serviço indisponível (HTTP "+code+").":"Sem resposta no prazo.");
    next=next||(part==="Host"?(wake?"Confira sua rede e a página de incidentes do Render.":"Tente Acordar servidor e aguarde a resposta."):"Confira o serviço de listas em Streaming.");
   }
   by("Next").textContent=next;
  }finally{
   if(valid(n)){busy=false;delay(5);finish(wake);controls();}
  }
 }
 by("Wake").onclick=()=>run(true);by("Check").onclick=()=>run(false);
 by("Copy").onclick=async()=>{
  const n=epoch, report=summary;
  if(!report||!valid(n))return;
  try{await navigator.clipboard.writeText(report);if(valid(n))by("Copy").textContent="Resumo copiado";}
  catch{if(valid(n)){by("Summary").textContent=report;by("Summary").hidden=false;by("Summary").scrollIntoView({block:"nearest"});}}
 };
})();
