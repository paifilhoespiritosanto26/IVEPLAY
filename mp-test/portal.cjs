'use strict';
const trial=require('./trial.cjs');
const fs=require('node:fs');
const {createHash}=require('node:crypto');
const html=fs.readFileSync(__dirname+'/portal.html');
const script=fs.readFileSync(__dirname+'/portal.js');
const origin='https://iveplay-mp-webhook-teste.onrender.com';
module.exports=function portal(env,send=fetch){
 const run=env.MP_TRIAL_RUN;
 const pilot=trial(env,send);
 if(!pilot)return null;
 const path='/teste/'+createHash('sha256').update(run+'02:00:00:00:00:01').digest('hex').slice(32);
 const cases=new Map();
 const until=Number(run.slice(0,10))*1000+3600000;
 for(const app of ['ORIGINAL','PRO','PREMIUM','ULTRA HD']){
  for(const months of [3,6,12])cases.set(app+':'+months,trial(env,send,app,months));
 }
 async function confirm(id){
  const target=[...cases.values()].find(item=>item.owns(id));
  if(!target){
   const order=await pilot.lookup(id);
   const restored=[...cases.values()].find(item=>item.ref===order?.external_reference);
   return restored?restored.confirm(id,order):false;
  }
  return target.confirm(id);
 }
 async function serve(req,res,url,end){
  const page=url.pathname===path;
  const asset=url.pathname==='/commercial-activation.js';
  if(!page&&!asset&&!url.pathname.startsWith(path+'/'))return false;
  if(Date.now()>until){end(410,'expired');return true;}
  if(req.method==='GET'&&(page||asset)){
   res.writeHead(200,{'Content-Type':(page?'text/html':'application/javascript')+'; charset=utf-8',
    'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff',
    'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"});
   res.end(page?html:script);return true;
  }
  const action=url.pathname.slice(path.length+1);
  if(req.method!=='POST'||!['mp-preview','mp-test','mp-test-status'].includes(action)){
   end(404,'unknown');return true;
  }
  if(req.headers.origin!==origin||req.headers['content-type']!=='application/json'){
   end(403,'blocked');return true;
  }
  let body='';
  for await(const chunk of req){
   body+=chunk;
   if(body.length>512){end(413,'oversize');return true;}
  }
  const data=JSON.parse(body);
  const {app,plan_months:months}=data;
  const target=cases.get(app+':'+months);
  if(Object.keys(data).sort().join(',')!=='app,installation_id,plan_months'||
     data.installation_id!=='0'.repeat(32)||typeof app!=='string'||!Number.isInteger(months)||!target){
   end(422,'invalid');return true;
  }
  const result={mode:'test',access_granted:false,plan_months:months};
  if(action==='mp-preview')Object.assign(result,{mode:'preview',provider:'mercadopago',currency:'BRL',
    title:'IVEPLAY '+app+' TESTE - '+months+' meses',charge_created:false,amount_cents:({3:500,6:1000,12:2000})[months]});
  if(action==='mp-test-status')result.simulated_active=target.status().licensed;
  if(action==='mp-test'){
   try{result.checkout_url=await target.open();}
   catch{end(409,'unavailable');return true;}
  }
  res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'});
  res.end(JSON.stringify(result));return true;
 }
 return {serve,confirm,seller:pilot.seller,path};
};
