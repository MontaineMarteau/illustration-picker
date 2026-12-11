#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build the choice board: a local HTML page opened in the browser, one row per slot,
every candidate as a thumbnail. A click on a thumbnail enlarges it; "Keep" decides.
The page writes a summary at the bottom, to copy into the conversation.

It reads the records written by find_candidates.py in <dest>/_candidates/. A record
with a "recommended" key (file names) shows those first, marked "recommended": that
is the agent's opinion, not a filter. The user sees everything.

The page is in French or English, after the browser's language; a button switches.
Clicks are kept by the browser: closing the tab loses nothing.

Usage:
    python build_board.py --dest illustrations [--title "My deck"] [--no-open]
"""
import argparse
import html
import json
import subprocess
import sys
import urllib.parse
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BOARD_TEXT, board_id, default_lang, say, setup_console, slug  # noqa: E402

LANG = default_lang()

CSS = """
:root { --accent:#E6F91A; --grey:#CFD0D8; --surface:#F6F6F6; --ink:#1a1a1a; }
* { box-sizing:border-box; }
body { margin:0; padding:26px 30px 210px; background:#fff; color:var(--ink);
  font:15px/1.5 system-ui,"Segoe UI",-apple-system,sans-serif; }
h1 { font-size:21px; margin:0 0 4px; display:flex; gap:12px; align-items:baseline; }
h1 .sub { font-weight:400; color:#888; font-size:16px; }
#lang { margin-left:auto; font:600 12.5px system-ui,sans-serif; padding:4px 10px;
  border:1px solid var(--ink); background:#fff; border-radius:4px; cursor:pointer; }
.intro { color:#666; margin:0 0 22px; font-size:14px; max-width:1100px; }
.slot { border-top:2px solid var(--ink); padding:16px 0 24px; }
.slot h2 { font-size:17px; margin:0 0 2px; }
.slot h2 .n { font-weight:400; color:#888; }
.what { color:#666; font-size:14px; margin:0 0 13px; font-style:italic; }
.concept { font-weight:600; font-size:14px; margin:14px 0 7px; padding-left:9px;
  border-left:4px solid var(--accent); }
.grid { display:flex; gap:14px; flex-wrap:wrap; align-items:flex-start; }
.card { width:246px; border:2px solid var(--grey); border-radius:6px; overflow:hidden;
  background:var(--surface); transition:border-color .12s, box-shadow .12s; }
.card.taken { border-color:var(--ink); box-shadow:0 0 0 4px var(--accent); }
.card .view { height:168px; display:flex; align-items:center; justify-content:center;
  background:#fff; padding:5px; cursor:zoom-in; position:relative; }
.card .view img { max-width:100%; max-height:158px; object-fit:contain; }
.card .view .hint { position:absolute; right:6px; bottom:6px; background:rgba(0,0,0,.62);
  color:#fff; font-size:10.5px; padding:2px 6px; border-radius:3px; opacity:0;
  transition:opacity .12s; }
.card .view:hover .hint { opacity:1; }
.meta { padding:8px 10px; font-size:12px; line-height:1.42; }
.meta .t { font-weight:600; display:block; word-break:break-word; }
.meta .a { display:block; margin:3px 0 4px; }
.meta .d { color:#666; display:block; word-break:break-word; }
.badge { display:inline-block; border-radius:3px; font-size:10.5px; font-weight:600;
  padding:1px 5px; margin:0 4px 3px 0; border:1px solid var(--ink); }
.badge.rec { background:var(--accent); }
.badge.already { background:var(--ink); color:#fff; display:none; }
.card.already .badge.already { display:inline-block; }
.u-free { background:#DFF3E3; border-color:#2E7D32; color:#1B5E20; }
.u-credit { background:#E3ECFA; border-color:#2F5DA8; color:#1D3F7A; }
.u-non_commercial { background:#FFF1D6; border-color:#B26A00; color:#7A4800; }
.u-copyright { background:#FBE3E3; border-color:#A12A2A; color:#7A1A1A; }
.keep { width:100%; border:0; border-top:2px solid var(--grey); background:#fff;
  font:600 12.5px system-ui,sans-serif; padding:7px; cursor:pointer; }
.card.taken .keep { background:var(--accent); border-top-color:var(--ink); }
.decisions { margin-top:13px; padding-top:13px; border-top:1px dashed var(--grey);
  align-items:stretch; }
.tile { width:150px; min-height:120px; border:2px dashed var(--grey); border-radius:6px;
  display:flex; align-items:center; justify-content:center; text-align:center;
  padding:11px; cursor:pointer; color:#777; font-size:12.5px; background:#fff; }
.tile.taken { border-style:solid; border-color:var(--ink); box-shadow:0 0 0 4px var(--accent);
  color:var(--ink); }
.tile.later { border-style:dotted; }
.idea { width:300px; border:2px dashed var(--grey); border-radius:6px; padding:11px;
  background:#fff; }
.idea.taken { border-style:solid; border-color:var(--ink); box-shadow:0 0 0 4px var(--accent); }
.idea label { display:block; font-size:12px; color:#666; margin-bottom:5px; }
.idea input { width:100%; font:13px system-ui,sans-serif; padding:7px 8px;
  border:1px solid var(--grey); border-radius:4px; background:var(--surface); }
#loupe { position:fixed; inset:0; background:rgba(15,15,15,.93); display:none; z-index:50;
  flex-direction:column; align-items:center; justify-content:center; padding:18px; }
#loupe.on { display:flex; }
#loupe img { max-width:94vw; max-height:80vh; object-fit:contain; background:#fff; }
#loupe .bar { color:#fff; margin-top:13px; display:flex; gap:11px; align-items:center;
  font-size:13.5px; max-width:88vw; flex-wrap:wrap; justify-content:center; }
#loupe .bar span { opacity:.82; }
#loupe button, #loupe select { font:600 13.5px system-ui,sans-serif; padding:7px 15px;
  border:2px solid #fff; background:transparent; color:#fff; border-radius:4px; cursor:pointer; }
#loupe select option { color:var(--ink); }
#loupe button.prim { background:var(--accent); color:var(--ink); border-color:var(--accent); }
#bottom { position:fixed; left:0; right:0; bottom:0; background:#fff;
  border-top:2px solid var(--ink); padding:13px 30px; box-shadow:0 -6px 18px rgba(0,0,0,.09);
  z-index:40; }
#recap { width:100%; height:74px; font:13px/1.5 ui-monospace,Consolas,monospace; padding:8px;
  border:1px solid var(--grey); border-radius:4px; resize:vertical; background:var(--surface); }
button.copy { font:600 14px system-ui,sans-serif; padding:8px 16px; border:2px solid var(--ink);
  background:var(--accent); border-radius:4px; cursor:pointer; margin-top:8px; }
button.copy.light { background:#fff; margin-left:7px; }
.count { float:right; color:#666; font-size:13px; margin-top:13px; }
#filter { display:flex; align-items:center; gap:9px; margin:0 0 22px; font-size:13.5px;
  padding:9px 12px; border:2px solid var(--ink); border-radius:6px; background:var(--surface);
  width:fit-content; flex-wrap:wrap; }
#filter input { width:17px; height:17px; accent-color:var(--ink); cursor:pointer; }
#filter label { cursor:pointer; }
#filter .left { color:#666; }
#tidy { font:600 12.5px system-ui,sans-serif; padding:5px 11px; border:1px solid var(--ink);
  background:#fff; border-radius:4px; cursor:pointer; margin-left:5px; }
#tidy:hover { background:var(--accent); }
#done { display:none; padding:22px; border:2px dashed var(--grey); border-radius:6px;
  color:#666; text-align:center; }
body:not(.all).finished #done { display:block; }
body:not(.all) .slot.hide { display:none; }
"""

JS = r"""
// A script error would show only as "the button does nothing": say it at the top.
window.addEventListener('error', ev => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99;background:#8B1A1A;' +
    'color:#fff;padding:9px 13px;font:13px/1.4 ui-monospace,monospace';
  d.textContent = tr('error') + ev.message + '  (line ' + ev.lineno + ')';
  (document.body || document.documentElement).appendChild(d);
});

// Clicks survive closing the tab: a board of 100 thumbnails is not redone because
// it was closed too early. The key follows the page's own location.
const LS = 'illustration-picker:' + location.pathname;
function load(suffix, dflt) {
  try { const raw = localStorage.getItem(LS + suffix); return raw === null ? dflt : JSON.parse(raw); }
  catch (e) { return dflt; }
}
function save(suffix, value) {
  try { localStorage.setItem(LS + suffix, JSON.stringify(value)); } catch (e) {}
}

let lang = load(':lang', null) ||
  (((navigator.language || DEFAULT_LANG) + '').toLowerCase().indexOf('fr') === 0 ? 'fr' : 'en');
function tr(key, vars) {
  let s = (TEXT[lang] && TEXT[lang][key]) || TEXT.en[key] || key;
  for (const k in (vars || {})) s = s.split('{' + k + '}').join(vars[k]);
  return s;
}

const choices = Object.assign({}, load('', {}));
const ideas = Object.assign({}, load(':ideas', {}));
const seen = Object.assign({}, load(':seen', {}));
// What is already recorded comes back ticked, even on another machine or after the
// browser storage was cleared: a decision is not asked twice. A click undoes it.
for (const s of Object.keys(ALREADY)) { if (!(s in choices)) choices[s] = ALREADY[s]; }
// Asking for another search is not a decision. As soon as the search has brought new
// candidates, the slot comes back on screen instead of staying "decided".
for (const s of Object.keys(COUNTS)) {
  const asked = (choices[s] === 'MORE') || (s in ideas);
  if (asked && COUNTS[s] > (seen[s] || 0)) { delete choices[s]; delete ideas[s]; delete seen[s]; }
}

// The value goes between quotes in a selector: only quote and backslash need escaping.
function esc(v) { return String(v).replace(/["\\]/g, '\\$&'); }
function inSlot(slot) { return document.querySelectorAll('[data-slot="' + esc(slot) + '"]'); }
function ideaInput(slot) { return document.querySelector('.idea input[data-slot="' + esc(slot) + '"]'); }
function noteSeen(s) { seen[s] = COUNTS[s] || 0; save(':seen', seen); }

function take(el) {
  if (!el || !el.dataset || !el.dataset.slot) return;
  const slot = el.dataset.slot;
  if (choices[slot] === el.dataset.file) { delete choices[slot]; }
  else { choices[slot] = el.dataset.file; }
  // The decisions are exclusive: an image, another search, an idea, or no image.
  const input = ideaInput(slot);
  if (input && choices[slot]) { input.value = ''; delete ideas[slot]; }
  if (choices[slot]) noteSeen(slot);
  write();
}
function decided(s) { return (s in choices) || (s in ideas); }
// What is decided disappears only when asked: on load, when the box is ticked, or by
// the button. While the user types, nothing moves.
function tidy() {
  document.querySelectorAll('.slot').forEach(sec => sec.classList.toggle('hide', decided(sec.dataset.slot)));
}
// An image can be kept for another slot than the one it was found for: the value is
// then "SOURCE_SLOT/file". Marks are recomputed in full.
function mark() {
  document.querySelectorAll('.card').forEach(o => {
    const s = o.dataset.slot, f = o.dataset.file;
    let taken = choices[s] === f, already = ALREADY[s] === f;
    for (const k of Object.keys(choices)) { if (choices[k] === s + '/' + f) taken = true; }
    for (const k of Object.keys(ALREADY)) { if (ALREADY[k] === s + '/' + f) already = true; }
    o.classList.toggle('taken', taken);
    o.classList.toggle('already', already);
  });
  document.querySelectorAll('.tile').forEach(o => {
    o.classList.toggle('taken', choices[o.dataset.slot] === o.dataset.file);
  });
  document.querySelectorAll('.idea input').forEach(i => {
    i.closest('.idea').classList.toggle('taken', !!ideas[i.dataset.slot]);
  });
}

document.addEventListener('click', e => {
  if (!e.target.closest) return;
  const tile = e.target.closest('.tile');
  if (tile) { e.stopPropagation(); take(tile); return; }
  const k = e.target.closest('.keep');
  if (k) { e.stopPropagation(); take(k.closest('.card')); return; }
  const v = e.target.closest('.card .view');
  if (v) { show(v.closest('.card')); }
});

let shown = null;
function show(card) {
  shown = card;
  document.getElementById('big').src = card.querySelector('img').src;
  document.getElementById('caption').textContent =
    card.dataset.slot + '/' + card.dataset.file + '  ' + (card.dataset.info || '');
  const sel = document.getElementById('target');
  if (sel) sel.value = card.dataset.slot;
  document.getElementById('loupe').classList.add('on');
}
function closeLoupe() { document.getElementById('loupe').classList.remove('on'); }
function neighbour(step) {
  if (!shown) return;
  const sisters = Array.from(shown.parentElement.querySelectorAll('.card'));
  const i = sisters.indexOf(shown);
  const n = sisters[(i + step + sisters.length) % sisters.length];
  if (n) show(n);
}
function keepShown() { if (shown) { take(shown); closeLoupe(); } }
// Keep the open image for another slot, chosen in the list.
function keepElsewhere() {
  if (!shown) return;
  const target = document.getElementById('target').value;
  const source = shown.dataset.slot, file = shown.dataset.file;
  if (!target) return;
  if (target === source) { take(shown); closeLoupe(); return; }
  choices[target] = source + '/' + file;
  const input = ideaInput(target);
  if (input) { input.value = ''; delete ideas[target]; }
  noteSeen(target);
  write(); closeLoupe();
}
document.addEventListener('keydown', e => {
  if (!document.getElementById('loupe').classList.contains('on')) return;
  if (e.key === 'Escape') closeLoupe();
  if (e.key === 'ArrowRight') neighbour(1);
  if (e.key === 'ArrowLeft') neighbour(-1);
  if (e.key === 'Enter') keepShown();
});
document.getElementById('loupe').addEventListener('click', e => {
  if (e.target.id === 'loupe') closeLoupe();
});

document.querySelectorAll('.idea input').forEach(i => {
  if (ideas[i.dataset.slot]) i.value = ideas[i.dataset.slot];
  i.addEventListener('input', () => {
    const s = i.dataset.slot, v = i.value.trim();
    if (v) { ideas[s] = v; noteSeen(s); delete choices[s]; }
    else { delete ideas[s]; }
    write();
  });
});

function write() {
  // Five forms, readable as they are: an image, another search, an idea, no image, later.
  const lines = Object.keys(choices).sort().map(s => {
    if (choices[s] === 'MORE') return s + ' ? more';
    if (choices[s] === 'NONE') return s + ' = none';
    if (choices[s] === 'LATER') return s + ' = later';
    return s + ' = ' + choices[s];
  });
  const asked = Object.keys(ideas).sort().map(s => s + ' ? idea: ' + ideas[s]);
  // The header names the board: pasted in the wrong conversation, the choices would be
  // applied to the wrong folder. keep_choices.py checks it.
  const body = lines.concat(asked);
  document.getElementById('recap').value = body.length ? '# board ' + BOARD + '\n' + body.join('\n') : '';
  const n = Object.keys(choices).length + asked.length;
  document.getElementById('count').textContent = tr('count', {n: n, total: SLOTS.length});
  const left = SLOTS.filter(s => !decided(s)).length;
  document.getElementById('left').textContent = left > 0 ? tr('left', {n: left}) : tr('none_left');
  document.body.classList.toggle('finished', left <= 0);
  mark();
  save('', choices);
  save(':ideas', ideas);
}

function translate() {
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-t]').forEach(el => {
    el.textContent = tr(el.dataset.t, {n: el.dataset.n || '', c: el.dataset.c || ''});
  });
  document.querySelectorAll('[data-tp]').forEach(el => { el.placeholder = tr(el.dataset.tp); });
  document.title = TITLE + ' · ' + tr('title_suffix');
  write();
}
function switchLang() { lang = (lang === 'fr') ? 'en' : 'fr'; save(':lang', lang); translate(); }

function copySummary() {
  const t = document.getElementById('recap');
  const done = () => {
    const b = document.getElementById('copy');
    b.textContent = tr('copied');
    setTimeout(() => { b.textContent = tr('copy'); }, 1400);
  };
  const fallback = () => { t.select(); document.execCommand('copy'); done(); };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(t.value).then(done, fallback);
  } else { fallback(); }
}
function clearAll() {
  for (const k of Object.keys(choices)) delete choices[k];
  for (const k of Object.keys(ideas)) delete ideas[k];
  document.querySelectorAll('.idea input').forEach(i => { i.value = ''; });
  write();
}

const target = document.getElementById('target');
for (const s of SLOTS) {
  const o = document.createElement('option');
  o.value = s; o.textContent = s; target.appendChild(o);
}
const box = document.getElementById('only');
const keptFilter = load(':filter', null);
if (keptFilter !== null) box.checked = keptFilter;
function applyFilter() {
  document.body.classList.toggle('all', !box.checked);
  if (box.checked) tidy();
  save(':filter', box.checked);
}
box.addEventListener('change', applyFilter);
translate();
applyFilter();
tidy();
"""


def e(text):
    return html.escape(str(text or ""), quote=True)


def card(slot, c, folder, recommended):
    src = "%s/%s" % (urllib.parse.quote(folder), urllib.parse.quote(c["file"]))
    bits = [c.get("source", "")]
    if c.get("author"):
        bits.append(c["author"])
    bits.append("%d x %d" % (c.get("width", 0), c.get("height", 0)))
    if c.get("licence"):
        bits.append(c["licence"])
    info = " · ".join(b for b in bits if b)
    usage = c.get("usage", "credit")
    origin = ('<a href="%s" target="_blank" rel="noopener" data-t="origin"></a>'
              % e(c["page"])) if c.get("page") else ""
    # What the image teaches comes before its technical record: it is the criterion.
    note = '<span class="a">%s</span>' % e(c["note"]) if c.get("note") else ""
    rec = '<span class="badge rec" data-t="recommended"></span>' if recommended else ""
    return ('    <div class="card" data-slot="%s" data-file="%s" data-info="%s">\n'
            '      <div class="view"><img src="%s" loading="lazy" alt="">'
            '<span class="hint" data-t="enlarge"></span></div>\n'
            '      <div class="meta">%s<span class="badge u-%s" data-t="u_%s"></span>'
            '<span class="badge already" data-t="already"></span>'
            '<span class="t">%s</span>%s<span class="d">%s</span>%s</div>\n'
            '      <button class="keep" data-t="keep"></button>\n'
            '    </div>' % (e(slot), e(c["file"]), e(info), e(src), rec, e(usage), e(usage),
                            e(c.get("title", "")), note, e(info), origin))


def already_kept(dest):
    """Choices already recorded by keep_choices.py, to show them ticked."""
    f = Path(dest) / "credits.json"
    if not f.exists():
        return {}
    try:
        credits = json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {v["slot"]: v["candidate"] for v in credits.values()
            if isinstance(v, dict) and v.get("slot") and v.get("candidate")}


def check_js(page, base):
    """A syntax error in the JavaScript makes the board silent: let node read it first.

    Without node, the board opens all the same.
    """
    import re
    m = re.search(r"<script>(.*?)</script>", page, re.S)
    if not m:
        return True
    tmp = base / "_board_check.js"
    try:
        tmp.write_text(m.group(1), encoding="utf-8")
        r = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=25)
        if r.returncode:
            say(LANG, "board_js_broken")
            print((r.stderr or "").strip()[:400])
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        if tmp.exists():
            tmp.unlink()
    return True


def natural(path):
    """slide-2 before slide-10: numbers compare as numbers."""
    import re
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", path.stem)]


def build(dest, title="", recommended_only=False):
    base = Path(dest) / "_candidates"
    records = sorted(base.glob("*.json"), key=natural)
    if not records:
        say(LANG, "no_record", path=base)
        return None, 0, 0
    title = title or Path(dest).resolve().name
    body, counts, thumbs = [], {}, 0
    for f in records:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        cands = d.get("candidates", [])
        head = d.get("recommended") or []
        if recommended_only and head:
            cands = [c for c in cands if c["file"] in head]

        def rank(c):
            try:
                return int(str(c.get("file", "")).split("-")[0])
            except ValueError:
                return 0
        # Recommended first, then the most recent: after another search, the new
        # finds show without scrolling through what was already passed over.
        cands = ([c for n in head for c in cands if c["file"] == n]
                 + sorted([c for c in cands if c["file"] not in head], key=rank, reverse=True))
        if not cands:
            continue
        slot = d.get("slot") or f.stem
        folder = d.get("folder") or slug(slot)
        groups = []
        for c in cands:
            key = c.get("concept", "")
            for g in groups:
                if g[0] == key:
                    g[1].append(c)
                    break
            else:
                groups.append((key, [c]))
        groups.sort(key=lambda g: max(rank(c) for c in g[1]), reverse=True)
        counts[slot] = len(cands)
        body.append('  <section class="slot" data-slot="%s"><h2>%s <span class="n" '
                    'data-t="candidates" data-n="%d" data-c="%d"></span></h2>'
                    '<p class="what">%s</p>' % (e(slot), e(slot), len(cands), len(groups),
                                                e(d.get("what", ""))))
        for key, members in groups:
            if key:
                body.append('  <p class="concept">%s</p>' % e(key))
            body.append('  <div class="grid">')
            for c in members:
                body.append(card(slot, c, folder, c["file"] in head))
                thumbs += 1
            body.append("  </div>")
        body.append(
            '  <div class="grid decisions">'
            '<div class="tile" data-slot="%(s)s" data-file="MORE" data-t="more"></div>'
            '<div class="idea"><label data-t="idea_label"></label>'
            '<input data-slot="%(s)s" spellcheck="false" data-tp="idea_placeholder"></div>'
            '<div class="tile" data-slot="%(s)s" data-file="NONE" data-t="none"></div>'
            '<div class="tile later" data-slot="%(s)s" data-file="LATER" data-t="later"></div>'
            '</div>' % {"s": e(slot)})
        body.append("  </section>")

    page = """<!doctype html>
<html lang="%(lang)s"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title><style>%(css)s</style></head><body>
<h1>%(title)s <span class="sub" data-t="title_suffix"></span>
  <button id="lang" type="button" onclick="switchLang()" data-t="switch"></button></h1>
<p class="intro" data-t="intro"></p>
<div id="filter">
  <input type="checkbox" id="only" checked>
  <label for="only" data-t="filter"></label>
  <span class="left" id="left"></span>
  <button type="button" id="tidy" onclick="tidy()" data-t="tidy"></button>
</div>
<div id="done" data-t="all_done"></div>
%(body)s
<div id="loupe">
  <img id="big" src="" alt="">
  <div class="bar">
    <button type="button" onclick="neighbour(-1)">&larr;</button>
    <button type="button" onclick="neighbour(1)">&rarr;</button>
    <button type="button" class="prim" onclick="keepShown()" data-t="keep_this"></button>
    <select id="target"></select>
    <button type="button" onclick="keepElsewhere()" data-t="keep_for"></button>
    <button type="button" onclick="closeLoupe()" data-t="close"></button>
    <span id="caption"></span>
  </div>
</div>
<div id="bottom">
  <span class="count" id="count"></span>
  <textarea id="recap" spellcheck="false"></textarea>
  <button type="button" class="copy" id="copy" onclick="copySummary()" data-t="copy"></button>
  <button type="button" class="copy light" onclick="clearAll()" data-t="clear"></button>
</div>
<script>const TEXT = %(text)s; const DEFAULT_LANG = %(dlang)s; const TITLE = %(jtitle)s;
const BOARD = %(board)s; const ALREADY = %(already)s; const COUNTS = %(counts)s;
const SLOTS = %(slots)s;
%(js)s</script>
</body></html>
""" % {"lang": LANG, "title": e(title), "css": CSS, "body": "\n".join(body),
       "text": _json(BOARD_TEXT), "dlang": _json(LANG), "jtitle": _json(title),
       "board": _json(board_id(dest)), "already": _json(already_kept(dest)),
       "counts": _json(counts), "slots": _json(list(counts)), "js": JS}

    out = base / "board.html"
    out.write_text(page, encoding="utf-8")
    check_js(page, base)
    return out, len(counts), thumbs


def _json(value):
    # "</" would close the <script> element inside a string.
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def main(argv=None):
    global LANG
    setup_console()
    ap = argparse.ArgumentParser(description="Build the choice board of the illustrations")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--title", default="", help="title of the board (default: folder name)")
    ap.add_argument("--recommended-only", action="store_true",
                    help="show only the recommended candidates, when there are too many")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    if a.lang:
        LANG = a.lang
    out, slots, thumbs = build(a.dest, a.title, a.recommended_only)
    if not out:
        return 1
    say(LANG, "board_written", slots=slots, n=thumbs, file=out)
    if not a.no_open:
        try:
            webbrowser.open(out.resolve().as_uri())
        except webbrowser.Error:
            pass
        say(LANG, "board_opened", file=out.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
