"use strict";
(()=>{
 const $=id=>document.getElementById(id), status=$("status");
 const ticket=location.hash.slice(1);
 history.replaceState(null,"",location.pathname);
 const catalog={3:500,6:1000,12:2000};
 const currency=c=>(c/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
 let session=null,oid=null,cents=0,months=0,timer=null,checking=false,finished=false,reserved=false;
 const post=async(action,data,authenticated=true)=>{
  if(authenticated&&(!session||Date.now()>=session.expires_at*1000))throw Error("session");
  const headers={"Content-Type":"application/json"};
  if(authenticated)headers.Authorization="Bearer "+session.checkout_token;
  const res=await fetch("/api/commercial/mac/"+action,{method:"POST",credentials:"omit",cache:"no-store",headers,body:JSON.stringify(data)});
  if(!res.ok)throw Error("request");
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
  if(!session||Date.now()>=session.expires_at*1000){stop();hideQr();status.textContent="Sessão expirada. Abra a ativação novamente no aplicativo.";return;}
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
  const selected=Number(document.querySelector('input[name="plan"]:checked')?.value);
  if(!Object.hasOwn(catalog,selected))return;
  $("choose").disabled=true;
  try{
   if(session.resume_months!==null){
    if(session.resume_months!==selected||!/^[a-f0-9]{64}$/.test(session.resume_order_id))throw Error();
    oid=session.resume_order_id;months=selected;cents=catalog[selected];
    $("price").textContent=currency(cents);$("term").textContent=months+" meses";
    $("plans").hidden=true;$("payment").hidden=false;
    $("charge").hidden=true;$("charge").disabled=true;$("check").hidden=false;
    await check();
    if(!finished&&timer===null)timer=setInterval(check,30000);
    return;
   }
   const out=await post("order",{installation_id:session.installation_id,plan_months:selected});
   if(!/^[a-f0-9]{64}$/.test(out.order_id)||out.plan_months!==selected||out.amount_cents!==catalog[selected]||!["draft","charge_reserved","payment_bound"].includes(out.status))throw Error();
   oid=out.order_id;months=selected;cents=out.amount_cents;$("price").textContent=currency(cents);$("term").textContent=months+" meses";
   $("plans").hidden=true;$("payment").hidden=false;
   if(out.status==="draft"){status.textContent="Pedido preparado. Confira o valor antes de gerar o PIX.";}
   else{
    $("charge").disabled=true;$("check").hidden=false;reserved=out.status==="charge_reserved";$("readQr").hidden=false;
    status.textContent="Pedido anterior recuperado. Nenhum novo PIX será criado.";
    if(out.status==="payment_bound")await showQr();
    if(!finished&&timer===null)timer=setInterval(check,30000);
   }
  }catch(_){status.textContent="Pedido indisponível. Não tente criar outro pedido se já houver uma cobrança; solicite suporte.";}
 };
 $("charge").onclick=async()=>{
  if($("charge").disabled||!confirm("Gerar uma cobrança PIX de "+currency(cents)+"?"))return;
  $("charge").disabled=true;$("check").hidden=false;$("readQr").hidden=false;
  try{const out=await post("charge",args());if(out.order_id!==oid||out.status!=="payment_bound"||out.access_granted!==false)throw Error();await showQr();}
  catch(_){reserved=true;status.textContent="Cobrança não confirmada. Não gere outro PIX. Consulte o mesmo pedido.";await check();}
  if(!finished&&timer===null)timer=setInterval(check,30000);
 };
 if(!/^[A-Za-z0-9_-]{43}$/.test(ticket)){status.textContent="Abra a ativação dentro do aplicativo.";return;}
 post("redeem",{ticket},false).then(out=>{
  if(!/^[a-f0-9]{32}$/.test(out.installation_id)||!/^[A-Za-z0-9_-]{43}$/.test(out.checkout_token)||!Number.isSafeInteger(out.expires_at)||out.expires_at*1000<=Date.now())throw Error();
  session=out;
  const options=out.available_months;
  if(!Array.isArray(options)||options.some(m=>!Number.isInteger(m)||!Object.hasOwn(catalog,m)))throw Error();
  const resume=out.resume_months;
  if(resume!==null&&(!Number.isInteger(resume)||!Object.hasOwn(catalog,resume)))throw Error();
  if(resume===null&&!options.length){
   status.textContent="Novas ativações estão pausadas para este aparelho. Consulte o estado da licença no aplicativo.";
   return;
  }
  const terms=resume===null?options:[resume];
  for(const input of document.querySelectorAll('input[name="plan"]')){
   const term=Number(input.value);
   input.closest("label").hidden=input.disabled=!terms.includes(term);
   input.checked=term===terms[terms.length-1];
  }
  document.querySelector(".choices").style.gridTemplateColumns="repeat("+terms.length+",minmax(0,1fr))";
  $("plans").hidden=false;
  $("choose").textContent=resume===null?"Continuar":"Consultar pedido existente";
  status.textContent=resume!==null?"Você já tem um pedido em andamento.":terms.length===1?"Confira o período e o valor antes de continuar.":"Escolha o período da licença.";
 }).catch(()=>{status.textContent="Link inválido ou expirado. Abra a ativação novamente no aplicativo.";});
})();
