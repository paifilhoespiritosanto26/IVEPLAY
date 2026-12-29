const vm=require('vm'),fs=require('fs'),assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/static/founder-android.js','utf8');
const next=()=>new Promise(resolve=>setImmediate(resolve));
async function run(mode){
 const hooks={},timers=new Map(),buttons={},sent=[],calls=[];let seq=0,info,tries=0,late,loads=0;
 const w={addEventListener:(k,f)=>hooks[k]=f,removeEventListener:k=>delete hooks[k],location:{reload(){loads++}}};
 const element=(tag,text)=>{let e={textContent:text,append(){},prepend(){},after(){},remove(){},classList:{add(){}},setAttribute(){}};if(tag==='button')buttons[text]=e;if(tag==='p')info=e;return e};
 const port={start(){},postMessage(m){sent.push(m)}};
 const ctx={window:w,document:w,token:true,role:'super_admin',generation:1,navigator:{userAgent:'IVEPLAYFounderNative/1.4.2 IveAlerts/1'},element,$:()=>element(),setTimeout(f,n){timers.set(++seq,{f,n});return seq},clearTimeout:i=>timers.delete(i),clearInterval(){},api:async(p,m,d)=>{
 if(!d)return {enabled:true,categories:{}};
 calls.push(d.action);tries++;
 if(tries===1&&mode==='hang')return new Promise(r=>late=r);
 if(tries===1&&mode==='fail')throw Error('offline');
 if(mode==='other')return {connected:false,other:true};
 return {connected:true,expires_at:1800000000};
 }};
 vm.runInNewContext(source,ctx);
 hooks.message({data:'iveplay.alerts.v1',ports:[port]});
 const clear=w.iveAndroidSetup({section:element(),form:{},save:{disabled:true},fields:{},enabled:{},status:{},g:1});
 const reply=()=>port.onmessage({data:JSON.stringify({device:'a'.repeat(64),allowed:true,kind:'status',running:true})});
 const advance=async n=>{const entry=[...timers].find(([,x])=>x.n===n);assert(entry,'timer '+n);timers.delete(entry[0]);entry[1].f();await next()};
 if(mode==='early')reply();await next();
 const reconnect=buttons['Reconectar ao Android'];
 if(mode==='lost'){
   for(let i=0;i<3;i++){await advance(3500);if(i<2)await advance(1500)}
   assert.equal(reconnect.textContent,'Reabrir painel');assert.equal(loads,0);reconnect.onclick();assert.equal(loads,1);
 }else{
  if(mode!=='early')reply();await next();
  if(mode==='hang')await advance(12000);
  if(mode==='hang'||mode==='fail'){
   assert(!reconnect.hidden);assert(!sent.includes('unpaired'));
   await advance(2500);reply();await next();late?.({connected:false});await next();
  }
  if(mode==='other'){assert(sent.includes('unpaired'));assert(!sent.includes('paired'))}
  else{
   assert(info.textContent.includes('vinculados'));assert(!sent.includes('unpaired'));assert(reconnect.hidden);
   w.hidden=true;hooks.visibilitychange();w.hidden=false;hooks.visibilitychange();await advance(400);reply();await next();
   assert.equal(sent.filter(x=>x==='paired').length,2);
  }
 }
 assert(calls.every(x=>x==='refresh'));clear();assert.equal(timers.size,0);
 console.log('OK',mode);
}
(async()=>{for(const m of ['early','hang','fail','lost','other'])await run(m)})()
