'use strict';
// One disposable checkout. Never imports an IVEPLAY database or production configuration.
const {createHash}=require('node:crypto');
const device='02:00:00:00:00:01';
const validId=id=>/^ORDTST[A-Z0-9]{26}$/.test(id);
const exact=v=>typeof v==='string' && /^5(?:\.0{1,2})?$/.test(v);

function trial(env, request=fetch){
  const {MP_TRIAL_TOKEN:token,MP_TRIAL_SELLER:seller,MP_TRIAL_RUN:run}=env;
  if(!token||!/^\d{1,20}$/.test(seller)||!/^\d{10}-[a-f0-9]{16}$/.test(run))return null;
  const start=Number(run.slice(0,10))*1000;
  const hash=createHash('sha256').update(run+device).digest('hex');
  const ref='iveplay-'+hash.slice(0,32);
  const key=[hash.slice(0,8),hash.slice(8,12),'4'+hash.slice(13,16),'a'+hash.slice(17,20),hash.slice(20,32)].join('-');
  const path='/teste/'+hash.slice(32);
  const state={mac:device,licensed:false};
  let pending,orderId,checkout;
  async function api(endpoint,body){
    const response=await request('https://api.mercadopago.com'+endpoint,{
      method:body?'POST':'GET',redirect:'error',signal:AbortSignal.timeout(8000),
      headers:{Authorization:'Bearer '+token,Accept:'application/json',
        ...(body?{'Content-Type':'application/json','X-Idempotency-Key':key}:{})},
      body:body?JSON.stringify(body):undefined});
    if(!response.ok)throw Error('provider_'+response.status);
    return response.json();
  }
  function matches(o){
    return validId(o.id)&&String(o.user_id)===seller&&o.external_reference===ref&&
      o.type==='online'&&o.currency==='BRL'&&exact(o.total_amount)&&
      (o.live_mode===undefined||o.live_mode===false);
  }
  async function create(){
    const me=await api('/users/me');
    if(String(me.id)!==seller||!Array.isArray(me.tags)||!me.tags.includes('test_user'))throw Error('seller_unverified');
    const o=await api('/v1/orders',{type:'online',processing_mode:'manual',total_amount:'5.00',
      external_reference:ref,expiration_time:'PT1H',payer:{email:'comprador.iveplay@example.com'},
      items:[{title:'IVEPLAY TESTE - 3 meses',quantity:1,unit_price:'5.00'}]});
    const dest=new URL(o.checkout_url||'https://missing.invalid');
    console.log('Trial shape',JSON.stringify({testId:validId(o.id),prefix:String(o.id).slice(0,6),length:String(o.id).length,
      seller:String(o.user_id)===seller,ref:o.external_reference===ref,online:o.type==='online',currency:o.currency==='BRL',
      amount:exact(o.total_amount),live:o.live_mode===true,created:o.status==='created',host:dest.hostname,
      path:dest.pathname.replace(/[A-Za-z0-9_-]{16,}/g,'*'),params:[...dest.searchParams.keys()],bound:dest.searchParams.get('order_id')===o.id}));
    if(!matches(o)||o.status!=='created'||o.checkout_url!=='https://www.mercadopago.com.br/checkout/v1/redirect?order_id='+o.id)
      throw Error('order_unverified');
    orderId=o.id;
    checkout=o.checkout_url;
    return checkout;
  }
  async function confirm(id){
    if(!validId(id)||orderId&&orderId!==id||state.licensed)return false;
    const o=await api('/v1/orders/'+id);
    if(!matches(o)||o.id!==id||o.status!=='processed'||o.status_detail!=='accredited'||
       !exact(o.total_paid_amount)||o.refunds?.length||o.transactions?.refunds?.length||
       Number(o.refunded_amount??0)!==0||state.licensed)return false;
    orderId=id;
    state.licensed=true;
    console.log('TEST ONLY: verified simulated order for disposable MAC');
    return true;
  }
  return {path,confirm,async open(){
    if(Date.now()<start-60000||Date.now()>start+3600000)throw Error('expired');
    if(!pending)pending=create().catch(e=>{pending=null;throw e});
    return pending;
  },status(){return {...state,ready:!!checkout}},seller};
}
module.exports=trial;
