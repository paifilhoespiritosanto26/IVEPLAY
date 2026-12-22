"use strict";
(()=>{
 const ticket=location.hash.slice(1);
 history.replaceState(null,"",location.pathname);
 const form=document.querySelector("form"),btn=form.querySelector("button"),note=document.querySelector("[role=status]");
 if(!/^[A-Za-z0-9_-]{43}$/.test(ticket)){
  btn.disabled=true;note.textContent="Abra a ativação pelo aplicativo.";return;
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(btn.disabled)return;
  btn.disabled=true;note.textContent="Conferindo sua licença…";
  try{
   const months=Number(new FormData(form).get("plan"));
   const response=await fetch("/api/mp/checkout",{method:"POST",credentials:"omit",cache:"no-store",
    headers:{"Content-Type":"application/json"},body:JSON.stringify({ticket,months})});
   if(!response.ok)throw Error();
   const url=new URL((await response.json()).url);
   if(url.origin!=="https://www.mercadopago.com.br" || url.username || url.password || url.hash ||
      url.pathname!=="/checkout/v1/redirect" || !/^[?]order_id=ORDTST[A-Z0-9]{26}(?:&pref_id=[A-Za-z0-9_-]{1,180})?$/.test(url.search))throw Error();
   location.assign(url.href);
  }catch{note.textContent="Pagamento indisponível. Volte ao aplicativo e confira a licença antes de tentar novamente.";}
 };
})();
