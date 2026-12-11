#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Record the images chosen on the board: copy each one next to the work, write its
credit and licence, and list what is still to search.

Reads the summary copied from the board, saved as <dest>/_candidates/summary.txt
(or given by --summary), or pairs given by --choice. The summary has five forms:

    # board <name>              header, checked against --dest before anything is written
    SLOT = 03-commons.jpg       keep this candidate
    SLOT = OTHER/07-page.png    keep a candidate found for another slot
    SLOT = none                 no image for this slot
    SLOT = later                decide later
    SLOT ? more                 search again, other words and other sources
    SLOT ? idea: an hourglass   search again for this idea

For each image kept: a copy <dest>/<slot>.<ext>, its entry in <dest>/credits.json
(credit line, licence, usage, origin) and a line in <dest>/SOURCES.md. Credits are
never written by hand: that is how they get lost. Unsplash is notified of the photos
kept, as its guidelines ask. Nothing is overwritten without --redo.

Usage:
    python keep_choices.py --dest illustrations
    python keep_choices.py --dest illustrations --choice "slide-3=02-commons.jpg"
"""
import argparse
import json
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (USAGE_LABELS, board_id, credit_line, default_lang, say,  # noqa: E402
                    setup_console, slug, t, usage_of)

LANG = default_lang()
LINE = re.compile(r"^\s*(?P<slot>[^=?#][^=?]*?)\s*(?P<op>[=?])\s*(?P<rest>.*?)\s*$")


def parse(text):
    """The summary as (header, list of (slot, op, rest)); unreadable lines are reported."""
    header, items = None, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = re.match(r"#\s*board\s+(\S+)", line, re.I)
            header = m.group(1) if m else line
            continue
        m = LINE.match(line)
        if not m:
            say(LANG, "not_a_pair", line=line[:80])
            continue
        items.append((m.group("slot"), m.group("op"), m.group("rest")))
    return header, items


def records(base):
    """Every record of the board, reachable by slot name and by file name."""
    out = {}
    for f in sorted(base.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        d.setdefault("folder", f.stem)
        out[d.get("slot") or f.stem] = d
        out.setdefault(f.stem, d)
    return out


def find(recs, slot, file):
    """(record, candidate) for 'file' or 'OTHER/file'; None and a message otherwise."""
    source = None
    if "/" in file:
        source, file = [x.strip() for x in file.rsplit("/", 1)]
    rec = recs.get(source or slot) or recs.get(slug(source or slot))
    if rec:
        c = next((x for x in rec.get("candidates", []) if x.get("file") == file), None)
        if c:
            return rec, c
    if source is None:
        # Candidates are numbered per slot: "07-page.png" exists in several folders.
        # Found once elsewhere, it is taken and said; found several times, refused.
        elsewhere, seen = [], set()
        for d in recs.values():
            if id(d) in seen or d is rec:
                continue
            seen.add(id(d))
            c = next((x for x in d.get("candidates", []) if x.get("file") == file), None)
            if c:
                elsewhere.append((d, c))
        if len(elsewhere) == 1:
            say(LANG, "taken_from", slot=slot, file=file, src=elsewhere[0][0].get("slot"))
            return elsewhere[0]
        if len(elsewhere) > 1:
            where = [d.get("slot") for d, _ in elsewhere]
            say(LANG, "ambiguous", slot=slot, file=file, where=", ".join(where), first=where[0])
            return None
    if not rec:
        say(LANG, "no_record_for", slot=slot)
    else:
        say(LANG, "missing", slot=slot, file=file)
    return None


def notify_unsplash(c, name):
    """Unsplash guidelines: report the download of a photo actually used."""
    from find_candidates import fetch, unsplash_key
    key = unsplash_key()
    if c.get("source") != "unsplash" or not c.get("download_location") or not key:
        return
    try:
        fetch(c["download_location"], {"Authorization": "Client-ID " + key}, timeout=15)
        say(LANG, "unsplash_reported", file=name, author=c.get("author", ""))
    except Exception as e:
        say(LANG, "unsplash_report_failed", file=name, err=type(e).__name__)


def sources_line(name, slot, c):
    host = urllib.parse.urlparse(c.get("page", "")).netloc.replace("www.", "")
    usage = USAGE_LABELS[LANG].get(c.get("usage") or usage_of(c), "")
    cells = [name, slot, c.get("source", ""), c.get("licence", ""), usage,
             c.get("author", "") or "-", c.get("page", "") or host]
    return "| " + " | ".join(str(x).replace("|", "/") for x in cells) + " |"


def main(argv=None):
    global LANG
    setup_console()
    ap = argparse.ArgumentParser(description="Record the images chosen on the board")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--summary", help="file holding the summary copied from the board "
                                      "(default: <dest>/_candidates/summary.txt)")
    ap.add_argument("--choice", nargs="+", default=[], help='pairs "SLOT=file"')
    ap.add_argument("--redo", action="store_true", help="replace an image already kept")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    if a.lang:
        LANG = a.lang

    dest = Path(a.dest)
    base = dest / "_candidates"
    if a.choice:
        header, items = None, []
        for pair in a.choice:
            h, its = parse(pair)
            items += its
    else:
        summary = Path(a.summary) if a.summary else base / "summary.txt"
        if not summary.exists():
            say(LANG, "no_recap", file=summary)
            return 1
        header, items = parse(summary.read_text(encoding="utf-8-sig"))
    if header is not None and header != board_id(dest):
        say(LANG, "header_mismatch", got=header, want=board_id(dest))
        return 1

    recs = records(base)
    credits_file = dest / "credits.json"
    credits = json.loads(credits_file.read_text(encoding="utf-8")) if credits_file.exists() else {}
    lines, kept = [], 0
    for slot, op, rest in items:
        low = rest.lower()
        if op == "?":
            if low.startswith("more") or low.startswith("autre"):
                say(LANG, "more", slot=slot)
            else:
                say(LANG, "idea", slot=slot, idea=re.sub(r"^idea\s*:\s*", "", rest, flags=re.I))
            continue
        if low in ("none", "sans image"):
            say(LANG, "none", slot=slot)
            continue
        if low in ("later",):
            say(LANG, "later", slot=slot)
            continue
        found = find(recs, slot, rest)
        if not found:
            continue
        rec, c = found
        name = "%s.%s" % (slug(slot).lower(), c["file"].rsplit(".", 1)[-1])
        target = dest / name
        # One image per slot: the check is on the slot, not on the file name, since a
        # new choice may have another extension (slide-1.jpg, then slide-1.png).
        previous = [n for n, v in credits.items() if isinstance(v, dict) and v.get("slot") == slot]
        if (previous or target.exists()) and not a.redo:
            say(LANG, "exists", slot=slot, name=(previous or [name])[0])
            continue
        for old in previous:
            del credits[old]
            if old != name and (dest / old).is_file():
                (dest / old).unlink()  # a copy made by this script, replaced on request
        shutil.copy2(base / rec["folder"] / c["file"], target)
        usage = c.get("usage") or usage_of(c)
        # "candidate" lets the board show this choice ticked the next time.
        credits[name] = {"credit": credit_line(c, LANG), "slot": slot, "candidate": rest,
                         "source": c.get("source", ""), "author": c.get("author", ""),
                         "licence": c.get("licence", ""), "usage": usage,
                         "page": c.get("page", ""), "concept": c.get("concept", "")}
        lines.append(sources_line(name, slot, c))
        kept += 1
        say(LANG, "kept", slot=slot, name=name, credit=credits[name]["credit"])
        if usage == "copyright":
            say(LANG, "warn_copyright")
        elif usage == "non_commercial":
            say(LANG, "warn_nc")
        notify_unsplash(c, name)

    if not kept:
        say(LANG, "nothing_kept")
        return 0
    credits_file.write_text(json.dumps(credits, ensure_ascii=False, indent=2), encoding="utf-8")
    src = dest / "SOURCES.md"
    text = src.read_text(encoding="utf-8") if src.exists() else t(LANG, "sources_title") + "\n\n"
    if "|---|" not in text:
        text = text.rstrip() + "\n\n" + t(LANG, "sources_head") + "\n"
    src.write_text(text.rstrip() + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    say(LANG, "summary", n=kept, dest=dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
