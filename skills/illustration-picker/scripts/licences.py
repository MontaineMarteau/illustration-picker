"""What an image is (photo or drawing), what its licence allows, and its credit line."""

from __future__ import annotations

import re
import urllib.parse

# A drawing, a comic or a diagram is never cropped without being asked, and filters apart.
# Counting colours was tried: four photos out of ten came out wrong.
DRAWING = re.compile(
    r"\b(comics?|cartoons?|strips?|bd|bandes? dessinées?|dessins?|drawings?|illustrations?|sketch\w*|croquis|"
    r"gravures?|engravings?|schémas?|diagrams?|diagrammes?|infographi\w+|pictos?|icons?|clip ?art|vector|woodcut|"
    r"frise|commitstrip|monkeyuser|xkcd|oatmeal)\b",
    re.I,
)
PHOTO_BANKS = {"unsplash": "Unsplash", "pexels": "Pexels", "pixabay": "Pixabay"}
MUSEUMS = {"met": "Metropolitan Museum of Art", "aic": "Art Institute of Chicago"}
WEB = ("page", "google")  # an image taken from a web page, rights unknown
USAGES = ("free", "credit", "non_commercial", "copyright")


def kind_of(c: dict) -> str:
    """photo or drawing; a "kind" written in the record wins over the guess."""
    if c.get("kind") in ("photo", "drawing"):
        return c["kind"]
    if c.get("source") in ("unsplash", "pexels"):
        return "photo"
    # A diagram drawn in SVG comes from Commons as ".../Name.svg/1600px-Name.svg.png".
    if c.get("source") == "xkcd" or re.search(r"\.(svg|gif)(\b|$)", c.get("url", ""), re.I):
        return "drawing"
    return "drawing" if DRAWING.search(" ".join(str(c.get(k) or "") for k in ("title", "concept", "page"))) else "photo"


def usage_of(c: dict) -> str:
    """What the licence allows, in four classes shown on the board and in SOURCES.md.

    free            public domain, CC0, Unsplash and Pixabay licences: use freely (credit welcome)
    credit          Creative Commons BY or BY-SA: use with the credit line
    non_commercial  any NC licence, xkcd included: never in a paid deliverable
    copyright       an image taken from a web page: rights to check before any use
    """
    if c.get("usage") in USAGES:
        return c["usage"]
    src, lic = c.get("source", ""), (c.get("licence") or "").upper()
    if src in WEB:
        return "copyright"
    if src == "xkcd" or re.search(r"\bNC\b", lic):
        return "non_commercial"
    if src in MUSEUMS or src in PHOTO_BANKS:
        return "free"
    if lic in ("CC0", "PDM") or re.search("PUBLIC DOMAIN|DOMAINE PUBLIC", lic) or lic.startswith("PD"):
        return "free"
    return "credit"


def credit_line(c: dict, lang: str, changed: bool = False) -> str:
    """The credit to print next to the image, built from the record of the candidate. Creative
    Commons asks to say that an image was cropped or coloured."""
    line = _credit(c, lang == "fr")
    return line + (", modifiée" if lang == "fr" else ", modified") if changed and "CC BY" in line else line


def _credit(c: dict, fr: bool) -> str:
    src, author = c.get("source", ""), (c.get("author") or "").strip()
    public_domain = "domaine public" if fr else "public domain"
    if src in PHOTO_BANKS:
        if not author:
            return PHOTO_BANKS[src]
        head = "Photo" if kind_of(c) == "photo" else "Illustration"
        return "%s%s: %s, %s" % (head, " " if fr else "", author, PHOTO_BANKS[src])
    if src in ("openverse", "flickr"):
        licence = c.get("licence", "")
        return ", ".join(
            x for x in (author, c.get("collection", ""), public_domain if licence == "public domain" else licence) if x
        )
    if src == "xkcd":
        num = re.search(r"xkcd\s*(\d+)", c.get("title", ""))
        return "xkcd %s, Randall Munroe, CC BY-NC 2.5" % num.group(1) if num else "xkcd, Randall Munroe, CC BY-NC 2.5"
    if src == "commons":
        return ", ".join(x for x in (author or "Wikimedia", "Wikimedia Commons", c.get("licence", "")) if x)
    if src in MUSEUMS:
        return ", ".join(x for x in (author, MUSEUMS[src], public_domain) if x)
    if src in WEB:
        host = urllib.parse.urlparse(c.get("page", "")).netloc.replace("www.", "") or "SOURCES.md"
        if c.get("photographer"):
            return ("Photo : %s, d'après %s" if fr else "Photo: %s, via %s") % (c["photographer"], host)
        return ("D'après %s" if fr else "Source: %s") % host
    return author
