"use strict";
(()=>{
 const form=$("sellerCodeForm"),code=$("sellerCode"),info=$("sellerReview");
 const check=$("sellerCheck"),claim=$("sellerClaim"),reset=$("sellerReset");
 const eligible=()=>token&&["chef_master","ultra_master","master_revenda"].includes(role);
 let preview="",sequence=0;
 function clear(){
  sequence++;preview="";info.textContent="";form.reset();claim.hidden=reset.hidden=true;
  code.disabled=claim.disabled=check.disabled=reset.disabled=check.hidden=false;
 }
 window.iveClearSellerCode=clear;
 reset.onclick=()=>{clear();code.focus();};
 async function send(action){
  if(!eligible()||form.hidden||check.disabled)return;
  const input=code.value.trim().toUpperCase().replace(/[ -]/g,"");
  if(!/^(IVE)?[A-HJ-NP-Z2-9]{10}$/.test(input)){info.textContent="Confira as letras e os números do código recebido.";return;}
  if(action==="claim"&&preview!==input)return;
  const g=generation, seq=++sequence;
  code.disabled=check.disabled=claim.disabled=reset.disabled=true;
  info.textContent="Verificando…";
  try{
   const response=await fetch("/api/clients/reseller-code",{method:"POST",cache:"no-store",redirect:"error",
    headers:{"Authorization":"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify({action,code:input})});
   const data=await response.json();
   if(g!==generation||seq!==sequence||!eligible())return;
   if(!response.ok)throw {reason:data.error};
   const label="IVEPLAY "+data.app+" • MAC final "+data.suffix+". ";
   if(action==="preview"){
    info.textContent=label+"Confira com o cliente. O portal mostrará "+data.seller_name+". O cliente precisa confirmar antes de pagar.";
    preview=input;claim.hidden=false;
   }else{
    info.textContent=label+"Número de conferência "+data.match+". Informe esses quatro números ao cliente. Peça que toque em Conferir revendedor no portal, confira os dados e confirme. Depois, atualize Meus clientes.";
    code.value="";claim.hidden=true;preview="";
   }
   check.hidden=true;reset.hidden=false;
  }catch(error){
   if(g!==generation||seq!==sequence)return;
   clear();
   info.textContent=({seller_unavailable:"Confira o vínculo do Mercado Pago, o saldo de créditos e a validade do painel.",
    invalid_code:"Código inválido, vencido ou já utilizado. Confirme o código com o cliente.",
    choice_closed:"Esta instalação já tem vínculo ou pedido. Confira o cadastro antes de continuar.",
    forbidden:"Entre novamente com uma conta de revendedor autorizada.",
    slow_down:"Limite de tentativas. Aguarde um minuto antes de conferir de novo."})[error.reason]||"Vínculo indisponível. Confira sua conta e tente novamente.";
  }finally{if(g===generation&&seq===sequence)check.disabled=claim.disabled=reset.disabled=false;}
 }
 form.onsubmit=e=>{e.preventDefault();if(!check.hidden)send("preview");};
 claim.onclick=()=>send("claim");
})();
