"use strict";
(()=>{
 const $=id=>document.getElementById(id),status=$("status");
 const catalog={3:500,6:1000,12:2000};
 const currency=c=>(c/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
 const out={mp_preview:true,mp_test:true},session={installation_id:"0".repeat(32)};
 const post=async(action,data)=>{
  const response=await fetch(location.pathname+"/"+action,{method:"POST",headers:{"Content-Type":"application/json"},
   credentials:"omit",cache:"no-store",body:JSON.stringify({...data,app:$("app").value})});
  if(!response.ok)throw Error();
  return response.json();
 };
  if(out.mp_preview===true){
   const button=document.createElement("button"), note=document.createElement("p");
   button.type="button";
   button.textContent="Simular preço no Mercado Pago (sem cobrança)";
   note.setAttribute("role","status");
   const selectedPlan=()=>Number(document.querySelector('input[name="plan"]:checked')?.value);
   $("plans").addEventListener("change",()=>{note.textContent="";});
   button.onclick=async()=>{
    const plan=selectedPlan();
    if(!Object.hasOwn(catalog,plan)){note.textContent="Escolha um período.";return;}
    button.disabled=true;
    try{
     const chosen=$("app").value;
     const q=await post("mp-preview",{installation_id:session.installation_id,plan_months:plan});
     if(q.mode!=="preview"||q.provider!=="mercadopago"||q.currency!=="BRL"||
        q.plan_months!==plan||q.charge_created!==false||q.access_granted!==false||
        !Number.isSafeInteger(q.amount_cents)||q.amount_cents<=0)throw Error();
     if(selectedPlan()===plan&&chosen===$("app").value)note.textContent=q.title+" • "+currency(q.amount_cents)+
       " de licença, sem cálculo de tarifas. Simulação sem pagamento ou ativação.";
    }catch(_){note.textContent="Simulação indisponível.";}
    finally{button.disabled=false;}
   };
   $("plans").append(button,note);
   if(out.mp_test===true){
    $("choose").hidden=true;
    $("choose").disabled=true;
    $("plans").querySelector("legend").textContent="Valores fictícios para teste do Mercado Pago";
    for(const input of $("plans").querySelectorAll('input[name="plan"]')){
     const price=input.parentElement.querySelector("strong");
     if(price)price.textContent=currency({3:500,6:1000,12:2000}[input.value]);
    }
    const prepare=document.createElement("button"), link=document.createElement("a");
    const verify=document.createElement("button"), info=document.createElement("p");
    prepare.type=verify.type="button";
    prepare.textContent="Preparar pedido fictício no Mercado Pago";
    link.target="_blank";link.rel="noopener noreferrer";link.hidden=true;verify.hidden=false;
    link.textContent="Abrir teste em outra aba";
    link.style.color="#ffd374";
    verify.textContent="Consultar simulação";
    info.setAttribute("role","status");
    let revision=0;
    $("plans").addEventListener("change",()=>{
     revision++;link.hidden=true;verify.hidden=false;info.textContent="";
    });
    const run=async(check)=>{
     const plan=selectedPlan(), current=++revision;
     if(!Object.hasOwn(catalog,plan))return;
     prepare.disabled=verify.disabled=true;link.hidden=true;
     try{
      const r=await post(check?"mp-test-status":"mp-test",
       {installation_id:session.installation_id,plan_months:plan});
      if(current!==revision)return;
      if(r.mode!=="test"||r.access_granted!==false||r.plan_months!==plan)throw Error();
      verify.hidden=false;
      if(check){
       info.textContent=r.simulated_active===true?"Simulação confirmada. A licença real permanece igual.":"Aguardando confirmação do teste.";
      }else{
       const url=new URL(r.checkout_url);
       if(url.origin!=="https://www.mercadopago.com.br"||url.username||url.password||
          url.pathname!=="/checkout/v1/redirect"||!/^ORDTST[A-Z0-9]{26}$/.test(url.searchParams.get("order_id")))throw Error();
       link.href=url.href;link.hidden=false;
       info.textContent="Teste de "+plan+" meses. Use apenas cartão fictício como visitante. Volte aqui para consultar.";
      }
     }catch(_){if(current===revision)info.textContent="Teste indisponível. Nenhuma licença real foi alterada.";}
     finally{prepare.disabled=verify.disabled=false;}
    };
    prepare.onclick=()=>run(false);verify.onclick=()=>run(true);
    $("plans").append(prepare,info,link,verify);
   }
  }

 $("plans").hidden=false;
 status.textContent="Escolha o aplicativo e o período para simular.";
})();
