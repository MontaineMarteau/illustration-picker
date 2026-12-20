#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Record the images chosen on the board: copy each one next to the work, with the crop and the
colour chosen, write its credit and licence, and list what is still to do.

Reads the summary copied from the board, saved as <dest>/_candidates/summary.txt (or given by
--summary), or pairs given by --choice. In French or in English, the summary says:

    # board <name> — <title>    header, checked against --dest before anything is written
    # folder <path> · <date>
    SLOT = 03-commons.jpg       keep this candidate
    SLOT = 03-commons.jpg · crop 21.8 0 56.4 100 · tint blue
                                left, top, width and height in %; also "black and white", "whole"
    SLOT = OTHER/07-page.png    keep a candidate found for another slot
    SLOT = 01-a.png, 04-b.png   keep several, for a set of logos
    SLOT = none                 no image for this slot
    SLOT = later                decide later
    SLOT ? more                 search again, other words and other sources
    SLOT ? an hourglass         search again for this idea
    SLOT ? like 02-a.jpg        search for more in the style of this one
    SLOT x 05-b.jpg             refused: not this style

For each image kept: a copy <dest>/<slot>.<ext>, its entry in <dest>/credits.json and a line in
<dest>/SOURCES.md. Credits are never written by hand: that is how they get lost. Unsplash is
notified of the photos kept, as its guidelines ask. The candidate itself is never changed.

The board only writes what has changed, so a summary replaces the image of a slot. With
--choice, an image already kept is replaced only with --redo.

Usage:
    python keep_choices.py --dest illustrations
    python keep_choices.py --dest illustrations --choice "slide-3=02-commons.jpg"
"""
import argparse
import os
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (USAGE_LABELS, clean, credit_line, default_lang, inside, markdown_text, read_file, say, setup_console, slug, t,  # noqa: E402
                    write_file,
                    usage_of)
from images import save_copy  # noqa: E402
from settings import FORMAT, SETTINGS, board_id, named_folder, shown_folder  # noqa: E402

LANG = default_lang()
IMAGE_FILES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}
IMAGE = re.compile(r"[^=]+\.(jpe?g|png|svg|gif|webp)( · |$)", re.I)
# "none" and "later" in both languages: they are decisions, not image names.
WORDS = {"none", "sans image", "later", "plus tard", "après le deck", "apres le deck"}


class Refused(ValueError):
    """Nothing can be written from this text."""


def read_choice(value):
    """"02-a.jpg · crop 21.8 0 56.4 100 · tint blue" -> (file, settings)."""
    file, *more = [x.strip() for x in value.split(" · ")]
    out = {}
    for x in more:
        crop = re.fullmatch(r"(?:crop|cadrage)((?:\s+\d+(?:[.,]\d+)?){4})", x)
        tint = re.fullmatch(r"(?:tint|teinte)\s+(\S+)", x)
        if crop:
            out["crop"] = [float(v.replace(",", ".")) for v in crop.group(1).split()]
            if min(out["crop"][2:]) <= 0:
                raise ValueError(t(LANG, "bad_crop"))
        elif x in ("whole", "entière"):
            out["whole"] = True
        elif x in ("black and white", "noir et blanc"):
            out["tint"] = "bw"
        elif tint and (tint.group(1) in SETTINGS["colours"] or re.fullmatch(r"#[0-9a-fA-F]{6}", tint.group(1))):
            out["tint"] = tint.group(1)
        else:
            raise ValueError(t(LANG, "unknown", text=x))
    return file, out


def parse(text):
    """The summary as {board, folder, choices: [(slot, value)], todo: [line]}. A sentence added
    after it, by hand or by voice, is not a line of the board: it goes to the to-do list."""
    out = {"board": "", "folder": "", "choices": [], "todo": []}
    for line in (x.strip() for x in text.splitlines()):
        if not line or line.startswith("```"):
            continue
        board = re.match(r"#\s*(?:board|planche)\s+(\S+)", line, re.I)
        folder = re.match(r"#\s*(?:folder|dossier)\s+(.+?)\s+·", line, re.I)
        pair = re.match(r"([^=?]+?)\s*=\s*(.+)$", line)
        if board:
            if out["board"] and out["board"] != board.group(1):
                raise Refused(t(LANG, "two_boards", a=out["board"], b=board.group(1)))
            out["board"] = board.group(1)
        elif folder:
            out["folder"] = folder.group(1)
        elif pair and pair.group(2).lower() not in WORDS and IMAGE.match(pair.group(2)):
            # A set of logos keeps several images: "Logos = 06-l6.png, 11-l11.png".
            out["choices"] += [(pair.group(1), x) for x in re.split(r"(?<=\w), (?=\S+\.\w+(?:$|,))", pair.group(2))]
        else:
            out["todo"].append(line)
    return out


def check_origin(dest, said):
    """A summary pasted into the conversation of another project would be applied to the wrong
    images: the header says where it comes from, it is read before anything is written."""
    if said["folder"]:
        if named_folder(said["folder"]) != Path(dest).resolve():
            raise Refused(t(LANG, "folder_mismatch", got=said["folder"], want=shown_folder(dest)))
    elif said["board"]:
        here = Path(dest).resolve()
        if said["board"] not in (board_id(dest), slug(here.name), here.parent.parent.name):
            raise Refused(t(LANG, "header_mismatch", got=said["board"], want=board_id(dest)))


def find(recs, slot, file):
    """(folder, slot, candidate) for "file" or "OTHER/file"; None and a message otherwise.
    Candidates set aside count: the user may take one back."""
    source, _, file = file.rpartition("/")
    key = slug((source or slot).strip())
    all_of = {k: {c.get("file"): c for c in (d.get("discarded") or []) + (d.get("candidates") or [])} for k, d in recs.items()}
    if key in recs and file in all_of[key]:
        return key, recs[key]["slot"], all_of[key][file]
    # Candidates are numbered per slot: "07-page.png" exists in several folders.
    # Found once elsewhere, it is taken and said; found several times, refused.
    elsewhere = [] if source else [k for k in recs if k != key and file in all_of[k]]
    if len(elsewhere) == 1:
        k = elsewhere[0]
        say(LANG, "taken_from", slot=slot, file=file, src=recs[k]["slot"])
        return k, recs[k]["slot"], all_of[k][file]
    if elsewhere:
        where = [recs[k]["slot"] for k in elsewhere]
        say(LANG, "ambiguous", slot=slot, file=file, where=", ".join(where), first=where[0])
    elif key not in recs:
        say(LANG, "no_record_for", slot=slot)
    else:
        say(LANG, "missing", slot=slot, file=file)
    return None


def remove(dest, credits, slot, name):
    """Take an image out: its credit, and its copy, to the bin when there is one. Only an image
    written by this script goes: a name read in credits.json may point anywhere."""
    if credits.pop(name, None) is None:
        return
    f = inside(dest, name, flat=True, root=dest)
    if f and f.suffix.lower() in IMAGE_FILES and f.is_file():
        try:
            from send2trash import send2trash
            send2trash(str(f))
        except Exception:
            f.unlink()
        say(LANG, "replaced", slot=slot, name=name)


def notify_unsplash(c, name):
    """Unsplash guidelines: report the download of a photo actually used."""
    from find_candidates import fetch, unsplash_key
    key = unsplash_key()
    if c.get("source") != "unsplash" or not key:
        return
    # The key goes to Unsplash only: the address is read from a record, which may have been edited.
    try:
        where = urllib.parse.urlsplit(str(c.get("download_location") or ""))
        if where.scheme != "https" or where.hostname != "api.unsplash.com":
            return
    except ValueError:
        return
    try:
        fetch(c["download_location"], {"Authorization": "Client-ID " + key}, timeout=15)
        say(LANG, "unsplash_reported", file=name, author=c.get("author", ""))
    except Exception as e:
        say(LANG, "unsplash_report_failed", file=name, err=type(e).__name__)


def write_sources(dest, rows):
    """One line per image in SOURCES.md. An image replaced loses its line; the rest of the file,
    written by hand or by another tool, is not touched."""
    f = Path(dest) / "SOURCES.md"
    try:
        text = read_file(f, dest).decode("utf-8-sig") if f.exists() or f.is_symlink() else t(LANG, "sources_title") + "\n"
    except (OSError, UnicodeDecodeError) as e:  # a file written by hand in another encoding, or a link
        say(LANG, "sources_untouched", why=e)
        return
    lines = text.rstrip("\n").split("\n")
    heads = [i for i, x in enumerate(lines) if re.match(r"\|\s*(File|Fichier)\s*\|\s*(Slot|Slide|Emplacement)\s*\|", x)]
    if not heads:
        lines += [""] + t(LANG, "sources_head").split("\n")
        heads = [len(lines) - 2]
    head = heads[-1]
    end = next((i for i in range(head, len(lines)) if not lines[i].startswith("|")), len(lines))
    with_usage = re.search(r"\|\s*Usage\s*\|", lines[head])

    def stem(x):
        m = re.match(r"\|\s*`?([^`|]*?)(?:\.\w+)?`?\s*\|", x)
        return m.group(1) if m else x
    new = ["| " + " | ".join(str(v).replace("|", "/") for k, v in row if with_usage or k != "usage") + " |" for row in rows]
    again = {stem(x) for x in new}
    table = [x for x in lines[head + 2:end] if stem(x) not in again] + new
    write_file(f, "\n".join(lines[:head + 2] + table + lines[end:]) + "\n", dest)


def row(name, slot, c):
    c = {k: markdown_text(v) if isinstance(v, str) and k != "page" else v for k, v in c.items()}
    page = c.get("page", "") if re.match(r"^https?://[^\s<>()\[\]]+$", str(c.get("page", ""))) else ""
    host = urllib.parse.urlparse(page).netloc.replace("www.", "")
    return [("file", "`%s`" % name), ("slot", markdown_text(slot)), ("source", c.get("source", "")), ("licence", c.get("licence", "")),
            ("usage", USAGE_LABELS[LANG].get(usage_of(c), "")), ("author", c.get("author", "") or "-"),
            ("page", page or host)]


def keep(dest, choices, replace=False, complete=False):
    """Save the images. Returns (number kept, number of failed lines).

    complete: the choices give the whole list of a set of logos, what is no longer in it goes.
    """
    dest = Path(dest)
    base, recs = dest / FORMAT.folder, {f.stem: d for f, d in FORMAT.records(dest)}
    try:
        credits = FORMAT.read_credits(dest)
    except ValueError as e:
        raise Refused(t(LANG, "bad_credits", why=e))
    rows, failed, placed, whole = [], 0, {}, False
    slots = [s for s, _ in choices]
    for slot, value in choices:
        try:
            file, chosen = read_choice(value)
        except ValueError as e:
            say(LANG, "unreadable", slot=clean(slot, 40), why=e)
            failed += 1
            continue
        found = find(recs, slot, file)
        if not found:
            failed += 1
            continue
        folder, source_slot, c = found
        stem = slug(slot).lower() + ("-" + Path(c["file"]).stem.lower() if slots.count(slot) > 1 else "")
        name = stem + Path(c["file"]).suffix
        # The check is on the slot, not on the file name: a new choice may have another
        # extension (slide-1.jpg, then slide-1.png).
        same = [n for n in credits if Path(n).stem == stem]
        if (same or (dest / name).exists()) and not replace:
            say(LANG, "exists", slot=slot, name=(same or [name])[0])
            continue
        colour = chosen.get("tint")
        try:
            source = inside(base / folder, c["file"], flat=True, root=dest)
            if not source:
                raise OSError(c["file"])
            save_copy(source, dest / name, dest, chosen.get("crop"), SETTINGS["colours"].get(colour, colour))
        except ImportError:
            say(LANG, "copy_failed", slot=slot, file=c["file"], why=t(LANG, "need_pillow"))
            failed += 1
            continue
        except OSError as e:
            say(LANG, "copy_failed", slot=slot, file=c["file"], why=e)
            failed += 1
            continue
        for old in same:
            if old != name:
                remove(dest, credits, slot, old)
        usage, changed = usage_of(c), bool(chosen.get("crop") or colour)
        # "candidate" and the settings let the board show this choice again as it is.
        credits[name] = {"credit": clean(credit_line(c, LANG, changed)), "slot": slot,
                         "candidate": c["file"] if source_slot == slot else "%s/%s" % (source_slot, c["file"]),
                         "source": c.get("source", ""), "author": c.get("author", ""), "licence": c.get("licence", ""),
                         "usage": usage, "page": c.get("page", ""), "concept": c.get("concept", ""), **chosen}
        rows.append(row(name, slot, c))
        placed.setdefault(slot, set()).add(name)
        whole = whole or bool(chosen.get("whole"))
        say(LANG, "kept", slot=slot, name=name, credit=credits[name]["credit"])
        if usage in ("copyright", "non_commercial"):
            say(LANG, "warn_copyright" if usage == "copyright" else "warn_nc")
        notify_unsplash(c, name)

    if complete and not failed:
        for slot, names in placed.items():
            if recs.get(slug(slot), {}).get("multiple"):
                for old in [n for n, v in credits.items() if isinstance(v, dict) and v.get("slot") == slot and n not in names]:
                    remove(dest, credits, slot, old)
    if rows:
        FORMAT.write_credits(dest, credits)
        write_sources(dest, rows)
        if whole:
            say(LANG, "whole")
    return len(rows), failed


def record(dest, text=None, choices=(), header="", redo=False):
    """Save a pasted summary, or a list of "SLOT=file". Returns the exit code."""
    try:
        said = parse(text if text is not None else header + "\n" + "\n".join(choices))
        check_origin(dest, said)
        kept, failed = keep(dest, said["choices"], replace=redo or text is not None, complete=text is not None)
    except Refused as e:
        print(e)
        return 1
    if kept:
        say(LANG, "summary", n=kept, dest=dest)
    else:
        say(LANG, "nothing_kept")
    if said["todo"]:
        say(LANG, "todo")
        for x in said["todo"]:
            print("  > " + clean(x, 1000))
    if failed:
        say(LANG, "failed", n=failed)
    return 1 if failed or not (said["choices"] or said["todo"]) else 0


def summary_root(dest, summary):
    """The folder a summary is checked against: the project when it is in it (no link on the
    way), else the summary's own folder."""
    try:
        rel = os.path.relpath(os.path.abspath(summary), os.path.abspath(dest))
    except ValueError:  # another drive
        return Path(summary).parent
    return dest if not (rel.startswith("..") or os.path.isabs(rel)) else Path(summary).parent


def main(argv=None):
    global LANG
    setup_console()
    ap = argparse.ArgumentParser(description="Record the images chosen on the board")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--summary", help="file holding the summary copied from the board "
                                      "(default: <dest>/_candidates/summary.txt)")
    ap.add_argument("--choice", nargs="+", default=[], help='pairs "SLOT=file"')
    ap.add_argument("--redo", action="store_true", help="with --choice, replace an image already kept")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    if a.lang:
        LANG = a.lang
    if a.choice:
        return record(a.dest, choices=a.choice, redo=a.redo)
    summary = Path(a.summary) if a.summary else Path(a.dest) / FORMAT.folder / "summary.txt"
    if not summary.exists():
        say(LANG, "no_recap", file=summary)
        return 1
    # The summary is read like any file of the project: never through a link.
    try:
        text = read_file(summary, summary_root(a.dest, summary) if a.summary else a.dest).decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        say(LANG, "bad_summary", why=e)
        return 1
    return record(a.dest, text=text)


if __name__ == "__main__":
    sys.exit(main())
