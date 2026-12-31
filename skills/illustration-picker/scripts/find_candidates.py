#!/usr/bin/env python3
"""
Collect candidate illustrations for one slot (a slide, a document section, a block of a web
page) from several sources, for the choice board (build_board.py).

The script does not judge. It fetches, drops obvious noise (logos, thumbnails, duplicates,
banners) and records what it knows about each image, licence included. The choice is made
by eye on the board, by the user.

The sources, all optional and cumulative, are listed by --sources and described in sources.py:
web pages found by the agent's web search, Wikimedia Commons, Openverse, two museums, xkcd,
Unsplash and Pixabay (with a free key of your own).

Usage:
    python find_candidates.py --dest illustrations --slot slide-3 \\
        --what "only the survivors are visible" --concept "the plane with bullet holes" \\
        --commons "survivorship bias" --xkcd "survivorship"
    python find_candidates.py --sources

Output: <dest>/_candidates/<slot>/NN-<source>.<ext> and <dest>/_candidates/<slot>.json.
A new run adds to what is there: numbering goes on, the record merges.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402
from files import (  # noqa: E402
    read_file,
    slug,  # noqa: E402
    write_file,
)
from images import image_info  # noqa: E402
from licences import usage_of  # noqa: E402
from messages import reason, say, set_lang, setup_console, t  # noqa: E402
from net import fetch, hint_once  # noqa: E402
from rules import MAX_PIXELS, RASTER, clean, slot_ok  # noqa: E402
from sources import MIN_WIDTH, SOURCES, sources_status  # noqa: E402

MIN_BYTES = 15000  # a photo lighter than this is a thumbnail
MIN_BYTES_DRAWING = 4000  # a flat drawing is light, even 1280 px wide
MIN_WIDTH_STRIP = 280  # an xkcd strip is small and often very long
MAX_WIDE = 4  # wider than high by more than this is a banner
MAX_TALL = 3  # higher than wide by more than this is a column


def interleave(cands: list[dict]) -> list[dict]:
    """One candidate of each source in turn: with --keep, the first source asked would
    otherwise fill the whole quota and the others would never show."""
    queues: dict[str, list[dict]] = {}
    for c in cands:
        queues.setdefault(c["source"], []).append(c)
    out = []
    while any(queues.values()):
        for q in queues.values():
            if q:
                out.append(q.pop(0))
    return out


def worth_keeping(c: dict, data: bytes) -> tuple[str, int, int] | None:
    """(kind, width, height) of a download that can be an illustration, else None: an error
    page, an SVG (it can carry a script), a decompression bomb, a thumbnail, a banner."""
    kind, w, h = image_info(data)
    if kind not in RASTER or w * h > MAX_PIXELS:
        return None
    if len(data) < (MIN_BYTES_DRAWING if c.get("kind") == "drawing" else MIN_BYTES):
        return None
    strip = c["source"] == "xkcd"
    if w < (MIN_WIDTH_STRIP if strip else MIN_WIDTH):
        return None
    if h and not strip and (w / h > MAX_WIDE or h / w > MAX_TALL):
        return None
    return kind, w, h


def collect(cands: list[dict], folder: Path, keep: int = 24, root: Path | None = None) -> list[dict]:
    """Download, filter and number the candidates; runs stack, nothing is overwritten."""
    root = root or folder
    folder.mkdir(parents=True, exist_ok=True)
    seen, numbers = set(), [0]
    for p in folder.glob("[0-9]*-*"):
        numbers.append(int(re.match(r"\d+", p.name).group()))
        try:
            seen.add(hashlib.md5(read_file(p, root), usedforsecurity=False).hexdigest())
        except OSError:
            pass  # a link or an unreadable file: it is not a candidate of ours
    n, kept, failed = max(numbers), [], Counter()
    for c in cands:
        if len(kept) >= keep:
            break
        try:
            data = fetch(c["url"], timeout=30)
        except Exception as e:  # one image that cannot be downloaded does not stop the others
            hint_once(e)
            failed[reason(e)] += 1
            continue
        shape = worth_keeping(c, data)
        digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
        if not shape or digest in seen:
            continue
        seen.add(digest)
        (kind, w, h), n = shape, n + 1
        name = "%02d-%s.%s" % (n, c["source"], kind)
        write_file(folder / name, data, root)
        c = dict(
            {k: clean(v, 300) if isinstance(v, str) and k != "url" else v for k, v in c.items()},
            file=name,
            width=w,
            height=h,
            bytes=len(data),
        )
        c["usage"] = usage_of(c)
        kept.append(c)
        print("  %-18s %5d x %-5d %-9s %s" % (name, w, h, c["source"], c.get("title", "")[:45]))
    if failed:
        say("downloads_failed", n=sum(failed.values()), why=", ".join("%s × %d" % x for x in failed.most_common()))
    return kept


def gather(dest: Path | str, slot: str, cands: list[dict], what: str = "", concept: str = "", keep: int = 24) -> list[dict]:
    """Download the candidates found and add them to the record of the slot. What the record
    already holds (recommendations, images set aside, frame) survives a new run."""
    fmt = settings.fmt()
    base, limit = settings.candidates_dir(dest)
    path = base / (slug(slot) + ".json")
    old = fmt.read_record(path, limit) if path.exists() else {}
    if concept:
        cands = [dict(c, concept=concept) for c in cands]
    say("downloading", slot=slot, n=len(cands))
    kept = collect(interleave(cands), base / slug(slot), keep, root=limit)
    record = dict(
        old,
        slot=slot,
        what=what or old.get("what", ""),
        recommended=old.get("recommended", []),
        candidates=old.get("candidates", []) + kept,
    )
    fmt.write_record(path, record, limit)
    say("added", n=len(kept), total=len(record["candidates"]), file=path)
    return kept


def main(argv: list[str] | None = None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(description="Collect candidate illustrations for one slot")
    ap.add_argument("--sources", action="store_true", help="say which sources are open, then exit")
    ap.add_argument("--dest", help="folder where the chosen images will go")
    ap.add_argument("--slot", help="name of the place that needs an image, e.g. slide-3")
    ap.add_argument("--what", default="", help="what the image must teach, shown on the board")
    ap.add_argument("--concept", default="", help='the idea searched in this run, e.g. "the sieve"; runs stack')
    for s in SOURCES:
        ap.add_argument(
            s.flag, nargs="*" if s.flag == "--pages" else None, default=[] if s.flag == "--pages" else "", help=s.help
        )
    ap.add_argument("--keep", type=int, default=24, help="maximum candidates kept in this run")
    ap.add_argument("--lang", choices=("fr", "en"), help="language of the messages")
    a = ap.parse_args(argv)
    set_lang(a.lang)
    try:
        settings.get()  # settings that cannot be used are said before anything else
        if a.sources:
            sources_status()
            return 0
        if not (a.slot and a.dest):
            ap.error(t("need_slot"))
        if not slot_ok(a.slot):
            say("bad_slot", slot=a.slot)
            return 2
        cands = [c for s in SOURCES if getattr(a, s.name) for c in s.find(getattr(a, s.name))]
        if not cands:
            say("nothing")
            return 1
        gather(a.dest, a.slot, cands, a.what, a.concept, a.keep)
    except settings.SettingsError as e:
        say("bad_settings", why=e)
        return 2
    except (settings.RecordError, OSError) as e:  # the record of the slot is not ours: it is never replaced
        say("bad_record", why=reason(e))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
