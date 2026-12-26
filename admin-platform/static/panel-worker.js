"use strict";
// No caching of administrative pages, credentials or API responses.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
self.addEventListener("fetch",event=>{if(event.request.method==="GET"&&event.request.mode==="navigate")event.respondWith(fetch(event.request));});

// Push messages deliberately carry no customer, payment or account information.
self.addEventListener("push",event=>{
 if(!event.data)return;
 let payload;try{payload=event.data.json();}catch{return;}
 const kind=payload?.data?.kind??payload?.kind;
 if(kind!=="iveplay_inbox_v1")return;
 const messages={
  player_registered:["Novo aparelho","Um novo aparelho iniciou o teste do aplicativo."],
  stream_request:["Pedido de streaming","Abra a central para atender o pedido."],
  stream_trial_ready:["Teste de canais liberado","A lista de teste foi entregue ao aplicativo."],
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
  const stream=["stream_request","stream_trial_ready","stream_month_ready","stream_review"].includes(event.notification.data?.notice_kind);
  if(panel){await panel.focus();if(stream)panel.postMessage({kind:"iveplay_stream",done});if(chat)panel.postMessage({kind:"iveplay_open_chat"});return;}
  await self.clients.openWindow(done?"/admin#streaming-done":stream?"/admin#streaming":chat?"/admin#messages":"/admin");
 })());
});
