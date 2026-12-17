# Inspo gallery: project notes

## What the owner wants
- Years of design and profile-picture inspiration is buried in a Discord channel: images, GIFs, videos, Pinterest links.
- A website that shows all of it visually, with search and sorting.
- A review step before anything reaches the website. The channel also holds school screenshots that must not be included.
- Code on GitHub, website hosted on Vercel.
- The owner may be new to coding tools. Explain steps in plain language.

## Where things stand
- Done: `gallery.py` (Python server, standard library plus Pillow) and `app.html` (its whole interface). It imports, reviews, tags, browses, and exports a static site.
- The owner is happy with the import and review part. Keep it working.
- Tested only against a fake Discord (`tests/`). Not yet confirmed on real Discord or Pinterest.
- Code is in the private repo github.com/ivanxie0615/Gallery (branch `main`). Folder renamed from inspo-gallery to Gallery; nothing depended on the old name.
- Not started: Vercel hosting, the new website design.

## Next steps
1. Help the owner import the real channel and review it. Fix whatever real data breaks.
2. Done: private GitHub repo. Before every commit, check `git status`: nothing from `gallery-library/` may be staged.
3. Measure the kept media, then choose where to host it (see below).
4. Design the public website. The owner wants a DIFFERENT look from `app.html` and will bring inspiration. Ask for it before designing. Build it separately so the review tool is unaffected.
5. Deploy on Vercel.

## Rules
- Never commit, upload or print anything from `gallery-library/`. `library.db` contains the Discord bot token, and the folder holds rejected and unreviewed files.
- Only items with `status == "keep"` may be uploaded or published. Also leave out message text, file names and Discord links unless the owner agrees.
- A published site can be seen by anyone with the address unless access is restricted. Confirm with the owner before the first public deploy.

## Hosting the media
Checked December 2026; recheck before relying on these.
- GitHub blocks files over 100 MiB and recommends repos under 1 GB, so media does not go in git.
- Vercel Hobby: 100 MB of source files per CLI deploy; Vercel Blob includes 1 GB of storage a month. Over the Blob limits, access stops rather than being billed.
- Likely plan: code in GitHub, website on Vercel, kept media and thumbnails in Vercel Blob. If the media is over about 1 GB, compare shrinking it, paying, or another storage service such as Cloudflare R2.

## How the data works
- `gallery-library/library.db` is SQLite. Table `items` holds one JSON blob per item: `id, ts (ms), status (new|keep|out), kind (image|gif|video|link), from (upload|pinterest|link), file, thumb, movie, w, h, colors [[hex, share]], tags, title, text, name, page, msg, shot, size`.
- Originals are in `gallery-library/media/<file>`, thumbnails in `gallery-library/thumbs/<id>.webp`.
- `build_site()` in `gallery.py` is the reference for which fields are safe to publish. It writes `site/data.js`, `site/media/`, `site/thumbs/`.
- Discord attachment links expire, so files are always downloaded, never hotlinked.
- The server listens only on 127.0.0.1 and checks the Host header and an X-Gallery header. Keep those checks.

## Test
`python tests/test_gallery.py` (requirements are at the top of the file).
