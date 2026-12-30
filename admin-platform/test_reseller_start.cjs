const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const code=fs.readFileSync(__dirname+'/static/admin-ui.js','utf8').split('async function setupNotificationPreferences(){')[1].split('async function loadStore()')[0];
async function exercise(role,permission,mode='chrome'){
 const elements=[],writes=[];
 let prompts=0,visits=0;
 function element(tag,textContent){const e={tag,textContent,style:{},append(){},prepend(){},setAttribute(){},after(){},scrollIntoView(){},remove(){}};elements.push(e);return e}
 const top=element('header'),settings=element('section');
 top.after=()=>{top.attached=true};settings.prepend=e=>{settings.child=e};
 const Notification={permission:'default',requestPermission:async()=>{prompts++;return permission}};
 const ctx={token:'session',role,generation:1,notificationRegistrationCleanup:null,element,
  $:id=>({top,settingsSection:settings})[id],openPanelView:()=>visits++,AbortController,
  location:{origin:'https://example.invalid'},window:{isSecureContext:true,Notification,PushManager:{},addEventListener(){}},
  document:{createTextNode:x=>x,addEventListener(){}},navigator:{userAgent:'test',serviceWorker:{getRegistration:async()=>({active:true}),addEventListener(){}}},Notification,
  setInterval(){},clearInterval(){},sdk:{getApps:()=>[{name:"iveplay-notifications"}]},fcm:{isSupported:async()=>true,getMessaging(){},getToken:async()=>'fake'},
  api:async(path,method,body)=>{
   if(method==='PUT')writes.push([path,body]);
   if(path.endsWith('/preferences'))return body||{enabled:false,categories:{sales:true,pix:false}};
   if(path.endsWith('/device'))return {push_only:true,expires_at:Date.now()/1000+7776000};
   if(path.endsWith('/status'))return {ready:true,devices:writes.length===2?1:0,current_until:Date.now()/1000+7776000};
   if(path.endsWith('/web-config'))return {ready:true};
   throw Error(path);
  }};
 if(mode==='wrapper'){delete ctx.window.PushManager;ctx.navigator.clipboard={writeText:async url=>ctx.link=url}}
 await vm.runInNewContext('(async function(){'+code.replace(/await import\("[^"]+firebase-app.js"\)/,'globalThis.sdk').replace(/await import\("[^"]+firebase-messaging.js"\)/,'globalThis.fcm')+')()',ctx);
 const banner=elements.find(e=>e.className==='phone-warning');
 assert.equal(prompts,0);assert.equal(writes.length,0);
 if(role==='super_admin'){assert.equal(banner.hidden,true);return}
 assert.equal(top.attached,undefined);assert.equal(settings.child.id,'mobileNotificationSettings');
 const enabled=elements.find(e=>e.type==='checkbox');assert.equal(enabled.checked,false);
 enabled.checked=true;enabled.onchange();assert.equal(visits,0);assert.equal(writes.length,0);
 const button=elements.find(e=>e.tag==='button'&&/Salvar e autorizar|Copiar endereço/.test(e.textContent));
 assert.equal(button.disabled,false);await button.onclick();
 if(mode==='wrapper'){assert.equal(ctx.link,'https://example.invalid/admin?panel='+role+'&authorize=phone');assert.equal(writes.length,0);return}
 assert.equal(prompts,1);
 if(permission!=='granted'){assert.equal(writes.length,0);assert.equal(button.disabled,false);return}
 assert.equal(writes.length,2,elements.filter(e=>e.tag==="p").map(e=>e.textContent).join(" "));assert.equal(writes[0][1].categories.pix,false);assert.equal(writes[0][1].categories.sales,true);
 assert.equal(writes[1][1].push_days,90);assert.equal(banner.hidden,true);
}
(async()=>{for(const role of ['master_revenda','chef_master','ultra_master']){
 await exercise(role,'granted');await exercise(role,'denied');await exercise(role,'default','wrapper');
}await exercise('super_admin');console.log('OK reseller first access, opt-in, denial, Chrome fallback and founder')})();
