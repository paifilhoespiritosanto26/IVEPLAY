"use strict";
window.iveGallery=function(items,name="Aplicativo"){
 if(!Array.isArray(items)||!items.length)return document.createDocumentFragment();
 const node=(tag,cls,label)=>{
  const el=document.createElement(tag);el.className=cls;
  if(tag==="button")el.type="button";
  if(tag==="img"){el.referrerPolicy="no-referrer";el.alt="";el.loading="lazy";}
  if(label)el.textContent=label;
  return el;
 };
 const wrap=node("div","ive-gallery"),preview=node("button","screen-view"),hero=node("img",""),choices=node("div","screen-choices");
 const dialog=node("dialog","screen-dialog"),full=node("img",""),bar=node("div","screen-controls");
 const caption=node("span",""),close=node("button","","Fechar ×"),prev=node("button","","‹"),next=node("button","","›");
 prev.setAttribute("aria-label","Anterior");next.setAttribute("aria-label","Próxima");
 caption.setAttribute("aria-live","polite");dialog.setAttribute("aria-label",name);
 bar.append(prev,caption,next,close);dialog.append(full,bar);
 let current=0;
 function select(index){
  current=(index+items.length)%items.length;
  const {label,url}=items[current];
  hero.src=url;hero.alt=name+" · "+label;
  preview.setAttribute("aria-label","Ampliar "+hero.alt);
  caption.textContent=label+" · "+(current+1)+"/"+items.length;
  if(dialog.open){full.src=url;full.alt=hero.alt;full.classList.remove("zoom");}
  Array.from(choices.children).forEach((btn,i)=>btn.setAttribute("aria-pressed",String(i===current)));
 }
 items.forEach(({url,label},i)=>{
  const btn=node("button","screen-option"),thumb=node("img","");
  thumb.src=url;btn.append(thumb,node("span","",label));btn.onclick=()=>select(i);choices.append(btn);
 });
 let start;
 for(const el of [preview,full]){
  el.addEventListener("touchstart",e=>{start=e.touches.length===1&&!full.classList.contains("zoom")?e.touches[0]:null;},{passive:true});
  el.addEventListener("touchend",e=>{
   if(!start)return;
   const end=e.changedTouches[0],dx=end.clientX-start.clientX;
   if(Math.abs(dx)>45&&Math.abs(dx)>Math.abs(end.clientY-start.clientY))select(current+(dx<0?1:-1));
   start=null;
  });
 }
 prev.onclick=()=>select(current-1);next.onclick=()=>select(current+1);
 dialog.onkeydown=e=>{if(e.key==="ArrowLeft")prev.click();if(e.key==="ArrowRight")next.click();};
 close.onclick=()=>dialog.close();
 full.onclick=()=>full.classList.toggle("zoom");
 dialog.onclose=()=>{dialog.remove();full.classList.remove("zoom");preview.focus({preventScroll:true});};
 preview.onclick=()=>{document.body.append(dialog);dialog.showModal();select(current);close.focus();};
 preview.append(hero,node("span","","⤢ Ampliar"));
 wrap.append(preview,choices,node("small","","Telas de exemplo. O conteúdo depende da sua lista autorizada."));
 select(0);return wrap;
};
