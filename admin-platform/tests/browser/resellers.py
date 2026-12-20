from playwright.sync_api import sync_playwright
from pathlib import Path
import json
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome')
 for width,height in [(360,800),(320,550),(720,320)]:
  page=b.new_page(viewport=dict(width=width,height=height))
  errors=[]
  page.set_default_timeout(3500)
  page.on('pageerror',lambda e:errors.append(str(e)))
  def mock(r):
   path=r.request.url.split('local.test/')[-1]
   if path in ['static/wallet-icons.js','static/admin-ui.js','static/admin-theme.css','static/admin.html']:r.fulfill(path=path)
   else:r.fulfill(body='')
  page.route('**/*',mock)
  page.goto('https://local.test/static/admin.html')
  page.evaluate('''async(role)=>{
  window.calls=[];
  api=async(path,method,data)=>{
  calls.push([path,method,data]);
  if(path==="/api/finance?commercial=1")return {commercial:true,commercial_credits:{balance:0,unlimited:false},activations:2,totals:{gross:1000,pix:158,messages:198,net:644,other:0},entries:["PRO","PREMIUM"].map(app=>({app,gross:500,net:322,pix:79,messages:99,other:0,stamp:1797793200})),fee:79,limit:79};
  if(path.endsWith("/inbox"))return {items:Array.from({length:50},(_,i)=>({id:String(i),read:i>1,title:"Aviso",body:"Exemplo de notificação"})),unread_recent:2};
  if(path==="/api/clients")return Object.assign([{commercial:true,app:"premium",mac:"02:00:00:00:00:01",expires_at:Date.now()/1000+900000,license_kind:"paid"},{commercial:true,app:"pro",mac:"02:00:00:00:00:02",test_until:Date.now()/1000+80000}],{linked:true});
  if(["/api/panels","/api/credits/history"].includes(path))return [];
  if(path==="/api/me")return {id:"founder"};
  return {};
  };
  await enterPanel({role,token:"mock"});
  }''',{360:'chef_master',320:'ultra_master',720:'master_revenda'}[width])
  page.evaluate('document.getElementById("notificationBell").click()')
  page.wait_for_selector('.inbox-list .entry',timeout=2000)
  bar=page.locator('.inbox-bar')
  pos=bar.bounding_box()
  assert page.eval_on_selector('.inbox-list','e=>e.scrollTop=e.scrollHeight')>0
  assert pos==bar.bounding_box() and pos['y']>=0 and pos['y']+pos['height']<height
  page.locator('.inbox-bar button').last.click(timeout=2000)
  page.wait_for_selector('dialog[open]',state='detached')
  page.evaluate('document.getElementById("notificationBell").click()')
  page.locator('.inbox-bar button').first.click(timeout=2000)
  page.wait_for_selector('dialog[open]',state='detached')
  assert page.evaluate('calls.filter(x=>x[1]==="POST")')==[['/api/notifications/read','POST',{'ids':['0','1']}]]
  page.evaluate('openPanelView("financeSection")')
  assert '10,00' in page.locator('#financeMetrics').inner_text()
  assert page.locator('#walletSection').is_visible()
  page.evaluate('openPanelView("walletSection")')
  assert page.locator('#walletSection').is_visible()
  for label in ('6,44','1,58','1,98','PREMIUM','PRO'):
   assert label in page.locator('#walletMetrics').inner_text()
  assert 'Créditos comerciais' in page.locator('#walletMetrics').inner_text()
  assert 'commercial-activation' in page.locator('#storeLink').text_content()
  assert not page.evaluate('calls.some(x=>x[0]==="/api/wallet")')
  page.evaluate('openPanelView("clientSection")')
  assert 'Acesso de teste' in page.locator('#clients').text_content()
  assert 'Licença ativa' in page.locator('#clients').text_content()
  page.locator('.client-card-summary').first.click(timeout=2000)
  assert page.locator('dialog[open] button').all_text_contents()==['Fechar']
  assert not page.locator('#asaasSandboxTest').count()
  assert not page.evaluate('calls.some(x=>x[0].includes("asaas"))')
  assert not errors,errors
  print(width,height,'OK')
  page.close()
