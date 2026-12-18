# Gallery: project notes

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
- Code is in the public repo github.com/ivanxie0615/Gallery (branch `main`; made public 2026-12-18). Commits use GitHub's noreply address (set in this repo's local git config); history was rewritten once to remove the owner's personal email, so never commit with it. Folder renamed from inspo-gallery to Gallery; nothing depended on the old name.
- Done: real channel imported and reviewed (numbers under Hosting the media).
- Website design (second round, owner's feedback applied): image-only tiles in a dark window that takes the same share of any screen (about 70%), a stack of white lines near the right edge, one per screen (page), as the only navigation: click a line, scroll (one scroll = one screen), arrow keys, or swipe. Screens run through the colors in order; each visit opens on a random screen and shuffles the pictures within each color. Site name Gallery; logo (C with a star) in the tab and fixed top-left, from `website/logo.png`, `favicon.png`, `apple-touch-icon.png`. No top bar, search, sort or text. Tiles are laid out per page from each picture's shape (columns on wide screens, rows on phones) so pictures show almost whole. Clicking a picture pops it out over a dark shade with a download button for the original. Cursor glow on the background; the hovered picture glows and grows by at most 2.5px a side so it never covers a neighbor. The background takes the page's average color. GIFs and videos play in their boxes from small silent clips (`grid/<id>.mp4`, about 15 MB). On opening, the lines and window fade in, then the first screen arrives with the same animation as switching screens. Source in `website/`; `build_website.py` writes the gitignored `website/data.js`, `website/grid/` (900px pictures plus clips, about 43 MB) and `website/media/`. Preview: `python3 -m http.server 8790 --bind 127.0.0.1 --directory website`.
- Live (public to anyone with the address, owner confirmed 2026-12-17; noindex): https://gallery-inspo.vercel.app (gallery.vercel.app belongs to someone else; the first address gallery-mu-five-81.vercel.app also still works). Vercel project `gallery`, linked from `website/` (deploy from there with `vercel deploy --prod`; `.vercelignore` leaves out `media/` and `.env*`; `vercel.json` sets noindex and a 1-year cache on `grid/`).
- Originals live in the public Vercel Blob store `gallery-media`: https://6a8y2lhvbknasq1h.public.blob.vercel-storage.com/media/<id><ext> (743 files). Its read-write key is in `website/.env.local` (gitignored, never print it); `vercel blob` commands need `--rw-token` from there.

## Next steps
1. Done: real import and review. 120 downloads failed, all previews of deleted pages; no code change needed.
2. Done: GitHub repo (now public). Before every commit, check `git status`: nothing from `gallery-library/` may be staged.
3. Done: measured; hosting direction chosen (see below).
4. Website design: first version built in `website/`; owner still to give feedback. Rebuild after every review change with `python3 build_website.py`.
5. Done: deployed on Vercel. To update after a review change: `python3 build_website.py --media-base https://6a8y2lhvbknasq1h.public.blob.vercel-storage.com/media/`, upload any new kept originals to Blob (`vercel blob put <file> --pathname media/<id><ext> --access public --no-multipart`; each upload is one of the 2,000 monthly advanced operations), then `vercel deploy --prod` from `website/`. The build without `--media-base` points at local `media/`, which is not deployed.

## Rules
- Never commit, upload or print anything from `gallery-library/`. `library.db` contains the Discord bot token, and the folder holds rejected and unreviewed files.
- Only items with `status == "keep"` may be uploaded or published. Exception the owner chose on 2026-12-18: `autosave.py` marks the server owner's own new uploads and Pinterest pins in the watched channel (#general) as keep and publishes them without review; likely screenshots and link previews still wait for review, and other people's posts are not saved. Also leave out message text, file names and Discord links unless the owner agrees.
- A published site can be seen by anyone with the address unless access is restricted. Confirm with the owner before the first public deploy.

## Automatic saving (`autosave.py`)
- Set up 2026-12-18 on #general: a LaunchAgent (`~/Library/LaunchAgents/com.gallery.autosave.plist`) runs `python3 autosave.py` every 15 minutes while the Mac is awake. It imports new posts by the server owner (via `import_channel(..., only_author=)`), marks them keep (see Rules), then rebuilds the site, uploads new originals to Blob and runs `vercel deploy --prod`.
- Started from the newest message at setup; older #general posts were not imported.
- State lives in library meta (`auto:channel`, `auto:author`, `auto:dirty`, `auto:uploaded` = originals already in Blob, `auto:failing`). Log with counts only: `gallery-library/autosave.log`.
- `python3 autosave.py --publish` republishes (use after review changes); `--off` removes the schedule. `build_website.py` is incremental: it reuses existing grid pictures, clips and originals and deletes ones no longer kept.
- The rest of the pipeline is unchanged: the review app still works, and its Keep/Out changes reach the site on the next publish.

## Hosting the media
Checked December 2026; recheck before relying on these.
- GitHub blocks files over 100 MiB and recommends repos under 1 GB, so media does not go in git.
- Vercel Hobby: 100 MB of source files per CLI deploy; Vercel Blob includes 1 GB of storage a month. Over the Blob limits, access stops rather than being billed.
- Likely plan: code in GitHub, website on Vercel, kept media and thumbnails in Vercel Blob. If the media is over about 1 GB, compare shrinking it, paying, or another storage service such as Cloudflare R2.
- Measured 2026-12-17 after the real import and review: 6,288 imported, 743 kept (702 images, 34 GIFs, 7 videos). Kept originals 722 MB, thumbnails 17 MB, no file over 10 MB.
- Vercel Blob Hobby (rechecked 2026-12-17): 1 GB storage, 10 GB data transfer, 10,000 simple and 2,000 advanced operations a month; over a limit, Blob access stops, usually for up to 30 days.
- Built that way: the grid pictures and clips (about 45 MB) ship inside the Vercel deploy; only the originals are in Blob, loaded when a picture is opened. Fallback if Blob limits are hit: Cloudflare R2.
- 2 kept videos are .mov, which some browsers won't play; consider converting to .mp4 when building the site.

## How the data works
- `gallery-library/library.db` is SQLite. Table `items` holds one JSON blob per item: `id, ts (ms), status (new|keep|out), kind (image|gif|video|link), from (upload|pinterest|link), file, thumb, movie, w, h, colors [[hex, share]], tags, title, text, name, page, msg, shot, size`.
- Originals are in `gallery-library/media/<file>`, thumbnails in `gallery-library/thumbs/<id>.webp`.
- `build_site()` in `gallery.py` is the reference for which fields are safe to publish. It writes `site/data.js`, `site/media/`, `site/thumbs/`.
- Discord attachment links expire, so files are always downloaded, never hotlinked.
- The server listens only on 127.0.0.1 and checks the Host header and an X-Gallery header. Keep those checks.

## Test
`python tests/test_gallery.py` (requirements are at the top of the file).
