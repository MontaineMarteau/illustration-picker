"""Every download of the tool: http or https on the internet only, checked again once connected,
capped in size and in time.

A web page or an API answer can point at file:///, at this computer or at a box on the local
network: the tool must not read nor call them for it. Behind a proxy, the proxy has the last
word on the address (README, "Proxy").
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from functools import cache

import settings
from messages import lang, say
from rules import host_in

REPO = "https://github.com/MontaineMarteau/illustration-picker"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
# Wikimedia answers 429 to a client posing as a browser and serves the same call to a client
# that gives its tool name. The Art Institute asks for the same in its own header.
UA_TOOL = "illustration-picker/2.0 (+%s)" % REPO
TOOL_HOSTS = ("wikimedia.org", "wikipedia.org")
# The servers of the built-in sources. Behind a proxy that alone knows outside names, these are
# handed to it; any other name only with "trust_proxy": true, since the proxy can also reach
# the company's own machines.
SOURCE_HOSTS = (
    "wikimedia.org",
    "metmuseum.org",
    "artic.edu",
    "unsplash.com",
    "pixabay.com",
    "openverse.org",
    "xkcd.com",
    "explainxkcd.com",
)
MAX_BYTES = 30 * 1024 * 1024  # an image or a page larger than this is not an illustration
DEADLINE = 90  # seconds for one download, whatever the server sends
NAT64 = ipaddress.ip_network("64:ff9b::/96")


class AddressRefused(urllib.error.URLError):
    """An address the tool does not open, or an answer it does not read. code says why: scheme,
    address, unknown_name, local_address, too_large, too_slow."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def ascii_url(url: str) -> str:
    """A URL urllib accepts: accents and spaces encoded, existing % escapes kept."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode("ascii")
    keep = "/%:@!$&'()*+,;=~-._"
    return urllib.parse.urlunsplit(
        (
            p.scheme,
            host,
            urllib.parse.quote(p.path, safe=keep),
            urllib.parse.quote(p.query, safe=keep + "?"),
            urllib.parse.quote(p.fragment, safe=keep),
        )
    )


def public(address: str) -> bool:
    """True for an address on the internet; false for this machine, the local network, the
    carrier range 100.64.0.0/10 and every reserved range. An IPv4 address carried in IPv6
    (mapped, 6to4, NAT64 of a phone hotspot, and the two old forms ::a.b.c.d and
    ::ffff:0:a.b.c.d) is judged as IPv4, and the old site-local range fec0::/10, that Python
    still counts as global, is refused."""
    ip = ipaddress.ip_address(str(address).split("%")[0])
    if ip.version == 6:
        if ip.is_site_local:
            return False
        high = int(ip) >> 32
        carried = ip in NAT64 or high in (0, 0xFFFF0000)
        ip = ip.ipv4_mapped or ip.sixtofour or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if carried else ip)
    return ip.is_global and not ip.is_multicast


def _proxy_hosts() -> set[str]:
    """The hosts of the proxies set on this machine; NO_PROXY lists addresses reached directly."""
    return {
        urllib.parse.urlsplit(v if "://" in v else "http://" + v).hostname or ""
        for kind, v in urllib.request.getproxies().items()
        if kind != "no"
    }


def _through_proxy(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    if p.scheme not in urllib.request.getproxies() or urllib.request.proxy_bypass(p.hostname or ""):
        return False
    return settings.get()["trust_proxy"] is True or host_in(p.hostname, SOURCE_HOSTS)


def check_address(url: str) -> None:
    """AddressRefused unless url is http or https on the internet. The address is checked again
    once connected (_Checked), since a name can change between the two."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise AddressRefused("scheme")
    # Nothing but a host and a port: no user name, no backslash, which a proxy may read otherwise
    # than Python ("http://10.0.0.5\@upload.wikimedia.org/").
    if not re.fullmatch(r"[A-Za-z0-9._\-]+(:\d+)?|\[[0-9A-Fa-f:.]+\](:\d+)?", p.netloc):
        raise AddressRefused("address")
    try:
        addresses = [socket.inet_ntoa(socket.inet_aton(p.hostname))]  # 127.1, 2130706433, 0x7f000001
    except (OSError, UnicodeError):
        try:
            addresses = [a[4][0] for a in socket.getaddrinfo(p.hostname, None)]
        except (socket.gaierror, UnicodeError):
            if _through_proxy(url):
                return  # company and hospital networks: only the proxy knows outside names
            raise AddressRefused("unknown_name") from None
    if not all(public(a) for a in addresses):
        raise AddressRefused("local_address")


class _Checked:
    """A connection whose address is checked once connected, before anything is sent, TLS
    included. A connection to the configured proxy reaches a box of the local network by
    nature: the first check holds for it."""

    host: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[call-arg]
        create = self._create_connection  # type: ignore[has-type]

        def checked(*a: object, **k: object) -> socket.socket:
            sock = create(*a, **k)
            if self.host not in _proxy_hosts() and not public(sock.getpeername()[0]):
                sock.close()
                raise AddressRefused("local_address")
            return sock

        self._create_connection = checked


class _HTTP(_Checked, http.client.HTTPConnection):
    pass


class _HTTPS(_Checked, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_HTTP, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_HTTPS, req, context=self._context)  # type: ignore[attr-defined]


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """A redirection is checked like the first address; a key never follows it elsewhere."""

    def redirect_request(
        self, req: urllib.request.Request, fp: object, code: int, msg: str, headers: Message, newurl: str
    ) -> urllib.request.Request | None:
        check_address(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


@cache
def opener() -> urllib.request.OpenerDirector:
    """The opener of the tool, built on first use; the rest of the process keeps its own."""
    return urllib.request.build_opener(CheckedRedirect, _HTTPHandler, _HTTPSHandler)


def read_capped(response: http.client.HTTPResponse) -> bytes:
    """The answer, 30 MB and about 90 seconds at most: a server can send forever, slowly. read1
    returns what has arrived, so that a byte now and then cannot hold a read of 64 KB."""
    chunks, size, end = [], 0, time.monotonic() + DEADLINE
    read = getattr(response, "read1", None) or response.read
    while True:
        chunk = read(65536)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_BYTES:
            raise AddressRefused("too_large")
        if time.monotonic() > end:
            raise AddressRefused("too_slow")
        chunks.append(chunk)


def _headers(url: str, more: dict | None) -> dict:
    host = urllib.parse.urlsplit(url).hostname
    h = {
        "User-Agent": UA_TOOL if host_in(host, TOOL_HOSTS) else UA,
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8" if lang() == "fr" else "en-US,en;q=0.9",
    }
    if host_in(host, ("artic.edu",)):
        h["AIC-User-Agent"] = UA_TOOL
    # Flickr's image server answers 429 to any request carrying Accept-Language.
    if host_in(host, ("staticflickr.com",)):
        h.pop("Accept-Language")
    h.update(more or {})
    return h


def fetch(url: str, headers: dict | None = None, timeout: float = 25) -> bytes:
    """The body of url, through the checks of this module."""
    return fetch_with_headers(url, headers, timeout)[0]


def fetch_text(url: str, headers: dict | None = None, timeout: float = 25) -> str:
    return fetch(url, headers, timeout).decode("utf-8", "replace")


def fetch_with_headers(url: str, headers: dict | None = None, timeout: float = 25) -> tuple[bytes, Message]:
    """(body, headers of the answer): a quota is said in the headers."""
    url = ascii_url(url)
    check_address(url)
    req = urllib.request.Request(url, headers=_headers(url, headers))
    with opener().open(req, timeout=timeout) as r:
        return read_capped(r), r.headers


_hints: set[str] = set()


def hint_once(err: BaseException) -> None:
    """The fix of a network failure that has one, said once in a run: certificates missing on
    a Mac, a proxy that alone knows outside names."""
    inner = getattr(err, "reason", err)
    key = (
        "ssl_hint"
        if isinstance(inner, ssl.SSLCertVerificationError)
        else "proxy_hint"
        if getattr(err, "code", None) == "unknown_name" and _proxy_hosts()
        else ""
    )
    if key and key not in _hints:
        _hints.add(key)
        say(key)
