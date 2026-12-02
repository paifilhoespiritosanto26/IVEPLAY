"use strict";
(async()=>{
 const id=location.pathname.split("/").pop(), title=document.getElementById("offerTitle"), status=document.getElementById("status");
 const names={chef_master:"CHEF ULTRA MASTER",ultra_master:"ULTRA MASTER",master_revenda:"MASTER REVENDAS"};
 try{
  if(!/^[A-Za-z0-9_-]{32}$/.test(id))throw Error();
  const response=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id),{cache:"no-store",credentials:"omit"});
  if(!response.ok)throw Error();
  const o=await response.json();
  if(o.offer_id!==id||o.environment!=="simulation"||o.payment_enabled!==false||!Object.hasOwn(names,o.role)||o.currency!=="BRL"||!Number.isSafeInteger(o.price_cents)||o.price_cents<1||o.price_cents>100000000||!["monthly","credits"].includes(o.mode))throw Error();
  title.textContent=names[o.role];
  document.getElementById("offerPlan").textContent=o.mode==="monthly"?"Plano mensal — "+o.days+" dias":"Plano por créditos";
  document.getElementById("offerPrice").textContent=(o.price_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
  document.getElementById("previewForm").hidden=false;
 }catch(e){title.textContent="Oferta indisponível";status.textContent="Solicite um novo link ao vendedor.";}
})();
