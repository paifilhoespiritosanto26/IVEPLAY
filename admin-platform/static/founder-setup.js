"use strict";
const form = document.getElementById("founderForm");
const notice = document.getElementById("setupNotice");
const submit = form.querySelector("button[type=submit]");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  const data = Object.fromEntries(new FormData(form));
  if (data.password !== data.confirm_password) {
    notice.textContent = "As senhas precisam ser iguais.";
    return;
  }
  submit.disabled = true;
  try {
    const response = await fetch("/api/founder/setup", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(data), cache: "no-store", credentials: "same-origin", redirect: "error"
    });
    if (response.status === 201) {
      form.reset();
      form.hidden = true;
      notice.textContent = "Cadastro concluído. Volte ao login para entrar.";
      return;
    }
    notice.textContent = "Cadastro indisponível ou não autorizado. Confira os dados e a validade da autorização.";
  } catch {
    notice.textContent = "Não foi possível confirmar o cadastro. Verifique a conexão e tente entrar pelo login antes de repetir.";
  } finally {
    form.elements.code.value = "";
    form.elements.password.value = "";
    form.elements.confirm_password.value = "";
    if (!form.hidden) submit.disabled = false;
  }
});
submit.disabled = false;
