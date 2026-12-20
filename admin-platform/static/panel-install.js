"use strict";
(()=>{
 const variants={super_admin:["CHEF FUNDADOR","chef-fundador.png"],chef_master:["CHEF ULTRA MASTER","super-admin.png"],ultra_master:["ULTRA MASTER","ultra-master.png"],master_revenda:["MASTER REVENDAS","master-revenda.png"]};
 const requested=new URLSearchParams(location.search).get("panel");
 const key=Object.prototype.hasOwnProperty.call(variants,requested)?requested:"super_admin";
 const [name,logo]=variants[key];
 // The first paint must not expose the completed crest behind the movie.
 if(key==="super_admin" && !navigator.userAgent.includes("IVEPLAYFounderNative/") &&
    !matchMedia("(prefers-reduced-motion: reduce)").matches){
   let seen=false;
   try{seen=sessionStorage.getItem("iveplay_panel_intro_shown")==="1";}catch{}
   if(!seen){
     document.documentElement.classList.add("founder-opening");
     window.founderOpeningGuard=setTimeout(()=>{
       document.documentElement.classList.remove("founder-opening");
       window.founderOpeningExpired=true;
     },8000);
   }
 }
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
 const alreadyInstalled=()=>navigator.userAgent.includes("IVEPLAYFounderNative/")||matchMedia("(display-mode: standalone)").matches||navigator.standalone===true;
 button.hidden=false;
 button.textContent="↓ Baixar aplicativo";
 if(alreadyInstalled())status.textContent="Painel aberto em modo aplicativo.";

 button.addEventListener("click",async()=>{
 if(alreadyInstalled()){status.textContent="Este painel já está aberto como aplicativo. Para instalar em outro aparelho, abra o link no navegador desse aparelho.";return;}
 if(!installPrompt){status.textContent="Abra o link no Chrome e escolha Instalar aplicativo ou Adicionar à tela inicial no menu do navegador, se disponível.";return;}
 const prompt=installPrompt;installPrompt=null;
 try{await prompt.prompt();const result=await prompt.userChoice;status.textContent=result.outcome==="accepted"?"Solicitação de instalação aceita.":"Instalação cancelada.";}catch{status.textContent="Use o menu do navegador para instalar.";}
 });
});
