#!/usr/bin/env python3
"""
Prepares the public website in the "website" folder from the pictures you marked Keep.

Run:   python3 build_website.py
Then:  python3 -m http.server 8790 --bind 127.0.0.1 --directory website
       and open http://127.0.0.1:8790

Only items with status "keep" are used. Message text, file names, Discord links and
Pinterest links are left out, and each item gets a new id that reveals nothing.
It writes website/data.js, website/grid/ (smaller pictures for the pages) and
website/media/ (full-size originals). None of those go in git. Pictures made by an earlier
build are reused, so a rebuild after adding a few pictures takes seconds.
"""
import argparse, colorsys, hashlib, json, shutil, sqlite3, subprocess, sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Install Pillow first:  python3 -m pip install pillow")

HERE = Path(__file__).resolve().parent
GRID_SIZE, GRID_QUALITY = 900, 74

# Each color family gets a light, middle and dark name. Hue ranges are in degrees.
HUES = [  # (until hue, family word, light, middle, dark)
    (15, "red", "Blush", "Crimson", "Oxblood"),
    (40, "orange", "Peach", "Rust", "Umber"),
    (65, "yellow", "Butter", "Amber", "Bronze"),
    (160, "green", "Mint", "Fern", "Forest"),
    (200, "teal", "Seafoam", "Teal", "Deep Sea"),
    (250, "blue", "Sky", "Cobalt", "Midnight"),
    (290, "purple", "Lilac", "Violet", "Plum"),
    (345, "pink", "Rose", "Magenta", "Wine"),
    (360, "red", "Blush", "Crimson", "Oxblood"),
]
NEUTRALS = [("Bone", "white"), ("Sand", "beige"), ("Ash", "grey"), ("Ink", "black")]


def hls(hexcode):
    r, g, b = (int(hexcode[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, l, s


def family(hexcode):
    """-> (group key, group name, plain color words)"""
    h, l, s = hls(hexcode)
    if s < 0.16 or l < 0.09 or l > 0.94:
        if l < 0.3:
            i = 3
        elif l < 0.62:
            i = 2
        else:
            i = 1 if (15 <= h <= 65 and s > 0.06) else 0
        name, word = NEUTRALS[i]
        return 100 + i, name, [word, name.lower()]
    for n, (until, word, *names) in enumerate(HUES):
        if h < until:
            band = 0 if l > 0.66 else 1 if l > 0.36 else 2
            n = 0 if n == len(HUES) - 1 else n
            words = [word, names[band].lower()]
            if word in ("orange", "yellow") and l <= 0.45:
                words.append("brown")
            return n * 3 + band, names[band], words


def run(lib, out, media_base):
    db = sqlite3.connect(f"file:{lib / 'library.db'}?mode=ro", uri=True)
    kept = [i for i in (json.loads(r[0]) for r in db.execute("select data from items"))
            if i.get("status") == "keep" and i.get("kind") in ("image", "gif", "video") and i.get("file")]
    db.close()

    # Only pictures that are new since the last build are made; files of items no longer kept are removed.
    grid, media = out / "grid", out / "media"
    for d in (grid, media):
        d.mkdir(parents=True, exist_ok=True)
    wanted = set()

    items, groups, grid_bytes, media_bytes = [], {}, 0, 0
    for it in sorted(kept, key=lambda i: i["ts"]):
        hid = hashlib.sha256(("gallery:" + it["id"]).encode()).hexdigest()[:12]
        src = lib / "media" / it["file"]
        ext = src.suffix.lower()

        # smaller picture used on the pages
        g = grid / f"{hid}.webp"
        wanted.add(g.name)
        poster = lib / "thumbs" / f"{it['id']}.webp"
        movie = bool(it.get("movie"))  # videos, and GIFs that are saved as video files
        if g.exists():
            pass  # made in an earlier build
        elif movie and poster.exists():
            shutil.copyfile(poster, g.with_suffix(".part"))
            g.with_suffix(".part").rename(g)
        elif movie:  # no still made yet: take one from the video
            frame = grid / f"{hid}.png"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.3", "-i", str(src), "-frames:v", "1",
                            "-vf", f"scale='min({GRID_SIZE},iw)':-2", str(frame)], check=True)
            with Image.open(frame) as im:
                im.save(g.with_suffix(".part"), "WEBP", quality=GRID_QUALITY)
            frame.unlink()
            g.with_suffix(".part").rename(g)
        else:
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P", "PA") else "RGB")
                im.thumbnail((GRID_SIZE, GRID_SIZE))
                im.save(g.with_suffix(".part"), "WEBP", quality=GRID_QUALITY)
            g.with_suffix(".part").rename(g)
        grid_bytes += g.stat().st_size
        with Image.open(g) as im:
            gw, gh = im.size

        # GIFs and videos also get a small silent looping clip, so they play on the pages
        loop = it["kind"] in ("gif", "video")
        if loop:
            clip = grid / f"{hid}.mp4"
            wanted.add(clip.name)
            if not clip.exists():
                part = clip.with_suffix(".part.mp4")   # renamed once complete, so a cut-off run never leaves half a clip
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", "30", "-an",
                                "-vf", f"scale='trunc(min({GRID_SIZE},iw)/2)*2':-2,fps=30", "-c:v", "libx264",
                                "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(part)],
                               check=True)
                part.rename(clip)
            grid_bytes += clip.stat().st_size

        # full-size original; .mov becomes .mp4 so every browser can play it
        if ext == ".mov":
            ext = ".mp4"
        dest = media / f"{hid}{ext}"
        wanted.add(dest.name)
        if not dest.exists():
            part = dest.with_suffix(".part" + ext)
            if it["file"].lower().endswith(".mov"):
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-c:v", "libx264",
                                "-pix_fmt", "yuv420p", "-crf", "23", "-movflags", "+faststart", "-c:a", "aac", str(part)],
                               check=True)
            else:
                shutil.copyfile(src, part)
            part.rename(dest)
        media_bytes += dest.stat().st_size

        colors = [c[0] for c in it.get("colors", [])[:5]] or ["#777777"]
        key, name, _ = family(colors[0])
        groups.setdefault(key, {"key": key, "name": name, "color": colors[0], "n": 0})["n"] += 1
        h, l, s = hls(colors[0])
        items.append({"id": hid, "ts": it["ts"], "kind": it["kind"], "movie": movie, "loop": loop, "ext": ext,
                      "a": round(gw / gh, 4), "c": colors[0], "g": key, "hue": round(h), "sat": round(s, 2), "lit": round(l, 2)})

    # A color with fewer than a page of pictures joins the biggest group of its family
    # (for example a few "Blush" pictures join "Crimson"), so pages aren't half empty.
    merged = {}
    for g in groups.values():
        fam = g["key"] // 3 if g["key"] < 100 else 100
        if g["n"] < 5:
            big = max((x for x in groups.values() if (x["key"] // 3 if x["key"] < 100 else 100) == fam),
                      key=lambda x: x["n"])
            merged[g["key"]] = big["key"]
    for it in items:
        it["g"] = merged.get(it["g"], it["g"])
    for old, new in merged.items():
        if old != new:
            groups[new]["n"] += groups.pop(old)["n"]
    order = sorted(groups.values(), key=lambda g: g["key"])
    for d in (grid, media):
        for f in d.iterdir():
            if f.name not in wanted:
                f.unlink()
    data = {"media": media_base.rstrip("/") + "/", "groups": order, "items": items}
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    (out / "data.js").write_text("window.GALLERY=" + text + ";\n", encoding="utf-8")
    mb = lambda b: f"{b / 2**20:.0f} MB"
    print(f"Built {len(items)} kept items in {len(order)} color groups.")
    print(f"Page pictures: {mb(grid_bytes)}, full-size originals: {mb(media_bytes)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--library", default=str(HERE / "gallery-library"), help="the gallery-library folder")
    ap.add_argument("--out", default=str(HERE / "website"), help="the website folder")
    ap.add_argument("--media-base", default="media/",
                    help="where full-size originals are served from (a web address once they are uploaded)")
    a = ap.parse_args()
    run(Path(a.library), Path(a.out), a.media_base)
