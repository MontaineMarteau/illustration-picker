'use strict';
// The choice board, one slot at a time. An image is named everywhere "SLOT/file": candidates
// are numbered per slot, so "48-unsplash.jpg" exists in several folders.
//
// data, written by build_board.py (build(), Board.slot(), Board.candidate()):
//   title, board, folder   the header of the summary;   key, oldKey   the browser storage
//   ratio                  of the slides;   lang   forced language, or "";   text   {fr, en} words
//   colours                {name: #rrggbb};   usage   show the licence;   edit   Pillow is there
//   slots                  [{id, title, subtitle, what, ratio, places, multiple, frame, img,
//                            cands, discarded, kept}]
//     a candidate          {f file, src, mini thumbnail, w, h, n number, kind, usage, rec
//                           recommended, reason, title, note, source, author, licence, concept,
//                           page, last: set aside but shown}
//     kept                 {f, list, crop, whole, tint}: what credits.json already holds
// state, kept in the browser storage: choice {slot: file or MORE, NONE, LATER}, ideas, seen,
// crops {slot|ref: {z, cx, cy, whole, tint}}, discarded, restored, like, ranks, several, formats,
// filter, current.

// An error that kills the script would show only as "the button does nothing": say it on top,
// in words that do not depend on the rest of the script.
window.addEventListener('error', ev => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99;background:#8B1A1A;color:#fff;padding:9px 13px;font:13px/1.4 monospace';
  let lead = 'Error in the page, buttons will not respond: ';
  try { lead = tr('error'); } catch (e) {}
  d.textContent = lead + ev.message + ' (line ' + ev.lineno + ')';
  (document.body || document.documentElement).appendChild(d);
});

const $ = s => document.querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

const slots = data.slots, byId = {}, byRef = {};
for (const s of slots) {
  byId[s.id] = s;
  for (const c of s.cands.concat(s.discarded)) { c.slot = s.id; c.ref = s.id + '/' + c.f; byRef[c.ref] = c; }
}

// ---------- browser memory ----------
// The key follows the folder of the board: two boards of one project must not mix their choices.
// It is a fingerprint of the folder: every local page can list the keys. A board built before
// 2.0.0 kept its choices under the folder's path: they move to the new key once. To remove in
// 3.0.0, with oldKey in build_board.py.
const KEY = 'illustration-picker:' + data.key;
for (const s of ['', ':ideas', ':seen', ':state', ':lang']) {
  try {
    const old = 'illustration-picker:' + data.oldKey + s, v = localStorage.getItem(old);
    if (v !== null) { if (localStorage.getItem(KEY + s) === null) localStorage.setItem(KEY + s, v); localStorage.removeItem(old); }
  } catch (e) {}
}
function load(suffix, dflt) {
  try { const raw = localStorage.getItem(KEY + suffix); return raw === null ? dflt : JSON.parse(raw); }
  catch (e) { return dflt; }
}
function store(suffix, value) { try { localStorage.setItem(KEY + suffix, JSON.stringify(value)); } catch (e) {} }
let state = Object.assign({crops: {}, discarded: {}, restored: {}, like: {}, ranks: {}, several: {}, formats: {}, filter: '', current: null},
  load(':state', {}), {choice: load('', {}), ideas: load(':ideas', {}), seen: load(':seen', {})});
function save() {
  const {choice, ideas, seen, ...rest} = state;
  store('', choice); store(':ideas', ideas); store(':seen', seen); store(':state', rest);
}

// ---------- language ----------
let lang = data.lang || load(':lang', null) || ((navigator.language || 'en').toLowerCase().startsWith('fr') ? 'fr' : 'en');
function tr(key, vars) {
  let s = data.text[lang][key];
  if (s === undefined) s = data.text.en[key] || key;
  for (const k in (vars || {})) s = s.split('{' + k + '}').join(vars[k]);
  return s;
}
function translate() {
  document.documentElement.lang = lang;
  $$('[data-t]').forEach(n => { n.textContent = tr(n.dataset.t); });
  $$('[data-tt]').forEach(n => { n.title = tr(n.dataset.tt); });
  $$('[data-tp]').forEach(n => { n.placeholder = tr(n.dataset.tp); });
  // What the left side holds: a web page shows its places, a deck its slides, a set of logos neither.
  $('#zone-document').textContent = tr(slots.some(s => s.places) ? 'zone_page' : slots.some(s => s.frame) ? 'zone_deck' : 'zone_document');
  $('#slots').setAttribute('aria-label', tr('slots_label')); $('#wall').setAttribute('aria-label', tr('images_label'));
  $$('#tints [data-c]').forEach(n => { n.title = tintName(n.dataset.c); n.setAttribute('aria-label', n.title); });
  $$('#format option').forEach(n => { if (n.dataset.f) n.textContent = tr(n.dataset.f); });
  $('#lang').hidden = !!data.lang;
}

// Asking for another search is not a decision: as soon as the search has brought new
// candidates, the slot opens again. What has just arrived comes first, marked.
for (const s of slots) {
  const n = s.cands.length, top = Math.max(0, ...s.cands.map(c => c.n));
  if (state.seen[s.id] !== undefined && n > state.seen[s.id]) {
    if (state.choice[s.id] === 'MORE') delete state.choice[s.id];
    delete state.ideas[s.id]; delete state.like[s.id]; delete state.seen[s.id];
  }
  const r = state.ranks[s.id];
  if (!r) state.ranks[s.id] = {top, before: null};
  else if (top > r.top) state.ranks[s.id] = {top, before: r.top};
}
const isNew = c => { const r = state.ranks[c.slot]; return r && r.before !== null && c.n > r.before; };

// ---------- the state of a slot ----------
const WORDS = {MORE: 1, NONE: 1, LATER: 1};
const full = (id, v) => (v.startsWith(id + '/') || byRef[v] ? v : id + '/' + v);
const short = (id, ref) => (ref.startsWith(id + '/') ? ref.slice(id.length + 1) : ref);
// A set of logos keeps several images per family; a slide has one.
const keptIn = id => state.several[id] || (byId[id].kept ? byId[id].kept.list : []);
const taken = (id, c) => (byId[id].multiple ? keptIn(id).includes(c.ref) : image(id) === c);
function image(id) {
  if (byId[id].multiple) return byRef[keptIn(id)[0]] || null;
  const v = state.choice[id];
  if (v && !WORDS[v]) return byRef[full(id, v)] || null;
  if (!v && byId[id].kept) return byRef[full(id, byId[id].kept.f)] || null;
  return null;
}
// [class, mark on the thumbnail of the slot, sentence under the preview, its tone]
function statusOf(id) {
  const v = state.choice[id];
  if (v === 'MORE' || state.ideas[id] || (state.like[id] || []).length) return ['again', '↻', tr('s_again'), 'todo'];
  if (v === 'NONE') return ['settled', '–', tr('s_none'), 'ok'];
  if (byId[id].multiple) {
    const n = keptIn(id).length;
    return n ? ['done', String(n), tr(n > 1 ? 's_kept_n' : 's_kept_1', {n}), 'ok'] : ['open', '', tr('s_several'), 'todo'];
  }
  if (v === 'LATER') return ['settled', '…', tr('s_later'), 'ok'];
  if (v) return ['done', '✓', tr('s_chosen'), 'ok'];
  if (byId[id].kept) return ['done', '✓', tr('s_already'), 'ok'];
  return ['open', '', tr('s_open'), 'todo'];
}

// ---------- crop and colour ----------
// A setting belongs to one image in one slot: {z, cx, cy} the crop, whole, tint.
const setting = (id, c) => {
  const key = id + '|' + c.ref, d = byId[id].kept;
  return state.crops[key] || (d && full(id, d.f) === c.ref && d.frame) || {};
};
function adjust(id, c, more) { state.crops[id + '|' + c.ref] = Object.assign({z: 1, cx: 50, cy: 50}, setting(id, c), more); }
function frameOf(s, c) {
  if (s.frame) return s.frame;
  const f = state.formats[s.id];
  return {x: 0, y: 0, w: 1, h: 1, whole: false, ratio: f || (c ? c.w / c.h : 1.5)};
}
const pageRatio = s => s.ratio || data.ratio;  // a web page or a share card does not have the format of a slide
const ratio = (s, k) => k.ratio || k.w * pageRatio(s) / k.h;
// A drawing is never cut without being asked: its caption or last panel would go. A web page always fills its frame.
const wholeByDefault = (s, c) => !!s.frame && !s.places && (s.frame.whole || c.kind === 'drawing');
function view(s, c) {
  const k = frameOf(s, c), af = ratio(s, k), ai = c.w / c.h, r = setting(s.id, c);
  const whole = r.whole === undefined ? wholeByDefault(s, c) : r.whole;
  const w0 = Math.min(100, af / ai * 100), h0 = Math.min(100, ai / af * 100), z = r.z || 1;
  const w = w0 / z, h = h0 / z;
  return {whole, w, h, z, l: clamp((r.cx === undefined ? 50 : r.cx) - w / 2, 0, 100 - w),
    t: clamp((r.cy === undefined ? 50 : r.cy) - h / 2, 0, 100 - h), af, ai, tint: r.tint || ''};
}
const moved = (id, c) => { const r = setting(id, c), far = v => v !== undefined && Math.abs(v - 50) > 0.05; return (r.z || 1) > 1.001 || far(r.cx) || far(r.cy); };
// The other places of a web page receive the same file, already cropped, and fill their frame with it.
function viewElsewhere(s, c, p) {
  const f = view(s, c), r = moved(s.id, c) ? f : {l: 0, t: 0, w: 100, h: 100};
  const ai = c.w * r.w / (c.h * r.h), af = p.frame.w * p.ratio / p.frame.h, w = r.w * Math.min(1, af / ai), h = r.h * Math.min(1, ai / af);
  return {whole: false, w, h, l: r.l + (r.w - w) / 2, t: r.t + (r.h - h) / 2, tint: f.tint};
}
function setImage(img, s, c, p) {
  const f = p ? viewElsewhere(s, c, p) : view(s, c), st = img.style;
  if (f.whole) {
    const wide = f.ai > f.af, w = wide ? 100 : f.ai / f.af * 100, h = wide ? f.af / f.ai * 100 : 100;
    st.width = w + '%'; st.height = h + '%'; st.left = (100 - w) / 2 + '%'; st.top = (100 - h) / 2 + '%';
  } else {
    st.width = 10000 / f.w + '%'; st.height = 10000 / f.h + '%';
    st.left = -f.l / f.w * 100 + '%'; st.top = -f.t / f.h * 100 + '%';
  }
  const id = f.tint && filterFor(f.tint);
  st.filter = id ? 'url(#' + id + ')' : '';
}
const tintName = t => (t === '' ? tr('c_colours') : t === 'bw' ? tr('c_bw') : tr('c_tint', {name: tr('c_' + t) === 'c_' + t ? t : tr('c_' + t)}));
// Same calculation as tint() in images.py: the image saved must be the one that was seen.
function tones(hex) {
  const v = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
  return v.map(x => [x * 0.15, x, x + (1 - x) * 0.88]);
}
// A tint is a colour of the settings, black and white, or #rrggbb; nothing else reaches the
// filter. Same rule: rules.tint_ok().
const tintOk = t => t === 'bw' || Object.prototype.hasOwnProperty.call(data.colours, t) || /^#[0-9a-f]{6}$/i.test(t);
function filterFor(t) {
  if (!tintOk(t)) return '';
  const id = 't-' + t.replace('#', '');
  if (document.getElementById(id)) return id;
  const table = t === 'bw' ? [[0, 1], [0, 1], [0, 1]] : tones(data.colours[t] || t);
  const svg = (tag, attrs) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attrs) n.setAttribute(k, attrs[k]); return n; };
  const filter = svg('filter', {id, x: 0, y: 0, width: 1, height: 1, 'color-interpolation-filters': 'sRGB'}), transfer = svg('feComponentTransfer', {});
  const l = '.299 .587 .114 0 0 ';
  filter.append(svg('feColorMatrix', {type: 'matrix', values: l + l + l + '0 0 0 1 0'}), transfer);
  transfer.append(...['R', 'G', 'B'].map((x, i) => svg('feFunc' + x, {type: 'table', tableValues: table[i].map(v => v.toFixed(4)).join(' ')})));
  $('#filters').append(filter);
  return id;
}

for (const s of slots) {
  if (s.multiple) { if (s.kept) s.kept.list = s.kept.list.map(f => full(s.id, f)).filter(r => byRef[r]); continue; }
  const d = s.kept, c = d && byRef[full(s.id, d.f)];
  if (!c) { s.kept = null; continue; }
  d.frame = d.tint ? {tint: d.tint} : {};
  if (d.whole) d.frame.whole = true;
  if (d.crop) {
    const [l, t, w, h] = d.crop, w0 = Math.min(100, ratio(s, frameOf(s, c)) / (c.w / c.h) * 100);
    Object.assign(d.frame, {whole: false, z: Math.max(1, w0 / w), cx: l + w / 2, cy: t + h / 2});
  }
}

// A choice recorded since the last visit is no longer to be given: it leaves the summary.
for (const s of slots) {
  if (s.multiple) { if (s.kept && state.several[s.id] && s.kept.list.join() === state.several[s.id].join()) delete state.several[s.id]; continue; }
  const v = state.choice[s.id], c = s.kept && byRef[full(s.id, s.kept.f)], key = c && s.id + '|' + c.ref;
  if (!c || (v && (WORDS[v] || full(s.id, v) !== c.ref))) continue;
  const wanted = view(s, c), held = state.crops[key];
  delete state.crops[key];
  const recorded = view(s, c), near = k => Math.abs(wanted[k] - recorded[k]) < 0.15;
  const same = wanted.tint === recorded.tint && wanted.whole === recorded.whole && (wanted.whole || ['l', 't', 'w', 'h'].every(near));
  if (same) delete state.choice[s.id]; else if (held) state.crops[key] = held;
}

// p: another place of the page where the same image appears (article, list, share card).
function picture(s, c, large, p) {
  const k = p ? p.frame : frameOf(s, c), d = el('div', 'picture' + (s.frame ? '' : ' bare'));
  d.style.aspectRatio = p ? p.ratio : s.frame ? pageRatio(s) : ratio(s, k);
  if (s.frame && s.img) { const i = el('img', 'back'); i.src = p ? p.img : s.img; i.alt = ''; i.draggable = false; d.append(i); }
  else if (s.frame) { const t = el('div', 'mock'); t.append(el('b', '', s.title || s.id), el('span', '', s.subtitle || '')); d.append(t); }
  const frame = el('div', 'frame' + (k.round ? ' round' : '') + (c ? '' : ' empty'));
  Object.assign(frame.style, {left: k.x * 100 + '%', top: k.y * 100 + '%', width: k.w * 100 + '%', height: k.h * 100 + '%'});
  if (c) { const i = el('img'); if (large) i.src = c.src; else thumb(i, c); i.alt = c.title || ''; i.draggable = false; setImage(i, s, c, p); frame.append(i); }
  d.append(frame);
  return d;
}

// ---------- act, undo ----------
const past = [];
let timer;
function toast(text, undoable) {
  $('#toast span').textContent = text;
  $('#toast button').hidden = !undoable;
  $('#toast').classList.add('on');
  clearTimeout(timer);
  timer = setTimeout(hush, 4500);
}
const hush = () => $('#toast').classList.remove('on');
function act(gesture, text) {
  past.push(JSON.stringify(state));
  if (past.length > 60) past.shift();
  gesture(); save(); render();
  if (text) toast(text, true); else hush();
}
function undo() {
  if (!past.length) return;
  state = JSON.parse(past.pop());
  save(); render(); toast(tr('undone'), false);
}

const noteSeen = id => { state.seen[id] = byId[id].cands.length; };
function forgetRequest(id) { delete state.ideas[id]; if (state.choice[id] === 'MORE') delete state.choice[id]; }
const isKept = (id, c) => { const d = byId[id].kept; return !!d && full(id, d.f) === c.ref; };
// Clicking an image chooses it, clicking again undoes it. Nothing else to confirm.
function choose(id, c) {
  if (byId[id].multiple) {
    const l = keptIn(id), order = byId[id].cands.map(x => x.ref);
    act(() => {
      forgetRequest(id); delete state.choice[id];
      state.several[id] = (l.includes(c.ref) ? l.filter(x => x !== c.ref) : l.concat(c.ref)).sort((a, b) => order.indexOf(a) - order.indexOf(b));
    });
    return;
  }
  const already = image(id) === c;
  if (already && !state.choice[id]) return;
  act(() => {
    forgetRequest(id);
    if (already || (isKept(id, c) && !state.crops[id + '|' + c.ref])) delete state.choice[id];
    else state.choice[id] = short(id, c.ref);
  });
}
// A chosen image leaves its slot when it is dropped on another; a recorded one stays.
function move(ref, from, to) {
  const c = byRef[ref];
  if (!c || !byId[to] || from === to || byId[to].multiple) return;
  const leaves = state.choice[from] && !WORDS[state.choice[from]] && image(from) === c;
  act(() => {
    const t = setting(from, c).tint;
    if (leaves) delete state.choice[from];
    forgetRequest(to);
    state.choice[to] = short(to, ref);
    if (t) adjust(to, c, {tint: t});
  }, tr('moved', {slot: nameOf(byId[to])}));
}
function discard(id, c) {
  const l = cards(), i = l.findIndex(n => n.dataset.ref === c.ref), next = l[i + 1] || l[i - 1];
  act(() => {
    state.discarded[id] = (state.discarded[id] || []).filter(x => x !== c.ref).concat(c.ref);
    state.restored[id] = (state.restored[id] || []).filter(x => x !== c.ref);
    if (state.like[id]) state.like[id] = state.like[id].filter(x => x !== c.ref);
    if (byId[id].multiple) state.several[id] = keptIn(id).filter(x => x !== c.ref);
    else if (state.choice[id] && image(id) === c) delete state.choice[id];
  }, tr('discarded_one'));
  return next && next.dataset.ref;
}
function restore(id, c) {
  act(() => {
    state.discarded[id] = (state.discarded[id] || []).filter(x => x !== c.ref);
    if (byId[id].discarded.includes(c)) state.restored[id] = (state.restored[id] || []).concat(c.ref);
  });
}
function likeThis(id, c) {
  act(() => {
    const l = state.like[id] || [];
    state.like[id] = l.includes(c.ref) ? l.filter(x => x !== c.ref) : l.concat(c.ref);
    if (state.like[id].length) noteSeen(id);
  });
}

// ---------- the wall of images ----------
// "The fake door: an offer…" names a slot better than "B-FAKE".
const nameOf = s => s.title || ((s.what || '').match(/^(.{4,45}?) ?:/) || [])[1] || s.id;
const cards = () => $$('#grids > .grid > .card');
const proportion = c => clamp(c.w / c.h, 0.62, 2.4);
const built = new Map();  // cards already built: nothing flickers at each click
function card(id, c, folded) {
  const key = id + '|' + c.ref + '|' + !!folded;
  if (built.has(key)) return built.get(key);
  const n = el('figure', 'card'), i = el('img');
  n.dataset.ref = c.ref; n.draggable = !folded && !byId[id].multiple;
  n.style.setProperty('--r', proportion(c).toFixed(3));
  i.loading = 'lazy'; thumb(i, c); i.alt = c.title || c.f; i.draggable = false;
  n.append(i);
  const button = (cls, text, title) => n.append(Object.assign(el('button', cls, text), {type: 'button', title}));
  if (folded) { n.title = c.reason || ''; button('restore', tr('restore'), c.reason || ''); }
  else {
    if (c.rec) n.append(Object.assign(el('span', 'star', '★'), {title: tr('recommended')}));
    if (data.usage && (c.usage === 'copyright' || c.usage === 'non_commercial')) n.append(Object.assign(el('span', 'limit u-' + c.usage, c.usage === 'copyright' ? '©' : 'NC'), {title: tr('u_' + c.usage)}));
    button('enlarge', '⤢', tr('t_enlarge'));
    button('discard', '✕', tr('t_discard'));
    button('like', tr('like'), tr('t_like'));
  }
  built.set(key, n);
  return n;
}
function group(title, id, cs, cls) {
  const f = document.createDocumentFragment();
  if (!cs.length) return f;
  f.append(el('p', 'concept ' + (cls || ''), title || ' '));
  const g = el('div', 'grid');
  g.append(...cs.map(c => card(id, c)));
  f.append(g);
  return f;
}
// Few images: they grow to fill the screen. Many: 150 px, and the wall scrolls.
function height(cs) {
  const b = $('#grids'), wide = b.clientWidth - 20, high = b.clientHeight - 60;
  const sum = cs.reduce((a, c) => a + proportion(c), 0);
  return Math.round(clamp(Math.sqrt(wide * high / Math.max(sum, 1)) * 0.88, wide < 640 ? 118 : 150, 250));
}
let wallKey = '', foldOpen = false;
function renderWall(id) {
  const s = byId[id], out = new Set(state.discarded[id] || []), back = new Set(state.restored[id] || []), g = image(id);
  const inside = s.cands.concat(s.discarded.filter(c => back.has(c.ref))).filter(c => !out.has(c.ref));
  const shown = inside.filter(c => !state.filter || c.kind === state.filter || taken(id, c));
  const folded = [...out].map(r => byRef[r]).filter(Boolean).concat(s.discarded.filter(c => !back.has(c.ref) && !out.has(c.ref)));
  const guest = g && g.slot !== id && !s.multiple ? [g] : [], box = $('#grids');
  const key = JSON.stringify([id, lang, state.filter, guest.map(c => c.ref), shown.map(c => c.ref), folded.map(c => c.ref), innerWidth, innerHeight]);
  $$('#filter button').forEach(b => b.classList.toggle('on', b.dataset.k === state.filter));
  $('#filter').hidden = !state.filter && new Set(inside.map(c => c.kind)).size < 2;
  $('#count').textContent = tr('zone_count', {n: shown.length, slot: nameOf(s)}); $('#count').title = $('#count').textContent;
  if (key === wallKey) return;
  const same = wallKey && JSON.parse(wallKey)[0] === id, top = same ? box.scrollTop : 0, frag = document.createDocumentFragment();
  wallKey = key;
  const order = (a, b) => (b.rec - a.rec) || (!!a.last - !!b.last) || (s.multiple ? a.n - b.n : b.n - a.n);
  if (guest.length) frag.append(group(tr('from', {slot: nameOf(byId[g.slot])}), id, guest));
  frag.append(group(tr('latest'), id, shown.filter(isNew).sort(order), 'fresh'));
  const ideas = new Map();
  for (const c of shown.filter(x => !isNew(x))) ideas.set(c.concept, (ideas.get(c.concept) || []).concat(c));
  // The ideas that hold a recommended image first, then the most recent ones.
  const weight = cs => (cs.some(c => c.rec) ? 1e6 : 0) + Math.max(...cs.map(c => c.n));
  [...ideas].sort((a, b) => weight(b[1]) - weight(a[1])).forEach(([name, cs]) => frag.append(group(name, id, cs.sort(order))));
  if (!shown.length) frag.append(el('p', 'nothing', tr(inside.length ? 'empty_kind' : 'empty')));
  if (folded.length) {
    const d = el('details', 'fold'), gr = el('div', 'grid');
    d.open = foldOpen; d.addEventListener('toggle', () => { foldOpen = d.open; });
    gr.append(...folded.map(c => card(id, c, true)));
    d.append(el('summary', '', tr('discarded', {n: folded.length})), gr);
    frag.append(d);
  }
  const h = height(shown.concat(guest));
  box.replaceChildren(frag);
  $$('#grids > .grid').forEach(x => x.style.setProperty('--h', h + 'px'));
  box.scrollTop = top;
}

// ---------- the preview, and the list of slots ----------
let trying = null;  // the image hovered, or reached with the keyboard: shown in place without being chosen
let dragged = null;  // {ref, from}: the image being dragged onto another slot
function mosaic(s) {
  const d = el('div', 'picture mosaic');
  d.append(...keptIn(s.id).slice(0, 4).map(r => { const i = el('img'); thumb(i, byRef[r]); i.alt = ''; i.draggable = false; return i; }));
  return d;
}
function renderSlots() {
  const box = $('#slots'), top = box.scrollTop;
  box.replaceChildren(...slots.map(s => {
    const [cls, mark, phrase] = statusOf(s.id), c = image(s.id), b = el('button', 'slot ' + cls + (s.id === state.current ? ' current' : '')), d = s.multiple ? mosaic(s) : picture(s, c);
    b.type = 'button'; b.dataset.slot = s.id; b.draggable = !!c && !s.multiple; b.title = nameOf(s) + '\n' + phrase;
    if (!s.frame && !s.multiple) d.style.width = 'min(100%,' + 64 * ratio(s, frameOf(s, c)) + 'px)';
    // The number of the slide in the deck, never a rank in this list.
    b.append(el('span', 'number', (/^slide-(\d+)$/i.exec(s.id) || [])[1] || ''), d, el('span', 'name', nameOf(s)));
    if (mark) b.append(el('span', 'mark', mark));
    return b;
  }));
  box.scrollTop = top;
  const left = slots.filter(s => statusOf(s.id)[0] === 'open').length;
  $('#progress').textContent = left ? tr('left', {n: left}) : tr('all_done');
}
function renderScene() {
  const s = byId[state.current], chosen = image(s.id), c = (trying && byRef[trying]) || chosen, k = frameOf(s, c), f = $('#preview');
  f.replaceChildren(picture(s, c));
  // One image to choose, shown wherever it will appear.
  $('#place').textContent = s.places ? s.places[0].title : '';
  $('#elsewhere').replaceChildren(...(s.places || []).slice(1).map(p => { const n = el('figure', ''); n.append(el('figcaption', 'place', p.title), picture(s, c, false, p)); return n; }));
  // Without a slide, the box keeps its size: nothing moves below from one image to the next.
  f.classList.toggle('bare', !s.frame);
  if (!s.frame) f.firstChild.style.width = Math.min(1, ratio(s, k) / 1.5) * 100 + '%';
  const isTry = !!c && !taken(s.id, c), [cls, mark, phrase, tone] = statusOf(s.id);
  f.classList.toggle('trying', isTry);
  $('#status').textContent = isTry ? tr(s.multiple ? 's_trying_several' : 's_trying') : ('✓↻'.includes(mark || '-') ? mark + ' ' : s.multiple && cls === 'done' ? '✓ ' : '') + phrase;
  $('#status').className = isTry ? 'todo' : tone;
  const u = $('#usage');
  u.hidden = !data.usage;
  u.replaceChildren(...(data.usage && c && c.usage ? [el('span', 'pill u-' + c.usage, tr('u_' + c.usage)), [c.author, c.source, c.licence].filter(Boolean).join(' · ')] : [' ']));
  $('#slot-title').textContent = nameOf(s); $('#slot-title').title = s.id;
  $('#what').textContent = s.what || ''; $('#what').title = s.what || '';
  $('#adjust').disabled = !chosen; $('#adjust').hidden = !!s.multiple || !data.edit;
  $('#menu [data-v=NONE]').textContent = tr(s.multiple ? 'none_several' : 'none'); $('#menu [data-v=LATER]').hidden = !!(s.multiple || s.places);
  $('#next').hidden = !slots.some(x => x !== s && statusOf(x.id)[0] === 'open');
  $$('#menu button').forEach(b => b.classList.toggle('on', state.choice[s.id] === b.dataset.v));
  if (document.activeElement !== $('#idea')) $('#idea').value = state.ideas[s.id] || '';
  $('#idea').classList.toggle('on', !!state.ideas[s.id]);
}
function markCards() {
  const like = state.like[state.current] || [];
  $$('#grids .card').forEach(n => {
    const yes = !n.closest('.fold') && taken(state.current, byRef[n.dataset.ref]);
    n.classList.toggle('taken', yes);
    n.classList.toggle('aimed', trying === n.dataset.ref && !yes);
    const q = n.querySelector('.like');
    if (q) q.classList.toggle('on', like.includes(n.dataset.ref));
  });
}
function render() {
  if (!byId[state.current]) state.current = (slots.find(s => statusOf(s.id)[0] === 'open') || slots[0]).id;
  renderSlots(); renderWall(state.current); renderScene(); markCards(); write();
  if (viewing()) renderViewer();
}
function go(id) {
  state.current = id; trying = null; closeBubbles(); save(); render();
  $('#slots .current').scrollIntoView({block: 'nearest'});
}
function tryOn(ref, scroll) {
  if (trying === ref) return;
  trying = ref; renderScene(); markCards();
  if (scroll) { const n = cards().find(x => x.dataset.ref === ref); if (n) n.scrollIntoView({block: 'nearest'}); }
}
function nextSlot() {
  const i = slots.findIndex(s => s.id === state.current), s = slots.slice(i + 1).concat(slots.slice(0, i)).find(x => statusOf(x.id)[0] === 'open');
  if (s) go(s.id);
}

// ---------- the summary to paste ----------
const number = x => { const s = String(Math.round(x * 10) / 10); return lang === 'fr' ? s.replace('.', ',') : s; };
function suffix(id, c) {
  const s = byId[id], f = view(s, c), office = wholeByDefault(s, c);
  let t = '';
  if (f.whole) { if (s.frame && !s.frame.whole) t += ' · ' + tr('r_whole'); }
  else if (moved(id, c) || office || state.formats[id]) t += ' · ' + tr('r_crop') + ' ' + [f.l, f.t, f.w, f.h].map(number).join(' ');
  if (f.tint && tintOk(f.tint)) t += ' · ' + (f.tint === 'bw' ? tr('r_bw') : tr('r_tint') + ' ' + f.tint);
  return t;
}
// Thumbnails live in a cache on this computer: elsewhere, or once the cache is emptied, the
// original is shown instead.
const thumb = (i, c) => { i.onerror = () => { i.onerror = null; i.src = c.src; }; i.src = c.mini; };
// Browser storage is shared by every local page: only images of this board and the known words
// reach the summary, and every line of it stays one line, whatever was stored.
// Invisible characters too (zero width, reversed direction, Unicode tags): the user reads the
// summary before pasting it, and must see everything it says. The two joiners stay. Same rule:
// rules.clean().
const flat = x => String(x || '').replace(/(?:[\p{Cc}\u2028\u2029]|(?![\u200c\u200d])\p{Cf})+/gu, ' ');
const oneLine = x => flat(x).trim().slice(0, 1000);
const known = (id, refs) => (refs || []).filter(r => byRef[r]);
function write() {
  const l = [];
  for (const s of slots) {
    const id = s.id, raw = state.choice[id], v = raw && (WORDS[raw] || byRef[full(id, raw)]) ? raw : undefined;
    const like = known(id, state.like[id]), idea = oneLine(state.ideas[id]), asks = v === 'MORE' || idea || like.length;
    if (v === 'NONE') l.push(id + ' = ' + tr('r_none'));
    else if (s.multiple) { if (state.several[id]) l.push(id + ' = ' + (known(id, state.several[id]).map(r => short(id, r)).join(', ') || tr('r_none'))); }
    else if (v === 'LATER') l.push(id + ' = ' + tr('r_later'));
    else if (v && v !== 'MORE') { const c = image(id); l.push(id + ' = ' + v + (c ? suffix(id, c) : '')); }
    if (like.length) l.push(id + ' ? ' + tr('r_like') + ' ' + like.map(r => short(id, r)).join(', '));
    if (idea) l.push(id + ' ? ' + idea);
    else if (v === 'MORE') l.push(id + ' ? ' + tr('r_more'));
    // Refusals only help to steer a new search: without one, they do not go out.
    const refused = known(id, state.discarded[id]);
    if (asks && refused.length) l.push(id + ' x ' + refused.map(r => short(id, r)).join(', '));
  }
  const n = new Date(), loc = lang === 'fr' ? 'fr-FR' : 'en-GB', date = n.toLocaleDateString(loc) + ' ' + n.toLocaleTimeString(loc, {hour: '2-digit', minute: '2-digit'});
  // The header says where these choices come from: pasted into the conversation of another
  // project, they would be applied to the wrong images.
  $('#summary').value = l.length ? ['# ' + tr('r_board') + ' ' + data.board + ' — ' + data.title, '# ' + tr('r_folder') + ' ' + data.folder + ' · ' + date].concat(l).map(flat).join('\n') : '';
  const touched = slots.filter(s => state.choice[s.id] || state.several[s.id] || state.ideas[s.id] || (state.like[s.id] || []).length).length;
  $('#copy').disabled = !l.length;
  $('#copy').textContent = tr(innerWidth < 1100 ? 'copy_short' : 'copy') + (touched ? ' (' + touched + ')' : '');
}

// ---------- mouse ----------
document.addEventListener('click', e => {
  const n = e.target.closest('.card'), id = state.current;
  if (n) {
    const c = byRef[n.dataset.ref];
    if (e.target.closest('.restore')) restore(id, c);
    else if (e.target.closest('.discard')) { trying = null; discard(id, c); }
    else if (e.target.closest('.enlarge')) openViewer(c);
    else if (e.target.closest('.like')) likeThis(id, c);
    else if (!n.closest('.fold') && e.detail < 2) choose(id, c);  // a double click does not undo what the click did
  }
  const s = e.target.closest('#slots .slot');
  if (s) go(s.dataset.slot);
  if (!e.target.closest('.bubble, #none, #help-button')) closeBubbles();
  // A button clicked with the mouse would keep Enter and Space for itself; reached with Tab, it keeps them.
  const b = e.target.closest('button');
  if (b && e.detail) b.blur();
});
// Hovering an image tries it in place.
$('#grids').addEventListener('pointerover', e => {
  const n = e.target.closest('#grids > .grid > .card');
  if (n && e.pointerType === 'mouse' && !dragged) tryOn(n.dataset.ref);
});
$('#grids').addEventListener('pointerleave', () => { if (!dragged) tryOn(null); });
$('#preview').addEventListener('click', () => { const c = image(state.current); if (c) openViewer(c); });

function bubble(id, button) {
  const b = $(id), on = !b.classList.contains('on');
  closeBubbles();
  if (!on) return;
  b.classList.add('on');
  const r = button.getBoundingClientRect();
  b.style.left = clamp(r.left, 8, innerWidth - b.offsetWidth - 8) + 'px';
  b.style.top = (r.bottom + b.offsetHeight + 8 < innerHeight ? r.bottom + 5 : r.top - b.offsetHeight - 5) + 'px';
}
function closeBubbles() { $$('.bubble').forEach(b => b.classList.remove('on')); }
$('#none').addEventListener('click', e => bubble('#menu', e.currentTarget));
$('#help-button').addEventListener('click', e => bubble('#help', e.currentTarget));
$$('#menu button').forEach(b => b.addEventListener('click', () => {
  const id = state.current, v = b.dataset.v;
  closeBubbles();
  act(() => {
    if (state.choice[id] === v) { delete state.choice[id]; return; }
    state.choice[id] = v;
    if (v === 'NONE') delete state.several[id];
    if (v === 'MORE') noteSeen(id); else { delete state.ideas[id]; delete state.like[id]; }
  });
}));
$('#idea').addEventListener('input', e => {
  const id = state.current, v = e.target.value.trim();
  if (v) { state.ideas[id] = v; noteSeen(id); } else delete state.ideas[id];
  save(); write(); renderSlots(); renderScene();
});
$('#idea').addEventListener('keydown', e => { if (e.key === 'Enter') { closeBubbles(); e.target.blur(); } });
$('#next').addEventListener('click', nextSlot);
$$('#filter button').forEach(b => b.addEventListener('click', () => { state.filter = b.dataset.k; save(); render(); }));
$('#lang').addEventListener('click', () => { lang = lang === 'fr' ? 'en' : 'fr'; store(':lang', lang); built.clear(); translate(); render(); });
$('#copy').addEventListener('click', () => {
  write();
  const t = $('#summary'), done = () => toast(tr('copied', {title: data.title}), false);
  const fallback = () => { t.select(); document.execCommand('copy'); done(); };
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t.value).then(done, fallback); else fallback();
});
$('#clear').addEventListener('click', () => act(() => {
  Object.assign(state, {choice: {}, ideas: {}, seen: {}, crops: {}, discarded: {}, restored: {}, like: {}, formats: {}, several: {}});
}, tr('cleared')));
$('#toast button').addEventListener('click', undo);

// Drag an image, from the wall or from another slot, onto the slot wanted.
document.addEventListener('dragstart', e => {
  const n = e.target.closest && e.target.closest('.card'), s = e.target.closest && e.target.closest('#slots .slot');
  if (n) dragged = {ref: n.dataset.ref, from: state.current};
  else if (s && image(s.dataset.slot)) dragged = {ref: image(s.dataset.slot).ref, from: s.dataset.slot};
  else return;
  e.dataTransfer.setData('text/plain', dragged.ref);
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setDragImage((n || s).querySelector('img:not(.back)'), 30, 30);
  document.body.classList.add('dragging');
});
const targetOf = e => (dragged && e.target.closest ? e.target.closest('#slots .slot') : null);
document.addEventListener('dragover', e => {
  const s = targetOf(e), b = $('#slots').getBoundingClientRect();
  $$('#slots .over').forEach(x => { if (x !== s) x.classList.remove('over'); });
  if (dragged && e.target.closest && e.target.closest('#slots')) {
    if (e.clientY < b.top + 35) $('#slots').scrollTop -= 12;
    if (e.clientY > b.bottom - 35) $('#slots').scrollTop += 12;
  }
  if (s && s.dataset.slot !== dragged.from) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; s.classList.add('over'); }
});
document.addEventListener('drop', e => {
  const s = targetOf(e);
  if (s) { e.preventDefault(); trying = null; move(dragged.ref, dragged.from, s.dataset.slot); }
});
document.addEventListener('dragend', () => {
  dragged = null; document.body.classList.remove('dragging');
  $$('#slots .over').forEach(x => x.classList.remove('over'));
});

// ---------- large view: crop, colour ----------
let shownRef = null;
const viewing = () => $('#viewer').classList.contains('on');
const editable = s => data.edit && !s.multiple;  // a logo is neither cropped nor coloured; without Pillow nothing is
function openViewer(c) { shownRef = c.ref; $('#viewer').classList.add('on'); renderViewer(); }
function closeViewer() { $('#viewer').classList.remove('on'); shownRef = null; }
function renderViewer() {
  const s = byId[state.current], c = byRef[shownRef], k = frameOf(s, c), p = $('#stage'), r = s.frame ? pageRatio(s) : ratio(s, k);
  const d = picture(s, c, true);
  p.style.width = Math.min(innerWidth - 28, (innerHeight - 118) * r) + 'px';
  p.replaceChildren(d);
  // A small image in a slide is adjusted from close up: the slide grows around it.
  const g = s.frame ? Math.max(1, Math.min(0.55 / k.w, 0.75 / k.h)) : 1, to = (a, l) => clamp(0.5 - (a + l / 2) * g, 1 - g, 0) * 100 + '%';
  if (g > 1.15) d.style.transform = 'translate(' + to(k.x, k.w) + ',' + to(k.y, k.h) + ') scale(' + g + ')';
  viewerSettings(s, c);
  $('#v-choose').textContent = tr(taken(s.id, c) ? (s.multiple ? 'kept_one' : 'chosen') : s.multiple ? 'keep' : 'choose');
  $('#fit').hidden = !!s.places;
  $('#viewer').classList.toggle('simple', !editable(s));
  $('#format').hidden = !!s.frame; $('#format').value = String(state.formats[s.id] || '');
  const l = $('#caption');
  l.replaceChildren([c.title, c.note, c.author, c.source, c.licence, data.usage && c.usage ? tr('u_' + c.usage) : ''].filter(Boolean).join(' · ') + ' ');
  if (/^https?:\/\/[^\s<>[\]\\|"`]+$/i.test(c.page || '')) l.append(Object.assign(el('a', '', tr('origin')), {href: c.page, target: '_blank', rel: 'noopener'}));
}
function viewerSettings(s, c) {
  const f = view(s, c);
  $('#zoom').value = f.whole ? 1 : f.z;
  $$('#fit button').forEach(b => b.classList.toggle('on', (b.dataset.whole === '1') === f.whole));
  $$('#tints [data-c]').forEach(b => b.classList.toggle('on', b.dataset.c === f.tint));
  $('#tints .free').classList.toggle('on', f.tint[0] === '#');
}
let pull = null, before = null, wheel;
function begin() { if (before === null) before = JSON.stringify(state); }
function recrop(more) {
  const s = byId[state.current], c = byRef[shownRef];
  adjust(s.id, c, more);
  setImage($('#stage .frame img'), s, c);
  viewerSettings(s, c);
}
// Adjusting an image chooses it: nobody crops an image they do not want.
function finish() {
  if (before === null) return;
  past.push(before); before = null;
  forgetRequest(state.current); state.choice[state.current] = short(state.current, shownRef);
  save(); render();
}
$('#stage').addEventListener('pointerdown', e => {
  const k = e.target.closest('.frame');
  if (!k || e.button || !editable(byId[state.current])) return;
  const f = view(byId[state.current], byRef[shownRef]);
  if (f.whole) return;
  pull = {x: e.clientX, y: e.clientY, f, b: k.getBoundingClientRect()};
  k.setPointerCapture(e.pointerId); k.classList.add('grabbed');
});
$('#stage').addEventListener('pointermove', e => {
  if (!pull || Math.abs(e.clientX - pull.x) + Math.abs(e.clientY - pull.y) < 3) return;
  const {f, b} = pull;
  begin();
  recrop({cx: clamp(f.l - (e.clientX - pull.x) / b.width * f.w, 0, 100 - f.w) + f.w / 2, cy: clamp(f.t - (e.clientY - pull.y) / b.height * f.h, 0, 100 - f.h) + f.h / 2});
});
for (const ev of ['pointerup', 'pointercancel']) $('#stage').addEventListener(ev, () => {
  if (!pull) return;
  pull = null; $$('#stage .grabbed').forEach(x => x.classList.remove('grabbed')); finish();
});
$('#stage').addEventListener('wheel', e => {
  if (!e.target.closest('.frame') || !editable(byId[state.current])) return;
  e.preventDefault(); begin();
  const f = view(byId[state.current], byRef[shownRef]);
  recrop({z: clamp((f.whole ? 1 : f.z) * (e.deltaY < 0 ? 1.07 : 1 / 1.07), 1, 5), whole: false});
  clearTimeout(wheel); wheel = setTimeout(finish, 350);
}, {passive: false});
$('#zoom').addEventListener('input', e => { begin(); recrop({z: +e.target.value, whole: false}); });
$('#zoom').addEventListener('change', finish);
$$('#fit button').forEach(b => b.addEventListener('click', () => { begin(); recrop({whole: b.dataset.whole === '1'}); finish(); }));
for (const [t, cls] of [['', 'colours'], ['bw', 'bw']].concat(Object.keys(data.colours).map(n => [n, '']))) {
  const b = Object.assign(el('button', 'swatch ' + cls), {type: 'button'});
  b.dataset.c = t;
  if (data.colours[t]) b.style.background = data.colours[t];
  b.addEventListener('click', () => { begin(); recrop({tint: t}); finish(); });
  $('#tints').append(b);
}
const free = el('label', 'swatch free', '+'), colour = Object.assign(el('input'), {type: 'color', value: '#7A5CC4'});
free.dataset.tt = 'c_other'; free.append(colour); $('#tints').append(free);
colour.addEventListener('input', () => { begin(); recrop({tint: colour.value}); });
colour.addEventListener('change', finish);
for (const [v, t, key] of [['', '', 'f_origin'], [16 / 9, '16:9'], [4 / 3, '4:3'], [1, '', 'f_square'], [3 / 4, '', 'f_portrait']]) {
  const o = Object.assign(el('option', '', t), {value: String(v)});
  if (key) o.dataset.f = key;
  $('#format').append(o);
}
$('#format').addEventListener('change', e => { begin(); state.formats = Object.assign({}, state.formats, {[state.current]: +e.target.value || undefined}); finish(); });
$('#adjust').addEventListener('click', () => { const c = image(state.current); if (c) openViewer(c); });
$('#v-choose').addEventListener('click', () => { const c = byRef[shownRef]; if (!taken(state.current, c) || byId[state.current].multiple) choose(state.current, c); closeViewer(); });
$('#v-close').addEventListener('click', closeViewer);
$('#v-prev').addEventListener('click', () => neighbour(-1));
$('#v-next').addEventListener('click', () => neighbour(1));

// ---------- keyboard ----------
function neighbour(step) {
  const l = cards(), g = image(state.current), ref = viewing() ? shownRef : trying || (g && g.ref);
  if (!l.length) return;
  const i = l.findIndex(n => n.dataset.ref === ref), n = l[i < 0 ? 0 : clamp(i + step, 0, l.length - 1)];
  if (viewing()) { shownRef = n.dataset.ref; renderViewer(); }
  tryOn(n.dataset.ref, true);
}
document.addEventListener('keydown', e => {
  if (e.ctrlKey && e.key.toLowerCase() === 'z' && e.target.id !== 'idea') { e.preventDefault(); undo(); return; }
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key === 'Escape') { if (viewing()) closeViewer(); else if ($('.bubble.on')) closeBubbles(); else tryOn(null); if (e.target.blur) e.target.blur(); return; }
  if (e.target.id === 'idea' || e.target.tagName === 'SELECT') return;
  if (e.target.tagName === 'BUTTON' && (e.key === 'Enter' || e.key === ' ')) return;
  const id = state.current, i = slots.findIndex(s => s.id === id), c = byRef[viewing() ? shownRef : trying] || image(id);
  const slot = step => { if (slots[i + step]) { closeViewer(); go(slots[i + step].id); } };
  const take = () => { if (c && (!taken(id, c) || byId[id].multiple)) choose(id, c); };
  const gesture = {
    arrowright: () => neighbour(1), arrowleft: () => neighbour(-1), arrowdown: () => slot(1), arrowup: () => slot(-1),
    enter: () => { take(); closeViewer(); }, p: take, u: undo,
    x: () => {
      if (!c) return;
      const ref = discard(id, c);
      trying = null;
      if (viewing()) { if (ref) { shownRef = ref; renderViewer(); } else closeViewer(); }
      tryOn(ref || null, true);
    },
    ' ': () => { if (viewing()) closeViewer(); else if (c) openViewer(c); },
  }[e.key.toLowerCase()];
  if (!gesture) return;
  e.preventDefault(); gesture();
});

document.body.classList.toggle('single', slots.length < 2);  // nothing to list
let resizing;
addEventListener('resize', () => { clearTimeout(resizing); resizing = setTimeout(render, 120); });
translate();
render();
$('#slots .current').scrollIntoView({block: 'nearest'});
save();
document.documentElement.dataset.ready = '1';
