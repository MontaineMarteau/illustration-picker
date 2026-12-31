#!/usr/bin/env python3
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

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402
import slides  # noqa: E402
from files import (  # noqa: E402
    inside,
    read_file,
    slug,  # noqa: E402
    write_file,
)
from images import has_pillow, image_info, shown_size, thumbnail  # noqa: E402
from licences import kind_of, usage_of  # noqa: E402
from messages import board_texts, reason, say, set_lang, setup_console  # noqa: E402
from rules import RASTER, clean, crop_ok, slot_ok, tint_ok, web_link  # noqa: E402

PAGE = Path(__file__).resolve().parent / "board"
# The user chooses among everything that was found. An agent that sets images aside by taste
# chooses in their place: it has happened, with two images out of three.
HIDES = re.compile(
    r"\s*((unsuitable|off[ -]topic|quality|rights|brand|duplicate|inadaptée?|hors[ -]sujet|qualité|droits|marque|doublon)\b"
    r"|(refused|refusée)\s*:\s*\S)",
    re.I,
)
ENOUGH = 12  # with fewer images than this in a slot, after setting many aside, the search is to be done again
LAST = 10**6  # the rank of a slot that the caller's content does not place


def md5_of(path: Path, root: Path) -> str | None:
    """Fingerprint of a file of the project; None for a link, a folder or an unreadable file."""
    try:
        return hashlib.md5(read_file(path, root), usedforsecurity=False).hexdigest()
    except OSError:
        return None


def link(path: Path | str, base: Path) -> str:
    """Relative when possible, so that the folder can move; else a file address."""
    path = Path(path).resolve()
    try:
        return quote(path.relative_to(base.resolve()).as_posix())
    except ValueError:
        return path.as_uri()


def rank(c: dict) -> int:
    """The number of a candidate grows with the searches: it dates the image."""
    m = re.match(r"\d+", str(c.get("file", "")))
    return int(m.group()) if m else 0


def already_kept(dest: Path) -> dict[str, dict]:
    """What is already recorded: {slot: image, crop and colour chosen for it}. Old entries have
    no "candidate": it is found by its content, the file being a copy."""
    try:
        credits = settings.fmt().read_credits(dest)
    except settings.CreditsError:  # credits.json written by another tool: the board starts empty
        return {}
    out: dict[str, dict] = {}
    base, limit = settings.candidates_dir(dest)
    for name, v in credits.items():
        slot = v.get("slot", "") if isinstance(v, dict) else ""
        candidate = v.get("candidate") if slot else None
        if slot and not candidate:
            kept, folder = inside(dest, name, flat=True, root=dest), inside(base, slug(slot), root=limit)
            mark = md5_of(kept, dest) if kept and folder and folder.is_dir() else None
            candidate = next((p.name for p in folder.iterdir() if md5_of(p, limit) == mark), None) if mark else None
        if not candidate:
            continue
        if slot in out:
            out[slot]["list"].append(candidate)
        else:
            out[slot] = {
                "f": candidate,
                "list": [candidate],
                "crop": crop_ok(v.get("crop")),
                "whole": v.get("whole") is True,
                "tint": v.get("tint") if tint_ok(v.get("tint")) else "",
            }
    return out


def assumed_frame(slot: str) -> dict:
    """Where the image goes when nothing says it: the right half on a cover."""
    cover = settings.get()["cover_slots"]
    if cover and re.match(cover, slot, re.I):
        return {"x": 0.54, "y": 0, "w": 0.46, "h": 1}
    return {"x": 0.55, "y": 0.25, "w": 0.39, "h": 0.6}


def frame_of(d: dict, deck: dict | None, in_slides: bool) -> tuple[dict | None, Path | None]:
    """The slide of a record: its picture, and the frame of the illustration."""
    if not in_slides or d.get("multiple"):
        return None, None
    slot, deck = d["slot"], deck or {}
    n = slides.slide_of(slot)
    frame = dict(d.get("frame") or {}) or deck.get("frames", {}).get(slug(slot).lower()) or deck.get("largest", {}).get(str(n))
    n = (frame or {}).get("slide") or deck.get("slides", {}).get(slot) or n
    if not frame or "x" not in frame:
        frame = assumed_frame(slot)
    picture = Path(deck["folder"]) / ("s%02d.jpg" % n) if deck and n else None
    frame = {k: frame.get(k) for k in ("x", "y", "w", "h", "whole", "round")}
    return frame, picture if picture and picture.exists() else None


def places_of(d: dict, dest: Path, base: Path) -> list[dict]:
    """Where the same image appears on a web page, each place with its own format."""
    out = []
    for p in d.get("places") or []:
        shot = inside(dest, p.get("image"), root=dest)
        try:
            w, h = shown_size(read_file(shot, dest)) if shot else (0, 0)
        except OSError:
            continue
        if w and h:
            out.append({"title": p.get("title", ""), "img": link(shot, base), "ratio": w / h, "frame": p["frame"]})
    return out


@dataclass
class Board:
    """What every slot of one board needs to be read."""

    dest: Path
    base: Path  # the candidates and the page
    limit: Path  # the folder no candidate may leave through a link
    deck: dict | None
    content: dict
    kept: dict
    thumbs: Path | None  # None without Pillow: the originals are shown
    pool: ThreadPoolExecutor

    def candidate(self, folder: str, c: dict, recommended: list) -> dict | None:
        """What the page shows of one candidate; None for a file that is not a web image."""
        path = inside(self.base / folder, c.get("file"), flat=True, root=self.limit)
        try:
            data = read_file(path, self.limit) if path else b""
        except OSError:
            return None
        if image_info(data)[0] not in RASTER:
            return None  # an SVG or another format under an image name, from a project folder
        w, h = shown_size(data)
        src = "%s/%s" % (quote(folder), quote(c["file"]))
        mini = self.thumbs / ("%s.jpg" % hashlib.md5(data, usedforsecurity=False).hexdigest()) if self.thumbs else None
        why = c.get("reason")
        return dict(
            {k: clean(c.get(k)) for k in ("title", "note", "source", "author", "licence", "concept")},
            page=web_link(c.get("page")),
            f=c["file"],
            src=src,
            mini=link(mini, self.base) if mini and thumbnail(data, mini, settings.cache_root()) else src,
            w=w or c.get("width") or 4,
            h=h or c.get("height") or 3,
            n=rank(c),
            kind=kind_of(c),
            usage=usage_of(c),
            rec=c["file"] in recommended,
            reason=why if isinstance(why, str) else "",
        )

    def read(self, folder: str, lot: list | None, recommended: list) -> list[dict]:
        return [x for x in self.pool.map(lambda c: self.candidate(folder, c, recommended), lot or []) if x]

    def slot(self, f: Path, d: dict) -> tuple[dict | None, int]:
        """The slot of a record for the page, and the number of images set aside but shown."""
        recommended = d.get("recommended") or []
        cands = self.read(f.stem, d.get("candidates"), recommended)
        names = {c["f"] for c in cands}
        aside = [c for c in self.read(f.stem, d.get("discarded"), recommended) if c["f"] not in names]
        discarded = [c for c in aside if HIDES.match(c["reason"])]
        shown_anyway = [dict(c, last=True) for c in aside if not HIDES.match(c["reason"])]
        cands += shown_anyway
        if len(cands) < ENOUGH and len(discarded) > len(cands):
            say("too_few", slot=d["slot"], n=len(cands), k=len(discarded))
        if not cands and not discarded:
            return None, 0
        places, text = places_of(d, self.dest, self.base), self.content.get(d["slot"], {})
        if places:
            frame, img = places[0]["frame"], places[0]["img"]
        else:
            frame, picture = frame_of(d, self.deck, bool(self.deck or self.content))
            img = link(picture, self.base) if picture else None
        return {
            "id": d["slot"],
            "title": text.get("title") or d.get("title", ""),
            "subtitle": text.get("subtitle", ""),
            "what": d.get("what", ""),
            "ratio": places[0]["ratio"] if places else None,
            "places": places or None,
            "multiple": bool(d.get("multiple")),
            "frame": frame,
            "img": img,
            "cands": cands,
            "discarded": discarded,
            "kept": self.kept.get(d["slot"]),
        }, len(shown_anyway)


def render(data: dict, title: str) -> str:
    """The page: the template filled in one pass, so that a title or a folder holding
    "{{DATA}}" is never read again as a place to fill."""
    values = {
        "TITLE": html.escape(title),
        "FOLDER": html.escape(data["folder"]),
        "CSS": (PAGE / "board.css").read_text(encoding="utf-8"),
        "JS": (PAGE / "board.js").read_text(encoding="utf-8"),
        "DATA": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"),
    }
    return re.sub(
        r"\{\{(TITLE|FOLDER|CSS|JS|DATA)\}\}", lambda m: values[m.group(1)], (PAGE / "board.html").read_text(encoding="utf-8")
    )


def build(
    dest: Path | str, title: str = "", deck: dict | None = None, content: dict | None = None, anew: bool = False
) -> tuple[Path | None, int, int]:
    """Write the board. Returns (file, number of slots, number of images), the file being None
    when there is nothing to show.

    deck     what slides.prepare() returned;
    content  {slot: {"title", "subtitle", "rank"}} written elsewhere (a lesson plan, a script):
             the slides are simulated with it, in the order of the ranks;
    anew     ask everything again, whatever is already saved.
    """
    dest = Path(dest).resolve()
    fmt, s = settings.fmt(), settings.get()
    base, limit = settings.candidates_dir(dest)
    content = content or {}
    found, skipped = fmt.records(dest)
    for f, e in skipped:
        say("record_skipped", file=clean(f.name), why=reason(e))
    pillow = has_pillow()
    if not pillow:
        say("no_pillow")
    thumbs = settings.cache_dir(dest) / "thumbs" if pillow else None
    if thumbs:
        thumbs.mkdir(parents=True, exist_ok=True)
    slots, total, shown_anyway = [], 0, 0
    with ThreadPoolExecutor(4) as pool:
        board = Board(dest, base, limit, deck, content, {} if anew else already_kept(dest), thumbs, pool)
        for f, d in found:
            if not slot_ok(d["slot"]):
                say("slot_skipped", file=clean(f.name))  # its lines would add lines to the summary
                continue
            entry, anyway = board.slot(f, d)
            if entry:
                slots.append(entry)
                total, shown_anyway = total + len(entry["cands"]), shown_anyway + anyway
    if not slots:
        say("no_record", path=base)
        return None, 0, 0
    slots.sort(key=lambda e: content.get(e["id"], {}).get("rank", LAST))  # stable: the order of the files comes second
    title = title or settings.board_id(dest)
    # Browser storage is shared by every local page: the key does not say the folder's path.
    # "#fresh" keeps the key of the boards built before the option took its name.
    where = str(base) + ("#fresh" if anew else "")
    data = {
        "title": title,
        "board": settings.board_id(dest),
        "folder": settings.shown_folder(dest),
        "key": hashlib.sha256(where.encode("utf-8")).hexdigest()[:24],
        "oldKey": where,
        "ratio": (deck or {}).get("ratio", 16 / 9),
        "lang": s["lang"],
        "text": board_texts(),
        "colours": s["colours"],
        "usage": bool(s["show_usage"]),
        "edit": pillow,
        "slots": slots,
    }
    out = base / (fmt.anew if anew else fmt.board)
    write_file(out, render(data, title), limit)
    if shown_anyway:
        say("shown_anyway", n=shown_anyway)
    return out, len(slots), total


def main(argv: list[str] | None = None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(description="Build the choice board of the illustrations")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--deck", default="", help="the .pptx to show the images in their slides (PowerPoint on Windows)")
    ap.add_argument("--title", default="", help="title of the board (default: folder name)")
    ap.add_argument("--anew", action="store_true", help="ask everything again, whatever is already saved")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    set_lang(a.lang)
    try:
        settings.get()  # settings that cannot be used are said before anything else
        deck = slides.prepare(a.dest, a.deck) if a.deck else None
        out, n_slots, n = build(a.dest, a.title, deck, anew=a.anew)
    except settings.SettingsError as e:
        say("bad_settings", why=e)
        return 2
    if not out:
        return 1
    say("board_written", slots=n_slots, n=n, file=out)
    if not a.no_open:
        try:
            webbrowser.open(out.as_uri())
        except webbrowser.Error:
            pass  # no browser here: the path is said below
        say("board_opened", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
