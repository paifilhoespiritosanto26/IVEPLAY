"use strict";
(() => {
 const query = new URLSearchParams(location.search);
 const code = query.get("code"), state = query.get("state");
 history.replaceState(null, "", location.pathname);
 const status = document.getElementById("status");
 if (!window.opener || !state || !code || query.has("error")) {
  status.textContent = "Autorização não concluída. Feche esta janela e tente novamente no painel.";
  return;
 }
 window.opener.postMessage({type:"iveplay-drive-oauth",code,state},location.origin);
 status.textContent = "Resposta enviada ao painel. Confira o resultado na janela original.";
})();
