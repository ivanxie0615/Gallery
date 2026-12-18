"""Fake Discord for testing: 260 messages of generated art, GIFs, videos, pins, school screenshots."""
import io, json, math, random, subprocess, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageDraw, ImageFilter
P = 9901; B = f"http://127.0.0.1:{P}"
rnd = random.Random(4); files = {}; msgs = []
import colorsys
def col(h, s, l): return tuple(int(c*255) for c in colorsys.hls_to_rgb(h % 1, l, s))
def art(i, size):
    h, s = rnd.random(), rnd.choice([.1, .45, .7, .9]); l = rnd.uniform(.15, .75)
    w, hh = size; im = Image.new("RGB", (w, hh), col(h, s, l)); d = ImageDraw.Draw(im)
    for k in range(rnd.randint(3, 9)):
        r = rnd.randint(w//10, w//2); x, y = rnd.randint(0, w), rnd.randint(0, hh)
        c = col(h + rnd.uniform(-.12, .12), s, min(.95, max(.05, l + rnd.uniform(-.35, .35))))
        rnd.choice([d.ellipse, d.rectangle])([x-r, y-r, x+r, y+r], fill=c)
    if i % 2: im = im.filter(ImageFilter.GaussianBlur(w//18))
    return im
def doc():
    im = Image.new("RGB", (1280, 800), "white"); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1280, 60], fill="#3367d6")
    for y in range(110, 760, 28): d.rectangle([90, y, rnd.randint(500, 1150), y+9], fill="#444")
    return im
def png(im, fmt="PNG", **k): b = io.BytesIO(); im.save(b, fmt, **k); return b.getvalue()
def mid(i): return str(((1577836800000 + i*650_000_000 - 1420070400000) << 22) + i)
aid = 900000000000000000
for i in range(260):
    m = {"id": mid(i), "channel_id": "222222222222222222", "type": 0, "content": "", "attachments": [], "embeds": [],
         "author": {"id": "444444444444444444" if i % 5 else "555555555555555555"}}   # 444... owns the server
    def att(name, data, **k):
        global aid; aid += 1; files["/" + name] = data
        m["attachments"].append({"id": str(aid), "filename": name, "url": f"{B}/{name}", "proxy_url": "", **k})
    size = rnd.choice([(600, 600), (600, 600), (540, 800), (800, 520), (480, 854)])
    if i % 23 == 5: att(f"Screenshot_{i}.png", png(doc()))
    elif i % 37 == 7: att(f"image{i}.png", png(doc()))
    elif i % 17 == 3:
        a = [art(i, (320, 320)) for _ in range(3)]; att(f"{i}.gif", png(a[0], "GIF", save_all=True, append_images=a[1:], duration=200))
    elif i % 41 == 9:
        files.setdefault("/v.mp4", b""); n = f"/tmp/v{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"mandelbrot=s=480x270:start_x=-0.{i}", "-t", "1", "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", n.replace("mp4", "webm")], check=True)
        att(f"clip{i}.webm", open(n.replace("mp4", "webm"), "rb").read(), width=480, height=270)
    elif i % 7 == 1:
        files[f"/pin{i}.jpg"] = png(art(i, size), "JPEG"); u = f"https://www.pinterest.com/pin/{i}/"
        m["content"] = u; m["embeds"] = [{"type": "article", "url": u, "title": f"Soft grunge moodboard {i} <img src=x onerror=alert(1)>", "thumbnail": {"url": f"{B}/pin{i}.jpg", "width": size[0], "height": size[1]}}]
    elif i == 100: att("notes.txt", b"hello")
    elif i == 101: m["attachments"].append({"id": "123456789012345678", "filename": "gone.png", "url": f"{B}/gone.png"})
    elif i == 102: files["/same.png"] = files["/image0.png"]; att("same.png", files["/image0.png"])
    else:
        att(f"image{i}.png", png(art(i, size)))
        if i % 11 == 0: m["content"] = "matching pfps"
    msgs.append(m)
msgs.reverse()
limited = [0]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urlsplit(self.path); q = parse_qs(u.query); code = 200
        if u.path.startswith("/api"):
            tok = self.headers.get("Authorization")
            if tok != "Bot good": code, body = 401, {}
            elif u.path.endswith("@me"): body = {"id": "111111111111111111", "name": "Saver", "flags": 1 << 19}
            elif u.path.endswith("/messages"):
                limited[0] += 1
                if limited[0] == 2: code, body = 429, {"retry_after": .3}
                else:
                    b = int(q.get("before", ["9"*20])[0]); body = [m for m in msgs if int(m["id"]) < b][:100]
            elif "/guilds/" in u.path and u.path.endswith("/channels"): body = [{"id": "222222222222222222", "name": "inspo", "type": 0}]
            elif "/guilds/" in u.path: body = {"id": "333333333333333333", "owner_id": "444444444444444444"}
            else: body = {"id": "222222222222222222", "name": "inspo", "type": 0, "guild_id": "333333333333333333"}
            data = json.dumps(body).encode()
        else:
            data = files.get(u.path); code = 200 if data is not None else 404; data = data or b""
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
ThreadingHTTPServer(("127.0.0.1", P), H).serve_forever()
