const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const source=fs.readFileSync("static/admin-ui.js","utf8");
const calls=[];
let dialog,now=0,tick;
function element(tag,textContent){
 const el={tag,textContent,children:[],append(...nodes){this.children.push(...nodes)},
 replaceChildren(...nodes){this.children=nodes},dataset:{},setAttribute(){},reset(){},
 addEventListener(k,cb){this[k]=cb},showModal(){this.open=true},focus(){},remove(){}};
 if(tag==="dialog")dialog=el;
 return el;
}
const ctx={element,document:{body:element("body")},Date:{now:()=>now},
 setTimeout(fn){tick=fn;return 1},clearTimeout(){tick=null},
 async api(path,method,data){calls.push({path,method,data})}};
vm.runInNewContext(source.slice(source.indexOf("function founderEmail("),source.indexOf("const forgotFounder="))+';founderEmail("reset")',ctx);
(async()=>{
 const form=dialog.children[0],submit=()=>form.onsubmit({preventDefault(){}});
 const email=form.children[1].children[0];
 email.value=" teste@example.invalid ";
 await submit();
 const resend=form.children.find(x=>x.textContent?.startsWith("Reenviar"));
 assert.ok(resend.disabled);
 await resend.onclick();assert.equal(calls.length,1);
 const inputs=form.children.filter(x=>x.tag==="label").map(x=>x.children[0]);
 inputs[1].value="000017";inputs[2].value=inputs[3].value="Senha1234";
 now=180000;tick();assert.equal(resend.disabled,false);
 await Promise.all([resend.onclick(),resend.onclick()]);
 assert.equal(calls.length,2);
 assert.deepEqual(JSON.parse(JSON.stringify(calls[1])),{path:"/api/founder/email-recovery",method:"POST",data:{purpose:"reset",email:"teste@example.invalid"}});
 assert.equal(inputs[1].value,"");assert.ok(resend.disabled);
 inputs[1].value="000018";await submit();
 assert.equal(calls[2].data.code,"000018");assert.equal(tick,null);
 console.log("Reenvio, intervalo, duplo toque e redefinição OK");
})().catch(e=>{console.error(e);process.exitCode=1});
