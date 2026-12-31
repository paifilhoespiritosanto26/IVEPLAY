import os,time
import hashlib, html, json, pathlib, subprocess, sys, urllib.request, urllib.error, urllib.parse, re
from html.parser import HTMLParser
base="https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/"
apps=[{"name":"IVEPLAY-Original.apk","id":964042982,"old":"4939158d52333082b53e40e9c5c79ced827601868583f599c117d98b54c0351b","version":"1.0.10","new":"c3d306c12febe54416e7c00686f1fb531921401181d8219a25a4739ba1321f5d","idx":0,"previous":"1.0.9","code":"3940584","pkg":"com.ive.play.originalpilot"},{"name":"IVEPLAY-Premium.apk","id":964043227,"old":"eec413e3b3398b7be1cc8a94816b9d721dde4c30f0c91c8927c9af282967ee95","version":"1.0.10","new":"7576996e2a9bb58daacfaebacf9774fa89db9aa642f7a80413690b5ffaad234e","idx":1,"previous":"1.0.9","code":"2621231","pkg":"com.ive.play.premium"},{"name":"IVEPLAY-PRO.apk","id":964044942,"old":"3d485a7553c375e2a1954fea62ae63038b47145cd2c7fc335ef7d259f769cabf","version":"1.0.12","new":"b630855e0f2dda2b6048441e7abb131065464dde2a3e9171197ca2404f9c214c","idx":2,"previous":"1.0.11","code":"5676979","pkg":"com.ive.play.pro"},{"name":"IVEPLAY-Ultra-HD.apk","id":964045156,"old":"c10a2f80151ec8fd7c3f349654fccb10c9c65380486855bb0c4313eed5f04b87","version":"1.0.10","new":"cb2a9154dece23bd812fe7e7dbfb65ffa350f892a01a439eed37f4f1a972b4fe","idx":3,"previous":"1.0.9","code":"3520933","pkg":"com.ive.play.ultrahd"}]
def adb(*args):
    result=subprocess.run(["adb",*args],text=True,stdout=subprocess.PIPE)
    if result.returncode:
        print(result.stdout[:400])
        result.check_returncode()
    return result.stdout.strip()
class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.hrefs.append(dict(attrs).get("href"))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None
def check(code,expected):
    try:
        with urllib.request.build_opener(NoRedirect).open("https://go.aftvnews.com/"+code,timeout=20) as res:
            raw=res.read(1000000).decode("utf-8","replace")
        page=Links()
        page.feed(raw)
        print("Downloader",code,"anchor_match",expected in page.hrefs,"text_match",expected in html.unescape(raw))
        return expected in page.hrefs
    except urllib.error.HTTPError as e:
        print("Downloader",code,"HTTP",e.code)
        return 300<=e.code<400 and e.headers.get("Location")==expected
    except OSError as e:
        print(code,type(e).__name__)
        return False
op=sys.argv[1]
failed=[]
if op=="install":
    assert "android.software.leanback" in adb("shell","pm","list","features")
    print("Android TV",adb("shell","getprop","ro.build.version.release"))
    time.sleep(2)
    adb("wait-for-device")
for app in apps:
    if app["idx"]//2!=int(os.environ["TV_PAIR"]): continue
    name=app["name"]
    if op=="links":
        if not check(app["code"],base+name):
            failed.append(name)
        continue
    for key,version,filename in [("old",app["previous"],name[:-4]+"-"+app["previous"]+"-anterior.apk"),("new",app["version"],name)]:
        path=pathlib.Path(filename)
        if op=="download":
            subprocess.run(["curl","-fsSL","--retry","2","--max-time","90",base+filename,"-o",filename],check=True)
        assert hashlib.sha256(path.read_bytes()).hexdigest()==app[key]
        if op=="install":
            package=app["pkg"]
            assert "Success" in adb("install","-r",filename)
            dump=adb("shell","dumpsys","package",package)
            assert "versionName="+version in dump.split()
            uid=adb("shell","pm","list","packages","-U",package)
            assert "uid:" in uid
            if key=="old":
                prior=uid
            else:
                assert prior==uid
                resolved=adb("shell","cmd","package","resolve-activity","--brief","-a","android.intent.action.MAIN","-c","android.intent.category.LEANBACK_LAUNCHER","-p",package)
                assert package+"/" in resolved, resolved
                print("TV PASS",name,app["previous"],"->",version,"UID preserved, TV launcher present")
assert not failed,failed
