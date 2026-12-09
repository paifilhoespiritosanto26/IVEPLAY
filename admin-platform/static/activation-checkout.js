"use strict";
(async()=>{
 const byId=id=>document.getElementById(id);
 const status=byId("status");
 const ticket=location.hash.slice(1);
 history.replaceState(null,"",location.pathname);
 if(!/^[A-Za-z0-9_-]{43}$/.test(ticket)){
  status.textContent="Abra a opção de ativação no aplicativo para identificar sua licença.";
  return;
 }
 try{
  const response=await fetch("/api/activation-checkout/quote",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticket})});
  if(!response.ok)throw Error();
  const q=await response.json();
  const names={original:"IVEPLAY ORIGINAL",pro:"IVEPLAY PRO",premium:"IVEPLAY PREMIUM",ultra_hd:"IVEPLAY ULTRA HD"};
  if(!Object.hasOwn(names,q.app)||!/^02(?::[0-9A-Fa-f]{2}){5}$/.test(q.mac)||q.duration_days!==365||!Number.isSafeInteger(q.amount_cents)||q.amount_cents<1||q.amount_cents>10000000||q.currency!=="BRL"||!["activation","renewal"].includes(q.operation)||q.payment_available!==false)throw Error();
  byId("app").textContent=names[q.app];
  byId("mac").textContent=q.mac;
  byId("operation").textContent=q.operation==="renewal"?"Renovação anual":"Ativação anual";
  byId("price").textContent=(q.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
  if(!/^[a-f0-9]{64}$/.test(q.order_id)||q.order_status!=="staged"||!Number.isSafeInteger(q.order_expires_at)||q.order_expires_at<=0)throw Error();
  byId("orderRef").textContent=q.order_id.slice(0,16).toUpperCase();
  byId("checkout").hidden=false;
  status.textContent="Pedido preparado. Pagamento ainda indisponível.";
 }catch(_){
  status.textContent="Não foi possível identificar a licença. Abra novamente a ativação no aplicativo. Nenhum pagamento foi realizado.";
 }
})();
