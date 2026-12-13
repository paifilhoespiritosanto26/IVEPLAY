"use strict";
(()=>{
 const byId=id=>document.getElementById(id);
 const failureDetail=(stage,error)=>" (Etapa: "+stage+(Number.isInteger(error?.httpStatus)?" | HTTP "+error.httpStatus:"")+")";
 const requireOk=(response)=>{if(!response.ok){const error=new Error("Request refused");error.httpStatus=response.status;throw error;}};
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
   requireOk(response);
   const q=await response.json();
   const names={original:"IVEPLAY ORIGINAL",pro:"IVEPLAY PRO",premium:"IVEPLAY PREMIUM",ultra_hd:"IVEPLAY ULTRA HD"};
   if(!Object.hasOwn(names,q.app)||!/^02(?::[0-9A-Fa-f]{2}){5}$/.test(q.mac)||q.plan_months!==months||q.duration_days!==plan.days||q.amount_cents!==plan.cents||q.currency!=="BRL"||!["activation","renewal"].includes(q.operation)||q.payment_available!==false||!/^[a-f0-9]{64}$/.test(q.order_id)||!["staged","sandbox_charge_bound"].includes(q.order_status)||!Number.isSafeInteger(q.order_expires_at)||q.order_expires_at<=0)throw Error();
   byId("app").textContent=names[q.app];
   byId("mac").textContent=q.mac;
   byId("operation").textContent=q.operation==="renewal"?"Renovação":"Ativação";
   byId("duration").textContent=plan.label;
   byId("price").textContent=(q.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
   byId("orderRef").textContent=q.order_id.slice(0,16).toUpperCase();
   plans.hidden=true;byId("checkout").hidden=false;
   status.textContent="Pedido preparado. Pagamento ainda indisponível.";
   if(q.checkout_token!==undefined){
    if(!/^[A-Za-z0-9_-]{43}$/.test(q.checkout_token)||!Number.isSafeInteger(q.checkout_token_expires_at)||q.checkout_token_expires_at*1000<=Date.now()||q.checkout_token_expires_at>q.order_expires_at)throw Error();
    const section=byId("price").closest("section"), disabled=section.querySelector("button");
    const notice=document.createElement("p");notice.textContent="PIX de demonstração — Sandbox. Não pague com dinheiro real.";
    const qr=document.createElement("img");qr.hidden=true;qr.alt="QR Code PIX de teste";qr.width=220;qr.height=220;
    const payload=document.createElement("textarea");payload.hidden=true;payload.readOnly=true;payload.rows=4;payload.setAttribute("aria-label","Código PIX de teste");
    const copy=document.createElement("button");copy.type="button";copy.hidden=true;copy.textContent="Copiar código PIX de teste";
    const check=document.createElement("button");check.type="button";check.hidden=true;check.textContent="Consultar pagamento de teste";
    const readQr=document.createElement("button");readQr.type="button";readQr.hidden=true;readQr.textContent="Consultar QR Code do mesmo pedido";
    section.append(notice,qr,payload,copy,readQr,check);
    const explanation=disabled.previousElementSibling;
    if(explanation&&explanation.tagName==="P")explanation.textContent="Cobrança de homologação: gere o QR Code e o PIX copia-e-cola para este pedido. Nenhuma licença real será liberada.";
    const resumed=q.order_status==="sandbox_charge_bound";
    disabled.textContent=resumed?"PIX anterior vinculado":"Gerar PIX de teste";disabled.disabled=resumed;
    status.textContent=resumed?"Pedido anterior recuperado. Consulte o pagamento existente.":"Pedido de teste preparado. Nenhum pagamento real.";
    if(resumed){readQr.hidden=false;check.hidden=false;
      if(explanation&&explanation.tagName==="P")explanation.textContent="Retomada do mesmo pedido Sandbox. Não será criada outra cobrança.";}

    const post=async(action)=>{
     if(Date.now()>=q.checkout_token_expires_at*1000)throw Error();
     const r=await fetch("/api/activation-checkout/sandbox-"+action,{method:"POST",credentials:"omit",cache:"no-store",
      headers:{"Content-Type":"application/json","Authorization":"Bearer "+q.checkout_token},
      body:JSON.stringify({order_id:q.order_id})});
     requireOk(r);
     const out=await r.json();
     if(out.environment!=="sandbox"||out.order_id!==q.order_id||out.amount_cents!==plan.cents||out.access_granted!==false)throw Error();
     return out;
    };
    const showQr=async()=>{
     readQr.disabled=true;
     try{
      const out=await post("qr");
      if(out.wallet_credited!==false||typeof out.encodedImage!=="string"||out.encodedImage.length>500000||!/^iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(out.encodedImage)||typeof out.payload!=="string"||!out.payload.length||out.payload.length>2048)throw Error();
      qr.src="data:image/png;base64,"+out.encodedImage;qr.hidden=false;
      payload.value=out.payload;payload.hidden=false;copy.hidden=false;
      status.textContent="QR PIX de teste disponível. Não utilize dinheiro real.";
     }catch(error){status.textContent="QR de teste indisponível. Consulte o mesmo pedido novamente."+failureDetail("qr",error);}
     finally{readQr.disabled=false;}
    };
    readQr.onclick=showQr;
    copy.onclick=async()=>{try{await navigator.clipboard.writeText(payload.value);status.textContent="Código de teste copiado.";}catch(_){payload.focus();payload.select();status.textContent="Selecione e copie o código de teste.";}};
    disabled.onclick=async()=>{
     if(disabled.disabled)return;
     if(!confirm("Gerar somente uma cobrança Sandbox, sem dinheiro real?"))return;
     disabled.disabled=true;readQr.hidden=false;check.hidden=false;
     try{await post("charge");await showQr();}
     catch(error){status.textContent="Cobrança não confirmada. Consulte o mesmo pedido; não gere outra cobrança."+failureDetail("charge",error);}
    };
    let paymentReceived=false, completed=false;
    const finish=async()=>{
     const out=await post("complete");
     if(q.sandbox_evidence_only===true){
      if(out.status!=="verified_sandbox_evidence"||out.wallet_credited!==false||out.real_funds_moved!==false||out.simulated_wallet_completed!==false||out.gross_cents!==plan.cents||!Number.isSafeInteger(out.net_cents)||out.net_cents<0||out.net_cents>plan.cents||out.provider_fee_cents!==plan.cents-out.net_cents)throw Error();
      completed=true;check.hidden=true;
      status.textContent="PIX Sandbox confirmado e comprovante registrado. Nenhuma licença ou saldo foi liberado.";
      return;
     }
     if(out.status!=="completed_simulation"||out.wallet_credited!==false||out.real_funds_moved!==false||out.simulated_wallet_completed!==true||!Number.isSafeInteger(out.net_cents)||out.net_cents<0||out.net_cents>plan.cents)throw Error();
     completed=true;check.hidden=true;
     status.textContent="Ativação de teste concluída. Licença e carteira simuladas atualizadas. Nenhuma licença real ou saldo real liberado.";
    };
    check.onclick=async()=>{
     if(check.disabled||completed)return;
     check.disabled=true;
     try{
      if(!paymentReceived){
       const out=await post("status");
       if(out.wallet_credited!==false||!["pending_sandbox","received_sandbox"].includes(out.status))throw Error();
       if(out.status==="pending_sandbox"){status.textContent="Aguardando pagamento de teste.";return;}
       paymentReceived=true;
       qr.hidden=true;qr.removeAttribute("src");payload.value="";payload.hidden=true;copy.hidden=true;readQr.hidden=true;
       check.textContent=q.sandbox_evidence_only===true?"Registrar comprovante de teste":"Concluir ativação de teste";
      }
      status.textContent=q.sandbox_evidence_only===true?"PIX de teste confirmado. Registrando comprovante...":"PIX de teste confirmado. Concluindo ativação simulada...";
      await finish();
     }catch(error){
      const stage=paymentReceived?"complete":"status";
      if(error?.httpStatus===429){
       status.textContent=(paymentReceived?"PIX de teste confirmado. ":"")+"Limite de consultas do piloto. Aguarde pelo menos 60 segundos e tente consultar o mesmo pedido uma vez. Se o limite persistir, solicite suporte: a cota total pode estar esgotada. Não gere outro PIX."+failureDetail(stage,error);
      }else{
       status.textContent=(paymentReceived?"PIX de teste confirmado. Consulte a conclusão do mesmo pedido. Nenhuma licença real foi liberada.":"Consulta indisponível. Nenhuma licença real foi liberada.")+failureDetail(stage,error);
      }
     }
     finally{check.disabled=completed;}
    };
   }else if(q.order_status==="sandbox_charge_bound"){throw Error();}
  }catch(error){
   plans.hidden=true;status.textContent="Não foi possível preparar o pedido. Abra novamente a ativação no aplicativo. Nenhum pagamento foi realizado."+failureDetail("quote",error);
  }
 });
})();
