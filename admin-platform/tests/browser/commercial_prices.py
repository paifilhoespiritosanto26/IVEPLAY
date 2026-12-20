from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    for width,months,value in [(320,3,579),(360,6,1079),(412,12,2079),(360,3,500)]:
        page=browser.new_page(viewport={"width":width,"height":740})
        page.set_default_timeout(3500)
        calls=[]
        def mock(route):
            path=route.request.url.split("local.test/")[-1].split("#")[0]
            calls.append(path)
            if path in ("commercial-activation.js","commercial-activation.html"):
                route.fulfill(path="static/"+path)
            elif path.endswith("/redeem"):
                route.fulfill(json=dict(installation_id="a"*32,checkout_token="b"*43,expires_at=4102444800))
            elif path.endswith("/order"):
                route.fulfill(json=dict(order_id="c"*64,plan_months=months,amount_cents=value,status="draft"))
            else:
                route.fulfill(body="")
        page.route("**/*",mock)
        page.goto("https://local.test/commercial-activation.html#"+"a"*43)
        page.wait_for_selector("#plans")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator(f'input[value="{months}"]').check()
        page.locator("#choose").click()
        page.wait_for_selector("#price")
        total=f"{value/100:.2f}".replace(".",",")
        assert total in page.locator("#price").inner_text()
        assert ("0,79" in page.locator("#breakdown").inner_text())==(value!=500)
        prompts=[]
        def dismiss(d):
            prompts.append(d.message)
            d.dismiss()
        page.on("dialog",dismiss)
        page.locator("#charge").click()
        assert total in prompts[0] and not any(x.endswith("/charge") for x in calls)
        print(width,months,total,"OK")
        page.close()
