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
    if (!response.ok) throw Error();
    return response.json();
  }
  function openCheckout(url) {
    if (!/^https:\/\/www\.mercadopago\.com\.br\/checkout\/v1\/redirect\?order_id=ORD(?!TST)[A-Z0-9]{20,48}$/.test(url)) throw Error();
    location.assign(url);
  }
  async function run(task) {
    if (busy) return;
    busy = true;
    el("buy").disabled = el("check").disabled = el("resume").disabled = true;
    try { await task(); }
    catch {
      notice.textContent = "Não foi possível confirmar o pedido. Se você já pagou, não pague novamente. Consulte a ativação pelo aplicativo.";
      el("check").hidden = false;
    } finally {
      busy = false;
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
