const vm=require('vm'),fs=require('fs'),assert=require('assert/strict');
const code=fs.readFileSync(__dirname+'/static/founder-android.js','utf8');
async function run(version,role="super_admin"){
 let receive,tick,now=1000,actions=[],sent=[],buttons={},next=()=>new Promise(setImmediate);
 let element=(tag,text)=>{let e={textContent:text,classList:{add(){}},setAttribute(){},after(){assert.equal(role,"super_admin")},prepend(){},append(){},remove(){}};if(tag==='button')buttons[text]=e;return e};
 const w={addEventListener:(kind,fn)=>{if(kind==="message")receive=fn}},port={start(){},postMessage:s=>sent.push(s)};
 let ctx={window:w,document:{addEventListener(){}},navigator:{userAgent:'IVEPLAYFounderNative/'+version+' IveAlerts/1'},generation:1,role,token:true,element,$:()=>element(),Date:class extends Date {static now(){return now}},setInterval:f=>(tick=f,1),clearInterval(){},clearTimeout(){},setTimeout(){},api:async(path,m,d)=>{if(!d)return {enabled:true};assert.equal(path,role==="super_admin"?"/api/founder/android":"/api/notifications/android");actions.push(d.action);return {connected:true,scheduled:true,expires_at:1800000000}}};
 vm.runInNewContext(code,ctx);receive({data:'iveplay.alerts.v1',ports:[port]});let status={};
 w.iveAndroidSetup({section:element(),form:{},save:{},enabled:{},fields:{},status,g:1});await next();
 port.onmessage({data:JSON.stringify({kind:'status',device:'a'.repeat(64),allowed:true})});await next();
 let button=buttons['Testar com tela bloqueada • 5 s'];assert.equal(button.hidden,version==='1.4.1');
 if(button.hidden)return;
 await button.onclick();assert(button.disabled);
 for(let n=5;n>0;n--){tick();assert(button.textContent.includes(n+' s'));now+=1000;}
 tick();assert(!button.disabled);assert.deepEqual(actions,['refresh','verify_5s']);assert(!sent.some(s=>s.startsWith('check:')));
 await buttons['Enviar aviso de conferência'].onclick();assert.equal(actions.at(-1),'verify');
}
run('1.4.1').then(()=>run('1.4.2')).then(()=>Promise.all(["chef_master","ultra_master","master_revenda"].map(r=>run("1.4.2 IveAlerts/1 ChefBuild/1.4.7",r)))).then(()=>console.log("OK countdown 5..1, legacy, no forced fetch, immediate verification"))
