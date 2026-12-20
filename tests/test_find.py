# -*- coding: utf-8 -*-
"""find_candidates.py offline: every API is simulated, no quota is used.

    python -m unittest discover -s tests          offline
    NETWORK=1 python -m unittest discover -s tests   adds the real calls (test_network.py)
"""
import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import find_candidates as fc
from common import credit_line, usage_of


class Response:
    """What urlopen returns: a body and headers."""

    def __init__(self, body, headers=None):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.headers = headers or {}

    def read(self, size=-1):
        """Like a real answer: the body once, then nothing."""
        size = len(self.body) if size is None or size < 0 else size
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# The real markup of an article quoting a photographer: lazy image (data-src), copy in
# <noscript>, caption under the photo.
PAGE_PHOTOGRAPHER = """<html><head><title>The finalists - Photo Awards</title>
<meta name="author" content="Paul Martin"></head><body>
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


class Captions(unittest.TestCase):

    def test_photographer_read_in_the_caption(self):
        self.assertEqual(fc.author_from_caption("« Le hibou étonné » par Lina Moreau"),
                         "Lina Moreau")
        self.assertEqual(fc.author_from_caption("Photo : Jane Doe."), "Jane Doe")
        self.assertEqual(fc.author_from_caption("Owl at dawn by John Smith"), "John Smith")
        self.assertEqual(fc.author_from_caption("© Ana Ruiz"), "Ana Ruiz")

    def test_par_followed_by_a_common_noun_is_not_a_credit(self):
        self.assertEqual(fc.author_from_caption("Un bureau occupé par des post-its"), "")
        self.assertEqual(fc.author_from_caption(""), "")

    def test_the_photographer_is_credited_not_the_journalist(self):
        with mock.patch.object(fc, "fetch", return_value=PAGE_PHOTOGRAPHER):
            cands = fc.from_pages(["https://photo-awards.example/article"])
        elvis = [c for c in cands if c["url"].endswith("elvis.jpeg")]
        self.assertEqual(len(elvis), 1, "the data-src image and its noscript copy are one candidate")
        e = elvis[0]
        self.assertEqual((e["author"], e["photographer"], e["page_author"]),
                         ("Lina Moreau", "Lina Moreau", "Paul Martin"))
        self.assertEqual(credit_line(e, "fr"), "Photo : Lina Moreau, d'après photo-awards.example")
        self.assertEqual(credit_line(e, "en"), "Photo: Lina Moreau, via photo-awards.example")

    def test_without_photographer_the_credit_is_the_site(self):
        with mock.patch.object(fc, "fetch", return_value=PAGE_PHOTOGRAPHER):
            cands = fc.from_pages(["https://photo-awards.example/article"])
        desk = [c for c in cands if c["url"].endswith("desk.jpg")][0]
        self.assertNotIn("photographer", desk)
        self.assertEqual(credit_line(desk, "fr"), "D'après photo-awards.example")
        bare = [c for c in cands if c["url"].endswith("no-caption.jpg")][0]
        self.assertEqual(bare["title"], "The finalists - Photo Awards")
        self.assertEqual(usage_of(bare), "copyright", "an image from a page is never free")

    def test_unquoted_src_and_entities(self):
        with mock.patch.object(fc, "fetch", return_value=PAGE_MINIFIED):
            cands = fc.from_pages(["https://example.org/article"])
        urls = [c["url"] for c in cands]
        self.assertIn("https://example.org/img/a.jpg", urls)
        self.assertIn("https://example.org/img/b.jpg", urls)
        self.assertIn("https://example.org/img/c.jpg?w=1200&q=80", urls, "&amp; becomes &")
        d = [c for c in cands if c["url"].endswith("/d.jpg")][0]
        self.assertEqual(d["author"], "Jane Doe")


class Headers(unittest.TestCase):

    def capture(self, *urls):
        seen = []

        def fake(req, timeout=0):
            seen.append(req)
            return Response({})
        with mock.patch.object(fc.urllib.request, "urlopen", fake):
            for u in urls:
                fc.fetch(u, binary=True)
        return seen

    def test_flickr_without_accept_language(self):
        r = self.capture("https://live.staticflickr.com/1/2_b.jpg", "https://example.org/page")
        self.assertIsNone(r[0].get_header("Accept-language"))
        self.assertIsNotNone(r[1].get_header("Accept-language"))

    def test_wikimedia_and_art_institute_get_a_tool_name_without_personal_data(self):
        r = self.capture("https://commons.wikimedia.org/w/api.php?x=1",
                         "https://upload.wikimedia.org/a/b.jpg",
                         "https://api.artic.edu/api/v1/artworks/search?q=x",
                         "https://example.org/page")
        self.assertTrue(r[0].get_header("User-agent").startswith("illustration-picker/"))
        self.assertTrue(r[1].get_header("User-agent").startswith("illustration-picker/"))
        self.assertTrue(r[2].get_header("Aic-user-agent").startswith("illustration-picker/"))
        self.assertIn("Mozilla", r[3].get_header("User-agent"))
        for req in r:
            for value in req.header_items():
                self.assertNotIn("@", value[1], "no e-mail address in any header")

    def test_accented_url_encoded_once(self):
        r = self.capture("https://example.org/images/équipe café.jpg?légende=1",
                         "https://example.org/images/already%20encoded.jpg")
        self.assertEqual(r[0].full_url,
                         "https://example.org/images/%C3%A9quipe%20caf%C3%A9.jpg?l%C3%A9gende=1")
        self.assertEqual(r[1].full_url, "https://example.org/images/already%20encoded.jpg")


class Openverse(unittest.TestCase):

    ANSWER = {"result_count": 2, "results": [
        {"url": "https://live.staticflickr.com/1/owl_b.jpg", "title": "Surprised owl",
         "creator": "Sam Okafor", "license": "by-sa", "license_version": "2.0",
         "source": "flickr", "foreign_landing_url": "https://www.flickr.com/photos/x/1"},
        {"url": "https://example.org/pd.jpg", "title": "Old owl", "creator": None,
         "license": "pdm", "license_version": "1.0", "source": "smithsonian_national_museum",
         "foreign_landing_url": "https://example.org/pd"},
        {"url": "", "title": "no image", "license": "by", "source": "flickr"}]}

    def test_request_excludes_nd_and_mature_content(self):
        seen = []

        def fake(req, timeout=0):
            seen.append(req.full_url)
            return Response(self.ANSWER)
        with mock.patch.object(fc.urllib.request, "urlopen", fake), \
                mock.patch("sys.stdout", io.StringIO()):
            fc.from_openverse("surprised owl")
        self.assertIn("mature=false", seen[0])
        self.assertIn("license=by,by-sa,by-nc,by-nc-sa,cc0,pdm", seen[0])

    def test_candidates_licence_usage_and_credit(self):
        with mock.patch.object(fc.urllib.request, "urlopen",
                               lambda req, timeout=0: Response(self.ANSWER)), \
                mock.patch("sys.stdout", io.StringIO()):
            owl, old = fc.from_openverse("surprised owl")
        self.assertEqual((owl["licence"], owl["collection"]), ("CC BY-SA 2.0", "Flickr"))
        self.assertEqual(usage_of(owl), "credit")
        self.assertEqual(credit_line(owl, "en"), "Sam Okafor, Flickr, CC BY-SA 2.0")
        self.assertEqual(usage_of(old), "free")
        self.assertEqual(credit_line(old, "fr"), "smithsonian national museum, domaine public")

    def test_a_failure_does_not_break_the_run(self):
        def down(req, timeout=0):
            raise OSError("network down")
        with mock.patch.object(fc.urllib.request, "urlopen", down), \
                mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(fc.from_openverse("owl"), [])


class Pixabay(unittest.TestCase):

    @staticmethod
    def hit(n, **more):
        return dict({"largeImageURL": "https://pixabay.com/get/%d_1280.png" % n, "pageURL": "https://pixabay.com/p-%d/" % n,
                     "tags": "owl, night", "user": "Jane"}, **more)

    def search(self, hits, key="secret-key", **options):
        seen, out = [], io.StringIO()

        def fake(url, *a, **k):
            seen.append(url)
            return json.dumps({"hits": hits})
        with mock.patch.dict("os.environ", {"PIXABAY_API_KEY": key}), mock.patch.object(fc, "fetch", fake), mock.patch("sys.stdout", out):
            return fc.from_pixabay("owl", **options), seen, out.getvalue()

    def test_without_a_key_no_call(self):
        self.assertEqual(self.search([self.hit(1)], key="")[:2], ([], []))

    def test_a_drawing_found_under_both_types_counts_once(self):
        cands, seen, _ = self.search([self.hit(n, isAiGenerated=False) for n in range(5)], drawings=True, n=4)
        self.assertEqual([("image_type=illustration" in u, "image_type=vector" in u) for u in seen], [(True, False), (False, True)])
        self.assertEqual([c["page"] for c in cands], ["https://pixabay.com/p-%d/" % n for n in range(4)])
        self.assertEqual(credit_line(cands[0], "fr"), "Illustration : Jane, Pixabay")
        self.assertEqual(usage_of(cands[0]), "free")

    def test_images_generated_by_ai_are_left_out(self):
        cands, _, out = self.search([self.hit(1, isAiGenerated=True), self.hit(2, isAiGenerated=False)])
        self.assertEqual(([c["page"] for c in cands], out), (["https://pixabay.com/p-2/"], ""))
        _, _, out = self.search([self.hit(1)])
        self.assertIn("pixabay", out.lower(), "when the API stops flagging them, it is said")
        self.assertNotIn("secret-key", out)


class Museums(unittest.TestCase):

    def test_met_searches_with_v1_1(self):
        """Search v1 answers 410 since 2026-10-01; v1.1 replaces it."""
        seen = []
        obj = {"primaryImage": "https://images.metmuseum.org/a.jpg", "isPublicDomain": True,
               "objectURL": "https://www.metmuseum.org/art/collection/search/1",
               "title": "Mask", "artistDisplayName": ""}

        def fake(url, headers=None, binary=False, timeout=25):
            seen.append(url)
            if "metmuseum" in url and "/search" in url:
                return json.dumps({"total": 1, "objectIDs": [1]})
            if "metmuseum" in url:
                return json.dumps(obj)
            return json.dumps({"data": []})
        with mock.patch.object(fc, "fetch", fake):
            cands = fc.from_museums("mask", n=3)
        search = [u for u in seen if "metmuseum" in u and "/search" in u][0]
        self.assertIn("/v1.1/search", search)
        self.assertIn("limit=3", search)
        self.assertEqual([c["source"] for c in cands], ["met"])
        self.assertEqual(usage_of(cands[0]), "free")


class Licences(unittest.TestCase):

    def test_non_commercial_is_flagged(self):
        self.assertEqual(usage_of({"source": "xkcd", "licence": "CC BY-NC 2.5"}), "non_commercial")
        self.assertEqual(usage_of({"source": "openverse", "licence": "CC BY-NC-SA 2.0"}),
                         "non_commercial")

    def test_commons_licences(self):
        self.assertEqual(usage_of({"source": "commons", "licence": "CC BY-SA 4.0"}), "credit")
        self.assertEqual(usage_of({"source": "commons", "licence": "Public domain"}), "free")
        self.assertEqual(usage_of({"source": "commons", "licence": "CC0"}), "free")

    def test_credit_lines(self):
        self.assertEqual(credit_line({"source": "unsplash", "author": "Jane Doe"}, "fr"),
                         "Photo : Jane Doe, Unsplash")
        self.assertEqual(credit_line({"source": "xkcd", "title": "xkcd 552, Correlation"}, "en"),
                         "xkcd 552, Randall Munroe, CC BY-NC 2.5")
        self.assertEqual(credit_line({"source": "commons", "author": "Jane",
                                      "licence": "CC BY 4.0"}, "en"),
                         "Jane, Wikimedia Commons, CC BY 4.0")


def png(w, h):
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    body = struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    return b"\x89PNG\r\n\x1a\n" + body + bytes(range(256)) * 80


class Collection(unittest.TestCase):

    def test_filters_numbering_interleave_and_stacking(self):
        files = {"https://a/big.png": png(1600, 900), "https://a/small.png": png(300, 200),
                 "https://a/banner.png": png(2000, 300), "https://a/same.png": png(1600, 900),
                 "https://b/other.png": png(1200, 800)[:-1] + b"\x01",
                 "https://a/html": b"<html>429</html>" * 2000}
        cands = [{"url": u, "source": "page" if u.startswith("https://a") else "commons",
                  "title": u} for u in files]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fc, "fetch", lambda u, **k: files[u]), \
                mock.patch("sys.stdout", io.StringIO()):
            folder = Path(tmp) / "slot"
            kept = fc.collect(fc.interleave(cands), folder)
            self.assertEqual([c["file"] for c in kept], ["01-page.png", "02-commons.png"])
            self.assertEqual(kept[0]["usage"], "copyright")
            again = fc.collect([{"url": "https://b/other.png", "source": "commons", "title": ""}],
                               folder)
            self.assertEqual(again, [], "a duplicate of a stored candidate is not kept twice")

    def test_a_light_drawing_is_kept_a_light_photo_is_not(self):
        light = png(1280, 900)[:5000]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fc, "fetch", lambda u, **k: light + u.encode()), \
                mock.patch("sys.stdout", io.StringIO()):
            kept = fc.collect([{"url": k, "source": "pixabay", "kind": k} for k in ("photo", "drawing")], Path(tmp) / "slot")
        self.assertEqual([c["kind"] for c in kept], ["drawing"])

    def test_a_new_run_keeps_what_the_record_holds(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fc, "fetch", lambda u, **k: png(1600, 900)), \
                mock.patch("sys.stdout", io.StringIO()):
            f = Path(tmp) / "_candidates" / "s-1.json"
            f.parent.mkdir()
            f.write_text(json.dumps({"slot": "s-1", "what": "why", "discarded": [{"file": "09-page.png"}], "frame": {"x": 0},
                                     "candidates": [{"file": "01-page.png"}]}), encoding="utf-8")
            fc.gather(tmp, "s-1", [{"url": "u", "source": "met"}], concept="the lantern")
            d = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual((d["what"], d["frame"], len(d["discarded"]), len(d["candidates"])), ("why", {"x": 0}, 1, 2))
        self.assertEqual(d["candidates"][1]["concept"], "the lantern")

    def test_commons_overloaded_is_said(self):
        busy = json.dumps({"error": {"info": "Search is currently too busy"}})
        page = json.dumps({"query": {"pages": {"1": {"title": "File:Owl.jpg", "imageinfo": [{"url": "https://x/owl.jpg"}]}}}})
        for answers, found in (([busy, busy], 0), ([busy, page], 1)):
            out = io.StringIO()
            with mock.patch.object(fc, "fetch", mock.Mock(side_effect=answers)), mock.patch.object(fc, "BUSY_WAIT", 0), \
                    mock.patch("sys.stdout", out):
                self.assertEqual(len(fc.from_commons("owl")), found)
            self.assertEqual("too busy" in out.getvalue(), not found)

    def test_cli_rejects_a_slot_with_summary_characters(self):
        with mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(fc.main(["--dest", "x", "--slot", "a = b", "--commons", "x"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
