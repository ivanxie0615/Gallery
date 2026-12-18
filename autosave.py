#!/usr/bin/env python3
"""
Saves the pictures, GIFs and videos you post in one Discord channel and puts them on the website.

Set up once:  python3 autosave.py --setup general      (a channel name in your server, or a channel link)
              This also schedules it to run every 15 minutes while this Mac is awake.
By hand:      python3 autosave.py                      (check for new posts now, publish if any)
              python3 autosave.py --publish            (publish the website again, e.g. after a review change)
Turn off:     python3 autosave.py --off

What gets published without review: your own uploads (pictures, GIFs, videos) and Pinterest pins.
What waits on the Review page instead: anything that looks like a screenshot, link previews from
other sites, and posts by other people (those are not saved at all).
Starts from the moment it is set up; older posts in the channel are left alone.
A log of what each run did (counts only) is in gallery-library/autosave.log.
"""
import argparse, fcntl, json, os, plistlib, re, shutil, subprocess, sys, time
from pathlib import Path

import gallery
import build_website

HERE = gallery.HERE
LIB = gallery.LIB
SITE_DIR = HERE / "website"
BLOB_BASE = "https://6a8y2lhvbknasq1h.public.blob.vercel-storage.com/media/"
LABEL = "com.gallery.autosave"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
LOG = LIB / "autosave.log"
TOOLS_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"   # ffmpeg and vercel, also when run by the scheduler
store = gallery.store


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    print(line)
    with open(LOG, "a") as f:
        f.write(line + "\n")
    lines = LOG.read_text().splitlines()
    if len(lines) > 2000:
        LOG.write_text("\n".join(lines[-1000:]) + "\n")


def token():
    t = store.meta("token")
    if not t:
        sys.exit("No bot token saved yet. Open the gallery (python3 gallery.py) and connect the bot first.")
    return t


# ---------------------------------------------------------------- setup
def find_channel(t, wanted):
    ids = re.findall(r"\d{15,21}", wanted)
    if ids:
        return ids[1] if len(ids) > 1 else ids[0]
    known = re.findall(r"\d{15,21}", store.meta("channel") or "")
    if not known:
        sys.exit("Give the channel's link instead (right-click it in Discord, Copy Link).")
    guild = gallery.discord(f"/channels/{known[-1] if len(known) == 1 else known[1]}", t).get("guild_id")
    name = wanted.lstrip("#").lower()
    for c in gallery.discord(f"/guilds/{guild}/channels", t):
        if c.get("name", "").lower() == name and c.get("type") in (0, 5):
            return c["id"]
    sys.exit(f"The bot can't find a text channel called #{name}. Check the name, or give the channel's link.")


def setup(wanted):
    t = token()
    channel = find_channel(t, wanted)
    info = gallery.discord(f"/channels/{channel}", t)
    guild = gallery.discord(f"/guilds/{info['guild_id']}", t)
    latest = gallery.discord(f"/channels/{channel}/messages?limit=1", t)
    store.meta("auto:channel", channel)
    store.meta("auto:author", guild["owner_id"])        # only the server owner's posts are saved
    store.meta("newest:" + channel, latest[0]["id"] if latest else 0)   # start from now
    if store.meta("auto:uploaded") is None:            # originals already in file storage at setup time
        store.meta("auto:uploaded", json.dumps(sorted(f.name for f in (SITE_DIR / "media").iterdir())))
    schedule()
    log(f"Set up: watching #{info.get('name')} for the server owner's posts, every 15 minutes.")


def schedule():
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(HERE / "autosave.py")],
        "WorkingDirectory": str(HERE),
        "StartInterval": 900,
        "RunAtLoad": True,
        "EnvironmentVariables": {"PATH": TOOLS_PATH},
        "StandardOutPath": str(LIB / "autosave.out"),
        "StandardErrorPath": str(LIB / "autosave.out"),
    }
    with open(PLIST, "wb") as f:
        plistlib.dump(plist, f)
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(PLIST)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=True)


def off():
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True)
    PLIST.unlink(missing_ok=True)
    log("Turned off. Nothing is checked or published automatically any more.")


# ---------------------------------------------------------------- check and publish
def check():
    channel, author = store.meta("auto:channel"), store.meta("auto:author")
    if not channel:
        sys.exit("Not set up yet. Run: python3 autosave.py --setup general")
    before = {i["id"] for i in store.all()}
    job = gallery.job
    job.clear()
    job.update(running=True, stop=False, messages=0, added=0, duplicate=0, unsupported=0, failed=0, problems=[])
    gallery.import_channel(token(), channel, only_author=author)
    if job.get("error"):
        log("Discord check failed: " + job["error"])
        return False
    published = held = 0
    for it in store.all():
        if it["id"] in before:
            continue
        ok = it.get("kind") in ("image", "gif", "video") and it.get("from") in ("upload", "pinterest") and not it.get("shot")
        if ok:
            store.patch(it["id"], status="keep")
            published += 1
        else:
            held += 1
    if published:
        store.meta("auto:dirty", 1)
    # A download that keeps failing (a deleted post, say) is retried for about an hour, then skipped,
    # so later runs don't keep re-reading the same messages.
    tries = int(store.meta("auto:failing") or 0) + 1 if job["failed"] else 0
    store.meta("auto:failing", tries)
    if tries >= 4 and job.get("newest"):
        store.meta("newest:" + channel, job["newest"])
        store.meta("auto:failing", 0)
        log(f"Gave up on {job['failed']} download(s) that kept failing.")
    if job["messages"] or job["failed"]:
        log(f"Checked {job['messages']} new messages: {published} to publish, {held} waiting for review, "
            f"{job['duplicate']} already saved, {job['failed']} could not be downloaded.")
    return True


def vercel(*args, **kw):
    exe = shutil.which("vercel", path=TOOLS_PATH + ":" + os.environ.get("PATH", ""))
    if not exe:
        raise RuntimeError("the vercel tool is not installed (npm install -g vercel)")
    return subprocess.run([exe, *args], cwd=SITE_DIR, capture_output=True, text=True, timeout=900, **kw)


def publish():
    build_website.run(LIB, SITE_DIR, BLOB_BASE)
    uploaded = set(json.loads(store.meta("auto:uploaded") or "[]"))
    env_file = SITE_DIR / ".env.local"
    blob_token = next((l.split("=", 1)[1].strip().strip('"') for l in env_file.read_text().splitlines()
                       if l.startswith("BLOB_READ_WRITE_TOKEN=")), None) if env_file.exists() else None
    new = sorted(f.name for f in (SITE_DIR / "media").iterdir() if f.name not in uploaded)
    if new and not blob_token:
        raise RuntimeError("the file storage key is missing from website/.env.local")
    for name in new:
        r = vercel("blob", "put", f"media/{name}", "--pathname", f"media/{name}", "--access", "public",
                   "--no-multipart", "--cache-control-max-age", "31536000", "--rw-token", blob_token)
        if r.returncode:
            raise RuntimeError(f"uploading an original failed (exit {r.returncode})")
        uploaded.add(name)
        store.meta("auto:uploaded", json.dumps(sorted(uploaded)))
    r = vercel("deploy", "--prod", "--yes")
    if r.returncode:
        raise RuntimeError(f"the Vercel deploy failed (exit {r.returncode})")
    store.meta("auto:dirty", 0)
    log(f"Published: {len(new)} new originals uploaded, website updated.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--setup", metavar="CHANNEL", help="channel name (e.g. general) or link to watch")
    ap.add_argument("--publish", action="store_true", help="rebuild and redeploy the website now")
    ap.add_argument("--no-publish", action="store_true", help="save new posts but don't touch the website")
    ap.add_argument("--off", action="store_true", help="stop the automatic runs")
    a = ap.parse_args()
    if a.off:
        return off()
    lock = open(LIB / "autosave.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return print("Another run is still going.")
    if a.setup:
        return setup(a.setup)
    if not a.publish and not check():
        sys.exit(1)
    if not a.no_publish and (a.publish or store.meta("auto:dirty") == "1"):
        try:
            publish()
        except Exception as e:
            log(f"Publishing failed, will try again next run: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
