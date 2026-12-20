"use strict";
(()=>{
 function release(){
   clearTimeout(window.founderOpeningGuard);
   document.documentElement.classList.remove("founder-opening");
 }
 if(window.founderOpeningExpired || matchMedia("(prefers-reduced-motion: reduce)").matches)return release();
 // Native Android already plays the approved bundled introduction.
 if(navigator.userAgent.includes("IVEPLAYFounderNative/"))return release();
 // Show the browser introduction once per tab session, not on every navigation or login refresh.
 try{if(sessionStorage.getItem("iveplay_panel_intro_shown")==="1")return release();}catch(_error){}
 const variants={super_admin:["CHEF FUNDADOR","chef-fundador.png"],chef_master:["CHEF ULTRA MASTER","super-admin.png"],ultra_master:["ULTRA MASTER","ultra-master.png"],master_revenda:["MASTER REVENDAS","master-revenda.png"]};
 const requested=new URLSearchParams(location.search).get("panel");
 const key=Object.prototype.hasOwnProperty.call(variants,requested)?requested:"super_admin";
 const [name,logo]=variants[key];
 const overlay=document.createElement("div");overlay.className="panel-intro";overlay.setAttribute("aria-label","Abertura "+name);
 const main=document.querySelector("main");
 let timer,finished=false;
 function shown(){try{sessionStorage.setItem("iveplay_panel_intro_shown","1");}catch{}}
 function finish(){if(finished)return;finished=true;clearTimeout(timer);overlay.remove();release();if(main)main.inert=false;}
 function fallback(){if(finished)return;overlay.replaceChildren();const stage=document.createElement("div");stage.className="intro-stage";const img=document.createElement("img");img.alt=name;img.src="/static/logos/"+logo;img.onerror=finish;const orbit=document.createElement("div");orbit.className="intro-orbit";const star=document.createElement("span");star.className="intro-star";orbit.append(star);stage.append(img,orbit);overlay.append(stage);}

 if(main)main.inert=true;document.body.append(overlay);clearTimeout(window.founderOpeningGuard);
 if(key==="super_admin"){
   const video=document.createElement("video");
   video.autoplay=true;video.muted=true;video.playsInline=true;
   video.onended=finish;
   video.onerror=finish;
   timer=setTimeout(finish,8000);
   video.onplaying=()=>{
     if(finished)return;
     shown();clearTimeout(timer);
     timer=setTimeout(finish,Math.max(12500,(video.duration||11)*1000+1500));
   };
   video.src="/static/chef-fundador-intro.mp4";
   overlay.append(video);
   video.play().catch(finish);
 }else{
   shown();timer=setTimeout(finish,11000);fallback();
 }
})();
