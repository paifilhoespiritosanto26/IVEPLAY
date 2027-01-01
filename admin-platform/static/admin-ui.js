"use strict";
const $=id=>document.getElementById(id);
let token="", role="", generation=0, busy=false;
const panelViews={
 streamingSection:["streamingSection"],
 top:[],resellers:["resellers"],panelCustomers:["panelCustomers"],
 transfers:["transfers","creditHistory"],clientSection:["clientSection"],
 applications:["applications"],salesSection:["salesSection"],
 financeSection:["financeSection","walletSection"],walletSection:["walletSection"],portalSection:["portalSection"],
 settingsSection:["settingsSection"],foguetinhoSection:["foguetinhoSection"]
};
let linkedPanel=false,reloadMacs=null;
document.addEventListener("visibilitychange",()=>{if(token&&!document.hidden){reloadMacs?.();if($("walletSection").style.display!=="none")reloadFinance?.();}});
function openPanelView(view,scroll=true){
 if(!role||!Object.prototype.hasOwnProperty.call(panelViews,view))return;
 const link=[...$("quickNav").querySelectorAll("a")].find(a=>a.getAttribute("href")==="#"+view);
 if(view!=="top"&&(!link||link.hidden))return;
 if(["financeSection","walletSection"].includes(view))reloadFinance?.();
 if(view==="clientSection"||view==="top")reloadMacs?.();
 const active=panelViews[view];
 positionMercadoPago(view);
 for(const section of $("dashboard").querySelectorAll(":scope > section")){
  if(section.id==="helpWindow")continue;
  if(section.id==="overview"){section.style.display=view==="top"?"":"none";continue;}
  const allowed=!section.dataset.roles||section.dataset.roles.split(" ").includes(role);
  section.style.display=allowed&&active.includes(section.id)?"":"none";
 }
 setPanelMenu(false);
 const back=$("panelBack");back.hidden=view==="top";
 for(const a of $("dashboard").querySelectorAll("nav a")){
  if(a.getAttribute("href")==="#"+view)a.setAttribute("aria-current","page");
  else a.removeAttribute("aria-current");
 }
 window.iveCompact?.(view);
 if(scroll)window.scrollTo({top:0,behavior:"instant"});
}
$("dashboard").addEventListener("click",e=>{
 const a=e.target.closest("nav a[href^='#']");
 if(!a)return;
 const view=a.getAttribute("href").slice(1);
 if(!Object.prototype.hasOwnProperty.call(panelViews,view))return;
 e.preventDefault();openPanelView(view);
});
$("panelBack").addEventListener("click",()=>openPanelView("top"));
const menuButton=$("panelMenu"),menuNav=$("quickNav");
const drawerSize=window.matchMedia("(max-width:760px), (pointer:coarse) and (max-height:540px)");
const menuShade=document.createElement("div");
menuShade.className="panel-menu-shade";
menuShade.setAttribute("aria-hidden","true");
menuNav.before(menuShade);
function setPanelMenu(open){
 $("dashboard").classList.toggle("menu-open",open);
 menuButton.setAttribute("aria-expanded",String(open));
 if(open)menuNav.scrollTop=0;
}
function dismissPanelMenu(){
 setPanelMenu(false);
 menuButton.focus({preventScroll:true});
}
menuButton.addEventListener("click",e=>{
 const open=menuButton.getAttribute("aria-expanded")!=="true";
 setPanelMenu(open);
 if(open&&e.detail===0)menuNav.querySelector("a:not([hidden])")?.focus({preventScroll:true});
});
menuShade.addEventListener("click",dismissPanelMenu);
document.addEventListener("keydown",e=>{
 if(menuButton.getAttribute("aria-expanded")!=="true")return;
 if(e.key==="Escape"){e.preventDefault();dismissPanelMenu();return;}
 if(e.key!=="Tab")return;
 const links=[...menuNav.querySelectorAll("a:not([hidden])")];
 const next=e.shiftKey?links[links.length-1]:links[0];
 if(document.activeElement===menuButton&&next){e.preventDefault();next.focus();}
 else if(document.activeElement===(e.shiftKey?links[0]:links[links.length-1])){e.preventDefault();menuButton.focus();}
});
if(drawerSize.addEventListener)drawerSize.addEventListener("change",()=>setPanelMenu(false));
else drawerSize.addListener(()=>setPanelMenu(false));

const titles={super_admin:"CHEF FUNDADOR",chef_master:"CHEF ULTRA MASTER",ultra_master:"ULTRA MASTER",master_revenda:"MASTER REVENDAS"};
const money=n=>(n/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
const date=n=>n?new Date(n*1000).toLocaleDateString("pt-BR"):"—";
const requestId=()=>crypto.randomUUID();
async function api(path,method="GET",data){
 const res=await fetch(path,{method,cache:"no-store",headers:{...(token?{Authorization:"Bearer "+token}:{}),...(data?{"Content-Type":"application/json"}:{})},...(data?{body:JSON.stringify(data)}:{})});
 if(!res.ok){if(res.status===409&&path==="/api/panel-pix"&&(await res.json().catch(()=>({}))).error==="stock_unavailable")throw Object.assign(Error("Saldo insuficiente."),{stock:true});if(res.status===409&&path==="/api/wallet/mercadopago"){const result=await res.json().catch(()=>null);if(result?.error==="registration_conflict")throw Object.assign(Error("Cadastro comercial incompleto ou divergente."),{httpStatus:409,registrationConflict:true});}if(res.status===401&&token) reset();const error=Error("Operação não concluída (HTTP "+res.status+").");if(res.status===429&&path==="/api/founder/foguetinho/chat"){const info=await res.json().catch(()=>null);if(["interval","personal_daily","platform_daily"].includes(info?.reason))error.quotaReason=info.reason;}if(method==="POST"&&path==="/api/panels"&&res.status===403){const info=await res.json().catch(()=>null);if(typeof info?.reason==="string")error.creationReason=info.reason;}error.httpStatus=res.status;throw error;}
 if((path==="/api/clients"||path==="/api/clients?archived=1")&&res.headers?.get?.("X-Commercial-Macs")==="linked"){
  const data=await res.json();data.linked=true;return data;
 }
 if((path==="/api/clients"||path==="/api/clients?archived=1")&&res.headers?.get?.("X-Commercial-Macs")==="unavailable"){
  const data=await res.json();data.partial=true;return data;
 }
 return res.status===204?null:res.json();
}
function previewTheme(){const hint=new URLSearchParams(location.search).get("panel");const previewRole=Object.hasOwn(titles,hint)?hint:"super_admin";$("roleTitle").textContent=titles[previewRole];document.title=titles[previewRole]+" • IVEPLAY";$("founderSetupLink").hidden=previewRole!=="super_admin";document.body.classList.toggle("master",hint==="master_revenda");document.body.classList.toggle("ultra",hint==="ultra_master");const logo=$("panelLogo");const file=({chef_master:"super-admin.png",ultra_master:"ultra-master.png",master_revenda:"master-revenda.png"})[hint]||"chef-fundador.png";logo.onload=()=>{if(!role)logo.hidden=false;};logo.onerror=()=>{logo.hidden=true;};logo.hidden=true;logo.src="/static/logos/"+file;}
previewTheme();
function reset(){$("setupRecoveryEmail")?.remove();recoveryInfo.textContent="";confirmFounder.onclick=null;confirmFounder.hidden=true;for(const d of document.querySelectorAll("dialog[data-recovery]"))d.close();$("panelPixSales")?.remove();window.iveAndroidExit?.();window.iveClearSellerCode?.();window.iveCloseRescue?.();window.iveCompact?.(null);$("apps").replaceChildren();$("appForm").reset();setPanelMenu(false);for(const d of document.querySelectorAll("dialog[data-payout],dialog[data-csv-report]"))d.close();linkedPanel=false;$("financeMetrics").replaceChildren();$("storeLink").replaceChildren();for(const id of ["activationChart","revenueChart","marginChart","clientChart","resellerChart"])$(id)?.remove();reloadFinance=null;financeVersion++;reloadMacs=null;clearNotificationInbox();$("mobileNotificationSettings")?.remove();closePanelHelp();window.clearPanelMessages?.();$("clients").replaceChildren();panelCustomerRows=[];panelCustomerActorId="";$("panels").replaceChildren();$("panelCustomerSearch").value="";for(const d of document.querySelectorAll("dialog.panel-customer-detail"))d.close();clearIptvOffer();clearPanelSale();clearWallet();operationalRows=[];if($("operationsForm"))$("operationsForm").reset();if($("revokeForm"))$("revokeForm").reset();$("panelLogo").hidden=true;$("panelLogo").removeAttribute("src");generation++;token="";role="";delete document.body.dataset.authenticatedRole;$("operationsSection").hidden=true;$("dashboard").hidden=true;$("login").hidden=false;$("roleTitle").textContent="ADMIN";previewTheme();$("roleSubtitle").textContent="Central administrativa";}
function element(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;}
function action(label,fn){const b=element("button",label);b.type="button";b.addEventListener("click",()=>run(fn));return b;}
async function run(fn){if(busy)return;busy=true;$("notice").textContent="";try{await fn();}catch(e){$("notice").textContent=e.message;}finally{busy=false;}}
const creationWarnings={
 username_format:["username","Use letras sem acentos, números, ponto, hífen, @ ou underline, sem espaços."],
 password_format:["password","A senha precisa ter de 8 a 512 caracteres."],
 username_unavailable:["username","Este usuário não está disponível. Escolha outro."],
 insufficient_credits:["initial_credits","Saldo insuficiente de créditos. Informe uma quantidade menor."],
 credits_format:["initial_credits","Informe um número inteiro de 0 a 1.000.000."],
 email_format:["email","Informe um e-mail válido."],
 phone_format:["whatsapp","Informe um WhatsApp válido com DDD (10 a 15 dígitos)."],
 contact_format:["full_name","Confira os dados de contato e seus limites de tamanho."],
 panel_format:["role","Confira a categoria, modalidade e validade."],
 plan_period:["days","A validade solicitada supera o período permitido pelo seu plano."]
};
function fieldWarning(field,message){
 const id=field.form.id+"-"+field.name+"-warning";
 let note=$(id);
 if(!note){note=element("small");note.id=id;note.className="field-warning";note.setAttribute("aria-live","polite");field.after(note);}
 note.textContent=message;note.hidden=!message;
 field.setAttribute("aria-invalid",message?"true":"false");
 const descriptions=(field.getAttribute("aria-describedby")||"").split(/\s+/).filter(Boolean).filter(x=>x!==id);
 if(message)descriptions.push(id);
 if(descriptions.length)field.setAttribute("aria-describedby",descriptions.join(" "));else field.removeAttribute("aria-describedby");
 field.setCustomValidity(message);
}
function checkAccountField(field){
 if(field.disabled){fieldWarning(field,"");return true;}
 const value=field.value,create=field.form.id==="panelForm";let warning="";
 if(field.required&&!value.trim())warning="Preencha este campo obrigatório.";
 else if(field.name==="username"&&value&&!/^[A-Za-z0-9_.@-]{1,80}$/.test(value.trim()))warning=creationWarnings.username_format[1];
 else if(create&&field.name==="password"&&(value.length<8||value.length>512))warning=creationWarnings.password_format[1];
 else if(field.name==="email"&&value.trim()&&(field.validity.typeMismatch||!/^\S+@[^\s@]+\.[^\s@]+$/.test(value.trim())))warning=creationWarnings.email_format[1];
 else if(field.name==="whatsapp"&&value.trim()&&(!/^[+0-9 ()-]+$/.test(value.trim())||!/^\d{10,15}$/.test(value.replace(/\D/g,""))))warning=creationWarnings.phone_format[1];
 else if(field.name==="initial_credits"&&(field.validity.badInput||!Number.isInteger(Number(value))||Number(value)<0||Number(value)>1000000))warning=creationWarnings.credits_format[1];
 fieldWarning(field,warning);return !warning;
}
for(const id of ["loginForm","panelForm"]){
 const f=$(id);
 for(const field of f.querySelectorAll("input:not([type=checkbox]),select")){
  field.addEventListener("input",()=>checkAccountField(field));
  field.addEventListener("blur",()=>checkAccountField(field));
  field.addEventListener("invalid",()=>checkAccountField(field));
 }
 f.addEventListener("reset",()=>{for(const field of f.querySelectorAll("input:not([type=checkbox]),select"))fieldWarning(field,"");});
}
function form(id,fn){$(id).addEventListener("submit",e=>{e.preventDefault();const f=e.currentTarget;run(()=>fn(Object.fromEntries(new FormData(f)),f));});}
function rows(id,items,render){const box=$(id);box.replaceChildren();if(!items.length)box.append(element("p","Nenhum registro disponível."));for(const item of items){const row=element("div",undefined,"entry");render(row,item);box.append(row);}}
let panelCustomerRows=[];
function panelCustomerStatus(p){
 if(p.status==="blocked")return "Bloqueado";
 if(p.status==="pending_email")return "E-mail pendente";
 if(p.status!=="active")return "Situação indisponível";
 const remaining=p.expires_at?Number(p.expires_at)-Date.now()/1000:null;
 if(remaining!==null&&remaining<=0)return "Vencido";
 if(p.mode==="monthly"&&remaining!==null){
  if(remaining<=86400)return "Renovação: vence em até 24 horas";
  if(remaining<=7*86400)return "Renovação: vence em até 7 dias";
 }
 return "Ativo";
}
let panelCustomerActorId="";
function panelRecovery(p=null,byMail=false){
 const g=generation,d=element("dialog"),f=element("form"),note=element("p","");
 d.className="panel-customer-detail";
 note.setAttribute("role","status");
 const close=element("button","Fechar"),send=element("button",byMail?"Enviar código por e-mail":p?"Gerar código":"Salvar nova senha");
 close.type="button";close.onclick=()=>d.close();send.type="submit";
 function field(name,title,type,autocomplete,min=1){
  const label=element("label",title),input=element("input");
  input.name=name;input.type=type;input.autocomplete=autocomplete;
  if(autocomplete==="one-time-code")input.inputMode="numeric";
  input.minLength=min;input.maxLength=512;input.required=true;
  input.autocapitalize="none";input.spellcheck=false;
  label.append(input);f.append(label);
 }
 if(p){
  f.append(element("h2","Recuperar acesso"),element("p",p.username),
   element("p","Confirme a identidade do cliente antes de repassar o código. Um novo código substitui o anterior. A senha atual continua válida até a troca."));
  if(byMail){
   f.replaceChildren(element("h2","Primeira recuperação por e-mail"),element("p",p.username+" • "+p.email),element("p","Confirme a identidade do titular. Quem receber o código poderá trocar a senha e vincular este e-mail à conta. Um novo código substitui o anterior."));
   field("confirm_email","Digite novamente o e-mail do titular","email","off");
  }
  field("current_password","Sua senha de administrador","password","current-password");
 }else{
  f.append(element("h2","Recuperar acesso à revenda"),element("p","Use o código fornecido pelo seu vendedor ou enviado a pedido dele. Se o recebeu por e-mail, esse endereço ficará vinculado à recuperação. A troca encerra as sessões anteriores."));
  field("username","Usuário","text","username");
  field("code","Código de 6 dígitos","text","one-time-code");
  field("password","Nova senha (mínimo de 8 caracteres)","password","new-password",8);
  field("confirm_password","Repita a nova senha","password","new-password",8);
 }
 f.append(note,send,close);d.append(f);document.body.append(d);
 let timer;
 d.onclose=()=>{clearTimeout(timer);f.reset();d.replaceChildren();d.remove();};
 f.onsubmit=async event=>{
  event.preventDefault();
  if(send.disabled||g!==generation)return;
  const data=Object.fromEntries(new FormData(f));
  if(byMail&&data.confirm_email.trim().toLowerCase()!==p.email.trim().toLowerCase()){note.textContent="O e-mail não confere com o contato da ficha.";return;}
  if(!p){
   data.username=data.username.trim();data.code=data.code.trim();
   if(data.password!==data.confirm_password){note.textContent="As senhas não conferem.";return;}
   if(data.password===data.code){note.textContent="Escolha uma senha diferente do código.";return;}
  }
  send.disabled=true;
  try{
   const result=await api(p?"/api/panels/"+encodeURIComponent(p.id)+"/access-code":"/api/session/recover-panel","POST",data);
   if(g!==generation||!d.open)return;
   f.reset();
   if(!p){
    $("loginForm").elements.username.value=data.username;
    $("loginForm").elements.password.value="";
    f.replaceChildren(element("p","Senha atualizada. Entre com a nova senha."),close);return;
   }
   if(byMail){
    f.replaceChildren(element("h2","Envio aceito pelo servidor de e-mail"),element("p","O titular tem 15 minutos para abrir Tenho um código de recuperação na entrada, informar o usuário "+p.username+", o código e a nova senha. Confira também o spam."),close);
    return;
   }
   const code=element("input"),label=element("label","Código de uso único • 15 minutos");
   code.value=result.code;code.readOnly=true;code.onclick=()=>code.select();label.append(code);
   const url=new URL("/admin",location.origin);url.searchParams.set("panel",p.role);
   const message="Para recuperar o painel IVEPLAY, abra "+url.href+" e toque em “Tenho um código de recuperação”.\nUsuário: "+result.username+"\nCódigo: "+result.code+"\nVálido por 15 minutos. Crie sua própria senha e não compartilhe o código.";
   const copy=element("button","Copiar instruções e código");copy.type="button";
   copy.onclick=async()=>{try{await navigator.clipboard.writeText(message);note.textContent="Copiado. Envie somente ao cliente confirmado.";}catch{code.select();note.textContent="Copie o código selecionado.";}};
   note.textContent="Envie somente ao cliente confirmado. Ao fechar, o código não poderá ser consultado novamente.";
   f.replaceChildren(element("h2",result.username),label,note,copy,close);
   timer=setTimeout(()=>{f.replaceChildren(element("p","Código expirado."),close);},900000);
  }catch(err){
   note.textContent=err.httpStatus===503?"O servidor de e-mail não aceitou o envio. Use Gerar código de recuperação para atendimento manual.":err.httpStatus===429?"Aguarde cinco minutos antes de tentar novamente.":byMail?"Confira sua senha e o endereço. O e-mail precisa estar livre e ser o mesmo da ficha.":p?"Não foi possível gerar o código. Confira sua senha e a situação do cliente.":"Confira o usuário, o código e a validade. Se necessário, solicite outro código.";
  }finally{send.disabled=false;}
 };
 d.showModal();
}
function resetPanelCustomerPassword(p){
 const g=generation,d=element("dialog"),f=element("form"),status=element("p","");
 d.classList.add("panel-customer-detail");
 f.append(element("h2","Redefinir senha"),element("p","Revendedor: "+p.username),element("p","As sessões anteriores serão encerradas."));
 for(const [name,label,min] of [["current_password","Sua senha de administrador",1],["new_password","Nova senha do revendedor (mínimo 8 caracteres)",8],["confirm_password","Confirmar nova senha",8]]){
  const l=element("label",label),i=element("input");i.type="password";i.name=name;i.required=true;i.minLength=min;i.maxLength=512;i.autocomplete=name==="current_password"?"current-password":"new-password";l.append(i);f.append(l);
 }
 const save=element("button","Redefinir senha"),cancel=element("button","Cancelar");
 save.type="submit";cancel.type="button";cancel.onclick=()=>d.close();status.setAttribute("role","status");
 f.append(status,save,cancel);d.append(f);document.body.append(d);
 d.addEventListener("close",()=>{f.reset();d.remove();},{once:true});
 d.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});
 f.onsubmit=async e=>{
  e.preventDefault();if(g!==generation||save.disabled)return;
  const data=Object.fromEntries(new FormData(f));
  if(data.new_password!==data.confirm_password){status.textContent="As novas senhas não coincidem.";return;}
  if(!confirm("Redefinir a senha deste revendedor e encerrar suas sessões?"))return;
  save.disabled=true;cancel.disabled=true;
  try{
   const result=await api("/api/panels/"+encodeURIComponent(p.id)+"/reset-password","POST",data);
   if(g!==generation||!d.open)return;
   if(result.ok!==true)throw Error("Redefinição não confirmada.");
   f.reset();status.textContent="Senha redefinida com sucesso.";save.hidden=true;cancel.textContent="Fechar";
  }catch(e){if(g===generation&&d.open)status.textContent=e.message;}
  finally{save.disabled=false;cancel.disabled=false;}
 };
 d.showModal();
}
function renewPanelCustomer(p){
 const g=generation,d=element("dialog"),f=element("form"),status=element("p","");
 d.classList.add("panel-customer-detail");
 f.append(element("h2","Renovar mensalidade"),element("p","Revendedor: "+p.username),element("p","Vencimento atual • "+date(p.expires_at)),element("p","A renovação acrescenta 30 dias ao vencimento ou, se o plano venceu, a partir de hoje. Confirme somente após receber a mensalidade."));
 const l=element("label","Valor recebido (R$)"),price=element("input");price.type="number";price.min="0.01";price.max="1000000";price.step="0.01";price.required=true;price.readOnly=true;price.value=founderMonthlyPanelPrices[p.role].toFixed(2);l.append(price);
 const save=element("button","Confirmar renovação"),cancel=element("button","Cancelar");
 save.type="submit";cancel.type="button";cancel.onclick=()=>d.close();status.setAttribute("role","status");
 f.append(l,status,save,cancel);d.append(f);document.body.append(d);
 d.addEventListener("close",()=>d.remove(),{once:true});
 d.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});
 let pending=null;
 f.onsubmit=async e=>{
  e.preventDefault();if(g!==generation||save.disabled||save.hidden)return;
  const cents=Math.round(Number(price.value)*100);
  if(!Number.isSafeInteger(cents)||cents<1||cents>100000000){status.textContent="Informe um valor válido.";return;}
  if(!pending){
   if(!confirm("Confirma que recebeu esta mensalidade?"))return;
   pending={monthly_price_cents:cents,request_id:requestId(),expected_expiry:p.expires_at};
   price.disabled=true;
  }
  save.disabled=true;cancel.disabled=true;
  try{
   const result=await api("/api/subscriptions/"+encodeURIComponent(p.id),"POST",pending);
   if(g!==generation||!d.open)return;
   if(result.ok!==true||!Number.isFinite(result.unlimited_until))throw Error("Renovação não confirmada.");
   save.hidden=true;cancel.textContent="Fechar";
   status.textContent="Renovação confirmada. Validade: "+date(result.unlimited_until);
   try{await refresh();}catch(_){status.textContent+=" Atualize a lista para consultar a nova validade.";}
  }catch(e){if(g===generation&&d.open)if(e.httpStatus===409){
    save.hidden=true;cancel.textContent="Fechar";
    status.textContent="Renovação recusada. Atualize o painel e confira o vencimento do cliente e a validade do plano superior.";
   }else status.textContent=e.message+" Confira a situação antes de iniciar outra operação. Você pode tentar novamente nesta janela.";}
  finally{save.disabled=false;cancel.disabled=false;}
 };
 d.showModal();
}
function editPanelCustomerContact(p){
 const g=generation,d=element("dialog"),f=element("form"),status=element("p","");
 d.classList.add("panel-customer-detail");
 f.append(element("h2","Editar informações"));
 const fields={};
 for(const [key,label,type,limit] of [["full_name","Nome completo (opcional)","text",120],["email","E-mail de contato (opcional)","email",254],["whatsapp","WhatsApp (opcional)","tel",32]]){
  const l=element("label",label),i=element("input");i.type=type;i.maxLength=limit;i.value=p[key]||"";l.append(i);f.append(l);fields[key]=i;
 }
 const save=element("button","Salvar"),cancel=element("button","Fechar");save.type="submit";cancel.type="button";cancel.onclick=()=>d.close();status.setAttribute("role","status");f.append(status,save,cancel);d.append(f);document.body.append(d);
 d.addEventListener("close",()=>d.remove(),{once:true});d.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});
 f.onsubmit=async e=>{
  e.preventDefault();if(g!==generation||save.disabled)return;
  save.disabled=true;cancel.disabled=true;
  try{
   await api("/api/panels/"+encodeURIComponent(p.id)+"/contact","PUT",Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value.trim()])));
   if(g!==generation)return;
   status.textContent="Informações salvas.";
   try{await refresh();}catch(_){status.textContent="Informações salvas. Atualize a lista.";}
  }catch(e){if(g===generation)status.textContent=e.message;}
  finally{save.disabled=false;cancel.disabled=false;}
 };
 d.showModal();
}
function showPanelCustomer(p){
 const g=generation,d=element("dialog"),close=element("button","Fechar"),status=element("p","");
 close.type="button";close.onclick=()=>d.close();
 d.classList.add("panel-customer-detail");
 d.append(element("h2",p.username),element("p",titles[p.role]||p.role),element("p","Situação: "+panelCustomerStatus(p)));
 for(const [label,value] of [["Usuário de login",p.username],["Nome",p.full_name],["E-mail",p.email],["WhatsApp",p.whatsapp],["Modalidade",p.mode==="credits"?"Por créditos":p.mode==="monthly"?"Mensalidade":"Não registrada"],["Validade própria",p.expires_at?date(p.expires_at):"Sem vencimento próprio"]]){
  d.append(element("small",label),element("p",value||"Não informado"));
 }
 const url=new URL("/admin",location.origin);url.searchParams.set("panel",p.role);
 const link=element("a","Abrir página de login");link.href=url.href;link.target="_blank";link.rel="noopener noreferrer";
 d.append(link,action("Copiar link de login",async()=>{if(g===generation){await navigator.clipboard.writeText(url.href);status.textContent="Link copiado. Entre com o usuário e a senha do cliente.";}}));
 d.append(element("p","O link abre a tela de login. Confira o usuário preenchido pelo Google antes de entrar. Para um novo comprador, gere um link de cadastro e pagamento na Central de vendas."));
 if(p.parent_id===panelCustomerActorId){const share=whatsappSaleLink(url.href,"Olá! Segue seu acesso ao painel "+(titles[p.role]||"IVEPLAY")+". Use seus dados cadastrados para entrar.",p.whatsapp);share.textContent=whatsappNumber(p.whatsapp)?"Abrir WhatsApp do cliente com o link de login":"Escolher contato para enviar o link de login";d.append(share);}
 if(p.parent_id===panelCustomerActorId){d.append(action("Editar informações",()=>{if(g===generation){d.close();editPanelCustomerContact(p);}}));}
 if(p.parent_id===panelCustomerActorId&&p.email_verified!==false&&(p.status==="active"||p.status==="blocked")){
  if(p.status==="active"&&p.has_recovery_email===false){
   d.append(element("p",p.email?"O e-mail de contato ainda não está vinculado à recuperação.":"Para enviar o primeiro código, cadastre o e-mail do titular em Editar informações."));
   if(p.email)d.append(action("Enviar primeiro código por e-mail",()=>{if(g===generation)panelRecovery(p,true);}));
  }
  if(p.status==="active")d.append(action("Gerar código de recuperação",()=>{if(g===generation)panelRecovery(p);}));
  d.append(action("Redefinir senha",()=>{if(g===generation)resetPanelCustomerPassword(p);}));
 }
 if(p.parent_id===panelCustomerActorId&&p.mode==="monthly"&&p.status==="active"&&p.email_verified!==false){
  d.append(action("Renovar mensalidade",()=>{if(g===generation){d.close();renewPanelCustomer(p);}}));
  const reminder=action("🔔 Enviar aviso de vencimento",async()=>{
   if(g!==generation||reminder.disabled||!confirm("Enviar aviso de vencimento para este cliente?"))return;
   reminder.disabled=true;
   try{
    const result=await api("/api/panels/"+encodeURIComponent(p.id)+"/expiry-notice","POST",{confirm:"EXPIRY_NOTICE"});
    if(g!==generation||!d.open)return;
    if(result.ok!==true)throw Error("Envio não confirmado.");
    status.textContent=result.duplicate?"Este aviso já foi registrado hoje.":result.sent>0?"Aviso registrado e aceito pelo serviço de notificações.":"Aviso registrado na central; envio ao celular não confirmado.";
   }catch(e){if(g===generation&&d.open)status.textContent=e.message;}
   finally{reminder.disabled=false;}
  });
  d.append(reminder);
 }
 if(p.status==="active"||p.status==="blocked"){
  d.append(action(p.status==="blocked"?"Desbloquear":"Bloquear acesso",async()=>{
   if(g!==generation||!confirm("Alterar situação deste painel?"))return;
   try{await api("/api/panels/"+encodeURIComponent(p.id),"PATCH",{status:p.status==="blocked"?"active":"blocked"});if(g===generation){d.close();await refresh();}}
   catch(e){status.textContent=e.message;}
  }));
 }
 if(p.parent_id===panelCustomerActorId){const remove=action("Excluir cliente de painel",async()=>{if(g!==generation||!confirm("Excluir este cliente de painel e revogar seu acesso? O histórico será preservado."))return;try{const result=await api("/api/panels/"+encodeURIComponent(p.id),"DELETE");if(result.ok!==true)throw Error("Exclusão não confirmada.");if(g===generation){d.close();await refresh();$("notice").textContent="Cliente de painel excluído.";}}catch(e){status.textContent=e.httpStatus===409?"Este painel possui clientes, revendas ou saldo. Resolva essas pendências antes de excluir.":e.message;}});remove.style.cssText="background:#9b2323;color:white;border-color:#c44343";d.append(remove);}
 d.append(status,close);document.body.append(d);
 d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();
}
function renderPanelCustomers(items){
 panelCustomerRows=items;
 const q=$("panelCustomerSearch").value.trim().toLocaleLowerCase("pt-BR");
 const filtered=items.filter(p=>[p.username,p.full_name,titles[p.role]].some(v=>String(v||"").toLocaleLowerCase("pt-BR").includes(q)));
 rows("panels",filtered,(row,p)=>{
  const summary=element("button",undefined,"customer-tile");summary.type="button";summary.append(element("span","♙","customer-tile-icon"),element("strong",p.full_name||p.username),element("span",panelCustomerStatus(p),"customer-tile-status"),element("small",(titles[p.role]||"Revendedor")+(p.expires_at?" • "+date(p.expires_at):"")+" • Abrir ficha"));summary.onclick=()=>showPanelCustomer(p);row.append(summary);
 });
}
$("panelCustomerSearch").addEventListener("input",()=>renderPanelCustomers(panelCustomerRows));
function options(id,items){const el=$(id),prev=el.value;el.replaceChildren();for(const item of items){const o=element("option",item.username);o.value=item.id;el.append(o);}if(items.some(i=>i.id===prev))el.value=prev;}
function metric(label,value,symbol="◈",view){const m=element(view?"button":"div",undefined,"metric");if(view){m.type="button";m.onclick=()=>openPanelView(view);m.setAttribute("aria-label",label+" — abrir detalhes");}m.append(element("span",symbol,"metric-icon"),element("small",label),element("strong",value));return m;}
// Unprefixed local contacts include the Brazilian DDD. Keep explicit country codes.
function whatsappNumber(value){
 const raw=String(value||"").trim();
 if(!/^\+?[\d ().-]+$/.test(raw))return "";
 let digits=raw.replace(/\D/g,"");
 if(!raw.startsWith("+")&&/^[1-9]\d{9,10}$/.test(digits))digits="55"+digits;
 return /^[1-9]\d{9,14}$/.test(digits)?digits:"";
}
function whatsappSaleLink(url,message,phone){const a=element("a","Enviar por WhatsApp");a.href="https://wa.me/"+whatsappNumber(phone)+"?text="+encodeURIComponent([message,url].filter(Boolean).join(" "));a.target=/; wv\)/i.test(navigator.userAgent)?"_self":"_blank";a.rel="noopener noreferrer";a.className="whatsapp-sale-link";a.style.cssText="display:inline-flex;align-items:center;justify-content:center;gap:8px;background:#25D366;color:#102d1b;font-weight:700;padding:12px;border-radius:10px;text-decoration:none;margin:4px 0";return a;}
async function copy(value){await navigator.clipboard.writeText(value);$("notice").textContent="Copiado.";}
const editions=[
 ["original","Original","1.0.7","ive","Ativação por MAC e QR Code.","com.ive.play.originalpilot"],
 ["pro","PRO","1.0.9","pro","Tema verde para suas listas.","com.ive.play.pro"],
 ["premium","Premium","1.0.7","premium","Tema vermelho e acesso por MAC.","com.ive.play.premium"],
 ["ultra_hd","Ultra HD","1.0.7","ultra","Interface dourada com tema de fé.","com.ive.play.ultrahd"]
];
function renderCatalog(records){
 const founder=role==="super_admin", remaining=records.slice(), apps=[];
 for(const [id,title,version,art,description,pkg] of editions){
  const index=remaining.findIndex(r=>r.id===id);
  const saved=index>=0?remaining.splice(index,1)[0]:null;
  if(!saved)continue;
  apps.push({id,name:"IVEPLAY "+title,version,...saved,art,description,pkg,proposed:!saved});
 }
 apps.push(...remaining);
 rows("apps",apps,(row,a)=>{
  row.classList.add("catalog-card");row.dataset.short=a.name;
  const cover=element("div",undefined,"cover "+(a.art||"")),body=element("div",undefined,"catalog-body");
  row.append(cover,body);
  if(a.art){
   for(const [suffix,cls] of [["-bg","cover-bg"],["","cover-icon"]]){
    const img=element("img",undefined,cls);img.alt="";img.loading="lazy";img.src="/static/catalog/"+a.art+suffix+".webp";cover.append(img);
   }
  }else cover.append(element("span","IVEPLAY"));
  const info=element("div");
  info.append(element("span","Android"+(a.version?" · v"+a.version:""),"platform"),element("h3",a.name));
  body.append(info,element("p",a.description||"Aplicativo para Android."));
  const screens=a.gallery?.length?a.gallery:a.art?["Início","TV ao vivo","Filmes","Séries"].map((label,i)=>({label,url:"/static/catalog/"+a.art+"-"+i+".webp"})):[];
  if(screens.length)body.append(window.iveGallery(screens,a.name));
  const code=element("div",undefined,"codebox");code.append(element("small","Código Downloader"));
  if(a.downloader_code){
   const button=action(a.downloader_code+"  ⧉",()=>copy(a.downloader_code));
   button.setAttribute("aria-label","Copiar código "+a.downloader_code);code.append(button);
  }else code.append(element("small","Ainda sem código"));
  body.append(code);
  if(a.download_url&&/^https:\/\//i.test(a.download_url)&&(a.published||founder)){
   const release=a.release_url===a.download_url+"?v="+a.version;
   const url=a.download_url;
   const link=element("a",release?"↓  Baixar versão "+a.version:"↓  Baixar aplicativo","download");
   link.href=url;link.target="_blank";link.rel="noopener noreferrer";
   const share=element("div",undefined,"share-links");body.append(link,share);
   const copyLink=async()=>{
    try{await copy(url);}catch{
     if(share.nextElementSibling?.tagName==="INPUT"){share.nextElementSibling.select();return;}
     const field=element("input");field.readOnly=true;field.value=url;
     field.setAttribute("aria-label","Link para abrir no Chrome");field.onclick=()=>field.select();
     share.after(field);field.focus();field.select();
     $("notice").textContent="Copie o endereço e abra no Chrome.";
    }
   };
   share.append(action("Copiar link",copyLink),action("Enviar",()=>navigator.share?navigator.share({title:a.name,url}):copyLink()));
   if(release)body.append(element("small","Escolha Atualizar para manter o MAC. Em Informações do app, confira se aparece a versão "+a.version+"."));
  }else body.append(element("small","Download pendente"));
  const details=element("details");details.append(element("summary","Detalhes e instalação"));
  if(a.pkg)details.append(element("p","Pacote de referência · "+a.pkg));
  details.append(element("p","Abra o APK em Downloads. Para atualizar, mantenha o app instalado. Se houver conflito, procure o suporte antes de desinstalar."));
  body.append(details);
  if(founder){
   const tools=element("div",undefined,"management");
   tools.append(element("small",a.published?"Publicado":"Rascunho · Só fundador"));
   tools.append(action("Editar",()=>{
    window.iveReveal?.("appForm");const f=$("appForm");for(const k of ["id","name","version","download_url","downloader_code"])f.elements[k].value=a[k]||"";
    f.elements.published.checked=!!a.published;f.scrollIntoView({behavior:"smooth"});f.elements.name.focus({preventScroll:true});
   }));
   if(!a.art||a.gallery?.length)tools.append(action("Editar galeria",()=>openGalleryEditor(a)));
   body.append(tools);
  }
 });
}
async function catalog(){
 const g=generation;const apps=await api(role==="super_admin"?"/api/admin/apps":"/api/apps");if(g!==generation)return;
 renderCatalog(apps);window.iveRefreshMenu?.();
}
// Public URL only. Never copy an installation ticket or an authenticated checkout URL.
const founderPortal="https://iveplay-painel-homologacao.onrender.com/commercial-activation";
const founderPortalPng="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAcIAAAHCCAAAAABZc5aZAAAFQ0lEQVR42u3dQVLDMBAEQP//0+EDFHgzIwWjniNgRVaLy9RSXC95eC5HgFAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQCkKEglAQyhLCq5Lv1rv7GT/var7K3a/9vPKOs0KIECFChAgRIkSIECFChAgRIvzt5ZJnk+8m6yXX5FNnhRAhQoQIESJEiBAhQoQIESJE2KqydtR5ndovKdi2nBVChAgRIkSIECFChAgRIkSIEGF91CkZNFpXeSVDVAgRIkSIECFChAgRIkSIECFChH+VcA4y31/nic7KCBEiRIgQIUKECBEiRIgQIUKELcJ1/HPg5InkOnUYECJEiBAhQoQIESJEiBAhQoQI7y+dJCndnvi1zlkhRIgQIUKECBEiRIgQIUKECBH2kww43a282tVY58jrJ4kQIUKECBEiRIgQIUKECBEiPILw7lbXFU7zY5sPOHX42ysjRIgQIUKECBEiRIgQIUKECBG2Cqz5yvNxqvnxdmiSX4GkpkOIECFChAgRIkSIECFChAgRnks4Z7h7WHvX21EjvpYFIUKECBEiRIgQIUKECBEiRIjwnVefr9Iu9ubA7Z/rUCNEiBAhQoQIESJEiBAhQoQIzyBsb3VeR+0dYUouZfuNECJEiBAhQoQIESJEiBAhQoQI38Hs1FudJEXhugv4qgQhQoQIESJEiBAhQoQIESJEeAZhm2ZdRTVHmh90Upy1MREiRIgQIUKECBEiRIgQIUKEZxAmrEnN9Pk67+4TyRXbPP6EECFChAgRIkSIECFChAgRInwg4bw4Sw66M7i0bqfzWq0NhxAhQoQIESJEiBAhQoQIESJE2DrU5Dg6R9ku4ua7QogQIUKECBEiRIgQIUKECBEibBGuGzRK6rIdFV9nBwgRIkSIECFChAgRIkSIECFChO8Qdkq3+SqddGq/9kVFiBAhQoQIESJEiBAhQoQIESIMi5/yUXbKrzbmfOXkQiNEiBAhQoQIESJEiBAhQoQIzyXsVGNz9PmVWMeQIP2b8SeECBEiRIgQIUKECBEiRIgQ4ccJ726mc9Cdwq7DmpR9yZ4RIkSIECFChAgRIkSIECFChAjfqdDa1VNC3b5snb10MBEiRIgQIUKECBEiRIgQIUKEZxAm40XrMNftoD06NWdFiBAhQoQIESJEiBAhQoQIESLMSqjO5dhbZbUruXaZhhAhQoQIESJEiBAhQoQIESI8l3C+rXk6hMnl2DuKhRAhQoQIESJEiBAhQoQIESJE2P/jtGRsKPncHcfb3j1ChAgRIkSIECFChAgRIkSIEOFrywd3RpPatdqOQah1b44QIUKECBEiRIgQIUKECBEiPI2wnc6hdg5h/hkJdVIKIkSIECFChAgRIkSIECFChAjPJbwqSTbdHrZqX6Jkp9EvA0KECBEiRIgQIUKECBEiRIjwMMJObZWUUMmY1Hwgqf1unSoQIUKECBEiRIgQIUKECBEiRIgw+2dWSTXW4S/VW8uCECFChAgRIkSIECFChAgRIkS4krADNz/epPLqFID1sTCECBEiRIgQIUKECBEiRIgQIcKIMHli75BS+8qWKj6ECBEiRIgQIUKECBEiRIgQ4bGEnWeTGiwptfZWgfOqDSFChAgRIkSIECFChAgRIkSIsFU9JUNAncNK3qNT2M33ghAhQoQIESJEiBAhQoQIESJEKE8IQoSCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUBAiFISCUEb5Ak3nVtS4NTFmAAAAAElFTkSuQmCC";
async function showStoreQr(){
 const g=generation;
 const founder=role==="super_admin"||linkedPanel;
 const response=founder?await fetch(founderPortalPng):await fetch("/api/storefront/qr",{cache:"no-store",headers:{Authorization:"Bearer "+token}});
 if(!response.ok)throw Error("Não foi possível gerar o QR Code. Verifique se a oferta está publicada e se o portal oficial foi configurado.");
 if(!(response.headers.get("Content-Type")||"").startsWith("image/png"))throw Error("Resposta de QR Code inválida.");
 const blob=await response.blob();
 if(g!==generation)return;
 const objectUrl=URL.createObjectURL(blob);
 const d=element("dialog"),img=element("img"),link=element("a","Salvar QR Code"),close=element("button","Fechar");
 img.src=objectUrl;img.alt=founder?"QR Code do portal de ativação IVEPLAY":"QR Code do portal individual de ativação";img.style.cssText="display:block;width:260px;max-width:100%;margin:12px auto";
 link.href=objectUrl;link.download="iveplay-portal.png";close.type="button";close.onclick=()=>d.close();
 d.append(element("h2","QR Code de divulgação"),element("p",founder?"Este QR abre o portal. Para identificar o MAC, inicie a ativação no aplicativo.":"Este código abre seu portal de ativação. Não é um código de pagamento Pix."),img,link,close);
 d.addEventListener("close",()=>{URL.revokeObjectURL(objectUrl);d.remove();},{once:true});
 document.body.append(d);d.showModal();
}
let notificationTimer=null, notificationDialog=null, notificationRegistrationCleanup=null;
function clearNotificationInbox(){
 notificationRegistrationCleanup?.();notificationRegistrationCleanup=null;
 clearInterval(notificationTimer);notificationTimer=null;
 if(notificationDialog?.open)notificationDialog.close();
 notificationDialog=null;$("notificationBell")?.remove();window.setPanelMessageUnread?.(0);
}
function setupNotificationInbox(){
 clearNotificationInbox();if(!token)return;
 const g=generation, bell=element("button","🔔 Notificações");
 bell.id="notificationBell";bell.type="button";bell.setAttribute("aria-label","Notificações");
 const toolbar=$("panelMenu").parentElement;toolbar.insertBefore(bell,$("logout"));
 let items=[];
 const load=async()=>{const out=await api("/api/notifications/inbox");if(g!==generation)return false;if(!Array.isArray(out.items)||out.items.length>50||!Number.isSafeInteger(out.unread_recent))throw Error("Resposta inválida.");items=out.items;window.setPanelMessageUnread?.(items.filter(row=>!row.read&&(row.category==="messages"||row.title==="Nova mensagem")).length);bell.textContent="🔔"+(out.unread_recent?" "+out.unread_recent:"");bell.setAttribute("aria-label","Notificações: "+out.unread_recent+" não lidas entre as últimas 50");return true;};
 const poll=()=>{if(g===generation&&!document.hidden)load().catch(()=>{if(g===generation)bell.title="Consulta temporariamente indisponível";});};
 bell.onclick=async()=>{if(g!==generation||notificationDialog?.open)return;const d=element("dialog"),list=element("div"),status=element("p","Consultando..."),close=element("button","Sair");
  d.className="panel-customer-detail inbox-modal";list.className="inbox-list";
  const bar=element("div",undefined,"inbox-bar"),mark=element("button","Marcar como lido");
  mark.type="button";mark.disabled=true;bar.append(mark,close);
  const phone=element("button","Notificações no celular");
  phone.type="button";phone.onclick=()=>{d.close();openPanelView("settingsSection");window.iveReveal?.("mobileNotificationSettings");$("mobileNotificationSettings")?.scrollIntoView({block:"start"});};
  notificationDialog=d;close.type="button";close.onclick=()=>d.close();d.append(element("h2","Notificações"),bar,phone,status,list);document.body.append(d);d.addEventListener("close",()=>{d.remove();if(notificationDialog===d)notificationDialog=null;},{once:true});d.showModal();
  try{if(!await load()||!d.open)return;status.textContent="Últimas 50 notificações.";if(!items.length)list.append(element("p","Nenhuma notificação recebida."));
   for(const row of items){const box=element("div",undefined,"entry");box.append(element("strong",(row.read?"":"● ")+String(row.title)),element("p",String(row.body)),element("small",date(row.created_at)));if(/^(stream|review|delivered)_/.test(row.id)){const go=element("button","Ver pedidos");go.onclick=()=>{d.close();window.ivePending?.(row.id.startsWith("delivered_"));};box.append(go);}if(row.category==="messages"||row.title==="Nova mensagem"){const open=element("button","Abrir chat");open.type="button";open.onclick=async()=>{if(g!==generation)return;d.close();window.openNotificationChat?.(typeof row.peer_id==="string"?row.peer_id:"");if(!row.read){try{await api("/api/notifications/read","POST",{ids:[row.id]});if(g===generation)await load();}catch{}}};box.append(open);}list.append(box);}
   const unread=items.filter(row=>!row.read).map(row=>row.id);mark.disabled=!unread.length;
   mark.onclick=async()=>{
    if(g!==generation||!d.open||mark.disabled)return;
    mark.disabled=true;
    try{await api("/api/notifications/read","POST",{ids:unread});if(g===generation){await load();if(d.open)d.close();}}
    catch(e){if(g===generation&&d.open){status.textContent=e.message;mark.disabled=false;}}
   };
  }catch(e){if(g===generation&&d.open)status.textContent=e.message;}
 };
 poll();notificationTimer=setInterval(poll,15000);
}
async function setupNotificationPreferences(){
 notificationRegistrationCleanup?.();notificationRegistrationCleanup=null;
 const old=$("mobileNotificationSettings");if(old)old.remove();
 if(!token)return;
 const g=generation, section=element("section");section.id="mobileNotificationSettings";
 const status=element("p","Carregando preferências...");status.setAttribute("role","status");
 const f=element("form"), labels={messages:"Mensagens de vendedores e administradores",pix:"PIX recebido",sales:"Novas vendas e pedidos, incluindo testes de canais",customers:"Novos clientes e aparelhos em teste",renewals:"Avisos de renovação",withdrawals:"Saques realizados",activations:"Ativações de MAC",credits:"Créditos recebidos"};
 const fields={};
 const field=(label)=>{const l=element("label"),i=element("input");i.type="checkbox";i.style.width="auto";l.append(i,document.createTextNode(" "+label));f.append(l);return i;};
 const enabled=field("Ativar notificações no celular");
 for(const [k,label] of Object.entries(labels))fields[k]=field(label);
 const save=element("button","Salvar preferências");save.type="submit";save.disabled=true;f.append(save);
 if(window.iveAndroidSetup){
  notificationRegistrationCleanup=window.iveAndroidSetup({section,form:f,save,enabled,fields,status,g});
  return;
 }
 const reseller=["chef_master","ultra_master","master_revenda"].includes(role);
 const device=element("button","Autorizar avisos por 90 dias");device.type="button";device.disabled=true;
 const deviceStatus=element("p","Ative os avisos e salve as preferências para autorizar este aparelho.");deviceStatus.setAttribute("role","status");
 const sync=()=>{for(const i of Object.values(fields))i.disabled=!enabled.checked;device.disabled=(!savedEnabled&&!reseller)||!enabled.checked||save.disabled||registering;
   if(reseller&&browserMissing())device.textContent=nativeChrome?"Autorizar pelo Chrome":"Copiar endereço para o Chrome";
   else if(reseller&&!validUntil)device.textContent=savedEnabled?"Autorizar avisos por 90 dias":"Salvar e autorizar avisos por 90 dias";
 };
 enabled.onchange=sync;
 let registering=false, savedEnabled=false, lastRegistration=0, validUntil=0, lastCheck=0, inspection=0;
 const phoneStatus=element("p");phoneStatus.setAttribute("role","status");
 const expiryText=value=>new Date(value*1000).toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"});
 const warning=element("button");warning.type="button";warning.hidden=true;warning.className="phone-warning";
 warning.onclick=()=>{
  if(g!==generation)return;
  openPanelView("settingsSection");window.iveReveal?.("mobileNotificationSettings");section.scrollIntoView({block:"start"});};
 if(!reseller)$("top").after(warning);
 const inspectPhone=async()=>{
  if(g!==generation)return;
  const checkNumber=++inspection;
  if(reseller&&!savedEnabled){
   validUntil=0;
   phoneStatus.textContent="Avisos desligados. Escolha as categorias e autorize apenas no seu celular.";
   return;
  }
  try{
   const details=await api(role==="super_admin"?"/api/founder/notifications/status":"/api/notifications/status");
   if(g!==generation||checkNumber!==inspection)return;
   let message;
   if(!savedEnabled)message="Avisos desligados. Ative e salve as preferências.";
   else if(!details.ready)message="Envio indisponível no servidor. Consulte a Central de Socorro.";
   else if(!details.devices)message=details.reasons?.some(r=>/expired|revoked/.test(r))?
    "A autorização venceu ou a sessão foi encerrada. Entre no Chrome e autorize o celular novamente.":
    "Nenhum celular com autorização válida. Autorize este aparelho no Chrome.";
   else if(details.current_until)message="Este navegador está cadastrado até "+expiryText(details.current_until)+".";
   else message="Há um navegador autorizado até "+expiryText(details.expires_at)+". Confira se é o Chrome deste celular.";
   phoneStatus.textContent=message;
   const end=details.current_until||details.expires_at||0;
   warning.hidden=!savedEnabled||!!(details.ready&&details.devices&&end*1000-Date.now()>7*86400000);
   if(!warning.hidden)warning.textContent=!details.ready?"Avisos indisponíveis • Ver detalhes":
    !details.devices?"Celular sem avisos • Autorizar":"Avisos até "+expiryText(end)+" • Renovar";
  }catch{if(g===generation&&checkNumber===inspection)phoneStatus.textContent="Não foi possível confirmar a autorização no servidor.";}
 };

 const phoneURL=location.origin+"/admin?panel="+encodeURIComponent(role)+"&authorize=phone";
 const nativeChrome=/IVEPLAYFounderNative\/1\.4\b/.test(navigator.userAgent);
 const founder13=/IVEPLAYFounderNative\/1\.3\b/.test(navigator.userAgent);
 const browserMissing=()=>founder13||!window.isSecureContext||!("Notification" in window)||!("serviceWorker" in navigator)||!("PushManager" in window);
 const phoneHelp=element("input");phoneHelp.readOnly=true;phoneHelp.value=phoneURL;phoneHelp.setAttribute("aria-label","Endereço para abrir no Chrome");phoneHelp.hidden=true;
 phoneHelp.onclick=()=>phoneHelp.select();
 const renewDevice=async(interactive=false)=>{if(g!==generation||(!savedEnabled&&!(interactive&&reseller&&enabled.checked))||registering||(!interactive&&Date.now()-lastRegistration<300000))return;if(browserMissing()){
   device.textContent=nativeChrome?"Autorizar pelo Chrome":"Copiar endereço para o Chrome";
   phoneHelp.hidden=nativeChrome;
   deviceStatus.textContent=nativeChrome?"O Chrome abrirá o painel. Entre e autorize os avisos.":"Este aplicativo usa um navegador interno. Abra o endereço no Chrome, entre no painel e autorize o aparelho.";
   if(interactive){
    if(nativeChrome){location.assign(phoneURL);return;}
    try{await navigator.clipboard.writeText(phoneURL);deviceStatus.textContent="Endereço copiado. Cole na barra do Chrome, entre no painel e autorize os avisos.";}
    catch{phoneHelp.focus();phoneHelp.select();deviceStatus.textContent="Copie o endereço selecionado e cole na barra do Chrome.";}
   }
   return;
  }
  if(!interactive&&(!("Notification" in window)||Notification.permission!=="granted")){
    deviceStatus.textContent=!("Notification" in window)?"Abra o painel no Chrome para autorizar avisos.":Notification.permission==="denied"?"Avisos bloqueados. Permita notificações deste site no Chrome e nas configurações do Android.":"Toque no botão de autorização e permita os avisos do site.";
    return;
   }
   const firstConsent=reseller&&interactive&&!savedEnabled;
   registering=true;device.disabled=true;
   if(firstConsent)save.disabled=true;
   try{
    if(!window.isSecureContext||!("Notification" in window)||!("serviceWorker" in navigator)||!("PushManager" in window))throw Error("Use o Chrome para autorizar o aparelho.");
    const permission=interactive?await Notification.requestPermission():Notification.permission;
    if(g!==generation)return;
    if(permission!=="granted")throw Error("Autorize as notificações deste site no Chrome e nas configurações do Android.");
    if(firstConsent){
     if(!enabled.checked)return;
     const prefs=await api("/api/notifications/preferences","PUT",{enabled:true,categories:Object.fromEntries(Object.entries(fields).map(([k,i])=>[k,i.checked]))});
     if(g!==generation)return;
     if(!prefs.enabled)throw Error("Não foi possível ativar os avisos.");
     savedEnabled=true;device.textContent="Autorizar avisos por 90 dias";status.textContent="Preferências salvas.";
     void inspectPhone();
    }
    let reg=await navigator.serviceWorker.getRegistration("/admin");
    if(!reg?.active)reg=await Promise.race([navigator.serviceWorker.ready,new Promise(resolve=>setTimeout(()=>resolve(null),8000))]);
    if(g!==generation)return;
    if(!reg?.active)throw Error("Abra o painel novamente para iniciar as notificações.");
    const settings=await api("/api/notifications/web-config");
    if(g!==generation)return;
    if(!settings.ready){deviceStatus.textContent="A permissão foi concedida, mas falta a conexão do servidor com o Firebase.";return;}
    const sdk=await import("https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js");
    const fcm=await import("https://www.gstatic.com/firebasejs/11.10.0/firebase-messaging.js");
    if(g!==generation)return;
    if(!await fcm.isSupported())throw Error("Use o Chrome atualizado para receber avisos.");
    if(g!==generation)return;
    const name="iveplay-notifications";
    const app=sdk.getApps().find(a=>a.name===name)||sdk.initializeApp(settings.config,name);
    const messaging=fcm.getMessaging(app);
    const deviceToken=await fcm.getToken(messaging,{vapidKey:settings.vapidKey,serviceWorkerRegistration:reg});
    if(g!==generation)return;
    if(!deviceToken)throw Error("Não foi possível obter o registro do aparelho.");
    const personal=interactive;
    const result=await api("/api/notifications/device","PUT",personal?{token:deviceToken,push_days:90}:{token:deviceToken});
    if(g!==generation)return;
    lastRegistration=Date.now();validUntil=result.expires_at||0;
    device.textContent=result.push_only?"Renovar avisos por 90 dias":"Autorizar avisos por 90 dias";
    deviceStatus.textContent=result.push_only?
       "Avisos autorizados por 90 dias. Pode fechar a aba. Ao tocar em Sair, os avisos param.":
       "Os avisos duram até o fim da sessão. Para continuar recebendo depois, autorize por 90 dias.";
    await inspectPhone();
   }catch(e){
    if(g===generation)deviceStatus.textContent=e.httpStatus===409?"Este navegador está vinculado a outro painel ou os avisos estão desligados.":e.message;
   }finally{registering=false;if(firstConsent)save.disabled=false;if(g===generation)sync();}
 };
 device.onclick=()=>renewDevice(true);
 const controller=new AbortController();
 const refreshDevice=()=>{
   if(g!==generation||document.hidden)return;
   if(validUntil&&Date.now()>=validUntil*1000){
    {warning.hidden=false;warning.textContent="Confira a autorização dos avisos";}
    phoneStatus.textContent="Autorização vencida. Entre novamente no Chrome para continuar recebendo.";
    return;
   }
   if(browserMissing()){void inspectPhone();return;}
   void renewDevice();
 };
 window.addEventListener("online",refreshDevice,{signal:controller.signal});
 window.addEventListener("pageshow",refreshDevice,{signal:controller.signal});
 window.addEventListener("focus",refreshDevice,{signal:controller.signal});
 document.addEventListener("visibilitychange",refreshDevice,{signal:controller.signal});
 const leaseTimer=setInterval(refreshDevice,30*60*1000);
 notificationRegistrationCleanup=()=>{controller.abort();clearInterval(leaseTimer);warning.remove();};
 const instructions=reseller
  ?(browserMissing()?"Abra o endereço no Chrome do seu celular e entre na sua conta para autorizar os avisos.":"Marque Ativar notificações no celular, escolha os avisos e toque no botão de autorização por 90 dias. Permita as notificações no Chrome. Ao sair da conta, os avisos param.")
  :founder13
  ?"O Chef Fundador 1.3 usa o Chrome para avisar com o painel fechado. Salve suas preferências e abra o link no Chrome."
  :"Escolha os avisos e salve. No seu celular, toque em Autorizar avisos por 90 dias e permita as notificações do Chrome. Ao sair da conta, a autorização termina.";
 section.append(element("h3","🔔 Notificações no celular"),phoneStatus,element("p",instructions));
 if(browserMissing()&&role==="super_admin"){
  const open=element("a","Abrir autorização no navegador");
  open.href="/avisos-celular";open.className="phone-authorize";section.append(open);
 }
 section.append(f);
 if(!browserMissing())section.append(element("small","Somente avisos. O acesso ao painel mantém a validade original. Abra o painel neste Chrome antes dos 90 dias para renovar automaticamente."));
 section.append(device,deviceStatus,phoneHelp);
 {
  const check=element("button","Enviar aviso de conferência");check.type="button";
  if("serviceWorker" in navigator)navigator.serviceWorker.addEventListener("message",event=>{
   if(g===generation&&event.source===navigator.serviceWorker.controller&&event.data?.kind==="iveplay_phone_shown"&&lastCheck&&Date.now()-lastCheck<90000){
    lastCheck=-1;
    status.textContent="O Chrome confirmou que aceitou exibir o aviso. Se não o viu, confira as notificações do Chrome no Android e o modo Não perturbe.";
   }
  },{signal:controller.signal});
  check.onclick=async()=>{
   if(!savedEnabled||!fields.sales.checked){status.textContent="Ative e salve Novas vendas e pedidos antes de testar.";return;}
   check.disabled=true;status.textContent="Enviando aviso…";
   try{
    lastCheck=Date.now();
    const r=await api(role==="super_admin"?"/api/founder/notifications/verify":"/api/notifications/verify","POST",{confirm:"VERIFY_PHONE"});
    if(g!==generation||lastCheck===-1)return;
    const d=r.diagnostics||{};
    status.textContent=!r.enabled?"Envio desativado no servidor.":r.sent?"Firebase aceitou o envio. Confira a barra do Android. O recebimento ainda não foi confirmado neste navegador.":d.preferences_disabled?"Salve os avisos de vendas.":d.session_expired_or_missing||d.session_revoked?"Entre novamente pelo Chrome e autorize o aparelho.":d.no_registered_devices||d.device_expired_or_changed?"Autorize este aparelho no Chrome.":"Envio recusado. Atualize o registro do aparelho.";
   }catch(e){status.textContent=e.httpStatus===429?"Aguarde um minuto entre testes.":e.message;}
   finally{check.disabled=false;if(g===generation)status.scrollIntoView({block:"center"});}
  };
  section.append(check);
 }
 section.append(status);
 $("settingsSection").prepend(section);window.iveRefreshMenu?.();
 try{const out=await api("/api/notifications/preferences");if(g!==generation)return;savedEnabled=out.enabled===true;enabled.checked=savedEnabled;for(const k of Object.keys(fields))fields[k].checked=out.categories?.[k]===true;save.disabled=false;sync();status.textContent="Preferências carregadas.";void inspectPhone();void renewDevice();}catch(e){if(g===generation)status.textContent=e.message;}
 f.onsubmit=async e=>{e.preventDefault();if(g!==generation||save.disabled)return;save.disabled=true;try{const out=await api("/api/notifications/preferences","PUT",{enabled:enabled.checked,categories:Object.fromEntries(Object.entries(fields).map(([k,i])=>[k,i.checked]))});if(g===generation){savedEnabled=out.enabled===true;lastRegistration=0;status.textContent="Preferências salvas.";void inspectPhone();void renewDevice();}}catch(e){if(g===generation)status.textContent=e.message;}finally{save.disabled=false;sync();}};
}
async function loadStore(){
 const g=generation,f=$("storeForm"),box=$("storeLink");
 f.hidden=linkedPanel;
 if(linkedPanel){
  const url=founderPortal,link=element("a",url);
  link.href=url;link.target="_blank";link.rel="noopener noreferrer";link.style.overflowWrap="anywhere";
  box.replaceChildren(element("h3","Portal único de ativação MAC"),element("p","Este link mostra as instruções de ativação. Para ver os planos, use o QR do aparelho."),element("p","O aplicativo identifica o vendedor pelo MAC vinculado. Para iniciar o pedido, abra a ativação no aplicativo."),link,action("Copiar link",()=>copy(url)),action("Visualizar / salvar QR Code",showStoreQr),whatsappSaleLink(url,"No IVEPLAY, toque em Ativar MAC / Gerar QR. Escaneie o QR ou escolha Abrir aqui. Instruções de ativação:"));
  return;
 }
 const profile=await api("/api/storefront");
 if(g!==generation)return;
 f.reset();box.replaceChildren();
 if(!profile){box.textContent="Salve suas configurações para gerar o link.";return;}
 f.elements.display_name.value=profile.display_name;
 f.elements.price.value=(profile.annual_price_cents/100).toFixed(2);
 f.elements.enabled.checked=!!profile.enabled;
 const founder=role==="super_admin"||linkedPanel;
 const url=founder?founderPortal:location.origin+"/venda/"+encodeURIComponent(profile.public_id);
 const link=element("a",url);link.href=url;link.target="_blank";link.rel="noopener noreferrer";
 link.style.cssText="display:block;overflow-wrap:anywhere;margin:8px 0";
 box.append(element("p",profile.enabled?"Oferta publicada":"Oferta desativada"));
 if(founder)box.append(element("p","Portal único de ativação MAC"),element("small","Para ver os planos do aparelho, abra a ativação dentro do aplicativo."));
 box.append(link,action("Copiar link",()=>copy(url)));
 if(navigator.share)box.append(action("Compartilhar",()=>navigator.share({title:"IVEPLAY",url})));
 if(profile.enabled)box.append(whatsappSaleLink(url,founder?"Portal de ativação IVEPLAY. Para identificar o aparelho, inicie a ativação pelo aplicativo.":"Olá! Segue o link da oferta de ativação IVEPLAY:"));
 if(profile.enabled)box.append(action("Visualizar / salvar QR Code",showStoreQr));
}
async function editClientContact(c){
 const g=generation;
 const path="/api/clients/"+encodeURIComponent(c.id)+"/contact";
 const current=await api(path);
 if(g!==generation)return;
 const dialog=element("dialog"),formEl=element("form");
 formEl.append(element("h2","Contato e anotações"),element("p",c.mac));
 const fields={};
 for(const [key,label,limit] of [["name","Nome do cliente",120],["whatsapp","WhatsApp (DDD e número)",32],["notes","Anotações privadas",2000]]){
  const wrapper=element("label",label),field=element(key==="notes"?"textarea":"input");
  field.value=current[key]||"";field.maxLength=limit;
  if(key==="whatsapp")field.type="tel";
  wrapper.append(field);formEl.append(wrapper);fields[key]=field;
 }
 const contact=element("div");
 const showContact=()=>{
  contact.replaceChildren();
  const number=whatsappNumber(fields.whatsapp.value);
  if(!number)return;
  const link=whatsappSaleLink("","Olá! Sou do atendimento IVEPLAY. Como posso ajudar?","+"+number);
  link.textContent="Conversar pelo WhatsApp";
  contact.append(link);
 };
 fields.whatsapp.addEventListener("input",showContact);
 formEl.append(contact);showContact();
 const status=element("p",""),save=element("button","Salvar"),cancel=element("button","Fechar");
 status.setAttribute("role","status");save.type="submit";cancel.type="button";
 cancel.onclick=()=>dialog.close();
 formEl.append(status,save,cancel);dialog.append(formEl);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});
 formEl.onsubmit=async e=>{
  e.preventDefault();if(save.disabled)return;
  if(g!==generation){dialog.close();return;}
  save.disabled=true;cancel.disabled=true;
  try{await api(path,"PUT",{name:fields.name.value,whatsapp:whatsappNumber(fields.whatsapp.value)?"+"+whatsappNumber(fields.whatsapp.value):fields.whatsapp.value.trim(),notes:fields.notes.value});if(g===generation)$("notice").textContent="Contato atualizado.";dialog.close();}
  catch(e){status.textContent=e.message;}finally{save.disabled=false;cancel.disabled=false;}
 };
 dialog.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});dialog.showModal();
}
function licenseNotice(c,now=Date.now()/1000,partial=false){
 if(c.retired)return "MAC substituído";
 if(c.blocked)return "Bloqueado";
 if(c.license_kind==="review")return "Em verificação";
 if(c.test_until>now)return "Acesso de teste";
 if(c.license_kind==="trial"&&c.expires_at>now)return "Período de teste";
 if(partial&&!(c.expires_at>now))return "Consulta incompleta";
 if(c.license_kind==="trial"&&c.expires_at)return "Teste encerrado";
 if(!c.expires_at){
  if(c.license_kind&&c.license_kind!=="unknown")return "Em verificação";
  if(c.test_until)return "Teste encerrado";
  return c.commercial?"Sem ativação comercial":"Sem ativação";
 }
 const remaining=c.expires_at-now;
 if(remaining<=0)return "Licença vencida";
 if(remaining<=86400)return "Vence em até 24 horas";
 if(remaining<=7*86400)return "Vence em até 7 dias";
 return "Licença ativa";
}
function macReport(c){
 const now=c.checked_at,stamp=n=>new Date(n*1000).toLocaleString("pt-BR");
 const until=c.test_until||c.expires_at;
 let state=licenseNotice(c,now),step;
 if(c.retired)step="Confira o novo MAC na ficha de transferência. Este registro é histórico.";
 else if(c.blocked)step="Confira o motivo do bloqueio com o responsável pelo painel antes de liberar o acesso.";
 else if(c.recovery_pending){state="Recuperação pendente";step="Confira o pedido de recuperação antes de transferir ou renovar.";}
 else if(c.permanent||c.test_until>now||(["trial","paid"].includes(c.license_kind)&&c.expires_at>now)){
  if(c.permanent)state="Licença permanente";
  step="Confira o MAC e a edição na tela do cliente. Com internet, feche e reabra o app sem desinstalar. Se abrir sem canais, confira a lista e a assinatura de conteúdo separadamente.";
 }else if(c.license_kind==="review"||c.license_kind==="founder_permanent"||(!["paid","trial","unknown",null,undefined].includes(c.license_kind))||(c.expires_at&&!["paid","trial"].includes(c.license_kind))||(!until&&["paid","trial"].includes(c.license_kind))){
  state="Licença em verificação";step="Confira o cadastro com o suporte antes de alterar o acesso.";
 }else if(until)step="O período terminou. Confira se houve renovação para esta edição e este MAC.";
 else step="Nenhuma ativação consta para este MAC. Confira a edição e o MAC no app. Se o cliente já pagou, confira o comprovante antes de gerar outro Pix.";
 const payment={started:"Pedido iniciado, sem confirmação de emissão",pending:"Pedido aberto, sem confirmação de pagamento no painel",recorded:"Pagamento registrado para esta validade",review:"Conferência necessária",none:"Nenhum comprovante localizado para esta instalação",unavailable:"Consulta indisponível"};
 if(["started","pending","review","unavailable"].includes(c.payment)){
  step="Confira o pedido no Mercado Pago e atualize o diagnóstico. Se o pagamento estiver aprovado e o acesso continuar bloqueado, procure o suporte. Evite cobrar novamente.";
 }
 const lines=["Licença • "+state];
 if(until)lines.push("Validade • "+stamp(until));
 if(c.portal_requested_at)lines.push("Portal solicitado em "+stamp(c.portal_requested_at)+". A solicitação não confirma pagamento.");
 lines.push("Mercado Pago • "+(payment[c.payment]||"Sem consulta vinculada a este registro"));
 return {lines,step,checked:"Consulta de "+stamp(now)};
}
function showMacDiagnosis(c){
 const session=generation,dialog=element("dialog"),body=element("div"),again=element("button","Atualizar diagnóstico"),close=element("button","Fechar");
 again.type=close.type="button";
 body.setAttribute("aria-live","polite");
 dialog.append(element("h2","Diagnóstico do MAC"),element("p",c.mac+" • "+c.app.toUpperCase()),body,again,close);
 close.onclick=()=>dialog.close();
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});
 document.body.append(dialog);dialog.showModal();
 again.onclick=async()=>{
  if(session!==generation||again.disabled)return;
  again.disabled=true;body.replaceChildren(element("p","Consultando o painel…"));
  try{
   const data=await api("/api/clients/"+encodeURIComponent(c.id)+"/diagnosis");
   if(session!==generation||!dialog.open)return;
   if(data.app!==c.app||data.mac!==c.mac)throw Error();
   const report=macReport(data);
   body.replaceChildren(...report.lines.map(line=>element("p",line)),element("strong","Próximo passo"),element("p",report.step),element("small",report.checked+" • O painel não testa a conexão, o aparelho nem a reprodução dos canais."));
  }catch(e){
   body.replaceChildren(element("p",e.httpStatus===403?"Registro indisponível para esta conta. Atualize a lista.":"Não foi possível concluir a consulta. Tente novamente."));
  }finally{again.disabled=false;}
 };
 return again.onclick();
}
function clientFilters(box,clients,search,previousFilter){
 const count=element("p");count.setAttribute("role","status");
 const cards=[...box.querySelectorAll(".client-card")];
 const pending=cards.filter(card=>card.dataset.unactivated==="yes").length;
 let onlyPending=!clients.partial&&previousFilter;
 const toggle=element("button");toggle.type="button";toggle.dataset.macFilter="unactivated";
 const update=()=>{
  const query=search.value.trim().toLowerCase();
  let visible=0;
  for(const card of cards){
   card.hidden=(onlyPending&&card.dataset.unactivated!=="yes")||!card.dataset.clientSearch.includes(query);
   if(!card.hidden)visible++;
  }
  count.textContent=visible+" de "+clients.length+" registros";
  toggle.textContent=onlyPending?"Limpar filtro de ativação":"Sem ativação ("+pending+")";
  toggle.setAttribute("aria-pressed",String(onlyPending));
 };
 toggle.onclick=()=>{onlyPending=!onlyPending;update();};
 search.oninput=update;
 box.prepend(count);
 if(!clients.partial&&(pending||onlyPending))box.prepend(toggle);
 box.prepend(search);update();
}
function csvCell(value){
 let s=String(value??"");
 if(/^[\s]*[=+\-@]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;
 return '"'+s.replace(/"/g,'""')+'"';
}
async function exportClientReport(){
 const g=generation,dialog=element("dialog"),body=element("div"),status=element("p","Preparando relatório…");
 dialog.dataset.csvReport="true";
 dialog.style.cssText="width:min(92vw,34rem);box-sizing:border-box;max-height:85vh;overflow:auto";
 status.setAttribute("role","status");
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 dialog.append(element("h2","Relatório de clientes"),body,status,close);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});
 document.body.append(dialog);dialog.showModal();
 function button(label,handler){
  const b=element("button",label);b.type="button";b.onclick=()=>{if(g===generation&&dialog.open)return handler();};body.append(b);
 }
 async function copyField(field,success){
  field.focus();field.select();
  try{await navigator.clipboard.writeText(field.value);status.textContent=success;}
  catch(_){
   let copied=false;
   try{copied=document.execCommand("copy");}catch(_){}
   status.textContent=copied?success:"Texto selecionado. Toque e segure para copiar.";
  }
 }
 async function prepare(){
  body.replaceChildren();status.textContent="Preparando relatório…";
  try{
   const clients=await api("/api/clients");
   if(g!==generation||!dialog.open)return;
   if(clients.partial)throw Error("Consulta incompleta. Atualize os registros antes de exportar.");
   if(!clients.length){status.textContent="Nenhum cliente na lista para exportar.";return;}
   const now=Date.now()/1000;
   const records=[["Aplicativo","MAC virtual","Situação","Validade (UTC)"],...clients.map(c=>[c.app,c.mac,licenseNotice(c,now,false),c.expires_at?new Date(c.expires_at*1000).toISOString():""])];
   const csv=records.map(row=>row.map(csvCell).join(";")).join("\r\n"),filename="iveplay-clientes.csv";
   const preview=element("textarea");preview.readOnly=true;preview.value=csv;preview.rows=6;
   preview.style.cssText="width:100%;box-sizing:border-box;font:13px monospace;white-space:pre;overflow:auto";
   preview.setAttribute("aria-label","Conteúdo do relatório CSV");
   body.append(element("p",clients.length+" registro(s) • Todos os clientes da lista"),preview);
   status.textContent="";
   let file;
   try{
    const candidate=new File(["\uFEFF",csv],filename,{type:"text/csv"});
    if(navigator.share&&navigator.canShare?.({files:[candidate]}))file=candidate;
   }catch(_){}
   if(file)button("Compartilhar arquivo CSV",async()=>{
    try{await navigator.share({files:[file],title:"Clientes IVEPLAY"});status.textContent="Compartilhamento concluído.";}
    catch(e){status.textContent=e.name==="AbortError"?"Compartilhamento cancelado.":"Não foi possível compartilhar. Use Copiar CSV.";}
   });
   button("Copiar CSV",()=>copyField(preview,"CSV copiado. Cole em uma planilha ou em um arquivo de texto."));
   if(/; wv\)|IVEPLAYFounderNative|IVEPLAYPanel/i.test(navigator.userAgent)){
    const address=element("input");address.readOnly=true;address.value=location.origin+"/admin?panel="+encodeURIComponent(role);
    address.setAttribute("aria-label","Endereço do painel");address.onclick=()=>address.select();
    body.append(element("p","Para baixar o arquivo, abra o painel no Chrome, entre na sua conta e escolha Exportar relatório CSV em Clientes e MACs."),address);
    button("Copiar endereço do painel",()=>copyField(address,"Endereço copiado. Abra no Chrome."));
   }else button("Baixar arquivo CSV",()=>{
    try{
     const url=URL.createObjectURL(file||new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"})),link=element("a");
     link.href=url;link.download=filename;document.body.append(link);
     try{link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);}
     status.textContent="Confira iveplay-clientes.csv em Downloads. Se não aparecer, use Copiar CSV.";
    }catch(_){status.textContent="Download indisponível. Use Copiar CSV.";}
   });
  }catch(e){
   if(g!==generation||!dialog.open)return;
   body.replaceChildren();status.textContent=e.message||"Erro ao gerar relatório.";button("Tentar novamente",prepare);
  }
 }
 await prepare();
}
async function showActivationReceipts(clients){
 const g=generation;
 const records=await api("/api/finance/receipts");
 if(g!==generation)return;
 const dialog=element("dialog"),list=element("div");
 dialog.append(element("h2","Comprovantes de ativação"),element("p","Os registros de ativação não comprovam pagamento bancário."));
 if(!records.length){
  list.append(element("p","Nenhum comprovante de ativação manual nesta conta. As licenças comerciais podem continuar ativas."));
  const current=clients.filter(c=>!c.retired && c.expires_at).sort((a,b)=>b.expires_at-a.expires_at);
  if(current.length)list.append(element("h3","Licenças na última atualização do painel"));
  if(clients.partial)list.append(element("p","A consulta comercial está incompleta. Atualize o painel."));
  for(const c of current){
   list.append(element("p",[String(c.app).toUpperCase(),c.mac,licenseNotice(c,Date.now()/1000,clients.partial),date(c.expires_at)].join(" • ")));
  }
 }
 for(const r of records){
  const message=["IVEPLAY — Comprovante de ativação","Registro: "+r.receipt_id,"Instalação: "+r.installation_id,"Emissão: "+date(r.issued_at),"Validade concedida: "+date(r.expires_at),"Dias adicionados: "+r.added_days,"Valor registrado: "+money(r.recorded_amount_cents),"Registro de licença; pagamento bancário não verificado."].join("\n");
  const row=element("div",undefined,"entry");
  row.append(element("pre",message),action("Copiar comprovante",()=>{if(g===generation)return copy(message);}));
  if(navigator.share)row.append(action("Compartilhar comprovante",()=>{if(g===generation)return navigator.share({title:"IVEPLAY — Comprovante de ativação",text:message});}));
  list.append(row);
 }
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 dialog.append(list,close);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
async function recoverClientInstallation(c){
 const g=generation;
 const requests=await api("/api/clients/recovery-requests-preview");
 if(g!==generation||!token)return;
 const pending=requests.filter(r=>r.app===c.app&&r.expires_at>Date.now()/1000);
 const dialog=element("dialog");
 dialog.append(element("h2","Autorizar acesso"),element("p","Cliente selecionado: "+c.mac+" • "+c.app),
  element("p","Confirme a identidade do cliente por um contato já cadastrado antes de autorizar. Uma solicitação não comprova que o aparelho pertence a este cliente."));
 if(!pending.length)dialog.append(element("p","Nenhuma solicitação pendente para este aplicativo."));
 const termLabel=element("label","Prazo de reativação");
 const term=element("select");term.setAttribute("aria-label","Prazo de reativação");
 const original=element("option","Manter vencimento original");original.value="";term.append(original);
 for(let month=1;month<=12;month++){const option=element("option",month===1?"1 mês":month+" meses");option.value=String(month);term.append(option);}
 termLabel.append(term);dialog.append(termLabel);
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 for(const request of pending){
  const row=element("div",undefined,"entry");
  row.append(element("strong","Aparelho solicitante: "+request.target_mac),element("p","Solicitação válida até "+date(request.expires_at)));
  const approve=element("button","Autorizar acesso");approve.type="button";
  approve.onclick=async()=>{
   if(g!==generation||!token||request.expires_at<=Date.now()/1000)return;
   const months=term.value===""?null:Number(term.value);
   if(months!==null&&(!Number.isInteger(months)||months<1||months>12))return;
   const period=months===null?"manterá a validade original":"reativará por "+months+(months===1?" mês":" meses")+", sem reduzir a validade vigente";
   if(!confirm("Você confirmou a identidade do cliente por um contato cadastrado? Autorizar este aparelho para "+c.mac+" revogará a chave anterior e "+period+"."))return;
   approve.disabled=true;
   try{
    const payload={target_mac:request.target_mac,claim_code:request.request_id};
    if(months!==null)payload.reactivation_months=months;
    await api("/api/clients/"+encodeURIComponent(c.id)+"/recover-installation","POST",payload);
    if(g!==generation)return;
    dialog.close();await refresh();
    if(g===generation)$("notice").textContent="Acesso autorizado. MAC original preservado e validade confirmada pelo servidor.";
   }catch(e){if(g===generation){approve.disabled=false;alert("Não foi possível autorizar. Atualize as solicitações e tente novamente.");}}
  };
  row.append(approve);dialog.append(row);
 }
 dialog.append(close);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
async function approveClientMacRequest(c){
 const g=generation;
 const requests=await api("/api/clients/recovery-requests-preview");
 if(g!==generation||!token)return;
 const pending=requests.filter(r=>r.app===c.app&&r.expires_at>Date.now()/1000);
 const dialog=element("dialog");
 dialog.append(element("h2","Transferir licença para novo MAC"),element("p","MAC atual: "+c.mac+" • "+c.app),element("p","A validade restante será mantida. Nenhum crédito adicional será consumido."),element("p","Confirme a identidade do cliente e o novo MAC por um contato já cadastrado. A solicitação isolada não comprova titularidade."));
 if(!pending.length)dialog.append(element("p","Nenhuma solicitação pendente para este aplicativo."));
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 for(const request of pending){
  const row=element("div");
  row.append(element("strong","Novo MAC: "+request.target_mac));
  const approve=element("button","Confirmar transferência");approve.type="button";
  approve.onclick=async()=>{
   if(g!==generation||!token)return;
   if(!confirm("Você confirmou a identidade do cliente e o novo MAC por um contato cadastrado? O MAC anterior será desativado definitivamente."))return;
   approve.disabled=true;
   try{
    await api("/api/clients/"+encodeURIComponent(c.id)+"/transfer-license-request-preview","POST",{target_mac:request.target_mac,request_id:request.request_id});
    if(g!==generation)return;
    dialog.close();await refresh();
    if(g===generation)$("notice").textContent="Licença transferida para o novo MAC. Validade preservada, sem consumo de crédito.";
   }catch(e){if(g===generation){approve.disabled=false;alert("Não foi possível transferir. Atualize as solicitações e tente novamente.");}}
  };
  row.append(approve);dialog.append(row);
 }
 dialog.append(close);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
async function previewClientReactivation(c){
 const g=generation;
 const dialog=element("dialog"),status=element("p","");
 status.setAttribute("role","status");
 const label=element("label","Prazo de reativação"),term=element("select");
 term.setAttribute("aria-label","Prazo de reativação");
 for(let month=1;month<=12;month++){
  const option=element("option",month===1?"1 mês":month+" meses");
  option.value=String(month);term.append(option);
 }
 label.append(term);
 const preview=element("button","Calcular validade");preview.type="button";
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 dialog.append(element("h2","Reativar licença • 1 a 12 meses"),element("p","MAC: "+c.mac+" • "+c.app),element("p","Validade atual: "+date(c.expires_at)),element("p","Prévia: não altera a licença nem consome créditos."),label,preview,status,close);
 term.onchange=()=>{status.textContent="";};
 preview.onclick=async()=>{
  if(g!==generation||!token||preview.disabled)return;
  preview.disabled=true;term.disabled=true;status.textContent="Calculando...";
  try{
   const result=await api("/api/clients/"+encodeURIComponent(c.id)+"/reactivation-preview","POST",{months:Number(term.value)});
   if(g!==generation||!dialog.open)return;
   if(result.preview!==true||result.mac!==c.mac)throw Error("Prévia não confirmada.");
   status.textContent="Validade prevista: "+date(result.proposed_expires_at)+". Nenhuma alteração efetuada.";
  }catch(e){if(g===generation&&dialog.open)status.textContent=e.message;}
  finally{preview.disabled=false;term.disabled=false;}
 };
 document.body.append(dialog);dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
async function transferClientLicense(c){
 const g=generation;
 const mac=prompt("MAC virtual do novo aparelho:");
 if(mac===null)return;
 if(!/^02(?::[0-9a-f]{2}){5}$/i.test(mac.trim()))throw Error("MAC inválido.");
 const claim=prompt("Código de vinculação do novo aparelho:");
 if(claim===null)return;
 if(!/^[A-Za-z0-9_-]{24}$/.test(claim.trim()))throw Error("Código inválido.");
 if(!confirm("Transferir a licença de "+c.mac+" para "+mac.trim().toUpperCase()+"? O aparelho antigo será desativado."))return;
 if(g!==generation)return;
 await api("/api/clients/"+encodeURIComponent(c.id)+"/transfer-license","POST",{target_mac:mac.trim().toUpperCase(),claim_code:claim.trim()});
 if(g!==generation)return;
 await refresh();
 $("notice").textContent="Licença transferida. Validade preservada.";
}
async function showSupport(){
 const g=generation;
 const [tickets,me]=await Promise.all([api("/api/support"),api("/api/me")]);
 if(g!==generation)return;
 const dialog=element("dialog"),list=element("div"),status=element("p","");
 status.setAttribute("role","status");
 const founder=role==="super_admin";
 dialog.append(element("h2",founder?"Chamados das revendas":"Central de suporte"),element("p",founder?"Aqui você recebe e responde aos chamados das revendas vinculadas diretamente a você.":"Abra um chamado com o responsável pelo seu painel ou responda aos chamados recebidos."));
 if(role!=="super_admin"){
  const create=element("form"),subject=element("input"),message=element("textarea"),send=element("button","Abrir chamado");
  subject.required=true;subject.maxLength=120;subject.placeholder="Assunto";subject.setAttribute("aria-label","Assunto");
  message.required=true;message.maxLength=2000;message.placeholder="Descreva sua solicitação";message.setAttribute("aria-label","Mensagem");
  send.type="submit";create.append(subject,message,send);dialog.append(create);
  create.onsubmit=async e=>{
   e.preventDefault();if(g!==generation||send.disabled)return;
   send.disabled=true;
   try{await api("/api/support","POST",{subject:subject.value,message:message.value});dialog.close();if(g===generation)await showSupport();}
   catch(e){status.textContent=e.message;}finally{send.disabled=false;}
  };
 }
 if(!tickets.length)list.append(element("p","Nenhum chamado."));
 for(const t of tickets){
  const row=element("div",undefined,"entry");
  row.append(element("strong",t.subject),element("p",({open:"Aberto",answered:"Respondido",closed:"Encerrado"})[t.status]||t.status),element("p",t.message));
  if(t.reply)row.append(element("p","Resposta: "+t.reply));
  if(t.recipient_id===me.id&&t.status==="open"){
   const answer=element("form"),reply=element("textarea"),choice=element("select"),send=element("button","Enviar resposta");
   reply.required=true;reply.maxLength=2000;reply.setAttribute("aria-label","Resposta");
   for(const [value,label] of [["answered","Responder"],["closed","Responder e encerrar"]]){const o=element("option",label);o.value=value;choice.append(o);}
   choice.setAttribute("aria-label","Situação");send.type="submit";answer.append(reply,choice,send);row.append(answer);
   answer.onsubmit=async e=>{
    e.preventDefault();if(g!==generation||send.disabled)return;send.disabled=true;
    try{await api("/api/support/"+encodeURIComponent(t.id),"PATCH",{reply:reply.value,status:choice.value});dialog.close();if(g===generation)await showSupport();}
    catch(e){status.textContent=e.message;}finally{send.disabled=false;}
   };
  }
  list.append(row);
 }
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 dialog.append(list,status,close);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
function clearWallet(){
 $("walletDestinations")?.remove();
 for(const dialog of document.querySelectorAll("dialog[data-wallet-preview]"))dialog.close();
 const section=$("walletSection");
 if(section){section.hidden=true;$("walletMetrics").replaceChildren();$("walletStatus").textContent="";}
}
function walletTile(name,label,value,fn,primary=false){
 const row=fn?action("",fn):element("div");
 row.className="wallet-row"+(primary?" wallet-primary":"");
 const text=element("div");text.append(element("small",label));
 if(value!==null)text.append(element("strong",value));
 row.append(window.walletIcon(name),text);
 if(fn)row.append(element("span","›","wallet-chevron"));
 return row;
}
let reloadFinance=null,financeVersion=0;
function founderPixDialog(amount){
 if(!Number.isSafeInteger(amount)||amount<=0||amount>=1e12)return;
 if(role!=="super_admin"||!token)return;
 const g=generation,dialog=element("dialog"),status=element("p","Consultando saldo, tarifa e destinatário no Asaas…");
 dialog.className="panel-customer-detail";dialog.dataset.payout="true";status.setAttribute("role","status");
 const close=element("button","Cancelar");close.type="button";close.onclick=()=>dialog.close();
 const title=element("h2","Saque via Pix • "+money(amount));
 let submitting=false;
 dialog.append(title,status,close);document.body.append(dialog);
 dialog.addEventListener("cancel",e=>{if(submitting)e.preventDefault();});
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});
 dialog.showModal();
 const active=()=>dialog.open&&g===generation&&role==="super_admin";
 const explain={
  insufficient:"Saldo disponível inferior ao valor solicitado.",
  margin:"Saldo insuficiente para cobrir o valor e a possível tarifa.",
  balance:"O Asaas não confirmou o saldo da conta do Fundador.",
  fees:"O Asaas não confirmou uma tarifa compatível com este saque.",
  recipient:"Não foi possível validar o titular no Asaas. Confira a chave Pix e a permissão de consulta.",
  destination:"Confira a chave Pix cadastrada na sua carteira.",
  limited:"Limite de tentativas atingido. Aguarde 15 minutos.",
  password:"Senha não confirmada. Reabra a revisão para tentar novamente.",
  session:"Entre novamente como Chef Fundador.",
  expired:"A revisão expirou ou os dados mudaram. Reabra a revisão."
 };
 const call=async data=>{
  try{return await api("/api/wallet/founder-pix","POST",data);}
  catch{return {state:data.action==="review"?"UNAVAILABLE":"UNCERTAIN"};}
 };
 function show(out){
  if(!active())return;
  close.disabled=false;
  if(out.state==="REVIEW"&&out.amount===amount&&out.fee<amount&&out.name&&out.suffix&&out.ticket&&Number.isSafeInteger(out.fee)&&out.fee>=0&&out.fee<500){
   const f=element("form"),label=element("label","Senha do painel"),password=element("input");
   password.type="password";password.autocomplete="current-password";password.required=true;password.maxLength=512;label.append(password);
   const consent=element("label"),check=element("input");check.type="checkbox";check.required=true;
   consent.append(check,document.createTextNode(" Confirmo que a chave é minha e aceito a tarifa de até "+money(out.fee)+"."));
   const send=element("button","Confirmar Pix de "+money(amount));send.type="submit";
   f.append(element("strong","Destinatário: "+out.name),element("p","Chave Pix cadastrada • final "+out.suffix),
    element("p","Valor solicitado: "+money(amount)+" • Contribuição: isento"),
    element("p","Tarifa de tabela: "+money(out.fee)+". Pode haver isenção. Se descontada do repasse, você recebe no mínimo "+money(amount-out.fee)+"."),
    element("p","Débito máximo previsto com tarifa: "+money(amount+out.fee)+". Confira os dados antes de enviar. Esta operação é única."),
    label,consent,send,close);
   dialog.replaceChildren(title,f);
   f.onsubmit=async e=>{
    e.preventDefault();if(!active()||submitting||!check.checked||!password.value)return;
    submitting=true;send.disabled=close.disabled=true;
    const pending=call({action:"confirm",amount,max_fee:out.fee,ticket:out.ticket,password:password.value});
    password.value="";status.textContent="Enviando uma única solicitação. Aguarde…";dialog.replaceChildren(title,status);
    const result=await pending;submitting=false;show(result);
   };
   return;
  }
  title.textContent=Number.isSafeInteger(out.amount)?"Pix registrado • "+money(out.amount):"Saque via Pix";
  if(out.state==="DONE")reloadFinance?.(true);
  const pending=["PENDING","BANK_PROCESSING","RESERVED","UNCERTAIN"].includes(out.state);
  const text={DONE:"Pix concluído pelo Asaas.",PENDING:"Pix pendente. Abra o app Asaas e confira o valor e o destinatário. Se reconhecer a operação, autorize no app e volte aqui. Não envie outro Pix.",
    BANK_PROCESSING:"Pix em processamento no banco.",FAILED:"O Asaas informou falha. Confira o extrato antes de qualquer nova operação.",
    CANCELLED:"Pix cancelado pelo Asaas.",NEW:"Nenhum envio registrado. Reabra a revisão para conferir os dados.",
    RESERVED:"Solicitação reservada. Não repita o saque. Confira o extrato do Asaas.",
    UNCERTAIN:"Não foi possível confirmar o resultado. Não repita o envio. Consulte o extrato do Asaas."};
  status.textContent=text[out.state]||explain[out.reason]||"Consulta indisponível. Não foi possível liberar o saque.";
  close.textContent="Fechar";dialog.replaceChildren(title,status);
  if(out.state==="DONE"&&Number.isSafeInteger(out.fee))dialog.append(element("p","Tarifa informada: "+money(out.fee)));
  if(out.state==="DONE"&&Number.isSafeInteger(out.net))dialog.append(element("p","Líquido informado: "+money(out.net)));
  if(pending){
   const refresh=element("button","Consultar situação");refresh.type="button";
   refresh.onclick=async()=>{
    if(!active()||refresh.disabled)return;
    refresh.disabled=true;
    show(await call({action:"status"}));
   };
   if(out.state==="PENDING"||out.state==="BANK_PROCESSING"){
    const resume=()=>{
     if(document.hidden)return;
     document.removeEventListener("visibilitychange",resume);
     if(active()&&!refresh.disabled)refresh.onclick();
    };
    document.addEventListener("visibilitychange",resume);
    dialog.addEventListener("close",()=>document.removeEventListener("visibilitychange",resume),{once:true});
   }
   dialog.append(refresh);
  }
  dialog.append(close);
 }
 call({action:"review",amount}).then(show);
}
function payoutBox(box){
 const g=generation;
 const group=element("div",undefined,"entry"),status=element("p","Consultando destinos…");
 group.append(element("h3","Onde receber"),status);
 const pix=element("button","Cadastrar chave Pix"),bank=element("button","Cadastrar conta bancária");
 const label=element("label","Valor do saque (R$)"),fieldAmount=element("input");
 fieldAmount.type="text";fieldAmount.inputMode="decimal";fieldAmount.placeholder="0,00";
 fieldAmount.autocomplete="off";fieldAmount.maxLength=24;fieldAmount.required=true;
 label.append(fieldAmount);
 const warning=element("small");warning.setAttribute("role","alert");
 warning.style.display="block";
 fieldAmount.oninput=()=>{warning.textContent="";};
 const real=element("button","Sacar via Pix");
 real.type="button";real.disabled=true;real.className="wallet-primary";
 real.onclick=()=>{
  if(g!==generation||real.disabled||role!=="super_admin")return;
  const match=/^(\d{1,10})(?:\s*[,.]\s*(\d{1,2}))?$/.exec(fieldAmount.value.trim());
  const amount=match?Number(match[1])*100+Number((match[2]||"").padEnd(2,"0")):0;
  if(!amount){
   warning.textContent="Digite um valor positivo, sem separador de milhares e com até duas casas decimais.";
   fieldAmount.focus();return;
  }
  warning.textContent="";
  fieldAmount.value=Math.floor(amount/100)+","+String(amount%100).padStart(2,"0");
  founderPixDialog(amount);
 };
 const show=data=>{
  real.disabled=role!=="super_admin"||data.pix!==true;
  pix.textContent=data.pix?"Alterar chave Pix":"Cadastrar chave Pix";
  bank.textContent=data.bank?"Alterar conta bancária":"Cadastrar conta bancária";
  status.textContent=data.pix?"Chave Pix cadastrada.":"Cadastre uma chave Pix de sua titularidade.";
 };
 for(const [button,method] of [[pix,"pix"],[bank,"bank"]]){
  button.type="button";button.disabled=true;group.append(button);
  button.onclick=()=>{
   if(g!==generation)return;
   const d=element("dialog"),f=element("form"),result=element("p");
   d.className="panel-customer-detail";d.dataset.payout="true";
   const isPix=method==="pix";
   f.append(element("h2",button.textContent),element("p","Use dados de sua titularidade. Salvar substitui este destino, sem transferir dinheiro."));
   const field=(name,title,options)=>{
    const label=element("label",title),input=element(options?"select":"input");input.name=name;input.required=true;
    if(options){for(const [v,t] of options){const o=element("option",t);o.value=v;input.append(o);}}
    else{input.maxLength=100;input.autocomplete="off";}
    label.append(input);f.append(label);return input;
   };
   if(isPix){
    field("type","Tipo de chave",[["cpf","CPF"],["cnpj","CNPJ"],["phone","Telefone com +55"],["email","E-mail"],["random","Aleatória"]]);
    field("key","Chave Pix sem espaços");
   }else{
    field("holder","Nome do titular");field("document","CPF ou CNPJ, só números");
    field("bank","Código do banco (3 dígitos)");field("agency","Agência sem dígito");
    field("number","Conta sem dígito");field("digit","Dígito");
    field("type","Tipo de conta",[["checking","Corrente"],["savings","Poupança"]]);
   }
   const pw=field("password","Senha do painel para confirmar");pw.type="password";pw.autocomplete="current-password";pw.maxLength=512;
   const save=element("button","Salvar destino"),cancel=element("button","Cancelar");
   cancel.type="button";cancel.onclick=()=>d.close();result.setAttribute("role","status");
   f.append(result,save,cancel);d.append(f);document.body.append(d);
   d.addEventListener("close",()=>{f.reset();d.remove();},{once:true});d.showModal();
   f.onsubmit=async e=>{
    e.preventDefault();if(save.disabled||g!==generation)return;
    const {password,...destination}=Object.fromEntries(new FormData(f));save.disabled=true;
    try{
     const out=await api("/api/wallet/destination","PUT",{method,destination,password});
     if(g!==generation)return;
     show(out);status.textContent="Destino salvo. Nenhum dinheiro foi transferido.";d.close();
    }catch(err){result.textContent=err.httpStatus===429?"Aguarde 15 minutos antes de tentar novamente.":"Não foi possível salvar. Confira os dados e a senha.";}
    finally{pw.value="";save.disabled=false;}
   };
  };
 }
 api("/api/wallet/destination").then(out=>{if(g===generation){show(out);pix.disabled=bank.disabled=false;}}).catch(()=>{status.textContent="Cadastro indisponível. Atualize o painel.";});
 if(role==="super_admin")group.append(label,warning,real);
 box.append(group);
}
function displayCommercial(data){
 const t=data.totals,box=$("walletMetrics");
 if(data.commercial!==true||!t||!["gross","net","pix","messages","other"].every(k=>Number.isSafeInteger(t[k]))||
    t.gross-t.pix-t.messages+t.other!==t.net||!Array.isArray(data.entries))throw Error("Extrato incompleto");
 $("financeMetrics").replaceChildren(metric("Ativações PIX",data.activations,"↗"),metric("Faturamento bruto",money(t.gross),"▥"),metric("Líquido das vendas",money(t.net),"◇"));
 $("financeMetrics").append(action("Abrir carteira",()=>openPanelView("walletSection")));
 $("financeMetrics").nextElementSibling.textContent="Vendas de licenças confirmadas pelo Asaas. Registros manuais e testes ficam de fora.";
 const balance=element("div",undefined,"wallet-balance"),values=element("div");
 values.append(element("small","Líquido das ativações"),element("strong",money(t.net)));
 balance.append(values);
 box.replaceChildren(balance);
 const line=(name,value)=>{const row=element("div",undefined,"wallet-row");row.append(element("span",name),element("strong",money(value)));box.append(row);};
 if(data.commercial_credits){
  const c=data.commercial_credits;
  box.append(element("p","Créditos comerciais • "+(c.unlimited?"Ilimitados":c.balance)));
  if(!c.unlimited&&!c.balance)box.append(element("small","Sem créditos comerciais para novas ativações. Os créditos do painel são separados."));
 }
 line("Recebido",t.gross);line("Tarifas PIX",-t.pix);line("Mensageria",-t.messages);
 if(t.other)line("Outros ajustes",t.other);
 if(role!=="super_admin"){
  box.append(element("p","Pix de ativação indisponível até a conexão de uma conta independente do vendedor. O cadastro bancário abaixo não conecta o banco."));
 }else{
 const fee=data.fee==null?"Tarifa indisponível":("Tarifa PIX atual de "+money(data.fee));
 box.append(element("p",fee+" • Limite de "+money(data.limit)+". "+(data.fee==null||data.fee>data.limit?"Novos PIX bloqueados.":"Novos PIX exigem mensageria desativada.")));
 }
 if(data.entries.length)box.append(element("h3","Últimas ativações"));
 for(const item of data.entries){
  const entry=element("div",undefined,"entry");
  entry.append(element("strong",item.app+" • "+money(item.net)),element("p",date(item.stamp)+" • Bruto "+money(item.gross)),element("small","PIX "+money(-item.pix)+" • Mensageria "+money(-item.messages)+(item.other?" • Ajustes "+money(item.other):"")));
  box.append(entry);
 }
 $("walletStatus").textContent="Extrato das vendas de aplicativos. O saldo disponível para saque depende das demais movimentações da conta Asaas.";
}
// One live authorization control shared by Sales and Wallet.
function positionMercadoPago(view){
 const card=$("walletDestinations");
 if(!card)return;
 if(view==="salesSection")$("salesMercadoPago").append(card);
 else if(view==="walletSection"||view==="financeSection")$("walletTitle").after(card);
}
async function mpConnection(active){
 const panel=element("div",undefined,"entry");
 panel.id="walletDestinations";
 $("walletTitle").after(panel);
 positionMercadoPago($("salesSection").style.display==="none"?"walletSection":"salesSection");window.iveRefreshMenu?.();
 const path="/api/wallet/mercadopago";
 const current=()=>active()&&panel.isConnected;
 async function refreshLink(){
  if(!current())return;
  panel.replaceChildren(element("p","Consultando vínculo…"));
  try{
   const info=await api(path);
   if(!current())return;
   const founder=info.kind==="founder";
   const mutate=async name=>{
    if(!current())return;
    try{
     await api(path,"POST",{action:name});
     await refreshLink();
    }catch{
     if(current())panel.append(element("p","Não foi possível alterar o vínculo. Confira os pedidos pendentes e atualize a carteira."));
    }
   };
   panel.replaceChildren(element("h3","Recebimento pelo Mercado Pago"),element("p",info.connected?"Conta vinculada":info.suffix?"Autorização vencida":"Conta não vinculada"));
   if(info.needs_registration)panel.append(element("p","Ao conectar, o IVEPLAY prepara seu cadastro comercial sem cobrança. Depois, autorize sua conta no Mercado Pago."));
   if(info.suffix)panel.append(element("p","Conta Mercado Pago • final "+info.suffix));
   panel.append(element("p",info.sales?"Recebimento de vendas habilitado.":"Vendas pelo painel desativadas."));
   if(founder){
    panel.append(element("small","Conta principal do Chef Fundador. O vínculo é gerenciado no servidor."));
    return;
   }
   if(info.pending){
    panel.append(element("p","Confirme somente se a conta Mercado Pago com final "+info.pending+" for sua."),
     action("Confirmar vínculo",()=>mutate("confirm")));
   }else if(!info.connected){
    const connect=action("Conectar Mercado Pago",async()=>{
     if(!current()||!info.available)return;
     const child=window.open("about:blank","_blank");
     if(!child){panel.append(element("p","Permita abrir uma nova aba e tente novamente."));return;}
     child.opener=null;
     try{
      const data=await api(path,"POST",{action:"connect"});
      const url=new URL(data.url);
      if(!current()||url.origin!=="https://auth.mercadopago.com"||url.pathname!=="/authorization")throw Error();
      child.location.replace(url.href);
      panel.replaceChildren(element("p","Autorize no Mercado Pago. Depois volte aqui e atualize o vínculo."),action("Atualizar vínculo",refreshLink));
     }catch{child.close();if(current())panel.append(element("p","Conexão indisponível. Atualize a carteira."));}
    });
    connect.disabled=!info.available;
    panel.append(connect,element("p",info.available?"Autorize sua própria conta em uma nova aba.":"O administrador ainda precisa configurar a autorização do Mercado Pago."));
   }
   if(info.suffix)panel.append(action("Desvincular conta",async()=>{
    if(confirm("Desvincular a conta final "+info.suffix+" do IVEPLAY? O histórico será mantido. Para revogar a permissão também no Mercado Pago, acesse sua conta."))await mutate("disconnect");
   }));
   panel.append(action("Atualizar vínculo",refreshLink));
  }catch(e){
   if(!current())return;
   const message=e.registrationConflict?"Há registros comerciais incompletos ou divergentes. Peça ao Chef Fundador para revisar o cadastro. Nenhum dado foi substituído.":e.httpStatus===403?"Para conectar o Mercado Pago, é necessário um painel comercial vinculado. Solicite a verificação ao Chef Fundador.":e.httpStatus===409?"Não foi possível verificar a carteira. Toque em Atualizar vínculo. Se persistir, informe o horário ao Chef Fundador.":"Não foi possível consultar o Mercado Pago. Tente atualizar o vínculo.";
   panel.replaceChildren(element("h3","Recebimento pelo Mercado Pago"),element("p",message));
   if(role!=="super_admin"){
    const unavailable=element("button","Conectar Mercado Pago");
    unavailable.type="button";unavailable.disabled=true;panel.append(unavailable);
   }
   panel.append(action("Atualizar vínculo",refreshLink));
  }
 }
 await refreshLink();
}
function mpStatement(g,financeData,clients,panels){
 const version=++financeVersion;
 clearWallet();
 $("walletTitle").textContent="Minha carteira • Mercado Pago";
 $("walletSection").hidden=false;
 const box=$("walletMetrics"),status=$("walletStatus"),finance=$("financeMetrics");
 const active=()=>g===generation&&version===financeVersion&&(role==="super_admin"||linkedPanel);
 void mpConnection(active);
 let reading=false,last=0;
 const history=action("Consultar comprovantes anteriores",async()=>{
  if(!active())return;
  const old=await api("/api/finance?commercial=1&view=receipts");
  if(!active()||old.receipts_only!==true||!Number.isSafeInteger(old.gross)||!Number.isSafeInteger(old.activations))return;
  legacy.textContent="Histórico anterior ao Mercado Pago • "+old.activations+" ativações • Bruto "+money(old.gross)+". Valores separados do extrato atual.";
 });
 const legacy=element("p");
 const update=action("Atualizar extrato",()=>reloadFinance?.(true));
 reloadFinance=async(force=false)=>{
  if(!active()||reading||(!force&&Date.now()-last<15000))return;
  reading=true;
  status.textContent="Consultando vendas do Mercado Pago…";
  try{
   const data=await api("/api/finance?commercial=1&view=mercadopago");
   if(!active())return;
   const {activations,gross,net,deductions,pending,review}=data;
   if(data.provider!=="mercadopago"||![activations,gross,net,deductions,pending,review].every(n=>Number.isSafeInteger(n)&&n>=0)
      ||pending+review>activations||deductions+net>gross)throw Error();
   financeData.activation_days=data.activation_days;
   renderOverviewCharts(financeData,clients,panels);
   const cards=()=>[metric("Ativações",activations,"↗"),metric("Vendas brutas",money(gross),"▥"),
     metric("Descontos confirmados",money(deductions),"◇"),metric("Líquido confirmado",money(net),"◇")];
   box.replaceChildren(...cards(),element("p","Aguardando conciliação • "+pending+" | Em revisão • "+review),update,history,legacy);
   const credit=data.commercial_credits;
   if(credit)box.append(element("p","Créditos comerciais • "+(credit.unlimited?"Ilimitados":credit.balance+" no saldo • "+credit.reserved+" reservados")));
   const list=element("div");
   list.append(element("h3","Recebimentos recentes"));
   const entries=data.receipts||[];
   if(!entries.length)list.append(element("p","Nenhuma venda registrada pelo Mercado Pago."));
   for(const row of entries){
    const label=({verified:"Conciliado",review:"Em revisão",pending_reconciliation:"Aguardando conciliação"})[row.state];
    list.append(element("p",date(row.time)+" • "+row.months+" meses • "+money(row.gross)+" • "+label));
   }
   box.append(list);
   finance.replaceChildren(...cards(),action("Abrir carteira",()=>openPanelView("walletSection")));
   finance.nextElementSibling.textContent="Mercado Pago • O líquido inclui apenas vendas conciliadas.";
   status.textContent="Este extrato registra vendas de licenças. Consulte o saldo disponível e faça saques no aplicativo Mercado Pago.";
   last=Date.now();
  }catch{
   if(!active())return;
   financeData.activation_days=null;
   renderOverviewCharts(financeData,clients,panels);
   box.replaceChildren(update,history,legacy);
   status.textContent="Extrato do Mercado Pago indisponível. Tente atualizar.";
   finance.replaceChildren(element("p","Vendas do Mercado Pago indisponíveis."));
   finance.nextElementSibling.textContent="";
  }finally{reading=false;}
 };
 return reloadFinance();
}
function startFinance(finance,clients,panels,g){
 return mpStatement(g,finance,clients,panels);
}
async function loadWallet(){
 const section=$("walletSection");if(!section||!token)return;
 const g=generation;clearWallet();
 const box=$("walletMetrics");$("walletTitle").textContent="MINHA CARTEIRA";
 if(g!==generation)return;
 const balance=element("div",undefined,"wallet-balance"),values=element("div");
 values.append(element("small","Saldo disponível"),element("strong","Indisponível"));
 balance.append(window.walletIcon("wallet"),values);
 box.replaceChildren(balance,walletTile("coins","Total recebido","Não apurado"),walletTile("cash","Saques realizados","Não apurado"));
 $("walletStatus").textContent="O extrato comercial está indisponível. Consulte o vínculo acima.";
 const version=++financeVersion;
 reloadFinance=null;
 void mpConnection(()=>g===generation&&version===financeVersion);
 section.hidden=false;
}
function overviewChart(id,title,entries,format=String){
 const overview=$("overview");let chart=$(id);
 if(!chart){chart=element("div",undefined,"overview-chart");chart.id=id;overview.append(chart);}
 chart.hidden=false;chart.replaceChildren(element("h3",title));
 const view=id==="resellerChart"?"panelCustomers":id==="clientChart"?"clientSection":"financeSection";
 const details=element("button","Abrir detalhes");details.type="button";details.onclick=()=>openPanelView(view);chart.append(details);
 if(!Array.isArray(entries)||!entries.length||entries.some(d=>!Number.isFinite(d.value))){chart.append(element("p","Dados indisponíveis."));return;}
 const maximum=Math.max(1,...entries.map(d=>Math.abs(d.value)));
 const plot=element("div",undefined,"activation-plot");plot.style.gridTemplateColumns="repeat("+entries.length+",minmax(0,1fr))";
 for(const d of entries){
  const column=element("div",undefined,"activation-column");
  const track=element("div",undefined,"activation-track");
  const bar=element("div",undefined,"activation-bar");bar.style.height=(100*Math.abs(d.value)/maximum)+"%";if(d.value<0){bar.style.background="#e36c6c";bar.title="Valor negativo";}
  track.append(bar);column.append(element("strong",format(d.value)),track,element("small",d.label));plot.append(column);
 }
 chart.append(plot);
}
function renderOverviewCharts(finance,clients,panels){
 const days=finance.activation_days;
 const daily=key=>Array.isArray(days)&&days.length===7?days.map(d=>({label:d.date.slice(8,10)+"/"+d.date.slice(5,7),value:d[key]})):null;
 overviewChart("activationChart","Ativações • últimos 7 dias",daily("count"));
 overviewChart("revenueChart","Faturamento registrado • 7 dias",daily("revenue_cents"),money);
 overviewChart("marginChart",(role==="super_admin"||linkedPanel)?"Líquido das vendas • 7 dias":"Margem bruta registrada • 7 dias",daily("margin_cents"),money);
 const now=Date.now()/1000, live=clients.filter(c=>!c.retired&&!c.blocked);
 overviewChart("clientChart","Situação dos clientes",[
 {label:"Ativos",value:live.filter(c=>c.expires_at>now+7*86400).length},
 {label:"A vencer",value:live.filter(c=>c.expires_at>now&&c.expires_at<=now+7*86400).length},
 {label:"Vencidos",value:live.filter(c=>c.expires_at&&c.expires_at<=now).length},
 {label:"Bloq.",value:clients.filter(c=>!c.retired&&c.blocked).length}]);
 overviewChart("resellerChart","Revendedores por categoria",(panelSaleRoles[role]||[]).map(r=>({label:titles[r],value:panels.filter(p=>p.role===r).length})));
 if(!(panelSaleRoles[role]||[]).length)$("resellerChart").hidden=true;else $("resellerChart").hidden=false;
}
async function refresh(){
 const g=generation;const historyRequest=api("/api/credits/history").then(value=>({value}),()=>({error:true}));const [credits,finance,panelResult,clients,configResult,me]=await Promise.all([api("/api/credits"),role==="super_admin"?{}:api("/api/finance"),api("/api/panels").catch(()=>null),api("/api/clients"),api("/api/config").catch(()=>null),api("/api/me")]);if(g!==generation)return;
 const panels=Array.isArray(panelResult)?panelResult:[],config=configResult||{};
 const panelFailure=()=>{$("panels").replaceChildren(element("p","Não foi possível listar as revendas. Use Atualizar painel."));};
 linkedPanel=role!=="super_admin"&&clients.linked===true;
 const showMetrics=clients=>{
 $("metrics").replaceChildren(metric(linkedPanel?"Créditos do painel":"Créditos",credits.unlimited?"∞ Ilimitados":credits.balance,"∞",role==="master_revenda"?"walletSection":"transfers"),...(panelSaleRoles[role]||[]).map(r=>metric(titles[r],panelResult?panels.filter(p=>p.role===r).length:"—","♛","panelCustomers")),metric("MACs ativos",clients.filter(c=>!c.retired&&!c.blocked&&c.expires_at>Date.now()/1000).length,"▣","clientSection"),metric("Vencem em 7 dias",clients.filter(c=>!c.retired&&!c.blocked&&c.expires_at>Date.now()/1000&&c.expires_at<=Date.now()/1000+7*86400).length,"◷","clientSection"),metric("Licenças vencidas",clients.partial?"—":clients.filter(c=>licenseNotice(c)==="Licença vencida").length,"!","clientSection"));
 renderOverviewCharts(finance,clients,panels);
 };showMetrics(clients);
 if(role!=="super_admin"&&!linkedPanel){
 $("financeMetrics").nextElementSibling.textContent="Registros manuais, sem confirmação PIX.";
 $("financeMetrics").replaceChildren(metric("Ativações",finance.activations,"↗"),metric("Faturamento registrado",money(finance.revenue_cents),"▥"),metric("Margem bruta registrada",money(finance.gross_margin_cents),"◇"));
 }
 options("targets",panels);syncCreditOperation();
 panelCustomerActorId=me.id;
 try{
  $("panelCustomerSearch").disabled=!panelResult;
  if(panelResult)renderPanelCustomers(panels);
  else{panelCustomerRows=[];panelFailure();}
 }catch{panelCustomerRows=[];panelFailure();}
 const setMacHidden=async(c,hidden)=>{
  if(g!==generation)return;
  await api("/api/clients/"+encodeURIComponent(c.id)+"/visibility","POST",{hidden});
  if(g!==generation)return;
  await refresh();
  if(g===generation)$("notice").textContent=hidden?"MAC excluído da lista. Você pode restaurá-lo em Excluídos.":"MAC restaurado na lista.";
 };
 const showExcluded=async()=>{
  const excluded=await api("/api/clients?archived=1");
  if(g!==generation)return;
  if(excluded.partial)throw Error("Consulta incompleta. Tente novamente.");
  const dialog=element("dialog");
  dialog.append(element("h2","MACs excluídos da lista"));
  if(!excluded.length)dialog.append(element("p","Nenhum MAC excluído."));
  for(const c of excluded){
   const item=element("div");
   item.append(element("p",[c.name,c.mac,c.app].filter(Boolean).join(" • ")),action("Restaurar",()=>{dialog.close();return setMacHidden(c,false);}));
   dialog.append(item);
  }
  dialog.append(action("Fechar",()=>dialog.close()));
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  document.body.append(dialog);dialog.showModal();
 };
 const showClients=clients=>{
 const now=Date.now()/1000;
 const previousFilter=!!$("clients").querySelector('[data-mac-filter="unactivated"][aria-pressed="true"]');
 const clientSearch=element("input");clientSearch.type="search";clientSearch.placeholder="Buscar por nome, MAC, aplicativo ou situação";clientSearch.setAttribute("aria-label","Buscar clientes por nome, MAC, aplicativo ou situação");const previousSearch=$("clients").querySelector('input[type="search"]');if(previousSearch)clientSearch.value=previousSearch.value;
 rows("clients",[...clients].sort((a,b)=>Number(!!a.retired)-Number(!!b.retired)),(row,c)=>{
  const status=licenseNotice(c,now,clients.partial);
  row.dataset.unactivated=status.startsWith("Sem ativação")?"yes":"no";
  row.dataset.clientSearch=((c.name||"")+" "+c.mac+" "+c.app+" "+status+(c.portal_requested_at?" portal solicitado":"")).toLowerCase();
  row.classList.add("client-card");
  const summary=element("button");summary.type="button";summary.className="client-card-summary customer-tile";
  summary.append(element("span","▣","customer-tile-icon"),element("strong",c.name||c.mac),element("span",status,"customer-tile-status"),element("small",String(c.app).replaceAll("_"," ").toUpperCase()+(c.expires_at?" • "+date(c.expires_at):"")+" • Abrir ficha"));
  row.append(summary);
  summary.onclick=()=>{
   const dialog=element("dialog");dialog.append(element("h2",c.name||"Gerenciar cliente"),element("p",c.mac+" • "+c.app),element("p",licenseNotice(c,Date.now()/1000,clients.partial)+(c.test_until>Date.now()/1000?" • Teste até "+date(c.test_until):c.expires_at?" • Validade: "+date(c.expires_at):"")));
   if(c.portal_requested_at)dialog.append(element("p","O app solicitou acesso ao portal de ativação em "+date(c.portal_requested_at)+". Isso não confirma pagamento nem desistência."));
   else if(row.dataset.unactivated==="yes")dialog.append(element("p","O MAC foi registrado sem ativação confirmada. O cadastro por si só não indica uma compra."));
   else if(c.commercial&&c.license_kind==="paid")dialog.append(element("p","Licença comercial • Consulta automática"));
   else if(clients.partial||c.license_kind==="review")dialog.append(element("p","Atualize o painel para conferir a situação da instalação."));
   const controls=element("div");dialog.append(controls);
   controls.append(action("Diagnóstico do MAC",()=>showMacDiagnosis(c)));
   if(!c.commercial&&!c.retired&&c.owner_id===me.id){
    controls.append(action("Ativar / renovar MAC",async()=>{const choice=prompt("Escolha o plano: 3 meses = R$ 5,00; 6 meses = R$ 10,00; 12 meses = R$ 20,00. Digite 3, 6 ou 12.","12");if(choice===null)return;if(!["3","6","12"].includes(choice))throw Error("Escolha 3, 6 ou 12 meses.");if(!confirm("Confirmar ativação manual de "+choice+" meses? Consome 1 crédito (exceto contas ilimitadas). Nenhum PIX será gerado."))return;await api("/api/clients/"+c.id+"/activate","POST",{request_id:requestId(),plan_months:Number(choice)});await refresh();}),action(c.blocked?"Desbloquear":"Bloquear",async()=>{if(!confirm("Alterar situação deste MAC?"))return;await api("/api/clients/"+c.id,"PATCH",{blocked:!c.blocked});await refresh();}));if(c.owner_id===me.id)controls.append(action("Contato e anotações",()=>editClientContact(c)));if(c.owner_id===me.id&&!c.blocked&&!c.retired&&c.expires_at>Date.now()/1000){if(config.seller_recovery_preview_enabled===true)controls.append(action("Transferir licença para novo MAC",()=>approveClientMacRequest(c)));else controls.append(action("Transferir licença / MAC",()=>transferClientLicense(c)));}
   }else if(c.retired){dialog.append(element("p","MAC substituído. Registro mantido para histórico."));const next=clients.find(x=>x.id===c.transferred_to&&x.owner_id===me.id);if(next)dialog.append(element("p","Transferido para: "+next.mac));}
   const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();dialog.append(close);
   const deleteStatus=element("p","");deleteStatus.setAttribute("role","status");
   if(!clients.partial&&row.dataset.unactivated==="yes"){
    controls.append(action("Excluir da lista",async()=>{
     if(confirm("Excluir "+c.mac+" ("+c.app+") da lista e da contagem? O MAC voltará se for ativado. Você também pode restaurá-lo em Excluídos."))await setMacHidden(c,true);
    }));
   }else if(!clients.partial&&!c.commercial&&c.owner_id===me.id){const remove=element("button","Excluir cliente MAC");remove.type="button";remove.dataset.keepDialog="true";remove.style.cssText="background:#9b2323;color:white;border-color:#c44343";remove.onclick=async()=>{if(g!==generation||remove.disabled||!confirm("Excluir este cliente e revogar o acesso deste MAC? O histórico financeiro será preservado."))return;remove.disabled=true;deleteStatus.textContent="Excluindo cliente MAC...";try{const result=await api("/api/clients/"+encodeURIComponent(c.id),"DELETE");if(result.ok!==true)throw Error("Exclusão não confirmada.");if(g!==generation)return;deleteStatus.textContent="Cliente MAC excluído. Acesso revogado.";try{await refresh();}catch(_){deleteStatus.textContent="Cliente MAC excluído. Atualize a lista.";return;}if(g===generation){dialog.close();$("notice").textContent="Cliente MAC excluído. Acesso revogado.";}}catch(e){if(g===generation){deleteStatus.textContent=e.message;remove.disabled=false;}}};controls.append(remove,deleteStatus);}
    controls.addEventListener("click",event=>{const button=event.target.closest("button");if(button&&!button.dataset.keepDialog)dialog.close();},true);
   document.body.append(dialog);dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
  };
 });
 clientFilters($("clients"),clients,clientSearch,previousFilter);
 $("clients").prepend(action("Excluídos",showExcluded),action("Exportar relatório CSV",exportClientReport));
 $("clients").prepend(action("Comprovantes de ativação",()=>showActivationReceipts(clients)));
 $("clients").prepend(action(role==="super_admin"?"Chamados das revendas":"Central de suporte",showSupport));
 if(role!=="master_revenda")$("clients").prepend(action("Clientes de painéis",()=>openPanelView("panelCustomers")));
 if(clients.partial)$("clients").prepend(element("p","Consulta comercial indisponível. A lista está incompleta."));
 };
 showClients(clients);
 let last=Date.now(),pending=false;
 reloadMacs=async()=>{
  if(g!==generation||(role!=="super_admin"&&!linkedPanel)||pending||Date.now()-last<10000||document.hidden)return;
  pending=true;
  try{
   const fresh=await api("/api/clients");
   if(g!==generation||document.querySelector("dialog[open]")||$("clients").contains(document.activeElement))return;
   last=Date.now();showClients(fresh);showMetrics(fresh);
  }catch{if(g===generation)$("notice").textContent="Não foi possível atualizar os MACs.";}
  finally{pending=false;}
 };
 $("history").textContent="Carregando histórico…";
 historyRequest.then(result=>{if(g!==generation)return;if(result.error){$("history").textContent="Histórico temporariamente indisponível. Atualize para tentar novamente.";return;}rows("history",result.value,(row,h)=>row.append(element("strong",(h.action==="credit_return"?(h.actor_id===me.id?"Retirada de créditos":"Correção pelo vendedor"):h.action)+" • "+h.quantity),element("p",date(h.created_at))));});
 $("portalForm").hidden=role!=="super_admin"||!configResult;$("portalForm").elements.portal_url.value=config.portal_url||"";
 const portalAddress=(role==="super_admin"||linkedPanel)?founderPortal:config.portal_url;
 $("portal").replaceChildren();if(typeof portalAddress==="string"&&portalAddress.startsWith("https://")){const link=element("a",portalAddress);link.href=portalAddress;link.rel="noopener noreferrer";link.target="_blank";$("portal").append(link,action("Copiar",()=>copy(portalAddress)));if(portalAddress===founderPortal)$("portal").append(element("small"," Inicie a ativação no aplicativo para identificar o MAC."));}else $("portal").textContent="Endereço ainda não configurado.";
 clearPanelSale();
 const secondary=await Promise.allSettled([catalog(),loadStore(),loadOperations(),...listSettingsRequests(me),(role==="super_admin"||linkedPanel)?void startFinance(finance,clients,panels,g).catch(()=>{if(g===generation)$("walletStatus").textContent="Consulta interrompida. Atualize o painel.";}):loadWallet()]);
 if(g===generation)window.iveRefreshMenu?.();
 if(g===generation&&secondary.some(result=>result.status==="rejected"))$("notice").textContent="Algumas áreas estão temporariamente indisponíveis. A visão geral permanece disponível.";
}
let operationalRows=[];
async function loadOperations(){
 if(role!=="super_admin")return;
 const g=generation;
 const out=await api("/api/operations");
 if(g!==generation)return;
 operationalRows=out.settings;
 renderOperations();
}
function renderOperations(){
 const f=$("operationsForm"),row=operationalRows.find(r=>r.target===f.elements.target.value);
 f.elements.maintenance.checked=!!row?.maintenance;
 f.elements.message.value=row?.message||"";
 f.elements.minimum_version.value=row?.minimum_version||"";
 f.elements.minimum_version.disabled=f.elements.target.value==="panels";
 $("operationsStatus").textContent=row?"Configuração registrada. Aplicação efetiva ainda indisponível.":"Nenhuma configuração registrada.";
}
$("operationsForm").elements.target.onchange=renderOperations;
form("operationsForm",async(d,f)=>{
 if(role!=="super_admin")throw Error("Acesso restrito ao fundador.");
 await api("/api/admin/operations/"+encodeURIComponent(d.target),"PUT",{maintenance:f.elements.maintenance.checked,message:d.message,minimum_version:d.minimum_version||""});
 await loadOperations();
 $("notice").textContent="Configuração operacional salva.";
});
async function showLoginHistory(){
 const g=generation;
 const records=await api("/api/session/history");
 if(g!==generation)return;
 const dialog=element("dialog"),list=element("div");
 dialog.append(element("h2","Histórico de acessos"),element("p","Últimos 100 logins bem-sucedidos desta conta."));
 if(!records.length)list.append(element("p","Nenhum acesso registrado."));
 for(const r of records){
  const row=element("div",undefined,"entry");
  row.append(element("strong","Acesso autorizado"),element("p",new Date(r.created_at*1000).toLocaleString("pt-BR")));
  list.append(row);
 }
 const close=element("button","Fechar");close.type="button";close.onclick=()=>dialog.close();
 dialog.append(list,close);document.body.append(dialog);
 dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
}
$("revokeForm").parentElement.append(action("Histórico de acessos",showLoginHistory));
function showChangePassword(){
 const g=generation,dialog=element("dialog"),frm=element("form"),fields={};
 frm.append(element("h2","Alterar senha"),element("p","A nova senha deve ter pelo menos 8 caracteres. Todos os acessos serão encerrados após a alteração."));
 for(const [key,label,autocomplete] of [["current_password","Senha atual","current-password"],["new_password","Nova senha","new-password"],["confirm_password","Confirme a nova senha","new-password"]]){
  const wrapper=element("label",label),input=element("input");
  input.type="password";input.required=true;input.autocomplete=autocomplete;input.maxLength=512;
  if(key!=="current_password")input.minLength=8;
  wrapper.append(input);frm.append(wrapper);fields[key]=input;
 }
 const status=element("p",""),save=element("button","Alterar senha"),cancel=element("button","Cancelar");
 status.setAttribute("role","status");save.type="submit";cancel.type="button";cancel.onclick=()=>dialog.close();
 frm.append(status,save,cancel);dialog.append(frm);document.body.append(dialog);
 dialog.addEventListener("close",()=>{frm.reset();dialog.remove();},{once:true});
 dialog.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});
 frm.onsubmit=async e=>{
  e.preventDefault();if(g!==generation||save.disabled)return;
  if(fields.new_password.value!==fields.confirm_password.value){status.textContent="As novas senhas não coincidem.";return;}
  save.disabled=true;cancel.disabled=true;
  try{await api("/api/session/change-password","POST",Object.fromEntries(Object.entries(fields).map(([key,input])=>[key,input.value])));dialog.close();if(g===generation){reset();$("notice").textContent="Senha alterada. Entre novamente.";}}
  catch(e){status.textContent=e.message;}finally{frm.reset();save.disabled=false;cancel.disabled=false;}
 };
 dialog.showModal();
}
$("revokeForm").parentElement.append(action("Alterar senha",showChangePassword));
form("revokeForm",async(d,f)=>{
 if(!confirm("Encerrar todas as sessões desta conta?"))return;
 try{await api("/api/session/revoke-all","POST",{password:d.password});reset();$("notice").textContent="Sessões encerradas. Entre novamente.";}finally{f.reset();}
});
let loginStarted=false;
function manualLogin(){loginStarted=true;}
for(const event of ["input","submit"])$("loginForm").addEventListener(event,manualLogin,true);
function needsExplicitLogin(){
 const q=new URLSearchParams(location.search);
 return q.has("panel")&&!Object.hasOwn(titles,q.get("panel"));
}
async function checkedAccount(out,expected){
 if(!out?.token||!Object.hasOwn(titles,out.role))throw Error("Sessão inválida.");
 const headers={Authorization:"Bearer "+out.token};
 const response=await fetch("/api/me",{headers,cache:"no-store",credentials:"omit"});
 if(!response.ok)throw Error("Sessão inválida.");
 const account=await response.json();
 if(!account?.id||!account.username||account.role!==out.role||
    (expected!==undefined&&account.username.toLowerCase()!==expected.trim().toLowerCase())){
  try{await fetch("/api/logout",{method:"POST",cache:"no-store",headers});}catch{}
  throw Error("Conta divergente.");
 }
 return account;
}
async function enterPanel(out,account){token=out.token;role=out.role;generation++;closePanelHelp();updateRecoveryStatus(account.email,account.email_verified);window.clearPanelMessages?.();const logo={super_admin:"chef-fundador.png",chef_master:"super-admin.png",ultra_master:"ultra-master.png",master_revenda:"master-revenda.png"}[role];if(logo){const img=$("panelLogo");img.onerror=()=>{img.hidden=true;};img.onload=()=>{if(role===out.role)img.hidden=false;};img.alt=titles[role]||"Painel administrativo";img.hidden=true;img.src="/static/logos/"+logo;}$("loginForm").reset();$("roleTitle").textContent=titles[role]||"ADMIN";document.title=(titles[role]||"IVEPLAY")+" • IVEPLAY";document.body.classList.toggle("master",role==="master_revenda");document.body.classList.toggle("ultra",role==="ultra_master");$("roleSubtitle").textContent="Usuário conectado • "+account.username;for(const a of document.querySelectorAll("[data-roles]"))a.hidden=!a.dataset.roles.split(" ").includes(role);document.body.dataset.authenticatedRole=role;$("operationsSection").hidden=role!=="super_admin";const roleSelect=$("panelForm").elements.role;roleSelect.replaceChildren();for(const key of (panelSaleRoles[role]||[])){const opt=element("option",titles[key]);opt.value=key;roleSelect.append(opt);}setupResaleTerms();$("appForm").hidden=role!=="super_admin";$("login").hidden=true;$("dashboard").hidden=false;openPanelView("top");setupNotificationInbox();void window.iveMonitor?.();await setupNotificationPreferences();await refresh();if(new URLSearchParams(location.search).get("authorize")==="phone"){openPanelView("settingsSection");window.iveReveal?.("mobileNotificationSettings");$("mobileNotificationSettings")?.scrollIntoView({block:"start"});history.replaceState(null,"",location.pathname+"?panel="+encodeURIComponent(role));}if(["#streaming","#streaming-done"].includes(location.hash)){window.ivePending?.(location.hash==="#streaming-done");history.replaceState(null,"",location.pathname+location.search);}if(location.hash==="#messages"&&window.openNotificationChat?.())history.replaceState(null,"",location.pathname+location.search);}
const loginPassword=$("loginForm").elements.password;
if(new URLSearchParams(location.search).get("authorize")==="phone"){
 const help=element("p","Para receber avisos com o painel fechado, entre no Chrome do seu celular e autorize os avisos. A opção Manter conectado vale apenas para o acesso ao painel.");
 $("loginForm").before(help);
}
const revealLogin=element("button","Mostrar senha");revealLogin.type="button";
const maskLogin=()=>{loginPassword.type="password";revealLogin.textContent="Mostrar senha";revealLogin.setAttribute("aria-pressed","false");};
revealLogin.onclick=()=>{if(loginPassword.type==="text"){maskLogin();return;}loginPassword.type="text";revealLogin.textContent="Ocultar senha";revealLogin.setAttribute("aria-pressed","true");};
loginPassword.closest("label").after(revealLogin);maskLogin();
$("loginForm").addEventListener("reset",maskLogin);
document.addEventListener("visibilitychange",()=>{if(document.hidden)maskLogin();});
function updateRecoveryStatus(email,verified){
 $("setupRecoveryEmail")?.remove();
 if(role!=="super_admin"&&!verified){
  const setup=element("div");
  setup.id="setupRecoveryEmail";
  setup.append(element("p",email?"Confirme seu e-mail para recuperar a senha pela tela de entrada.":"Ative a recuperação por e-mail para usar Esqueci minha senha sem depender do vendedor."),
   action("Confirmar meu e-mail",()=>founderEmail("verify",email)));
  $("metrics").before(setup);
 }
 confirmFounder.hidden=false;
 confirmFounder.textContent=verified?"E-mail de recuperação confirmado":"Confirmar e-mail para recuperação";
 confirmFounder.disabled=verified===true;
 recoveryInfo.textContent=!verified&&role==="super_admin"?"Confirme seu e-mail de fundador para habilitar a recuperação.":verified?"Recuperação ativa • "+email:email?"E-mail de cadastro • "+email+". Você pode confirmar agora ou durante a recuperação da senha.":"Cadastre e confirme seu e-mail antes de usar Esqueci minha senha.";
 confirmFounder.onclick=()=>founderEmail("verify",email);
}
function founderEmail(purpose,registered){
 const verify=purpose==="verify", d=element("dialog"), f=element("form"), msg=element("p");d.dataset.recovery="true";
 d.className="panel-customer-detail";
 const input=(caption,type,autocomplete)=>{
  const l=element("label",caption),i=element("input");i.type=type;i.required=true;i.autocomplete=autocomplete;l.append(i);f.append(l);return i;
 };
 f.append(element("h2",verify?"Confirmar e-mail de recuperação":"Recuperar senha do painel"));
 const first=verify?input("Senha atual","password","current-password"):input("E-mail cadastrado no painel","email","email");
 const address=verify&&(registered||role!=="super_admin")?input("Seu e-mail de recuperação","email","email"):null;
 if(address&&registered){address.value=registered;address.readOnly=true;}
 const send=element("button","Enviar código");send.type="submit";
 const close=element("button","Cancelar");close.type="button";close.onclick=()=>d.close();
 msg.setAttribute("role","status");msg.textContent=verify?"Confirme o e-mail de cadastro. Se sua revenda ainda não tiver um, informe seu próprio endereço.":"Use o e-mail da compra ou o que você confirmou no seu painel. Se a conta foi criada manualmente, o e-mail de contato sozinho não habilita a recuperação.";
 f.append(msg,send,close);d.append(f);document.body.append(d);d.addEventListener("close",()=>{f.reset();d.remove();},{once:true});d.showModal();
 let code,pass,again,resend,timer;
 const resetHelp="Se o e-mail estiver vinculado a um painel ativo, confira a entrada e o spam. Use o último código recebido em até 10 minutos. Sem e-mail vinculado, peça o primeiro código ao vendedor.";
 function waitForResend(){
  const until=Date.now()+180000;
  const tick=()=>{
   if(!d.open)return;
   const seconds=Math.max(0,Math.ceil((until-Date.now())/1000));
   resend.disabled=seconds>0;
   resend.textContent=seconds?"Reenviar em "+Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0"):"Reenviar código";
   if(seconds)timer=setTimeout(tick,1000);
  };
  tick();
 }
 d.addEventListener("close",()=>clearTimeout(timer),{once:true});
 f.onsubmit=async e=>{
  e.preventDefault();if(send.disabled)return;
  const body={purpose};
  if(!verify)body.email=first.value.trim();
  if(address)body.email=address.value.trim();
  if(code){
   body.code=code.value.trim();
   if(!verify){
    if(pass.value!==again.value){msg.textContent="As senhas não conferem.";return;}
    body.password=pass.value;
   }
  }else if(verify)body.password=first.value;
  send.disabled=true;
  try{
   await api("/api/founder/email-recovery","POST",body);
   if(!d.open)return;
   if(code){clearTimeout(timer);if(verify)updateRecoveryStatus(address?.value.trim()||registered,true);f.reset();f.replaceChildren(element("p",verify?"E-mail confirmado. Agora você pode usar Esqueci minha senha na entrada do painel.":"Senha atualizada. Entre com a nova senha."),close);close.textContent="Fechar";return;}
   first.readOnly=true;if(address)address.readOnly=true;if(verify){first.value="";first.required=false;}
   code=input("Código de 6 dígitos","text","one-time-code");code.inputMode="numeric";code.maxLength=24;
   if(!verify){pass=input("Nova senha (mínimo 8 caracteres)","password","new-password");pass.minLength=8;again=input("Repita a nova senha","password","new-password");again.minLength=8;}
   msg.textContent=verify?"Envio aceito para "+(address?.value.trim()||"o e-mail cadastrado")+". Confira a caixa de entrada e o spam. O código vale por 10 minutos.":resetHelp;
   if(!verify){
    resend=element("button","Reenviar código");resend.type="button";
    resend.onclick=async()=>{
     if(send.disabled||resend.disabled||!d.open)return;
     resend.disabled=send.disabled=true;
     try{
      await api("/api/founder/email-recovery","POST",{purpose:"reset",email:first.value.trim()});
      if(!d.open)return;
      code.value="";msg.textContent=resetHelp;waitForResend();code.focus();
     }catch(err){
      msg.textContent=err.httpStatus===429?"Aguarde antes de tentar novamente.":"Não foi possível solicitar outro código. Tente novamente.";
      resend.disabled=false;
     }finally{send.disabled=false;}
    };
    f.append(resend);waitForResend();
   }
   send.textContent=verify?"Confirmar e-mail":"Redefinir senha";f.append(msg,send,close);code.focus();
  }catch(err){msg.textContent=err.httpStatus===503?"Envio de e-mail ainda indisponível.":err.httpStatus===429?"Aguarde antes de tentar novamente.":"Confira os dados e a validade do código.";}
  finally{send.disabled=false;}
 };
}
const forgotFounder=element("button","Esqueci minha senha");
forgotFounder.type="button";forgotFounder.onclick=()=>founderEmail("reset");$("loginForm").after(forgotFounder);
const recoverPanel=element("button","Tenho um código de recuperação");
recoverPanel.type="button";recoverPanel.onclick=()=>panelRecovery();$("loginForm").after(recoverPanel);
const confirmFounder=element("button","Confirmar e-mail para recuperação");
const recoveryInfo=element("p");
 confirmFounder.type="button";confirmFounder.hidden=true;$("revokeForm").before(recoveryInfo,confirmFounder);
form("loginForm",async(d,f)=>{
 maskLogin();
 if(!checkAccountField(f.elements.username)||!checkAccountField(f.elements.password)){f.reportValidity();return;}
 try{const out=await api("/api/login","POST",{...d,username:d.username.trim(),remember:$("rememberLogin").checked});await enterPanel(out,await checkedAccount(out,d.username));}
 catch(e){$("notice").textContent=e.httpStatus===429?"Muitas tentativas. Tente novamente mais tarde.":e.httpStatus===403?"Não foi possível entrar. Confira usuário e senha ou consulte seu responsável.":"Não foi possível conectar. Tente novamente.";}
});
form("storeForm",async(d,f)=>{const cents=Math.round(Number(d.price)*100);if(!Number.isSafeInteger(cents)||cents<1)throw Error("Preço inválido.");await api("/api/storefront","PUT",{display_name:d.display_name,annual_price_cents:cents,enabled:f.elements.enabled.checked});await loadStore();$("notice").textContent="Configuração comercial salva.";});
form("portalForm",async(d)=>{if(!confirm("Atualizar o endereço oficial de ativação para todos os painéis?"))return;await api("/api/admin/config","PUT",d);await refresh();$("notice").textContent="Endereço oficial atualizado.";});
form("claimForm",async(d,f)=>{await api("/api/clients/claim","POST",d);f.reset();await refresh();$("notice").textContent="Cliente vinculado com sucesso.";});
function unitCents(value){
 const cents=Math.round(Number(value)*100);
 if(!/^\d+(?:\.\d{1,2})?$/.test(value)||!Number.isSafeInteger(cents)||cents>100000000||
    (role==="super_admin"?cents!==200:cents<250))throw Error("Confira o preço por crédito.");
 return cents;
}
function creditSummary(id,quantity){
 const input=$(id+"Unit").querySelector("input"),out=$(id+"Total");
 out.textContent="";
 if(input.disabled)return;
 try{
  const unit=unitCents(input.value),n=Number(quantity);
  if(Number.isInteger(n)&&n>0&&n<=1000000)out.textContent=n+" × "+money(unit)+" = "+money(n*unit)+" • Sem cobrança automática.";
 }catch{out.textContent=role==="super_admin"?"Preço fixo de R$ 2,00.":"Mínimo de R$ 2,50 por crédito.";}
}
function setupPanelPixSales(){
 $("panelPixSales")?.remove();
 const allowed=panelSaleRoles[role]||[];
 if(!allowed.length)return;
 const g=generation,box=element("div"),result=element("div"),plan=element("input");
 box.id="panelPixSales";
 const label=element("label","Valor por crédito neste convite (R$)");
 plan.type="text";plan.inputMode="decimal";plan.maxLength=10;plan.value="2,50";
 plan.autocomplete="off";
 label.append(plan);
 result.setAttribute("role","status");
 plan.oninput=()=>result.replaceChildren();
 const make=async kind=>{
  if(g!==generation||!token||plan.disabled)return;
  const payload={action:kind,role:"choice"};
  if(kind==="invite"){
   const match=/^(\d{1,7})(?:[.,](\d{1,2}))?$/.exec(plan.value.trim());
   const cents=match?Number(match[1])*100+Number((match[2]||"").padEnd(2,"0")):0;
   if(cents<=0||cents>100000000){
    result.textContent="Informe um preço maior que zero com até duas casas decimais.";
    plan.focus();return;
   }
   payload.unit=cents;
  }
  plan.disabled=true;
  result.textContent="Conferindo o Mercado Pago do vendedor...";
  try{
   const data=await api("/api/panel-pix","POST",payload);
   if(!Number.isSafeInteger(data.unit)||data.unit<=0||(kind==="invite"&&data.unit!==payload.unit))throw Error();
   plan.value=(data.unit/100).toFixed(2).replace(".",",");
   if(g!==generation||!token)return;
   if(!/^[A-Za-z0-9_-]{43}$/.test(data.invite))throw Error();
   const url=new URL("/static/panel-sale.html",location.origin);url.hash="venda="+data.invite;
   const link=element("a","Abrir convite");link.href=url.href;link.target="_blank";link.rel="noopener noreferrer";
   const message="IVEPLAY • Escolha seu painel e consulte as modalidades disponíveis. Cada crédito custa "+money(data.unit)+". Confira o total antes de pagar por PIX.";
   const field=element("input");field.value=url.href;field.readOnly=true;field.setAttribute("aria-label","Link individual de venda");
   result.replaceChildren(element("p",money(data.unit)+" por crédito • Convite individual válido até "+new Date(data.expires*1000).toLocaleString("pt-BR")+". Envie apenas ao comprador indicado."),field,
     action("Copiar link de venda",async()=>{try{await copy(url.href);}catch{field.select();}}),
     whatsappSaleLink(url.href,message),link);
  }catch(e){
   if(g===generation)result.textContent=e.stock?"Os últimos 10 créditos ficam reservados para você. Recarregue o saldo ou assine o plano mensal para continuar vendendo.":kind==="recover-invite"?"Nenhum convite aberto recuperado. Confira o plano e a conexão com o Mercado Pago.":"Não foi possível criar o convite. Confira a conexão com o Mercado Pago e a validade do seu painel.";
  }finally{plan.disabled=false;}
 };
 box.append(element("h3","Vender painel por PIX"),element("p","O comprador escolhe o painel e a modalidade. Gere um convite por pessoa."+(role==="super_admin"?"":" No plano por créditos, os últimos 10 ficam com você.")),label,
  action("Gerar convite com escolha de painel",()=>make("invite")),action("Recuperar último convite aberto",()=>make("recover-invite")),result,element("h3","Cadastro manual"));
 $("panelForm").before(box);
}
function setupResaleTerms(){
 setupPanelPixSales();
 const founder=role==="super_admin";
 for(const id of ["initial","transfer"]){
  const input=$(id+"Unit").querySelector("input");
  input.readOnly=founder;input.min=founder?"2.00":"2.50";input.defaultValue=input.value=input.min;
 }
 $("panelForm").oninput=syncDirectPanelMode;
 const transfer=$("creditForm");
 $("creditOperation").value="send";
 $("creditResult").textContent="";
 transfer.oninput=()=>{if($("creditOperation").value==="send")creditSummary("transfer",transfer.elements.quantity.value);};
 transfer.oninput();syncDirectPanelMode();
}
function syncDirectPanelMode(){
 const monthly=$("directPanelMode").value==="monthly";
 $("directPanelDays").hidden=!monthly;
 $("directPanelCredits").hidden=monthly;
 $("panelForm").elements.initial_credits.disabled=monthly;
 const f=$("panelForm").elements;
 f.days.disabled=!monthly;
 const hasCredits=!monthly&&Number(f.initial_credits.value)>0;
 $("initialUnit").hidden=f.credit_unit.disabled=!hasCredits;
 creditSummary("initial",f.initial_credits.value);
 const tariff=founderMonthlyPanelPrices[f.role.value];
 $("resaleTerms").textContent=monthly&&tariff?
  titles[f.role.value]+" • "+money(tariff*100)+" por 30 dias. Mensalistas ativos podem criar painéis autorizados e repassar créditos sem limite de quantidade.":
  "Sem mensalidade no plano por créditos. "+(role==="super_admin"?"R$ 2,00 por crédito.":"Revenda a partir de R$ 2,50 por crédito.");
}
$("directPanelMode").addEventListener("change",syncDirectPanelMode);
$("sendPanelEnrollment").onclick=()=>run(async()=>{
 const f=$("panelForm"),status=$("directPanelStatus"),g=generation;
 for(const field of [f.elements.email,f.elements.username,f.elements.role]){
  if(!checkAccountField(field)){field.focus();return;}
 }
 const email=f.elements.email.value.trim(),username=f.elements.username.value.trim(),role=f.elements.role.value;
 status.textContent="Enviando confirmação...";
 try{
  await api("/api/panel-enrollment","POST",{action:"manual",email,username,role});
  if(g===generation)status.textContent="Peça ao titular que abra o link do e-mail e digite o código em até 10 minutos. Não peça o código. Após a confirmação, crie o painel em até 30 minutos.";
 }catch(e){
  if(g===generation)status.textContent=e.httpStatus===429?"Aguarde antes de reenviar.":e.httpStatus===409?"Usuário ou e-mail indisponível. Confira os dados.":"Não foi possível enviar. Confira os dados e tente novamente.";
 }
});
form("panelForm",async(d,f)=>{
 const status=$("directPanelStatus"),g=generation;
 const valid=[...f.querySelectorAll("input:not([type=checkbox]),select")].map(checkAccountField).every(Boolean);if(!valid){status.textContent="Corrija os campos indicados.";f.reportValidity();return;}
 if(!/^[A-Za-z0-9_.@-]{1,80}$/.test(d.username.trim())){status.textContent="Usuário de login inválido. Use letras sem acentos, números, ponto, hífen ou underline, sem espaços. Informe o nome completo no campo Nome.";return;}
 status.textContent="Criando painel...";
 try{
  const result=await api("/api/panels","POST",{username:d.username.trim(),password:d.password,role:d.role,mode:d.mode,days:d.mode==="monthly"?Number(d.days):null,full_name:d.full_name||"",email:d.email||"",whatsapp:d.whatsapp||"",initial_credits:d.mode==="credits"?Number(d.initial_credits):0,...(d.mode==="credits"&&Number(d.initial_credits)>0?{unit_price_cents:unitCents(d.credit_unit)}:{})});
  if(g!==generation)return;
  if(!result.id)throw Error("Cadastro não confirmado.");
  f.reset();syncDirectPanelMode();
  status.textContent="Painel criado diretamente, sem venda. Para cadastrar um novo comprador com pagamento, use a Central de vendas.";
  try{await refresh();}catch(_){if(g===generation)status.textContent="Painel criado. Atualize a lista de revendedores.";}
 }catch(e){
  if(g===generation){if(e.creationReason==="email_confirmation"){status.textContent="A confirmação do titular está pendente ou expirou. Confira o usuário, o tipo de painel e o e-mail.";return;}const warning=creationWarnings[e.creationReason];if(warning){const field=f.elements[warning[0]];if(field&&!field.disabled){fieldWarning(field,warning[1]);field.focus();}status.textContent=warning[1];}else status.textContent=e.httpStatus===403?"Cadastro não autorizado. Confira sua sessão e permissões.":"Não foi possível criar o painel. Tente novamente.";}
 }
});
let returnVersion=0,returnChoices=[];
function selectedReturn(){
 return returnChoices.find(row=>row.id===$("returnLot").value);
}
function updateReturn(){
 const lot=selectedReturn(),input=$("creditForm").elements.quantity;
 input.value="";
 input.max=String(lot?.available||1000000);
 $("creditSubmit").disabled=!lot;
 $("transferTotal").textContent=lot?"Disponíveis para retirar: "+lot.available+". "+
  (lot.refunded?"A quantidade volta ao seu saldo.":"Repasse ilimitado. A retirada não gera saldo extra."):"Nenhum repasse disponível para correção.";
}
async function syncCreditOperation(){
 const version=++returnVersion,g=generation,ret=$("creditOperation").value==="return";
 const target=$("targets").value,form=$("creditForm"),lot=$("returnLot");
 returnChoices=[];lot.replaceChildren();lot.disabled=!ret;$("returnLabel").hidden=!ret;
 $("transferUnit").hidden=form.elements.credit_unit.disabled=ret;
 form.elements.quantity.value="";form.elements.quantity.max="1000000";
 $("creditSubmit").textContent=ret?"Retirar":"Transferir";$("creditSubmit").disabled=ret;
 $("transferTotal").textContent="";
 if(!ret||!target)return;
 $("transferTotal").textContent="Consultando repasses…";
 try{
  const result=await api("/api/credits/returns/"+encodeURIComponent(target));
  if(version!==returnVersion||g!==generation)return;
  returnChoices=result.transfers;
  for(const row of returnChoices){
   const option=element("option",new Date(row.created_at*1000).toLocaleString("pt-BR")+" • "+row.quantity+" crédito(s) • disponíveis "+row.available);
   option.value=row.id;lot.append(option);
  }
  updateReturn();
 }catch{
  if(version===returnVersion&&g===generation)$("transferTotal").textContent="Não foi possível conferir seus repasses diretos. Atualize a página.";
 }
}
for(const id of ["creditOperation","targets"])$(id).addEventListener("change",()=>{
 $("creditResult").textContent="";syncCreditOperation();
});
$("returnLot").addEventListener("change",updateReturn);
async function returnCredits(d){
 const row=selectedReturn(),quantity=Number(d.quantity),g=generation;
 if(!row||!Number.isSafeInteger(quantity)||quantity<1||quantity>row.available)throw Error("Confira a quantidade disponível.");
 const name=$("targets").selectedOptions[0].textContent;
 const effect=row.refunded?"Os créditos voltarão ao seu saldo.":"O repasse foi ilimitado. Nenhum saldo extra será criado.";
 if(!confirm("Retirar "+quantity+" crédito(s) de "+name+"? "+effect+" Nenhum dinheiro será movimentado."))return;
 const button=$("creditSubmit"),status=$("creditResult");
 button.disabled=true;status.textContent="Conferindo retirada…";
 try{
  const out=await api("/api/credits/returns","POST",{target_id:d.target_id,transfer_id:row.id,quantity,returned:row.returned,request_id:requestId()});
  if(g!==generation)return;
  if(out.ok!==true||out.quantity!==quantity)throw Error();
  status.textContent=quantity+" crédito(s) retirado(s) de "+name+"."+(out.refunded?" Devolução ao seu saldo concluída.":" Repasse ilimitado corrigido.");
 }catch(e){
  if(g===generation)status.textContent=e.httpStatus===409?"Retirada recusada. Confira o saldo e o repasse atualizado.":"Sem confirmação. Confira o histórico antes de repetir.";
 }
 if(g===generation){
  await syncCreditOperation();
  await refresh();
 }
}
form("creditForm",async(d,f)=>{
 if($("creditOperation").value==="return")return returnCredits(d);
 const quantity=Number(d.quantity),unit=unitCents(d.credit_unit);
 if(!confirm("Repassar "+quantity+" crédito(s) por "+money(unit*quantity)+"? Não haverá cobrança automática."))return;
 await api("/api/credits/transfer","POST",{target_id:d.target_id,quantity,unit_price_cents:unit,request_id:requestId()});
 f.reset();f.oninput();await refresh();
});
form("appForm",async(d,f)=>{const {id,...payload}=d;await api("/api/admin/apps/"+encodeURIComponent(id),"PUT",{...payload,published:f.elements.published.checked});f.reset();await catalog();$("notice").textContent="Catálogo atualizado.";});
$("newApp").onclick=()=>$("appForm").reset();
$("refresh").onclick=()=>run(refresh);
$("logout").onclick=()=>run(async()=>{try{await api("/api/logout","POST");}finally{reset();}});
setInterval(()=>{if(token&&!busy&&!document.hidden)run(catalog);},15000);
document.addEventListener("visibilitychange",()=>{if(token&&!busy&&!document.hidden)run(catalog);});

function openGalleryEditor(app){
 const d=element("dialog",undefined,"ive-gallery-modal");
 const f=element("form");f.append(element("h2","Editar galeria — "+app.name));
 const fields=[];
 for(let i=0;i<4;i++){
  const previous=(app.gallery||[])[i], group=element("fieldset");
  group.append(element("legend","Imagem "+(i+1)));
  const url=element("input");url.type="text";url.value=previous?.url||"";url.placeholder="URL HTTPS ou caminho existente";url.setAttribute("aria-label","Endereço da imagem "+(i+1));
  const label=element("input");label.value=previous?.label||["Tela inicial","TV ao vivo","Filmes","Séries"][i];label.maxLength=80;label.setAttribute("aria-label","Legenda");
  const file=element("input");file.type="file";file.accept="image/png,image/jpeg,image/webp";file.setAttribute("aria-label","Escolher foto");
  const remove=element("button","Remover");remove.type="button";remove.onclick=()=>{url.value="";file.value="";};
  group.append(label,url,file,remove);f.append(group);fields.push({url,label,file});
 }
 const status=element("p","Escolha até quatro fotos ou mantenha as atuais.");status.setAttribute("role","status");
 const save=element("button","Salvar galeria");save.type="submit";
 const close=element("button","Cancelar");close.type="button";close.onclick=()=>d.close();
 f.append(status,save,close);d.append(f);document.body.append(d);d.addEventListener("close",()=>d.remove(),{once:true});
 f.onsubmit=async e=>{
  e.preventDefault();if(save.disabled)return;save.disabled=true;close.disabled=true;status.textContent="Salvando imagens...";
  try{
   const gallery=[];
   for(const field of fields){
    let url=field.url.value.trim();const file=field.file.files[0],label=field.label.value.trim();
    if(!url&&!file)continue;if(!label)throw Error("Informe a legenda.");
    if(file){if(file.size>7*1024*1024)throw Error("Escolha uma imagem de até 7 MB.");const data=new FormData();data.append("image",file);const res=await fetch("/api/admin/apps/"+encodeURIComponent(app.id)+"/gallery/upload",{method:"POST",headers:{Authorization:"Bearer "+token},body:data});if(!res.ok)throw Error("Falha ao enviar foto (HTTP "+res.status+").");url=(await res.json()).url;field.url.value=url;field.file.value="";}
    gallery.push({url,label});
   }
   await api("/api/admin/apps/"+encodeURIComponent(app.id)+"/gallery","PUT",{gallery});d.close();await catalog();$("notice").textContent="Galeria atualizada.";
  }catch(err){status.textContent=err.message;}finally{save.disabled=false;close.disabled=false;}
 };
 d.addEventListener("cancel",e=>{if(save.disabled)e.preventDefault();});d.showModal();
}

async function loadPanelOffers(){
 if(!(panelSaleRoles[role]||[]).length)return;
 const g=generation;
 try{
  const out=await api("/api/panel-sale/offers");
  if(g!==generation||!token)return;
  if(out.mode!=="simulation"||out.payment_enabled!==false||!Array.isArray(out.offers)||out.offers.length>100||out.offers.some(r=>!/^[A-Za-z0-9_-]{32}$/.test(r.offer_id)||!Object.hasOwn(titles,r.role)||!Number.isSafeInteger(r.price_cents)||r.price_cents<1||typeof r.active!=="boolean"))throw Error("Lista inválida.");
  const selection=[];
  rows("panelOffersList",out.offers,(box,r)=>{
   box.append(element("strong",titles[r.role]+" • "+money(r.price_cents)),element("p",(r.active?"Ativo":"Desativado")+" • "+(r.mode==="monthly"?"Mensal — "+r.days+" dias":"Créditos")),element("small","Criado em "+date(r.created_at)));
   if(!r.active)return;
   const choice=element("input");choice.type="checkbox";choice.style.width="auto";
   const choose=element("label");choose.append(choice,document.createTextNode(" Incluir no convite de cadastro"));box.append(choose);selection.push({id:r.offer_id,choice});
   const url=new URL("/panel-sale/"+r.offer_id,location.origin).href;
   if(role==="super_admin"&&r.price_cents>=500&&r.price_cents<=15000){
    const sandboxAction=async(kind)=>{
     if(g!==generation||!token)return;
     if(kind==="prepare"&&!confirm("Gerar uma cobrança PIX Sandbox para esta oferta? Nenhum dinheiro real."))return;
     const result=await api("/api/panel-sale/offers/"+r.offer_id+"/hosted-sandbox","POST",{action:kind,confirm:"SANDBOX_ONLY"});
     if(g!==generation)return;
     if(result.offer_id!==r.offer_id||result.environment!=="sandbox"||result.payment_enabled!==false||result.access_granted!==false||result.wallet_credited!==false||result.amount_cents!==r.price_cents)throw Error("Resposta divergente.");
     $("panelOffersStatus").textContent=result.status==="received_sandbox"?"PIX de teste verificado. Bruto: "+money(result.gross_cents)+"; tarifa: "+money(result.provider_fee_cents)+"; líquido: "+money(result.net_cents)+". Nenhum saldo real.":"QR de teste preparado. Abra ou atualize o link do comprador.";
    };
    const preview=element("a","Abrir portal do comprador");preview.href=url;preview.target="_blank";preview.rel="noopener noreferrer";
    box.append(preview,action("Preparar PIX Sandbox",()=>sandboxAction("prepare")),action("Atualizar PIX Sandbox",()=>sandboxAction("refresh")));
   }
   box.append(whatsappSaleLink(url,"Olá! Segue o link de demonstração IVEPLAY. Oferta de teste, sem pagamento real:"),action("Copiar link de teste",()=>{if(g===generation&&token)return copy(url);}),action("Compartilhar",()=>{if(g===generation&&token)return navigator.share?navigator.share({title:"IVEPLAY — Oferta de demonstração",url}):copy(url);}),action("Desativar link",async()=>{
    if(g!==generation||!token||!confirm("Desativar esta oferta? Novos pedidos e cobranças ainda não preparadas serão bloqueados. O histórico será preservado."))return;
    const result=await api("/api/panel-sale/offers/"+r.offer_id+"/deactivate","POST",{});
    if(g!==generation)return;
    if(result.active!==false||result.offer_id!==r.offer_id||result.payment_enabled!==false)throw Error("Desativação não confirmada.");
    $("panelSaleResult").replaceChildren();
    await loadPanelOffers();
   }));
  });
  if(selection.length){
   const invite=element("section"),result=element("div");result.setAttribute("role","status");
   invite.append(element("h3","Convite de cadastro"),element("p","Marque as ofertas disponíveis para o comprador escolher seu painel. O convite é de teste, sem pagamento real."),action("Gerar convite de cadastro",()=>{
    if(g!==generation||!token)return;
    const ids=selection.filter(r=>r.choice.checked).map(r=>r.id);
    if(!ids.length||ids.length>20){result.replaceChildren(element("p","Selecione de 1 a 20 ofertas ativas."));return;}
    const url=new URL("/panel-sale/"+ids[0],location.origin);url.hash="convite="+ids.join(",");
    const href=url.href,preview=element("a","Abrir convite do comprador");preview.href=href;preview.target="_blank";preview.rel="noopener noreferrer";
    result.replaceChildren(preview,whatsappSaleLink(href,"Olá! Escolha seu painel IVEPLAY neste convite de cadastro de teste, sem pagamento real:"),action("Copiar convite",()=>{if(g===generation&&token)return copy(href);}));
   }),result);
   $("panelOffersList").prepend(invite);
  }
  $("panelOffersStatus").textContent=(out.truncated?"Exibindo os 100 links mais recentes. ":"")+"Ofertas de demonstração — sem pagamentos reais.";
 }catch(e){if(g===generation){$("panelOffersList").replaceChildren();$("panelOffersStatus").textContent="Links de compra ainda indisponíveis neste ambiente. A integração de pagamento real está pendente.";}}
}
$("refreshPanelOffers").addEventListener("click",()=>run(loadPanelOffers));
let panelOrders=[];
const panelOrderStates={awaiting_payment_simulation:"Pedido iniciado",registration_staged_simulation:"Cadastro recebido",charge_prepared_simulation:"Aguardando pagamento",paid_simulation:"Pagamento confirmado",pending_email_simulation:"E-mail pendente",active_simulation:"Painel liberado",expired_simulation:"Vencido"};
const panelPaid=new Set(["paid_simulation","pending_email_simulation","active_simulation"]);
const panelPending=new Set(["awaiting_payment_simulation","registration_staged_simulation","charge_prepared_simulation"]);
function renderPanelOrders(){
 const filter=$("panelOrderFilter").value;
 const selected=panelOrders.filter(r=>filter==="all"||(filter==="pending"?panelPending.has(r.status):filter==="paid"?panelPaid.has(r.status):r.status===filter));
 $("panelOrdersSummary").replaceChildren(metric("Pedidos consultados",panelOrders.length),metric("Pendentes",panelOrders.filter(r=>panelPending.has(r.status)).length),metric("Pagamentos simulados",money(panelOrders.filter(r=>panelPaid.has(r.status)).reduce((n,r)=>n+r.amount_cents,0)),"R$"),metric("Painéis liberados",panelOrders.filter(r=>r.status==="active_simulation").length));
 rows("panelOrdersList",selected,(box,r)=>{box.append(element("strong",(titles[r.role]||r.role)+" • "+money(r.amount_cents)),element("p",panelOrderStates[r.status]+" • "+date(r.created_at)),element("p",r.plan==="monthly"?"Mensal — "+r.days+" dias":"Plano por créditos"),element("small","Crédito na carteira: "+(r.wallet_credited?"registrado":"não registrado")+" • Pedido "+r.order_id.slice(0,12)));});
}
async function loadPanelOrders(){
 if(!(panelSaleRoles[role]||[]).length)return;
 const g=generation;
 try{
  const out=await api("/api/panel-sale/orders");
  if(g!==generation||!token)return;
  if(out.mode!=="simulation"||out.payment_enabled!==false||!Array.isArray(out.orders)||out.orders.length>100||out.orders.some(r=>!Object.hasOwn(panelOrderStates,r.status)||!Object.hasOwn(titles,r.role)||!Number.isSafeInteger(r.amount_cents)||r.amount_cents<1||r.currency!=="BRL"||typeof r.order_id!=="string"))throw Error("Lista de vendas inválida.");
  panelOrders=out.orders;renderPanelOrders();
  $("panelOrdersStatus").textContent=(out.truncated?"Exibindo os 100 pedidos mais recentes. ":"")+"Somente suas vendas simuladas. Não representam dinheiro real.";
 }catch(e){if(g===generation){panelOrders=[];$("panelOrdersSummary").replaceChildren();$("panelOrdersList").replaceChildren();$("panelOrdersStatus").textContent="Consulta de vendas indisponível.";}}
}
$("refreshPanelOrders").addEventListener("click",()=>run(loadPanelOrders));
$("panelOrderFilter").addEventListener("change",renderPanelOrders);
const panelSaleRoles={super_admin:["chef_master","ultra_master","master_revenda"],chef_master:["ultra_master","master_revenda"],ultra_master:["master_revenda"],master_revenda:[]};
const founderMonthlyPanelPrices=Object.freeze({master_revenda:50,ultra_master:100,chef_master:150});
function syncFounderPanelPrice(force=false){
 const f=$("panelSaleForm").elements,monthly=f.mode.value==="monthly",founder=role==="super_admin";
 f.days.disabled=!monthly;f.days.value="30";
 $("offerPriceCaption").textContent=monthly?"Mensalidade (R$)":founder?"Crédito (R$)":"Crédito (mínimo R$ 2,50)";
 f.price.readOnly=monthly||founder;
 f.price.min=monthly?"0.01":founder?"2.00":"2.50";
 if(monthly)f.price.value=founderMonthlyPanelPrices[f.role.value].toFixed(2);
 else if(founder||force||!f.price.value)f.price.value=f.price.min;
}
$("panelSaleRole").addEventListener("change",()=>syncFounderPanelPrice(true));
$("panelSaleForm").elements.mode.addEventListener("change",()=>syncFounderPanelPrice(true));
const founderInviteRoles=["master_revenda","ultra_master","chef_master"];
async function prepareFounderInvite(kind){
 if(role!=="super_admin"||!token)return;
 const g=generation, result=$("founderInviteResult"), button=$("founderInviteButton");
 if(!result||!button)return;
 const copyButton=button.parentElement.querySelector("button[data-invite-copy]");
 const shareWindow=kind==="whatsapp"?window.open("about:blank","_blank"):null;
 if(shareWindow)shareWindow.opener=null;
 const amounts=founderInviteRoles.map(r=>{
  const input=$("founderInvitePrice_"+r), value=Number(input.value);
  const cents=Math.round(value*100);
  if(!input.reportValidity()||!Number.isSafeInteger(cents)||cents<1||cents>100000000)throw Error("Confira o preço de "+titles[r]+".");
  return {role:r,price_cents:cents};
 });
 button.disabled=true;if(copyButton)copyButton.disabled=true;result.replaceChildren(element("p","Preparando um convite com os três painéis..."));
 try{
  const out=await api("/api/panel-sale/offers");
  if(g!==generation||!token||role!=="super_admin")return;
  if(out.mode!=="simulation"||out.payment_enabled!==false||!Array.isArray(out.offers))throw Error("Não foi possível consultar as ofertas de teste.");
  const ids=[];
  for(const item of amounts){
   const existing=out.offers.find(r=>r.active===true&&r.role===item.role&&r.mode==="monthly"&&r.days===30&&r.price_cents===item.price_cents&&/^[A-Za-z0-9_-]{32}$/.test(r.offer_id));
   if(existing){ids.push(existing.offer_id);continue;}
   const created=await api("/api/panel-sale/offers","POST",{...item,mode:"monthly",days:30});
   if(g!==generation||!token||role!=="super_admin")return;
   if(created.mode!=="simulation"||created.payment_enabled!==false||!/^[A-Za-z0-9_-]{32}$/.test(created.offer_id))throw Error("Oferta de teste não confirmada.");
   ids.push(created.offer_id);
  }
  if(new Set(ids).size!==3)throw Error("As três opções precisam ser distintas.");
  const url=new URL("/panel-sale/"+ids[0],location.origin);url.hash="convite="+ids.join(",");
  const href=url.href, preview=element("a","Abrir convite do comprador");preview.href=href;preview.target="_blank";preview.rel="noopener noreferrer";
  const share=whatsappSaleLink(href,"Olá! Escolha seu painel IVEPLAY neste convite de cadastro de teste, sem pagamento real:");
  result.replaceChildren(element("p","Convite único pronto. Somente homologação, sem pagamentos reais."));
  if(kind==="whatsapp"){if(shareWindow)shareWindow.location.href=share.href;else result.append(share);}
  else if(kind==="copy"){try{await copy(href);result.append(element("p","Link copiado."));}catch(_){const field=element("input");field.value=href;field.readOnly=true;result.append(field);field.select();}}
  else{if(shareWindow)shareWindow.close();}
 }catch(e){if(shareWindow)shareWindow.close();if(g===generation)result.replaceChildren(element("p","Não foi possível preparar o convite completo. Tente novamente. "+e.message));}
 finally{if(g===generation){button.disabled=false;if(copyButton)copyButton.disabled=false;}else if(shareWindow)shareWindow.close();}
}
function setupFounderInvite(){
 const box=$("founderInvite"), management=$("panelOfferManagement");
 if(role!=="super_admin"){box.hidden=true;box.replaceChildren();management.hidden=false;management.open=true;return;}
 box.hidden=false;
 if($("founderInviteButton"))return;
 management.open=false;management.hidden=true;
 const result=element("div");result.id="founderInviteResult";result.setAttribute("role","status");
 const button=action("Enviar convite por WhatsApp",()=>prepareFounderInvite("whatsapp"));button.id="founderInviteButton";button.style.background="#25D366";button.style.color="#102d1b";
 const copyButton=action("Copiar link do convite",()=>prepareFounderInvite("copy"));copyButton.setAttribute("data-invite-copy","true");
 const prices=element("details"), summary=element("summary","Mensalidades por painel");
 prices.append(summary);
 for(const r of founderInviteRoles){
  const label=element("label",titles[r]+" — R$ / 30 dias"),input=element("input");
  input.id="founderInvitePrice_"+r;input.type="number";input.min="0.01";input.max="1000000";input.step="0.01";input.required=true;input.readOnly=true;input.value=founderMonthlyPanelPrices[r].toFixed(2);
  label.append(input);prices.append(label);
 }
 prices.append(element("small","Preços fixos por 30 dias. Convite de teste sem pagamento real."));
 box.append(element("h3","Convite de cadastro"),element("p","Envie um único link. O comprador escolhe o painel e realiza seu próprio cadastro."),button,copyButton,prices,result);
}
function clearPanelSale(){
 $("founderInvite").replaceChildren();$("founderInvite").hidden=true;
 $("panelCustomerInviteShortcut")?.remove();
 const section=$("panelSalesSection");if(!section)return;
 section.hidden=true;$("panelOffersList").replaceChildren();$("panelOffersStatus").textContent="";panelOrders=[];$("panelOrdersList").replaceChildren();$("panelOrdersSummary").replaceChildren();$("panelOrdersStatus").textContent="";$("panelOrderFilter").value="all";$("panelSaleForm").reset();$("panelSaleRole").replaceChildren();$("panelSaleResult").replaceChildren();
}
function setupPanelSale(){
 const section=$("panelSalesSection"), allowed=panelSaleRoles[role]||[];
 if(!allowed.length){clearPanelSale();return;}
 const select=$("panelSaleRole"), previous=select.value;select.replaceChildren();
 for(const r of allowed){const option=element("option",titles[r]);option.value=r;select.append(option);}
 if(allowed.includes(previous))select.value=previous;
 syncFounderPanelPrice();
 section.hidden=false;
 setupFounderInvite();
 if(!$("panelCustomerInviteShortcut")){
  const shortcut=action("Enviar convite de cadastro",async()=>{openPanelView("salesSection");window.iveReveal?.("panelSalesSection");if(role==="super_admin"){$("founderInvite").scrollIntoView({block:"start"});}else{$("panelSaleForm").scrollIntoView({block:"start"});}});shortcut.id="panelCustomerInviteShortcut";
  $("panelForm").before(shortcut);
 }
}
form("panelSaleForm",async(d)=>{
 const g=generation;
 if(!(panelSaleRoles[role]||[]).includes(d.role))throw Error("Painel não autorizado.");
 if(!/^\d+(?:\.\d{1,2})?$/.test(d.price))throw Error("Informe um preço válido.");
 const parts=d.price.split("."), cents=Number(parts[0])*100+Number((parts[1]||"").padEnd(2,"0"));
 if(!Number.isSafeInteger(cents)||cents<1||cents>100000000)throw Error("Preço inválido.");
 const out=await api("/api/panel-sale/offers","POST",{role:d.role,mode:d.mode,days:d.mode==="monthly"?Number(d.days):null,price_cents:cents});
 if(g!==generation)return;
 if(out.payment_enabled!==false||out.mode!=="simulation"||!/^[A-Za-z0-9_-]{32}$/.test(out.offer_id))throw Error("Oferta não reconhecida.");
 const result=$("panelSaleResult");
 const url=new URL("/panel-sale/"+out.offer_id,location.origin).href;
 const checkoutLink=element("a","Abrir cadastro do comprador (teste)");checkoutLink.href=url;checkoutLink.target="_blank";checkoutLink.rel="noopener noreferrer";
 result.replaceChildren(element("p", "Oferta de teste (sem pagamento real) criada: "+titles[d.role]+" — "+money(cents)+"."),checkoutLink,whatsappSaleLink(url,"Olá! Segue o link de cadastro do comprador IVEPLAY. Demonstração, sem pagamento real:"),action("Copiar link de cadastro (teste)",()=>{if(g===generation&&token)return copy(url);}));
 await loadPanelOffers();
});

function syncIptvOffer(){
 const f=$("iptvOfferForm"), enabled=f.elements.enabled.checked;
 $("iptvOfferFields").hidden=!enabled;
 $("iptvSupplierFields").hidden=!enabled;
 f.elements.monthly_price.disabled=!enabled;
 f.elements.monthly_price.required=enabled;
 if(!enabled)f.elements.monthly_price.value="";
}
function clearIptvOffer(){
 $("iptvOfferForm").reset();syncIptvOffer();
 $("iptvOfferStatus").textContent="";
 $("iptvSupplierForm").reset();
 $("iptvSupplierStatus").textContent="";
}
function listSettingsRequests(me){
 if(me.list_settings_available!==false)return [loadIptvOffer(),loadIptvSupplier()];
 $("iptvOfferForm").hidden=true;
 $("iptvSupplierForm").hidden=true;
 $("iptvSupplierFields").hidden=true;
 $("iptvOfferStatus").textContent="Configuração de listas indisponível neste painel.";
 return [];
}
async function optionalListSettings(path,formId,statusId){
 const g=generation;
 try{
  const out=await api(path);
  if(g===generation)$(formId).hidden=false;
  return out;
 }catch(err){
  if(err.httpStatus!==404)throw err;
  if(g===generation){
   $(formId).hidden=true;
   $(statusId).textContent="Configuração de listas indisponível neste painel.";
   if(formId==="iptvOfferForm")$("iptvSupplierFields").hidden=true;
  }
  return null;
 }
}
async function loadIptvOffer(){
 const g=generation, out=await optionalListSettings("/api/iptv/offer","iptvOfferForm","iptvOfferStatus");
 if(!out||g!==generation)return;
 const f=$("iptvOfferForm");
 f.elements.enabled.checked=out.enabled===true;
 syncIptvOffer();
 if(out.enabled)f.elements.monthly_price.value=(out.monthly_price_cents/100).toFixed(2);
 $("iptvOfferStatus").textContent=out.enabled?"Oferta registrada. Integração automática pendente.":"Venda de listas desativada.";
}
$("iptvOfferForm").elements.enabled.onchange=syncIptvOffer;
form("iptvOfferForm",async(d,f)=>{
 const enabled=f.elements.enabled.checked;
 const cents=enabled?Math.round(Number(d.monthly_price)*100):null;
 if(enabled&&(!Number.isSafeInteger(cents)||cents<1||cents>10000000))throw Error("Preço inválido.");
 await api("/api/iptv/offer","PUT",{enabled,monthly_price_cents:cents});
 await loadIptvOffer();
 $("notice").textContent="Configuração de listas salva.";
});

async function loadIptvSupplier(){
 const g=generation, out=await optionalListSettings("/api/iptv/supplier-draft","iptvSupplierForm","iptvSupplierStatus");
 if(!out||g!==generation)return;
 $("iptvSupplierForm").elements.name.value=out.name||"";
 $("iptvSupplierStatus").textContent=out.status==="pending_validation"?"Cadastro preliminar salvo. Aguardando validação da integração.":"Nenhum fornecedor cadastrado.";
}
form("iptvSupplierForm",async(d)=>{
 const g=generation;
 if(!$("iptvOfferForm").elements.enabled.checked)throw Error("Habilite a venda de listas de streaming.");
 await api("/api/iptv/supplier-draft","PUT",{name:d.name.trim()});
 if(g!==generation)return;
 await loadIptvSupplier();
 $("notice").textContent="Cadastro preliminar do fornecedor salvo.";
});

const helpGuides=[
 {topic:"mac",label:"Vincular cliente / MAC",words:/mac|vincul|ativ|renov|venc|bloque/,answer:"Em Clientes / MAC, selecione o aplicativo, informe o MAC virtual e o código de vinculação do cliente e toque em Vincular cliente. Consulte os registros para verificar a validade e as ações disponíveis. Confirme o pagamento antes de ativar ou renovar."},
 {topic:"apps",label:"Baixar aplicativos",words:/baix|download|aplicativo|apk|instal/,answer:"Abra Central de aplicativos. Os aplicativos publicados pelo fundador exibem os links de download e os códigos Downloader quando cadastrados. Compartilhe somente esses links oficiais."},
 {topic:"creditos",label:"Créditos",words:/cr[eé]dit|saldo/,answer:"Veja seu saldo na Visão geral e os registros no Histórico de créditos. Para adquirir créditos, procure seu revendedor responsável. As operações disponíveis dependem do seu tipo de painel."},
 {label:"Vendas e PIX",words:/pix|pagamento|vend|pre[cç]o|assinatura/,answer:"Na Central de vendas ou na Carteira, confira o vínculo com o Mercado Pago. Para revendas, escolha Conectar Mercado Pago, autorize sua conta e confira o final da conta antes de confirmar o vínculo."},
 {label:"Listas de streaming",words:/lista|streaming|fornecedor|http|xtream/,answer:"Em Configurações, habilite a oferta de listas de streaming, informe o valor e cadastre o nome do fornecedor autorizado. A emissão automática ainda depende de integração validada. O cliente precisa de MAC ativo para usar as versões integradas."},
 {topic:"revendas",label:"Criar revendedores",words:/revend|painel|ultra|master/,roles:["super_admin","chef_master","ultra_master"],answer:"Abra Revendedores para cadastrar um painel do nível permitido pela sua conta. Selecione o tipo, informe os dados e a validade e confirme. Cada revendedor administra somente a rede permitida."},
 {topic:"seguranca",label:"Senha e segurança",words:/senha|seguran|sess[aã]o|acesso/,answer:"Em Configurações, procure Segurança da conta. Use Alterar senha ou Encerrar todas as sessões quando necessário. Não compartilhe senhas, códigos ou chaves com terceiros."}
];
function hidePanelHelp(){
 const w=$("helpWindow");if(!w)return;
 w.hidden=true;$("helpBubble").setAttribute("aria-expanded","false");
}
let helpChatEpoch=0;
function closePanelHelp(){
 helpChatEpoch++;
 foguetinhoContext=[];foguetinhoChatBusy=false;foguetinhoConsent=false;
 $("helpForm").querySelector(".helpSend").disabled=false;
 hidePanelHelp();
 $("helpQuestion").value="";$("helpQuestion").style.height="";
 $("helpMessages").replaceChildren();$("helpTopics").replaceChildren();$("helpRole").textContent="";
 $("helpEmojiPicker").hidden=true;
}
function permittedHelp(){return helpGuides.filter(g=>!g.roles||g.roles.includes(role));}
function appendHelpMessage(value,kind){
 const m=element("div",undefined,"helpMessage "+kind);
 if(kind==="helpAssistant"){
  const parts=String(value).split(/(\*\*[^*\n]+\*\*)/g);
  for(const part of parts){
   if(part.startsWith("**")&&part.endsWith("**")&&part.length>4){
    const strong=document.createElement("strong");strong.textContent=part.slice(2,-2);m.append(strong);
   }else m.append(document.createTextNode(part));
  }
 }else m.textContent=String(value);
 $("helpMessages").append(m);
 while($("helpMessages").childElementCount>100)$("helpMessages").firstElementChild.remove();
 const surface=$("helpMessages").closest(".helpChatSurface");
 if(surface)surface.scrollTop=surface.scrollHeight;
 else $("helpMessages").scrollTop=$("helpMessages").scrollHeight;
}
let foguetinhoContext=[],foguetinhoChatBusy=false,foguetinhoConsent=false;
async function sendHelpQuestion(question,guide){
 if(!token||!Object.hasOwn(titles,role)||!question.trim()||foguetinhoChatBusy)return;
 if(guide){
  appendHelpMessage(question,"helpUser");
  const match=guide||permittedHelp().find(g=>g.words.test(question));
  appendHelpMessage(match?match.answer:"Ainda não tenho uma orientação específica sobre essa dúvida. Selecione um assunto ou consulte seu revendedor responsável.","helpAssistant");
  return;
 }
 const simple=question.trim().toLocaleLowerCase("pt-BR").replace(/[.!?]+$/,"").trim();
 const local={"ok":"Certo! 🚀 Estou à disposição.","obrigado":"De nada! 🚀","obrigada":"De nada! 🚀","valeu":"Disponha! 🚀","tenho outra dúvida":"Claro! Qual é sua dúvida?"};
 if(Object.hasOwn(local,simple)){appendHelpMessage(question,"helpUser");appendHelpMessage(local[simple],"helpAssistant");return;}
 if(!foguetinhoConsent){
  if(!confirm("As perguntas livres e o contexto recente serão enviados ao Google Gemini para gerar respostas. Não envie senhas, chaves, dados de clientes ou informações confidenciais. Continuar?"))return;
  foguetinhoConsent=true;
 }
 const epoch=helpChatEpoch,g=generation,session=token;
 const valid=()=>epoch===helpChatEpoch&&g===generation&&session===token&&!$("helpWindow").hidden;
 const button=$("helpForm").querySelector(".helpSend");
 foguetinhoChatBusy=true;button.disabled=true;
 appendHelpMessage(question,"helpUser");
 const pending=element("div","Foguetinho está respondendo…","helpMessage helpAssistant");
 $("helpMessages").append(pending);
 const surface=$("helpMessages").closest(".helpChatSurface");if(surface)surface.scrollTop=surface.scrollHeight;
 const messages=[...foguetinhoContext.slice(-6),{role:"user",text:question}];
 try{
  const result=await api("/api/founder/foguetinho/chat","POST",{messages});
  if(!valid())return;
  if(result.ok!==true||typeof result.answer!=="string"||!result.answer.trim()||result.answer.length>2000)throw Error("Invalid response");
  pending.remove();appendHelpMessage(result.answer,"helpAssistant");
  foguetinhoContext=[...messages,{role:"model",text:result.answer}].slice(-6);
 }catch(e){
  if(valid()){
   pending.remove();
   const notices={interval:"Aguarde até 60 segundos e tente novamente. O limite de mensagens por minuto protege a disponibilidade da IA.",personal_daily:"Você atingiu sua cota diária de perguntas à IA. Os atalhos de orientação continuam disponíveis.",platform_daily:"A cota compartilhada da IA foi atingida hoje. Os atalhos de orientação continuam disponíveis."};appendHelpMessage(notices[e.quotaReason]||(String(e.message).includes("429")?"Limite de teste atingido. Os atalhos de orientação continuam disponíveis.":"Não consegui conectar ao Gemini agora. Verifique a integração e tente novamente."),"helpAssistant");
  }
 }finally{
  if(epoch===helpChatEpoch){foguetinhoChatBusy=false;button.disabled=false;}
 }
}
let foguetinhoPilotBusy=false;
async function foguetinhoGeminiPilot(button){
 if(role!=="super_admin"||!token||foguetinhoPilotBusy)return;
 if(!confirm("Enviar uma saudação de teste fixa ao Gemini? Nenhuma mensagem privada ou dado do projeto será enviado."))return;
 const g=generation,session=token,epoch=helpChatEpoch;
 foguetinhoPilotBusy=true;button.disabled=true;
 appendHelpMessage("Testar inteligência artificial","helpUser");
 try{
  const result=await api("/api/founder/foguetinho/test","POST",{confirm:"GEMINI_TEST"});
  if(g!==generation||session!==token||epoch!==helpChatEpoch)return;
  if(result.ok!==true||typeof result.answer!=="string"||!result.answer.trim()||result.answer.length>1000)throw Error("Invalid test response");
  appendHelpMessage("Gemini conectado: "+result.answer,"helpAssistant");
 }catch(_){
  if(g===generation&&session===token&&epoch===helpChatEpoch)appendHelpMessage("Teste Gemini não confirmado. Verifique a configuração ou o limite diário de três testes.","helpAssistant");
 }finally{
  foguetinhoPilotBusy=false;
  button.disabled=false;
 }
}
function openPanelHelp(){
 if(!token||!Object.hasOwn(titles,role))return;
 const w=$("helpWindow");if(!w.hidden)return;
 $("helpRole").textContent=titles[role]+" — guia de uso";
 if(!$("helpMessages").childElementCount){appendHelpMessage("Olá! 🚀 Em que posso ajudar com seu painel?","helpAssistant");}
 $("helpTopics").replaceChildren();
 for(const guide of permittedHelp()){
  const b=element("button");b.type="button";
  const symbols={"Vincular cliente / MAC":"users","Baixar aplicativos":"download","Créditos":"coins","Vendas e PIX":"pix","Listas de streaming":"play","Criar revendedores":"crown","Senha e segurança":"key"};
  b.append(window.walletIcon(symbols[guide.label]||"info"),document.createTextNode(guide.label));
  b.onclick=()=>sendHelpQuestion(guide.label,guide);
  $("helpTopics").append(b);
 }
 w.hidden=false;$("helpBubble").setAttribute("aria-expanded","true");
}
$("helpBubble").addEventListener("click",()=>{if($("helpWindow").hidden)openPanelHelp();else closePanelHelp();});
$("founderHelpOpen").addEventListener("click",()=>{if(role==="super_admin")openPanelHelp();});
$("helpClose").addEventListener("click",()=>{closePanelHelp();$("helpBubble").focus();});
const helpEmojiPicker=$("helpEmojiPicker");
function closeHelpEmoji(){helpEmojiPicker.hidden=true;$("helpEmoji").setAttribute("aria-expanded","false");}
for(const emoji of ["😀","😊","😂","👍","🙏","❤️","🚀","✅","👏","🤔","😃","🎉"]){
 const button=element("button",emoji);button.type="button";button.setAttribute("aria-label","Inserir "+emoji);
 button.onclick=()=>{const field=$("helpQuestion");const start=field.selectionStart??field.value.length;const end=field.selectionEnd??start;if(field.value.length-(end-start)+emoji.length<=field.maxLength)field.setRangeText(emoji,start,end,"end");closeHelpEmoji();field.focus();};
 helpEmojiPicker.append(button);
}
$("helpEmoji").onclick=()=>{helpEmojiPicker.hidden=!helpEmojiPicker.hidden;$("helpEmoji").setAttribute("aria-expanded",String(!helpEmojiPicker.hidden));};
$("helpClose").addEventListener("click",closeHelpEmoji);
const helpComposerField=$("helpQuestion");
function resizeHelpComposer(){
 helpComposerField.style.height="auto";
 const limit=Math.max(64,Math.min(180,Math.floor(window.innerHeight*.28)));
 helpComposerField.style.height=Math.min(limit,helpComposerField.scrollHeight+2)+"px";
}
helpComposerField.addEventListener("input",resizeHelpComposer);
$("helpForm").addEventListener("submit",e=>{
 e.preventDefault();if(foguetinhoChatBusy)return;closeHelpEmoji();sendHelpQuestion(helpComposerField.value.trim());helpComposerField.value="";resizeHelpComposer();
});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("helpWindow").hidden){closePanelHelp();$("helpBubble").focus();}});

// Restore only through the server-validated HttpOnly cookie, never local storage.
async function resumeRememberedPanel(){
 if(needsExplicitLogin()||loginStarted||token||busy)return;
 const start=generation;
 const stale=()=>start!==generation||loginStarted||token||busy;
 let out,account;
 try{
  const panel=new URLSearchParams(location.search).get("panel");
  out=await api("/api/session/resume","POST",panel?{panel}:{});
  if(stale()||(panel&&out.role!==panel))return;
  account=await checkedAccount(out);
 }catch{return;}
 if(!stale())await run(()=>enterPanel(out,account));
}
resumeRememberedPanel();
