"use strict";
// No caching of administrative pages, credentials or API responses.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
// Network-only navigation. No stored session, HTML or previous responses.
function reconnect(){
 const html=`<!doctype html><html lang="pt-BR"><meta charset="utf-8">
 <meta name="viewport" content="width=device-width,initial-scale=1">
 <title>IVEPLAY • Recuperar conexão</title>
 <style>body{font:16px/1.5 system-ui;background:#0e0e11;color:#f7f3ed;padding:18px;margin:6vh auto;max-width:400px}b,h1{color:#ffd175}h1{font-size:24px}a{display:block;text-align:center;padding:13px;margin:12px 0;background:#ffc75a;color:#201707;font-weight:700;border-radius:12px;text-decoration:none}a+a{background:#252526;color:#ffd175}</style>
 <b>IVEPLAY</b><h1>O painel não respondeu</h1>
 <p>Confira a conexão do aparelho. Com internet, tente acordar o servidor e aguarde a página abrir.</p>
 <a href="/admin">Acordar e abrir painel</a><a href="https://status.render.com/" rel="noreferrer">Ver incidentes do Render</a>
 <p>O status das licenças ainda é desconhecido. Não reinstale os apps. Se apareceu HTTP 429, aguarde o prazo indicado antes de tentar de novo.</p></html>`;
 return new Response(html,{status:503,headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store",
  "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'","Referrer-Policy":"no-referrer"}});
}
self.addEventListener("fetch",event=>{
 if(event.request.method!=="GET"||event.request.mode!=="navigate")return;
 const url=new URL(event.request.url);
 if(url.origin!==self.location.origin||url.pathname!=="/admin")return;
 event.respondWith(fetch(event.request).then(r=>[502,503,504].includes(r.status)&&!r.headers.has("retry-after")?reconnect():r).catch(reconnect));
});

// Push messages deliberately carry no customer, payment or account information.
self.addEventListener("push",event=>{
 if(!event.data)return;
 let payload;try{payload=event.data.json();}catch{return;}
 const kind=payload?.data?.kind??payload?.kind;
 if(kind!=="iveplay_inbox_v1")return;
 const messages={
  license_pix:["Pix recebido • Licença ativada","Pagamento confirmado. Consulte a licença no painel."],
  license_paid:["Licença ativada","Pagamento confirmado. Consulte a licença no painel."],
  player_registered:["Novo aparelho","Um novo aparelho iniciou o teste do aplicativo."],
  stream_request:["Pedido de streaming","Abra a central para atender o pedido."],
  stream_trial_ready:["Teste de canais liberado","A lista de teste foi entregue ao aplicativo."],
  stream_paid:["Pagamento de streaming confirmado","Lista mensal em preparação. Consulte o pedido no painel."],
  stream_month_ready:["Assinatura de canais liberada","A lista mensal foi entregue ao aplicativo."],
  stream_review:["Verificar pedido de streaming","Abra Streaming e confira os pedidos pendentes."],
  expiry_manual:["Aviso de vencimento","Consulte sua assinatura no painel."],
  messages:["Nova mensagem","Você recebeu uma mensagem. Abra seu painel para conversar."],
  pix:["PIX recebido","Você recebeu um PIX. Consulte seu painel."],
  sales:["Nova venda","Você tem uma nova venda. Consulte seu painel."],
  customers:["Novo cliente","Um novo cliente foi cadastrado."],
  renewals:["Aviso de renovação","Consulte as renovações no seu painel."],
  expiry_0:["Aviso de vencimento","Sua assinatura vence hoje."],
  expiry_1:["Aviso de vencimento","Sua assinatura vence amanhã."],
  expiry_3:["Aviso de vencimento","Sua assinatura vence em 3 dias."],
  expiry_7:["Aviso de vencimento","Sua assinatura vence em 7 dias."],
  subscription_renewed:["Assinatura renovada","Sua assinatura mensal foi renovada. Consulte a validade no painel."],
  withdrawals:["Saque realizado","Consulte o saque no seu painel."],
  credits:["Créditos recebidos","Você recebeu novos créditos. Consulte seu saldo."],
  activations:["Ativação de MAC","Uma nova ativação foi realizada."],
  sandbox_payment:["Pagamento de teste confirmado","Asaas Sandbox: pagamento simulado confirmado. Nenhum valor real recebido."],
  test:["Teste de notificação","O recebimento remoto do IVEPLAY está funcionando."]
 };
 const type=payload?.data?.notice_kind??payload?.notice_kind;
 const valid=Object.hasOwn(messages,type);
 const [title,body]=valid?messages[type]:["Nova notificação","Abra seu painel para consultar os avisos da sua conta."];
 event.waitUntil(self.registration.showNotification("IVEPLAY — "+title,{
  body,
  icon:"/static/icons/super_admin-192.png",tag:"iveplay-inbox"+(valid?"-"+type:""),renotify:true,
  data:{kind:"iveplay_inbox_v1",notice_kind:valid?type:""}
 }).then(async()=>{
  if(type!=="test")return;
  const windows=await self.clients.matchAll({type:"window"});
  for(const page of windows){
   const url=new URL(page.url);
   if(url.origin===self.location.origin&&url.pathname==="/admin")page.postMessage({kind:"iveplay_phone_shown"});
  }
 }));
});
self.addEventListener("notificationclick",event=>{
 if(event.notification.data?.kind!=="iveplay_inbox_v1")return;
 event.notification.close();
 event.waitUntil((async()=>{
  const windows=await self.clients.matchAll({type:"window",includeUncontrolled:true});
  const panel=windows.find(w=>{const u=new URL(w.url);return u.origin===self.location.origin&&u.pathname==="/admin";});
  const chat=event.notification.data?.notice_kind==="messages";
  const done=["stream_trial_ready","stream_month_ready"].includes(event.notification.data?.notice_kind);
  const stream=["stream_paid","stream_request","stream_trial_ready","stream_month_ready","stream_review"].includes(event.notification.data?.notice_kind);
  if(panel){await panel.focus();if(stream)panel.postMessage({kind:"iveplay_stream",done});if(chat)panel.postMessage({kind:"iveplay_open_chat"});return;}
  await self.clients.openWindow(done?"/admin#streaming-done":stream?"/admin#streaming":chat?"/admin#messages":"/admin");
 })());
});
