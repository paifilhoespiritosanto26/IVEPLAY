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
  async function refresh() {
    plans.disabled = true;
    el("purchase").hidden = el("resume").hidden = true;
    const info = await post("mp-status");
    status.textContent = "IVEPLAY " + info.app + " • MAC " + info.mac;
    el("check").hidden = info.status !== "pending";
    if (info.status === "fulfilled") {
      notice.textContent = "Pagamento confirmado. Volte ao aplicativo e consulte a ativação.";
    } else if (info.status === "pending") {
      notice.textContent = "Aguardando confirmação do pedido de " + info.months + " meses. Se já pagou, apenas consulte o pagamento.";
      resume = info.checkout_url;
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
    status.textContent = "Abra a ativação dentro do aplicativo.";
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
        openCheckout(data.checkout_url);
      });
    };
    window.addEventListener("pageshow", e => { if (e.persisted) run(refresh); });
    await run(refresh);
  } catch {
    status.textContent = "Não foi possível validar o link. Abra a ativação novamente no aplicativo.";
  }
})();
