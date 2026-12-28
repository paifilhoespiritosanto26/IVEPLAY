// Only navigation to the panel may receive public recovery instructions.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const handlers={},origin="https://example.invalid";
let network;
const self={location:{origin},addEventListener:(name,cb)=>handlers[name]=cb};
vm.runInNewContext(fs.readFileSync("static/panel-worker.js","utf8"),{self,Response,URL,fetch:()=>network()});
async function navigation(path,mode="navigate",method="GET"){
 let result;
 handlers.fetch({request:{url:origin+path,mode,method},respondWith:p=>result=p});
 return result;
}
(async()=>{
 network=async()=>{throw Error("offline");};
 for(const path of ["/admin-legacy","/api/founder/rescue","/admin/session","/static/admin.html"]){
  assert.equal(await navigation(path),undefined);
 }
 assert.equal(await navigation("/admin","cors"),undefined);
 assert.equal(await navigation("/admin","navigate","POST"),undefined);
 const fallback=await navigation("/admin?secret=masked");
 assert.equal(fallback.status,503);assert.equal(fallback.headers.get("Cache-Control"),"no-store");
 const page=await fallback.text();
 assert.match(page,/Acordar e abrir painel/);assert(!page.includes("masked"));
 for(const status of [502,503,504]){
  network=async()=>new Response("bad",{status});
  assert.match(await (await navigation("/admin")).text(),/Acordar e abrir painel/);
 }
 for(const status of [200,403,404,429,503]){
  const response=new Response("untouched",{status,headers:{"Retry-After":"60"}});
  network=async()=>response;
  assert.equal(await navigation("/admin"),response);
 }
 console.log("Panel service worker emergency navigation and no-store checks OK");
})().catch(e=>{console.error(e);process.exitCode=1});
