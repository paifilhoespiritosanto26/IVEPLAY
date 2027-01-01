"use strict";
(async()=>{
 const id=location.pathname.split("/").pop(), title=document.getElementById("offerTitle"), status=document.getElementById("status");
 const names={chef_master:"CHEF ULTRA MASTER",ultra_master:"ULTRA MASTER",master_revenda:"MASTER REVENDAS"};
 try{
  const get=id=>document.getElementById(id);
  const emailBox=get("emailCheck"),sendCode=get("sendEnrollment"),otp=get("enrollmentCode"),verifyCode=get("confirmEnrollment"),otpNote=get("enrollmentStatus");
  const manual=/^#confirmar=[0-9a-f]{64}$/.test(location.hash||"");
  let ticket="",identity="",approved="",validUntil=0,revision=0;
  function clearProof(message){
   revision++;
   ticket=identity=approved="";
   validUntil=0;
   otp.value="";
   get("enrollmentLabel").hidden=verifyCode.hidden=true;
   otpNote.textContent=message;
   sendCode.textContent="Enviar código por e-mail";
  }
  const enrollment=async body=>{
   const res=await fetch("/api/panel-enrollment",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(30000)});
   if(!res.ok)throw Error(res.status===429?"Aguarde antes de reenviar.":res.status===409?"Usuário ou e-mail indisponível. Confira os dados.":body.action==="confirm"?"Código inválido ou vencido. Confira o código mais recente.":"Não foi possível enviar o código. Confira os dados e tente novamente.");
   return res.json();
  };
  const showCode=key=>{
   ticket=key;otp.value="";get("enrollmentLabel").hidden=false;verifyCode.hidden=false;
   otpNote.textContent="Digite o código enviado por e-mail. Ele vale 10 minutos.";
   otp.focus();
  };
  if(manual||/^#venda=/.test(location.hash)){
   verifyCode.onclick=async()=>{
    if(!/^[0-9]{6}$/.test(otp.value.trim())){otpNote.textContent="Digite os 6 números do código.";return;}
    if(!ticket||verifyCode.disabled)return;
    const started=revision;
    verifyCode.disabled=sendCode.disabled=true;
    try{
     await enrollment({action:"confirm",ticket,code:otp.value.trim()});
     if(started!==revision)return;
     approved=identity;validUntil=Date.now()+1800000;
     otp.value="";get("enrollmentLabel").hidden=verifyCode.hidden=true;
     otpNote.textContent=manual?"E-mail confirmado. Avise o vendedor para concluir o cadastro em até 30 minutos.":"E-mail confirmado. Você já pode gerar o Pix em até 30 minutos.";
    }catch(err){if(started===revision)otpNote.textContent=err.message;}
    finally{verifyCode.disabled=sendCode.disabled=false;}
   };
  }
  if(manual){
   document.querySelector("header h1").textContent="Cadastro de painel";
   document.querySelector("header p").textContent="Confirme somente se você solicitou este cadastro.";
   document.querySelector(".notice").textContent="Não compartilhe o código com ninguém.";
   document.querySelector(".payment-placeholder").hidden=true;
   title.textContent="E-mail de recuperação";status.textContent="";
   emailBox.hidden=false;sendCode.hidden=true;
   showCode(location.hash.slice("#confirmar=".length));
   return;
  }
  const sample=location.pathname==="/static/panel-sale.html"&&location.search==="?previa=1";
  const sale=location.pathname==="/static/panel-sale.html"&&!location.search&&/^#venda=[A-Za-z0-9_-]{43}$/.test(location.hash);
  if(!sale&&!sample&&!/^[A-Za-z0-9_-]{32}$/.test(id))throw Error();
  // A shared invitation lists existing offers; checkout still validates each offer server-side.
  if(!sample&&location.hash.startsWith("#convite=")){
   const ids=location.hash.slice("#convite=".length).split(",");
   if(ids.length<1||ids.length>20||ids[0]!==id||new Set(ids).size!==ids.length||ids.some(x=>!/^[A-Za-z0-9_-]{32}$/.test(x)))throw Error();
   document.querySelector(".checkout-registration").hidden=true;
   document.querySelector(".payment-placeholder").hidden=true;
   document.querySelector(".checkout-grid").classList.add("invite-grid");
   document.querySelector("header h1").textContent="Escolha seu painel";
   document.querySelector("header p").textContent="Selecione uma opção para continuar ao seu cadastro e pagamento de teste.";
   title.textContent="Painéis disponíveis";
   status.textContent="Consultando opções de cadastro...";
   const area=document.createElement("div");
   area.setAttribute("aria-label","Painéis disponíveis");area.className="invite-options";
   title.parentElement.append(area);
   const options=await Promise.allSettled(ids.map(async offerId=>{
    const res=await fetch("/api/panel-sale/offers/"+encodeURIComponent(offerId),{cache:"no-store",credentials:"omit",signal:AbortSignal.timeout(10000)});
    if(!res.ok)throw Error();
    const o=await res.json();
    if(o.offer_id!==offerId||o.environment!=="simulation"||o.payment_enabled!==false||!Object.hasOwn(names,o.role)||o.currency!=="BRL"||!Number.isSafeInteger(o.price_cents)||o.price_cents<1||o.price_cents>100000000||!["monthly","credits"].includes(o.mode)||(o.mode==="monthly"&&(!Number.isInteger(o.days)||o.days<1||o.days>31)))throw Error();
    return o;
   }));
   let count=0;
   for(const item of options){
    if(item.status!=="fulfilled")continue;
    const o=item.value,card=document.createElement("section"),heading=document.createElement("h3"),plan=document.createElement("p"),link=document.createElement("a");
    heading.textContent=names[o.role];
    plan.textContent=(o.mode==="monthly"?"Mensal — "+o.days+" dias":"Por créditos")+" • "+(o.price_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
    link.textContent="Escolher painel";link.className="invite-choice";
    link.href="/panel-sale/"+o.offer_id;
    card.append(heading,plan,link);area.append(card);count++;
   }
   status.textContent=count?"Escolha uma das ofertas disponíveis. Ambiente de teste: não pague com dinheiro real.":"Nenhuma oferta disponível. Solicite um novo convite ao vendedor.";
   return;
  }

  const form=document.getElementById("previewForm");
  const readBuyer=()=>{
   const f=form.elements;
   const data={};
   for(const key of ["full_name","email","whatsapp","username","password","confirm_password"]){
    data[key]=key.includes("password")?f[key].value:f[key].value.trim();
    f[key].setCustomValidity("");
   }
   if(data.full_name.length<2)f.full_name.setCustomValidity("Informe seu nome completo.");
   if(!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.email))f.email.setCustomValidity("Informe um e-mail válido.");
   if(!/^\+?[0-9 ()-]{10,25}$/.test(data.whatsapp)||!/^\d{10,15}$/.test(data.whatsapp.replace(/\D/g,"")))f.whatsapp.setCustomValidity("Informe o telefone com DDD, de 10 a 15 dígitos.");
   if(!/^[A-Za-z0-9_.@-]{1,80}$/.test(data.username))f.username.setCustomValidity("Use letras sem acento, números, ponto, @, hífen ou sublinhado.");
   if(!data.password.trim()||data.password.length<8)f.password.setCustomValidity("Use pelo menos 8 caracteres.");
   if(data.password!==data.confirm_password)f.confirm_password.setCustomValidity("As senhas não conferem.");
   return form.reportValidity()?data:null;
  };
  const finishForm=()=>{form.reset();form.hidden=true;};
  const button=document.getElementById("simulatePurchase");
  const brl=cents=>(cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
  function choose(plans,unit,max,button,preview,changed,limited=false){
   const section=document.createElement("div");
   section.className="buyer-choice";
   const roles=document.createElement("div"),modes=document.createElement("div");
   roles.className="sample-plans";modes.className="mode-buttons";
   const heading=document.createElement("h3");heading.textContent="Como deseja contratar?";
   const label=document.createElement("label");label.textContent="Quantidade de créditos";
   const count=document.createElement("input");
   count.type="number";count.inputMode="numeric";count.min="1";count.max=String(max);count.step="1";count.required=true;count.placeholder="Digite a quantidade";
   label.append(count);
   const hint=document.createElement("p"),price=document.getElementById("offerPrice"),summary=document.getElementById("offerPlan");
   hint.className="unit-hint";
   section.append(roles,heading,modes,label,hint);
   title.textContent="Escolha seu painel";
   title.parentElement.insertBefore(section,summary);
   let current,mode;
   const options={};
   const selected=()=>{
    if(!current||!mode)return null;
    const qty=mode==="credits"?Number(count.value):0;
    if(mode==="credits"&&(!/^[1-9][0-9]*$/.test(count.value)||!Number.isSafeInteger(qty)||qty>max))return null;
    return {role:current.role,mode,quantity:qty,total:mode==="monthly"?current.monthly:qty*unit};
   };
   function render(){
    changed();
    const credits=mode==="credits",choice=selected();
    label.hidden=!credits;count.disabled=!credits;hint.hidden=!credits;
    hint.textContent=brl(unit)+" por crédito • Sem mensalidade"+(limited?" • Máximo de "+max.toLocaleString("pt-BR")+" créditos":"");
    for(const [key,el] of Object.entries(options))el.setAttribute("aria-pressed",String(mode===key));
    summary.textContent=choice?(credits?choice.quantity+" × "+brl(unit):"Acesso mensal • 30 dias"):(credits?"Informe entre 1 e "+max.toLocaleString("pt-BR")+" créditos.":"Escolha a modalidade.");
    price.textContent=choice?"Total "+brl(choice.total):"";
    button.disabled=!choice;
    button.textContent=preview?"Validar cadastro":choice?"Gerar PIX de "+brl(choice.total):"Gerar PIX";
   }
   for(const [key,text] of [["monthly","Por mês"],["credits","Por créditos"]]){
    const option=document.createElement("button");option.type="button";option.textContent=text;
    option.onclick=()=>{mode=key;render();if(key==="credits")count.focus();};
    modes.append(option);options[key]=option;
   }
   for(const plan of plans){
    if(!Object.hasOwn(names,plan.role)||(!plan.monthly&&!plan.credits))throw Error();
    const item=document.createElement("button");item.type="button";
    item.textContent=names[plan.role]+(plan.monthly?" • "+brl(plan.monthly)+"/mês":" • Por créditos");
    item.onclick=()=>{
     for(const el of roles.children)el.setAttribute("aria-pressed",String(el===item));
     current=plan;options.monthly.hidden=!plan.monthly;options.credits.hidden=!plan.credits;
     mode=plan.monthly&&plan.credits?null:plan.monthly?"monthly":"credits";
     render();
    };
    roles.append(item);
   }
   count.oninput=render;
   heading.hidden=modes.hidden=label.hidden=hint.hidden=true;
   for(const item of roles.children){
    const select=item.onclick;
    item.onclick=()=>{heading.hidden=modes.hidden=false;select();};
   }
   if(roles.children.length===1)roles.children[0].onclick();
   else{button.disabled=true;summary.textContent="Selecione o painel para ver as modalidades.";price.textContent="";}
   return {section,selected,render};
  }
  if(sale){
   const invite=location.hash.slice(7);
   const storage="iveplay-panel-sale:"+invite;
   const secret=localStorage.getItem(storage)||Array.from(crypto.getRandomValues(new Uint8Array(32)),n=>n.toString(16).padStart(2,"0")).join("");
   localStorage.setItem(storage,secret);
   const area=document.querySelector(".payment-placeholder");
   const notice=document.querySelector(".notice");
   notice.textContent="Venda de painel • Pagamento único por PIX via Mercado Pago";
   status.textContent="Consultando convite...";
   area.replaceChildren();
   area.hidden=true;
   form.onsubmit=e=>e.preventDefault();
   form.querySelector("small").textContent="Use um e-mail pessoal ao qual você tenha acesso.";
   const submit=document.createElement("button");
   submit.type="button";submit.hidden=true;
   form.parentElement.append(submit);
   const refresh=document.createElement("button");
   refresh.type="button";refresh.textContent="Consultar o mesmo pedido";refresh.hidden=true;
   area.parentElement.append(refresh);
   let busy=false,timer,amount,attempts=0,menu;
   const identify=b=>JSON.stringify([b.email.toLowerCase(),b.username.toLowerCase()]);
   const currentIdentity=()=>identify({
    email:form.elements.email.value.trim(),username:form.elements.username.value.trim()
   });
   const changed=()=>{
    if(identity&&currentIdentity()!==identity)
     clearProof("O usuário ou e-mail mudou. Solicite outro código para confirmar os novos dados.");
   };
   form.elements.email.oninput=form.elements.username.oninput=changed;
   sendCode.onclick=async()=>{
    if(sendCode.disabled)return;
    changed();
    const buyer=readBuyer();
    if(!buyer)return;
    identity=identify(buyer);
    const started=revision;
    sendCode.disabled=verifyCode.disabled=true;
    otpNote.textContent="Enviando...";
    try{
     const out=await enrollment({action:"purchase",invite,secret,email:buyer.email,username:buyer.username});
     changed();
     if(started!==revision)return;
     approved="";sendCode.textContent="Reenviar código";
     showCode(out.ticket);
    }catch(err){if(started===revision)otpNote.textContent=err.message;}
    finally{sendCode.disabled=verifyCode.disabled=false;}
   };
   const update=async buyer=>{
    if(busy)return;
    clearTimeout(timer);busy=true;submit.disabled=true;refresh.disabled=true;
    try{
     const body={invite,secret,action:"status"};
     if(buyer){
      Object.assign(body,{action:"start",buyer,confirm:"PIX_PANEL_30_DAYS"});
      if(menu){
       const choice=menu.selected();
       if(!choice)throw Error();
       body.confirm="PIX_PANEL_CHOICE";body.selection=choice;
       menu.section.inert=true;
      }
     }
     const res=await fetch("/api/panel-pix",{method:"POST",credentials:"omit",cache:"no-store",
        headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(30000)});
     if(res.status===409&&(await res.json()).error==="stock_unavailable"){
      if(menu){menu.section.remove();menu=null;}
      title.textContent="Quantidade indisponível";
      document.getElementById("offerPrice").textContent="";
      document.getElementById("offerPlan").textContent="Consulte as opções atualizadas ou fale com o vendedor.";
      status.textContent="Nenhum PIX foi gerado nesta tentativa.";
      submit.hidden=true;refresh.hidden=false;refresh.textContent="Atualizar opções";return;
     }
     if(!res.ok)throw Error();
     const out=await res.json();
     if(out.status==="open"&&out.plans){
      refresh.hidden=true;refresh.textContent="Consultar o mesmo pedido";
      if(menu)menu.section.remove();
      emailBox.hidden=false;form.hidden=false;submit.hidden=false;
      status.textContent="Confira o plano e seus dados antes de gerar o PIX.";
      menu=choose(out.plans,out.unit,out.max,submit,false,()=>{},out.limited);
      return;
     }
     if(!Object.hasOwn(names,out.role))throw Error();
     if(menu){menu.section.remove();menu=null;}
     title.textContent=names[out.role];
     document.getElementById("offerPlan").textContent=out.mode==="credits"?out.quantity+" créditos • Sem mensalidade":"Acesso por 30 dias";
     if(out.price_cents)document.getElementById("offerPrice").textContent="Total "+brl(out.price_cents);
     refresh.hidden=true;
     if(out.status==="open"){
      if(!Number.isSafeInteger(out.price_cents)||out.price_cents<=0)throw Error();
      amount=(out.price_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
      document.getElementById("offerPrice").textContent=amount;
      emailBox.hidden=false;form.hidden=false;submit.hidden=false;submit.textContent="Gerar PIX de "+amount;
      status.textContent="Confira o plano e os seus dados antes de gerar o PIX.";
      return;
     }
     emailBox.hidden=true;submit.hidden=true;finishForm();area.hidden=false;
     if(out.status==="pending"){
      status.textContent="Aguardando confirmação. Mantenha esta aba aberta e não pague duas vezes.";
      refresh.hidden=false;
      if(out.pix_code&&!area.querySelector("textarea")){
       if(out.pix_image){
        const img=document.createElement("img");img.alt="QR Code PIX";
        img.src="data:image/"+(out.pix_image.startsWith("/9j/")?"jpeg":"png")+";base64,"+out.pix_image;
        area.append(img);
       }
       const code=document.createElement("textarea");code.readOnly=true;code.value=out.pix_code;
       code.setAttribute("aria-label","PIX Copia e Cola");
       const copy=document.createElement("button");copy.type="button";copy.textContent="Copiar código PIX";
       copy.onclick=async()=>{try{await navigator.clipboard.writeText(code.value);copy.textContent="Código copiado";}catch{code.select();}};
       area.append(code,copy);
      }
      if(++attempts<=60)timer=setTimeout(()=>update(),10000);
      return;
     }
     area.replaceChildren();
     if(out.status==="active"){
      status.textContent=out.mode==="credits"?"Pagamento confirmado. Painel ativado com "+out.quantity+" créditos.":"Pagamento confirmado. Painel ativado por 30 dias.";
      const login=document.createElement("a");login.href="/admin?panel="+out.role;login.textContent="Entrar no painel";
      area.append(login);
     }else if(out.status==="closed")status.textContent="Pedido encerrado sem pagamento. Solicite outro convite.";
     else status.textContent="Pedido em análise. Fale com o vendedor antes de qualquer novo pagamento.";
    }catch{
     refresh.hidden=false;
     status.textContent="Não foi possível confirmar o pedido. Confira os dados ou reabra o mesmo link neste navegador. Não faça outro pagamento.";
    }finally{busy=false;if(menu)menu.section.inert=false;submit.disabled=!!menu&&!menu.selected();refresh.disabled=false;}
   };
   submit.onclick=()=>{
    const buyer=readBuyer();
    if(!buyer)return;
    const selection=menu?.selected();
    if(menu&&!selection)return;
    changed();
    if(approved&&Date.now()>=validUntil){clearProof("Confirmação vencida. Solicite outro código.");sendCode.focus();return;}
    if(approved!==identify(buyer)||Date.now()>=validUntil){
     otpNote.textContent="Confirme o e-mail deste usuário antes de gerar o Pix.";sendCode.focus();return;
    }
    const detail=selection?brl(selection.total)+" • "+names[selection.role]+" • "+(selection.mode==="credits"?selection.quantity+" créditos":"30 dias"):amount+" para 30 dias de painel";
    if(confirm("Gerar cobrança PIX real de "+detail+"?"))update(buyer);
   };
   refresh.onclick=()=>update();
   window.addEventListener("pagehide",()=>clearTimeout(timer));
   await update();
   return;
  }
  if(sample){
   form.hidden=false;
   document.querySelector(".payment-placeholder").hidden=true;
   const result=document.createElement("p");
   result.setAttribute("role","status");
   form.parentElement.append(result);
   form.onsubmit=event=>event.preventDefault();
   status.textContent="Prévia local. Nenhum dado é enviado ou salvo pelo IVEPLAY.";
   const menu=choose([{role:"master_revenda",monthly:5000,credits:true},{role:"ultra_master",monthly:10000,credits:true},{role:"chef_master",monthly:15000,credits:true}],250,1000000,button,true,()=>{result.textContent="";});
   button.hidden=false;
   button.onclick=()=>{
    if(!menu.selected()||!readBuyer())return;
    form.reset();
    result.textContent="Dados válidos. Na venda, a próxima etapa será o pagamento. Esta prévia não cria conta nem gera PIX.";
   };
   form.oninput=()=>{result.textContent="";};
   return;
  }
  const response=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id),{cache:"no-store",credentials:"omit"});
  if(!response.ok)throw Error();
  const o=await response.json();
  if(o.offer_id!==id||o.environment!=="simulation"||o.payment_enabled!==false||!Object.hasOwn(names,o.role)||o.currency!=="BRL"||!Number.isSafeInteger(o.price_cents)||o.price_cents<1||o.price_cents>100000000||!["monthly","credits"].includes(o.mode))throw Error();
  title.textContent=names[o.role];
  document.getElementById("offerPlan").textContent=o.mode==="monthly"?"Plano mensal — "+o.days+" dias":"Plano por créditos";
  document.getElementById("offerPrice").textContent=(o.price_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
  form.hidden=false;
  if(o.preview_only===true){
   status.textContent="Oferta de homologação: nenhum cadastro real ou pagamento real.";
   const area=document.getElementById("chargePreview");
   const money=c=>(c/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
   let timer=null,closed=false,busy=false,received=false,attempts=0,extras=[];
   const buyerButton=document.createElement("button");buyerButton.type="button";buyerButton.textContent="Cadastrar comprador de teste";
   const buyerStatus=document.createElement("p");buyerStatus.setAttribute("role","status");
   form.parentElement.append(buyerButton,buyerStatus);
   buyerStatus.textContent="Use dados fictícios. O servidor só valida os campos e gera um acesso de teste separado.";
   const storageKey="iveplay-hosted-demo:"+id;
   let buyerKey="",buyerBusy=false,buyerDone=false;
   const pixButton=document.createElement("button");pixButton.type="button";pixButton.textContent="Gerar PIX de teste";pixButton.hidden=true;
   const pixRefresh=document.createElement("button");pixRefresh.type="button";pixRefresh.textContent="Consultar o mesmo PIX de teste";pixRefresh.hidden=true;
   form.parentElement.append(pixButton,pixRefresh);
   let pixBusy=false;
   const loginRetry=document.createElement("button");loginRetry.type="button";loginRetry.textContent="Concluir acesso de teste";loginRetry.hidden=true;
   const loginInfo=document.createElement("section");loginInfo.hidden=true;form.parentElement.append(loginRetry,loginInfo);
   let loginBusy=false;
   const activateDemoLogin=async()=>{
    if(loginBusy||closed||!buyerKey||!buyerDone||o.hosted_buyer_login_available!==true)return;
    loginBusy=true;loginRetry.disabled=true;
    try{
     const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode("iveplay-sandbox-login-v1:"+id+":"+buyerKey));
     const password="Teste!"+Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
     const res=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id)+"/buyer-demo",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},signal:AbortSignal.timeout(15000),body:JSON.stringify({request_id:buyerKey,action:"activate-demo",confirm:"SANDBOX_ONLY",password})});
     if(!res.ok)throw Error();
     const r=await res.json();
     if(r.offer_id!==id||r.environment!=="sandbox"||r.payment_enabled!==false||r.access_granted!==false||r.wallet_credited!==false||r.amount_cents!==o.price_cents||r.role!==o.role||r.status!=="registered_demo_only"||r.demo_login_enabled!==true||typeof r.username!=="string"||!/^demo_[a-f0-9]{24}$/.test(r.username))throw Error();
     const heading=document.createElement("h3");heading.textContent="Acesso de homologação liberado";
     const user=document.createElement("p");user.textContent="Usuário de teste: "+r.username;
     const pass=document.createElement("input");pass.type="password";pass.value=password;pass.readOnly=true;pass.setAttribute("aria-label","Senha de teste");
     const copy=document.createElement("button");copy.type="button";copy.textContent="Copiar senha de teste";copy.onclick=async()=>{try{await navigator.clipboard.writeText(password);}catch(_){pass.type="text";pass.select();}};
     const link=document.createElement("a");link.href="/admin";link.textContent="Abrir login do painel";
     const note=document.createElement("p");note.textContent="Conta temporária de homologação. Nenhum pagamento ou saldo real.";
     loginInfo.replaceChildren(heading,user,pass,copy,link,note);loginInfo.hidden=false;loginRetry.hidden=true;
     buyerStatus.textContent="Pagamento Sandbox confirmado. Login temporário disponível.";
    }catch(_){loginRetry.hidden=false;buyerStatus.textContent="Cadastro confirmado. Consulte novamente a liberação do mesmo acesso de teste.";}
    finally{loginBusy=false;loginRetry.disabled=false;}
   };
   loginRetry.onclick=activateDemoLogin;

   const buyerPix=async(action)=>{
    if(pixBusy||buyerBusy||buyerDone||received||closed||!buyerKey||o.hosted_buyer_pix_available!==true)return;
    if(action==="prepare-pix"&&!confirm("Gerar somente uma cobrança Sandbox, sem dinheiro real?"))return;
    pixBusy=true;pixButton.disabled=true;pixRefresh.disabled=true;
    try{
     const res=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id)+"/buyer-demo",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},signal:AbortSignal.timeout(30000),body:JSON.stringify({request_id:buyerKey,action,confirm:"SANDBOX_ONLY"})});
     if(!res.ok)throw Error();
     const p=await res.json();
     if(p.offer_id!==id||p.environment!=="sandbox"||p.payment_enabled!==false||p.access_granted!==false||p.wallet_credited!==false||p.amount_cents!==o.price_cents||!["pending_sandbox","received_sandbox"].includes(p.status))throw Error();
     pixButton.hidden=true;pixRefresh.hidden=p.status==="received_sandbox";
     buyerStatus.textContent="PIX Sandbox vinculado ao cadastro. Aguardando confirmação.";
     if(!closed){attempts=0;stop();await check();}
    }catch(_){buyerStatus.textContent="Resultado do PIX não confirmado. Consulte a mesma cobrança; não gere outra oferta.";pixButton.hidden=true;pixRefresh.hidden=false;}
    finally{pixBusy=false;pixButton.disabled=false;pixRefresh.disabled=false;}
   };
   pixButton.onclick=()=>buyerPix("prepare-pix");
   pixRefresh.onclick=()=>buyerPix("refresh-pix");

   try{buyerKey=sessionStorage.getItem(storageKey)||"";}catch(_){}
   if(!/^[a-f0-9]{64}$/.test(buyerKey))buyerKey="";
   const buyer=async(action)=>{
    if(buyerBusy||buyerDone||closed)return;
    const fields=action==="stage"?readBuyer():null;
    if(action==="stage"&&!fields)return;
    buyerBusy=true;buyerButton.disabled=true;
    try{
     if(!buyerKey){
      if(action!=="stage")return;
      buyerKey=Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,"0")).join("");
      try{sessionStorage.setItem(storageKey,buyerKey);}catch(_){}
     }
     const response=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id)+"/buyer-demo",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},signal:AbortSignal.timeout(10000),body:JSON.stringify({request_id:buyerKey,action,confirm:"SANDBOX_ONLY",...(fields?{buyer:fields}:{})})});
     if(!response.ok)throw Error();
     const r=await response.json();
     if(r.offer_id!==id||r.environment!=="sandbox"||r.payment_enabled!==false||r.access_granted!==false||r.wallet_credited!==false||r.amount_cents!==o.price_cents||r.role!==o.role)throw Error();
     if(r.status==="awaiting_payment_sandbox"&&r.demo_created===false){
      finishForm();
      buyerStatus.textContent=o.hosted_buyer_pix_available===true?"Cadastro reservado. Gere o PIX de teste desta oferta.":"Cadastro de teste reservado. O Fundador deve preparar o PIX desta oferta.";
      if(o.hosted_buyer_pix_available===true&&!received){pixButton.hidden=!!o.hosted_sandbox;pixRefresh.hidden=false;}
      buyerButton.textContent="Consultar meu cadastro de teste";
     }else if(r.status==="registered_demo_only"&&r.demo_created===true&&r.gross_cents===o.price_cents&&Number.isSafeInteger(r.net_cents)&&r.net_cents>=0&&r.net_cents<=r.gross_cents&&r.provider_fee_cents===r.gross_cents-r.net_cents){
      finishForm();
      buyerDone=true;buyerStatus.textContent="Cadastro de demonstração concluído após PIX confirmado. Nenhum login ou saldo real foi liberado.";
      if(o.hosted_buyer_login_available===true)await activateDemoLogin();
      pixButton.hidden=true;pixRefresh.hidden=true;
      buyerButton.hidden=true;
     }else throw Error();
    }catch(_){buyerStatus.textContent="Não foi possível concluir o cadastro de teste. Tente consultar a mesma oferta; não gere novo PIX.";}
    finally{buyerBusy=false;buyerButton.disabled=buyerDone;}
   };
   buyerButton.onclick=()=>{if(buyerKey&&(received||form.hidden))return buyer("status");return buyer("stage");};
   if(!buyerKey&&o.hosted_sandbox){form.hidden=true;buyerButton.hidden=true;buyerStatus.textContent="Esta cobrança já foi preparada. Solicite uma nova oferta para testar o cadastro antes do PIX.";}
   else if(buyerKey){buyerButton.textContent="Consultar meu cadastro de teste";buyer("status");}

   const clearExtras=()=>{extras.forEach(el=>el.remove());extras=[];};
   const stop=()=>{if(timer!==null){clearTimeout(timer);timer=null;}};
   const renderPreview=preview=>{
    if(!preview||preview.environment!=="sandbox"||preview.amount_cents!==o.price_cents)return;
    if(preview.status==="received_sandbox"&&preview.gross_cents===o.price_cents&&Number.isSafeInteger(preview.net_cents)&&preview.net_cents>=0&&preview.net_cents<=preview.gross_cents&&preview.provider_fee_cents===preview.gross_cents-preview.net_cents){
     received=true;stop();clearExtras();area.hidden=false;pixButton.hidden=true;pixRefresh.hidden=true;
     document.getElementById("chargeAmount").textContent=money(o.price_cents);
     document.getElementById("chargeState").textContent="PIX de teste verificado: bruto "+money(preview.gross_cents)+"; tarifa "+money(preview.provider_fee_cents)+"; líquido "+money(preview.net_cents)+". Nenhum acesso ou saldo real liberado.";
     status.textContent="Pagamento Sandbox confirmado automaticamente. Nenhuma conta real foi criada.";
     if(buyerKey)return buyer("status");else buyerButton.hidden=true;
    }else if(!received&&preview.status==="pending_sandbox"&&typeof preview.encodedImage==="string"&&preview.encodedImage.length<=500000&&/^iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(preview.encodedImage)&&typeof preview.payload==="string"&&preview.payload.length>0&&preview.payload.length<=2048){
     clearExtras();area.hidden=false;
     document.getElementById("chargeAmount").textContent=money(o.price_cents);
     const img=document.createElement("img");img.src="data:image/png;base64,"+preview.encodedImage;img.width=220;img.height=220;img.alt="QR PIX Sandbox — não pagar com dinheiro real";
     const code=document.createElement("textarea");code.value=preview.payload;code.readOnly=true;code.rows=4;code.setAttribute("aria-label","Código PIX de teste");
     const copy=document.createElement("button");copy.type="button";copy.textContent="Copiar código PIX de teste";copy.onclick=async()=>{try{await navigator.clipboard.writeText(code.value);}catch(_){code.select();}};
     extras=[img,code,copy];area.append(...extras);
     document.getElementById("chargeState").textContent="PIX Sandbox preparado pelo Fundador. Não pague com dinheiro real.";
    }
   };
   const refresh=document.createElement("button");refresh.type="button";refresh.textContent="Atualizar situação de teste";area.parentElement.append(refresh);
   const schedule=()=>{stop();if(!closed&&!received&&attempts<180)timer=setTimeout(check,10000);};
   const check=async()=>{
    if(closed||received||busy)return;
    busy=true;refresh.disabled=true;attempts++;
    try{
     const res=await fetch("/api/panel-sale/offers/"+encodeURIComponent(id),{cache:"no-store",credentials:"omit",signal:AbortSignal.timeout(10000)});
     if(!res.ok)throw Error();
     const current=await res.json();
     if(closed)return;
     if(current.offer_id!==id||current.preview_only!==true||current.environment!=="simulation"||current.payment_enabled!==false||current.price_cents!==o.price_cents||current.role!==o.role||current.mode!==o.mode||current.days!==o.days)throw Error();
     if(!current.hosted_sandbox){clearExtras();document.getElementById("chargeState").textContent="Aguardando confirmação ou atualização do PIX de teste.";}
     else await renderPreview(current.hosted_sandbox);
    }catch(_){if(!closed){clearExtras();status.textContent="Consulta indisponível. Nenhuma cobrança real foi gerada.";}}
    finally{busy=false;refresh.disabled=received;schedule();}
   };
   refresh.onclick=()=>{if(!busy&&!received){attempts=0;stop();check();}};
   window.addEventListener("pagehide",()=>{closed=true;stop();},{once:true});
   renderPreview(o.hosted_sandbox);
   refresh.disabled=received;
   schedule();
   return;
  }
  button.hidden=false;
  button.addEventListener("click",async()=>{
   const data=readBuyer();
   if(!data)return;
   button.disabled=true;
   status.textContent="Preparando demonstração...";
   try{
    const random=crypto.randomUUID().replace(/-/g,"");
    const request={offer_id:id,request_id:random};
    const post=async(path,data)=>{
     const res=await fetch("/api/panel-sale/"+path,{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
     if(!res.ok)throw Error("Falha na simulação");
     const out=await res.json();
     if(out.payment_enabled!==false)throw Error("Modo não reconhecido");
     return out;
    };
    const order=await post("orders",request);
    if(order.offer_id!==id||order.price_cents!==o.price_cents||order.currency!=="BRL"||order.status!=="awaiting_payment_simulation")throw Error("Pedido divergente");
    const registration=await post("registrations",{...request,...data});
    finishForm();
    delete data.password;
    delete data.confirm_password;
    if(registration.order_id!==order.order_id||registration.account_created!==false||registration.status!=="registration_staged_simulation")throw Error("Cadastro divergente");
    const charge=await post("charges",request);
    if(charge.order_id!==order.order_id||charge.amount_cents!==o.price_cents||charge.currency!=="BRL"||charge.status!=="unpaid_simulation"||!/^[a-f0-9]{64}$/.test(charge.charge_id))throw Error("Cobrança divergente");
    document.getElementById("chargeAmount").textContent=(charge.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
    document.getElementById("chargeReference").textContent="Referência de teste: "+charge.charge_id.slice(0,16);
    document.getElementById("chargeExpiry").textContent="Validade: "+new Date(charge.expires_at*1000).toLocaleString("pt-BR");
    document.getElementById("chargePreview").hidden=false;
    status.textContent="Aguardando confirmação simulada.";
    if(o.sandbox_pix_available===true){
     const area=document.getElementById("chargePreview");
     const notice=document.createElement("p");notice.textContent="PIX de teste — Sandbox. Não pague com dinheiro real.";
     const generate=document.createElement("button");generate.type="button";generate.textContent="Gerar PIX de teste";
     const qr=document.createElement("img");qr.hidden=true;qr.alt="QR Code PIX de teste";qr.width=220;qr.height=220;
     const payload=document.createElement("textarea");payload.hidden=true;payload.readOnly=true;payload.rows=4;payload.setAttribute("aria-label","Código PIX de teste");
     const copy=document.createElement("button");copy.type="button";copy.hidden=true;copy.textContent="Copiar PIX de teste";
     const readQr=document.createElement("button");readQr.type="button";readQr.hidden=true;readQr.textContent="Consultar QR do mesmo pedido";
     const check=document.createElement("button");check.type="button";check.hidden=true;check.textContent="Consultar pagamento";
     area.append(notice,generate,qr,payload,copy,readQr,check);
     let received=false,busy=false,autoTimer=null,closed=false;
      const stopAuto=()=>{if(autoTimer!==null){clearTimeout(autoTimer);autoTimer=null;}};
      window.addEventListener("pagehide",()=>{closed=true;stopAuto();},{once:true});
      const scheduleAuto=()=>{
       stopAuto();
       if(closed||received||Date.now()>=charge.expires_at*1000)return;
       autoTimer=setTimeout(async()=>{autoTimer=null;if(!closed&&!received){await check.onclick();scheduleAuto();}},10000);
      };
     const sandbox=async(action)=>{
      const out=await post("sandbox-"+action,request);
      if(out.environment!=="sandbox"||out.order_id!==order.order_id||out.amount_cents!==charge.amount_cents||out.access_granted!==false||out.wallet_credited!==false)throw Error("Resposta divergente");
      return out;
     };
     const hideQr=()=>{qr.hidden=true;qr.removeAttribute("src");payload.value="";payload.hidden=true;copy.hidden=true;readQr.hidden=true;};
     const showQr=async()=>{
      if(busy||received)return;
      busy=true;readQr.disabled=true;check.disabled=true;
      try{
       const out=await sandbox("qr");
       if(out.status!=="pending_sandbox"||typeof out.encodedImage!=="string"||out.encodedImage.length>500000||!/^iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(out.encodedImage)||typeof out.payload!=="string"||!out.payload.length||out.payload.length>2048)throw Error();
       qr.src="data:image/png;base64,"+out.encodedImage;qr.hidden=false;payload.value=out.payload;payload.hidden=false;copy.hidden=false;
       status.textContent="QR PIX de teste disponível. Nenhum pagamento real.";
      }catch(_){status.textContent="QR indisponível. Consulte o mesmo pedido; não gere outra cobrança.";}
      finally{busy=false;readQr.disabled=false;check.disabled=false;}
     };
     readQr.onclick=showQr;
     copy.onclick=async()=>{try{await navigator.clipboard.writeText(payload.value);status.textContent="Código de teste copiado.";}catch(_){payload.focus();payload.select();}};
     generate.onclick=async()=>{
      if(generate.disabled||busy)return;
      if(!confirm("Gerar uma cobrança Sandbox, sem dinheiro real?"))return;
      generate.disabled=true;readQr.hidden=false;check.hidden=false;busy=true;
      try{await sandbox("charge");busy=false;await showQr();}
      catch(_){status.textContent="Cobrança não confirmada. Consulte o mesmo pedido; não gere outra cobrança.";}
      finally{busy=false;scheduleAuto();}
     };
     let completed=false;
     const validAmounts=out=>out.gross_cents===charge.amount_cents&&Number.isSafeInteger(out.net_cents)&&out.net_cents>=0&&out.net_cents<=out.gross_cents&&out.provider_fee_cents===out.gross_cents-out.net_cents;
     check.onclick=async()=>{
      if(busy||completed||closed)return;
      busy=true;check.disabled=true;readQr.disabled=true;
      try{
       if(!received){
        const out=await sandbox("status");
        if(out.status==="pending_sandbox"){status.textContent="Aguardando pagamento de teste.";return;}
        if(out.status!=="received_sandbox"||!validAmounts(out))throw Error();
        received=true;stopAuto();hideQr();check.textContent="Concluir cadastro de teste";
       }
       status.textContent="Confirmando cadastro e saldo simulado...";
       const out=await sandbox("complete");
       if(out.status!=="pending_email_simulation"||out.simulated_wallet_completed!==true||!validAmounts(out))throw Error();
       completed=true;check.hidden=true;
       const money=c=>(c/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
       document.getElementById("chargeState").textContent="PIX de teste confirmado — bruto: "+money(out.gross_cents)+"; tarifa: "+money(out.provider_fee_cents)+"; líquido: "+money(out.net_cents)+".";
       status.textContent="Cadastro de teste criado e carteira simulada atualizada. Confirme a etapa de e-mail de demonstração.";
       const emailDemo=document.createElement("button");
       emailDemo.type="button";emailDemo.textContent="Simular confirmação de e-mail";
       const emailNotice=document.createElement("p");
       emailNotice.textContent="Somente demonstração: nenhum e-mail real será enviado.";
       area.append(emailNotice,emailDemo);
       emailDemo.onclick=async()=>{
        if(emailDemo.disabled)return;
        emailDemo.disabled=true;
        try{
         const state=await post("sandbox-email-demo",{...request,confirm:"SIMULATE_EMAIL"});
         if(state.environment!=="sandbox"||state.email_delivery!=="disabled"||state.email_verification_simulated!==true||state.status!=="active_simulation"||state.order_id!==order.order_id||state.charge_id!==charge.charge_id||state.amount_cents!==charge.amount_cents||state.role!==o.role)throw Error();
         const access=document.getElementById("panelAccess");
         const login="/admin?panel="+encodeURIComponent(o.role);
         access.querySelector("a").href=login;
         access.hidden=false;
         const credentials=document.createElement("p");
         credentials.textContent="Usuário de teste: "+data.username;
         access.append(credentials);
         emailDemo.hidden=true;
         status.textContent="Painel de demonstração liberado. Use o usuário e a senha cadastrados. Nenhum acesso real foi criado.";
         try{
          const receipt=await post("receipt",request);
          if(receipt.order_id!==order.order_id||receipt.status!=="active_simulation"||receipt.amount_cents!==charge.amount_cents||receipt.role!==o.role)throw Error();
          const text=["IVEPLAY — COMPROVANTE DE DEMONSTRAÇÃO","Sem valor bancário ou fiscal.",names[o.role],"Bruto: "+money(out.gross_cents),"Tarifa: "+money(out.provider_fee_cents),"Líquido simulado: "+money(out.net_cents),"Referência: "+receipt.receipt_id].join("\\n");
          document.getElementById("receiptText").textContent=text;
          document.getElementById("receiptSection").hidden=false;
          const copyReceipt=async()=>{try{await navigator.clipboard.writeText(text);}catch(_){document.getElementById("receiptStatus").textContent="Selecione o texto para copiar.";}};
          document.getElementById("copyReceipt").onclick=copyReceipt;
          document.getElementById("shareReceipt").onclick=async()=>{if(navigator.share){try{await navigator.share({title:"IVEPLAY — Demonstração",text});}catch(_){}}else await copyReceipt();};
          document.getElementById("printReceipt").onclick=()=>window.print();
         }catch(_){document.getElementById("receiptStatus").textContent="Comprovante indisponível.";}
        }catch(_){emailDemo.disabled=false;status.textContent="Confirmação de demonstração indisponível. Consulte o mesmo pedido.";}
       };
      }catch(_){status.textContent=received?"Pagamento de teste confirmado. Consulte a conclusão do mesmo pedido.":"Consulta indisponível. O painel continua bloqueado.";}
      finally{busy=false;check.disabled=completed;readQr.disabled=false;}
     };
     return;
    }
    let stopped=false, timer, failures=0, attempts=0, receiptShown=false, pageClosed=false;
    const retryPayment=document.createElement("button");
    retryPayment.type="button";
    retryPayment.textContent="Consultar pagamento novamente";
    retryPayment.hidden=true;
    document.getElementById("chargePreview").append(retryPayment);
    const stop=()=>{stopped=true;clearTimeout(timer);};
    window.addEventListener("pagehide",()=>{pageClosed=true;stop();},{once:true});
    const retry=document.getElementById("retryReceipt");
    const receiptStatus=document.getElementById("receiptStatus");
    const showReceipt=async()=>{
     retry.disabled=true;
     try{
      const res=await fetch("/api/panel-sale/receipt",{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(request),signal:AbortSignal.timeout(10000)});
      if(!res.ok)throw Error();
      const r=await res.json();
      if(r.payment_enabled!==false||r.order_id!==order.order_id||r.amount_cents!==charge.amount_cents||r.currency!=="BRL"||r.role!==o.role||r.mode!==o.mode||r.days!==o.days||!["pending_email_simulation","active_simulation"].includes(r.status)||!/^[a-f0-9]{64}$/.test(r.receipt_id)||!Number.isSafeInteger(r.paid_at)||r.paid_at<=0)throw Error();
      const text=["IVEPLAY — COMPROVANTE DE DEMONSTRAÇÃO","Sem valor bancário ou fiscal. Nenhum pagamento real.","Painel: "+names[r.role],"Plano: "+(r.mode==="monthly"?r.days+" dias":"Créditos"),"Valor simulado: "+(r.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"}),"Data: "+new Date(r.paid_at*1000).toLocaleString("pt-BR"),"Referência: "+r.receipt_id,"Cadastro de teste: "+(r.status==="active_simulation"?"e-mail verificado.":"verificação de e-mail pendente.")].join("\n");
      document.getElementById("receiptText").textContent=text;
      document.getElementById("receiptSection").hidden=false;
      retry.hidden=true;
      const copy=async()=>{try{await navigator.clipboard.writeText(text);receiptStatus.textContent="Comprovante copiado.";}catch(e){receiptStatus.textContent="Selecione o texto do comprovante para copiar."; }};
      document.getElementById("copyReceipt").onclick=copy;
      document.getElementById("shareReceipt").onclick=async()=>{if(!navigator.share)return copy();try{await navigator.share({title:"IVEPLAY — Demonstração",text});}catch(e){if(e.name!=="AbortError")receiptStatus.textContent="Compartilhamento indisponível. Use a opção copiar.";}};
      document.getElementById("printReceipt").onclick=()=>window.print();
     }catch(e){retry.hidden=false;status.textContent="Cadastro simulado confirmado. Comprovante temporariamente indisponível.";}
     finally{retry.disabled=false;}
    };
    retry.onclick=showReceipt;
    const poll=async()=>{
     if(stopped)return;
     if(++attempts>180||Date.now()>charge.expires_at*1000+60000){
      status.textContent="Acompanhamento encerrado. Nenhum pagamento real foi realizado.";stop();return;
     }
     try{
      const response=await fetch("/api/panel-sale/charge-status",{method:"POST",cache:"no-store",credentials:"omit",headers:{"Content-Type":"application/json"},body:JSON.stringify(request),signal:AbortSignal.timeout(10000)});
      if(!response.ok)throw Error("Consulta indisponível");
      const state=await response.json();
      if(stopped)return;
      if(state.payment_enabled!==false||state.order_id!==order.order_id||state.charge_id!==charge.charge_id||state.amount_cents!==charge.amount_cents||state.currency!=="BRL")throw Error("Resposta divergente");
      const labels={unpaid_simulation:"Aguardando pagamento simulado.",paid_simulation:"Pagamento simulado confirmado. Preparando cadastro.",pending_email_simulation:"Cadastro de teste criado. Verificação de e-mail pendente.",expired_simulation:"Cobrança de demonstração vencida.",active_simulation:"Painel de teste liberado.",access_unavailable_simulation:"Acesso ao painel de teste indisponível."};
      if(!Object.hasOwn(labels,state.status))throw Error("Estado desconhecido");
      document.getElementById("chargeState").textContent=labels[state.status];
      status.textContent=labels[state.status]+" Nenhum pagamento real.";
      failures=0;
      if(state.status==="pending_email_simulation"&&!receiptShown){receiptShown=true;await showReceipt();}
      if(state.status==="active_simulation"){const access=document.getElementById("panelAccess");const login="/admin?panel="+encodeURIComponent(o.role);access.querySelector("a").href=login;access.hidden=false;stop();if(!receiptShown)await showReceipt();location.assign(login);return;}
      if(state.status==="access_unavailable_simulation"){stop();return;}
      if(state.status==="expired_simulation"){stop();return;}
     }catch(e){
      if(stopped)return;
      failures++;
      status.textContent="Consulta temporariamente indisponível. Nenhum pagamento real.";
      if(failures>=3){stop();retryPayment.hidden=false;status.textContent="Conexão interrompida. Consulte novamente o mesmo pedido de teste.";return;}
     }
     if(!stopped)timer=setTimeout(poll,10000);
    };
    retryPayment.onclick=()=>{
     if(pageClosed||!stopped||Date.now()>charge.expires_at*1000+60000||attempts>=180){
      retryPayment.hidden=true;
      status.textContent="Acompanhamento encerrado. Nenhum pagamento real foi realizado.";
      return;
     }
     retryPayment.hidden=true;stopped=false;failures=0;poll();
    };
    timer=setTimeout(poll,10000);
   }catch(e){status.textContent="Não foi possível concluir a demonstração. Recarregue a página para iniciar outro teste.";}
  });
 }catch(e){title.textContent="Oferta indisponível";status.textContent="Solicite um novo link ao vendedor.";}
})();
