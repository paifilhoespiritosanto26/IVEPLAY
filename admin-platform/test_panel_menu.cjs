const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/admin-ui.js','utf8'),css=fs.readFileSync('static/admin-theme.css','utf8');
const start=source.indexOf('const menuButton='),end=source.indexOf('const titles=',start);
assert(start>=0&&end>start);
function node(){
 const events={},attrs={};
 return {events,attrs,addEventListener:(event,fn)=>events[event]=fn,setAttribute:(k,v)=>attrs[k]=v,getAttribute:k=>attrs[k],focus(){document.activeElement=this}};
}
const document=node(),button=node(),nav=node(),shade=node(),size=node(),links=[node(),node()];
document.createElement=()=>shade;nav.before=x=>assert.equal(x,shade);
nav.querySelector=()=>links[0];nav.querySelectorAll=()=>links;
let visible=false;
const dashboard={classList:{toggle(k,v){assert.equal(k,'menu-open');visible=v}}};
vm.runInNewContext(source.slice(start,end),{document,window:{matchMedia:()=>size},$:k=>({panelMenu:button,quickNav:nav,dashboard})[k]});
const check=state=>{assert.equal(visible,state);assert.equal(button.attrs['aria-expanded'],String(state))};
const tap=()=>button.events.click({detail:1});
tap();check(true);tap();check(false);
tap();shade.events.click();check(false);
tap();size.events.change();check(false);
button.events.click({detail:0});check(true);assert.equal(document.activeElement,links[0]);
document.events.keydown({key:'Escape',preventDefault(){}});check(false);assert.equal(document.activeElement,button);
assert.match(css,/#dashboard > #quickNav\s*\{[^}]*position:fixed[^}]*width:50vw[^}]*overflow-y:auto/);
assert.doesNotMatch(css,/#dashboard\.menu-open[^{]*(?:overview|metric|grid|section)|#dashboard\.menu-open\s*\{[^}]*grid-template/);
assert.match(source,/function openPanelView[\s\S]*?setPanelMenu\(false\)/);
console.log('Menu checks passed');
