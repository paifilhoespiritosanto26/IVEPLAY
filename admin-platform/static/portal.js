"use strict";
const box=document.getElementById("apps"),notice=document.getElementById("notice");
let busy=false,last="";
function el(tag,value,cls){const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;}
async function load(){
 if(busy)return;busy=true;
 try{
 const r=await fetch("/api/apps",{cache:"no-store"});if(!r.ok)throw Error("catalog");
 const apps=await r.json(), fingerprint=JSON.stringify(apps);
 if(fingerprint!==last){
 const fragment=document.createDocumentFragment();
 for(const a of apps){
 if(!a.published||!a.download_url||!a.download_url.startsWith("https://"))continue;
 const card=el("article",undefined,"app");
 card.append(el("h2",a.name),el("p",a.version?"Versão "+a.version:"Aplicativo oficial"),el("small","Código Downloader"),el("p",a.downloader_code||"Em preparação","code"));
 const link=el("a","Baixar APK","download");link.href=a.release_url===a.download_url+"?v="+a.version?a.release_url:a.download_url;link.rel="noopener noreferrer";card.append(link);
 if(a.downloader_code){const b=el("button","Copiar código");b.onclick=async()=>{try{await navigator.clipboard.writeText(a.downloader_code);notice.textContent="Código copiado.";}catch{notice.textContent="Copie o código exibido manualmente.";}};card.append(b);}
 card.append(window.iveGallery(a.gallery));fragment.append(card);
 }
 box.replaceChildren(fragment);last=fingerprint;
 }
 notice.textContent=box.children.length?"Escolha seu aplicativo.":"Os downloads oficiais ainda estão em preparação.";
 }catch{notice.textContent="Não foi possível atualizar o catálogo. Tente novamente.";}finally{busy=false;}
}
load();setInterval(()=>{if(!document.hidden)load();},15000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)load();});
