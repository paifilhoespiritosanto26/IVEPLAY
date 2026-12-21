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
vm.runInNewContext(part('function pixAmountCents','function showWalletStatementDesign')+
 part('function payoutPreview','function displayCommercial'),context);
for(const [s,n] of [['0,01',1],['25,5',2550],['25.50',2550],['1.000,75',100075],['1000000',100000000],['-2',null],['0',null],['2,555',null],['1e2',null],['1000000,01',null],['',null]]){
 assert.equal(context.pixAmountCents(s),n);
}
const e={preventDefault(){}};
(async()=>{
 const box=new Node('div');
 context.payoutBox(box);
 await new Promise(resolve=>setImmediate(resolve));
 const simulate=box.find('Simular saque via Pix');
 assert(simulate.hidden);
 box.find('Cadastrar chave Pix').onclick();
 await current.children[0].onsubmit(e);
 assert(!simulate.hidden);
 simulate.onclick();assert(current.find('Valor do saque (R$)'));
 for(const role of ['super_admin','chef_master','ultra_master','master_revenda']){
  context.role=role;
  simulate.onclick();
  const dialog=current,form=dialog.children[0],input=form.all().find(n=>n.tag==='input');
  assert.equal(input.inputMode,'decimal');
  assert(!dialog.all().some(n=>n.textContent.includes('3%')));
  input.value='0';form.onsubmit(e);assert.equal(dialog.children[0],form);
  input.value='100,00';form.onsubmit(e);
  const founder=role==='super_admin';
  assert.equal(dialog.all().some(n=>n.textContent.includes('3%')),!founder);
  assert(dialog.find('Líquido antes de eventuais tarifas bancárias: '+(founder?10000:9700)));
  dialog.find('Alterar valor').onclick();assert(dialog.find('Cancelar'));
  assert(!dialog.all().some(n=>n.textContent.includes('3%')));
  input.value='22,50';form.onsubmit(e);
  dialog.find('Concluir simulação').onclick();
  assert(dialog.find('Simulação concluída'));
  dialog.find('Fechar').onclick();assert(!dialog.open);
 }
 assert.deepEqual(requests,[['/api/wallet/destination','GET'],['/api/wallet/destination','PUT']]);
 console.log('Pix simulation OK: amount parsing, registration, 4 roles, editing, no payment calls.');
})().catch(err=>{console.error(err);process.exitCode=1});
