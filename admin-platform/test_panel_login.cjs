const fs=require("node:fs"),assert=require("node:assert/strict"),vm=require("node:vm");
const source=fs.readFileSync(process.argv[2]||"static/admin-ui.js","utf8");
const part=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const role="ultra_master",out={role,token:"synthetic"};
let calls=0,entered=[],logouts=0,username="marcos33";
const ctx={URLSearchParams,location:{search:"?panel=ultra_master"},titles:{ultra_master:"Ultra",super_admin:"Chef"},
 $:()=>({addEventListener(){}}),token:"",generation:0,busy:false,
 api:async(path,method,body)=>{
  assert.equal(path,"/api/session/resume");assert.equal(method,"POST");
  assert.equal(body.panel,new URLSearchParams(ctx.location.search).get("panel")||undefined);
  calls++;return out
 },fetch:async(path,opts)=>{
 assert.equal(opts.headers.Authorization,"Bearer synthetic");
 if(path==="/api/logout"){logouts++;return {}}
 assert.equal(path,"/api/me");return {ok:true,json:async()=>({id:"id",username,role})}
 },run:fn=>fn(),enterPanel:async(o,a)=>entered.push(a.username)};
vm.runInNewContext(part("let loginStarted=","async function enterPanel(")+part("async function resumeRememberedPanel()","resumeRememberedPanel();"),ctx);
(async()=>{
 for(const kind of ["invalid","__proto__","constructor",""]){
  ctx.location.search="?panel="+kind;await ctx.resumeRememberedPanel();assert.equal(calls,0)
 }
 // A remembered session must match the requested panel, even on a phone authorization link.
 ctx.location.search="?panel=super_admin";await ctx.resumeRememberedPanel();
 assert.equal(calls,1);assert.deepEqual(entered,[]);
 ctx.location.search="?panel=ultra_master&authorize=phone";await ctx.resumeRememberedPanel();
 assert.equal(calls,2);assert.deepEqual(entered,["marcos33"]);entered=[];
 assert.equal((await ctx.checkedAccount(out," Marcos33 ")).username,"marcos33");
 await assert.rejects(ctx.checkedAccount(out,"joao"),/divergente/);assert.equal(logouts,1);
 username="joao";assert.equal((await ctx.checkedAccount(out,"joao")).username,"joao");
 ctx.location.search="?panel=super_admin&authorize=phone";await ctx.resumeRememberedPanel();assert.equal(entered.length,0);
 ctx.location.search="";await ctx.resumeRememberedPanel();assert.deepEqual(entered,["joao"]);
 const pending=ctx.resumeRememberedPanel();ctx.manualLogin();await pending;assert.equal(entered.length,1);
 console.log("Panel login, role check and phone link OK")
})().catch(err=>{console.error(err);process.exitCode=1});
{
 const controls={},settings={
  $:key=>controls[key]??={},loadIptvOffer:()=>"offer",loadIptvSupplier:()=>"supplier"
 };
 vm.runInNewContext(part("function listSettingsRequests(","async function optionalListSettings("),settings);
 assert.equal(settings.listSettingsRequests({list_settings_available:false}).length,0);
 assert.equal(controls.iptvOfferForm.hidden,true);
 assert.equal(controls.iptvSupplierForm.hidden,true);
 assert.deepEqual([...settings.listSettingsRequests({list_settings_available:true})],["offer","supplier"]);
}
