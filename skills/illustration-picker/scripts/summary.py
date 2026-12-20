"""The summary copied from the board: board.js writes it with the words "r_*" of the board
(messages.BOARD_TEXT, and the setting "text"), this module reads it with the same words, in
French or in English. The grammar is described at the top of keep_choices.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from messages import board_texts, t
from rules import crop_ok, tint_ok

IMAGE = re.compile(r"[^=]+\.(jpe?g|png|gif|webp)( · |$)", re.I)


class SummaryRefused(ValueError):
    """Nothing can be written from this text: two boards, or a line that cannot be read."""


@dataclass
class Summary:
    board: str = ""
    folder: str = ""
    choices: list[tuple[str, str]] = field(default_factory=list)  # (slot, "file · settings")
    todo: list[str] = field(default_factory=list)  # every other line: requests, sentences added


def words(key: str) -> set[str]:
    """The word of key in both languages, in lower case."""
    return {texts[key].strip().lower() for texts in board_texts().values()}


def _any(key: str) -> str:
    return "|".join(re.escape(w) for w in sorted(words(key), key=len, reverse=True))


def parse(text: str) -> Summary:
    """The summary, line by line. A sentence added after it, by hand or by voice, is not a line
    of the board: it goes to the to-do list."""
    out = Summary()
    decisions = words("r_none") | words("r_later")
    board = re.compile(r"#\s*(?:%s)\s+(\S+)" % _any("r_board"), re.I)
    folder = re.compile(r"#\s*(?:%s)\s+(.+?)\s+·" % _any("r_folder"), re.I)
    for line in (x.strip() for x in text.splitlines()):
        if not line or line.startswith("```"):
            continue
        b, f, pair = board.match(line), folder.match(line), re.match(r"([^=?]+?)\s*=\s*(.+)$", line)
        if b:
            if out.board and out.board != b.group(1):
                raise SummaryRefused(t("two_boards", a=out.board, b=b.group(1)))
            out.board = b.group(1)
        elif f:
            out.folder = f.group(1)
        elif pair and pair.group(2).lower() not in decisions and IMAGE.match(pair.group(2)):
            # A set of logos keeps several images: "Logos = 06-l6.png, 11-l11.png".
            out.choices += [(pair.group(1), x) for x in re.split(r"(?<=\w), (?=\S+\.\w+(?:$|,))", pair.group(2))]
        else:
            out.todo.append(line)
    return out


def read_choice(value: str) -> tuple[str, dict]:
    """ "02-a.jpg · crop 21.8 0 56.4 100 · tint blue" -> (file, {"crop", "whole", "tint"}).
    ValueError, said in the language of the messages, for a part that cannot be read."""
    file, *more = [x.strip() for x in value.split(" · ")]
    crop, tint = re.compile(r"(?:%s)((?:\s+\d+(?:[.,]\d+)?){4})" % _any("r_crop")), re.compile(r"(?:%s)\s+(\S+)" % _any("r_tint"))
    out: dict = {}
    for x in more:
        c, k = crop.fullmatch(x.lower()), tint.fullmatch(x)
        if c:
            out["crop"] = crop_ok(v.replace(",", ".") for v in c.group(1).split())
            if not out["crop"]:
                raise ValueError(t("bad_crop"))
        elif x.lower() in words("r_whole"):
            out["whole"] = True
        elif x.lower() in words("r_bw"):
            out["tint"] = "bw"
        elif k and tint_ok(k.group(1)):
            out["tint"] = k.group(1)
        else:
            raise ValueError(t("unknown", text=x))
    return file, out
