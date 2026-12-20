"""sources.py offline: every answer is simulated, no quota is used. NETWORK=1 adds the real calls
(test_network.py)."""

import json
import os
import time
from email.message import Message
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import sources
from helpers import Case, quiet
from licences import credit_line, usage_of

# The real markup of an article quoting a photographer: lazy image (data-src), copy in
# <noscript>, caption under the photo.
PAGE_PHOTOGRAPHER = """<html><head><title>The finalists - Photo Awards</title>
<meta name="author" content="Paul Martin">
<meta content="https://photo-awards.example/og.jpg" property="og:image"></head><body>
<figure class="wp-block-image"><picture><img src="data:image/png;base64,AAAA"
 data-src="https://photo-awards.example/wp-content/uploads/2026/10/elvis.jpeg" /></picture>
<noscript><img src="https://photo-awards.example/wp-content/uploads/2026/10/elvis.jpeg" /></noscript>
<figcaption class="wp-element-caption">« Le hibou étonné » par Lina Moreau</figcaption></figure>
<figure><img src="/img/desk.jpg"><figcaption>Un bureau occupé par des post-its</figcaption></figure>
<p><img src="/img/no-caption.jpg"></p>
</body></html>"""

# Minified markup: attributes without quotes.
PAGE_MINIFIED = """<html><head><title>Workshop</title></head><body>
<img src=/img/a.jpg alt=workshop>
<img class=photo src='/img/b.jpg'>
<img src="/img/c.jpg?w=1200&amp;q=80">
<figure><img src=/img/d.jpg><figcaption>The board, photo: Jane Doe</figcaption></figure>
</body></html>"""


def headers(**values):
    m = Message()
    for k, v in values.items():
        m[k] = v
    return m


class Pages(Case):
    def pages(self, html, url="https://photo-awards.example/article"):
        with mock.patch.object(sources, "fetch_text", return_value=html):
            return sources.from_pages([url])

    def test_photographer_read_in_the_caption(self):
        self.assertEqual(sources.author_from_caption("« Le hibou étonné » par Lina Moreau"), "Lina Moreau")
        self.assertEqual(sources.author_from_caption("Photo : Jane Doe."), "Jane Doe")
        self.assertEqual(sources.author_from_caption("Owl at dawn by John Smith"), "John Smith")
        self.assertEqual(sources.author_from_caption("© Ana Ruiz"), "Ana Ruiz")
        self.assertEqual(sources.author_from_caption("Un bureau occupé par des post-its"), "", "a common noun is not a credit")
        self.assertEqual(sources.author_from_caption(""), "")

    def test_the_photographer_is_credited_not_the_journalist(self):
        cands = self.pages(PAGE_PHOTOGRAPHER)
        elvis = [c for c in cands if c["url"].endswith("elvis.jpeg")]
        self.assertEqual(len(elvis), 1, "the data-src image and its noscript copy are one candidate")
        e = elvis[0]
        self.assertEqual((e["author"], e["photographer"], e["page_author"]), ("Lina Moreau", "Lina Moreau", "Paul Martin"))
        self.assertEqual(credit_line(e, "fr"), "Photo : Lina Moreau, d'après photo-awards.example")
        self.assertEqual(credit_line(e, "en"), "Photo: Lina Moreau, via photo-awards.example")

    def test_og_image_first_and_the_site_credited_without_photographer(self):
        cands = self.pages(PAGE_PHOTOGRAPHER)
        self.assertEqual(cands[0]["url"], "https://photo-awards.example/og.jpg", "og:image first, attributes in any order")
        desk = [c for c in cands if c["url"].endswith("desk.jpg")][0]
        self.assertNotIn("photographer", desk)
        self.assertEqual(credit_line(desk, "fr"), "D'après photo-awards.example")
        bare = [c for c in cands if c["url"].endswith("no-caption.jpg")][0]
        self.assertEqual(bare["title"], "The finalists - Photo Awards")
        self.assertEqual(usage_of(bare), "copyright", "an image from a page is never free")

    def test_unquoted_src_and_entities(self):
        cands = self.pages(PAGE_MINIFIED, "https://example.org/article")
        urls = [c["url"] for c in cands]
        for u in ("https://example.org/img/a.jpg", "https://example.org/img/b.jpg", "https://example.org/img/c.jpg?w=1200&q=80"):
            self.assertIn(u, urls)
        self.assertEqual([c for c in cands if c["url"].endswith("/d.jpg")][0]["author"], "Jane Doe")

    def test_a_page_is_read_in_bounded_time(self):
        """Read in linear time; given up in time only on Python releases before the 2025 fixes
        of HTMLParser (marked by RCDATA_CONTENT_ELEMENTS, the later of them)."""
        from html.parser import HTMLParser

        fixed = hasattr(HTMLParser, "RCDATA_CONTENT_ELEMENTS")
        start = time.monotonic()
        with mock.patch.object(sources, "CLOSE_BUDGET", 2):
            for html in ("<img " * 200000, "<!--" * 200000, "</a" * 200000, "<figure>" * 50000):
                try:
                    sources.read_page(html)
                except sources.PageRefused as e:
                    self.assertFalse(fixed, "a fixed HTMLParser must read it")
                    self.assertEqual(e.code, "too_slow")
        self.assertLess(time.monotonic() - start, 15)

    def test_only_the_start_of_a_huge_page_is_read(self):
        p = sources.read_page("<img src='a.jpg'>" + " " * sources.PAGE_CHARS + "<img src='b.jpg'>")
        self.assertEqual(p.images, ["a.jpg"])

    def test_a_page_too_slow_to_read_is_said_and_skipped(self):
        # Text ending on "&amp" waits for close(), where the budget applies.
        with (
            mock.patch.object(sources, "CLOSE_BUDGET", -1),
            mock.patch.object(sources, "fetch_text", return_value="<img src='a.jpg'>x &amp"),
            quiet() as out,
        ):
            self.assertEqual(sources.from_pages(["https://example.org/a"]), [])
        self.assertIn("page skipped (too slow)", out.getvalue())

    def test_a_title_left_open_does_not_grow_with_the_page(self):
        """Python releases before the 2025 fix of HTMLParser read the tags inside a <title>."""
        from html.parser import HTMLParser

        old = {"RCDATA_CONTENT_ELEMENTS": ()} if hasattr(HTMLParser, "RCDATA_CONTENT_ELEMENTS") else {}
        with mock.patch.multiple(HTMLParser, **old) if old else mock.patch.dict({}):
            start = time.monotonic()
            p = sources.read_page("<title>" + "a<i>" * 200000)
        self.assertLess(time.monotonic() - start, 10)
        self.assertLessEqual(len(p.title), sources.TITLE)

    def test_a_page_that_cannot_be_read_is_said_and_skipped(self):
        with mock.patch.object(sources, "fetch_text", side_effect=OSError("down")), quiet() as out:
            self.assertEqual(sources.from_pages(["https://example.org/a"]), [])
        self.assertIn("page skipped", out.getvalue())


class Openverse(Case):
    ANSWER = {
        "result_count": 2,
        "results": [
            {
                "url": "https://live.staticflickr.com/1/owl_b.jpg",
                "title": "Surprised owl",
                "creator": "Sam Okafor",
                "license": "by-sa",
                "license_version": "2.0",
                "source": "flickr",
                "foreign_landing_url": "https://www.flickr.com/photos/x/1",
            },
            {
                "url": "https://example.org/pd.jpg",
                "title": "Old owl",
                "creator": None,
                "license": "pdm",
                "license_version": "1.0",
                "source": "smithsonian_national_museum",
                "foreign_landing_url": "https://example.org/pd",
            },
            {"url": "", "title": "no image", "license": "by", "source": "flickr"},
        ],
    }

    def search(self, answer=None):
        seen = []

        def fake(url, *a, **k):
            seen.append(url)
            return json.dumps(answer or self.ANSWER).encode(), headers(**{"X-RateLimit-Available-anon_sustained": "190"})

        with mock.patch.object(sources, "fetch_with_headers", fake), quiet() as out:
            return sources.from_openverse("surprised owl"), seen, out.getvalue()

    def test_request_excludes_nd_and_mature_content_and_says_the_quota(self):
        _, seen, out = self.search()
        self.assertIn("mature=false", seen[0])
        self.assertIn("license=by,by-sa,by-nc,by-nc-sa,cc0,pdm", seen[0])
        self.assertIn("190", out)

    def test_candidates_licence_usage_and_credit(self):
        (owl, old), _, _ = self.search()
        self.assertEqual((owl["licence"], owl["collection"]), ("CC BY-SA 2.0", "Flickr"))
        self.assertEqual((usage_of(owl), credit_line(owl, "en")), ("credit", "Sam Okafor, Flickr, CC BY-SA 2.0"))
        self.assertEqual((usage_of(old), credit_line(old, "fr")), ("free", "smithsonian national museum, domaine public"))

    def test_a_failure_does_not_break_the_run(self):
        with mock.patch.object(sources, "fetch_with_headers", side_effect=OSError("network down")), quiet() as out:
            self.assertEqual(sources.from_openverse("owl"), [])
        self.assertIn("Openverse unavailable", out.getvalue())


class Unsplash(Case):
    ANSWER = {
        "results": [
            {
                "urls": {"raw": "https://images.unsplash.com/p1?ixid=x"},
                "links": {
                    "html": "https://unsplash.com/photos/p1",
                    "download_location": "https://api.unsplash.com/photos/p1/download",
                },
                "description": "Owl",
                "user": {"name": "Jane"},
            },
            {
                "urls": {"raw": "https://images.unsplash.com/p2"},
                "links": {"html": "https://unsplash.com/photos/p2"},
                "description": "Sponsored by a brand",
                "user": {},
            },
        ]
    }

    def test_without_a_key_no_call(self):
        with (
            mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": ""}),
            mock.patch.object(sources, "fetch_with_headers") as call,
            quiet() as out,
        ):
            self.assertEqual(sources.from_unsplash("owl"), [])
        call.assert_not_called()
        self.assertIn("no key", out.getvalue())

    def test_the_key_in_a_header_the_quota_said_brands_left_out(self):
        seen = []

        def fake(url, more=None, *a, **k):
            seen.append(more)
            return json.dumps(self.ANSWER).encode(), headers(**{"X-Ratelimit-Remaining": "42"})

        with (
            mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": "K"}),
            mock.patch.object(sources, "fetch_with_headers", fake),
            quiet() as out,
        ):
            cands = sources.from_unsplash("owl")
        self.assertEqual(seen[0]["Authorization"], "Client-ID K")
        self.assertEqual([c["page"] for c in cands], ["https://unsplash.com/photos/p1"])
        self.assertEqual(
            (cands[0]["download_location"], credit_line(cands[0], "en")),
            ("https://api.unsplash.com/photos/p1/download", "Photo: Jane, Unsplash"),
        )
        self.assertIn("42", out.getvalue())


class Pixabay(Case):
    @staticmethod
    def hit(n, **more):
        return dict(
            {
                "largeImageURL": "https://pixabay.com/get/%d_1280.png" % n,
                "pageURL": "https://pixabay.com/p-%d/" % n,
                "tags": "owl, night",
                "user": "Jane",
            },
            **more,
        )

    def search(self, hits, key="secret-key", **options):
        seen = []

        def fake(url, *a, **k):
            seen.append(url)
            return json.dumps({"hits": hits}).encode()

        with mock.patch.dict(os.environ, {"PIXABAY_API_KEY": key}), mock.patch.object(sources, "fetch", fake), quiet() as out:
            return sources.from_pixabay("owl", **options), seen, out.getvalue()

    def test_without_a_key_no_call(self):
        self.assertEqual(self.search([self.hit(1)], key="")[:2], ([], []))

    def test_a_drawing_found_under_both_types_counts_once(self):
        cands, seen, _ = self.search([self.hit(n, isAiGenerated=False) for n in range(5)], drawings=True, n=4)
        self.assertEqual(
            [("image_type=illustration" in u, "image_type=vector" in u) for u in seen], [(True, False), (False, True)]
        )
        self.assertEqual([c["page"] for c in cands], ["https://pixabay.com/p-%d/" % n for n in range(4)])
        self.assertEqual((credit_line(cands[0], "fr"), usage_of(cands[0])), ("Illustration : Jane, Pixabay", "free"))

    def test_images_generated_by_ai_are_left_out(self):
        cands, _, out = self.search([self.hit(1, isAiGenerated=True), self.hit(2, isAiGenerated=False)])
        self.assertEqual(([c["page"] for c in cands], out), (["https://pixabay.com/p-2/"], ""))
        _, _, out = self.search([self.hit(1)])
        self.assertIn("pixabay", out.lower(), "when the API stops flagging them, it is said")

    def test_the_key_is_never_said(self):
        with (
            mock.patch.dict(os.environ, {"PIXABAY_API_KEY": "secret-key"}),
            mock.patch.object(sources, "fetch", side_effect=OSError("https://pixabay.com/api/?key=secret-key")),
            quiet() as out,
        ):
            sources.from_pixabay("owl")
        self.assertNotIn("secret-key", out.getvalue())


class Museums(Case):
    def test_met_searches_with_v1_1_and_says_the_objects_skipped(self):
        """Search v1 answers 410 since 2026-10-01; v1.1 replaces it."""
        seen = []
        obj = {
            "primaryImage": "https://images.metmuseum.org/a.jpg",
            "isPublicDomain": True,
            "objectURL": "https://www.metmuseum.org/art/1",
            "title": "Mask",
        }

        def fake(url, *a, **k):
            seen.append(url)
            if "metmuseum" in url and "/search" in url:
                return json.dumps({"total": 2, "objectIDs": [1, 2]}).encode()
            if url.endswith("/objects/2"):
                raise OSError("timeout")
            return json.dumps(obj if "metmuseum" in url else {"data": []}).encode()

        with mock.patch.object(sources, "fetch", fake), quiet() as out:
            cands = sources.from_museums("mask", n=3)
        search = [u for u in seen if "metmuseum" in u and "/search" in u][0]
        self.assertIn("/v1.1/search", search)
        self.assertIn("limit=3", search)
        self.assertEqual(([c["source"] for c in cands], usage_of(cands[0])), (["met"], "free"))
        self.assertIn("Met: 1 unreadable object(s)", out.getvalue())


class Commons(Case):
    def test_commons_overloaded_is_said(self):
        busy = json.dumps({"error": {"info": "Search is currently too busy"}}).encode()
        page = json.dumps(
            {"query": {"pages": {"1": {"title": "File:Owl.jpg", "imageinfo": [{"url": "https://x/owl.jpg"}]}}}}
        ).encode()
        for answers, found in (([busy, busy], 0), ([busy, page], 1)):
            with (
                mock.patch.object(sources, "fetch", mock.Mock(side_effect=answers)),
                mock.patch.object(sources, "BUSY_WAIT", 0),
                quiet() as out,
            ):
                self.assertEqual(len(sources.from_commons("owl")), found)
            self.assertEqual("too busy" in out.getvalue(), not found)


class Xkcd(Case):
    def test_strips_found_through_explainxkcd(self):
        answers = {
            "explainxkcd": {
                "query": {
                    "search": [{"title": "552: Correlation"}, {"title": "552: Correlation/transcript"}, {"title": "Main page"}]
                }
            },
            "552": {"img": "https://imgs.xkcd.com/comics/correlation.png", "safe_title": "Correlation", "alt": "Hidden"},
        }

        def fake(url, *a, **k):
            return json.dumps(answers["explainxkcd" if "explainxkcd" in url else "552"]).encode()

        with mock.patch.object(sources, "fetch", fake):
            cands = sources.from_xkcd("correlation")
        self.assertEqual(
            [(c["title"], c["note"], usage_of(c)) for c in cands], [("xkcd 552, Correlation", "Hidden", "non_commercial")]
        )


class Status(Case):
    def test_closed_sources_and_how_to_open_them(self):
        with mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": "", "PIXABAY_API_KEY": ""}), quiet() as out:
            sources.sources_status()
        lines = out.getvalue().splitlines()
        self.assertEqual(len([x for x in lines if x.strip().startswith("--")]), 7, "pixabay-drawings shares the line of pixabay")
        self.assertIn("CLOSED", [x for x in lines if "--unsplash" in x][0])
        self.assertIn("own free key", out.getvalue())

    def test_a_wrapper_names_the_options(self):
        self.configure(options={"--museums": "--musees"})
        with quiet() as out:
            sources.sources_status()
        self.assertIn("--musees", out.getvalue())
