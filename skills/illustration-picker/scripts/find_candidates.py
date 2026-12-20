#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Collect candidate illustrations for one slot (a slide, a document section, a block
of a web page) from several sources, for the choice board (build_board.py).

The script does not judge. It fetches, drops obvious noise (logos, thumbnails,
duplicates, banners) and records what it knows about each image, licence included.
The choice is made by eye on the board, by the user.

Sources, all optional and cumulative:
  --pages URL...       images of these web pages, found by the agent's web search.
                       The most productive source, and the only one for a notion
                       with a gesture or a template. Copyrighted: rights to check.
  --commons "query"    Wikimedia Commons, diagrams and photos, licence per file
  --openverse "query"  Creative Commons images (Flickr, iNaturalist, Wikimedia...),
                       no-derivatives licences excluded
  --museums "query"    Metropolitan Museum and Art Institute of Chicago, public
                       domain only: timeless concepts, never a modern notion
  --xkcd "word"        one or two words, the search is an AND on every word
  --unsplash "query"   photos; needs the UNSPLASH_ACCESS_KEY environment variable
  --pixabay "query"    photos, and --pixabay-drawings for illustrations: an object or a
                       metaphor, not a concept; needs PIXABAY_API_KEY

Usage:
    python find_candidates.py --dest illustrations --slot slide-3 \\
        --what "only the survivors are visible" --concept "the plane with bullet holes" \\
        --commons "survivorship bias" --xkcd "survivorship"
    python find_candidates.py --sources

Output: <dest>/_candidates/<slot>/NN-<source>.<ext> and <dest>/_candidates/<slot>.json.
A new run adds to what is there: numbering goes on, the record merges.
"""
import argparse
import hashlib
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from html.parser import HTMLParser
import http.client
from itertools import zip_longest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO, clean, default_lang, read_file, say, setup_console, slug, t, usage_of, write_file  # noqa: E402
from images import image_info  # noqa: E402
from settings import FORMAT, SETTINGS, key  # noqa: E402

LANG = default_lang()

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
# Wikimedia answers 429 to a client posing as a browser and serves the same call to a
# client that gives its tool name. The Art Institute asks for the same in its own header.
UA_TOOL = "illustration-picker/1.0 (+%s)" % REPO
TOOL_HOSTS = ("wikimedia.org", "wikipedia.org")

# A smaller image carries nothing on a 16:9 slide 1800 px wide.
MIN_WIDTH = 500
MIN_BYTES = 15000
MIN_BYTES_DRAWING = 4000  # a flat drawing is light, even 1280 px wide
MIN_BYTES_SVG = 1500
BUSY_WAIT = 3  # seconds
# What is almost never an illustration.
NOISE = re.compile(r"logo|icon|avatar|sprite|badge|favicon|pixel|spacer|banner|"
                   r"header|footer|thumb|placeholder|share|social|emoji|button", re.I)

_ssl_hint_given = False
_proxy_hint_given = [False]


def ascii_url(url):
    """A URL urllib accepts: accents and spaces encoded, existing % escapes kept."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc
    if not host.isascii():
        host = host.encode("idna").decode("ascii")
    keep = "/%:@!$&'()*+,;=~-._"
    return urllib.parse.urlunsplit((p.scheme, host, urllib.parse.quote(p.path, safe=keep),
                                    urllib.parse.quote(p.query, safe=keep + "?"),
                                    urllib.parse.quote(p.fragment, safe=keep)))


MAX_BYTES = 30 * 1024 * 1024  # an image or a page larger than this is not an illustration
DEADLINE = 90  # seconds for one download, whatever the server sends
PER_PAGE = 60  # images kept from one web page at most
MAX_PIXELS = 40_000_000


class Refused(urllib.error.URLError):
    """An address the tool does not open."""


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def public(address):
    """True for an address on the internet; false for this machine, the local network, the
    carrier range 100.64.0.0/10 and every reserved range. An IPv4 address carried in IPv6
    (mapped, 6to4, NAT64 of a phone hotspot) is judged as IPv4, and the old site-local range
    fec0::/10, that Python still counts as global, is refused."""
    ip = ipaddress.ip_address(str(address).split("%")[0])
    if ip.version == 6:
        if ip.is_site_local:
            return False
        high = int(ip) >> 32  # ::a.b.c.d and ::ffff:0:a.b.c.d, two old ways to write an IPv4
        old = high == 0 or high == 0xFFFF0000
        inner = ip.ipv4_mapped or ip.sixtofour or (
            ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if ip in NAT64 or old else None)
        ip = inner or ip
    return ip.is_global and not ip.is_multicast


# The servers of the built-in sources. Behind a proxy that alone knows outside names, these are
# handed to it; any other name only with "trust_proxy": true in the settings, since the proxy
# can also reach the company's own machines.
SOURCE_HOSTS = ("wikimedia.org", "metmuseum.org", "artic.edu", "unsplash.com", "pixabay.com",
                "openverse.org", "xkcd.com", "explainxkcd.com")


def _through_proxy(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme not in urllib.request.getproxies() or urllib.request.proxy_bypass(p.hostname):
        return False
    host = p.hostname.lower().rstrip(".")
    return SETTINGS.get("trust_proxy") is True or any(host == s or host.endswith("." + s) for s in SOURCE_HOSTS)


def check_address(url):
    """http or https on the internet only: a web page can point at file:///, at localhost or at
    a box on the local network, and the tool must not read or call them for it. The address is
    checked again once connected (see _Checked), since a name can change between the two."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Refused("scheme")
    # Nothing but a host and a port: no user name, no backslash, which a proxy may read otherwise
    # than Python ("http://10.0.0.5\\@upload.wikimedia.org/").
    if not re.fullmatch(r"[A-Za-z0-9._\-]+(:\d+)?|\[[0-9A-Fa-f:.]+\](:\d+)?", p.netloc):
        raise Refused("address")
    try:
        addresses = [socket.inet_ntoa(socket.inet_aton(p.hostname))]  # 127.1, 2130706433, 0x7f000001
    except (OSError, UnicodeError):
        try:
            addresses = [a[4][0] for a in socket.getaddrinfo(p.hostname, None)]
        except (socket.gaierror, UnicodeError):
            if _through_proxy(url):
                return  # company and hospital networks: only the proxy knows outside names
            raise Refused("unknown name")
    if not all(public(a) for a in addresses):
        raise Refused("local address")


def _proxy_hosts():
    hosts = set()
    for kind, value in urllib.request.getproxies().items():
        if kind != "no":  # NO_PROXY lists addresses reached directly, not a proxy
            hosts.add(urllib.parse.urlsplit(value if "://" in value else "http://" + value).hostname)
    return hosts


def _check_peer(host, sock):
    # A connection to the configured proxy reaches a box on the local network by nature: the
    # first check holds. Any other connection must end on the internet.
    if host not in _proxy_hosts() and not public(sock.getpeername()[0]):
        sock.close()
        raise Refused("local address")


class _Checked:
    """The address checked once connected, before anything is sent, TLS included."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        create = self._create_connection

        def checked(*a, **k):
            sock = create(*a, **k)
            _check_peer(self.host, sock)
            return sock
        self._create_connection = checked


class _HTTP(_Checked, http.client.HTTPConnection):
    pass


class _HTTPS(_Checked, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS, req, context=self._context)


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """A redirection is checked like the first address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_address(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        # A key never follows a redirection to another server.
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


urllib.request.install_opener(urllib.request.build_opener(CheckedRedirect, _HTTPHandler, _HTTPSHandler))


def read_capped(response):
    """The answer, 30 MB and about 90 seconds at most: a server can send forever, slowly. read1
    returns what has arrived, so that a byte now and then cannot hold a read of 64 KB."""
    chunks, size, end = [], 0, time.monotonic() + DEADLINE
    read = getattr(response, "read1", None) or response.read
    while True:
        chunk = read(65536)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_BYTES or time.monotonic() > end:
            raise Refused("too large or too slow")
        chunks.append(chunk)


def fetch(url, headers=None, binary=False, timeout=25):
    check_address(ascii_url(url))
    h = {"User-Agent": UA,
         "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8" if LANG == "fr" else "en-US,en;q=0.9"}
    host = urllib.parse.urlsplit(url).netloc
    if any(s in host for s in TOOL_HOSTS):
        h["User-Agent"] = UA_TOOL
    if "artic.edu" in host:
        h["AIC-User-Agent"] = UA_TOOL
    # Flickr's image server answers 429 to any request carrying Accept-Language.
    if "staticflickr.com" in host:
        h.pop("Accept-Language", None)
    h.update(headers or {})
    req = urllib.request.Request(ascii_url(url), headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = read_capped(r)
    return d if binary else d.decode("utf-8", "replace")


def explain(err):
    """Short name of a network error; the certificate case gets its fix, once."""
    global _ssl_hint_given
    reason = getattr(err, "reason", err)
    if isinstance(reason, ssl.SSLCertVerificationError) and not _ssl_hint_given:
        _ssl_hint_given = True
        say(LANG, "ssl_hint")
    if isinstance(err, Refused) and str(err.reason) == "unknown name" and _proxy_hosts() \
            and not _proxy_hint_given[0]:
        _proxy_hint_given[0] = True
        say(LANG, "proxy_hint")
    return type(err).__name__


# --- Sources ----------------------------------------------------------------------

# "« The surprised owl » by Lina Moreau", "Photo : Jane Doe", "© John Smith".
# The name starts with a capital: "occupied by post-its" is not a credit.
AUTHOR_IN_CAPTION = re.compile(r"(?:\bpar\b|\bby\b|©|\bphotos?\s*:|\bcr[ée]dits?\s*:)\s*"
                               r"([A-ZÀ-Ý][^,;()«»\"]{1,58}?)\s*\.?\s*$", re.I)


class _Page(HTMLParser):
    """The images of a page, in one pass: src then data-src, and the caption of each image
    inside a <figure>. A parser, not regular expressions: those took hours on a crafted page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.src, self.data_src, self.captions, self.figure, self.caption = [], [], {}, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "img":
            for key, out in (("src", self.src), ("data-src", self.data_src)):
                if a.get(key):
                    out.append(a[key])
                    if self.figure is not None:
                        self.figure[0].append(a[key])
        elif tag == "figure":
            self.figure = ([], [])
        elif tag == "figcaption" and self.figure is not None:
            self.caption = self.figure[1]

    def handle_endtag(self, tag):
        if tag == "figcaption":
            self.caption = None
        elif tag == "figure" and self.figure is not None:
            text = re.sub(r"\s+", " ", " ".join(self.figure[1])).strip()
            for s in self.figure[0] if text else []:
                self.captions[s] = text
            self.figure = None

    def handle_data(self, data):
        if self.caption is not None:
            self.caption.append(data)


def _parse(html):
    p = _Page()
    p.feed(html)
    p.close()
    return p


def img_srcs(html):
    """Image addresses of an HTML fragment, entities decoded (&amp; becomes &)."""
    p = _parse(html)
    return p.src + p.data_src


def captions(html):
    """Caption of each image inside a <figure>, keyed by its address.

    On an article showing a photographer's work, the page author is the journalist;
    the photographer is named only in the caption.
    """
    return _parse(html).captions


def author_from_caption(text):
    m = AUTHOR_IN_CAPTION.search(text or "")
    if not m:
        return ""
    name = m.group(1).strip()
    return name if name[:1].isupper() else ""


def from_pages(urls):
    """Images of web pages: og:image first, then the <img> of the body."""
    found = []
    for page in urls:
        try:
            html = fetch(page, timeout=12)
        except Exception as e:
            say(LANG, "page_skipped", err=explain(e), url=page[:70])
            continue
        title = re.search(r"<title[^>]{0,200}>([^<]{0,500})</title>", html[:200000], re.I)
        title = unescape(re.sub(r"\s+", " ", title.group(1))).strip()[:120] if title else ""
        author = re.search(r'name=["\']author["\'][^>]{0,500}?content=["\']([^"\']+)', html[:200000], re.I)
        author = unescape(author.group(1)) if author else ""
        parsed = _parse(html)
        caption_of = parsed.captions
        srcs = [unescape(m.group(1)) for m in re.finditer(
            r'property=["\']og:image["\'][^>]{0,500}?content=["\']([^"\']+)', html[:200000], re.I)]
        srcs += parsed.src + parsed.data_src
        seen = set()
        for s in srcs[:PER_PAGE * 4]:
            if s.startswith("data:"):
                continue
            try:
                u = urllib.parse.urljoin(page, s)
            except ValueError:
                continue
            if u in seen or NOISE.search(u):
                continue
            seen.add(u)
            c = {"url": u, "page": page, "title": title, "author": author,
                 "source": "page", "licence": "copyright"}
            cap = caption_of.get(s, "")
            if cap:
                c["title"] = cap[:120]
                c["page_title"] = title
                photographer = author_from_caption(cap)
                if photographer:
                    # The photographer becomes the author, the journalist stays recorded.
                    c["photographer"] = c["author"] = photographer
                    c["page_author"] = author
            found.append(c)
    return found


def from_commons(query, n=12):
    """Wikimedia Commons: diagrams and photos, each with its explicit licence."""
    api = ("https://commons.wikimedia.org/w/api.php?action=query&format=json"
           "&generator=search&gsrnamespace=6&gsrlimit=%d&gsrsearch=%s"
           "&prop=imageinfo&iiprop=url|size|extmetadata&iiurlwidth=1600")
    try:
        d = json.loads(fetch(api % (n, urllib.parse.quote(query))))
        if d.get("error"):  # an overloaded search comes as a normal answer, code 200, and often passes the second time
            time.sleep(BUSY_WAIT)
            d = json.loads(fetch(api % (n, urllib.parse.quote(query))))
    except Exception as e:
        say(LANG, "unavailable", source="Commons", err=explain(e))
        return []
    if d.get("error"):
        say(LANG, "unavailable", source="Commons", err=str(d["error"].get("info", ""))[:120])
        return []
    out = []
    for p in (d.get("query", {}).get("pages", {}) or {}).values():
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {}) or {}
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        out.append({
            "url": url, "page": info.get("descriptionurl", ""),
            "title": p.get("title", ""),
            "author": re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", ""))[:80].strip(),
            "licence": meta.get("LicenseShortName", {}).get("value", "see Commons"),
            "source": "commons"})
    return out


def from_museums(query, n=8):
    """Metropolitan Museum and Art Institute of Chicago, public domain only.

    Images of 2000 to 4000 px on a studio background, for timeless concepts (the
    mask, the scales, the conversation); there is no screen or sticky note in a
    museum collection.
    """
    out = []
    try:  # The Met: the search returns ids, each object needs one call.
        # Search v1 answers 410 since 2026-10-01; v1.1 replaces it. Objects stay in v1.
        d = json.loads(fetch("https://collectionapi.metmuseum.org/public/collection/v1.1"
                             "/search?hasImages=true&limit=%d&offset=0&q=%s"
                             % (n, urllib.parse.quote(query))))
        for oid in (d.get("objectIDs") or [])[:n]:
            try:
                o = json.loads(fetch("https://collectionapi.metmuseum.org/public/"
                                     "collection/v1/objects/%d" % oid, timeout=20))
            except Exception:
                continue
            if not o.get("primaryImage") or not o.get("isPublicDomain"):
                continue
            out.append({
                "url": o["primaryImage"], "page": o.get("objectURL", ""),
                "title": (o.get("title") or "")[:110],
                "author": o.get("artistDisplayName") or o.get("culture") or "",
                "licence": "public domain (CC0)", "source": "met"})
    except Exception as e:
        say(LANG, "unavailable", source="Met", err=explain(e))

    try:  # The Art Institute: loose search, most works are under copyright.
        fields = "id,title,image_id,artist_title,is_public_domain"
        d = json.loads(fetch("https://api.artic.edu/api/v1/artworks/search?limit=%d"
                             "&fields=%s&q=%s" % (n * 2, fields, urllib.parse.quote(query))))
        taken = 0
        for a in d.get("data", []):
            if not a.get("image_id") or not a.get("is_public_domain") or taken >= n:
                continue
            out.append({
                # 843 px wide: larger sizes are often refused.
                "url": "https://www.artic.edu/iiif/2/%s/full/843,/0/default.jpg" % a["image_id"],
                "page": "https://www.artic.edu/artworks/%s" % a["id"],
                "title": (a.get("title") or "")[:110],
                "author": a.get("artist_title") or "",
                "licence": "public domain (CC0)", "source": "aic"})
            taken += 1
    except Exception as e:
        say(LANG, "unavailable", source="Art Institute", err=explain(e))
    return out


def unsplash_key():
    return key("unsplash", "UNSPLASH_ACCESS_KEY")


def from_unsplash(query, n=12):
    """Unsplash through its official API: real search, exact author."""
    key = unsplash_key()
    if not key:
        say(LANG, "unsplash_no_key")
        return []
    req = urllib.request.Request(
        "https://api.unsplash.com/search/photos?per_page=%d&content_filter=high&query=%s"
        % (n, urllib.parse.quote(query)),
        headers={"User-Agent": UA, "Authorization": "Client-ID " + key, "Accept-Version": "v1"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            # The demo quota is 50 an hour: saying it avoids discovering it.
            say(LANG, "unsplash_quota", n=r.headers.get("X-Ratelimit-Remaining", "?"))
            d = json.loads(read_capped(r))
    except Exception as e:
        say(LANG, "unavailable", source="Unsplash", err=explain(e))
        return []
    out = []
    for r in d.get("results", []):
        u = r.get("user", {}) or {}
        title = r.get("description") or r.get("alt_description") or ""
        if r.get("sponsorship") or title.lower().startswith("sponsored by"):
            continue  # brand photos slipped into the results
        out.append({
            "url": r["urls"]["raw"] + "&w=1800&q=85",
            "page": r["links"]["html"], "title": title[:120],
            "author": u.get("name", ""), "profile": u.get("links", {}).get("html", ""),
            "licence": "Unsplash License", "source": "unsplash",
            # Unsplash guidelines ask to report the download of a photo actually used:
            # keep_choices.py does it for the kept photos, never for the candidates.
            "download_location": r.get("links", {}).get("download_location", "")})
    return out


def pixabay_key():
    return key("pixabay", "PIXABAY_API_KEY")


def from_pixabay(query, drawings=False, n=12):
    """Pixabay, above all for its drawings: search an object or a metaphor, not a concept.

    1280 px at most with an ordinary key. The site accepts images generated by AI: the API
    flags them (isAiGenerated, missing from its documentation), they are left out. The same
    drawing answers to both types, illustration and vector: it counts once.
    """
    key = pixabay_key()
    if not key:
        say(LANG, "pixabay_no_key")
        return []
    lots = []
    for kind in (("illustration", "vector") if drawings else ("photo",)):
        try:
            # The key travels in the address: never print the address nor the whole error.
            d = json.loads(fetch("https://pixabay.com/api/?" + urllib.parse.urlencode({
                "key": key, "q": query[:100], "image_type": kind, "per_page": max(3, n * 2),
                "min_width": MIN_WIDTH, "safesearch": "true"})))
        except Exception as e:
            say(LANG, "unavailable", source="Pixabay", err=type(e).__name__)
            return []
        lots.append([r for r in d.get("hits", []) if r.get("largeImageURL")])
    found = [r for lot in lots for r in lot]
    if found and not any("isAiGenerated" in r for r in found):
        say(LANG, "pixabay_no_ai_flag")
    once = {r.get("pageURL") or r["largeImageURL"]: r for turn in zip_longest(*lots) for r in turn
            if r and not r.get("isAiGenerated") and not r.get("isLowQuality")}
    return [{"url": r["largeImageURL"], "page": r.get("pageURL", ""), "title": r.get("tags", "")[:120],
             "author": r.get("user", ""), "licence": "Pixabay Content License", "source": "pixabay",
             "kind": "drawing" if drawings else "photo"} for r in list(once.values())[:n]]


# ND (no derivatives) is left out: an image on a slide is almost always cropped.
OPENVERSE_LICENCES = "by,by-sa,by-nc,by-nc-sa,cc0,pdm"
OPENVERSE_COLLECTIONS = {"flickr": "Flickr", "inaturalist": "iNaturalist",
                         "wikimedia": "Wikimedia Commons", "europeana": "Europeana",
                         "met": "Met"}


def openverse_licence(r):
    lic, ver = (r.get("license") or "").lower(), r.get("license_version") or ""
    if lic == "pdm":
        return "public domain"
    if lic == "cc0":
        return "CC0"
    return ("CC %s %s" % (lic.upper(), ver)).strip()


def from_openverse(query, n=16):
    """Openverse: Creative Commons images from Flickr, iNaturalist, Wikimedia, Europeana.

    No key. The anonymous daily quota is printed at each search.
    """
    api = ("https://api.openverse.org/v1/images/?q=%s&page_size=%d&license=%s&mature=false"
           % (urllib.parse.quote(query), n, OPENVERSE_LICENCES))
    try:
        req = urllib.request.Request(api, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            say(LANG, "openverse_quota",
                n=r.headers.get("X-RateLimit-Available-anon_sustained", "?"))
            d = json.loads(read_capped(r))
    except Exception as e:
        say(LANG, "unavailable", source="Openverse", err=explain(e))
        return []
    out = []
    for r in d.get("results", []):
        if not r.get("url"):
            continue
        coll = r.get("source") or r.get("provider") or ""
        out.append({
            "url": r["url"], "page": r.get("foreign_landing_url", ""),
            "title": (r.get("title") or "")[:120],
            "author": (r.get("creator") or "")[:80],
            "licence": openverse_licence(r),
            "collection": OPENVERSE_COLLECTIONS.get(coll, coll.replace("_", " ")),
            "attribution": r.get("attribution", ""),
            "source": "openverse"})
    return out


def from_xkcd(query, n=8):
    """xkcd: the cartoon that says the notion better than a sentence.

    Search through explainxkcd, whose pages are named "1234: Title"; the number then
    brings the official strip and its hidden text (alt). Licence CC BY-NC 2.5.
    """
    api = ("https://www.explainxkcd.com/wiki/api.php?action=query&format=json"
           "&list=search&srlimit=%d&srsearch=%s" % (n, urllib.parse.quote(query)))
    try:
        d = json.loads(fetch(api))
    except Exception as e:
        say(LANG, "unavailable", source="xkcd", err=explain(e))
        return []
    out, seen = [], set()
    if not d.get("query", {}).get("search"):
        say(LANG, "xkcd_empty", q=query)
    for p in d.get("query", {}).get("search", []):
        m = re.match(r"^(\d+)(?:\s*:|$)", p.get("title", "").strip())
        if not m or m.group(1) in seen:
            continue
        num = m.group(1)
        seen.add(num)
        try:
            c = json.loads(fetch("https://xkcd.com/%s/info.0.json" % num))
        except Exception:
            continue
        if not c.get("img"):
            continue
        out.append({
            "url": c["img"], "page": "https://xkcd.com/%s/" % num,
            "title": "xkcd %s, %s" % (num, c.get("safe_title", "")),
            "note": (c.get("alt") or "")[:200],
            "author": "Randall Munroe", "licence": "CC BY-NC 2.5", "source": "xkcd"})
    return out


# --- Collection -------------------------------------------------------------------

def interleave(cands):
    """One candidate of each source in turn: with --keep, the first source asked would
    otherwise fill the whole quota and the others would never show."""
    by_source = {}
    for c in cands:
        by_source.setdefault(c["source"], []).append(c)
    queues = list(by_source.values())
    out = []
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def collect(cands, folder, keep=24, root=None):
    """Download, filter and number the candidates; runs stack, nothing is overwritten."""
    folder.mkdir(parents=True, exist_ok=True)
    kept, seen = [], set()
    numbers = [re.match(r"^(\d+)-", p.name) for p in folder.glob("[0-9]*-*")]
    n = max([int(m.group(1)) for m in numbers if m] or [0])
    for p in folder.glob("[0-9]*-*"):
        try:
            seen.add(hashlib.md5(read_file(p, root or folder)).hexdigest())
        except OSError:
            pass
    for c in cands:
        if len(kept) >= keep:
            break
        try:
            data = fetch(c["url"], binary=True, timeout=30)
        except Exception as e:
            explain(e)
            continue
        kind, w, h = image_info(data)
        if not kind or kind == "svg" or w * h > MAX_PIXELS:
            continue  # an error page, not an image, an SVG (it can carry a script), a decompression bomb
        if len(data) < (MIN_BYTES_SVG if kind == "svg" else MIN_BYTES_DRAWING if c.get("kind") == "drawing" else MIN_BYTES):
            continue
        digest = hashlib.md5(data).hexdigest()
        if digest in seen:
            continue
        # An xkcd strip is small and often very long: it would fail the thresholds.
        strip = c["source"] == "xkcd"
        if kind != "svg":
            if w < (280 if strip else MIN_WIDTH):
                continue
            # Three times wider than high is a banner, not an illustration.
            if h and not strip and (w / h > 4 or h / w > 3):
                continue
        seen.add(digest)
        n += 1
        name = "%02d-%s.%s" % (n, c["source"], kind)
        write_file(folder / name, data, root or folder)
        c = dict({k: clean(v, 300) if isinstance(v, str) and k != "url" else v for k, v in c.items()},
                 file=name, width=w, height=h, bytes=len(data))
        c["usage"] = usage_of(c)
        kept.append(c)
        print("  %-18s %5d x %-5d %-9s %s" % (name, w, h, c["source"], c.get("title", "")[:45]))
    return kept


def gather(dest, slot, cands, what="", concept="", keep=24):
    """Download the candidates found and add them to the record of the slot.

    What the record already holds (recommendations, images set aside, frame) survives a new run.
    """
    name = slug(slot)
    base = Path(dest) / FORMAT.folder
    path = base / (name + ".json")
    old = FORMAT.read_record(path, dest) if path.exists() else {}
    if concept:
        cands = [dict(c, concept=concept) for c in cands]
    say(LANG, "downloading", slot=slot, n=len(cands))
    kept = collect(interleave(cands), base / name, keep, root=dest)
    record = dict(old, slot=slot, what=what or old.get("what", ""), recommended=old.get("recommended", []),
                  candidates=old.get("candidates", []) + kept)
    FORMAT.write_record(path, record, dest)
    say(LANG, "added", n=len(kept), total=len(record["candidates"]), file=path)
    return kept


def sources_status(names=None):
    """Which sources are open; names gives other names to the options."""
    rows = [("--pages", True, "src_pages"), ("--commons", True, "src_commons"),
            ("--openverse", True, "src_openverse"), ("--museums", True, "src_museums"),
            ("--xkcd", True, "src_xkcd"), ("--unsplash", bool(unsplash_key()), "src_unsplash"),
            ("--pixabay", bool(pixabay_key()), "src_pixabay")]
    for flag, is_open, text in rows:
        print("  %-12s %-7s %s" % ((names or {}).get(flag, flag), t(LANG, "open" if is_open else "closed"), t(LANG, text)))
    if not all(is_open for _, is_open, _ in rows):
        say(LANG, "how_to_open")


def main(argv=None):
    global LANG
    setup_console()
    ap = argparse.ArgumentParser(description="Collect candidate illustrations for one slot")
    ap.add_argument("--sources", action="store_true", help="say which sources are open, then exit")
    ap.add_argument("--dest", help="folder where the chosen images will go")
    ap.add_argument("--slot", help="name of the place that needs an image, e.g. slide-3")
    ap.add_argument("--what", default="", help="what the image must teach, shown on the board")
    ap.add_argument("--concept", default="",
                    help="the idea searched in this run, e.g. \"the sieve\"; runs stack")
    ap.add_argument("--pages", nargs="*", default=[], help="web pages to search for images")
    ap.add_argument("--commons", default="")
    ap.add_argument("--openverse", default="")
    ap.add_argument("--museums", default="")
    ap.add_argument("--xkcd", default="")
    ap.add_argument("--unsplash", default="")
    ap.add_argument("--pixabay", default="", help="photos")
    ap.add_argument("--pixabay-drawings", default="", help="illustrations and vector drawings")
    ap.add_argument("--keep", type=int, default=24, help="maximum candidates kept in this run")
    ap.add_argument("--lang", choices=("fr", "en"), help="language of the messages")
    a = ap.parse_args(argv)
    if a.lang:
        LANG = a.lang

    if a.sources:
        sources_status()
        return 0
    if not (a.slot and a.dest):
        ap.error(t(LANG, "need_slot"))
    if re.search(r"[=?#]", a.slot):
        say(LANG, "bad_slot", slot=a.slot)
        return 2

    cands = []
    if a.pages:
        cands += from_pages(a.pages)
    if a.commons:
        cands += from_commons(a.commons)
    if a.xkcd:
        cands += from_xkcd(a.xkcd)
    if a.museums:
        cands += from_museums(a.museums)
    if a.unsplash:
        cands += from_unsplash(a.unsplash)
    if a.pixabay:
        cands += from_pixabay(a.pixabay)
    if a.pixabay_drawings:
        cands += from_pixabay(a.pixabay_drawings, drawings=True)
    if a.openverse:
        cands += from_openverse(a.openverse)
    if not cands:
        say(LANG, "nothing")
        return 1

    gather(a.dest, a.slot, cands, a.what, a.concept, a.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
