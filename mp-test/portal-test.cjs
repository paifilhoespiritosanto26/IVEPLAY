'use strict';
const assert=require('node:assert/strict');
const {once}=require('node:events');
const {createHmac,randomBytes}=require('node:crypto');
const server=require('./server.cjs');
const portal=require('./portal.cjs');
(async()=>{
 const secret=randomBytes(32).toString('hex');
 const ts=Math.floor(Date.now()/1000);
 const env={MP_TRIAL_RUN:ts+'-abcd1234abcd1234',MP_TRIAL_SELLER:'23',MP_TRIAL_TOKEN:'fake'};
 const orders=new Map(),keys=new Set();
 const demo=portal(env,async(endpoint,options)=>{
  let result={id:23,tags:['test_user']};
  if(options.method==='POST'){
   const id='ORDTST'+String(orders.size+1).padStart(26,'0');
   const body=JSON.parse(options.body);
   keys.add(options.headers['X-Idempotency-Key']);
   result={...body,id,status:'created',currency:'BRL',user_id:23,live_mode:false,
    checkout_url:'https://www.mercadopago.com.br/checkout/v1/redirect?order_id='+id};
   orders.set(id,result);
  }else if(endpoint.includes('/orders/')){
   const o=orders.get(endpoint.split('/').pop());
   result={...o,status:'processed',status_detail:'accredited',total_paid_amount:o.total_amount};
  }
  return {ok:true,json:async()=>result};
 });
 const app=server(secret,demo).listen(0,'127.0.0.1');
 await once(app,'listening');
 try{
  const base='http://127.0.0.1:'+app.address().port;
  const url=base+demo.path;
  assert.equal((await fetch(url)).status,200);
  assert.equal((await fetch(base+'/commercial-activation.js')).status,200);
  const post=(action,data,origin='https://iveplay-mp-webhook-teste.onrender.com')=>
   fetch(url+'/'+action,{method:'POST',headers:{origin,'content-type':'application/json'},body:JSON.stringify(data)});
  for(const app of ['ORIGINAL','PRO','PREMIUM','ULTRA HD'])for(const months of [3,6,12]){
   const data={app,plan_months:months,installation_id:'0'.repeat(32)};
   assert.equal((await post('mp-test',data,'https://other.invalid')).status,403);
   assert.equal((await post('mp-test',{...data,price:1})).status,422);
   const preview=await (await post('mp-preview',data)).json();
   assert.equal(preview.amount_cents,({3:500,6:1000,12:2000})[months]);
   const status=async()=> (await post('mp-test-status',data)).json();
   assert.equal((await status()).simulated_active,false);
   const [a,b]=await Promise.all([1,2].map(async()=> (await post('mp-test',data)).json()));
   assert.equal(a.checkout_url,b.checkout_url);
   const id=new URL(a.checkout_url).searchParams.get('order_id');
   assert.equal(orders.get(id).items[0].title,preview.title);
   assert.equal(Number(orders.get(id).total_amount)*100,preview.amount_cents);
   const sig=createHmac('sha256',secret).update('id:'+id.toLowerCase()+';request-id:req;ts:'+ts+';').digest('hex');
   const notify=()=>fetch(base+'/api/mp/webhook?data.id='+id,{method:'POST',
    headers:{'x-request-id':'req','x-signature':'ts='+ts+',v1='+sig},
    body:JSON.stringify({user_id:23,type:'order',action:'order.processed',live_mode:false,data:{id}})});
   for(const response of await Promise.all([notify(),notify()]))assert.equal(response.status,200);
   assert.equal((await status()).simulated_active,true);
   assert.equal((await status()).access_granted,false);
   assert.equal((await post('mp-test',data)).status,409);
  }
  assert.equal(orders.size,12);assert.equal(keys.size,12);
  console.log('PASS: 12 isolated orders, 24 clicks, 24 signed deliveries');
 }finally{app.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
