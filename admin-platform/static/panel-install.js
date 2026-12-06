"use strict";
(()=>{
 const variants={super_admin:["CHEF FUNDADOR","chef-fundador.png"],chef_master:["CHEF ULTRA MASTER","super-admin.png"],ultra_master:["ULTRA MASTER","ultra-master.png"],master_revenda:["MASTER REVENDAS","master-revenda.png"]};
 const requested=new URLSearchParams(location.search).get("panel");
 const key=Object.prototype.hasOwnProperty.call(variants,requested)?requested:"super_admin";
 const [name,logo]=variants[key];
 document.getElementById("panelManifest").href="/static/manifest-"+key+".webmanifest";
 document.title=name+" • IVEPLAY";
 for(const rel of ["icon","apple-touch-icon"]){const link=document.createElement("link");link.rel=rel;link.href="/static/icons/"+key+"-192.png";document.head.append(link);}
})();

if("serviceWorker" in navigator && window.isSecureContext){navigator.serviceWorker.register("/static/panel-worker.js",{scope:"/admin"}).catch(()=>{});}
let installPrompt=null;
window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();installPrompt=event;});
window.addEventListener("appinstalled",()=>{installPrompt=null;const status=document.getElementById("installStatus");if(status)status.textContent="Aplicativo instalado.";});
document.addEventListener("DOMContentLoaded",()=>{
 const button=document.getElementById("installPanel"),status=document.getElementById("installStatus");
 if(!button||!status)return;
 if(navigator.userAgent.includes("IVEPLAYFounderNative/")||matchMedia("(display-mode: standalone)").matches||navigator.standalone===true){button.hidden=true;return;}
 button.addEventListener("click",async()=>{
 if(!installPrompt){status.textContent="Abra o menu do navegador e escolha Instalar aplicativo ou Adicionar à tela inicial, se disponível.";return;}
 const prompt=installPrompt;installPrompt=null;
 try{await prompt.prompt();const result=await prompt.userChoice;status.textContent=result.outcome==="accepted"?"Solicitação de instalação aceita.":"Instalação cancelada.";}catch{status.textContent="Use o menu do navegador para instalar.";}
 });
});
