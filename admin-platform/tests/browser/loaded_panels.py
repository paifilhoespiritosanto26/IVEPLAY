"""Exercise real admin scripts and fetch with simulated data only."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import time

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    for width,offline in [(360,False),(320,False),(412,True)]:
        page=browser.new_page(viewport={"width":width,"height":800},reduced_motion="reduce",service_workers="block")
        errors=[]
        calls=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.set_default_timeout(5000)
        expires=int(time.time())+2000000
        panels=[dict(id=str(i),parent_id="founder",username="demo"+str(i),full_name=None,role=role,
                     status="active",mode="monthly" if i else "credits",expires_at=expires if i else None)
                for i,role in enumerate(["ultra_master","chef_master","ultra_master"])]
        clients=[dict(app=app,mac="02:00:00:00:00:0"+str(i),commercial=True,license_kind="paid",expires_at=expires,
                      owner_id=None,retired=False,blocked=False) for i,app in enumerate(["pro","premium"])]
        data={"login":dict(token="fixture",role="super_admin"),"me":{"id":"founder"},"panels":panels,"clients":clients,
              "credits":{"unlimited":True},"credits/history":[],"config":{},"admin/apps":[],
              "notifications/inbox":dict(items=[],unread_recent=0),"notifications/preferences":dict(enabled=False),
              "finance?commercial=1":dict(commercial=True,activations=2,fee=79,limit=79,entries=[],
              totals=dict(gross=1000,net=644,pix=158,messages=198,other=0))}
        def mock(r):
            path=r.request.url.split("local.test/")[-1]
            calls.append(path)
            if path.startswith("api/"):
                if path=="api/session/resume" or offline and path=="api/panels":
                    r.fulfill(status=503,json={})
                else:
                    r.fulfill(json=data.get(path[4:],{}),headers={"X-Commercial-Macs":"linked"} if path=="api/clients" else {})
            elif path.startswith("static/") and Path(path).is_file():
                r.fulfill(path=path)
            else:
                r.fulfill(status=404,body="")
        page.route("**/*",mock)
        page.goto("https://local.test/static/admin.html")
        page.fill("#loginForm [name=username]","demo")
        page.fill("#loginForm [name=password]","fixture_only")
        page.click("#loginForm button")
        page.wait_for_selector("#walletMetrics .wallet-balance",state="attached")
        assert "api/finance?commercial=1" in calls
        assert len(page.locator("#clients .client-card").all())==2
        if not offline:
            assert page.locator("#panels .customer-tile").count()==3
            assert "ULTRA MASTER" in page.locator("#panels").text_content()
        else:
            assert "Atualizar painel" in page.locator("#panels").text_content()
        page.click('.bottom-nav a[href="#financeSection"]')
        assert "6,44" in page.locator("#walletMetrics").inner_text()
        page.get_by_text("Abrir carteira",exact=True).click()
        assert page.locator("#walletSection").is_visible()
        page.click('.bottom-nav a[href="#clientSection"]')
        assert "PREMIUM" in page.locator("#clients").inner_text()
        page.locator("#clients").get_by_text("Clientes de painéis",exact=True).click()
        assert page.locator("#panels").is_visible()
        if not offline:
            page.fill("#panelCustomerSearch","demo1")
            assert page.locator("#panels .customer-tile").count()==1
            page.locator("#panels .customer-tile").click()
            assert "demo1" in page.locator("dialog[open]").inner_text()
            page.keyboard.press("Escape")
        page.click('.bottom-nav a[href="#portalSection"]')
        assert "commercial-activation" in page.locator("#portal").inner_text()
        assert not errors,errors
        print(width,offline,"OK")
        page.close()
