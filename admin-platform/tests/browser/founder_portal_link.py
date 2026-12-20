from pathlib import Path
from io import BytesIO
import base64, re
import zxingcpp
from PIL import Image
from playwright.sync_api import sync_playwright

expected = "https://iveplay-painel-homologacao.onrender.com/commercial-activation"
ui = Path("admin-platform/static/admin-ui.js").read_text()
png = re.search('const founderPortalPng="data:image/png;base64,([^"]+)"',ui)[1]
assert zxingcpp.read_barcode(Image.open(BytesIO(base64.b64decode(png)))).text == expected
print("QR decoded OK")
parts = [ui[ui.index("const founderPortal="):ui.index("let notificationTimer")],
         ui[ui.index("function whatsappSaleLink("):].splitlines()[0],
         ui[ui.index("async function loadStore("):ui.index("async function editClientContact(")]]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    page=browser.new_page(viewport={"width":330,"height":720})
    page.set_content('<form id="storeForm"><input name="display_name"><input name="price"><input name="enabled" type="checkbox"></form><div id="storeLink"></div>')
    page.add_script_tag(content="""
    let token='offline',generation=0,role='super_admin';
    const $=id=>document.getElementById(id);
    const api=async()=>({enabled:true,annual_price_cents:2000,public_id:'seller123',display_name:'Store'});
    const element=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text??''});
    const action=(name,fn)=>Object.assign(element('button',name),{onclick:fn});
    const copy=url=>window.copied=url;
    Object.defineProperty(navigator,'share',{value:({url})=>window.shared=url});
    """+"\n".join(parts))
    page.evaluate("loadStore()")
    assert page.locator('#storeLink a').first.get_attribute("href")==expected
    page.get_by_text("Copiar link",exact=True).click()
    page.get_by_text("Compartilhar",exact=True).click()
    assert page.evaluate("window.copied")==page.evaluate("window.shared")==expected
    assert page.evaluate("new URL(document.querySelector('.whatsapp-sale-link').href).searchParams.get('text')").endswith(expected)
    page.get_by_text("Visualizar / salvar QR Code").click()
    page.locator('dialog img').wait_for(timeout=4000)
    assert page.evaluate("document.querySelector('dialog img').naturalWidth")>0
    page.get_by_text('Fechar').click()
    page.evaluate("role='master_revenda';loadStore()")
    assert page.locator('#storeLink a').first.get_attribute("href").endswith("/venda/seller123")
    print("Founder link, copy, share, WhatsApp, QR, seller isolation OK")
    browser.close()
