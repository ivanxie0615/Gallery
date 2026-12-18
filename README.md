# Gallery

Turns a Discord channel of saved images, GIFs, videos and Pinterest links into a gallery website.

**Live site: [gallery-inspo.vercel.app](https://gallery-inspo.vercel.app)**

[![The gallery: a screen of warm-toned pictures of cats, dogs and plush toys on a brown background, with the lines to move between screens on the right](docs/screenshot-warm.jpg)](https://gallery-inspo.vercel.app)

Pictures are sorted by colour, one screen at a time. Scroll, use the arrow keys, swipe, or click a line on the right to move between screens; click a picture to open it full size and download the original. Each visit opens on a random screen.

## Run it yourself

    python -m pip install -r requirements.txt
    python gallery.py

On a Mac, use `python3`. A page opens in the browser: import the channel, review what to keep, then browse it.

## Save new posts automatically

    python3 autosave.py --setup general

Watches one channel (here #general) every 15 minutes while the Mac is awake. Your new pictures, GIFs, videos and Pinterest pins are saved and published to the website; anything that looks like a screenshot, and link previews, wait on the Review page instead. Posts by other people are left alone. `python3 autosave.py --publish` republishes after you change something in Review, and `python3 autosave.py --off` stops it.

`gallery-library/` is private and stays on this computer. Never commit it.
