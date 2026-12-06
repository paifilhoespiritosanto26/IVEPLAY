"use strict";
(() => {
 const form = document.getElementById("driveLogin");
 const status = document.getElementById("driveStatus");
 let busy = false;
 async function post(path, data, token) {
  const response = await fetch(path, {method:"POST",cache:"no-store",headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:JSON.stringify(data)});
  if (!response.ok) throw Error("Operation failed");
  return response.json();
 }
 form.addEventListener("submit", async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  const button = form.querySelector("button");
  button.disabled = true;
  const popup = window.open("about:blank","_blank","popup,width=560,height=720");
  if (!popup) { status.textContent="Permita pop-ups e tente novamente."; busy=false;button.disabled=false;return; }
  let token="", expectedState="", timer, completing=false;
  function cleanup() {
   window.removeEventListener("message",receive);clearInterval(timer);
   try { popup.close(); } catch (_) {}
   const oldToken=token;token="";busy=false;button.disabled=false;
   if(oldToken) post("/api/logout",{},oldToken).catch(()=>{});
  }
  async function receive(event) {
   if(event.origin!==location.origin || event.source!==popup || event.data?.type!=="iveplay-drive-oauth" || completing) return;
   const {code,state}=event.data;
   if(!expectedState || state!==expectedState || typeof code!=="string" || !code || code.length>4096) return;
   completing=true;
   try { await post("/api/founder/drive/complete",{code,state},token);status.textContent="Autorização registrada. Backups ainda não iniciados."; }
   catch (_) {status.textContent="Não foi possível concluir a autorização.";}
   finally {cleanup();}
  }
  try {
   const credentials=Object.fromEntries(new FormData(form));
   form.reset();
   const login=await post("/api/login",{...credentials,remember:false});
   token=login.token;
   if(login.role!=="super_admin") throw Error("Forbidden");
   const result=await post("/api/founder/drive/start",{},token);
   const url=new URL(result.url);
   if(url.origin!=="https://accounts.google.com" || url.pathname!=="/o/oauth2/v2/auth") throw Error("Invalid URL");
   expectedState=url.searchParams.get("state");
   if(!/^[A-Za-z0-9_-]{43}$/.test(expectedState||"")) throw Error("Invalid state");
   window.addEventListener("message",receive);
   const deadline=Date.now()+300000;
   timer=setInterval(()=>{if(!completing&&(popup.closed||Date.now()>=deadline)){status.textContent="Autorização cancelada ou expirada.";cleanup();}},500);
   popup.location.replace(url.href);
   status.textContent="Autorize o acesso na janela do Google.";
  } catch (_) {form.reset();status.textContent="Acesso negado ou conexão indisponível.";cleanup();}
 });
})();
