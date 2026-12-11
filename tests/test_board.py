# -*- coding: utf-8 -*-
"""build_board.py: the page is built from the records, escapes what comes from the web,
carries both languages, and its JavaScript parses (checked by node when present)."""
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import build_board as bb
from common import BOARD_TEXT, MESSAGES, USAGE_LABELS


def make_board(tmp, credits=None):
    dest = Path(tmp) / "my-deck"
    base = dest / "_candidates"
    (base / "slide-1").mkdir(parents=True)
    (base / "cover").mkdir()
    for f in ("01-commons.jpg", "02-page.png"):
        (base / "slide-1" / f).write_bytes(b"x")
    (base / "cover" / "01-met.jpg").write_bytes(b"x")
    (base / "slide-1.json").write_text(json.dumps({
        "slot": "slide-1", "what": "Survivors <b>only</b>", "folder": "slide-1",
        "recommended": ["02-page.png"],
        "candidates": [
            {"file": "01-commons.jpg", "source": "commons", "licence": "CC BY 4.0",
             "usage": "credit", "title": "<script>alert(1)</script>", "width": 1600,
             "height": 900, "concept": "the plane", "page": "https://commons.wikimedia.org/x"},
            {"file": "02-page.png", "source": "page", "licence": "copyright",
             "usage": "copyright", "title": "Diagram", "width": 1200, "height": 800,
             "concept": "the plane", "note": "shows the missing planes"}]}),
        encoding="utf-8")
    (base / "cover.json").write_text(json.dumps({
        "slot": "cover", "candidates": [
            {"file": "01-met.jpg", "source": "met", "licence": "public domain (CC0)",
             "usage": "free", "title": "Lantern", "width": 2000, "height": 3000}]}),
        encoding="utf-8")
    if credits:
        (dest / "credits.json").write_text(json.dumps(credits), encoding="utf-8")
    return dest


class Board(unittest.TestCase):

    def build(self, credits=None):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = make_board(tmp, credits)
        with mock.patch("sys.stdout", io.StringIO()):
            out, slots, thumbs = bb.build(dest, title="My deck")
        return out, slots, thumbs, out.read_text(encoding="utf-8")

    def test_every_candidate_and_decision(self):
        out, slots, thumbs, page = self.build()
        self.assertEqual((out.name, slots, thumbs), ("board.html", 2, 3))
        self.assertEqual(page.count('class="card"'), 3)
        for decision in ("MORE", "NONE", "LATER"):
            self.assertEqual(page.count('data-file="%s"' % decision), 2)
        self.assertIn('const BOARD = "my-deck"', page)

    def test_recommended_first_with_badge(self):
        page = self.build()[3]
        first = page.index('data-file="02-page.png"')
        self.assertLess(first, page.index('data-file="01-commons.jpg"'))
        self.assertEqual(page.count('class="badge rec"'), 1)
        self.assertIn('class="badge u-copyright"', page)

    def test_text_from_the_web_is_escaped(self):
        page = self.build()[3]
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertNotIn("<b>only</b>", page)

    def test_choices_already_recorded_come_back(self):
        page = self.build({"slide-1.jpg": {"slot": "slide-1", "candidate": "02-page.png"}})[3]
        self.assertIn('const ALREADY = {"slide-1": "02-page.png"}', page)

    def test_slots_in_natural_order(self):
        from pathlib import Path as P
        names = sorted([P("slide-10.json"), P("slide-2.json"), P("cover.json"), P("slide-1.json")],
                       key=bb.natural)
        self.assertEqual([n.stem for n in names], ["cover", "slide-1", "slide-2", "slide-10"])

    def test_no_record_no_page(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(bb.build(tmp)[0], None)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_parses(self):
        page = self.build()[3]
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "board.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class Texts(unittest.TestCase):

    def test_both_languages_have_the_same_keys(self):
        for table in (BOARD_TEXT, MESSAGES, USAGE_LABELS):
            self.assertEqual(set(table["fr"]), set(table["en"]))

    def test_every_key_used_by_the_page_exists(self):
        source = Path(bb.__file__).read_text(encoding="utf-8")
        used = set(re.findall(r'data-tp?="([a-z_]+)"', source))
        used |= set(re.findall(r"tr\('([a-z_]+)'", source))
        used |= {"u_" + u for u in ("free", "credit", "non_commercial", "copyright")}
        self.assertFalse(used - set(BOARD_TEXT["en"]), "keys missing from BOARD_TEXT")


if __name__ == "__main__":
    unittest.main(verbosity=2)
