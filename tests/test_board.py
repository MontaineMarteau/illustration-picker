# -*- coding: utf-8 -*-
"""build_board.py: the data of the page comes from the records, the page speaks both languages,
and its JavaScript parses (checked by node when present). The gestures are in test_page.py."""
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
import settings
from common import BOARD_TEXT, MESSAGES, USAGE_LABELS
from test_find import png


def make_board(tmp, credits=None):
    dest = Path(tmp) / "my-deck" / "illustrations"
    base = dest / "_candidates"
    for slot, files in (("slide-1", ("01-commons.jpg", "02-page.png", "03-page.png")), ("cover", ("01-met.jpg",))):
        (base / slot).mkdir(parents=True)
        for f in files:
            (base / slot / f).write_bytes(png(1600, 1000) if f == "01-commons.jpg" else png(4, 4))
    (base / "slide-1.json").write_text(json.dumps({
        "slot": "slide-1", "what": "Survivors <b>only</b>", "recommended": ["02-page.png"],
        "candidates": [
            {"file": "01-commons.jpg", "source": "commons", "licence": "CC BY 4.0",
             "title": "</script><script>alert(1)</script>", "width": 1600, "height": 900, "concept": "the plane"},
            {"file": "02-page.png", "source": "page", "licence": "copyright", "title": "Diagram",
             "width": 1200, "height": 800, "concept": "the plane", "note": "shows the missing planes"},
            {"file": "09-gone.png", "source": "page", "title": "no longer on disk"}],
        "discarded": [{"file": "03-page.png", "source": "page", "reason": "Rights: no answer from the author"}]}), encoding="utf-8")
    (base / "cover.json").write_text(json.dumps({
        "slot": "cover", "candidates": [{"file": "01-met.jpg", "source": "met", "licence": "public domain (CC0)",
                                         "title": "Lantern", "width": 2000, "height": 3000}]}), encoding="utf-8")
    if credits is not None:
        (dest / "credits.json").write_text(json.dumps(credits), encoding="utf-8")
    return dest


class Board(unittest.TestCase):

    def dest(self, credits=None):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        return make_board(tmp, credits)

    def build(self, dest, **options):
        with mock.patch("sys.stdout", io.StringIO()):
            out, slots, n = bb.build(dest, **options)
        page = out.read_text(encoding="utf-8")
        data = json.loads(re.search(r"const D = (\{.*?\});\n", page).group(1))
        return out, slots, n, page, {s["id"]: s for s in data["slots"]}, data

    def test_slots_candidates_and_recommendation(self):
        out, slots, n, page, by_id, data = self.build(self.dest(), title="My deck")
        self.assertEqual((out.name, slots, n), ("board.html", 2, 3))
        self.assertEqual((data["title"], data["board"]), ("My deck", "my-deck"), "illustrations/ says nothing of the subject")
        self.assertEqual([s["id"] for s in data["slots"]], ["cover", "slide-1"])
        one = by_id["slide-1"]
        self.assertEqual([(c["f"], c["rec"], c["usage"]) for c in one["cands"]],
                         [("01-commons.jpg", False, "credit"), ("02-page.png", True, "copyright")])
        self.assertEqual([(c["f"], c["reason"]) for c in one["discarded"]], [("03-page.png", "Rights: no answer from the author")])
        self.assertEqual((one["cands"][0]["w"], one["cands"][0]["kind"], one["cands"][1]["kind"]), (1600, "photo", "drawing"))
        self.assertIsNone(one["frame"], "without a deck the image is shown alone")

    def test_an_image_set_aside_by_taste_is_shown(self):
        dest = self.dest()
        f = dest / "_candidates" / "slide-1.json"
        for reason in ("less fitting", "less interesting", "refused", "", None, True):
            d = json.loads(f.read_text(encoding="utf-8"))
            d["discarded"][0]["reason"] = reason
            f.write_text(json.dumps(d), encoding="utf-8")
            one = self.build(dest)[4]["slide-1"]
            self.assertEqual(([c["f"] for c in one["cands"] if c.get("last")], one["discarded"]), (["03-page.png"], []), reason)

    def test_the_reasons_that_hide_an_image(self):
        for reason in ("unsuitable: nudity", "Off topic", "quality", "hors sujet", "inadaptée : arme", "rights", "Duplicate of 02", "brand: a logo", "refused: \"no folded paper\"", "droits", "refusée : « pas de collage »"):
            self.assertTrue(bb.HIDES.match(reason), reason)

    def test_text_from_the_web_cannot_close_the_script(self):
        page = self.build(self.dest())[3]
        self.assertEqual(page.count("</script>"), 1)
        self.assertNotIn("<script>alert(1)", page)

    def test_choices_already_recorded_come_back(self):
        dest = self.dest({"slide-1.png": {"slot": "slide-1", "candidate": "02-page.png", "crop": [10, 0, 50, 100], "tint": "bw"}})
        kept = self.build(dest)[4]["slide-1"]["kept"]
        self.assertEqual((kept["f"], kept["crop"], kept["tint"]), ("02-page.png", [10, 0, 50, 100], "bw"))
        out, _, _, _, by_id, _ = self.build(dest, fresh=True)
        self.assertEqual((out.name, by_id["slide-1"]["kept"]), ("board-fresh.html", None))

    def test_credits_of_another_tool_do_not_stop_the_board(self):
        self.assertIsNone(self.build(self.dest([{"image": "a.jpg"}]))[4]["slide-1"]["kept"])

    def test_the_deck_says_where_the_image_goes(self):
        dest = self.dest()
        folder = dest / "slides"
        folder.mkdir()
        (folder / "s01.jpg").write_bytes(b"x")
        frame = {"slide": 1, "x": .5, "y": .1, "w": .4, "h": .6, "whole": False, "round": False}
        deck = {"ratio": 4 / 3, "folder": str(folder), "frames": {}, "slides": {}, "largest": {"1": frame}}
        _, _, _, _, by_id, data = self.build(dest, deck=deck)
        self.assertAlmostEqual(data["ratio"], 4 / 3)
        self.assertEqual((by_id["slide-1"]["frame"]["x"], by_id["slide-1"]["img"][-7:]), (.5, "s01.jpg"))
        self.assertEqual((by_id["cover"]["frame"]["h"], by_id["cover"]["img"]), (1, None), "a cover takes the right half")

    def test_one_image_for_every_place_of_a_web_page(self):
        dest = self.dest()
        (dest / "page.png").write_bytes(png(1200, 630))
        f = dest / "_candidates" / "cover.json"
        frame = {"x": 0, "y": 0, "w": .4, "h": 1}
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")),
                                     places=[{"title": "Article", "image": "page.png", "frame": frame}])), encoding="utf-8")
        s = self.build(dest)[4]["cover"]
        self.assertEqual((s["frame"], s["places"][0]["title"]), (frame, "Article"))
        self.assertAlmostEqual(s["ratio"], 1200 / 630)

    def test_slots_in_natural_order(self):
        names = sorted(("slide-10.json", "slide-2.json", "cover.json", "slide-1.json"), key=settings.natural)
        self.assertEqual([n[:-5] for n in names], ["cover", "slide-1", "slide-2", "slide-10"])

    def test_no_record_no_page(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(bb.build(tmp)[0], None)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_parses(self):
        page = self.build(self.dest())[3]
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "board.js"
            f.write_text(re.search(r"<script>(.*)</script>", page, re.S).group(1), encoding="utf-8")
            r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class Texts(unittest.TestCase):

    def test_both_languages_have_the_same_keys(self):
        for table in (BOARD_TEXT, MESSAGES, USAGE_LABELS):
            self.assertEqual(set(table["fr"]), set(table["en"]))

    def test_every_key_used_exists_and_none_is_left_over(self):
        board = "".join((bb.PAGE / f).read_text(encoding="utf-8") for f in ("board.html", "board.js"))
        used = set(re.findall(r'data-t[tp]?="([a-z_]+)"', board)) | set(re.findall(r"'([a-z]+_?[a-z_0-9]*)'", board))
        self.assertFalse(set(re.findall(r"tr\('([a-z_0-9]+)'", board)) - {"c_", "u_"} - set(BOARD_TEXT["en"]))
        self.assertFalse(set(re.findall(r'data-t[tp]?="([a-z_]+)"', board)) - set(BOARD_TEXT["en"]))
        self.assertFalse({k for k in BOARD_TEXT["en"] if k not in used and not k.startswith(("u_", "c_"))}, "texts never shown")

    def test_every_message_is_used(self):
        code = "".join(f.read_text(encoding="utf-8") for f in bb.PAGE.parent.glob("*.py"))
        self.assertFalse({k for k in MESSAGES["en"] if code.count('"%s"' % k) < 3}, "messages never printed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
