from playwright.async_api import async_playwright
import asyncio, pathlib, urllib.parse
async def check(browser,kind):
 ctx=await browser.new_context(viewport={"width":390,"height":830},user_agent='IVEPLAYFounderNative/1.2' if kind=='native' else 'Chrome Mobile',reduced_motion='reduce' if kind=='reduced' else 'no-preference')
 page=await ctx.new_page()
 async def serve(route):
  name=urllib.parse.urlparse(route.request.url).path.rsplit('/',1)[1]
  if name=='admin': name='admin.html'
  if name=='chef-fundador.png':return await route.fulfill(path=pathlib.Path('admin-platform/static/logos/chef-fundador.png'))
  if name=='panel-intro.js' and kind=='slow':await asyncio.sleep(1.2)
  if name.endswith('.mp4') and kind=='fail':return await route.abort()
  path=pathlib.Path('admin-platform/static')/name
  if path.is_file():return await route.fulfill(path=path)
  await route.fulfill(status=404,body='')
 await page.route('**/*',serve)
 await page.goto('http://local.test/admin?panel=super_admin',wait_until='commit')
 if kind=='slow':
  await page.wait_for_selector('main',state='attached')
  assert not await page.locator('main').is_visible()
 await page.wait_for_load_state('domcontentloaded')
 if kind in ('normal','slow'):
  await page.wait_for_function('document.querySelector("video")?.currentTime > 0.05',timeout=4500)
  assert not await page.locator('main').is_visible()
  if kind=='normal':
   await page.wait_for_function('!document.querySelector(".panel-intro")',timeout=16000)
   assert await page.locator('main').is_visible()
   await page.reload()
   assert not await page.locator('video').count()
 else:
  await page.locator('main').wait_for(state='visible',timeout=3000)
  assert not await page.locator('video').count()
 print(kind,'OK',flush=True)
 await ctx.close()
async def test():
 async with async_playwright() as p:
  browser=await p.chromium.launch(channel='chrome')
  await asyncio.gather(*[check(browser,k) for k in ('normal','slow','native','reduced','fail')])
  await browser.close()
asyncio.run(test())
