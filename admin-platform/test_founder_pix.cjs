// Isolated wallet UI smoke tests. No network or saved Pix data.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const src=fs.readFileSync('static/admin-ui.js','utf8');
function part(a,b){return src.slice(src.indexOf(a),src.indexOf(b,src.indexOf(a)));}
class Node {
 constructor(tag,text=""){this.tag=tag;this.textContent=text;this.dataset={};this.style={};this.children=[];}
 append(...items){this.children.push(...items);}
 replaceChildren(...items){this.children=items;}
 setAttribute(){}
 showModal(){this.open=true;current=this;}
 close(){this.open=false;}
 focus(){} select(){} addEventListener(){}
 all(){return [this,...this.children.flatMap(x=>x.all())];}
 find(label){return this.all().find(n=>n.textContent===label);}
}
let current,requests=[];
const context={role:'super_admin',token:'test',generation:1,
 element:(tag,text)=>new Node(tag,text),document:{body:new Node('body')},money:c=>String(c),
 FormData:class{*[Symbol.iterator](){}},
 api:async(path,method='GET')=>{requests.push([path,method]);return {pix:method==='PUT',bank:false}}};
context.document.createTextNode=text=>new Node('text',text);
let resume,renewed=false;
context.reloadFinance=force=>{renewed=force};
context.document.addEventListener=(name,fn)=>{resume=fn};
context.document.removeEventListener=()=>{};
context.api=async(path,method,data)=>{
 assert.equal(path,"/api/wallet/founder-pix");
 requests.push(data.action);if(data.action==="status")return {state:"DONE",fee:0,amount:1342};assert.equal(data.amount,1342);
 if(data.action==="review")return {state:"REVIEW",amount:1342,name:"Teste",suffix:"1234",ticket:"ticket",fee:0};
 assert.equal(data.amount,1342);
 assert.equal(data.max_fee,0);
 return {state:"PENDING"};
};
vm.runInNewContext(part('function founderPixDialog','function payoutBox'),context);
(async()=>{
 context.role='ultra_master';context.founderPixDialog(1342);assert.equal(requests.length,0);
 context.role='super_admin';context.founderPixDialog(1342);await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(requests,["review"]);
 const f=current.children.find(n=>n.tag==="form"),e={preventDefault(){}};
 const [pw,agree]=f.all().filter(n=>n.tag==="input");
 pw.value="sample";await f.onsubmit(e);assert.deepEqual(requests,["review"]);
 agree.checked=true;
 await Promise.all([f.onsubmit(e),f.onsubmit(e)]);
 assert.equal(pw.value,"");
 assert.deepEqual(requests,["review","confirm"]);
 assert(current.find("Consultar situação"));
 resume();await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(requests,["review","confirm","status"]);
 assert(renewed);assert(current.find("Pix concluído pelo Asaas."));
 console.log("Founder confirmation and return from Asaas OK");
})().catch(err=>{console.error(err);process.exitCode=1});
