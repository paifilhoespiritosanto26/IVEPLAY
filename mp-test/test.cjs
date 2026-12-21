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
