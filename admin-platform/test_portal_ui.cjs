const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync(__dirname+"/static/commercial-activation.js","utf8");
async function run(months,resume=null){
 const nodes={}, inputs=[3,6,12].map(value=>({value:String(value),label:{},closest(){return this.label}}));
 const get=id=>nodes[id]??={hidden:true,style:{},removeAttribute(){}};
 let actions=[];
 const document={getElementById:get,querySelectorAll:()=>inputs,querySelector:s=>s===".choices"?get("choices"):inputs.find(i=>i.checked)};
 const fetch=async(url,req)=>{
  actions.push(url.split("/").pop());
  if(url.endsWith("/status")){
   assert.equal(JSON.parse(req.body).order_id,"d".repeat(64));
   return {ok:true,json:()=>({order_id:"d".repeat(64),status:"fulfilled",access_granted:true,expires_at:Math.floor(Date.now()/1000)+600})};
  }
  return {ok:true,json:()=>({resume_order_id:resume?"d".repeat(64):null,installation_id:"a".repeat(32),checkout_token:"b".repeat(43),expires_at:Math.floor(Date.now()/1000)+600,available_months:months,resume_months:resume})};
 };
 vm.runInNewContext(source,{clearInterval:()=>{},document,fetch,history:{replaceState(){}},location:{hash:"#"+'c'.repeat(43),pathname:'/commercial-activation'}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(actions,["redeem"]);
 return {nodes,actions,shown:inputs.filter(i=>!i.disabled&&!i.label.hidden).map(i=>+i.value),selected:inputs.find(i=>i.checked)?.value};
}
(async()=>{
 const paused=await run([]);
 assert.equal(paused.nodes.plans?.hidden??true,true);
 assert.match(paused.nodes.status.textContent,/pausadas/);
 const pilot=await run([3]);
 assert.deepEqual(pilot.shown,[3]);assert.equal(pilot.selected,"3");
 const live=await run([3,6,12]);assert.deepEqual(live.shown,[3,6,12]);
 const pending=await run([],6);assert.equal(pending.selected,"6");
 assert.equal(pending.nodes.choose.textContent,"Consultar pedido existente");
 await pending.nodes.choose.onclick();
 assert.deepEqual(pending.actions,["redeem","status"]);
 assert.equal(pending.nodes.charge.disabled,true);
 assert.match(pending.nodes.status.textContent,/Licença liberada/);
 const invalid=await run([24]);assert.equal(invalid.nodes.plans?.hidden??true,true);
 console.log("5 UI scenarios passed");
})().catch(err=>{console.error(err);process.exitCode=1});
