"use strict";
(() => {
 const form=document.getElementById("driveLogin"), status=document.getElementById("driveStatus");
 const result=new URLSearchParams(location.search).get("result");
 if(result){history.replaceState(null,"",location.pathname);status.textContent=result==="success"?"Autorização registrada. Backups ainda não iniciados.":"Autorização não concluída. Tente novamente.";}
 const check=document.createElement("button");
 check.type="submit";check.textContent="Testar conexão Google Drive";
 form.appendChild(check);
 const create=document.createElement("button");
 create.type="submit";create.textContent="Criar pasta CHEF NA TOCA";
 form.appendChild(create);
 const pilot=document.createElement("button");
 pilot.type="submit";pilot.textContent="Organizar TOCA e testar arquivo";
 form.appendChild(pilot);
 const backup=document.createElement("button");
 backup.type="submit";backup.textContent="Backup do catálogo";
 form.appendChild(backup);

 let busy=false;
 async function post(path,data,token){
  const response=await fetch(path,{method:"POST",cache:"no-store",credentials:"same-origin",headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:JSON.stringify(data)});
  if(!response.ok){const error=Error("Operation failed");error.httpStatus=response.status;throw error;}
  return response.json();
 }
 form.addEventListener("submit",async event=>{
  event.preventDefault();if(busy)return;
  const creating=event.submitter===create;
  const piloting=event.submitter===pilot;
  const backing=event.submitter===backup;
  if(backing&&!window.confirm("Salvar no Google Drive um backup parcial do catálogo (identificador, nome, versão e publicação), sem senhas ou dados de clientes?"))return;
  if(piloting&&!window.confirm("Criar as seis subpastas e gravar um arquivo de teste sem dados reais?"))return;
  if(creating&&!window.confirm("Criar a pasta CHEF NA TOCA no Google Drive? Nenhum backup será iniciado."))return;
  busy=true;
  const buttons=Array.from(form.querySelectorAll("button"));buttons.forEach(b=>b.disabled=true);
  const checking=event.submitter===check;
  let token="", stage="login";
  try{
   const credentials=Object.fromEntries(new FormData(form));form.reset();
   const login=await post("/api/login",{...credentials,remember:false});token=login.token;
   stage="perfil";
   if(login.role!=="super_admin")throw Error("Forbidden");
   if(backing){
    stage="backup";
    status.textContent="Gravando e verificando backup do catálogo…";
    const verified=await post("/api/founder/drive/catalog-backup",{confirm:"CATALOGO"},token);
    if(verified.ok!==true||verified.readback_verified!==true||!Number.isInteger(verified.apps)||!Number.isInteger(verified.bytes)||!/^[a-f0-9]{64}$/.test(verified.sha256||""))throw Error("Backup verification failed");
    status.textContent="Backup parcial do catálogo confirmado. Aplicativos: "+verified.apps+". Tamanho: "+verified.bytes+" bytes. Arquivo: "+verified.name+". SHA-256: "+verified.sha256+". Leitura verificada.";
    await post("/api/logout",{},token).catch(()=>{});
    busy=false;buttons.forEach(b=>b.disabled=false);return;
   }
   if(piloting){
    const steps=[["backups","Backups"],["apps","Aplicativos"],["panels","Painéis"],["projects","Projetos"],["reports","Relatórios"],["tests","Testes"],["probe","Leitura e gravação"]];
    for(const [step,label] of steps){
     stage="piloto:"+label;
     status.textContent="Testando: "+label+"…";
     const verified=await post("/api/founder/drive/pilot-test",{confirm:"CHEF NA TOCA",step},token);
     if(verified.ok!==true||verified.step!==step||(step==="probe"&&verified.readback_verified!==true))throw Error("Pilot test failed");
    }
    status.textContent="TOCA organizada: 6 subpastas confirmadas. Arquivo de teste gravado e lido com sucesso. Nenhum backup real iniciado.";
    await post("/api/logout",{},token).catch(()=>{});
    busy=false;buttons.forEach(b=>b.disabled=false);return;
   }
   if(creating){
    stage="pasta";
    status.textContent="Criando pasta piloto…";
    const folder=await post("/api/founder/drive/create-folder",{confirm:"CHEF NA TOCA"},token);
    if(folder.ok!==true)throw Error("Folder operation failed");
    status.textContent="Pasta "+folder.folder_name+" confirmada. Nenhum backup iniciado.";
    await post("/api/logout",{},token).catch(()=>{});
    busy=false;buttons.forEach(b=>b.disabled=false);return;
   }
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
   const labels={backup:"Backup do catálogo",login:"Login do Fundador",perfil:"Perfil do Fundador",drive:"Conexão Google Drive",pasta:"Criação da pasta piloto",autorizacao:"Autorização Google"};
   status.textContent="Falha: "+(stage.startsWith("piloto:")?stage.slice(7):labels[stage])+(Number.isInteger(error.httpStatus)?" (HTTP "+error.httpStatus+")":".")+" — tente novamente.";busy=false;buttons.forEach(b=>b.disabled=false);
  }
 });
})();
