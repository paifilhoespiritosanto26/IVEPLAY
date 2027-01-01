"""Browser logic regression test using Node's VM and a fake DOM; no network."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node required")
class PanelSaleBrowserTests(unittest.TestCase):
    def test_buyer_selects_credit_quantity_and_confirms_exact_total(self):
        script = r"""

const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
(async()=>{
 const nodes=new Map(),calls=[],storage=new Map();let allow=false,next;
 function node(){return {children:[],insertBefore(x){this.inserted=x},focus(){},remove(){},append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(){},querySelector(x){return x==='small'?{}:null}}}
 const root=node();
 function get(k){if(!nodes.has(k))nodes.set(k,{...node(),parentElement:root});return nodes.get(k)}
 const document={getElementById:get,createElement:node,querySelector:get};
 const form=get('previewForm');
 form.elements=Object.fromEntries(Object.entries({full_name:'Nome Teste',email:'teste@example.invalid',whatsapp:'11999999999',username:'comprador',password:'Teste123!',confirm_password:'Teste123!'}).map(([k,value])=>[k,{value,setCustomValidity(m){this.error=m;}}]));
 form.reportValidity=()=>Object.values(form.elements).every(x=>!x.error);
 form.reset=()=>{};
 const offer={role:'master_revenda',price_cents:750,mode:'credits',quantity:3};
 const fetch=async(path,o)=>{
 if(path==='/api/panel-enrollment'){
  const body=JSON.parse(o.body);assert.equal(body.password,undefined);
  if(body.action==='confirm')assert.equal(body.code,'000037');else assert.equal(body.email,'teste@example.invalid');
  return {ok:true,json:async()=>({ticket:'a'.repeat(64)})};
 }
 assert.equal(path,'/api/panel-pix');const d=JSON.parse(o.body);calls.push(d);return {ok:true,json:async()=>({...offer,plans:[{role:'master_revenda',monthly:5000,credits:true}],unit:250,max:100,status:['','open','pending','active'][calls.length],pix_code:'FAKE'})}};
 const context={document,fetch,location:{pathname:'/static/panel-sale.html',search:'',hash:'#venda='+'a'.repeat(43)},crypto:require('crypto').webcrypto,AbortSignal,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},window:{addEventListener(){}},setTimeout:f=>{next=f;},clearTimeout(){},confirm:()=>allow};
 await vm.runInNewContext(fs.readFileSync('static/panel-sale.js','utf8'),context);
 const button=root.children[0];assert.equal(button.hidden,false);
 const [plans,heading,modes,label]=root.inserted.children;
modes.children[1].onclick();const count=label.children[0];count.value="3";count.oninput();
assert.ok(button.textContent.includes("7,50"));
button.onclick();assert.equal(calls.length,1);
 allow=true;button.onclick();assert.equal(calls.length,1);
 await get('sendEnrollment').onclick();get('enrollmentCode').value='000037';
 await get('confirmEnrollment').onclick();
 const email=form.elements.email,user=form.elements.username;
 email.value='outro@example.invalid';email.oninput();
 assert.match(get('enrollmentStatus').textContent,/mudou/);
 button.onclick();assert.equal(calls.length,1);
 email.value='teste@example.invalid';email.oninput();
 await get('sendEnrollment').onclick();get('enrollmentCode').value='000037';
 const pending=get('confirmEnrollment').onclick();
 user.value='outro';user.oninput();await pending;
 assert.match(get('enrollmentStatus').textContent,/mudou/);
 assert.equal(get('enrollmentCode').value,'');
 user.value='comprador';user.oninput();button.onclick();assert.equal(calls.length,1);
 const sending=get('sendEnrollment').onclick();
 email.value='novo@example.invalid';email.oninput();await sending;
 assert.equal(get('confirmEnrollment').hidden,true);
 email.value='teste@example.invalid';email.oninput();
 await get('sendEnrollment').onclick();get('enrollmentCode').value='000037';
 await get('confirmEnrollment').onclick();
 allow=false;button.onclick();assert.equal(calls.length,1);
 allow=true;button.onclick();await new Promise(r=>setImmediate(r));
 assert.equal(calls[1].selection.total,750);assert.equal(calls[1].selection.quantity,3);assert.equal(calls[1].confirm,'PIX_PANEL_CHOICE');assert.equal(calls[1].action,'start');assert.equal(calls[1].buyer.username,'comprador');
 assert.equal(form.hidden,true);
 assert.ok(get('status').textContent.includes('Aguardando'));
 await next();
 assert.equal(calls[2].action,'status');assert.equal(calls[2].buyer,undefined);
 assert.equal(calls[2].secret,calls[1].secret);
 assert.equal(get('.payment-placeholder').children[0].href,'/admin?panel=master_revenda');
 assert.ok(get('status').textContent.includes('3 créditos'));console.log('PIX simulated browser: cancel/confirm/pending/active passed');
})().catch(e=>{console.error(e);process.exit(1)});
"""
        subprocess.run(["node","-e",script],cwd=Path(__file__).resolve().parent,check=True)

    def test_panel_pix_pending_and_confirmed(self):
        script = r"""
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
(async()=>{
 const nodes=new Map(),calls=[],storage=new Map();let allow=false,next;
 function node(){return {children:[],focus(){},append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(){},querySelector(x){return x==='small'?{}:null}}}
 const root=node();
 function get(k){if(!nodes.has(k))nodes.set(k,{...node(),parentElement:root});return nodes.get(k)}
 const document={getElementById:get,createElement:node,querySelector:get};
 const form=get('previewForm');
 form.elements=Object.fromEntries(Object.entries({full_name:'Nome Teste',email:'teste@example.invalid',whatsapp:'11999999999',username:'comprador',password:'Teste123!',confirm_password:'Teste123!'}).map(([k,value])=>[k,{value,setCustomValidity(m){this.error=m;}}]));
 form.reportValidity=()=>Object.values(form.elements).every(x=>!x.error);
 form.reset=()=>{};
 const offer={role:'master_revenda',price_cents:5000};
 const fetch=async(path,o)=>{
 if(path==='/api/panel-enrollment'){
  const body=JSON.parse(o.body);assert.equal(body.password,undefined);
  if(body.action==='confirm')assert.equal(body.code,'000037');else assert.equal(body.email,'teste@example.invalid');
  return {ok:true,json:async()=>({ticket:'a'.repeat(64)})};
 }
 assert.equal(path,'/api/panel-pix');const d=JSON.parse(o.body);calls.push(d);return {ok:true,json:async()=>({...offer,status:['','open','pending','active'][calls.length],pix_code:'FAKE'})}};
 const context={document,fetch,location:{pathname:'/static/panel-sale.html',search:'',hash:'#venda='+'a'.repeat(43)},crypto:require('crypto').webcrypto,AbortSignal,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},window:{addEventListener(){}},setTimeout:f=>{next=f;},clearTimeout(){},confirm:()=>allow};
 await vm.runInNewContext(fs.readFileSync('static/panel-sale.js','utf8'),context);
 const button=root.children[0];assert.equal(button.hidden,false);
 button.onclick();assert.equal(calls.length,1);
 allow=true;button.onclick();assert.equal(calls.length,1);
 await get('sendEnrollment').onclick();get('enrollmentCode').value='000037';
 await get('confirmEnrollment').onclick();
 allow=false;button.onclick();assert.equal(calls.length,1);
 allow=true;button.onclick();await new Promise(r=>setImmediate(r));
 assert.equal(calls[1].action,'start');assert.equal(calls[1].buyer.username,'comprador');
 assert.equal(form.hidden,true);
 assert.ok(get('status').textContent.includes('Aguardando'));
 await next();
 assert.equal(calls[2].action,'status');assert.equal(calls[2].buyer,undefined);
 assert.equal(calls[2].secret,calls[1].secret);
 assert.equal(get('.payment-placeholder').children[0].href,'/admin?panel=master_revenda');
 console.log('PIX simulated browser: cancel/confirm/pending/active passed');
})().catch(e=>{console.error(e);process.exit(1)});
"""
        subprocess.run(["node","-e",script],cwd=Path(__file__).resolve().parent,check=True)

    def test_panel_pix_invite_buttons(self):
        script = r"""
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
const src=fs.readFileSync('static/admin-ui.js','utf8');
let box,stored;
const el=(tag,text)=>({tag,text,children:[],focus(){},append(...args){this.children.push(...args)},replaceChildren(...args){this.children=args},setAttribute(){},before(x){box=x}});
const ctx={unitCents:v=>Math.round(Number(v)*100),generation:1,role:'super_admin',token:'fake',element:el,$:key=>key==='panelForm'?el('form'):null,action:(t,cb)=>({t,cb}),api:async(path,m,body)=>{assert.equal(path,'/api/panel-pix');assert.equal(m,'POST');stored=body;return {invite:'a'.repeat(43),unit:body.unit??325,expires:2222222222}},titles:{master_revenda:'MASTER REVENDAS',ultra_master:'ULTRA MASTER',chef_master:'CHEF ULTRA MASTER'},money:n=>String(n),whatsappSaleLink:(url,message)=>({url,message}),URL,location:{origin:'https://example.invalid'}};
vm.runInNewContext(src.slice(src.indexOf('const panelSaleRoles='),src.indexOf('const founderMonthlyPanelPrices=')).split('\n')[0]+'\n'+src.split('\n').find(x=>x.startsWith("const founderMonthlyPanelPrices="))+'\n'+src.slice(src.indexOf('function setupPanelPixSales()'),src.indexOf('function setupResaleTerms()'))+'\nsetupPanelPixSales();',ctx);
(async()=>{let [,,label,issue,resume,result]=box.children;
const input=label.children[0];assert.ok(!input.readOnly);assert.equal(input.value,"2,50");
for(const val of ["","0","0,00","-4","2.345","2e3"]){
 input.value=val;await issue.cb();assert.equal(stored,undefined);
}
for(const [value,unit] of [["2",200],["2,00",200],["2.00",200],["0,01",1],["2,49",249]]){
 input.value=value;input.oninput();await issue.cb();assert.equal(stored.unit,unit);
 assert.equal(input.value,(unit/100).toFixed(2).replace(".",","));
 assert.ok(result.children[3].message.includes(String(unit)));
}
input.value="3,25";
await issue.cb();assert.equal(stored.role,'choice');assert.equal(stored.unit,325);assert.ok(result.children[3].message.includes('325'));
assert.ok(result.children[3].url.includes('#venda='));
assert.ok(!result.children[3].message.includes('CHEF'));
input.value="4.00";input.oninput();assert.equal(result.children.length,0);
await resume.cb();assert.equal(stored.action,'recover-invite');assert.equal(input.value,'3,25');
})().catch(e=>{console.error(e);process.exit(1)})
"""
        subprocess.run(["node","-e",script],cwd=Path(__file__).resolve().parent,check=True)

    def test_local_preview_never_contacts_checkout(self):
        script = r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 let requests=0,resets=0;
 const nodes=new Map();
 function node(){return {children:[],append(...items){this.children.push(...items);},insertBefore(x){this.children.unshift(x)},focus(){},setAttribute(k,v){this[k]=v;}};}
 const root=node();
 function get(id){if(!nodes.has(id))nodes.set(id,{...node(),parentElement:root});return nodes.get(id);}
 const document={getElementById:get,createElement:node,querySelector:get};
 const form=get('previewForm');
 form.elements=Object.fromEntries(Object.entries({full_name:'Nome Teste',email:'teste@example.invalid',whatsapp:'11999999999',username:'comprador',password:'Teste123!',confirm_password:'diferente'}).map(([k,value])=>[k,{value,setCustomValidity(m){this.error=m;}}]));
 form.reportValidity=()=>Object.values(form.elements).every(x=>!x.error);
 form.reset=()=>resets++;
 await vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{document,location:{pathname:'/static/panel-sale.html',search:'?previa=1',hash:''},fetch:()=>{requests++;}});
 const [section,result]=root.children;
 const [plans,heading,modes,label]=section.children;
 assert.equal(plans.children.length,3);
 const button=get('simulatePurchase');
 for(const plan of plans.children){
  plan.onclick();
  assert.equal(plan['aria-pressed'],'true');
  assert.equal(plans.children.filter(p=>p['aria-pressed']==='true').length,1);
 }
 modes.children[0].onclick();
 assert.ok(get("offerPrice").textContent.includes("150,00"));
 modes.children[1].onclick();
 const count=label.children[0];
 for(const val of ["","-1","0","2.5","1e2","1000001"]){
  count.value=val;count.oninput();assert.equal(button.disabled,true);
 }
 count.value="12";count.oninput();assert.equal(button.disabled,false);
 assert.ok(get("offerPrice").textContent.includes("30,00"));
 button.onclick();assert.equal(resets,0);
 form.elements.confirm_password.value='Teste123!';
 button.onclick();assert.equal(resets,1);assert.ok(result.textContent.includes('Dados válidos'));
 assert.equal(requests,0);
})().catch(e=>{console.error(e);process.exit(1);});
"""
        subprocess.run(["node","-e",script,str(Path(__file__).resolve().parent/"static"/"panel-sale.js")],check=True)

    def test_invitation_shows_three_choices_before_registration(self):
        script = r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const ids=['a','b','c'].map(x=>x.repeat(32)),roles=['master_revenda','ultra_master','chef_master'],prices=[5000,10000,15000],nodes=new Map(),calls=[];
 function node(){return {hidden:false,textContent:'',children:[],classList:{add(){}},setAttribute(){},append(...items){this.children.push(...items);}};}
 const parent=node();
 const get=id=>{if(!nodes.has(id)){const n=node();n.parentElement=parent;nodes.set(id,n);}return nodes.get(id);};
 const document={getElementById:get,querySelector:get,createElement:node};
 const fetch=async(url,opts)=>{calls.push(url);assert.equal(opts.credentials,'omit');const i=ids.indexOf(url.split('/').pop());assert.ok(i>=0);return {ok:true,json:async()=>({offer_id:ids[i],environment:'simulation',payment_enabled:false,currency:'BRL',role:roles[i],mode:'monthly',days:30,price_cents:prices[i]})};};
 await vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{document,fetch,location:{pathname:'/panel-sale/'+ids[0],hash:'#convite='+ids.join(',')},AbortSignal:{timeout:()=>undefined}});
 assert.equal(get('.checkout-registration').hidden,true);
 assert.equal(get('.payment-placeholder').hidden,true);
 assert.equal(get('header h1').textContent,'Escolha seu painel');
 assert.equal(calls.length,3);
 const options=parent.children[0].children;
 assert.equal(options.length,3);
 assert.deepEqual(options.map(x=>x.children[0].textContent),['MASTER REVENDAS','ULTRA MASTER','CHEF ULTRA MASTER']);
 assert.deepEqual(options.map(x=>x.children[2].href),ids.map(x=>'/panel-sale/'+x));
 assert.ok(options[0].children[1].textContent.includes('50,00'));
 assert.ok(options[1].children[1].textContent.includes('100,00'));
 assert.ok(options[2].children[1].textContent.includes('150,00'));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        js = Path(__file__).resolve().parent / "static" / "panel-sale.js"
        result = subprocess.run(["node", "-e", script, str(js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_retry_keeps_original_order_and_never_unlocks_unpaid_panel(self):
        self.run_browser("retry")

    def test_redirect_requires_matching_active_panel_after_email_verification(self):
        self.run_browser("activation")

    def run_browser(self, scenario):
        script = r"""
const vm=require('node:vm'), fs=require('node:fs'), assert=require('node:assert/strict');
(async()=>{
 const offer='a'.repeat(32), order='b'.repeat(64), charge='c'.repeat(64);
 const nodes=new Map(), calls=[], timers=new Map();
 let count=0, nextTimer=0, navigations=0, loginPath='', retry, pagehide;
 const activation=process.argv[2]==='activation';
 function node(){
  return {hidden:true,disabled:false,textContent:'',addEventListener(n,fn){this[n]=fn;},
   append(el){retry=el;},querySelector(){return {href:''};}};
 }
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);},createElement:node};
 const common={payment_enabled:false,currency:'BRL'};
 const fetch=async(url,opts)=>{
  const body=opts.body?JSON.parse(opts.body):null;
  calls.push({url,body});
  let result;
  if(url.includes('/offers/'))result={...common,offer_id:offer,environment:'simulation',role:'master_revenda',mode:'credits',days:null,price_cents:2000};
  else if(url.endsWith('/orders'))result={...common,offer_id:offer,order_id:order,price_cents:2000,status:'awaiting_payment_simulation'};
  else if(url.endsWith('/registrations')){assert.equal(body.full_name,'Nome Teste');assert.equal(body.whatsapp,'11999999999');assert.equal(body.username,'comprador');result={...common,order_id:order,account_created:false,status:'registration_staged_simulation'};}
  else if(url.endsWith('/charges'))result={...common,order_id:order,charge_id:charge,amount_cents:2000,status:'unpaid_simulation',expires_at:Math.floor(Date.now()/1000)+600};
  else if(url.endsWith('/charge-status')){
   if(++count<=3)throw Error('network');
   result={...common,order_id:order,charge_id:charge,amount_cents:2000,status:'unpaid_simulation'};
   if(activation&&count===5)result={...result,order_id:'d'.repeat(64),status:'active_simulation'};
   if(activation&&count===6)result={...result,status:'paid_simulation'};
   if(activation&&count===7)result={...result,status:'pending_email_simulation'};
   if(activation&&count===8)result={...result,status:'active_simulation'};
  } else if(url.endsWith('/receipt'))result={...common,order_id:order,receipt_id:'e'.repeat(64),amount_cents:2000,role:'master_revenda',mode:'credits',days:null,status:count>=8?'active_simulation':'pending_email_simulation',paid_at:Math.floor(Date.now()/1000)};
  else throw Error('Unexpected request '+url);
  return {ok:true,json:async()=>result};
 };
 const context={document,fetch,location:{pathname:'/panel-sale/'+offer,hash:'',assign(path){navigations++;loginPath=path;}},
  crypto:{randomUUID:()=> '12345678-1234-1234-1234-123456789abc'},AbortSignal:{timeout:()=>undefined},
  window:{addEventListener(name,fn){if(name==='pagehide')pagehide=fn;}},
  setTimeout(fn){const key=++nextTimer;timers.set(key,fn);return key;},clearTimeout(key){timers.delete(key);}};
 await vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),context);
 const form=document.getElementById('previewForm');
 form.elements=Object.fromEntries(Object.entries({full_name:'Nome Teste',email:'teste@example.invalid',whatsapp:'11999999999',username:'comprador',password:'Teste123!',confirm_password:'Teste123!'}).map(([key,value])=>[key,{value,setCustomValidity(msg){this.error=msg;}}]));
 form.reportValidity=()=>Object.values(form.elements).every(el=>!el.error);
 form.reset=()=>{};
 for(const field of Object.values(form.elements)){
  const old=field.value;field.value='';
  await document.getElementById('simulatePurchase').click();
  assert.equal(calls.length,1);field.value=old;
 }
 for(const [key,bad] of Object.entries({full_name:'   ',email:'a@a',whatsapp:'123',username:'a b',password:'      ',confirm_password:'diferente'})){
  const field=form.elements[key],old=field.value;field.value=bad;
  await document.getElementById('simulatePurchase').click();
  assert.equal(calls.length,1);field.value=old;
 }
 await document.getElementById('simulatePurchase').click();
 assert.ok(retry);
 for(let i=0;i<3;i++){const [id,fn]=timers.entries().next().value;timers.delete(id);await fn();}
 assert.equal(retry.hidden,false);
 assert.equal(timers.size,0);
 retry.onclick();
 await new Promise(setImmediate);
 assert.equal(retry.hidden,true);
 assert.equal(count,4);
 assert.equal(navigations,0);
 assert.equal(document.getElementById('panelAccess').hidden,true);
 assert.equal(calls.filter(c=>c.url.endsWith('/orders')).length,1);
 assert.equal(calls.filter(c=>c.url.endsWith('/charges')).length,1);
 const polls=calls.filter(c=>c.url.endsWith('/charge-status'));
 assert.equal(new Set(polls.map(c=>c.body.request_id)).size,1);
 assert.equal(polls[0].body.request_id,calls.find(c=>c.url.endsWith('/orders')).body.request_id);
 if(activation){
  for(let i=5;i<=8;i++){
   const [key,fn]=timers.entries().next().value;timers.delete(key);await fn();
   if(i<8){assert.equal(navigations,0);assert.equal(document.getElementById('panelAccess').hidden,true);}
  }
  assert.equal(navigations,1);
  assert.equal(loginPath,'/admin?panel=master_revenda');
  assert.equal(document.getElementById('panelAccess').hidden,false);
  assert.equal(document.getElementById('receiptSection').hidden,false);
  assert.equal(calls.filter(c=>c.url.endsWith('/orders')).length,1);
  assert.equal(calls.filter(c=>c.url.endsWith('/charges')).length,1);
 }
 pagehide();
 assert.equal(timers.size,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        js = Path(__file__).resolve().parent / "static" / "panel-sale.js"
        result = subprocess.run(["node", "-e", script, str(js), scenario], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_hosted_checkout_login_only_after_matching_paid_receipt(self):
        script = r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const crypto=require('node:crypto').webcrypto;
(async()=>{
 const offer='a'.repeat(32), nodes=new Map(), all=[], calls=[], timers=new Map(), store=new Map();
 let count=0, paid=false, prepared=false, pagehide;
 const root={append(...els){all.push(...els);}};
 function node(){return {hidden:false,disabled:false,textContent:'',parentElement:root,children:[],
   setAttribute(){},remove(){},append(...els){this.children.push(...els);},replaceChildren(...els){this.children=els;},select(){}};}
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);},createElement:node};
 const base={offer_id:offer,environment:'sandbox',payment_enabled:false,access_granted:false,wallet_credited:false,amount_cents:2000,role:'master_revenda'};
 const receipt={gross_cents:2000,net_cents:1900,provider_fee_cents:100};
 const fetch=async(url,opts)=>{
  const body=opts.body?JSON.parse(opts.body):null;calls.push({url,body});
  let r;
  if(!body){
   r={offer_id:offer,environment:'simulation',payment_enabled:false,currency:'BRL',role:'master_revenda',mode:'credits',days:null,price_cents:2000,preview_only:true,hosted_buyer_pix_available:true,hosted_buyer_login_available:true};
   if(prepared)r.hosted_sandbox=paid?{...base,...receipt,status:'received_sandbox'}:{...base,status:'pending_sandbox',encodedImage:'iVBORw0KGgoAAAA=',payload:'SANDBOX'};
  }else if(body.action==='stage'||body.action==='status'){
   r=paid?{...base,...receipt,status:'registered_demo_only',demo_created:true}:{...base,status:'awaiting_payment_sandbox',demo_created:false};
  }else if(body.action==='prepare-pix'){
   assert.equal(body.buyer,undefined);assert.equal(prepared,false);prepared=true;r={...base,status:'pending_sandbox'};
  }else if(body.action==='activate-demo'){
   assert.equal(paid,true);assert.ok(body.password.length>=12);
   r={...base,...receipt,status:'registered_demo_only',demo_created:true,demo_login_enabled:true,username:'demo_'+'c'.repeat(24)};
  }else throw Error('Unexpected action');
  return {ok:true,json:async()=>r};
 };
 const context={document,fetch,crypto,TextEncoder,AbortSignal:{timeout:()=>undefined},confirm:()=>true,
  location:{pathname:'/panel-sale/'+offer,hash:''},sessionStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},
  window:{addEventListener(n,fn){if(n==='pagehide')pagehide=fn;}},
  setTimeout(fn){const k=++count;timers.set(k,fn);return k;},clearTimeout(k){timers.delete(k);}};
 const drain=()=>new Promise(resolve=>setTimeout(resolve,30));
 await vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),context);
 const get=label=>all.find(el=>el.textContent===label);
 const form=document.getElementById('previewForm');
 form.elements=Object.fromEntries(Object.entries({full_name:'Nome Teste',email:'teste@example.invalid',whatsapp:'11999999999',username:'comprador',password:'Teste123!',confirm_password:'Teste123!'}).map(([key,value])=>[key,{value,setCustomValidity(msg){this.error=msg;}}]));
 form.reportValidity=()=>Object.values(form.elements).every(el=>!el.error);
 form.reset=()=>{};
 for(const field of Object.values(form.elements)){
  const old=field.value;field.value='';
  get('Cadastrar comprador de teste').onclick();
  assert.equal(calls.length,1);field.value=old;
 }
 for(const [key,bad] of Object.entries({full_name:'   ',email:'a@a',whatsapp:'123',username:'a b',password:'      ',confirm_password:'diferente'})){
  const field=form.elements[key],old=field.value;field.value=bad;
  get('Cadastrar comprador de teste').onclick();
  assert.equal(calls.length,1);field.value=old;
 }
 get('Cadastrar comprador de teste').onclick();await drain();
 assert.equal(calls[1].body.buyer.username,'comprador');
 assert.equal(Object.keys(calls[1].body.buyer).length,6);
 assert.equal(calls.filter(c=>c.body?.action==='activate-demo').length,0);
 assert.equal(get('Gerar PIX de teste').hidden,false);
 await get('Gerar PIX de teste').onclick();await drain();
 assert.equal(calls.filter(c=>c.body?.action==='prepare-pix').length,1);
 assert.equal(calls.filter(c=>c.body?.action==='activate-demo').length,0);
 paid=true;
 const [key,fn]=timers.entries().next().value;timers.delete(key);await fn();await drain();
 assert.equal(calls.filter(c=>c.body?.action==='activate-demo').length,1);
 assert.equal(new Set(calls.filter(c=>c.body).map(c=>c.body.request_id)).size,1);
 assert.ok(all.some(el=>el.children.some(c=>c.href==='/admin')));
 pagehide();assert.equal(timers.size,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        js = Path(__file__).resolve().parent / "static" / "panel-sale.js"
        result = subprocess.run(["node", "-e", script, str(js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
