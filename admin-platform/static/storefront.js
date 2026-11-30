"use strict";
(async()=>{
 const status=document.getElementById("status");
 try{
 const id=location.pathname.split("/").filter(Boolean).pop();
 if(!id||!/^[-_A-Za-z0-9]{24}$/.test(id))throw Error("invalid");
 const response=await fetch("/api/storefront/"+encodeURIComponent(id),{cache:"no-store"});
 if(!response.ok)throw Error("unavailable");
 const offer=await response.json();
 document.getElementById("seller").textContent=offer.display_name;
 document.getElementById("price").textContent=(offer.annual_price_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
 document.getElementById("offer").hidden=false;
 status.textContent="Oferta do revendedor";
 }catch{status.textContent="Oferta indisponível. Consulte seu revendedor.";}
})();
