#!/usr/bin/env python3
"""
Record the images chosen on the board: copy each one next to the work, with the crop and the
colour chosen, write its credit and licence, and list what is still to do.

Reads the summary copied from the board, given by --summary (default:
<dest>/_candidates/summary.txt), or pairs given by --choice. In French or in English, the
summary says:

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

The words are those of the board (summary.py). For each image kept: a copy <dest>/<slot>.<ext>,
its entry in <dest>/credits.json and a line in <dest>/SOURCES.md. Credits are never written by
hand: that is how they get lost. Unsplash is notified of the photos kept, as its guidelines
ask. The candidate itself is never changed.

The board only writes what has changed, so a summary replaces the image of a slot. With
--choice, an image already kept is replaced only with --redo.

Usage:
    python keep_choices.py --dest illustrations --summary summary-2026-12-20-1630.txt
    python keep_choices.py --dest illustrations --choice "slide-3=02-commons.jpg"
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402
from files import FileRefused, inside, read_file, relative_to, slug, write_file  # noqa: E402
from images import save_copy  # noqa: E402
from licences import credit_line, usage_of  # noqa: E402
from messages import USAGE_LABELS, lang, reason, say, set_lang, setup_console, t  # noqa: E402
from rules import IMAGE_SUFFIXES, clean, markdown_text, web_link  # noqa: E402
from summary import Summary, SummaryRefused, parse, read_choice  # noqa: E402

# The copies this script may take out: images, and the SVGs that version 1.0.0 kept.
REMOVABLE = (*IMAGE_SUFFIXES, ".svg")


class Stop(Exception):
    """Nothing is written: the text says why, in the language of the messages."""


@dataclass
class Project:
    """What a folder already holds: its records by slot, and its credits."""

    dest: Path
    records: dict[str, dict]
    credits: dict
    rows: list[list[tuple[str, str]]] = field(default_factory=list)  # the lines of SOURCES.md to write
    placed: dict[str, set[str]] = field(default_factory=dict)  # slot -> images kept in this run
    whole: bool = False

    @classmethod
    def open(cls, dest: Path) -> Project:
        found, skipped = settings.fmt().records(dest)
        for f, e in skipped:
            say("record_skipped", file=clean(f.name), why=reason(e))
        try:
            credits = settings.fmt().read_credits(dest)
        except settings.CreditsError as e:
            raise Stop(t("bad_credits", why=reason(e))) from e
        return cls(dest, {f.stem: d for f, d in found}, credits)


def check_origin(dest: Path, said: Summary) -> None:
    """A summary pasted into the conversation of another project would be applied to the wrong
    images: the header says where it comes from, it is read before anything is written."""
    here = Path(dest).resolve()
    if said.folder:
        if settings.named_folder(said.folder) != here:
            raise Stop(t("folder_mismatch", got=said.folder, want=settings.shown_folder(dest)))
    elif said.board and said.board not in (settings.board_id(dest), slug(here.name)):
        raise Stop(t("header_mismatch", got=said.board, want=settings.board_id(dest)))


def find(records: dict[str, dict], slot: str, file: str) -> tuple[str, str, dict] | None:
    """(folder, slot, candidate) for "file" or "OTHER/file"; None and a message otherwise.
    Candidates set aside count: the user may take one back."""
    source, _, file = file.rpartition("/")
    key = slug((source or slot).strip())
    every = {k: {c.get("file"): c for c in (d.get("discarded") or []) + (d.get("candidates") or [])} for k, d in records.items()}
    if key in records and file in every[key]:
        return key, records[key]["slot"], every[key][file]
    # Candidates are numbered per slot: "07-page.png" exists in several folders.
    # Found once elsewhere, it is taken and said; found several times, refused.
    elsewhere = [] if source else [k for k in records if k != key and file in every[k]]
    if len(elsewhere) == 1:
        k = elsewhere[0]
        say("taken_from", slot=slot, file=file, src=records[k]["slot"])
        return k, records[k]["slot"], every[k][file]
    if elsewhere:
        where = [records[k]["slot"] for k in elsewhere]
        say("ambiguous", slot=slot, file=file, where=", ".join(where), first=where[0])
    elif key not in records:
        say("no_record_for", slot=slot)
    else:
        say("missing", slot=slot, file=file)
    return None


def remove(p: Project, slot: str, name: str) -> None:
    """Take an image out: its credit, and its copy, to the bin. Only an image written by this
    script goes: a name read in credits.json may point anywhere. Without send2trash, the copy
    is deleted: the candidate it was made from stays."""
    if p.credits.pop(name, None) is None:
        return
    f = inside(p.dest, name, flat=True, root=p.dest)
    if not (f and f.suffix.lower() in REMOVABLE and f.is_file()):
        return
    try:
        from send2trash import send2trash
    except ImportError:
        f.unlink()
    else:
        try:
            send2trash(str(f))
        except OSError as e:
            say("not_removed", slot=slot, name=name, why=reason(e))
            return
    say("replaced", slot=slot, name=name)


def notify_unsplash(c: dict, name: str) -> None:
    """Unsplash guidelines: report the download of a photo actually used. The key goes to
    api.unsplash.com only: the address is read from a record, which may have been edited."""
    from net import fetch
    from sources import unsplash_key

    key, where = unsplash_key(), str(c.get("download_location") or "")
    try:
        to_unsplash = (
            urllib.parse.urlsplit(where).scheme == "https" and urllib.parse.urlsplit(where).hostname == "api.unsplash.com"
        )
    except ValueError:
        to_unsplash = False
    if c.get("source") != "unsplash" or not key or not to_unsplash:
        return
    try:
        fetch(where, {"Authorization": "Client-ID " + key}, timeout=15)
        say("unsplash_reported", file=name, author=c.get("author", ""))
    except Exception as e:  # a missed notice never stops the record
        say("unsplash_report_failed", file=name, err=reason(e))


def sources_row(name: str, slot: str, c: dict) -> list[tuple[str, str]]:
    """The line of an image in SOURCES.md; text from elsewhere is made plain Markdown."""
    page = web_link(c.get("page"))
    if not page:  # an address that would not stay one link: its server only
        try:
            page = markdown_text(urllib.parse.urlsplit(str(c.get("page") or "")).netloc.replace("www.", ""))
        except ValueError:
            page = ""
    return [
        ("file", "`%s`" % name),
        ("slot", markdown_text(slot)),
        ("source", markdown_text(c.get("source", ""))),
        ("licence", markdown_text(c.get("licence", ""))),
        ("usage", USAGE_LABELS[lang()].get(usage_of(c), "")),
        ("author", markdown_text(c.get("author", "")) or "-"),
        ("page", page),
    ]


def write_sources(dest: Path, rows: list[list[tuple[str, str]]]) -> None:
    """One line per image in SOURCES.md. An image replaced loses its line; the rest of the file,
    written by hand or by another tool, is not touched."""
    f = dest / "SOURCES.md"
    try:
        text = read_file(f, dest).decode("utf-8-sig") if f.exists() or f.is_symlink() else t("sources_title") + "\n"
    except (OSError, UnicodeDecodeError) as e:  # a file written by hand in another encoding, or a link
        say("sources_untouched", why=reason(e))
        return
    lines = text.rstrip("\n").split("\n")
    heads = [i for i, x in enumerate(lines) if re.match(r"\|\s*(File|Fichier)\s*\|\s*(Slot|Slide|Emplacement)\s*\|", x)]
    if not heads:
        lines += [""] + t("sources_head").split("\n")
        heads = [len(lines) - 2]
    head = heads[-1]
    end = next((i for i in range(head, len(lines)) if not lines[i].startswith("|")), len(lines))
    with_usage = re.search(r"\|\s*Usage\s*\|", lines[head])

    def stem(x: str) -> str:
        m = re.match(r"\|\s*`?([^`|]*?)(?:\.\w+)?`?\s*\|", x)
        return m.group(1) if m else x

    new = ["| " + " | ".join(v.replace("|", "/") for k, v in row if with_usage or k != "usage") + " |" for row in rows]
    again = {stem(x) for x in new}
    table = [x for x in lines[head + 2 : end] if stem(x) not in again] + new
    write_file(f, "\n".join(lines[: head + 2] + table + lines[end:]) + "\n", dest)


def target_name(slot: str, c: dict, several: bool) -> str:
    """<slot>.<ext>, or <slot>-<candidate>.<ext> when the slot keeps several images."""
    stem = slug(slot).lower() + ("-" + Path(c["file"]).stem.lower() if several else "")
    return stem + Path(c["file"]).suffix


def credit_entry(c: dict, slot: str, source_slot: str, chosen: dict) -> dict:
    """The entry of credits.json; "candidate" and the settings let the board show the choice
    again as it is."""
    changed = bool(chosen.get("crop") or chosen.get("tint"))
    return {
        "credit": clean(credit_line(c, lang(), changed)),
        "slot": slot,
        "candidate": c["file"] if source_slot == slot else "%s/%s" % (source_slot, c["file"]),
        "source": c.get("source", ""),
        "author": c.get("author", ""),
        "licence": c.get("licence", ""),
        "usage": usage_of(c),
        "page": c.get("page", ""),
        "concept": c.get("concept", ""),
        **chosen,
    }


def keep_one(p: Project, slot: str, value: str, several: bool, replace: bool) -> bool:
    """Copy one chosen image and credit it. False when the line cannot be recorded."""
    try:
        file, chosen = read_choice(value)
    except ValueError as e:
        say("unreadable", slot=clean(slot, 40), why=e)
        return False
    found = find(p.records, slot, file)
    if not found:
        return False
    folder, source_slot, c = found
    name = target_name(slot, c, several)
    # The check is on the slot, not on the file name: a new choice may have another extension.
    same = [n for n in p.credits if Path(n).stem == Path(name).stem]
    if (same or (p.dest / name).exists()) and not replace:
        say("exists", slot=slot, name=(same or [name])[0])
        return True
    colour = chosen.get("tint")
    base, limit = settings.candidates_dir(p.dest)
    source = inside(base / folder, c["file"], flat=True, root=limit)
    try:
        if not source:
            raise FileRefused("outside", c["file"])
        colour = settings.get()["colours"].get(colour, colour)
        save_copy(source, p.dest / name, p.dest, chosen.get("crop"), colour, source_root=limit)
    except ImportError:
        say("copy_failed", slot=slot, file=c["file"], why=t("need_pillow"))
        return False
    except (OSError, ValueError) as e:
        say("copy_failed", slot=slot, file=c["file"], why=reason(e))
        return False
    for old in same:
        if old != name:
            remove(p, slot, old)
    p.credits[name] = credit_entry(c, slot, source_slot, chosen)
    p.rows.append(sources_row(name, slot, c))
    p.placed.setdefault(slot, set()).add(name)
    p.whole = p.whole or bool(chosen.get("whole"))
    say("kept", slot=slot, name=name, credit=p.credits[name]["credit"])
    if usage_of(c) in ("copyright", "non_commercial"):
        say("warn_copyright" if usage_of(c) == "copyright" else "warn_nc")
    notify_unsplash(c, name)
    return True


def prune_sets(p: Project) -> None:
    """For a set of logos, the board gives the whole list: what is no longer in it goes."""
    for slot, names in p.placed.items():
        if p.records.get(slug(slot), {}).get("multiple"):
            for old in [n for n, v in p.credits.items() if isinstance(v, dict) and v.get("slot") == slot and n not in names]:
                remove(p, slot, old)


def keep(dest: Path | str, choices: list[tuple[str, str]], replace: bool = False, from_board: bool = False) -> tuple[int, int]:
    """Save the images; (number kept, number of failed lines). Credits and SOURCES.md are
    written for what was kept, even when a line fails. from_board: the choices are a whole
    summary, a set of logos lists every image to keep."""
    p = Project.open(Path(dest))
    slots, failed = [s for s, _ in choices], 0
    try:
        for slot, value in choices:
            if not keep_one(p, slot, value, slots.count(slot) > 1, replace):
                failed += 1
        if from_board and not failed:
            prune_sets(p)
    finally:
        if p.rows:
            settings.fmt().write_credits(p.dest, p.credits)
            write_sources(p.dest, p.rows)
    if p.whole:
        say("whole")
    return len(p.rows), failed


def _report(dest: Path | str, said: Summary, kept: int, failed: int) -> int:
    if kept:
        say("summary", n=kept, dest=dest)
    else:
        say("nothing_kept")
    if said.todo:
        say("todo")
        for x in said.todo:
            print("  > " + clean(x, 1000))
    if failed:
        say("failed", n=failed)
    return 1 if failed or not (said.choices or said.todo) else 0


def record_summary(dest: Path | str, text: str) -> int:
    """Save a summary pasted from the board. Returns the exit code."""
    try:
        said = parse(text)
        check_origin(Path(dest), said)
        kept, failed = keep(dest, said.choices, replace=True, from_board=True)
    except (Stop, SummaryRefused) as e:
        print(e)
        return 1
    return _report(dest, said, kept, failed)


def record_choices(dest: Path | str, choices: list[str], header: str = "", redo: bool = False) -> int:
    """Save "SLOT=file" pairs; header, the first line of a summary, says which board they come
    from. An image already kept is replaced only with redo. Returns the exit code."""
    try:
        said = parse(header + "\n" + "\n".join(choices))
        check_origin(Path(dest), said)
        kept, failed = keep(dest, said.choices, replace=redo)
    except (Stop, SummaryRefused) as e:
        print(e)
        return 1
    return _report(dest, said, kept, failed)


def summary_root(dest: Path | str, summary: Path) -> Path:
    """The folder a summary is checked against: the project, or the folder of the candidates,
    when it is in it (no link on the way), else the summary's own folder."""
    folders = (Path(dest), settings.candidates_dir(dest)[1])
    return next((f for f in folders if relative_to(summary, f) is not None), summary.parent)


def main(argv: list[str] | None = None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(description="Record the images chosen on the board")
    ap.add_argument("--dest", required=True, help="folder given to find_candidates.py")
    ap.add_argument("--summary", help="file holding the summary copied from the board (default: <dest>/_candidates/summary.txt)")
    ap.add_argument("--choice", nargs="+", default=[], help='pairs "SLOT=file"')
    ap.add_argument("--redo", action="store_true", help="with --choice, replace an image already kept")
    ap.add_argument("--lang", choices=("fr", "en"))
    a = ap.parse_args(argv)
    set_lang(a.lang)
    try:
        settings.get()  # settings that cannot be used are said before anything else
        if a.choice:
            return record_choices(a.dest, a.choice, redo=a.redo)
        summary = Path(a.summary) if a.summary else settings.candidates_dir(a.dest)[0] / "summary.txt"
        if not summary.exists():
            say("no_recap", file=summary)
            return 1
        try:
            text = read_file(summary, summary_root(a.dest, summary)).decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            say("bad_summary", why=reason(e))
            return 1
        return record_summary(a.dest, text)
    except settings.SettingsError as e:
        say("bad_settings", why=e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
