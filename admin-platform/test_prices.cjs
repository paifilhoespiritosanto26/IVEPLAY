const vm=require('node:vm'),assert=require('node:assert/strict'),src=require('fs').readFileSync('static/commercial-activation.js','utf8');
(async()=>{for(const sandbox of [true,false]){
 const els={},children=[],calls=[],labels=[{},{},{}],legend={textContent:"PIX via Asaas"},fee={textContent:"0,79"};
 let plan=3;
 const inputs=[3,6,12].map((value,i)=>({value,parentElement:{querySelector:()=>labels[i]}}));
 const document={getElementById:id=>els[id]??={querySelector:s=>s==="legend"?legend:fee,querySelectorAll:()=>inputs,addEventListener(){},append(...c){children.push(...c)}},createElement:()=>({style:{},setAttribute(){},append(){}}),querySelector:()=>({value:plan})};
 const fetch=async url=>{calls.push(url.split('/').pop());return {ok:true,json:()=>calls.length===1?{installation_id:'a'.repeat(32),checkout_token:'x'.repeat(43),expires_at:Math.floor(Date.now()/1000)+600,mp_preview:true,mp_test:sandbox}:{mode:'preview',provider:'mercadopago',currency:'BRL',plan_months:plan,charge_created:false,amount_cents:500,access_granted:false,pix_estimates:{3:{total_cents:505,fee_cents:5},6:{total_cents:1010,fee_cents:10},12:{total_cents:2020,fee_cents:20}}}}};
 vm.runInNewContext(src,{document,URL,location:{hash:'#'+'t'.repeat(43)},history:{replaceState(){}},fetch});await new Promise(r=>setImmediate(r));
 const prices=()=>labels.map(x=>x.textContent.replace(/[^0-9]/g,''));
 const before=prices();assert.deepEqual(before,sandbox?['500','1000','2000']:['579','1079','2079']);
 await children[0].onclick();assert.deepEqual(prices(),['505','1010','2020']);assert(els.choose.disabled);
 await els.choose.onclick();await els.charge.onclick();assert.deepEqual(calls,['redeem','mp-preview']);
 await children[0].onclick();assert.deepEqual(prices(),before);assert.equal(els.choose.disabled,sandbox);
 console.log('OK',sandbox?'card':'Asaas');
}})()
