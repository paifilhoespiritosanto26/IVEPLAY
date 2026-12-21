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
let reviewed=0;
context.founderPixDialog=()=>reviewed++;
vm.runInNewContext(part('function payoutBox','function displayCommercial'),context);
(async()=>{
 const box=new Node('div');
 context.payoutBox(box);
 await new Promise(resolve=>setImmediate(resolve));
 const button=box.find('Sacar R$ 5,00 via Pix');
 assert(button.disabled);
 assert(!src.includes('Simular saque via Pix'));
 box.find('Cadastrar chave Pix').onclick();
 await current.children[0].onsubmit({preventDefault(){}});
 assert(!button.disabled);
 button.onclick();
 assert.equal(reviewed,1);
 assert(requests.every(([path])=>path==='/api/wallet/destination'));
 context.generation++;
 button.onclick();
 assert.equal(reviewed,1);
 console.log('Pix: only review after key registration OK');
})().catch(err=>{console.error(err);process.exitCode=1});
