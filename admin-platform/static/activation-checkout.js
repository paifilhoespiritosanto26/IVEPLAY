"use strict";
(()=>{
 const byId=id=>document.getElementById(id);
 const status=byId("status"), plans=byId("plans"), button=byId("choosePlan");
 const ticket=location.hash.slice(1);
 history.replaceState(null,"",location.pathname);
 if(!/^[A-Za-z0-9_-]{43}$/.test(ticket)){
  status.textContent="Abra a opção de ativação no aplicativo para identificar sua licença.";
  return;
 }
 const catalog={3:{days:90,cents:500,label:"3 meses (90 dias)"},6:{days:180,cents:1000,label:"6 meses (180 dias)"},12:{days:365,cents:2000,label:"1 ano (365 dias)"}};
 plans.hidden=false;
 button.addEventListener("click",async()=>{
  if(button.disabled)return;
  const months=Number(document.querySelector('input[name="plan"]:checked')?.value);
  if(!Object.hasOwn(catalog,months))return;
  const plan=catalog[months];
  button.disabled=true;status.textContent="Preparando seu pedido...";
  try{
   const response=await fetch("/api/activation-checkout/quote",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticket,plan_months:months})});
   if(!response.ok)throw Error();
   const q=await response.json();
   const names={original:"IVEPLAY ORIGINAL",pro:"IVEPLAY PRO",premium:"IVEPLAY PREMIUM",ultra_hd:"IVEPLAY ULTRA HD"};
   if(!Object.hasOwn(names,q.app)||!/^02(?::[0-9A-Fa-f]{2}){5}$/.test(q.mac)||q.plan_months!==months||q.duration_days!==plan.days||q.amount_cents!==plan.cents||q.currency!=="BRL"||!["activation","renewal"].includes(q.operation)||q.payment_available!==false||!/^[a-f0-9]{64}$/.test(q.order_id)||q.order_status!=="staged"||!Number.isSafeInteger(q.order_expires_at)||q.order_expires_at<=0)throw Error();
   byId("app").textContent=names[q.app];
   byId("mac").textContent=q.mac;
   byId("operation").textContent=q.operation==="renewal"?"Renovação":"Ativação";
   byId("duration").textContent=plan.label;
   byId("price").textContent=(q.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
   byId("orderRef").textContent=q.order_id.slice(0,16).toUpperCase();
   plans.hidden=true;byId("checkout").hidden=false;
   status.textContent="Pedido preparado. Pagamento ainda indisponível.";
  }catch(_){
   plans.hidden=true;status.textContent="Não foi possível preparar o pedido. Abra novamente a ativação no aplicativo. Nenhum pagamento foi realizado.";
  }
 });
})();
