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
    status.textContent="Aguardando confirmação simulada.";
    let stopped=false, timer, failures=0, attempts=0, receiptShown=false, pageClosed=false;
    const retryPayment=document.createElement("button");
    retryPayment.type="button";
    retryPayment.textContent="Consultar pagamento novamente";
    retryPayment.hidden=true;
    document.getElementById("chargePreview").append(retryPayment);
    const stop=()=>{stopped=true;clearTimeout(timer);};
    window.addEventListener("pagehide",()=>{pageClosed=true;stop();},{once:true});
    const retry=document.getElementById("retryReceipt");
    const receiptStatus=document.getElementById("receiptStatus");
    const showReceipt=async()=>{
     retry.disabled=true;
     try{
      const res=await fetch("/api/panel-sale/receipt",{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(request),signal:AbortSignal.timeout(10000)});
      if(!res.ok)throw Error();
      const r=await res.json();
      if(r.payment_enabled!==false||r.order_id!==order.order_id||r.amount_cents!==charge.amount_cents||r.currency!=="BRL"||r.role!==o.role||r.mode!==o.mode||r.days!==o.days||!["pending_email_simulation","active_simulation"].includes(r.status)||!/^[a-f0-9]{64}$/.test(r.receipt_id)||!Number.isSafeInteger(r.paid_at)||r.paid_at<=0)throw Error();
      const text=["IVEPLAY — COMPROVANTE DE DEMONSTRAÇÃO","Sem valor bancário ou fiscal. Nenhum pagamento real.","Painel: "+names[r.role],"Plano: "+(r.mode==="monthly"?r.days+" dias":"Créditos"),"Valor simulado: "+(r.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"}),"Data: "+new Date(r.paid_at*1000).toLocaleString("pt-BR"),"Referência: "+r.receipt_id,"Cadastro de teste: "+(r.status==="active_simulation"?"e-mail verificado.":"verificação de e-mail pendente.")].join("\n");
      document.getElementById("receiptText").textContent=text;
      document.getElementById("receiptSection").hidden=false;
      retry.hidden=true;
      const copy=async()=>{try{await navigator.clipboard.writeText(text);receiptStatus.textContent="Comprovante copiado.";}catch(e){receiptStatus.textContent="Selecione o texto do comprovante para copiar."; }};
      document.getElementById("copyReceipt").onclick=copy;
      document.getElementById("shareReceipt").onclick=async()=>{if(!navigator.share)return copy();try{await navigator.share({title:"IVEPLAY — Demonstração",text});}catch(e){if(e.name!=="AbortError")receiptStatus.textContent="Compartilhamento indisponível. Use a opção copiar.";}};
      document.getElementById("printReceipt").onclick=()=>window.print();
     }catch(e){retry.hidden=false;status.textContent="Cadastro simulado confirmado. Comprovante temporariamente indisponível.";}
     finally{retry.disabled=false;}
    };
    retry.onclick=showReceipt;
    const poll=async()=>{
     if(stopped)return;
     if(++attempts>180||Date.now()>charge.expires_at*1000+60000){
      status.textContent="Acompanhamento encerrado. Nenhum pagamento real foi realizado.";stop();return;
     }
     try{
      const response=await fetch("/api/panel-sale/charge-status",{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(request),signal:AbortSignal.timeout(10000)});
      if(!response.ok)throw Error("Consulta indisponível");
      const state=await response.json();
      if(stopped)return;
      if(state.payment_enabled!==false||state.order_id!==order.order_id||state.charge_id!==charge.charge_id||state.amount_cents!==charge.amount_cents||state.currency!=="BRL")throw Error("Resposta divergente");
      const labels={unpaid_simulation:"Aguardando pagamento simulado.",paid_simulation:"Pagamento simulado confirmado. Preparando cadastro.",pending_email_simulation:"Cadastro de teste criado. Verificação de e-mail pendente.",expired_simulation:"Cobrança de demonstração vencida.",active_simulation:"Painel de teste liberado.",access_unavailable_simulation:"Acesso ao painel de teste indisponível."};
      if(!Object.hasOwn(labels,state.status))throw Error("Estado desconhecido");
      document.getElementById("chargeState").textContent=labels[state.status];
      status.textContent=labels[state.status]+" Nenhum pagamento real.";
      failures=0;
      if(state.status==="pending_email_simulation"&&!receiptShown){receiptShown=true;await showReceipt();}
      if(state.status==="active_simulation"){const access=document.getElementById("panelAccess");const login="/admin?panel="+encodeURIComponent(o.role);access.querySelector("a").href=login;access.hidden=false;stop();if(!receiptShown)await showReceipt();location.assign(login);return;}
      if(state.status==="access_unavailable_simulation"){stop();return;}
      if(state.status==="expired_simulation"){stop();return;}
     }catch(e){
      if(stopped)return;
      failures++;
      status.textContent="Consulta temporariamente indisponível. Nenhum pagamento real.";
      if(failures>=3){stop();retryPayment.hidden=false;status.textContent="Conexão interrompida. Consulte novamente o mesmo pedido de teste.";return;}
     }
     if(!stopped)timer=setTimeout(poll,10000);
    };
    retryPayment.onclick=()=>{
     if(pageClosed||!stopped||Date.now()>charge.expires_at*1000+60000||attempts>=180){
      retryPayment.hidden=true;
      status.textContent="Acompanhamento encerrado. Nenhum pagamento real foi realizado.";
      return;
     }
     retryPayment.hidden=true;stopped=false;failures=0;poll();
    };
    timer=setTimeout(poll,10000);
   }catch(e){status.textContent="Não foi possível concluir a demonstração. Recarregue a página para iniciar outro teste.";}
  });
 }catch(e){title.textContent="Oferta indisponível";status.textContent="Solicite um novo link ao vendedor.";}
})();
