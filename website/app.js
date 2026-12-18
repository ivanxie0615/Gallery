"use strict";
// The public gallery. Pages of pictures grouped by color, laid out so each picture shows (almost) whole.
const DATA = window.GALLERY || { media: "media/", groups: [], items: [] };
const GAP = 7;
const $ = s => document.querySelector(s);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const fine = matchMedia("(hover: hover) and (pointer: fine)");
const wait = ms => new Promise(r => setTimeout(r, ms));
const DAY = new Intl.DateTimeFormat("en", { day: "numeric", month: "long", year: "numeric" });
const thumb = it => `grid/${it.id}.webp`;
const original = it => DATA.media + it.id + it.ext;
const clip = it => `grid/${it.id}.mp4`;
const say = it => `${it.kind === "image" ? "Picture" : it.kind === "gif" ? "GIF" : "Video"} saved ${DAY.format(it.ts)}`;

const ui = {
  win: $(".window"), lines: $(".lines"), pct: $(".loader-pct"), prev: $(".prev"), next: $(".next"),
  backdrop: $(".backdrop"), glow: $(".glowfield"), box: $(".lightbox"), shade: $(".shade"),
  fig: $(".lb-fig"), media: $(".lb-media"), dl: $(".lb-dl"),
};
const state = { size: null, pages: [], starts: [], page: 0, busy: false, queued: null, open: null, ready: false };

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k in e && k !== "style" ? (e[k] = v) : e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null));
  return e;
}

// ------------------------------------------------------------ sizes
// The window takes the same share of every screen, leaving wide margins like the video.
function measure() {
  const vw = innerWidth, vh = innerHeight, phone = vw < 700 && vh > vw;
  const sideX = phone ? Math.max(40, vw * .11) : vw * .15;
  const W = Math.round(vw - 2 * sideX);
  const H = Math.round(phone ? vh * .72 : vh * .68);
  return { vw, vh, W, H, phone, cols: W >= H };
}
function applySize() {
  const s = state.size = measure();
  Object.assign(ui.win.style, { width: s.W + "px", height: s.H + "px" });
  $(".pager").style.width = s.W + "px";
}

// ------------------------------------------------------------ layout
// Pictures are stacked into strips (columns on wide screens, rows on phones). A strip of n pictures
// is as thick as their shapes allow, so they show whole; strips are added until the window is full,
// choosing counts that make the last strip land on the edge. Any small mismatch is trimmed evenly.
function paginate() {
  const s = state.size, cols = s.cols;
  const L = (cols ? s.H : s.W) - 2 * GAP;          // length of a strip
  const T = (cols ? s.W : s.H) - 2 * GAP;          // room for all strips side by side
  const k = Math.max(2, Math.min(6, Math.round(T / L * (cols ? 2.5 : 1.9))));
  const most = cols ? 4 : 3;   // pictures per strip
  const ideal = (T - (k - 1) * GAP) / k;
  const b = it => cols ? 1 / it.a : it.a;
  const thick = list => (L - (list.length - 1) * GAP) / list.reduce((n, it) => n + b(it), 0);
  const ratio = strips => (T - (strips.length - 1) * GAP) / strips.reduce((n, x) => n + x.t, 0);
  const pages = [], starts = [];

  // Tries the ways the next pictures could be split into strips and keeps the one that fills the
  // window most exactly (least trimming), with strips close to the ideal thickness.
  function bestPage(list, i) {
    let best = null;
    const seq = [];
    const visit = (j, used, sumT) => {
      if (seq.length && (used >= T * .7 || j >= list.length)) {
        const r = (T - (seq.length - 1) * GAP) / sumT;
        const shape = seq.reduce((n, x) => n + Math.abs(Math.log(x.t / ideal)), 0) / seq.length;
        const left = list.length - j;
        const score = 4 * Math.abs(Math.log(Math.min(r, 1.12) === r ? r : r * 1.5)) + shape + (left > 0 && left < 3 ? .6 : 0);
        if (!best || score < best.score) best = { score, strips: [...seq] };
      }
      if (j >= list.length || used >= T * 1.15 || seq.length >= 7) return;
      for (let n = 1; n <= most && j + n <= list.length; n++) {
        const items = list.slice(j, j + n), t = thick(items);
        seq.push({ items, n, t });
        visit(j + n, used + t + (seq.length > 1 ? GAP : 0), sumT + t);
        seq.pop();
      }
    };
    visit(i, 0, 0);
    return best.strips;
  }

  const byGroup = new Map();
  for (const it of DATA.items) (byGroup.get(it.g) || byGroup.set(it.g, []).get(it.g)).push(it);
  for (const g of DATA.groups) {
    const list = (byGroup.get(g.key) || []).sort((x, y) => x.lit - y.lit || x.hue - y.hue);
    if (!list.length) continue;
    starts.push(pages.length);
    let i = 0;
    while (i < list.length) {
      const strips = bestPage(list, i);
      i += strips.reduce((n, x) => n + x.n, 0);
      pages.push(place(strips, g, { cols, L, T, b, ratio }));
    }
  }
  state.pages = pages; state.starts = starts;
}

function place(strips, group, { cols, L, T, b, ratio }) {
  let r = ratio(strips), offset = 0;
  if (r > 1.12) {   // too few pictures to fill the window (end of a color): keep their shapes and center them
    r = 1;
    offset = (T - strips.reduce((n, x) => n + x.t, 0) - (strips.length - 1) * GAP) / 2;
  }
  const tiles = [];
  let across = GAP + offset;
  strips.forEach((strip, si) => {
    const t = strip.t * r;
    let along = GAP;
    for (const it of strip.items) {
      const len = strip.t * b(it);
      const [x, y, w, h] = cols ? [across, along, t, len] : [along, across, len, t];
      const shown = w / h, crop = 1 - Math.min(shown / it.a, it.a / shown);
      tiles.push({ it, x, y, w, h, order: si, fit: crop > .2 ? "contain" : "cover" });
      along += len + GAP;
    }
    across += t + GAP;
  });
  return { group, tiles, items: tiles.map(t => t.it) };
}

// ------------------------------------------------------------ pictures
// Decoded pictures are kept for nearby pages so a page change never waits on decoding.
const pool = new Map();
function picture(it) {
  let p = pool.get(it.id);
  if (p) pool.delete(it.id);
  else {
    const img = new Image();
    img.alt = ""; img.draggable = false; img.decoding = "async"; img.src = thumb(it);
    p = img.decode().then(() => img, () => img);
  }
  pool.set(it.id, p);
  while (pool.size > 140) pool.delete(pool.keys().next().value);
  return p;
}
const warmPage = page => page && Promise.all(page.items.map(picture));
function warmAround(i) {
  const g = groupIndex(i);
  [i + 1, i - 1, state.starts[g + 1], state.starts[g - 1]].forEach(j => warmPage(state.pages[j]));
}
// downloads (without decoding) every picture into the browser cache, nearest pages first
function fetchAll(from) {
  const order = state.pages.map((p, i) => [Math.abs(i - from), p]).sort((a, b) => a[0] - b[0]).flatMap(([, p]) => p.items);
  let next = 0;
  const worker = () => {
    if (next >= order.length) return;
    const img = new Image(), it = order[next++];
    img.onload = img.onerror = () => setTimeout(worker, 0);
    img.src = thumb(it);
  };
  for (let n = 0; n < 4; n++) worker();
}

// ------------------------------------------------------------ drawing a page
function buildTiles(page, imgs) {
  return page.tiles.map((t, i) => {
    const fit = t.fit === "contain" ? "contain" : "";
    let media = imgs[i];
    media.className = fit;
    if (t.it.loop) {   // GIFs and videos play silently in their box, with the still shown until they start
      media = el("video", { className: fit, src: clip(t.it), poster: thumb(t.it), muted: true, loop: true,
        autoplay: !calm.matches, playsInline: true, preload: "auto", disablePictureInPicture: true });
      media.setAttribute("aria-hidden", "true");
    }
    const tile = el("button", { className: "tile", type: "button", "aria-label": say(t.it) }, el("span", { className: "in" }, media));
    // on hover a tile may grow by at most 2.5px on each side, less than the gap, so it never covers a neighbor
    const grow = 1 + 5 / Math.max(t.w, t.h);
    tile.style.cssText = `left:${t.x}px;top:${t.y}px;width:${t.w}px;height:${t.h}px;--c:${t.it.c};--grow:${grow.toFixed(4)}`;
    tile.onclick = () => openBox(tile, t.it);
    tile.order = t.order;
    return tile;
  });
}
function groupIndex(i) {
  let g = 0;
  while (g + 1 < state.starts.length && state.starts[g + 1] <= i) g++;
  return g;
}
function chrome() {
  const g = groupIndex(state.page);
  [...ui.lines.children].forEach((b, j) => b.setAttribute("aria-current", String(j === g)));
  ui.prev.disabled = state.page <= 0;
  ui.next.disabled = state.page >= state.pages.length - 1;
  history.replaceState(null, "", `#${state.page + 1}`);
}
// average of the pictures' main colors (hue averaged around the color wheel)
function pageColor(items) {
  let x = 0, y = 0, s = 0, l = 0;
  for (const it of items) {
    const a = it.hue * Math.PI / 180, w = .05 + it.sat;
    x += Math.cos(a) * w; y += Math.sin(a) * w; s += it.sat; l += it.lit;
  }
  const n = items.length || 1;
  return { h: Math.round((Math.atan2(y, x) * 180 / Math.PI + 360) % 360), s: s / n, l: l / n };
}
function setBackdrop(page) {
  const { h, s, l } = pageColor(page.items);
  const sat = Math.round(Math.min(.85, s * 1.3) * 100), lift = Math.round(27 + l * 20);
  const layer = el("div", { className: "layer" });
  layer.style.background = `radial-gradient(75% 75% at 50% 50%, hsl(${h} ${sat}% ${lift}%), hsl(${h} ${Math.round(sat * .8)}% ${Math.round(lift * .45)}%) 62%, hsl(${h} ${Math.round(sat * .6)}% 6%) 100%)`;
  ui.backdrop.append(layer);
  ui.win.style.backgroundColor = `hsl(${h} ${Math.round(sat * .35)}% 7%)`;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    layer.classList.add("on");
    [...ui.backdrop.children].filter(x => x !== layer).forEach(x => { x.classList.remove("on"); setTimeout(() => x.remove(), 1600); });
  }));
}

// ------------------------------------------------------------ the strip animation
// A tile shrinks toward one of its edges until it is a thin line while its picture is scaled the
// opposite way, so the picture stays put and is cropped rather than squashed. Only transforms move,
// which the graphics card handles, so it stays smooth.
const ORIGINS = ["50% 0%", "50% 100%", "0% 50%", "100% 50%"];
const easeIn = t => t * t * t;
const easeOut = t => 1 - Math.pow(1 - t, 4);
function strip(tile, closing, { duration, delay }) {
  const dir = Math.floor(Math.random() * 4), axis = dir < 2 ? "Y" : "X";
  const size = dir < 2 ? tile.offsetHeight : tile.offsetWidth, min = Math.min(.5, 2 / size);
  const outer = [], inner = [];
  for (let k = 0; k <= 24; k++) {
    const t = k / 24, e = closing ? easeIn(t) : easeOut(t);
    const s = closing ? 1 - (1 - min) * e : min + (1 - min) * e;
    const fade = closing ? (t > .86 ? 0 : 1) : (t < .04 ? 0 : 1);
    outer.push({ offset: t, transform: `scale${axis}(${s})`, opacity: fade });
    inner.push({ offset: t, transform: `scale${axis}(${1 / s})` });
  }
  const inn = tile.firstChild;
  tile.style.transformOrigin = inn.style.transformOrigin = ORIGINS[dir];
  tile.classList.add("anim");
  const opts = { duration, delay, easing: "linear", fill: "both" };
  return Promise.all([tile.animate(outer, opts).finished, inn.animate(inner, opts).finished]);
}
const settle = tile => { tile.getAnimations({ subtree: true }).forEach(a => a.cancel()); tile.classList.remove("anim"); };

async function go(index, { instant = false } = {}) {
  index = Math.max(0, Math.min(index, state.pages.length - 1));
  if (!state.pages.length) return;
  if (state.busy) { state.queued = index; return; }
  if (index === state.page && ui.win.children.length && !instant) return;
  state.busy = true;
  const page = state.pages[index];
  const ready = warmPage(page);
  const old = [...ui.win.children];
  if (instant || calm.matches) {
    if (!instant && old.length) await ui.win.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: "both" }).finished;
    const tiles = buildTiles(page, await ready);
    ui.win.replaceChildren(...tiles);
    state.page = index; chrome();
    if (!instant) await ui.win.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220 }).finished;
    ui.win.getAnimations().forEach(a => a.cancel());
  } else {
    await Promise.all(old.map(t => strip(t, true, { duration: 300, delay: Math.random() * 150 })));
    old.forEach(t => t.remove());
    const tiles = buildTiles(page, await ready);
    ui.win.append(...tiles);
    state.page = index; chrome();
    await new Promise(requestAnimationFrame);
    await Promise.all(tiles.map(t => strip(t, false, { duration: 560, delay: 40 + t.order * 55 + Math.random() * 90 })));
    tiles.forEach(settle);
  }
  setBackdrop(page);
  warmAround(index);
  state.busy = false;
  if (state.queued != null) { const q = state.queued; state.queued = null; go(q); }
}
const stepPage = d => go((state.queued ?? state.page) + d);
function stepColor(d) {
  const g = groupIndex(state.queued ?? state.page) + d;
  if (g >= 0 && g < state.starts.length) go(state.starts[g]);
}

// ------------------------------------------------------------ lines, wheel, keys, swipes
function buildLines() {
  ui.lines.replaceChildren(...DATA.groups.filter((_, j) => j < state.starts.length).map((g, j) =>
    el("button", { type: "button", "aria-label": g.name, onclick: () => go(state.starts[j]) })));
}
// One flick moves one step. A trackpad keeps sending smaller and smaller amounts after a flick;
// those are ignored, but a new flick (the amount jumps up again, or a pause) counts straight away.
let wheelSum = 0, lastWheel = 0, lastSize = 0, coolUntil = 0;
addEventListener("wheel", e => {
  if (!ui.box.hidden || !state.ready) return;
  e.preventDefault();
  const now = performance.now(), sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
  const d = (sideways ? e.deltaX : e.deltaY) * (e.deltaMode === 1 ? 33 : 1), size = Math.abs(d);
  const fresh = now - lastWheel > 140 || size > lastSize * 1.6 + 4;
  lastWheel = now; lastSize = size;
  if (now < coolUntil && !fresh) return;
  if (fresh) wheelSum = 0;
  wheelSum += d;
  if (Math.abs(wheelSum) < 12) return;
  (sideways ? stepPage : stepColor)(Math.sign(wheelSum));
  wheelSum = 0;
  coolUntil = now + 450;
}, { passive: false });

addEventListener("keydown", e => {
  if (!state.ready) return;
  if (!ui.box.hidden) { if (e.key === "Escape") closeBox(); return; }
  const keys = { ArrowRight: () => stepPage(1), ArrowLeft: () => stepPage(-1), ArrowDown: () => stepColor(1), ArrowUp: () => stepColor(-1) };
  if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
});

let touch = null;
addEventListener("pointerdown", e => { if (e.pointerType !== "mouse" && ui.box.hidden) touch = { x: e.clientX, y: e.clientY }; });
addEventListener("pointerup", e => {
  if (!touch || !state.ready) return;
  const dx = e.clientX - touch.x, dy = e.clientY - touch.y;
  touch = null;
  if (Math.max(Math.abs(dx), Math.abs(dy)) < 50) return;
  Math.abs(dx) > Math.abs(dy) ? stepPage(dx < 0 ? 1 : -1) : stepColor(dy < 0 ? 1 : -1);
});
ui.prev.onclick = () => stepPage(-1);
ui.next.onclick = () => stepPage(1);

// cursor glow
if (fine.matches) {
  let x = 0, y = 0, frame = 0;
  addEventListener("pointermove", e => {
    x = e.clientX; y = e.clientY;
    ui.glow.classList.add("on");
    frame ||= requestAnimationFrame(() => { frame = 0; ui.glow.style.transform = `translate3d(${x}px,${y}px,0)`; });
  });
  document.documentElement.addEventListener("pointerleave", () => ui.glow.classList.remove("on"));
}

// ------------------------------------------------------------ pop-out view
function boxRect(it) {
  const s = state.size, phone = s.vw < 700;
  const maxW = s.vw * (phone ? .9 : .78) - (phone ? 0 : 120), maxH = s.vh * (phone ? .72 : .84);
  let w = maxW, h = w / it.a;
  if (h > maxH) { h = maxH; w = h * it.a; }
  return { left: (s.vw - w) / 2, top: (s.vh - h) / 2 - (phone ? 28 : 0), width: w, height: h };
}
function fromTile(tile, r) {
  const t = tile.getBoundingClientRect();
  return `translate(${t.left - r.left}px,${t.top - r.top}px) scale(${t.width / r.width},${t.height / r.height})`;
}
async function openBox(tile, it) {
  if (state.busy || !ui.box.hidden) return;
  state.busy = true;
  state.open = { tile, it };
  const r = boxRect(it);
  Object.assign(ui.fig.style, { left: r.left + "px", top: r.top + "px", width: r.width + "px", height: r.height + "px" });
  ui.fig.style.setProperty("--c", it.c);
  const img = el("img", { src: thumb(it), alt: say(it) });
  ui.media.replaceChildren(img);
  ui.box.hidden = false;
  tile.style.visibility = "hidden";
  const t = calm.matches ? 0 : 1;
  await Promise.all([
    ui.fig.animate([{ transform: fromTile(tile, r) }, { transform: "none" }], { duration: 520 * t, easing: "cubic-bezier(.2,.8,.2,1)" }).finished,
    ui.shade.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 360 * t, fill: "both" }).finished,
    ui.dl.animate([{ opacity: 0, translate: "-8px 0" }, { opacity: 1, translate: "0 0" }], { duration: 380 * t, delay: 300 * t, fill: "both", easing: "ease-out" }).finished,
  ]);
  ui.dl.focus({ preventScroll: true });
  if (it.movie) {
    ui.media.replaceChildren(el("video", { src: original(it), poster: thumb(it), autoplay: true, muted: true, loop: true,
      playsInline: true, controls: it.kind === "video", "aria-label": say(it) }));
  } else {
    const full = new Image();
    full.src = original(it);
    full.decode().then(() => { if (state.open && state.open.it === it) img.src = full.src; }, () => {});
  }
  state.busy = false;
}
async function closeBox() {
  if (!state.open || state.busy) return;
  state.busy = true;
  const { tile } = state.open, r = ui.fig.getBoundingClientRect();
  const t = calm.matches ? 0 : 1;
  await Promise.all([
    ui.fig.animate([{ transform: "none" }, { transform: fromTile(tile, r) }], { duration: 420 * t, easing: "cubic-bezier(.4,0,.2,1)", fill: "both" }).finished,
    ui.shade.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 380 * t, fill: "both" }).finished,
    ui.dl.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150 * t, fill: "both" }).finished,
  ]);
  tile.style.visibility = "";
  ui.box.hidden = true;
  ui.media.replaceChildren();
  [ui.fig, ui.shade, ui.dl].forEach(x => x.getAnimations().forEach(a => a.cancel()));
  tile.focus({ preventScroll: true });
  state.open = null;
  state.busy = false;
}
ui.shade.onclick = closeBox;
ui.dl.onclick = async () => {
  const it = state.open && state.open.it;
  if (!it) return;
  ui.dl.classList.add("busy");
  try {
    const res = await fetch(original(it));
    if (!res.ok) throw new Error(res.status);
    const url = URL.createObjectURL(await res.blob());
    const a = el("a", { href: url, download: `inspo-${it.id}${it.ext}` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch {
    window.open(original(it), "_blank", "noopener");
  }
  ui.dl.classList.remove("busy");
};

// ------------------------------------------------------------ resize
let resizing;
addEventListener("resize", () => {
  clearTimeout(resizing);
  resizing = setTimeout(() => {
    if (!state.ready || state.open) return;
    const first = state.pages[state.page]?.items[0];
    applySize(); paginate(); buildLines();
    go(Math.max(0, state.pages.findIndex(p => p.items.includes(first))), { instant: true });
  }, 200);
});

// ------------------------------------------------------------ start: the lines double as the loading bar
async function start() {
  applySize(); paginate(); buildLines();
  state.page = Math.max(0, Math.min((parseInt(location.hash.slice(1), 10) || 1) - 1, state.pages.length - 1));
  const lines = ui.lines, n = lines.children.length;
  const box = lines.getBoundingClientRect(), scale = 1.4;
  lines.style.transform = `translate(${innerWidth / 2 - box.left - box.width / 2 - 10 * scale}px,0) scale(${scale})`;
  ui.pct.style.top = innerHeight / 2 + box.height * scale / 2 + 22 + "px";

  // first: this page and its neighbors, decoded; plus the first page of every color, downloaded
  const near = [state.pages[state.page], state.pages[state.page + 1], state.pages[state.page - 1]].filter(Boolean);
  const firsts = state.starts.map(i => state.pages[i]);
  const jobs = [...near.flatMap(p => p.items.map(it => picture(it))),
    ...firsts.flatMap(p => p.items.map(it => new Promise(res => { const i = new Image(); i.onload = i.onerror = res; i.src = thumb(it); })))];
  let done = 0;
  const tick = () => {
    done++;
    const p = done / jobs.length;
    ui.pct.textContent = Math.round(p * 100) + "%";
    [...lines.children].forEach((b, j) => b.classList.toggle("lit", j < Math.round(p * n)));
  };
  await Promise.race([Promise.all(jobs.map(j => j.then(tick))), wait(20000)]);
  ui.pct.textContent = "100%";
  [...lines.children].forEach(b => b.classList.add("lit"));
  await wait(250);

  ui.pct.classList.add("gone");
  lines.style.transform = "";
  await wait(calm.matches ? 0 : 500);
  lines.classList.remove("loading");
  $(".stage").classList.add("ready");
  await wait(calm.matches ? 0 : 250);
  state.ready = true;
  const i = state.page;
  state.page = -1;
  await go(i);
  fetchAll(i);
}
start();
