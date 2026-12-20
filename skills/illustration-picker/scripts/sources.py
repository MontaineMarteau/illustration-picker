"""The sources of candidate images. Each one turns a query into leads: {"url", "page", "title",
"author", "licence", "source", ...}, downloaded later by find_candidates.collect(). SOURCES
lists them once: the options of find_candidates.py, the list of --sources and the order of the
search come from it.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from itertools import zip_longest

import settings
from messages import option, reason, say, t
from net import fetch, fetch_text, fetch_with_headers, hint_once

MIN_WIDTH = 500  # px; a smaller image carries nothing on a 16:9 slide 1800 px wide
BUSY_WAIT = 3  # seconds before asking Commons again
PAGE_LEADS = 240  # image addresses looked at in one web page at most
TITLE = 120  # characters of a page title kept
PAGE_CHARS = 2_000_000  # characters of a web page read; a usual page has far fewer
CLOSE_BUDGET = 5  # seconds to read what follows a tag or comment left open (see read_page)
# What is almost never an illustration.
NOISE = re.compile(
    r"logo|icon|avatar|sprite|badge|favicon|pixel|spacer|banner|"
    r"header|footer|thumb|placeholder|share|social|emoji|button",
    re.I,
)
# "« The surprised owl » by Lina Moreau", "Photo : Jane Doe", "© John Smith".
# The name starts with a capital: "occupied by post-its" is not a credit.
AUTHOR_IN_CAPTION = re.compile(
    r"(?:\bpar\b|\bby\b|©|\bphotos?\s*:|\bcr[ée]dits?\s*:)\s*"
    r"([A-ZÀ-Ý][^,;()«»\"]{1,58}?)\s*\.?\s*$",
    re.I,
)


def _unavailable(source: str, e: BaseException) -> list:
    hint_once(e)
    say("unavailable", source=source, err=reason(e))
    return []


def _json(url: str, headers: dict | None = None, timeout: float = 25) -> dict:
    d = json.loads(fetch(url, headers, timeout))
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    return d


# --- Web pages ----------------------------------------------------------------------------


class PageRefused(ValueError):
    """A web page given up. code says why: too_slow."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Page(HTMLParser):
    """What a page says of its images, in one pass: title, author, og:image, the src then the
    data-src of its <img>, and the caption of each image inside a <figure>. A parser, not
    regular expressions: those took hours on a crafted page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.author, self.og = "", "", []
        self.src, self.data_src, self.captions = [], [], {}
        self._figure: tuple[list, list] | None = None
        self._text: list | None = None
        self._in_title = False
        self._deadline: float | None = None  # set by close_within

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "title":
            self._in_title = not self.title
        elif tag == "meta" and a.get("name", "").lower() == "author" and not self.author:
            self.author = a.get("content", "")
        elif tag == "meta" and a.get("property", "").lower() == "og:image" and a.get("content"):
            self.og.append(a["content"])
        elif tag == "img":
            for key, out in (("src", self.src), ("data-src", self.data_src)):
                if a.get(key):
                    out.append(a[key])
                    if self._figure is not None:
                        self._figure[0].append(a[key])
        elif tag == "figure":
            self._figure = ([], [])
        elif tag == "figcaption" and self._figure is not None:
            self._text = self._figure[1]

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "figcaption":
            self._text = None
        elif tag == "figure" and self._figure is not None:
            text = re.sub(r"\s+", " ", " ".join(self._figure[1])).strip()
            for s in self._figure[0] if text else []:
                self.captions[s] = text
            self._figure = None

    def handle_data(self, data: str) -> None:
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise PageRefused("too_slow")
        if self._in_title and len(self.title) < TITLE:  # a title left open must not grow with the page
            self.title += data[:TITLE]
        if self._text is not None:
            self._text.append(data)

    def close_within(self, seconds: float) -> None:
        """close(), given up with PageRefused("too_slow") once seconds have passed."""
        self._deadline = time.monotonic() + seconds
        self.close()

    @property
    def images(self) -> list[str]:
        """og:image first, then the <img> of the body."""
        return self.og + self.src + self.data_src


def read_page(html: str) -> Page:
    """The first PAGE_CHARS characters of html, read. PageRefused("too_slow") when what follows
    the first tag or comment left open takes more than CLOSE_BUDGET to read: Python releases
    before the 2025 fix of HTMLParser (CVE-2025-6069), the last python.org installers of 3.10
    to 3.12 among them, read it in quadratic time, hours for a crafted page of 1 MB. There a
    crafted page costs CLOSE_BUDGET plus two readings of PAGE_CHARS, a few seconds."""
    p = Page()
    p.feed(html[:PAGE_CHARS])  # linear on every release: what is left open waits for close()
    p.close_within(CLOSE_BUDGET)
    return p


def author_from_caption(text: str) -> str:
    """The photographer named in a caption: on an article showing their work, the page author
    is the journalist."""
    m = AUTHOR_IN_CAPTION.search(text or "")
    name = m.group(1).strip() if m else ""
    return name if name[:1].isupper() else ""


def from_pages(urls: list[str]) -> list[dict]:
    """Images of web pages: og:image first, then the <img> of the body."""
    found = []
    for page in urls:
        try:
            p = read_page(fetch_text(page, timeout=12))
        except Exception as e:  # a page that cannot be read must not stop the others
            hint_once(e)
            say("page_skipped", err=reason(e), url=page[:70])
            continue
        title, seen = re.sub(r"\s+", " ", p.title).strip()[:TITLE], set()
        for s in p.images[:PAGE_LEADS]:
            if s.startswith("data:"):
                continue
            try:
                u = urllib.parse.urljoin(page, s)
            except ValueError:
                continue
            if u in seen or NOISE.search(u):
                continue
            seen.add(u)
            c = {"url": u, "page": page, "title": title, "author": p.author, "source": "page", "licence": "copyright"}
            cap = p.captions.get(s, "")
            if cap:
                c.update(title=cap[:120], page_title=title)
                photographer = author_from_caption(cap)
                if photographer:
                    # The photographer becomes the author, the journalist stays recorded.
                    c.update(photographer=photographer, author=photographer, page_author=p.author)
            found.append(c)
    return found


# --- Image banks and collections -----------------------------------------------------------


def from_commons(query: str, n: int = 12) -> list[dict]:
    """Wikimedia Commons: diagrams and photos, each with its explicit licence."""
    api = (
        "https://commons.wikimedia.org/w/api.php?action=query&format=json"
        "&generator=search&gsrnamespace=6&gsrlimit=%d&gsrsearch=%s"
        "&prop=imageinfo&iiprop=url|size|extmetadata&iiurlwidth=1600" % (n, urllib.parse.quote(query))
    )
    try:
        d = _json(api)
        if d.get("error"):  # an overloaded search comes as a normal answer, code 200, and often passes the second time
            time.sleep(BUSY_WAIT)
            d = _json(api)
    except Exception as e:
        return _unavailable("Commons", e)
    if d.get("error"):
        say("unavailable", source="Commons", err=str(d["error"].get("info", ""))[:120])
        return []
    out = []
    for p in (d.get("query", {}).get("pages", {}) or {}).values():
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {}) or {}
        url = info.get("thumburl") or info.get("url")
        if url:
            out.append(
                {
                    "url": url,
                    "page": info.get("descriptionurl", ""),
                    "title": p.get("title", ""),
                    "author": re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", ""))[:80].strip(),
                    "licence": meta.get("LicenseShortName", {}).get("value", "see Commons"),
                    "source": "commons",
                }
            )
    return out


def _from_met(query: str, n: int) -> list[dict]:
    """The Met: the search returns ids, each object needs one call."""
    out, skipped = [], 0
    # Search v1 answers 410 since 2026-10-01; v1.1 replaces it. Objects stay in v1.
    d = _json(
        "https://collectionapi.metmuseum.org/public/collection/v1.1/search?hasImages=true&limit=%d&offset=0&q=%s"
        % (n, urllib.parse.quote(query))
    )
    for oid in (d.get("objectIDs") or [])[:n]:
        try:
            o = _json("https://collectionapi.metmuseum.org/public/collection/v1/objects/%d" % oid, timeout=20)
        except Exception:  # one object that does not answer does not stop the others
            skipped += 1
            continue
        if o.get("primaryImage") and o.get("isPublicDomain"):
            out.append(
                {
                    "url": o["primaryImage"],
                    "page": o.get("objectURL", ""),
                    "title": (o.get("title") or "")[:110],
                    "author": o.get("artistDisplayName") or o.get("culture") or "",
                    "licence": "public domain (CC0)",
                    "source": "met",
                }
            )
    if skipped:
        say("skipped_objects", source="Met", n=skipped)
    return out


def _from_aic(query: str, n: int) -> list[dict]:
    """The Art Institute: loose search, most works are under copyright."""
    d = _json(
        "https://api.artic.edu/api/v1/artworks/search?limit=%d&fields=id,title,image_id,artist_title,"
        "is_public_domain&q=%s" % (n * 2, urllib.parse.quote(query))
    )
    works = [a for a in d.get("data", []) if a.get("image_id") and a.get("is_public_domain")][:n]
    # 843 px wide: larger sizes are often refused.
    return [
        {
            "url": "https://www.artic.edu/iiif/2/%s/full/843,/0/default.jpg" % a["image_id"],
            "page": "https://www.artic.edu/artworks/%s" % a["id"],
            "title": (a.get("title") or "")[:110],
            "author": a.get("artist_title") or "",
            "licence": "public domain (CC0)",
            "source": "aic",
        }
        for a in works
    ]


def from_museums(query: str, n: int = 8) -> list[dict]:
    """Metropolitan Museum and Art Institute of Chicago, public domain only: images of 2000 to
    4000 px on a studio background, for timeless concepts (the mask, the scales, the
    conversation); there is no screen nor sticky note in a museum collection."""
    out = []
    for name, find in (("Met", _from_met), ("Art Institute", _from_aic)):
        try:
            out += find(query, n)
        except Exception as e:
            _unavailable(name, e)
    return out


def unsplash_key() -> str:
    return settings.key("unsplash", "UNSPLASH_ACCESS_KEY")


def from_unsplash(query: str, n: int = 12) -> list[dict]:
    """Unsplash through its official API: real search, exact author."""
    key = unsplash_key()
    if not key:
        say("unsplash_no_key")
        return []
    try:
        body, headers = fetch_with_headers(
            "https://api.unsplash.com/search/photos?per_page=%d&content_filter=high&query=%s" % (n, urllib.parse.quote(query)),
            {"Authorization": "Client-ID " + key, "Accept-Version": "v1"},
        )
        d = json.loads(body)
    except Exception as e:
        return _unavailable("Unsplash", e)
    # The demo quota is 50 an hour: saying it avoids discovering it.
    say("unsplash_quota", n=headers.get("X-Ratelimit-Remaining", "?"))
    out = []
    for r in d.get("results", []):
        u = r.get("user", {}) or {}
        title = r.get("description") or r.get("alt_description") or ""
        if r.get("sponsorship") or title.lower().startswith("sponsored by"):
            continue  # brand photos slipped into the results
        out.append(
            {
                "url": r["urls"]["raw"] + "&w=1800&q=85",
                "page": r["links"]["html"],
                "title": title[:120],
                "author": u.get("name", ""),
                "profile": u.get("links", {}).get("html", ""),
                "licence": "Unsplash License",
                "source": "unsplash",
                # Unsplash guidelines ask to report the download of a photo actually used:
                # keep_choices.py does it for the kept photos, never for the candidates.
                "download_location": r.get("links", {}).get("download_location", ""),
            }
        )
    return out


def pixabay_key() -> str:
    return settings.key("pixabay", "PIXABAY_API_KEY")


def from_pixabay(query: str, drawings: bool = False, n: int = 12) -> list[dict]:
    """Pixabay, above all for its drawings: search an object or a metaphor, not a concept.

    1280 px at most with an ordinary key. The site accepts images generated by AI: the API flags
    them (isAiGenerated, missing from its documentation), they are left out. The same drawing
    answers to both types, illustration and vector: it counts once.
    """
    key = pixabay_key()
    if not key:
        say("pixabay_no_key")
        return []
    lots = []
    for kind in ("illustration", "vector") if drawings else ("photo",):
        try:
            # The key travels in the address: the error says its reason only, never the address.
            d = _json(
                "https://pixabay.com/api/?"
                + urllib.parse.urlencode(
                    {
                        "key": key,
                        "q": query[:100],
                        "image_type": kind,
                        "per_page": max(3, n * 2),
                        "min_width": MIN_WIDTH,
                        "safesearch": "true",
                    }
                )
            )
        except Exception as e:
            return _unavailable("Pixabay", e)
        lots.append([r for r in d.get("hits", []) if r.get("largeImageURL")])
    found = [r for lot in lots for r in lot]
    if found and not any("isAiGenerated" in r for r in found):
        say("pixabay_no_ai_flag")
    once = {
        r.get("pageURL") or r["largeImageURL"]: r
        for turn in zip_longest(*lots)
        for r in turn
        if r and not r.get("isAiGenerated") and not r.get("isLowQuality")
    }
    return [
        {
            "url": r["largeImageURL"],
            "page": r.get("pageURL", ""),
            "title": r.get("tags", "")[:120],
            "author": r.get("user", ""),
            "licence": "Pixabay Content License",
            "source": "pixabay",
            "kind": "drawing" if drawings else "photo",
        }
        for r in list(once.values())[:n]
    ]


def from_pixabay_drawings(query: str) -> list[dict]:
    return from_pixabay(query, drawings=True)


# ND (no derivatives) is left out: an image on a slide is almost always cropped.
OPENVERSE_LICENCES = "by,by-sa,by-nc,by-nc-sa,cc0,pdm"
OPENVERSE_COLLECTIONS = {
    "flickr": "Flickr",
    "inaturalist": "iNaturalist",
    "wikimedia": "Wikimedia Commons",
    "europeana": "Europeana",
    "met": "Met",
}


def openverse_licence(r: dict) -> str:
    lic, ver = (r.get("license") or "").lower(), r.get("license_version") or ""
    return "public domain" if lic == "pdm" else "CC0" if lic == "cc0" else ("CC %s %s" % (lic.upper(), ver)).strip()


def from_openverse(query: str, n: int = 16) -> list[dict]:
    """Openverse: Creative Commons images from Flickr, iNaturalist, Wikimedia, Europeana. No key;
    the anonymous daily quota is said at each search."""
    try:
        body, headers = fetch_with_headers(
            "https://api.openverse.org/v1/images/?q=%s&page_size=%d&license=%s&mature=false"
            % (urllib.parse.quote(query), n, OPENVERSE_LICENCES)
        )
        d = json.loads(body)
    except Exception as e:
        return _unavailable("Openverse", e)
    say("openverse_quota", n=headers.get("X-RateLimit-Available-anon_sustained", "?"))
    out = []
    for r in d.get("results", []):
        if r.get("url"):
            coll = r.get("source") or r.get("provider") or ""
            out.append(
                {
                    "url": r["url"],
                    "page": r.get("foreign_landing_url", ""),
                    "title": (r.get("title") or "")[:120],
                    "author": (r.get("creator") or "")[:80],
                    "licence": openverse_licence(r),
                    "collection": OPENVERSE_COLLECTIONS.get(coll, coll.replace("_", " ")),
                    "attribution": r.get("attribution", ""),
                    "source": "openverse",
                }
            )
    return out


def from_xkcd(query: str, n: int = 8) -> list[dict]:
    """xkcd: the cartoon that says the notion better than a sentence. Search through explainxkcd,
    whose pages are named "1234: Title"; the number then brings the official strip and its
    hidden text (alt). Licence CC BY-NC 2.5."""
    try:
        d = _json(
            "https://www.explainxkcd.com/wiki/api.php?action=query&format=json&list=search&srlimit=%d&srsearch=%s"
            % (n, urllib.parse.quote(query))
        )
    except Exception as e:
        return _unavailable("xkcd", e)
    hits = d.get("query", {}).get("search") or []
    if not hits:
        say("xkcd_empty", q=query)
    numbers = list(dict.fromkeys(m.group(1) for p in hits if (m := re.match(r"^(\d+)(?:\s*:|$)", p.get("title", "").strip()))))
    out, skipped = [], 0
    for num in numbers:
        try:
            c = _json("https://xkcd.com/%s/info.0.json" % num)
        except Exception:  # one strip that does not answer does not stop the others
            skipped += 1
            continue
        if c.get("img"):
            out.append(
                {
                    "url": c["img"],
                    "page": "https://xkcd.com/%s/" % num,
                    "title": "xkcd %s, %s" % (num, c.get("safe_title", "")),
                    "note": (c.get("alt") or "")[:200],
                    "author": "Randall Munroe",
                    "licence": "CC BY-NC 2.5",
                    "source": "xkcd",
                }
            )
    if skipped:
        say("skipped_objects", source="xkcd", n=skipped)
    return out


# --- The list ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    flag: str  # the option of find_candidates.py
    find: Callable[..., list[dict]]  # query (or list of pages) -> leads
    text: str  # its line in --sources, a key of messages.MESSAGES
    help: str  # its line in --help
    is_open: Callable[[], bool] = lambda: True
    listed: bool = True  # a variant of a source shares its line

    @property
    def name(self) -> str:
        return self.flag.lstrip("-").replace("-", "_")


# In the order of the search: collect() then takes one image of each source in turn.
SOURCES = (
    Source("--pages", from_pages, "src_pages", "web pages to search for images"),
    Source("--commons", from_commons, "src_commons", "a query for Wikimedia Commons"),
    Source("--xkcd", from_xkcd, "src_xkcd", "one or two words for xkcd"),
    Source("--museums", from_museums, "src_museums", "a query for the Met and the Art Institute of Chicago"),
    Source("--unsplash", from_unsplash, "src_unsplash", "a query for Unsplash photos (your key)", lambda: bool(unsplash_key())),
    Source("--pixabay", from_pixabay, "src_pixabay", "a query for Pixabay photos (your key)", lambda: bool(pixabay_key())),
    Source(
        "--pixabay-drawings",
        from_pixabay_drawings,
        "src_pixabay",
        "a query for Pixabay illustrations and vector drawings",
        lambda: bool(pixabay_key()),
        listed=False,
    ),
    Source("--openverse", from_openverse, "src_openverse", "a query for Openverse, Creative Commons images"),
)


def sources_status() -> None:
    """Which sources are open, and how to open the others."""
    listed = [s for s in SOURCES if s.listed]
    for s in listed:
        print("  %-12s %-7s %s" % (option(s.flag), t("open" if s.is_open() else "closed"), t(s.text)))
    if not all(s.is_open() for s in listed):
        say("how_to_open")
