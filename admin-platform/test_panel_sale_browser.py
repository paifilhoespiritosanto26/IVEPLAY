"""Browser logic regression test using Node's VM and a fake DOM; no network."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node required")
class PanelSaleBrowserTests(unittest.TestCase):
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
  else if(url.endsWith('/registrations'))result={...common,order_id:order,account_created:false,status:'registration_staged_simulation'};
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
 const context={document,fetch,location:{pathname:'/panel-sale/'+offer,assign(path){navigations++;loginPath=path;}},
  crypto:{randomUUID:()=> '12345678-1234-1234-1234-123456789abc'},AbortSignal:{timeout:()=>undefined},
  window:{addEventListener(name,fn){if(name==='pagehide')pagehide=fn;}},
  setTimeout(fn){const key=++nextTimer;timers.set(key,fn);return key;},clearTimeout(key){timers.delete(key);}};
 await vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),context);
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
