"use strict";
window.walletIcon=function(name){
 const paths={crown:'<path d="m2 7 5 4 5-8 5 8 5-4-3 13H5z"/>',calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 2v6m10-6v6M3 10h18m5 5h2m3 0h2"/>',settings:'<circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/>',rocket:'<path d="M8 16 4 20m4-8-5 1 1 4 4-1m4 0-1 5 4-1 1-5M8 16c-1-5 4-12 13-13 0 9-7 14-13 13Z"/><circle cx="16" cy="8" r="2"/>',download:'<path d="M12 2v13m-5-5 5 5 5-5M4 16v5h16v-5"/>',menu:'<path d="M3 5h18M3 12h18M3 19h18"/>',refresh:'<path d="M20 9a8 8 0 1 0 0 7M20 3v6h-6"/>',logout:'<path d="M10 3H4v18h6m-2-9h14m-5-5 5 5-5 5"/>',wallet:'<rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 8V5l14-3 2 3M16 11h5v5h-5a2.5 2.5 0 0 1 0-5Z"/><circle cx="16" cy="13.5" r=".6"/>',coins:'<ellipse cx="9" cy="5" rx="6" ry="3"/><path d="M3 5v4c0 4 12 4 12 0V5M3 9v4c0 3 7 4 11 2"/><ellipse cx="17" cy="16" rx="4" ry="2.5"/><path d="M13 16v4c0 3 8 3 8 0v-4"/>',cash:'<rect x="2" y="4" width="20" height="12" rx="2"/><circle cx="12" cy="10" r="3"/><path d="M5 10h1m12 0h1M12 17v5m-3-3 3 3 3-3"/>',withdraw:'<path d="M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6"/>',statement:'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h5"/>',pix:'<path d="m12 2 5 5-5 5-5-5zm0 10 5 5-5 5-5-5zM2 12l5-5 5 5-5 5zm10 0 5-5 5 5-5 5z"/>',key:'<circle cx="8" cy="8" r="5"/><path d="m12 12 9 9m-4-4 3-3m-6 0 3-3"/>',send:'<path d="m2 3 20 9-20 9 4-9-4-9zm4 9h16"/>',info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',home:'<path d="m2 11 10-8 10 8M5 10v11h14V10M10 21v-7h4v7"/>',users:'<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M17 4a3 3 0 0 1 0 6m2 4a5 5 0 0 1 3 5v2"/>',play:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m10 8 6 4-6 4z"/>',chart:'<path d="M3 3v18h18M7 17v-5m5 5V7m5 10V4"/>',arrow:'<path d="m15 5-7 7 7 7M8 12h13"/>'};
 const span=document.createElement("span");span.className="wallet-icon";span.setAttribute("aria-hidden","true");
 const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("fill","none");svg.setAttribute("stroke","currentColor");svg.setAttribute("stroke-width","1.6");svg.setAttribute("stroke-linecap","round");svg.setAttribute("stroke-linejoin","round");svg.innerHTML=paths[name]||paths.wallet;span.append(svg);return span;
};

document.addEventListener("DOMContentLoaded",()=>{
 const icons={top:"home",resellers:"crown",subscriptions:"calendar",transfers:"coins",clientSection:"users",applications:"play",salesSection:"cash",financeSection:"chart",walletSection:"wallet",portalSection:"key",settingsSection:"settings",foguetinhoSection:"rocket"};
 for(const link of document.querySelectorAll("#quickNav a,.bottom-nav a")){
  const name=icons[link.getAttribute("href")?.slice(1)];if(!name)continue;
  const label=link.textContent.trim().replace(/^[^\p{L}\p{N}]+/u,"");
  link.replaceChildren(window.walletIcon(name),document.createTextNode(label));
 }
 for(const [id,name,label] of [["panelMenu","menu","Menu"],["panelBack","arrow",""],["refresh","refresh","Atualizar painel"],["logout","logout","Sair"],["installPanel","download","Instalar aplicativo"]]){
  const button=document.getElementById(id);if(button)button.replaceChildren(window.walletIcon(name),document.createTextNode(label));
 }
});
