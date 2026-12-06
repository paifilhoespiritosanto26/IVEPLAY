"use strict";
(()=>{
 const variants={super_admin:["CHEF FUNDADOR","chef-fundador.png"],chef_master:["CHEF ULTRA MASTER","super-admin.png"],ultra_master:["ULTRA MASTER","ultra-master.png"],master_revenda:["MASTER REVENDAS","master-revenda.png"]};
 const requested=new URLSearchParams(location.search).get("panel");
 const key=Object.prototype.hasOwnProperty.call(variants,requested)?requested:"super_admin";
 const [name,logo]=variants[key];
 document.getElementById("panelManifest").href="/static/manifest-"+key+".webmanifest";
 document.title=name+" • IVEPLAY";
 for(const rel of ["icon","apple-touch-icon"]){const link=document.createElement("link");link.rel=rel;link.href="/static/logos/"+logo;document.head.append(link);}
})();
