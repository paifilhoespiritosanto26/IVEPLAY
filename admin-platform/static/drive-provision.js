"use strict";
(() => {
 const form=document.getElementById("driveLogin"), status=document.getElementById("driveStatus");
 const result=new URLSearchParams(location.search).get("result");
 if(result){history.replaceState(null,"",location.pathname);status.textContent=result==="success"?"Autorização registrada. Backups ainda não iniciados.":"Autorização não concluída. Tente novamente.";}
 const check=document.createElement("button");
 check.type="submit";check.textContent="Testar conexão Google Drive";
 form.appendChild(check);
 let busy=false;
 async function post(path,data,token){
  const response=await fetch(path,{method:"POST",cache:"no-store",credentials:"same-origin",headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:JSON.stringify(data)});
  if(!response.ok){const error=Error("Operation failed");error.httpStatus=response.status;throw error;}
  return response.json();
 }
 form.addEventListener("submit",async event=>{
  event.preventDefault();if(busy)return;busy=true;
  const buttons=Array.from(form.querySelectorAll("button"));buttons.forEach(b=>b.disabled=true);
  const checking=event.submitter===check;
  let token="", stage="login";
  try{
   const credentials=Object.fromEntries(new FormData(form));form.reset();
   const login=await post("/api/login",{...credentials,remember:false});token=login.token;
   stage="perfil";
   if(login.role!=="super_admin")throw Error("Forbidden");
   if(checking){
    stage="drive";
    status.textContent="Verificando conexão…";
    const verified=await post("/api/founder/drive/check",{},token);
    if(verified.ok!==true)throw Error("Check failed");
    status.textContent="Conexão Google Drive confirmada. Pastas piloto: "+verified.pilot_folder_count+". Nenhum backup iniciado.";
    await post("/api/logout",{},token).catch(()=>{});
    busy=false;buttons.forEach(b=>b.disabled=false);return;
   }
   stage="autorizacao";
   const result=await post("/api/founder/drive/start",{},token);
   const url=new URL(result.url);
   if(url.origin!=="https://accounts.google.com"||url.pathname!=="/o/oauth2/v2/auth"||!/^[A-Za-z0-9_-]{43}$/.test(url.searchParams.get("state")||""))throw Error("Invalid URL");
   status.textContent="Redirecionando ao Google…";
   location.assign(url.href);
  }catch(error){
   if(token)post("/api/logout",{},token).catch(()=>{});
   const labels={login:"Login do Fundador",perfil:"Perfil do Fundador",drive:"Conexão Google Drive",autorizacao:"Autorização Google"};
   status.textContent="Falha: "+labels[stage]+(Number.isInteger(error.httpStatus)?" (HTTP "+error.httpStatus+")":".")+" — tente novamente.";busy=false;buttons.forEach(b=>b.disabled=false);
  }
 });
})();
