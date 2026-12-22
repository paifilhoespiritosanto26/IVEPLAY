const server=require('./server.cjs');
const assert=require('node:assert/strict');
const {randomBytes,createHmac}=require('node:crypto');
const {once}=require('node:events');
(async()=>{
  const key=randomBytes(32).toString('hex');
  const ts=Math.floor(Date.now()/1000);
  const sig=createHmac('sha256',key).update('id:ordtst123;request-id:req;ts:'+ts+';').digest('hex');
  for (const configured of [false,true]){
    const app=server(configured?key:undefined).listen(0,'127.0.0.1');
    await once(app,'listening');
    try {
      const base='http://127.0.0.1:'+app.address().port;
      const path=base+'/api/mp/webhook?data.id=ORDTST123';
      const post=async(headers,fields={},suffix='')=>(await fetch(path+suffix,{method:'POST',headers,
        body:JSON.stringify({type:'order',live_mode:false,data:{id:'ORDTST123'},...fields})})).status;
      const headers={'x-request-id':'req','x-signature':'ts='+ts+',v1='+sig};
      assert.equal((await fetch(base+'/healthz')).status,200);
      assert.equal((await fetch(base+'/api/mp/checkout')).status,404);
      assert.equal(await post({}),401);
      assert.equal(await post(headers),configured?200:503);
      if(configured){
        assert.equal(await post({...headers,'x-request-id':'wrong'}),401);
        assert.equal(await post(headers,{live_mode:true}),422);
        assert.equal(await post(headers,{type:'payment'}),422);
        assert.equal(await post(headers,{data:{id:'other'}}),422);
        assert.equal(await post(headers,{},'&data.id=ORDTST123'),401);
      }
    } finally {app.close();}
  }
  console.log('Test webhook checks passed');
})().catch(e=>{console.error(e);process.exitCode=1});

(async()=>{
 const trial=require('./trial.cjs');
 const env={MP_TRIAL_SELLER:'23',MP_TRIAL_RUN:Math.floor(Date.now()/1000)+'-1234567890abcdef',MP_TRIAL_TOKEN:'fake'};
 const id='ORDTST'+'A'.repeat(26);
 const url='https://www.mercadopago.com.br/checkout/v1/redirect?order_id='+id+'&pref_id=23-demo';
 let tags=[],created=0,order;
 const demo=trial(env,async(endpoint,options)=>{
   let result={id:23,tags};
   if(options.method==='POST'){
     created++;
     const data=JSON.parse(options.body);
     assert.equal(data.total_amount,'5.00');
     assert.equal(data.marketplace_fee,undefined);
     order={...data,id,status:'created',user_id:'23',currency:'BRL',checkout_url:url};
     result=order;
   }else if(endpoint.endsWith(id))result=order;
   return {ok:true,json:async()=>result};
 });
 assert.equal(trial({}),null);
 await assert.rejects(demo.open(),/seller_unverified/);
 assert.equal(created,0);
 tags=['test_user'];
 assert.deepEqual(await Promise.all([demo.open(),demo.open()]),[url,url]);
 assert.equal(created,1);
 assert.equal(await demo.confirm(id),false);
 const paid={...order,status:'processed',status_detail:'accredited',total_paid_amount:'5.00'};
 for(const change of [{currency:'USD'},{user_id:'24'},{total_amount:'6.00'},{total_paid_amount:'4.99'},
  {external_reference:'unrelated'},{live_mode:true},{transactions:{refunds:[{}]}},{status:'pending'}]){
   order={...paid,...change};
   assert.equal(await demo.confirm(id),false);
   assert.equal(demo.status().licensed,false);
 }
 order=paid;
 assert.equal(await demo.confirm(id),true);
 assert.equal(await demo.confirm(id),false);
 assert.equal(demo.status().licensed,true);
 console.log('Isolated trial OK');
})().catch(e=>{console.error(e);process.exitCode=1});
