"use strict";
(async () => {
  const el = id => document.getElementById(id);
  const status = el("status"), notice = el("notice"), plans = document.querySelector("fieldset");
  const ticket = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
  let session, busy = false, resume;
  async function post(route, fields = {}) {
    const headers = {"Content-Type":"application/json"};
    if (session) {
      headers.Authorization = "Bearer " + session.checkout_token;
      fields.installation_id = session.installation_id;
    }
    const response = await fetch("/api/commercial/mac/" + route, {
      method:"POST", credentials:"omit", cache:"no-store", headers, body:JSON.stringify(fields)
    });
    if (!response.ok) {
      const data = await response.json().catch(()=>({}));
      throw Object.assign(Error(),{reason:data?.error});
    }
    return response.json();
  }
  let invite="", challenge="", expiry=0, clock, binding="";
  const choiceButtons=["directChoice","generateChoice","reviewChoice","confirmChoice"];
  function updateTime(){
    const left=Math.ceil(expiry-Date.now()/1000);
    el("choiceTime").textContent=left>0?"Válido por mais "+Math.floor(left/60)+" min "+String(left%60).padStart(2,"0")+" s.":"O prazo do código terminou. Gere outro código ou siga diretamente.";
    if(left<=0){
      clearInterval(clock);
      el("invite").hidden=el("confirmChoice").hidden=el("reviewChoice").hidden=true;
      el("generateChoice").hidden=false;el("generateChoice").textContent="Gerar novo código";
      el("choiceText").textContent="Nenhum pagamento foi iniciado por este código.";
      el("choiceTitle").textContent="Código vencido";
      challenge="";invite=el("inviteCode").value="";
    }
  }
  function choice(info){
    const mode=info.choice;
    clearInterval(clock);challenge="";binding=mode||"";
    el("choiceTime").textContent=el("choiceFeedback").textContent="";
    el("choiceBox").hidden=el("invite").hidden=true;
    el("plans").hidden=false;
    if(mode==="confirmed"){
      status.textContent+=" • Revendedor confirmado — "+info.seller_name;
      invite=el("inviteCode").value="";
    }
    if(!["open","waiting","claimed","expired"].includes(mode))return false;
    el("choiceBox").hidden=false;
    el("plans").hidden=true;
    const open=mode==="open",pending=mode==="waiting",claimed=mode==="claimed";
    el("choiceTitle").textContent=open?"Como deseja ativar?":claimed?"Confira o revendedor":pending?"Envie o código ao revendedor":"Código vencido";
    el("directChoice").textContent=open?"Ativar diretamente":"Cancelar código e seguir com o fundador";
    el("directChoice").className=open?"primary":"secondary";
    el("generateChoice").textContent=open?"Gerar código para revendedor":"Gerar novo código";
    el("generateChoice").hidden=false;
    el("confirmChoice").hidden=!claimed;
    el("reviewChoice").hidden=!pending;el("reviewChoice").textContent="Conferir revendedor";
    if(open){
      el("choiceText").textContent="A compra direta é com o Chef Fundador. Se você já tem um revendedor, gere um código e envie a ele antes de pagar.";
    }else if(pending){
      if(info.code)invite=info.code;
      el("invite").hidden=!invite;
      el("inviteCode").value=invite;
      el("copyInvite").textContent="Copiar código";
      el("choiceText").textContent=invite?"Compartilhe apenas com seu revendedor. Quando ele registrar o código, toque em Conferir revendedor.":"Se você já enviou o código, toque em Conferir revendedor. Gerar outro invalida o anterior.";
    }else if(claimed){
      invite=el("inviteCode").value="";
      challenge=info.challenge;
      el("choiceText").textContent=info.seller_name+" • Número de conferência "+info.match+". Confirme somente se o revendedor que você escolheu informou esses quatro números. Ele receberá a ativação e as renovações deste app. A lista de canais é separada.";
    }else{
      invite=el("inviteCode").value="";
      el("choiceText").textContent="Gere um novo código ou escolha a compra direta com o Chef Fundador.";
    }
    if(pending||claimed){
      expiry=info.code_expires_at;
      if(!Number.isSafeInteger(expiry))throw Error();
      clock=setInterval(updateTime,1000);updateTime();
    }
    return true;
  }
  el("copyInvite").onclick=async()=>{
    if(!invite||expiry<=Date.now()/1000)return;
    try{await navigator.clipboard.writeText(invite);el("copyInvite").textContent="Código copiado";}
    catch{el("inviteCode").select();el("choiceFeedback").textContent="Toque e segure o código selecionado para copiar.";}
  };
  function selectSeller(action){
    if(busy||!session)return;
    if(action==="direct"&&binding!=="open"&&!window.confirm("Cancelar o código e continuar a ativação diretamente com o Chef Fundador?"))return;
    if(action==="generate"&&["waiting","claimed"].includes(binding)&&!window.confirm("O código anterior deixará de funcionar. Gerar outro?"))return;
    if(action==="confirm"&&(!challenge||!window.confirm("Confirmar o vínculo com esse revendedor para esta licença e suas renovações? O vínculo não poderá ser alterado pelo portal.")))return;
    run(async()=>{
      if(action==="review"){
        await refresh();
        if(binding==="waiting")el("choiceFeedback").textContent="O revendedor ainda não registrou o código. Aguarde e confira novamente.";
        return;
      }
      const result=await post("seller-code",{action,challenge:action==="confirm"?challenge:""});
      if(action==="generate"){choice(result);return;}
      await refresh();
    });
  }
  el("directChoice").onclick=()=>selectSeller("direct");
  el("generateChoice").onclick=()=>selectSeller("generate");
  el("reviewChoice").onclick=()=>selectSeller("review");
  el("confirmChoice").onclick=()=>selectSeller("confirm");

  function openCheckout(url) {
    if (!/^https:\/\/www\.mercadopago\.com\.br\/checkout\/v1\/redirect\?order_id=ORD(?!TST)[A-Z0-9]{20,48}$/.test(url)) throw Error();
    location.assign(url);
  }
  async function run(task) {
    if (busy) return;
    busy = true;
    for(const id of choiceButtons)el(id).disabled=true;
    el("choiceFeedback").textContent="";
    el("buy").disabled = el("check").disabled = el("resume").disabled = true;
    try { await task(); }
    catch (error) {
      if(!el("choiceBox").hidden){
        el("choiceFeedback").textContent=({slow_down:"Aguarde dez segundos antes de gerar outro código.",
          seller_unavailable:"O revendedor não está disponível. Confira os dados com ele antes de prosseguir.",
          session_short:"A sessão está terminando. Volte ao app e gere um novo QR.",
          sales_closed:"Não é possível gerar o código agora. Tente de novo mais tarde."})[error.reason]||"Não foi possível confirmar. Toque em Atualizar situação. Se já pagou, não pague outra vez.";
        el("reviewChoice").hidden=false;el("reviewChoice").textContent="Atualizar situação";
        return;
      }
      notice.textContent = "Não foi possível confirmar o pedido. Se você já pagou, não pague novamente. Consulte a ativação pelo aplicativo.";
      el("check").hidden = false;
    } finally {
      busy = false;
      for(const id of choiceButtons)el(id).disabled=false;
      el("buy").disabled = el("check").disabled = el("resume").disabled = false;
    }
  }
  function showPix(info) {
    plans.disabled = true;
    el("purchase").hidden = el("resume").hidden = true;
    el("check").hidden = false;
    el("pix").hidden = false;
    el("price").textContent = document.querySelector('input[name="plan"][value="' + Number(info.months) + '"]').parentElement.querySelector("strong").textContent;
    el("code").value = info.pix_code;
    el("qr").hidden = !info.pix_image;
    if (info.pix_image) el("qr").src = "data:image/" + (info.pix_image.startsWith("/9j/") ? "jpeg" : "png") + ";base64," + info.pix_image;
    notice.textContent = "Pix de " + info.months + " meses. Escaneie o QR Code ou copie o código no aplicativo do banco. Depois de pagar, toque em Consultar pagamento.";
  }
  el("copy").onclick = async () => {
    const code = el("code");
    try {
      await navigator.clipboard.writeText(code.value);
      el("feedback").textContent = "Código Pix copiado.";
    } catch {
      code.focus();
      code.select();
      el("feedback").textContent = "Toque e segure o código selecionado para copiar.";
    }
  };
  async function refresh() {
    plans.disabled = true;
    el("purchase").hidden = el("resume").hidden = true;
    el("pix").hidden = true;
    el("code").value = el("feedback").textContent = "";
    el("qr").removeAttribute("src");
    const info = await post("mp-status");
    if (info.months) document.querySelector('input[name="plan"][value="' + Number(info.months) + '"]').checked = true;
    status.textContent = "IVEPLAY " + info.app + " • MAC " + info.mac;
    if(choice(info))return;
    el("check").hidden = info.status !== "pending";
    if (info.status === "fulfilled") {
      notice.textContent = "Pagamento confirmado. Volte ao aplicativo e consulte a ativação.";
    } else if (info.status === "pending") {
      notice.textContent = "Aguardando confirmação do pedido de " + info.months + " meses. Se já pagou, apenas consulte o pagamento.";
      if (info.pix_code) return showPix(info);
      resume = info.checkout_url;
      if (!resume) notice.textContent = "Pedido em andamento. Toque em Consultar pagamento para verificar o Pix. Se já pagou, não pague novamente.";
      el("resume").hidden = !resume;
    } else if (["ready","reserved","closed"].includes(info.status)) {
      const retry = info.status === "reserved";
      if (retry) document.querySelector('input[name="plan"][value="' + Number(info.months) + '"]').checked = true;
      plans.disabled = retry;
      el("purchase").hidden = false;
      notice.textContent = retry ? "Retome o pedido com o mesmo e-mail." : "Escolha o período da licença. Pagamento único pelo Mercado Pago.";
    } else throw Error();
  }
  if (!/^[A-Za-z0-9_-]{43}$/.test(ticket)) {
    status.textContent = "No aplicativo IVEPLAY, toque em Ativar MAC / Gerar QR. Escaneie o QR com o celular ou escolha Abrir aqui. O código vale até 5 minutos e só pode ser usado uma vez.";
    return;
  }
  try {
    session = await post("redeem",{ticket});
    if (session.provider !== "mercadopago" || !/^[a-f0-9]{32}$/.test(session.installation_id)
        || !/^[A-Za-z0-9_-]{43}$/.test(session.checkout_token)
        || !Number.isSafeInteger(session.expires_at) || session.expires_at*1000 <= Date.now()) throw Error();
    el("plans").hidden = false;
    status.textContent = "Pagamento pelo Mercado Pago em preparação.";
    if (session.sales_open !== true) return;
    el("check").onclick = () => run(refresh);
    el("resume").onclick = () => run(() => openCheckout(resume));
    el("purchase").onsubmit = event => {
      event.preventDefault();
      const plan = document.querySelector('input[name="plan"]:checked');
      if (!plan) { notice.textContent = "Selecione um plano."; return; }
      run(async () => {
        const data = await post("mp-checkout",{months:Number(plan.value),email:el("email").value.trim()});
        if (data.pix_code) showPix(data);
        else await refresh();
      });
    };
    window.addEventListener("pageshow", e => { if (e.persisted) run(refresh); });
    await run(refresh);
  } catch {
    status.textContent = "Não foi possível validar este acesso. Se você já pagou, consulte a ativação no app. Caso contrário, volte a Ativar MAC e gere um novo QR.";
  }
})();
