#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build the choice board: a local HTML page opened in the browser, one slot at a time. On the
left the slide or the page, with the image hovered in its place, and the other slots; the
rest of the screen is for the images. Clicking an image chooses it. A button copies the
choices, to paste into the conversation.

It reads the records written by find_candidates.py in <dest>/_candidates/:
  recommended  file names shown first with a star: the agent's opinion, not a filter;
  discarded    candidates set aside beforehand, folded at the bottom. "reason" starts with one of:
               unsuitable (nudity, violence, politics...), off topic, quality, rights, brand,
               duplicate, or refused: "the words of the user". Set aside for any other reason,
               a preference above all, an image is shown, after the others;
  kind         "photo" or "drawing" on a candidate, when the guess is wrong;
  title        name of the slot on the board;
  frame        {"x": .6, "y": .2, "w": .35, "h": .6, "slide": 3}, in fractions, when the deck
               does not say where the image goes;
  places       outside a deck, where the same image will appear: [{"title", "image", "frame"}],
               "image" being a screenshot under <dest>. One image to choose, shown everywhere;
  multiple     true for a set of logos or badges: several images can be kept.

With --deck, each image is tried in its real slide (see slides.py). The page lives in board/
and speaks French or English, after the browser's language; a button switches.

Usage:
    python build_board.py --dest illustrations [--deck talk.pptx] [--title "My deck"] [--no-open]
"""
import argparse
import hashlib
import json
import re
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slides as deck_slides  # noqa: E402
from common import BOARD_TEXT, clean, default_lang, inside, kind_of, read_file, say, setup_console, slug, usage_of, write_file  # noqa: E402
from images import RASTER, has_pillow, image_info, shown_size, thumbnail  # noqa: E402
from settings import FORMAT, SETTINGS, board_id, cache_dir, cache_root, natural, shown_folder  # noqa: E402

LANG = default_lang()
PAGE = Path(__file__).resolve().parent / "board"


def md5_of(path, root):
    """Fingerprint of a file of the project, None for a link, a folder or an unreadable file."""
    try:
        return hashlib.md5(read_file(path, root)).hexdigest()
    except OSError:
        return None


def link(path, base):
    """Relative when possible, so that the folder can move; else a file address."""
    path = Path(path).resolve()
    try:
        return quote(path.relative_to(Path(base).resolve()).as_posix())
    except ValueError:
        return path.as_uri()


# The user chooses among everything that was found. An agent that sets images aside by taste
# chooses in their place: it has happened, with two images out of three.
HIDES = re.compile(r"\s*((unsuitable|off[ -]topic|quality|rights|brand|duplicate|inadaptée?|hors[ -]sujet|qualité|droits|marque|doublon)\b"
                   r"|(refused|refusée)\s*:\s*\S)", re.I)
ENOUGH = 12  # with fewer images than this in a slot, after setting many aside, the search is to be done again


def rank(c):
    """The number of a candidate grows with the searches: it dates the image."""
    m = re.match(r"\d+", str(c.get("file", "")))
    return int(m.group()) if m else 0


def already_kept(dest):
    """What is already recorded: {slot: image, crop and colour chosen for it}.

    Old entries have no "candidate": it is found by its content, the file being a copy.
    """
    dest, out = Path(dest), {}
    try:
        credits = FORMAT.read_credits(dest)
    except ValueError:  # credits.json written by another tool
        return out
    for name, v in credits.items():
        slot = v.get("slot", "") if isinstance(v, dict) else ""
        if not slot:
            continue
        candidate = v.get("candidate")
        if not candidate:
            kept, folder = inside(dest, name, flat=True, root=dest), inside(dest / FORMAT.folder, slug(slot), root=dest)
            if not (kept and kept.is_file() and folder and folder.is_dir()):
                continue
            mark = md5_of(kept, dest)
            candidate = next((p.name for p in folder.iterdir() if mark and md5_of(p, dest) == mark), None)
            if not candidate:
                continue
        if slot in out:
            out[slot]["list"].append(candidate)
        else:
            out[slot] = {"f": candidate, "list": [candidate], "crop": crop_of(v.get("crop")), "whole": v.get("whole") is True,
                         "tint": tint_of(v.get("tint"))}
    return out


def tint_of(value):
    """A colour named in the settings, black and white, or #rrggbb; anything else is dropped,
    since the page builds a colour filter from it."""
    value = str(value or "")
    return value if value == "bw" or value in SETTINGS["colours"] or re.fullmatch(r"#[0-9a-fA-F]{6}", value) else ""


def crop_of(value):
    """Four numbers between 0 and 100, or nothing."""
    try:
        numbers = [float(x) for x in value]
    except (TypeError, ValueError):
        return None
    return numbers if len(numbers) == 4 and all(0 <= x <= 100 for x in numbers) else None


def web_link(value):
    """Only an http or https address becomes a link on the page."""
    value = str(value or "").strip()
    return value if re.match(r"^https?://", value, re.I) else ""


def assumed_frame(slot):
    """Where the image goes when nothing says it: the right half on a cover."""
    if SETTINGS["cover_slots"] and re.match(SETTINGS["cover_slots"], slot, re.I):
        return {"x": 0.54, "y": 0, "w": 0.46, "h": 1}
    return {"x": 0.55, "y": 0.25, "w": 0.39, "h": 0.6}


def frame_of(d, deck, in_slides):
    """The slide of a record: its picture, and the frame of the illustration."""
    if not in_slides or d.get("multiple"):
        return None, None
    slot, deck = d["slot"], deck or {}
    n = deck_slides.slide_of(slot)
    frame = dict(d.get("frame") or {}) or deck.get("frames", {}).get(slug(slot).lower()) or deck.get("largest", {}).get(str(n))
    n = (frame or {}).get("slide") or deck.get("slides", {}).get(slot) or n
    if not frame or "x" not in frame:
        frame = assumed_frame(slot)
    picture = Path(deck["folder"]) / ("s%02d.jpg" % n) if deck and n else None
    frame = {k: frame.get(k) for k in ("x", "y", "w", "h", "whole", "round")}
    return frame, picture if picture and picture.exists() else None


def places_of(d, dest, base):
    """Where the same image appears on a web page, each place with its own format."""
    out = []
    for p in d.get("places") or []:
        shot = inside(dest, p.get("image"), root=dest)
        if not shot or not shot.is_file():
            continue
        try:
            w, h = shown_size(shot, read_file(shot, dest))
        except OSError:
            continue
        if not (w and h):
            continue
        out.append({"title": p.get("title", ""), "img": link(shot, base), "ratio": w / h, "frame": p["frame"]})
    return out


def build(dest, title="", deck=None, content=None, fresh=False):
    """Write the board. Returns (file, number of slots, number of images), the file being None
    when there is nothing to show.

    deck     what slides.prepare() returned;
    content  {slot: {"title", "subtitle", "rank"}} written elsewhere, for simulated slides;
    fresh    ask everything again, whatever is already saved.
    """
    dest = Path(dest).resolve()
    base, content = dest / FORMAT.folder, content or {}
    records = list(FORMAT.records(dest))
    if not records:
        say(LANG, "no_record", path=base)
        return None, 0, 0
    kept = {} if fresh else already_kept(dest)
    pillow, minis = has_pillow(), cache_dir(dest) / "thumbs"
    if pillow:
        minis.mkdir(parents=True, exist_ok=True)
    else:
        say(LANG, "no_pillow")

    def candidate(folder, c, recommended):
        path = inside(base / folder, c.get("file"), flat=True, root=dest)
        if not path or not path.is_file():
            return None
        try:
            data = read_file(path, dest)
        except OSError:
            return None
        if image_info(data)[0] not in RASTER:
            return None  # an SVG or another format under an image name, from a project folder
        w, h = shown_size(path, data)
        mini = minis / ("%s.jpg" % hashlib.md5(data).hexdigest())
        src = "%s/%s" % (quote(folder), quote(c["file"]))
        out = {k: clean(c.get(k)) for k in ("title", "note", "source", "author", "licence", "concept")}
        out["page"] = web_link(c.get("page"))
        reason = c.get("reason")
        return dict(out, f=c["file"], src=src, mini=link(mini, base) if pillow and thumbnail(path, mini, cache_root()) else src,
                    w=w or c.get("width") or 4, h=h or c.get("height") or 3, n=rank(c), kind=kind_of(c),
                    usage=usage_of(c), rec=c["file"] in recommended, reason=reason if isinstance(reason, str) else "")

    slots, total, returned = [], 0, 0
    for f, d in records:
        if clean(d["slot"], 10 ** 6) != d["slot"]:
            continue  # a slot name on several lines, or with invisible characters, would reach the summary
        head = d.get("recommended") or []

        def read(lot):
            with ThreadPoolExecutor(4) as pool:
                return [x for x in pool.map(lambda c: candidate(f.stem, c, head), lot or []) if x]
        cands = read(d.get("candidates"))
        names = {c["f"] for c in cands}
        aside = [c for c in read(d.get("discarded")) if c["f"] not in names]
        discarded = [c for c in aside if HIDES.match(c["reason"])]
        shown_anyway = [dict(c, last=True) for c in aside if not HIDES.match(c["reason"])]
        cands, returned = cands + shown_anyway, returned + len(shown_anyway)
        if len(cands) < ENOUGH and len(discarded) > len(cands):
            say(LANG, "too_few", slot=d["slot"], n=len(cands), k=len(discarded))
        if not cands and not discarded:
            continue
        total += len(cands)
        places, text = places_of(d, dest, base), content.get(d["slot"], {})
        if places:
            frame, img = places[0]["frame"], places[0]["img"]
        else:
            frame, img = frame_of(d, deck, bool(deck or content))
            img = link(img, base) if img else None
        slots.append({"id": d["slot"], "title": text.get("title") or d.get("title", ""), "subtitle": text.get("subtitle", ""),
                      "what": d.get("what", ""), "ratio": places[0]["ratio"] if places else None, "places": places or None,
                      "multiple": bool(d.get("multiple")), "frame": frame, "img": img, "cands": cands,
                      "discarded": discarded, "kept": kept.get(d["slot"]), "_rank": text.get("rank", 10 ** 6)})
    if not slots:
        say(LANG, "no_record", path=base)
        return None, 0, 0
    slots.sort(key=lambda s: s.pop("_rank"))  # stable: the natural order of the files comes second

    out = base / (FORMAT.fresh if fresh else FORMAT.board)
    title = title or board_id(dest)
    # Browser storage is shared by every local page: the key does not say the folder's path.
    where = str(base) + ("#fresh" if fresh else "")
    texts = {lang: dict(words, **(SETTINGS["text"] if lang == (SETTINGS["lang"] or lang) else {})) for lang, words in BOARD_TEXT.items()}
    data = {"title": title, "board": board_id(dest), "folder": shown_folder(dest), "key": hashlib.sha256(where.encode("utf-8")).hexdigest()[:24], "oldKey": where,
            "ratio": (deck or {}).get("ratio", 16 / 9), "lang": SETTINGS["lang"], "text": texts, "colours": SETTINGS["colours"],
            "usage": bool(SETTINGS["show_usage"]), "edit": pillow, "slots": slots}
    escape = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")  # noqa: E731
    page = (PAGE / "board.html").read_text(encoding="utf-8")
    # One pass: a title or a folder may contain "{{DATA}}", and what is put in is never read again.
    values = {"TITLE": escape(title), "FOLDER": escape(data["folder"]),
              "CSS": (PAGE / "board.css").read_text(encoding="utf-8"),
              "JS": (PAGE / "board.js").read_text(encoding="utf-8"),
              "DATA": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")}
    page = re.sub(r"\{\{(TITLE|FOLDER|CSS|JS|DATA)\}\}", lambda m: values[m.group(1)], page)
    write_file(out, page, dest)
    if returned:
        say(LANG, "shown_anyway", n=returned)
    return out, len(slots), total


def main(argv=None):
    global LANG
    setup_console()
    ap = argparse.ArgumentParser(description="Build the choice board of the illustrations")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--deck", default="", help="the .pptx to show the images in their slides (PowerPoint on Windows)")
    ap.add_argument("--title", default="", help="title of the board (default: folder name)")
    ap.add_argument("--fresh", action="store_true", help="ask everything again, whatever is already saved")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    if a.lang:
        LANG = a.lang
    deck = deck_slides.prepare(a.dest, a.deck, lang=LANG) if a.deck else None
    out, slots, n = build(a.dest, a.title, deck, fresh=a.fresh)
    if not out:
        return 1
    say(LANG, "board_written", slots=slots, n=n, file=out)
    if not a.no_open:
        try:
            webbrowser.open(out.as_uri())
        except webbrowser.Error:
            pass
        say(LANG, "board_opened", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
