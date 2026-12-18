#!/usr/bin/env python3
"""
Discord channel -> personal gallery website.

Setup (once):   python -m pip install pillow certifi
Run:            python gallery.py

It opens a page in your browser with four tabs: Import, Review, Gallery, Publish.
Everything is stored in a "gallery-library" folder next to this file.
Nothing leaves your computer unless you upload the "site" folder yourself.
"""
import colorsys, concurrent.futures as cf, hashlib, html, json, os, re, shutil, sqlite3, ssl
import sys, tempfile, threading, time, traceback, urllib.error, urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("One thing to install first. Run this, then try again:\n\n    python -m pip install pillow certifi\n")
try:
    import certifi
    TLS = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    TLS = ssl.create_default_context()

HERE = Path(__file__).resolve().parent
LIB = Path(os.environ.get("GALLERY_LIBRARY", HERE / "gallery-library"))
MEDIA, THUMBS, SITE = LIB / "media", LIB / "thumbs", HERE / "site"
if "GALLERY_LIBRARY" in os.environ:
    SITE = LIB / "site"
PORT = int(os.environ.get("GALLERY_PORT", "8765"))
API = os.environ.get("GALLERY_DISCORD_API", "https://discord.com/api/v10")
TESTING = "GALLERY_DISCORD_API" in os.environ   # lets the test suite use a fake http server
for d in (MEDIA, THUMBS):
    d.mkdir(parents=True, exist_ok=True)

BROWSER_UA = "Mozilla/5.0 (compatible; personal-gallery/1.0)"
MAX_BYTES = 600 * 1024 * 1024
IMAGE_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "BMP": ".bmp", "AVIF": ".avif"}
MIME = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
        ".avif": "image/avif", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}


# ---------------------------------------------------------------- storage
class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(LIB / "library.db", check_same_thread=False)
        with self.lock, self.db:
            self.db.execute("create table if not exists items(id text primary key, hash text, data text)")
            self.db.execute("create index if not exists by_hash on items(hash)")
            self.db.execute("create table if not exists seen(id text primary key)")
            self.db.execute("create table if not exists meta(k text primary key, v text)")

    def all(self):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute("select data from items")]

    def get(self, id):
        with self.lock:
            r = self.db.execute("select data from items where id=?", (id,)).fetchone()
        return json.loads(r[0]) if r else None

    def add(self, item, digest):
        """Returns False when the exact same file is already in the library."""
        with self.lock, self.db:
            self.db.execute("insert or ignore into seen values(?)", (item["id"],))
            if self.db.execute("select 1 from items where hash=? or id=?", (digest, item["id"])).fetchone():
                return False
            self.db.execute("insert into items values(?,?,?)", (item["id"], digest, json.dumps(item)))
            return True

    def patch(self, id, **kw):
        with self.lock, self.db:
            it = self.get(id)
            if it:
                it.update(kw)
                self.db.execute("update items set data=? where id=?", (json.dumps(it), id))
            return it

    def remove(self, id):
        with self.lock, self.db:
            self.db.execute("delete from items where id=?", (id,))

    def seen(self, id):
        with self.lock:
            return bool(self.db.execute("select 1 from seen where id=?", (id,)).fetchone())

    def mark(self, id):
        with self.lock, self.db:
            self.db.execute("insert or ignore into seen values(?)", (id,))

    def meta(self, k, v=None):
        with self.lock, self.db:
            if v is not None:
                self.db.execute("insert or replace into meta values(?,?)", (k, str(v)))
                return v
            r = self.db.execute("select v from meta where k=?", (k,)).fetchone()
            return r[0] if r else None


store = Store()


# ---------------------------------------------------------------- media
def palette(im):
    """Main colours as [hex, share], most eye-catching first."""
    rgba = im.convert("RGBA")
    rgba.thumbnail((64, 64))
    flat = Image.new("RGB", rgba.size, (255, 255, 255))
    flat.paste(rgba, mask=rgba.getchannel("A"))
    q = flat.quantize(6)
    pal, total = q.getpalette(), flat.width * flat.height
    out = []
    for count, i in q.getcolors():
        r, g, b = pal[i * 3:i * 3 + 3]
        _, light, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        vivid = sat * (1 - abs(2 * light - 1))
        out.append((count * (0.25 + vivid), f"#{r:02x}{g:02x}{b:02x}", round(count / total, 2)))
    return [[h, s] for _, h, s in sorted(out, reverse=True)]


def looks_like_screenshot(im, name):
    """A guess, only used to bring likely screenshots to the top of Review."""
    if re.search(r"screen[\s_-]?shot|screen[\s_-]?cap|snip|schermafbeelding|captura", name, re.I):
        return True
    small = im.convert("RGB").resize((96, 96))
    counts = {}
    for p in small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata():
        key = tuple(c >> 4 for c in p)
        counts[key] = counts.get(key, 0) + 1
    top, n = max(counts.items(), key=lambda kv: kv[1])
    # mostly one flat grey/white/near-black, like a document, website or chat window
    return n / 9216 > 0.5 and max(top) - min(top) <= 1 and len(counts) > 12


def make_thumb(im, id):
    im = ImageOps.exif_transpose(im)
    im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P", "PA") else "RGB")
    size = im.size
    im.thumbnail((520, 520))
    im.save(THUMBS / f"{id}.webp", "WEBP", quality=80)
    return im, size


def ingest(path, item):
    """Identify a downloaded file, store it, and add it. -> added | duplicate | unsupported"""
    with open(path, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") \
            else hashlib.sha256(f.read()).hexdigest()
        f.seek(0)
        head = f.read(16)
    id = item["id"]
    try:
        with Image.open(path) as im:
            ext = IMAGE_EXT.get(im.format)
            if not ext:
                raise ValueError
            item["kind"] = "gif" if getattr(im, "n_frames", 1) > 1 else "image"
            thumb, (item["w"], item["h"]) = make_thumb(im, id)
            item["colors"] = palette(thumb)
            item["shot"] = item["kind"] == "image" and looks_like_screenshot(thumb, item.get("name", ""))
            item["thumb"] = True
    except Exception:
        if head[4:8] == b"ftyp" and head[8:11] not in (b"hei", b"mif", b"avi"):
            ext = ".mov" if head[8:10] == b"qt" else ".mp4"
        elif head[:4] == b"\x1aE\xdf\xa3":
            ext = ".webm"
        else:
            (THUMBS / f"{id}.webp").unlink(missing_ok=True)
            store.mark(id)
            return "unsupported"
        if item.get("kind") != "gif":
            item["kind"] = "video"
        item["movie"] = True
    item["file"] = id + ext
    item["size"] = os.path.getsize(path)
    if not store.add(item, digest):
        if not store.get(id):
            (THUMBS / f"{id}.webp").unlink(missing_ok=True)
        return "duplicate"
    shutil.move(str(path), MEDIA / item["file"])
    return "added"


def fetch(url, headers=None):
    if not url.startswith("https://") and not (TESTING and url.startswith("http://")):
        raise ValueError("unsupported address")
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=60, context=TLS)


def download(urls):
    """Try each address in turn; returns a temp file path or raises."""
    err = None
    for url in dict.fromkeys(u for u in urls if u):
        tmp = None
        try:
            with fetch(url) as r, tempfile.NamedTemporaryFile(dir=LIB, prefix="tmp-", delete=False) as f:
                tmp, n = f.name, 0
                while chunk := r.read(1 << 18):
                    n += len(chunk)
                    if n > MAX_BYTES:
                        raise ValueError("file too large")
                    f.write(chunk)
            return tmp
        except Exception as e:
            err = e
            if tmp:
                Path(tmp).unlink(missing_ok=True)
    raise err or ValueError("no address")


# ---------------------------------------------------------------- discord
class Problem(Exception):
    """An error worth showing to the person as is."""


def discord(path, token):
    for _ in range(8):
        req = urllib.request.Request(API + path, headers={
            "Authorization": "Bot " + token, "User-Agent": "DiscordBot (https://localhost, 1.0)"})
        try:
            with urllib.request.urlopen(req, timeout=60, context=TLS) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                try:
                    wait = float(json.load(e).get("retry_after", 2))
                except Exception:
                    wait = 3
                time.sleep(min(wait, 60) + 0.2)
                continue
            raise Problem({
                401: "Discord didn't accept that bot token. Open your app's Bot page, choose Reset Token, and paste the new one.",
                403: "The bot can't see that channel. Invite it to the server, then allow it View Channel and Read Message History on the channel.",
                404: "Discord can't find that channel. Right-click the channel, choose Copy Link, and paste that.",
            }.get(e.code, f"Discord answered with error {e.code}.")) from None
        except urllib.error.URLError as e:
            raise Problem(f"Couldn't reach Discord: {e.reason}") from None
    raise Problem("Discord kept asking to slow down. Wait a few minutes and import again; it picks up where it left off.")


def check_bot(token):
    app = discord("/applications/@me", token)
    return {"name": app.get("name", "Your bot"),
            "intent": bool(app.get("flags", 0) & (1 << 18 | 1 << 19)),
            "invite": f"https://discord.com/oauth2/authorize?client_id={app['id']}&scope=bot&permissions=66560",
            "settings": f"https://discord.com/developers/applications/{app['id']}/bot"}


PIN = re.compile(r"https?://(?:[a-z]{2,3}\.)?(?:pinterest\.[a-z.]{2,6}/[^\s<>()]+|pin\.it/[^\s<>()]+)", re.I)


def is_pin(url):
    return bool(url and PIN.match(url))


def bigger_pin(url):
    """Pinterest previews are small; the same picture exists at larger sizes."""
    m = re.match(r"(https://i\.pinimg\.com/)[^/]+(/.+)", url or "")
    return [m[1] + "originals" + m[2], m[1] + "736x" + m[2], url] if m else [url]


def look_up_pin(url):
    """For pins Discord never made a preview of. -> (image address, title)"""
    try:
        with fetch(url) as r:
            page, real = r.read(3_000_000).decode("utf-8", "replace"), r.url
        for tag in re.findall(r"<meta[^>]+>", page):
            if "og:image" in tag and (m := re.search(r'content="([^"]+)"', tag)):
                t = re.search(r"<title[^>]*>([^<]+)", page)
                return html.unescape(m[1]), html.unescape(t[1]).strip() if t else ""
        with fetch("https://www.pinterest.com/oembed.json?url=" + urllib.parse.quote(real, safe="")) as r:
            d = json.load(r)
        return d.get("thumbnail_url"), d.get("title") or ""
    except Exception:
        return None, ""


def extract(msg, guild):
    """Every piece of media in one message -> list of (item, candidate addresses)"""
    out = []
    parts = [msg] + [s.get("message", {}) for s in msg.get("message_snapshots", [])]
    ts = int(((int(msg["id"]) >> 22) + 1420070400000))
    for pi, part in enumerate(parts):
        text = part.get("content") or ""
        base = {"ts": ts, "status": "new", "tags": [], "text": re.sub(r"https?://\S+|<a?:\w+:\d+>", "", text).strip()[:500],
                "msg": f"https://discord.com/channels/{guild or '@me'}/{msg['channel_id']}/{msg['id']}"}
        for a in part.get("attachments", []):
            it = {**base, "id": f"a{a['id']}", "name": a.get("filename", ""), "title": a.get("description") or "", "from": "upload"}
            if a.get("width"):
                it["w"], it["h"] = a["width"], a["height"]
            out.append((it, [a.get("url"), a.get("proxy_url")]))
        embeds, pin_urls = part.get("embeds", []), []
        for i, e in enumerate(embeds):
            url = e.get("url") or ""
            pin = is_pin(url)
            if pin:
                pin_urls.append(url)
            pic = e.get("image") or e.get("thumbnail") or {}
            vid = e.get("video") or {}
            it = {**base, "id": f"e{msg['id']}-{pi}-{i}", "name": "", "page": url,
                  "title": (e.get("title") or (e.get("description") or "")[:140] or "").strip(),
                  "from": "pinterest" if pin else "link"}
            picks = bigger_pin(pic.get("url")) + [pic.get("proxy_url")]
            if e.get("type") == "gifv":
                it["kind"], it["from"] = "gif", "upload"
                picks = [vid.get("url"), vid.get("proxy_url")] + picks
            elif e.get("type") == "video" and re.search(r"\.(mp4|webm|mov)(\?|$)", vid.get("url") or ""):
                picks = [vid.get("url"), vid.get("proxy_url")] + picks
                it["from"] = "upload"
            elif e.get("type") == "image":
                it["from"] = "upload"
                it["name"] = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
            for k in (vid, pic):
                if k.get("width") and k.get("height") and "w" not in it:
                    it["w"], it["h"] = k["width"], k["height"]
            if any(picks):
                out.append((it, picks))
        pins = list(dict.fromkeys(PIN.findall(text)))
        if len(pins) > len(pin_urls):
            known = {u.split("?")[0].rstrip("/") for u in pin_urls}
            for i, url in enumerate(pins):
                if url.split("?")[0].rstrip("/") not in known:
                    out.append(({**base, "id": f"p{msg['id']}-{pi}-{i}", "name": "", "title": "", "page": url,
                                 "from": "pinterest"}, None))
    return out


job = {"running": False}


def import_channel(token, channel, only_author=None):
    """only_author: a Discord user id; messages from anyone else are passed over."""
    try:
        info = discord(f"/channels/{channel}", token)
        if info.get("type") in (15, 16):
            raise Problem("That's a forum channel. Open one of its posts, copy that post's link, and import it instead.")
        guild = info.get("guild_id")
        job["channel"] = info.get("name") or "channel"
        stop = int(store.meta("newest:" + channel) or 0)
        newest, before, empties = 0, None, 0

        def one(pair):
            item, urls = pair
            if store.seen(item["id"]):
                return
            try:
                if urls is None:
                    pic, title = look_up_pin(item["page"])
                    item["title"] = title
                    if not pic:
                        item.update(kind="link", colors=[], w=1, h=1)
                        added = store.add(item, "link:" + item["page"])
                        job["added" if added else "duplicate"] += 1
                        return
                    urls = bigger_pin(pic)
                tmp = download(urls)
                try:
                    job[ingest(tmp, item)] += 1
                finally:
                    Path(tmp).unlink(missing_ok=True)
            except Exception as e:
                job["failed"] += 1
                if len(job["problems"]) < 50:
                    job["problems"].append({"msg": item["msg"], "why": str(e)[:120]})

        with cf.ThreadPoolExecutor(6) as pool:
            while not job["stop"]:
                page = discord(f"/channels/{channel}/messages?limit=100" + (f"&before={before}" if before else ""), token)
                fresh = [m for m in page if int(m["id"]) > stop]
                if fresh:
                    newest = max(newest, int(fresh[0]["id"]))
                    before = fresh[-1]["id"]
                for m in fresh:
                    if m.get("type", 0) in (0, 19) and not (m.get("content") or m.get("attachments") or m.get("embeds")
                                                            or m.get("sticker_items") or m.get("message_snapshots") or m.get("poll")):
                        empties += 1
                mine = [m for m in fresh if not only_author or (m.get("author") or {}).get("id") == only_author]
                list(pool.map(one, [x for m in mine for x in extract(m, guild)]))
                job["messages"] += len(fresh)
                if len(fresh) < 100:
                    break
        if job["messages"] and empties >= job["messages"] * 0.9:
            raise Problem("Discord sent the messages with their contents hidden. Turn on Message Content Intent on your app's Bot page, save, and import again.")
        if not job["messages"] and not stop and not job["stop"]:
            raise Problem("Discord returned no messages. Give the bot Read Message History on this channel, then import again.")
        job["newest"] = newest
        if not job["stop"] and not job["failed"] and newest:
            store.meta("newest:" + channel, newest)
    except Problem as e:
        job["error"] = str(e)
    except Exception as e:
        traceback.print_exc()
        job["error"] = f"The import stopped: {e}. Import again to continue from here."
    finally:
        job["running"] = False


# ---------------------------------------------------------------- publish
def build_site(title, captions, skip_big):
    marker = SITE / ".made-by-gallery"
    if SITE.exists():
        if not marker.exists():
            raise Problem(f"There's already a folder at {SITE} that this app didn't make. Rename or move it first.")
        shutil.rmtree(SITE)
    (SITE / "media").mkdir(parents=True)
    (SITE / "thumbs").mkdir()
    marker.touch()
    items, big, total, files = [], 0, 0, 4
    for it in store.all():
        if it["status"] != "keep":
            continue
        if skip_big and it.get("size", 0) > 25 * 1024 * 1024:
            big += 1
            continue
        pub = {k: it[k] for k in ("id", "ts", "kind", "w", "h", "colors", "tags", "from", "page", "file", "thumb", "movie") if k in it}
        pub["title"] = it.get("title", "") if it["from"] != "upload" or captions else ""
        if captions:
            pub["text"], pub["name"] = it.get("text", ""), it.get("name", "")
        if it.get("file"):
            shutil.copyfile(MEDIA / it["file"], SITE / "media" / it["file"])
            total += it.get("size", 0)
            files += 1
        if it.get("thumb"):
            shutil.copyfile(THUMBS / f"{it['id']}.webp", SITE / "thumbs" / f"{it['id']}.webp")
            files += 1
        items.append(pub)
    data = json.dumps({"title": title, "items": items}).replace("<", "\\u003c").replace("\u2028", "").replace("\u2029", "")
    (SITE / "data.js").write_text("window.SITE=" + data + ";", encoding="utf-8")
    page = PAGE.replace("<!--DATA-->", '<script src="data.js"></script>').replace("<title>Gallery</title>", f"<title>{html.escape(title)}</title>")
    (SITE / "index.html").write_text(page, encoding="utf-8")
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    return {"path": str(SITE), "count": len(items), "big": big, "bytes": total, "files": files}


# ---------------------------------------------------------------- local web app
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, body, code=200, kind="application/json"):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def ours(self):
        # only this computer's own page may talk to the app
        if self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return True
        self.close_connection = True
        self.reply({"error": "Not allowed"}, 403)
        return False

    def do_GET(self):
        if not self.ours():
            return
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if path == "/":
            return self.reply(PAGE, kind="text/html; charset=utf-8")
        if path == "/api/items":
            return self.reply({"items": store.all(), "channel": store.meta("channel") or "", "title": store.meta("title") or "",
                               "hasToken": bool(store.meta("token"))})
        if path == "/api/job":
            return self.reply({k: v for k, v in job.items() if k != "stop"})
        m = re.fullmatch(r"/(media|thumbs)/([\w-]+\.\w+)", path)
        f = LIB / m[1] / m[2] if m else None
        if not f or not f.is_file():
            return self.reply({"error": "Not found"}, 404)
        size, start, end = f.stat().st_size, 0, None
        r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if r and (r[1] or r[2]):
            start = int(r[1]) if r[1] else max(0, size - int(r[2]))
            end = min(int(r[2]), size - 1) if r[1] and r[2] else size - 1
            if start > end:
                return self.reply({"error": "Bad range"}, 416)
        self.send_response(206 if end is not None else 200)
        if end is not None:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        left = (end if end is not None else size - 1) - start + 1
        self.send_header("Content-Type", MIME.get(f.suffix, "application/octet-stream"))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(left))
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                while left > 0 and (chunk := fh.read(min(left, 1 << 18))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_POST(self):
        if not self.ours():
            return
        if self.headers.get("X-Gallery") != "1":
            self.close_connection = True
            return self.reply({"error": "Not allowed"}, 403)
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        n = int(self.headers.get("Content-Length") or 0)
        try:
            if u.path in ("/api/upload", "/api/poster"):
                tmp = tempfile.NamedTemporaryFile(dir=LIB, prefix="tmp-", delete=False)
                try:
                    with tmp:
                        while n > 0 and (chunk := self.rfile.read(min(n, 1 << 18))):
                            tmp.write(chunk)
                            n -= len(chunk)
                    if u.path == "/api/poster":
                        it = store.get(q["id"])
                        if not it or not it.get("movie"):
                            raise Problem("No such video")
                        with Image.open(tmp.name) as im:
                            thumb, _ = make_thumb(im, it["id"])
                        return self.reply(store.patch(it["id"], thumb=True, colors=palette(thumb), w=int(q["w"]), h=int(q["h"])))
                    item = {"id": "u" + os.urandom(8).hex(), "ts": int(q.get("ts") or time.time() * 1000), "status": "new",
                            "tags": [], "text": "", "title": "", "name": q.get("name", "")[:200], "from": "upload"}
                    return self.reply({"result": ingest(tmp.name, item)})
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
            body = json.loads(self.rfile.read(n) or b"{}")
            return self.reply(self.act(u.path, body))
        except Problem as e:
            self.reply({"error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:
            traceback.print_exc()
            self.reply({"error": f"Something went wrong: {e}"}, 500)

    def act(self, path, b):
        if path == "/api/update":          # {changes: {id: {status|tags}}}
            for id, ch in b["changes"].items():
                ok = {}
                if ch.get("status") in ("new", "keep", "out"):
                    ok["status"] = ch["status"]
                if isinstance(ch.get("tags"), list):
                    ok["tags"] = list(dict.fromkeys(str(t).strip().lower()[:40] for t in ch["tags"] if str(t).strip()))
                store.patch(id, **ok)
            return {"ok": True}
        if path in ("/api/check", "/api/import"):
            token = re.sub(r"^Bot\s+", "", (b.get("token") or "").strip()) or store.meta("token")
            if not token:
                raise Problem("Paste your bot token first.")
            if path == "/api/check":
                info = check_bot(token)
                store.meta("token", token)
                return info
            ids = re.findall(r"\d{15,21}", b.get("channel") or "")
            if not ids:
                raise Problem("That doesn't look like a channel link. Right-click the channel in Discord and choose Copy Link.")
            # server/channel -> channel; server/channel/message -> channel
            channel = ids[1] if len(ids) > 1 else ids[0]
            if job["running"]:
                raise Problem("An import is already running.")
            store.meta("channel", b["channel"].strip())
            job.clear()
            job.update(running=True, stop=False, messages=0, added=0, duplicate=0, unsupported=0, failed=0, problems=[])
            threading.Thread(target=import_channel, args=(token, channel), daemon=True).start()
            return {"ok": True}
        if path == "/api/stop":
            job["stop"] = True
            return {"ok": True}
        if path == "/api/forget-token":
            store.meta("token", "")
            return {"ok": True}
        if path == "/api/delete-out":
            gone = [i for i in store.all() if i["status"] == "out"]
            for i in gone:
                if i.get("file"):
                    (MEDIA / i["file"]).unlink(missing_ok=True)
                (THUMBS / f"{i['id']}.webp").unlink(missing_ok=True)
                store.remove(i["id"])
            return {"deleted": len(gone)}
        if path == "/api/publish":
            title = (b.get("title") or "").strip()[:80] or "Gallery"
            store.meta("title", title)
            return build_site(title, bool(b.get("captions")), bool(b.get("skipBig", True)))
        raise Problem("Unknown action")


PAGE = (HERE / "app.html").read_text(encoding="utf-8")


def main():
    for t in LIB.glob("tmp-*"):
        t.unlink(missing_ok=True)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is busy. The gallery may already be open at http://127.0.0.1:{PORT}")
    url = f"http://127.0.0.1:{PORT}"
    print(f"\nYour gallery is open at {url}\nKeep this window open while you use it. Press Ctrl+C to quit.\n")
    if not TESTING:
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Closed.")


if __name__ == "__main__":
    main()
