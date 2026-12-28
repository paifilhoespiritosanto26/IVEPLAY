// Exercise only the client list renderer, without a real account or network.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('static/admin-ui.js','utf8');
const between=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const elements={};
function element(tag,textContent=""){
 const children=[],dataset={},attrs={},classes=[];
 return {tag,textContent,children,dataset,attrs,value:"",classList:{add:name=>classes.push(name)},
  append:(...items)=>children.push(...items),prepend:item=>children.unshift(item),
  setAttribute:(k,v)=>attrs[k]=v,replaceChildren:()=>children.splice(0),
  querySelectorAll:()=>children.filter(c=>c.dataset.unactivated),
  querySelector:sel=>sel.includes("data-mac-filter")?
    children.find(c=>c.dataset.macFilter&&c.attrs["aria-pressed"]==="true"):
    children.find(c=>c.type==="search"),addEventListener(){},showModal(){},close(){}};
}
elements.clients=element("div");
const context={element,$:id=>elements[id],role:"super_admin",me:{id:"owner"},date:String,
 document:{body:element("body")},action:label=>element("button",label),
 exportClientReport(){},showSupport(){},rows:(id,clients,render)=>{
  const box=elements[id];box.replaceChildren();
  for(const c of clients){const card=element("div");render(card,c);box.append(card);}
 }};
vm.runInNewContext(between("function licenseNotice","function csvCell")+
 between(" const showClients=clients=>{"," showClients(clients);")+"\nthis.render=showClients;",context);
const now=Date.now()/1000;
const pending={app:"premium",mac:"AA",commercial:true,license_kind:"unknown",portal_requested_at:1};
const active={...pending,mac:"BB",license_kind:"paid",expires_at:now+9*86400};
const trial={...pending,mac:"CC",license_kind:"trial",expires_at:now-1};
assert.equal(context.licenseNotice(active),"Licença ativa");
assert.equal(context.licenseNotice(trial),"Teste encerrado");
assert.equal(context.licenseNotice({...trial,expires_at:now+99}),"Período de teste");
assert.equal(context.licenseNotice({...active,expires_at:now-1}),"Licença vencida");
assert.equal(context.licenseNotice({...pending,retired:true}),"MAC substituído");
assert.equal(context.licenseNotice({...pending,blocked:true}),"Bloqueado");
assert.equal(context.licenseNotice({...pending,license_kind:"review"}),"Em verificação");
assert.equal(context.licenseNotice(pending,now,true),"Consulta incompleta");
const clients=[pending,active,trial];
const toggle=()=>elements.clients.children.find(c=>c.dataset.macFilter);
const visible=()=>elements.clients.querySelectorAll(".client-card").filter(c=>!c.hidden);
context.render(clients);
assert.equal(toggle().textContent,"Sem ativação (1)");
toggle().onclick();
assert.equal(visible().length,1);
visible()[0].children[0].onclick();
assert(context.document.body.children.at(-1).children.some(n=>n.textContent.includes("solicitou acesso ao portal")));
context.render(clients);
assert.equal(visible().length,1);
const search=elements.clients.querySelector('input[type="search"]');
search.value="bb";search.oninput();assert.equal(visible().length,0);
toggle().onclick();assert.equal(visible().length,1);
search.value="";search.oninput();assert.equal(visible().length,3);
clients.partial=true;
context.render(clients);
assert.equal(toggle(),undefined);
assert.equal(visible()[0].dataset.unactivated,"no");
console.log("Client status, portal request, search, filter and incomplete data OK");
