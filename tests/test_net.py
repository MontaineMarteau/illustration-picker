"""net.py: http or https on the internet only, checked again once connected; answers capped in
size and time; the headers each server needs, and no key that follows a redirection elsewhere."""

import http.server
import socket
import threading
import time
import urllib.error
import urllib.request
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import net
from helpers import Case, Response


def no_dns(*a, **k):
    raise socket.gaierror("no DNS")


class Addresses(Case):
    def test_only_http_and_https_on_the_internet(self):
        local = self.root / "x.png"
        local.write_bytes(b"x")
        for url in (
            local.as_uri(),
            "ftp://example.org/x.png",
            "http://localhost/x",
            "http://127.0.0.1:8080/x",
            "http://192.168.1.1/admin",
            "http://169.254.169.254/latest",
            "http://[::1]/x",
        ):
            with self.assertRaises(net.AddressRefused, msg=url):
                net.fetch(url)

    def test_every_form_of_a_local_address_is_refused(self):
        for url in (
            "http://127.1/x",
            "http://2130706433/x",
            "http://0x7f000001/x",
            "http://0177.0.0.1/x",
            "http://100.100.100.100/x",
            "http://[::ffff:127.0.0.1]/x",
            "http://[fec0::1]/x",
        ):
            with self.assertRaises(net.AddressRefused, msg=url):
                net.check_address(url)
        with mock.patch.object(socket, "getaddrinfo", no_dns), self.assertRaises(net.AddressRefused):
            net.check_address("http://unknown-name.example/x")

    def test_an_address_a_proxy_may_read_otherwise_is_refused(self):
        for url in (
            "http://10.0.0.5\\@upload.wikimedia.org/x.png",
            "http://user:pw@upload.wikimedia.org/x.png",
            "http://upload.wikimedia.org%2e/x.png",
        ):
            with self.assertRaises(net.AddressRefused, msg=url):
                net.check_address(url)

    def test_an_ipv4_carried_in_ipv6_is_judged_as_ipv4(self):
        for local in (
            "64:ff9b::7f00:1",
            "64:ff9b::a00:1",
            "2002:7f00:1::",
            "::ffff:192.168.1.1",
            "::a00:1",
            "::ffff:0:a00:1",
            "::1",
        ):
            self.assertFalse(net.public(local), local)
        for internet in ("64:ff9b::5db8:d822", "2a00:1450:4007:80f::200e", "93.184.216.34"):
            self.assertTrue(net.public(internet), internet)


class Proxy(Case):
    def test_behind_a_proxy_that_alone_knows_names_the_sources_go_through(self):
        with mock.patch.object(socket, "getaddrinfo", no_dns):
            with mock.patch.object(urllib.request, "getproxies", dict), self.assertRaises(net.AddressRefused):
                net.check_address("https://upload.wikimedia.org/x.jpg")
            with (
                mock.patch.object(urllib.request, "getproxies", lambda: {"https": "http://proxy.corp:8080"}),
                mock.patch.object(urllib.request, "proxy_bypass", lambda host: False),
            ):
                net.check_address("https://upload.wikimedia.org/x.jpg")
                with self.assertRaises(net.AddressRefused):
                    net.check_address("https://127.1/x.jpg")

    def test_behind_a_proxy_a_page_needs_trust_proxy(self):
        proxies = {"http": "http://proxy.corp:8080"}
        with (
            mock.patch.object(socket, "getaddrinfo", no_dns),
            mock.patch.object(urllib.request, "getproxies", lambda: proxies),
            mock.patch.object(urllib.request, "proxy_bypass", lambda host: False),
        ):
            for url in ("http://10.0.0.5.nip.io/x", "http://printer.internal/x", "http://evil-wikimedia.org/x"):
                with self.assertRaises(net.AddressRefused, msg=url):
                    net.check_address(url)
            self.configure(trust_proxy=True)
            net.check_address("http://printer.internal/x")
            with self.assertRaises(net.AddressRefused):
                net.check_address("http://10.0.0.5/x")


class Connection(Case):
    def test_the_address_is_checked_again_once_connected(self):
        """A name that turned local after the first check, NO_PROXY set as in many companies."""
        received = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        patches = mock.patch.object(net, "check_address"), mock.patch.dict("os.environ", {"NO_PROXY": "*"})
        with patches[0], patches[1], self.assertRaises(urllib.error.URLError) as caught:
            net.fetch("http://127.0.0.1:%d/" % server.server_port)
        self.assertIsInstance(caught.exception.reason, net.AddressRefused)
        self.assertEqual(received, [])

    def test_a_redirection_to_the_local_network_is_refused(self):
        with self.assertRaises(net.AddressRefused):
            net.CheckedRedirect().redirect_request(None, None, 302, "", {}, "http://10.0.0.1/x")

    def test_a_key_does_not_follow_a_redirection_elsewhere(self):
        req = urllib.request.Request("https://api.unsplash.com/photos/x/download", headers={"Authorization": "Client-ID k"})
        with mock.patch.object(net, "check_address"):
            same = net.CheckedRedirect().redirect_request(req, None, 302, "Found", {}, "https://api.unsplash.com/y")
            other = net.CheckedRedirect().redirect_request(req, None, 302, "Found", {}, "https://evil.example/y")
        self.assertIn("Authorization", same.headers)
        self.assertNotIn("Authorization", other.headers)

    def test_the_opener_of_the_process_is_left_alone(self):
        before = urllib.request._opener
        net.opener()
        self.assertIs(urllib.request._opener, before)


class Answers(Case):
    def test_downloads_are_capped_in_size(self):
        fake = mock.Mock(open=lambda req, timeout: Response(b"x" * 11))
        with (
            mock.patch.object(net, "check_address"),
            mock.patch.object(net, "MAX_BYTES", 10),
            mock.patch.object(net, "opener", lambda: fake),
            self.assertRaises(net.AddressRefused) as caught,
        ):
            net.fetch("https://example.org/big.png")
        self.assertEqual(caught.exception.code, "too_large")

    def test_a_slow_server_cannot_hold_a_download(self):
        class Slow:
            def read1(self, n):
                time.sleep(0.05)
                return b"x"

        with mock.patch.object(net, "DEADLINE", 0.3):
            start = time.monotonic()
            with self.assertRaises(net.AddressRefused) as caught:
                net.read_capped(Slow())
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(caught.exception.code, "too_slow")


class Headers(Case):
    def capture(self, *urls):
        seen = []
        fake = mock.Mock(open=lambda req, timeout: seen.append(req) or Response({}))
        with mock.patch.object(net, "opener", lambda: fake), mock.patch.object(net, "check_address"):
            for u in urls:
                net.fetch(u)
        return seen

    def test_flickr_without_accept_language(self):
        r = self.capture("https://live.staticflickr.com/1/2_b.jpg", "https://example.org/page")
        self.assertIsNone(r[0].get_header("Accept-language"))
        self.assertIsNotNone(r[1].get_header("Accept-language"))

    def test_wikimedia_and_art_institute_get_a_tool_name_without_personal_data(self):
        r = self.capture(
            "https://commons.wikimedia.org/w/api.php?x=1",
            "https://upload.wikimedia.org/a/b.jpg",
            "https://api.artic.edu/api/v1/artworks/search?q=x",
            "https://evil-wikimedia.org/page",
        )
        self.assertTrue(r[0].get_header("User-agent").startswith("illustration-picker/"))
        self.assertTrue(r[1].get_header("User-agent").startswith("illustration-picker/"))
        self.assertTrue(r[2].get_header("Aic-user-agent").startswith("illustration-picker/"))
        self.assertIn("Mozilla", r[3].get_header("User-agent"), "a name that only contains wikimedia.org is not it")
        for req in r:
            for _, value in req.header_items():
                self.assertNotIn("@", value, "no e-mail address in any header")

    def test_accented_url_encoded_once(self):
        r = self.capture(
            "https://example.org/images/équipe café.jpg?légende=1", "https://example.org/images/already%20encoded.jpg"
        )
        self.assertEqual(r[0].full_url, "https://example.org/images/%C3%A9quipe%20caf%C3%A9.jpg?l%C3%A9gende=1")
        self.assertEqual(r[1].full_url, "https://example.org/images/already%20encoded.jpg")
