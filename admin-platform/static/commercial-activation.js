"use strict";
(async () => {
  const status = document.getElementById("status");
  const ticket = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
  if (!/^[A-Za-z0-9_-]{43}$/.test(ticket)) {
    status.textContent = "Abra a ativação dentro do aplicativo.";
    return;
  }
  try {
    const response = await fetch("/api/commercial/mac/redeem", {
      method: "POST", credentials: "omit", cache: "no-store",
      headers: {"Content-Type":"application/json"}, body: JSON.stringify({ticket})
    });
    if (!response.ok) throw Error();
    const data = await response.json();
    if (data.provider !== "mercadopago" || !/^[a-f0-9]{32}$/.test(data.installation_id)
        || !/^[A-Za-z0-9_-]{43}$/.test(data.checkout_token)
        || !Number.isSafeInteger(data.expires_at) || data.expires_at*1000 <= Date.now()) throw Error();
    document.getElementById("plans").hidden = false;
    status.textContent = "Pagamento pelo Mercado Pago em preparação.";
  } catch {
    status.textContent = "Não foi possível validar o link. Abra a ativação novamente no aplicativo.";
  }
})();
