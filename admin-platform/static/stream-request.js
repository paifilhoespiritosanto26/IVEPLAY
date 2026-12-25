"use strict";
const form=document.getElementById("request"),result=document.getElementById("result");
const code=new URLSearchParams(location.hash.slice(1)).get("pedido");
if(!/^[A-Za-z0-9_-]{43}$/.test(code||"")){
 form.hidden=true;result.textContent="Peça ao vendedor um link individual.";
}
form.elements.mac.oninput=e=>{
 const x=e.target;
 x.value=(x.value.replace(/[^a-f0-9]/gi,"").slice(0,12).match(/.{1,2}/g)||[]).join(":").toUpperCase();
};
form.onsubmit=async e=>{
 e.preventDefault();
 form.querySelector("button").disabled=true;
 result.textContent="Enviando…";
 try{
  const r=await fetch("/api/streaming/request",{method:"POST",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify({code,...Object.fromEntries(new FormData(form))})});
  if(r.status!==201)throw Error("Confira os dados. Se o link já foi usado ou venceu, fale com o vendedor.");
  form.reset();form.hidden=true;history.replaceState(null,"",location.pathname);
  result.textContent="Pedido recebido! Aguarde o vendedor. Nenhuma cobrança foi feita aqui.";
 }catch(err){
  result.textContent=err instanceof TypeError?"Conexão interrompida. Confirme o recebimento com o vendedor.":err.message;
  form.querySelector("button").disabled=false;
 }
};
