# -*- coding: utf-8 -*-
"""keep_choices.py: reads the whole summary, copies, credits, refuses what is unsafe."""
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import keep_choices as kc


def make_dest(tmp):
    dest = Path(tmp) / "talk"
    base = dest / "_candidates"
    for slot, files in (("slide-1", ("01-commons.jpg", "02-xkcd.png")),
                        ("slide-2", ("01-page.jpg", "02-met.jpg")),
                        ("slide-3", ("01-met.jpg", "02-met.jpg"))):
        (base / slot).mkdir(parents=True)
        cands = []
        for f in files:
            (base / slot / f).write_bytes(("%s/%s" % (slot, f)).encode())
            src = f.split("-", 1)[1].split(".")[0]
            cands.append({"file": f, "source": src, "author": "A. Author",
                          "licence": {"commons": "CC BY 4.0", "xkcd": "CC BY-NC 2.5",
                                      "page": "copyright", "met": "public domain (CC0)"}[src],
                          "page": "https://www.example.org/%s" % f,
                          "title": "xkcd 552, Correlation" if src == "xkcd" else f})
        (base / ("%s.json" % slot)).write_text(
            json.dumps({"slot": slot, "folder": slot, "candidates": cands}), encoding="utf-8")
    return dest


class Keep(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dest = make_dest(self.tmp)
        kc.LANG = "en"

    def run_keep(self, summary=None, *args):
        if summary is not None:
            (self.dest / "_candidates" / "summary.txt").write_text(summary, encoding="utf-8")
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            code = kc.main(["--dest", str(self.dest), "--lang", "en"] + list(args))
        return code, out.getvalue()

    def test_whole_summary_with_every_form(self):
        code, out = self.run_keep(
            "# board talk\n"
            "slide-1 = 01-commons.jpg\n"
            "slide-2 = slide-3/01-met.jpg\n"
            "slide-3 = none\n"
            "slide-4 = later\n"
            "slide-5 ? more\n"
            "slide-6 ? idea: an hourglass running out\n")
        self.assertEqual(code, 0)
        self.assertEqual((self.dest / "slide-1.jpg").read_bytes(), b"slide-1/01-commons.jpg")
        self.assertEqual((self.dest / "slide-2.jpg").read_bytes(), b"slide-3/01-met.jpg")
        credits = json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))
        self.assertEqual(credits["slide-1.jpg"]["credit"], "A. Author, Wikimedia Commons, CC BY 4.0")
        self.assertEqual(credits["slide-2.jpg"]["candidate"], "slide-3/01-met.jpg")
        self.assertEqual(credits["slide-2.jpg"]["usage"], "free")
        for expected in ("no image", "decide later", "other words",
                         "this idea: an hourglass running out"):
            self.assertIn(expected, out)
        sources = (self.dest / "SOURCES.md").read_text(encoding="utf-8")
        self.assertIn("| slide-1.jpg | slide-1 | commons | CC BY 4.0 | credit required |", sources)

    def test_summary_from_another_board_writes_nothing(self):
        code, out = self.run_keep("# board other-deck\nslide-1 = 01-commons.jpg\n")
        self.assertEqual(code, 1)
        self.assertIn("STOP", out)
        self.assertFalse((self.dest / "slide-1.jpg").exists())
        self.assertFalse((self.dest / "credits.json").exists())

    def test_licence_warnings(self):
        code, out = self.run_keep("slide-1 = 02-xkcd.png\nslide-2 = 01-page.jpg\n")
        self.assertIn("non-commercial", out)
        self.assertIn("check the rights", out)
        credits = json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))
        self.assertEqual(credits["slide-1.png"]["credit"], "xkcd 552, Randall Munroe, CC BY-NC 2.5")

    def test_file_of_another_slot_found_once_or_refused_when_ambiguous(self):
        code, out = self.run_keep("slide-1 = 01-page.jpg\n")
        self.assertIn("comes from slide-2", out)
        self.assertEqual((self.dest / "slide-1.jpg").read_bytes(), b"slide-2/01-page.jpg")
        code, out = self.run_keep("slide-1 = 02-met.jpg\n", "--redo")
        self.assertIn("be specific", out, "02-met.jpg is in slide-2 and slide-3: never at random")
        self.assertEqual((self.dest / "slide-1.jpg").read_bytes(), b"slide-2/01-page.jpg")

    def test_one_image_per_slot_replaced_only_with_redo(self):
        self.run_keep("slide-1 = 01-commons.jpg\n")
        code, out = self.run_keep("slide-1 = 02-xkcd.png\n")
        self.assertIn("already exists", out)
        self.assertFalse((self.dest / "slide-1.png").exists(), "another extension is no way round")
        code, out = self.run_keep("slide-1 = 02-xkcd.png\n", "--redo")
        self.assertTrue((self.dest / "slide-1.png").exists())
        self.assertFalse((self.dest / "slide-1.jpg").exists())
        credits = json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))
        self.assertEqual(list(credits), ["slide-1.png"])

    def test_choice_pairs_without_summary_file(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            code = kc.main(["--dest", str(self.dest), "--choice", "slide-3=01-met.jpg",
                            "--lang", "fr"])
        self.assertEqual(code, 0)
        credits = json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))
        self.assertEqual(credits["slide-3.jpg"]["credit"], "A. Author, Metropolitan Museum of Art, "
                                                           "domaine public")

    def test_missing_summary_is_said(self):
        code, out = self.run_keep()
        self.assertEqual(code, 1)
        self.assertIn("summary.txt", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
