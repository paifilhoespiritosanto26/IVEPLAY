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
  const button=document.getElementById("simulatePurchase");
  button.hidden=false;
  button.addEventListener("click",async()=>{
   button.disabled=true;
   status.textContent="Preparando demonstração...";
   try{
    const random=crypto.randomUUID().replace(/-/g,"");
    const request={offer_id:id,request_id:random};
    const post=async(path,data)=>{
     const res=await fetch("/api/panel-sale/"+path,{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
     if(!res.ok)throw Error("Falha na simulação");
     const out=await res.json();
     if(out.payment_enabled!==false)throw Error("Modo não reconhecido");
     return out;
    };
    const order=await post("orders",request);
    if(order.offer_id!==id||order.price_cents!==o.price_cents||order.currency!=="BRL"||order.status!=="awaiting_payment_simulation")throw Error("Pedido divergente");
    const password=crypto.randomUUID()+crypto.randomUUID();
    const registration=await post("registrations",{...request,full_name:"Comprador de Teste",email:random+"@example.invalid",whatsapp:"00000000000",username:"demo_"+random,password,confirm_password:password});
    if(registration.order_id!==order.order_id||registration.account_created!==false||registration.status!=="registration_staged_simulation")throw Error("Cadastro divergente");
    const charge=await post("charges",request);
    if(charge.order_id!==order.order_id||charge.amount_cents!==o.price_cents||charge.currency!=="BRL"||charge.status!=="unpaid_simulation"||!/^[a-f0-9]{64}$/.test(charge.charge_id))throw Error("Cobrança divergente");
    document.getElementById("chargeAmount").textContent=(charge.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
    document.getElementById("chargeReference").textContent="Referência de teste: "+charge.charge_id.slice(0,16);
    document.getElementById("chargeExpiry").textContent="Validade: "+new Date(charge.expires_at*1000).toLocaleString("pt-BR");
    document.getElementById("chargePreview").hidden=false;
    status.textContent="Demonstração concluída. Nenhum painel ativo ou pagamento real.";
   }catch(e){status.textContent="Não foi possível concluir a demonstração. Recarregue a página para iniciar outro teste.";}
  });
 }catch(e){title.textContent="Oferta indisponível";status.textContent="Solicite um novo link ao vendedor.";}
})();
