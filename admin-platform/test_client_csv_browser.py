"""Exercise panel export without real customer records or system downloads."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"),"Node required")
class ClientReportTests(unittest.TestCase):
    def test_mobile_browser_and_support(self):
        script=r"""
const assert=require('assert'),vm=require('vm'),fs=require('fs');
const js=fs.readFileSync('static/admin-ui.js','utf8');
let dialog,result,copied,shared,download;
function element(tag,textContent){
 const el={tag,textContent,style:{},dataset:{},children:[],setAttribute(){},addEventListener(){},
  append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},focus(){},select(){},remove(){},
  click(){download=this.download},showModal(){dialog=this;this.open=true}};
 return el;
}
const ctx={api:async path=>path==='/api/me'?{id:'chef'}:result,generation:0,role:'super_admin',element,
 document:{body:element('body')},location:{origin:'https://example.invalid'},
 navigator:{userAgent:'Android; wv)',clipboard:{writeText:async value=>{copied=value}}},
 URL:{createObjectURL:()=>'blob:test'},Blob:class{},File:class{},setTimeout(){}};
vm.runInNewContext(js.slice(js.indexOf('function licenseNotice('),js.indexOf('function macReport('))+
 js.slice(js.indexOf('function csvCell('),js.indexOf('async function showActivationReceipts('))+
 js.slice(js.indexOf('async function showSupport('),js.indexOf('function clearWallet(')),ctx);
function find(label,node=dialog){if(node.textContent===label)return node;for(const c of node.children){const f=find(label,c);if(f)return f}}
(async()=>{
 result=[{app:'pro',mac:'02:00:00:00:00:01'}];
 await ctx.exportClientReport();
 await find('Copiar CSV').onclick();
 assert(copied.includes('"pro";"02:00:00:00:00:01";"Sem ativação"'));
 assert(!find('Baixar arquivo CSV'));
 await find('Copiar endereço do painel').onclick();assert.equal(copied,'https://example.invalid/admin?panel=super_admin');
 ctx.navigator.userAgent='Chrome';ctx.navigator.canShare=()=>true;ctx.navigator.share=async x=>{shared=x};
 await ctx.exportClientReport();await find('Compartilhar arquivo CSV').onclick();assert.equal(shared.files.length,1);
 find('Baixar arquivo CSV').onclick();assert.equal(download,'iveplay-clientes.csv');
 result.partial=true;await ctx.exportClientReport();assert(find('Tentar novamente'));assert(!find('Copiar CSV'));
 result=[];await ctx.exportClientReport();assert(find('Nenhum cliente na lista para exportar.'));
 result=[{recipient_id:'chef',subject:'Teste',message:'Oi',status:'open'}];
 await ctx.showSupport();assert(find('Chamados das revendas'));assert(find('Enviar resposta'));assert(!find('Abrir chamado'));
 ctx.role='master_revenda';result=[];await ctx.showSupport();assert(find('Central de suporte'));assert(find('Abrir chamado'));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script],cwd=Path(__file__).parent,check=True,timeout=15)
