"use strict";
// The public gallery: pages of five pictures that share a color, with tile-wipe animations.
const DATA = window.GALLERY || { media: "media/", groups: [], items: [] };
const PER_PAGE = 5;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const wait = ms => new Promise(r => setTimeout(r, ms));
const MONTH = new Intl.DateTimeFormat("en", { month: "short", year: "numeric" });
const DAY = new Intl.DateTimeFormat("en", { day: "numeric", month: "long", year: "numeric" });
const FULLMONTH = new Intl.DateTimeFormat("en", { month: "long", year: "numeric" });
const groupOf = Object.fromEntries(DATA.groups.map(g => [g.key, g]));

const ui = {
  board: $(".board"), detail: $(".detail"), curtain: $(".curtain"), backdrop: $(".backdrop"),
  search: $(".search input"), sort: $(".sort select"), swatches: $(".swatches"),
  tiles: $$(".board > .tile"), slots: $$(".board .ph"),
  prev: $(".prev"), next: $(".next"), open: $(".open"),
};
const state = { pages: [], page: 0, open: null, busy: false, queued: null };

// ------------------------------------------------------------ pages
function buildPages() {
  const words = ui.search.value.toLowerCase().split(/[\s,]+/).filter(Boolean);
  const hits = DATA.items.filter(it => words.every(w => it.words.some(x => x.startsWith(w))));
  const sort = ui.sort.value, pages = [];
  const chunk = (list, make) => {
    const n = Math.ceil(list.length / PER_PAGE), size = Math.ceil(list.length / n);
    for (let i = 0; i < n; i++) pages.push(make(list.slice(i * size, (i + 1) * size), i, n));
  };
  if (sort === "color") {
    const byGroup = new Map();
    for (const it of hits) (byGroup.get(it.g) || byGroup.set(it.g, []).get(it.g)).push(it);
    for (const g of DATA.groups) {
      const list = (byGroup.get(g.key) || []).sort((a, b) => a.lit - b.lit || a.hue - b.hue);
      if (list.length) chunk(list, (items, i, n) => ({ items, group: g, part: i + 1, parts: n, total: list.length }));
    }
  } else {
    const list = [...hits].sort((a, b) => sort === "new" ? b.ts - a.ts : a.ts - b.ts);
    if (list.length) chunk(list, (items, i, n) => ({ items, part: i + 1, parts: n, total: list.length }));
  }
  state.pages = pages;
  renderSwatches();
}

// average of the pictures' main colors -> the page's theme
function theme(items) {
  if (!items.length) return { h: 25, s: .12, l: .4 };
  let x = 0, y = 0, s = 0, l = 0;
  for (const it of items) {
    const a = it.hue * Math.PI / 180, wgt = .05 + it.sat;
    x += Math.cos(a) * wgt; y += Math.sin(a) * wgt; s += it.sat; l += it.lit;
  }
  return { h: (Math.atan2(y, x) * 180 / Math.PI + 360) % 360, s: s / items.length, l: l / items.length };
}
function applyTheme({ h, s }) {
  const k = Math.min(Math.max(s, .06), .78), hsl = (sat, lit) => `hsl(${h.toFixed(0)} ${(sat * 100).toFixed(0)}% ${lit}%)`;
  const css = document.documentElement.style;
  css.setProperty("--deep", hsl(k * .45, 7));
  css.setProperty("--tile", hsl(k * .5, 15));
  css.setProperty("--tile2", hsl(k * .62, 27));
  css.setProperty("--bright", hsl(Math.min(k * .8, .62), 50));
  css.setProperty("--glow", hsl(k * .7, 24));
  css.setProperty("--on-bright", hsl(k * .5, 9));
}

// ------------------------------------------------------------ rendering
const thumb = it => `grid/${it.id}.webp`;
const original = it => DATA.media + it.id + it.ext;
const say = it => `${it.kind === "image" ? "Picture" : it.kind === "gif" ? "GIF" : "Video"} saved ${DAY.format(it.ts)}`;
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k in e && k !== "style" ? (e[k] = v) : e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null));
  return e;
}
function chips(list, colors) {
  list.replaceChildren(...colors.map(c => el("li", { style: `background:${c}`, title: c })));
}
function range(items) {
  const ts = items.map(i => i.ts), a = MONTH.format(Math.min(...ts)), b = MONTH.format(Math.max(...ts));
  return a === b ? a : `${a} – ${b}`;
}

function render(page) {
  const items = page ? page.items : [];
  ui.slots.forEach((slot, i) => {
    const it = items[i];
    slot.disabled = !it;
    slot.replaceChildren();
    if (!it) { slot.removeAttribute("aria-label"); return; }
    slot.setAttribute("aria-label", "Open: " + say(it));
    slot.append(el("img", { src: thumb(it), alt: "", decoding: "async" }),
      it.kind !== "image" ? el("span", { className: "badge" }, it.kind === "gif" ? "GIF" : "VIDEO") : null);
  });
  const name = page ? (page.group ? page.group.name : FULLMONTH.format(page.items[0].ts)) : "Nothing here";
  $(".hero .script").textContent = page ? (page.group ? "Collection" : "Archive") : "";
  $(".hero .title").textContent = name;
  $(".hero .sub").textContent = page ? `Page ${state.page + 1} of ${state.pages.length}` + (page.parts > 1 && page.group ? ` · part ${page.part} of ${page.parts}` : "") : "";

  const kinds = ["image", "gif", "video"].map(k => [k, items.filter(i => i.kind === k).length]).filter(([, n]) => n);
  if (page && page.group) {
    $(".text h3").textContent = `${page.total} saved in ${name.toLowerCase()}.`;
    $(".text p").textContent = `Pictures whose strongest color is ${name.toLowerCase()}, lightest first. The colors of this page come from the pictures on it.`;
  } else if (page) {
    $(".text h3").textContent = `${page.total} saved, ${ui.sort.value === "new" ? "newest" : "oldest"} first.`;
    $(".text p").textContent = "Everything in the order it was saved. The colors of this page come from the pictures on it.";
  } else {
    $(".text h3").textContent = `Nothing matches “${ui.search.value.trim()}”.`;
    $(".text p").textContent = "Try a color like pink or blue, a year, or gif or video.";
  }
  chips($(".c1 .chips"), items.map(i => i.colors[0]).slice(0, 5));
  $(".c2 p").textContent = page ? range(items) : "";
  $(".c3 p").textContent = kinds.map(([k, n]) => `${n} ${k === "image" ? (n > 1 ? "pictures" : "picture") : k === "gif" ? (n > 1 ? "GIFs" : "GIF") : (n > 1 ? "videos" : "video")}`).join(" · ");
  ui.open.disabled = !items.length;
  ui.prev.disabled = state.page <= 0;
  ui.next.disabled = state.page >= state.pages.length - 1;
  applyTheme(theme(items));
  setBackdrop(items[0]);
  $$("button", ui.swatches).forEach(b => b.setAttribute("aria-current", String(!!page && !!page.group && +b.dataset.key === page.group.key)));
  if (state.pages.length) history.replaceState(null, "", `#${state.page + 1}`);
}

function setBackdrop(it) {
  const old = $$("img", ui.backdrop);
  if (!it) { old.forEach(i => i.classList.remove("on")); return; }
  const img = el("img", { src: thumb(it), alt: "" });
  img.onload = () => { requestAnimationFrame(() => img.classList.add("on")); old.forEach(i => { i.classList.remove("on"); setTimeout(() => i.remove(), 1200); }); };
  ui.backdrop.append(img);
}

function renderSwatches() {
  if (ui.sort.value !== "color") return ui.swatches.replaceChildren();
  const seen = new Map();
  state.pages.forEach((p, i) => { if (!seen.has(p.group.key)) seen.set(p.group.key, i); });
  ui.swatches.replaceChildren(...[...seen].map(([key, i]) => {
    const g = groupOf[key];
    return el("button", { style: `background:${g.color}`, title: g.name, "aria-label": g.name, "data-key": key, onclick: () => go(i) });
  }));
}

// ------------------------------------------------------------ animation
// Each tile shrinks into a thin strip at one of its edges, then the next page grows back out.
const EDGES = ["inset(0 0 calc(100% - 3px) 0)", "inset(calc(100% - 3px) 0 0 0)", "inset(0 calc(100% - 3px) 0 0)", "inset(0 0 0 calc(100% - 3px))"];
const FULL = "inset(0 0 0 0)";
const pick = () => EDGES[Math.floor(Math.random() * EDGES.length)];
const anim = (node, frames, opts) => node.animate(frames, { fill: "both", ...opts }).finished;

async function decode(items) {
  await Promise.race([Promise.all(items.map(it => { const i = new Image(); i.src = thumb(it); return i.decode().catch(() => {}); })), wait(700)]);
}
function preload(page) { page && page.items.forEach(it => { new Image().src = thumb(it); }); }

async function go(index) {
  if (!state.pages.length) index = 0;
  index = Math.max(0, Math.min(index, state.pages.length - 1));
  if (state.busy) { state.queued = index; return; }
  state.busy = true;
  const page = state.pages[index];
  if (calm.matches) {
    await anim(ui.board, [{ opacity: 1 }, { opacity: 0 }], { duration: 140 });
    state.page = index; render(page);
    await anim(ui.board, [{ opacity: 0 }, { opacity: 1 }], { duration: 160 });
    ui.board.getAnimations().forEach(a => a.cancel());
  } else {
    const tiles = ui.tiles;
    await Promise.all(tiles.map(t => anim(t, [{ clipPath: FULL }, { clipPath: t.out = pick() }],
      { duration: 360, delay: Math.random() * 200, easing: "cubic-bezier(.7,0,.84,0)" })));
    await Promise.all(tiles.map(t => anim(t, [{ opacity: 1 }, { opacity: 0 }], { duration: 120 })));
    await decode(page ? page.items : []);
    state.page = index; render(page);
    const title = $(".hero .title");
    await Promise.all([
      ...tiles.map((t, i) => anim(t, [{ clipPath: pick(), opacity: 1 }, { clipPath: FULL, opacity: 1 }],
        { duration: 620, delay: 60 + i * 45 + Math.random() * 140, easing: "cubic-bezier(.16,1,.3,1)" })),
      anim(title, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: FULL }], { duration: 700, delay: 380, easing: "cubic-bezier(.65,0,.35,1)" }),
    ]);
    [...tiles, title].forEach(t => t.getAnimations().forEach(a => a.cancel()));
  }
  preload(state.pages[index + 1]);
  state.busy = false;
  if (state.queued != null) { const q = state.queued; state.queued = null; go(q); }
}

// ------------------------------------------------------------ full picture view
function showItem(i) {
  const items = state.pages[state.page].items, it = items[i];
  state.open = i;
  $(".stage .blur").style.backgroundImage = `url("${thumb(it)}")`;
  const media = it.movie
    ? el("video", { src: original(it), poster: thumb(it), controls: it.kind === "video", autoplay: true, muted: true, loop: true, playsInline: true, "aria-label": say(it) })
    : el("img", { src: original(it), alt: say(it) });
  $(".stage .media").replaceChildren(media);
  $(".d-date").textContent = DAY.format(it.ts);
  chips($(".d-colors"), it.colors);
  $(".d-size").textContent = `${it.w} × ${it.h} · ${it.kind === "image" ? "Picture" : it.kind === "gif" ? "GIF" : "Video"}`;
  $(".d-tagcard").hidden = !it.tags.length;
  $(".d-tags").textContent = it.tags.join(", ");
  $(".full").href = original(it);
  const page = state.pages[state.page];
  $(".d-caption .script").textContent = page.group ? "Collection" : "Archive";
  $(".d-caption .title").textContent = page.group ? page.group.name : FULLMONTH.format(it.ts);
  $(".dotrow").replaceChildren(...items.map((x, j) => el("button", { "aria-label": `Picture ${j + 1}`, "aria-current": String(j === i), onclick: () => step(j) })));
  $(".d-prev").disabled = i === 0;
  $(".d-next").disabled = i === items.length - 1;
}

async function step(i) {
  const items = state.pages[state.page].items;
  if (i < 0 || i >= items.length || i === state.open || state.busy) return;
  state.busy = true;
  const media = $(".stage .media");
  if (!calm.matches) await anim(media, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: `translateX(${i > state.open ? -24 : 24}px)` }], { duration: 200, easing: "ease-in" });
  showItem(i);
  if (!calm.matches) await anim(media, [{ opacity: 0, transform: `translateX(${i > state.open ? 24 : -24}px)` }, { opacity: 1, transform: "none" }], { duration: 380, easing: "cubic-bezier(.16,1,.3,1)" });
  media.getAnimations().forEach(a => a.cancel());
  state.busy = false;
}

async function openItem(i) {
  if (state.busy || !state.pages[state.page]?.items[i]) return;
  state.busy = true;
  const c = ui.curtain;
  if (!calm.matches) await anim(c, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: FULL }], { duration: 420, easing: "cubic-bezier(.7,0,.3,1)" });
  showItem(i);
  ui.detail.hidden = false;
  $(".close").focus({ preventScroll: true });
  if (!calm.matches) {
    const cards = $$(".cards > *").filter(x => !x.hidden);
    await Promise.all([
      anim(c, [{ clipPath: FULL }, { clipPath: "inset(0 0 0 100%)" }], { duration: 650, easing: "cubic-bezier(.65,0,.35,1)" }),
      ...cards.map((x, j) => anim(x, [{ opacity: 0, transform: "translateX(28px)" }, { opacity: 1, transform: "none" }], { duration: 520, delay: 300 + j * 70, easing: "cubic-bezier(.16,1,.3,1)" })),
      anim($(".d-caption .title"), [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: FULL }], { duration: 700, delay: 420, easing: "cubic-bezier(.65,0,.35,1)" }),
    ]);
    [c, ...cards, $(".d-caption .title")].forEach(x => x.getAnimations().forEach(a => a.cancel()));
  }
  state.busy = false;
}

async function closeItem() {
  if (state.busy || ui.detail.hidden) return;
  state.busy = true;
  const c = ui.curtain, back = ui.slots[state.open] || ui.open;
  if (!calm.matches) await anim(c, [{ clipPath: "inset(0 0 0 100%)" }, { clipPath: FULL }], { duration: 400, easing: "cubic-bezier(.7,0,.3,1)" });
  ui.detail.hidden = true;
  $(".stage .media").replaceChildren();
  state.open = null;
  back.focus({ preventScroll: true });
  if (!calm.matches) await anim(c, [{ clipPath: FULL }, { clipPath: "inset(0 100% 0 0)" }], { duration: 560, easing: "cubic-bezier(.65,0,.35,1)" });
  c.getAnimations().forEach(a => a.cancel());
  state.busy = false;
}

// ------------------------------------------------------------ wiring
ui.prev.onclick = () => go(state.page - 1);
ui.next.onclick = () => go(state.page + 1);
ui.open.onclick = () => openItem(0);
ui.slots.forEach(s => s.onclick = () => openItem(+s.dataset.slot));
$(".close").onclick = closeItem;
$(".d-prev").onclick = () => step(state.open - 1);
$(".d-next").onclick = () => step(state.open + 1);
let typing;
ui.search.oninput = () => { clearTimeout(typing); typing = setTimeout(() => { buildPages(); go(0); }, 250); };
ui.sort.onchange = () => { buildPages(); go(0); };
document.addEventListener("keydown", e => {
  if (e.target.matches("input, select")) { if (e.key === "Escape") e.target.blur(); return; }
  if (e.key === "/") { e.preventDefault(); ui.search.focus(); return; }
  const open = !ui.detail.hidden;
  if (e.key === "Escape" && open) closeItem();
  else if (e.key === "ArrowRight") open ? step(state.open + 1) : go(state.page + 1);
  else if (e.key === "ArrowLeft") open ? step(state.open - 1) : go(state.page - 1);
});

buildPages();
state.page = Math.max(0, Math.min((parseInt(location.hash.slice(1), 10) || 1) - 1, state.pages.length - 1));
render(state.pages[state.page]);
preload(state.pages[state.page + 1]);
