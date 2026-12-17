"""End-to-end check against a fake Discord. Needs ffmpeg, and: pip install playwright && playwright install chromium
Written for macOS/Linux (uses /tmp). Never touches the real gallery-library."""
import json, os, shutil, subprocess, sys, time, urllib.request, urllib.error, pathlib
from playwright.sync_api import sync_playwright
S = pathlib.Path(__file__).parent; OUT = S.parent
shutil.rmtree("/tmp/lib", ignore_errors=True)
env = {**os.environ, "GALLERY_LIBRARY": "/tmp/lib", "GALLERY_DISCORD_API": "http://127.0.0.1:9901/api", "no_proxy": "*"}
ps = [subprocess.Popen([sys.executable, str(S/"fake_discord.py")]), subprocess.Popen([sys.executable, str(OUT/"gallery.py")], env=env)]
U = "http://127.0.0.1:8765"
try:
    for _ in range(80):
        try: urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:9901/api"); break
        except urllib.error.HTTPError: break
        except Exception: time.sleep(.5)
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1360, "height": 850})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
        shot = lambda n: (pg.wait_for_timeout(700), pg.screenshot(path=f"/tmp/{n}.png"))
        pg.goto(U); shot("import")
        pg.get_by_label("Bot token").fill("bad"); pg.get_by_text("Check bot").click(); pg.get_by_text("didn't accept").wait_for()
        pg.get_by_label("Bot token").fill("good"); pg.get_by_text("Check bot").click(); pg.get_by_text("Connected to Saver").wait_for()
        pg.get_by_label("Channel link").fill("https://discord.com/channels/333333333333333333/222222222222222222")
        pg.get_by_role("button", name="Import", exact=True).last.click(); pg.get_by_text("Finished #inspo").wait_for(timeout=90000)
        print(pg.locator(".msg").all_inner_texts()); shot("import2")
        pg.get_by_role("button", name="Import", exact=True).last.click(); pg.wait_for_timeout(500); pg.get_by_text("Finished #inspo").wait_for()
        print("again:", pg.locator(".msg").all_inner_texts()[1])
        pg.get_by_text("Review what came in").click()
        pg.get_by_role("button", name="Possible screenshots").click(); shot("shots")
        pg.get_by_text("Mark or unmark all").click(); print(pg.locator("#commit").inner_text()); pg.locator("#commit").click()
        pg.get_by_role("button", name="Undo last page").click(); pg.wait_for_timeout(300); pg.get_by_role("button", name="Possible screenshots").click()
        pg.get_by_text("Mark or unmark all").click(); pg.locator("#commit").click(); pg.wait_for_timeout(300)
        pg.locator(".review .tile").nth(1).click(); pg.locator(".review .tile").nth(4).click(modifiers=["Shift"]); shot("review")
        print(pg.locator("#commit").inner_text())
        pg.locator(".zoom").first.click(); shot("zoom"); pg.keyboard.press("Escape")
        for _ in range(8):
            if not pg.locator("#commit").count(): break
            for y in range(0, 6000, 700): pg.mouse.wheel(0, 700); pg.wait_for_timeout(60)
            pg.locator("#commit").click(); pg.wait_for_timeout(350)
        shot("done"); pg.get_by_text("See the gallery").click(); shot("gallery")
        pg.locator("#strip button").nth(3).click(); shot("color"); pg.get_by_text("Clear filters").click()
        pg.get_by_label("Search").fill("grunge pink"); print("search:", pg.locator("#count").inner_text()); pg.get_by_text("Clear filters").click()
        pg.get_by_role("button", name="Select", exact=True).click(); pg.locator("#grid .tile").nth(0).click(); pg.locator("#grid .tile").nth(2).click(); shot("select")
        pg.get_by_label("Tag to add").fill("PFP"); pg.get_by_role("button", name="Add tag").click(); pg.wait_for_timeout(300)
        pg.get_by_role("button", name="Stop selecting").click(); pg.get_by_label("Search").fill("pfp"); print("tag search:", pg.locator("#count").inner_text()); pg.get_by_text("Clear filters").click()
        pg.get_by_label("Type").select_option("video"); print("videos", pg.locator("#count").inner_text()); pg.get_by_label("Play GIFs").check(); shot("videos"); pg.get_by_text("Clear filters").click()
        pg.get_by_label("Sort").select_option("color"); pg.get_by_label("Picture size").fill("60"); shot("tiny")
        pg.locator("#grid .tile").nth(5).click(); shot("view"); pg.keyboard.press("ArrowRight"); pg.keyboard.press("Escape")
        pg.get_by_role("button", name="Publish").click(); pg.get_by_label("Gallery name").fill("Inspo"); pg.get_by_text("Build website").click(); pg.get_by_text("Built with").wait_for(); shot("publish"); print(pg.locator(".msg").inner_text())
        data = pathlib.Path("/tmp/lib/site/data.js").read_text(); d = json.loads(data[len("window.SITE="):-1])
        lib = json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(U+"/api/items").read())["items"]
        outs = [i for i in lib if i["status"] != "keep"]
        print("site", len(d["items"]), "left out", len(outs), "leaks", sum(i["id"] in data or (pathlib.Path("/tmp/lib/site/media")/i["file"]).exists() for i in outs), "msg/name leak", "discord.com" in data or "image0" in data)
        print("docs wrongly kept:", [i["name"] for i in lib if i["status"]=="keep" and i.get("shot")], "flagged:", sum(bool(i.get("shot")) for i in lib), "video no thumb:", sum(not i.get("thumb") for i in lib))
        pg.goto("file:///tmp/lib/site/index.html"); shot("site"); print("site buttons:", pg.get_by_text("Leave out").count())
        pg.set_viewport_size({"width": 390, "height": 800}); pg.reload(); shot("phone"); pg.locator("#grid .tile").first.click(); shot("phoneview")
        print("overflow", pg.evaluate("document.documentElement.scrollWidth"), "errors", errs)
        def code(h, data=None):
            try: return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(U+"/api/stop" if data else U+"/api/items", data=data, headers=h)).status
            except urllib.error.HTTPError as e: return e.code
        print("foreign host", code({"Host": "evil.com"}), "no header", code({}, b"{}"))
finally:
    [x.terminate() for x in ps]
