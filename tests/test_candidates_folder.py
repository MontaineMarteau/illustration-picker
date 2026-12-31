"""The setting "candidates": records, candidates and board kept out of the project, from the search
to the image recorded."""

import shutil
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import build_board as bb
import find_candidates as fc
import keep_choices as kc
import settings
from helpers import Case, board_data, link, png, quiet


class CandidatesFolder(Case):
    def setUp(self):
        super().setUp()
        self.dest = self.root / "work" / "talk" / "illustrations"
        self.dest.mkdir(parents=True)
        self.out = self.root / "out"
        self.configure(candidates=str(self.out), root=str(self.root / "work"))
        self.base = self.out / "talk" / "illustrations" / "_candidates"

    def search(self):
        with mock.patch.object(fc, "fetch", lambda u, **k: png(1600, 900)), quiet():
            fc.gather(self.dest, "slide-1", [{"url": "https://a/1.png", "source": "page"}])

    def test_by_default_they_stay_in_the_project(self):
        self.configure()
        self.assertEqual(settings.candidates_dir(self.dest), (self.dest / "_candidates", self.dest))

    def test_same_path_as_in_the_root_else_the_name_of_the_board(self):
        self.assertEqual(settings.candidates_dir(self.dest), (self.base, self.base))
        folder, _ = settings.candidates_dir(self.root / "elsewhere" / "survey")
        self.assertEqual(folder.parent.parent, self.out)
        self.assertTrue(folder.parent.name.startswith("survey-"))

    def test_only_the_image_kept_is_written_in_the_project(self):
        self.search()
        self.assertEqual(list(self.dest.iterdir()), [])
        with quiet():
            page, slots, images = bb.build(self.dest)
        self.assertEqual((page, slots, images), (self.base / "board.html", 1, 1))
        data = board_data(page.read_text(encoding="utf-8"))
        self.assertEqual((data["folder"], data["slots"][0]["cands"][0]["src"]), ("talk/illustrations", "slide-1/01-page.png"))
        (self.base / "summary.txt").write_text(
            "# board illustrations\n# folder talk/illustrations\nslide-1 = 01-page.png\n", encoding="utf-8"
        )
        with quiet() as out:
            code = kc.main(["--dest", str(self.dest), "--lang", "en"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(sorted(f.name for f in self.dest.iterdir()), ["SOURCES.md", "credits.json", "slide-1.png"])

    def test_an_image_kept_before_the_move_is_still_known(self):
        self.search()
        shutil.copy(self.base / "slide-1" / "01-page.png", self.dest / "slide-1.png")
        (self.dest / "credits.json").write_text('{"slide-1.png": {"slot": "slide-1"}}', encoding="utf-8")
        with quiet():
            page, _, _ = bb.build(self.dest)
        self.assertEqual(board_data(page.read_text(encoding="utf-8"))["slots"][0]["kept"]["f"], "01-page.png")

    def test_a_link_among_the_candidates_is_not_followed(self):
        self.search()
        outside = self.root / "outside"
        shutil.move(self.base / "slide-1", outside)
        link(outside, self.base / "slide-1")
        with quiet():
            page, _, _ = bb.build(self.dest)
            code = kc.record_choices(self.dest, ["slide-1=01-page.png"])
        self.assertEqual((page, code), (None, 1))
        self.assertEqual(list(Path(self.dest).glob("slide-1.*")), [])
