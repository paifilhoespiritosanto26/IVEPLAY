"""Exercise MAC checkout browser controls without network or actual payment."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node required")
class MacCheckoutBrowserTests(unittest.TestCase):
    def test_sandbox_controls_and_no_duplicate_charge(self):
        script=r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const order='a'.repeat(64),ticket='b'.repeat(43),token='c'.repeat(43),calls=[],nodes=new Map();
 const controls=[],disabled={disabled:true,textContent:''};
 const section={querySelector:()=>disabled,append(...els){controls.push(...els);}};
 function node(){return {hidden:true,disabled:false,textContent:'',value:'',setAttribute(){},removeAttribute(){},closest(){return section;},addEventListener(n,fn){this[n]=fn;}};}
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);},querySelector(){return {value:'3'};},createElement:node};
 let status='pending_sandbox',copied='',hashRemoved=false,failQr=true;
 const fetch=async(url,opts)=>{
  const body=JSON.parse(opts.body);calls.push({url,body,headers:opts.headers});
  let out={environment:'sandbox',order_id:order,amount_cents:500,access_granted:false,wallet_credited:false};
  if(url.endsWith('/quote'))out={app:'pro',mac:'02:00:00:00:00:01',plan_months:3,duration_days:90,amount_cents:500,currency:'BRL',operation:'activation',payment_available:false,order_id:order,order_status:'staged',order_expires_at:Math.floor(Date.now()/1000)+1200,checkout_token:token,checkout_token_expires_at:Math.floor(Date.now()/1000)+600};
  else if(url.endsWith('/sandbox-qr')){
   if(failQr)return {ok:false,status:503};
   out={...out,encodedImage:'iVBORw0KGgoAAA==',payload:'FIXTURE'};
  }
  else if(url.endsWith('/sandbox-status'))out={...out,status};
  else if(url.endsWith('/sandbox-complete'))out={...out,status:'completed_simulation',real_funds_moved:false,simulated_wallet_completed:true,net_cents:400};
  return {ok:true,json:async()=>out};
 };
 vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{document,fetch,location:{hash:'#'+ticket,pathname:'/activation-checkout'},history:{replaceState(){hashRemoved=true;}},confirm:()=>true,navigator:{clipboard:{async writeText(s){copied=s;}}}});
 assert.equal(hashRemoved,true);
 await document.getElementById('choosePlan').click();
 assert.equal(disabled.disabled,false);
 await disabled.onclick();
 assert.equal(disabled.disabled,true);
 const [notice,qr,payload,copy,readQr,check]=controls;
 assert.equal(qr.hidden,true);
 const diagnostic=document.getElementById('status').textContent;
 assert.match(diagnostic,/Etapa: qr \| HTTP 503/);
 assert.ok(!diagnostic.includes(token)&&!diagnostic.includes(ticket));
 failQr=false;
 await readQr.onclick();
 assert.equal(qr.hidden,false);
 assert.equal(payload.value,'FIXTURE');
 await copy.onclick();assert.equal(copied,'FIXTURE');
 await disabled.onclick();
 assert.equal(calls.filter(c=>c.url.endsWith('/sandbox-charge')).length,1);
 await check.onclick();
 assert.match(document.getElementById('status').textContent,/Aguardando/);
 status='received_sandbox';await check.onclick();
 assert.equal(qr.hidden,true);assert.equal(payload.value,'');
 assert.match(document.getElementById('status').textContent,/Ativação de teste concluída/);
 assert.equal(check.hidden,true);
 await check.onclick();
 assert.equal(calls.filter(c=>c.url.endsWith('/sandbox-complete')).length,1);
 for(const c of calls.slice(1)){
  assert.equal(c.headers.Authorization,'Bearer '+token);
  assert.deepEqual(c.body,{order_id:order});
  assert.ok(!JSON.stringify(c.body).includes(ticket));
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        js=Path(__file__).resolve().parent/"static"/"activation-checkout.js"
        result=subprocess.run(["node","-e",script,str(js)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_hosted_evidence_only_never_claims_license_activation(self):
        script=r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const order='a'.repeat(64),ticket='b'.repeat(43),token='c'.repeat(43);
 const nodes=new Map(), controls=[];
 const section={querySelector:()=>({disabled:true,previousElementSibling:null}),append(...xs){controls.push(...xs);}};
 function node(){return {hidden:true,disabled:false,textContent:'',value:'',setAttribute(){},removeAttribute(){},closest(){return section;},addEventListener(n,fn){this[n]=fn;}};}
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);},querySelector(){return {value:'3'};},createElement:node};
 const calls=[];
 const fetch=async(url,opts)=>{
  calls.push(url);
  let out={environment:'sandbox',order_id:order,amount_cents:500,access_granted:false,wallet_credited:false};
  if(url.endsWith('/quote'))out={app:'pro',mac:'02:00:00:00:00:01',plan_months:3,duration_days:90,amount_cents:500,currency:'BRL',operation:'activation',payment_available:false,order_id:order,order_status:'sandbox_charge_bound',order_expires_at:Math.floor(Date.now()/1000)+1200,checkout_token:token,checkout_token_expires_at:Math.floor(Date.now()/1000)+600,sandbox_evidence_only:true};
  else if(url.endsWith('/sandbox-status'))out={...out,status:'received_sandbox'};
  else if(url.endsWith('/sandbox-complete'))out={...out,status:'verified_sandbox_evidence',real_funds_moved:false,simulated_wallet_completed:false,gross_cents:500,net_cents:400,provider_fee_cents:100};
  else if(url.endsWith('/sandbox-qr'))out={...out,encodedImage:'iVBORw0KGgoAAA==',payload:'FIXTURE'};
  return {ok:true,json:async()=>out};
 };
 vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),{document,fetch,location:{hash:'#'+ticket,pathname:'/activation-checkout'},history:{replaceState(){}},confirm:()=>true,navigator:{clipboard:{async writeText(){}}}});
 await document.getElementById('choosePlan').click();
 const check=controls[5];
 await check.onclick();
 assert.match(document.getElementById('status').textContent,/Nenhuma licença ou saldo foi liberado/);
 assert.equal(check.hidden,true);
 assert.equal(calls.filter(x=>x.endsWith('/sandbox-complete')).length,1);
 assert.equal(calls.filter(x=>x.endsWith('/sandbox-charge')).length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        js=Path(__file__).resolve().parent/"static"/"activation-checkout.js"
        result=subprocess.run(["node","-e",script,str(js)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
