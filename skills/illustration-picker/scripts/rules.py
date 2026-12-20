"""The rules every script applies the same way: what text from elsewhere may hold, what a tint,
a crop, a link, a slot name and an image are. board.js applies some of them again in the
browser; each copy there names its source here.
"""

from __future__ import annotations

import re
import unicodedata

import settings

# The formats of images on the web, and the only ones kept. Pillow reads many more (EPS through
# Ghostscript, WMF, PSD, TIFF...), and a file in a project can be any of them under a .jpg name.
RASTER = ("png", "jpg", "gif", "webp")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
MAX_PIXELS = 40_000_000  # a small file can decode into gigabytes
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


def clean(text: object, limit: int = 200) -> str:
    """Text from elsewhere on one line: no line break nor control character to forge a heading
    in SOURCES.md or a line of what the agent reads, and no invisible character (zero width,
    reversed direction, Unicode tags) that the model reads and the user does not see. The two
    joiners stay: Persian and Indic names, and emoji, need them. Same rule: flat() in board.js."""
    text = "".join(ch for ch in str(text or "") if unicodedata.category(ch) != "Cf" or ch in "\u200c\u200d")
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\s]+", " ", text).strip()[:limit]


def markdown_text(text: object) -> str:
    """Text from elsewhere inside a Markdown table: one line, no link, image or HTML, not even an
    address or a mail that GitHub would turn into a link by itself."""
    text = re.sub(r"([\\`*_\[\]<>!|])", r"\\\1", clean(text))
    return re.sub(r"(?i)(www)\.", r"\1\\.", text.replace("://", "\\://").replace("@", "\\@"))


def slug(name: str) -> str:
    """File-safe form of a slot name."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", name.strip())


def slot_ok(name: object) -> bool:
    """A slot name is one line of visible characters, without "=", "?" nor "#": the summary
    writes "SLOT = file", "SLOT ? idea" and "# board"."""
    return isinstance(name, str) and bool(name) and clean(name, 10**6) == name and not re.search(r"[=?#]", name)


def tint_ok(value: object) -> bool:
    """A colour named in the settings, black and white, or #rrggbb: the page builds a colour
    filter from it, nothing else may reach it. Same rule: tintOk() in board.js."""
    return isinstance(value, str) and (value == "bw" or value in settings.get()["colours"] or bool(COLOUR.fullmatch(value)))


def crop_ok(value: object) -> list[float] | None:
    """Left, top, width and height in % of the image: four numbers from 0 to 100, a width and a
    height above 0, inside the image; else None."""
    try:
        numbers = [float(x) for x in value]  # type: ignore[union-attr]
    except (TypeError, ValueError):
        return None
    if len(numbers) != 4 or not all(0 <= x <= 100 for x in numbers):
        return None
    left, top, w, h = numbers
    # The board rounds each number to a tenth: their sums can pass 100 by a little.
    return numbers if w > 0 and h > 0 and left + w <= 100.15 and top + h <= 100.15 else None


def web_link(value: object) -> str:
    """An http or https address of one piece, or nothing: only those become links. Brackets,
    angle brackets, backslash, backtick and "|" would make Markdown or HTML of it in SOURCES.md;
    parentheses stay ("File:Map_(1890).jpg"). Same rule: the link of the large view in board.js."""
    value = str(value or "").strip()
    return value if re.fullmatch(r"https?://[^\s<>\[\]\\|\"`]+", value, re.I) else ""


def host_in(host: str | None, names: tuple[str, ...]) -> bool:
    """host is one of names, or under one of them: images.example.org is under example.org,
    evil-example.org is not."""
    host = (host or "").lower().rstrip(".")
    return any(host == n or host.endswith("." + n) for n in names)
