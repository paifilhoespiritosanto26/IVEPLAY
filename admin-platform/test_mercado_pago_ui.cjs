// Exercise real panel and checkout handlers without browser credentials or payments.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync('static/admin-ui.js','utf8');
const part=src.slice(src.indexOf("async function mercadoPagoBox"),src.indexOf("function startFinance"));
class Item{
 constructor(tag,text){this.tag=tag;this.textContent=text;this.children=[];this.isConnected=true;}
 append(...items){this.children.push(...items)}
 prepend(item){this.children.unshift(item)}
}
const calls=[],navigation=[];
let connected=false;
const context={role:"master_revenda",token:"example",generation:1,URL,
 $:()=>null,element:(tag,text)=>new Item(tag,text),
 location:{assign:u=>navigation.push(u)},
 api:async(path,method)=>{calls.push(path);if(method==="POST")return {url:"https://auth.mercadopago.com/authorization?state=test"};
 return {connected}}};
vm.runInNewContext(part,context);
(async()=>{
 const wallet=new Item();
 await context.mercadoPagoBox(wallet);
 const button=wallet.children[0].children[2];
 assert.equal(button.textContent,"Conectar Mercado Pago");
 await button.onclick();await button.onclick();
 assert.deepEqual(calls,["/api/mp/status","/api/mp/connect"]);
 assert.equal(navigation.length,1);
 connected=true;
 await context.mercadoPagoBox(wallet);
 assert(wallet.children[0].children[1].textContent.includes("conectado"));
 context.role="super_admin";await context.mercadoPagoBox(wallet);
 assert.equal(wallet.children.length,2);
 const form={querySelector:()=>submit},submit={},note={};
 const checkout=fs.readFileSync("static/mp-checkout.js","utf8");
 const page={location:{hash:"#"+'x'.repeat(43),assign:u=>navigation.push(u)},URL,
 history:{replaceState(){}},document:{querySelector:q=>q==="form"?form:note},
 FormData:class{get(){return "6"}},fetch:async(path,opts)=>{
  assert.equal(path,"/api/mp/checkout");
  assert.deepEqual(JSON.parse(opts.body),{ticket:"x".repeat(43),months:6});
  return {ok:true,json:async()=>({url:"https://www.mercadopago.com.br/checkout/v1/redirect?order_id=ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP9&pref_id=20-demo"})};
 }};
 vm.runInNewContext(checkout,page);
 await form.onsubmit({preventDefault(){}});
 assert.equal(navigation[1],"https://www.mercadopago.com.br/checkout/v1/redirect?order_id=ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP9&pref_id=20-demo");
 submit.disabled=false;
 page.fetch=async()=>({ok:true,json:async()=>({url:navigation[1].replace("ORDTST","ORD")})});
 await form.onsubmit({preventDefault(){}});
 assert.equal(navigation.length,2);
 assert.match(note.textContent,/indisponível/);
 console.log("MP seller and checkout browser handlers OK");
})().catch(err=>{console.error(err);process.exitCode=1});
