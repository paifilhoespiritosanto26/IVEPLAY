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
let status=503,receiptsDown=false;
const nodes={};
function $(id){if(id==="walletDestinations")return nodes[id];return nodes[id]||(nodes[id]=new Node('div'));}
$('walletTitle').after=n=>{n.remove=()=>delete nodes[n.id];nodes[n.id]=n;};
$('financeMetrics').nextElementSibling=new Node('small');
context.document.querySelectorAll=()=>[];
Object.assign(context,{$,metric:(label,v)=>new Node("div",label+" "+v),financeVersion:0,action:(text,onclick)=>Object.assign(new Node('button',text),{onclick}),
 renderOverviewCharts:()=>{},mpConnection:()=>{},linkedPanel:false,
 api:async(path,method='GET')=>{
  assert.equal(method,'GET');
  requests.push(path);
  if(path==='/api/wallet/destination')return {pix:true};
  if(path.includes('/api/iptv/'))throw {httpStatus:404};
  if(path.endsWith('view=mercadopago')){
   if(status)throw {httpStatus:status};
   return {provider:'mercadopago',activations:3,gross:1579,deductions:435,net:1144,pending:0,review:0,receipts:[]};
  }
  assert(path.endsWith('view=receipts'));
  if(receiptsDown)throw {httpStatus:503};
  return {receipts_only:true,activations:2,gross:2500};
 }
});
vm.runInNewContext(part('function clearWallet','function walletTile')+
 part('function payoutBox','function displayCommercial')+
 part('function mpStatement','async function loadWallet')+
 part('async function optionalListSettings','async function loadIptvOffer'),context);
(async()=>{
 const label='Sacar via Pix', box=$('walletMetrics'),old='Consultar comprovantes anteriores';
 await context.startFinance({},[],[],1);
 assert($('walletStatus').textContent.includes('indisponível'));
 assert(!box.find('Ativações 0'));
 assert(!box.find(label));
 // Earlier receipts remain separate even if the current statement is unavailable.
 await box.find(old).onclick();
 assert(box.all().some(n=>n.textContent.includes('2 ativações')&&n.textContent.includes('2500')));
 assert(!box.find('Vendas brutas 2500'));
 status=0;await context.reloadFinance(true);
 assert(box.find('Ativações 3'));assert(box.find('Líquido confirmado 1144'));
 assert(box.find('Descontos confirmados 435'));
 receiptsDown=true;
 await assert.rejects(box.find(old).onclick(),e=>e.httpStatus===503);
 assert(box.find('Vendas brutas 1579'));
 status=403;await context.startFinance({},[],[],1);
 assert(!box.find('Líquido confirmado 1144'));
 assert(!nodes.walletDestinations);
 assert(!requests.includes('/api/wallet/destination'));
 // Legacy provider controls remain restricted, separate from the MP statement.
 const previous=new Node('div');context.payoutBox(previous);await Promise.resolve();
 assert(previous.find(label));assert.equal(previous.find(label).disabled,false);
 assert.equal(requests.filter(p=>p==='/api/wallet/destination').length,1);
 context.role='ultra_master';status=503;
 const other=new Node('div');context.payoutBox(other);await Promise.resolve();
 assert(!other.find(label));
 const before=requests.length;await context.startFinance({},[],[],1);
 assert.equal(requests.length,before);
 await context.optionalListSettings('/api/iptv/offer','iptvOfferForm','iptvOfferStatus');
 assert($('iptvOfferForm').hidden);
 assert($('iptvOfferStatus').textContent.includes('indisponível'));
 console.log('Wallet: statement outage, recovery, denied access, isolation and optional settings OK');
})().catch(err=>{console.error(err);process.exitCode=1});
