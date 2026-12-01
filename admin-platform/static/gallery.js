"use strict";
window.iveGallery=function(id){
 if(!["original","premium","pro","ultra_hd"].includes(id))return document.createDocumentFragment();
 const wrap=document.createElement("div");wrap.className="ive-gallery";
 const title=document.createElement("strong");title.textContent="Conheça o aplicativo";wrap.append(title);
 const rail=document.createElement("div");rail.className="ive-gallery-rail";rail.tabIndex=0;rail.setAttribute("aria-label","Galeria de imagens, deslize para os lados");
 for(const [file,label] of [["inicio","Tela inicial"],["ao-vivo","TV ao vivo"],["filmes","Filmes"],["series","Séries"]]){
 const btn=document.createElement("button");btn.type="button";btn.className="ive-gallery-tile";btn.setAttribute("aria-label","Ampliar "+label);
 const img=document.createElement("img");img.src="/static/screenshots/"+id+"/"+file+".png";img.alt=label;img.loading="lazy";img.decoding="async";img.onerror=()=>btn.remove();
 const cap=document.createElement("span");cap.textContent=label;btn.append(img,cap);rail.append(btn);
 btn.onclick=()=>{const d=document.createElement("dialog");d.className="ive-gallery-modal";const close=document.createElement("button");close.type="button";close.textContent="Fechar ×";close.onclick=()=>d.close();const full=document.createElement("img");full.src=img.src;full.alt=label;d.append(close,full);document.body.append(d);d.addEventListener("close",()=>{d.remove();btn.focus();},{once:true});d.showModal();};
 }
 wrap.append(rail);const note=document.createElement("small");note.textContent="Imagens ilustrativas. O conteúdo depende da lista autorizada do usuário.";wrap.append(note);return wrap;
};
