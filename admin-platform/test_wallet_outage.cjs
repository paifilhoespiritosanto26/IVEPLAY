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
let status=503,receiptsDown=false,polls=0;context.setTimeout=fn=>fn();
const nodes={};
function $(id){if(id==="walletDestinations")return nodes[id];return nodes[id]||(nodes[id]=new Node('div'));}
$('walletTitle').after=n=>{n.remove=()=>delete nodes[n.id];nodes[n.id]=n;};
$('financeMetrics').nextElementSibling=new Node('small');
context.document.querySelectorAll=()=>[];
Object.assign(context,{$,metric:(label,v)=>new Node("div",label+" "+v),mercadoPagoBox:()=>{},financeVersion:0,action:text=>new Node('button',text),renderOverviewCharts:()=>{},
 api:async(path,method='GET')=>{
  assert.equal(method,'GET');
  requests.push(path);
  if(path==='/api/wallet/destination')return {pix:true};
  if(path.includes('/api/iptv/'))throw {httpStatus:404};
  if(path.endsWith('view=sync')){
   assert.equal(context.role,'super_admin');
   if(status===403)throw {httpStatus:403};
   if(!polls++)return {balance:null,statement:null};
   return status?{balance:{error:'timeout'},statement:{error:'unavailable'}}:
    {balance:{balance_cents:511,checked_at:123},statement:{commercial:true,activations:3,totals:{gross:1579,messages:198,net:1144}}};
  }
  if(path.endsWith('view=receipts')&&receiptsDown)throw {httpStatus:503};
  if(path.endsWith('view=receipts'))return {receipts_only:true,activations:3,gross:1579,pix:79,activation_days:[]};
  assert.equal(path,'/api/finance?commercial=1');
  if(status)throw {httpStatus:status};
  return {commercial:true,activations:3,totals:{gross:1579}};
 },
 displayCommercial:()=>{$('walletStatus').textContent="OK";}
});
vm.runInNewContext(part('function clearWallet','function walletTile')+
 part('function payoutBox','function displayCommercial')+
 part('function startFinance','async function loadWallet')+
 part('async function optionalListSettings','async function loadIptvOffer'),context);
(async()=>{
 const label='Sacar via Pix';
 await context.startFinance({},[],[],1);
 const group=nodes.walletDestinations;
 assert(group.find(label));
 assert(group.find('Ativações Pix 3'));
 assert(group.find('Antes de mensageria e ajustes 1500'));
 assert(group.find('Não confirmado'));
 assert($('walletStatus').textContent.includes('indisponível'));
 assert(!$('walletMetrics').find('Tentar carregar o extrato'));
 assert($('financeMetrics').find('Abrir carteira'));
 status=0;await context.reloadFinance();
 assert.equal($('walletStatus').textContent,'OK');
 assert.equal(nodes.walletDestinations,group);assert(group.find('511'));assert(group.find('Líquido das vendas 1144'));assert(group.find('Mensageria 198'));
 assert.equal(requests.filter(p=>p==='/api/wallet/destination').length,1);
 status=403;await context.startFinance({},[],[],1);
 assert(!nodes.walletDestinations);
 status=503;receiptsDown=true;
 await context.startFinance({},[],[],1);
 assert(nodes.walletDestinations.find('Ativações Pix Indisponível'));
 assert(nodes.walletDestinations.find(label));
 assert(!nodes.walletDestinations.find('Ativações Pix 0'));
 receiptsDown=false;await context.reloadFinance();
 assert(nodes.walletDestinations.find('Ativações Pix 3'));
 context.role='ultra_master';status=503;
 await context.startFinance({},[],[],1);
 assert(!nodes.walletDestinations.find(label));
 await context.optionalListSettings('/api/iptv/offer','iptvOfferForm','iptvOfferStatus');
 assert($('iptvOfferForm').hidden);
 assert($('iptvOfferStatus').textContent.includes('indisponível'));
 console.log('Wallet: statement outage, recovery, denied access, isolation and optional settings OK');
})().catch(err=>{console.error(err);process.exitCode=1});
