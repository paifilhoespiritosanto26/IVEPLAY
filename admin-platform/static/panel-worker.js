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
 event.waitUntil(self.registration.showNotification("IVEPLAY — Nova notificação",{
  body:"Abra seu painel para consultar os avisos da sua conta.",
  icon:"/static/icons/super_admin-192.png",tag:"iveplay-inbox",renotify:false,
  data:{kind:"iveplay_inbox_v1"}
 }));
});
self.addEventListener("notificationclick",event=>{
 if(event.notification.data?.kind!=="iveplay_inbox_v1")return;
 event.notification.close();
 event.waitUntil((async()=>{
  const windows=await self.clients.matchAll({type:"window",includeUncontrolled:true});
  const panel=windows.find(w=>{const u=new URL(w.url);return u.origin===self.location.origin&&u.pathname==="/admin";});
  if(panel){await panel.focus();return;}
  await self.clients.openWindow("/admin");
 })());
});
