"use strict";
(()=>{
 const $=id=>document.getElementById(id), status=$("status");
 const ticket=location.hash.slice(1);
 history.replaceState(null,"",location.pathname);
 const base={3:500,6:1000,12:2000};
 const catalog=Object.fromEntries(Object.entries(base).map(([m,c])=>[m,c+79]));
 let previewOnly=false,ordering=false;
 const currency=c=>(c/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
 let session=null,oid=null,cents=0,months=0,timer=null,checking=false,finished=false,reserved=false;
 const post=async(action,data,authenticated=true)=>{
  if(authenticated&&(!session||Date.now()>=session.expires_at*1000))throw Error("session");
  const headers={"Content-Type":"application/json"};
  if(authenticated)headers.Authorization="Bearer "+session.checkout_token;
  const res=await fetch("/api/commercial/mac/"+action,{method:"POST",credentials:"omit",cache:"no-store",headers,body:JSON.stringify(data)});
  if(!res.ok){
   if(action==="charge"&&res.status===503&&(await res.json()).error==="pix_cost_blocked")throw Error("cost");
   throw Error("request");
  }
  return res.json();
 };
 const args=()=>({installation_id:session.installation_id,order_id:oid});
 const hideQr=()=>{$("qr").hidden=true;$("qr").removeAttribute("src");$("payload").value="";$("payload").hidden=true;$("copy").hidden=true;};
 const stop=()=>{if(timer!==null){clearInterval(timer);timer=null;}};
 const showQr=async()=>{
  $("readQr").disabled=true;
  try{
   if(reserved){
    const recovered=await post("resume",args());
    if(recovered.order_id!==oid||recovered.status!=="payment_bound"||recovered.access_granted!==false)throw Error();
    reserved=false;
   }
   const out=await post("qr",args());
   if(out.environment!=="production"||out.order_id!==oid||out.amount_cents!==cents||out.status!=="pending"||out.access_granted!==false||typeof out.encodedImage!=="string"||out.encodedImage.length>500000||!/^iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(out.encodedImage)||typeof out.payload!=="string"||!out.payload.startsWith("000201")||out.payload.length>2048)throw Error();
   if(finished)return;
   $("qr").src="data:image/png;base64,"+out.encodedImage;$("qr").hidden=false;$("payload").value=out.payload;$("payload").hidden=false;$("copy").hidden=false;
   status.textContent="PIX disponível. Aguardando confirmação.";
  }catch(_){if(!finished){hideQr();status.textContent="QR indisponível. Consulte o pagamento do mesmo pedido.";}}
  finally{$("readQr").disabled=false;}
 };
 const check=async()=>{
  if(checking||finished)return;
  checking=true;
  try{
   const out=await post("status",args());
   if(out.order_id!==oid)throw Error();
   if(out.status==="fulfilled"&&out.access_granted===true&&Number.isSafeInteger(out.expires_at)&&out.expires_at*1000>Date.now()){
    finished=true;stop();hideQr();$("readQr").hidden=true;$("check").hidden=true;
    status.textContent="Pagamento confirmado! Licença liberada. Volte ao aplicativo.";
   }else if(["draft","charge_reserved","payment_bound"].includes(out.status)&&out.access_granted===false){
    reserved=out.status==="charge_reserved";
    if(out.status==="payment_bound"||reserved)$("readQr").hidden=false;
    status.textContent="Aguardando confirmação e liberação da licença.";
   }else{throw Error();}
  }catch(_){if(session&&Date.now()>=session.expires_at*1000){stop();hideQr();}status.textContent="Consulta indisponível. Não gere outro PIX; solicite suporte ou volte ao aplicativo.";}
  finally{checking=false;}
 };
 $("readQr").onclick=showQr;$("check").onclick=check;
 $("copy").onclick=async()=>{try{await navigator.clipboard.writeText($("payload").value);status.textContent="Código PIX copiado.";}catch(_){$("payload").focus();$("payload").select();}};
 $("choose").onclick=async()=>{
  if(previewOnly||$("choose").disabled)return;
  const selected=Number(document.querySelector('input[name="plan"]:checked')?.value);
  if(!Object.hasOwn(catalog,selected))return;
  ordering=true;$("choose").disabled=true;
  try{
   const out=await post("order",{installation_id:session.installation_id,plan_months:selected});
   if(!/^[a-f0-9]{64}$/.test(out.order_id)||out.plan_months!==selected||![catalog[selected],catalog[selected]-79].includes(out.amount_cents)||!["draft","charge_reserved","payment_bound"].includes(out.status))throw Error();
   oid=out.order_id;months=selected;cents=out.amount_cents;$("price").textContent=currency(cents);$("term").textContent=months+" meses";
   $("breakdown").textContent=cents===catalog[selected]?"Licença "+currency(cents-79)+" + PIX via Asaas "+currency(79):"Pedido anterior com preço preservado.";
   $("plans").hidden=true;$("payment").hidden=false;
   if(out.status==="draft"){status.textContent="Pedido preparado. Confira o valor antes de gerar o PIX.";}
   else{
    $("charge").disabled=true;$("check").hidden=false;reserved=out.status==="charge_reserved";$("readQr").hidden=false;
    status.textContent="Pedido anterior recuperado. Nenhum novo PIX será criado.";
    if(out.status==="payment_bound")await showQr();
    if(timer===null)timer=setInterval(check,30000);
   }
  }catch(_){status.textContent="Pedido indisponível. Não tente criar outro pedido se já houver uma cobrança; solicite suporte.";}
 };
 $("charge").onclick=async()=>{
  if(previewOnly||$("charge").disabled||!confirm("Gerar uma cobrança PIX de "+currency(cents)+"?"))return;
  $("charge").disabled=true;$("check").hidden=false;$("readQr").hidden=false;
  try{const out=await post("charge",args());if(out.order_id!==oid||out.status!=="payment_bound"||out.access_granted!==false)throw Error();await showQr();}
  catch(err){
   if(err.message==="cost"){
    $("check").hidden=true;$("readQr").hidden=true;
    status.textContent="PIX indisponível na verificação de custos. Nenhuma cobrança foi criada nesta tentativa. Entre em contato com o suporte.";
    return;
   }
   reserved=true;status.textContent="Cobrança não confirmada. Não gere outro PIX. Consulte o mesmo pedido.";await check();}
  if(timer===null)timer=setInterval(check,30000);
 };
 if(!/^[A-Za-z0-9_-]{43}$/.test(ticket)){status.textContent="Abra a ativação dentro do aplicativo.";return;}
 post("redeem",{ticket},false).then(out=>{
  if(!/^[a-f0-9]{32}$/.test(out.installation_id)||!/^[A-Za-z0-9_-]{43}$/.test(out.checkout_token)||!Number.isSafeInteger(out.expires_at)||out.expires_at*1000<=Date.now())throw Error();
  if(out.mp_preview===true){
   const button=document.createElement("button"), note=document.createElement("p");
   button.type="button";
   button.textContent="Simular PIX via Mercado Pago";
   note.setAttribute("role","status");
   const selectedPlan=()=>Number(document.querySelector('input[name="plan"]:checked')?.value);
   const inputs=$("plans").querySelectorAll('input[name="plan"]');
   const legend=$("plans").querySelector("legend"), fee=$("plans").querySelector("fieldset + p");
   const sandbox=out.mp_test===true;
   const normalLegend=legend.textContent,normalFee=fee.textContent;
   let estimates=null;
   const renderPrices=()=>{
    previewOnly=!!estimates||sandbox;
    $("choose").hidden=$("choose").disabled=previewOnly;
    for(const input of inputs){
     input.parentElement.querySelector("strong").textContent=currency(
      estimates?estimates[input.value].total_cents:(sandbox?base:catalog)[input.value]);
    }
    legend.textContent=estimates?"PIX via Mercado Pago • Totais estimados":
      sandbox?"Cartão de teste • Valores fictícios":normalLegend;
    fee.textContent=estimates?"Estimativa de 0,99% sobre o total. Tarifa da conta ainda não confirmada.":
      sandbox?"Use somente cartão fictício como visitante.":normalFee;
    button.textContent=estimates?(sandbox?"Voltar ao cartão de teste":"Voltar ao PIX via Asaas"):"Simular PIX via Mercado Pago";
    const m=selectedPlan();
    note.textContent=estimates&&Object.hasOwn(base,m)?
     "Licença "+currency(base[m])+" + tarifa estimada "+currency(estimates[m].fee_cents)+". Simulação sem cobrança.":"";
   };
   $("plans").addEventListener("change",()=>{if(estimates&&!ordering)renderPrices();});
   button.onclick=async()=>{
    if(estimates){estimates=null;renderPrices();return;}
    const plan=selectedPlan();
    if(!Object.hasOwn(base,plan)||(!sandbox&&$("choose").disabled))return;
    button.disabled=true;$("choose").disabled=true;
    try{
     const q=await post("mp-preview",{installation_id:session.installation_id,plan_months:plan});
     if(q.mode!=="preview"||q.provider!=="mercadopago"||q.currency!=="BRL"||
        q.plan_months!==plan||q.charge_created!==false||q.access_granted!==false||
        q.amount_cents!==base[plan])throw Error();
     for(const m of Object.keys(base)){
      const row=q.pix_estimates[m];
      if(!Number.isSafeInteger(row.total_cents)||!Number.isSafeInteger(row.fee_cents)||
         row.total_cents!==base[m]+row.fee_cents||row.fee_cents!==Math.round(row.total_cents*99/10000))throw Error();
     }
     estimates=q.pix_estimates;
     renderPrices();
    }catch(_){note.textContent="Simulação indisponível.";}
    finally{button.disabled=false;$("choose").disabled=previewOnly;}
   };
   $("plans").append(button,note);
   renderPrices();
   if(sandbox){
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
     if(estimates)return;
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
       if(r.simulated_active===true&&Number.isSafeInteger(r.simulated_expires_at)){
        const until=new Date(r.simulated_expires_at*1000).toLocaleDateString("pt-BR",{timeZone:"America/Sao_Paulo"});
        const action=r.simulated_operation==="renewal"?"Renovação":"Ativação";
        info.textContent=action+" simulada até "+until+". A licença real permanece igual.";
       }else info.textContent="Nenhuma simulação ativa para este plano.";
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
    const group=document.createElement("div");
    group.append(prepare,info,link,verify);
    $("plans").append(group);
    const toggle=button.onclick;
    button.onclick=async()=>{await toggle();group.hidden=!!estimates;};
   }
  }
  session=out;$("plans").hidden=false;status.textContent="Escolha o período da licença.";
 }).catch(()=>{status.textContent="Link inválido ou expirado. Abra a ativação novamente no aplicativo.";});
})();
