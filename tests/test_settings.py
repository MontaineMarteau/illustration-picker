# -*- coding: utf-8 -*-
"""settings.py: other names on disk are read and written without losing anything."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import settings

FRENCH = {
    "folder": "_candidats",
    "record": {"slot": "slide", "candidates": "candidats", "discarded": "ecartes", "frame": "cadre", "places": "vues"},
    "candidate": {"file": "fichier", "kind": "genre"}, "frame": {"whole": "entiere"},
    "place": {"image": "fond", "frame": "cadre"}, "credit": {"credit": "texte", "slot": "slide", "tint": "teinte"},
    "values": {"kind": {"drawing": "dessin"}, "tint": {"bw": "nb"}},
}


class Names(unittest.TestCase):

    def setUp(self):
        self.dest = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dest, True)
        (self.dest / "_candidats").mkdir()
        self.format = settings.Format(FRENCH)

    def test_a_record_in_other_words(self):
        raw = {"slide": "S-1", "cadre": {"slide": 3, "x": .5, "entiere": True}, "to_keep": [1],
               "candidats": [{"fichier": "01-a.png", "genre": "dessin"}], "ecartes": [{"fichier": "02-b.png"}],
               "vues": [{"fond": "page.png", "cadre": {"x": 0, "entiere": False}}]}
        f = self.dest / "_candidats" / "S-1.json"
        f.write_text(json.dumps(raw), encoding="utf-8")
        d = self.format.read_record(f)
        self.assertEqual((d["slot"], d["frame"]["slide"], d["frame"]["whole"]), ("S-1", 3, True), "a frame keeps its slide number")
        self.assertEqual((d["candidates"][0]["kind"], d["places"][0]["image"], d["places"][0]["frame"]["whole"]), ("drawing", "page.png", False))
        self.format.write_record(f, d, self.dest)
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), raw)

    def test_credits_in_other_words(self):
        self.format.write_credits(self.dest, {"a.png": {"credit": "Jane", "slot": "S-1", "tint": "bw"}})
        self.assertEqual(json.loads((self.dest / "credits.json").read_text(encoding="utf-8")),
                         {"a.png": {"texte": "Jane", "slide": "S-1", "teinte": "nb"}})
        self.assertEqual(self.format.read_credits(self.dest)["a.png"]["tint"], "bw")

    def test_a_broken_record_does_not_hide_the_others(self):
        (self.dest / "_candidats" / "a.json").write_text("{", encoding="utf-8")
        (self.dest / "_candidats" / "b.json").write_text('{"slide": "b"}', encoding="utf-8")
        self.assertEqual([d["slot"] for _, d in self.format.records(self.dest)], ["b"])


class Keys(unittest.TestCase):

    def test_the_variable_then_the_settings_file(self):
        with mock.patch.dict(settings.SETTINGS, keys={"unsplash": " from-file "}), mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": ""}):
            self.assertEqual(settings.key("unsplash", "UNSPLASH_ACCESS_KEY"), "from-file")
            with mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": "from-env"}):
                self.assertEqual(settings.key("unsplash", "UNSPLASH_ACCESS_KEY"), "from-env")
        with mock.patch.dict(settings.SETTINGS, keys={}), mock.patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            self.assertEqual(settings.key("pixabay", "PIXABAY_API_KEY"), "")


class Folders(unittest.TestCase):

    def test_the_board_is_named_after_its_subject(self):
        for path, name in (("talks/my-talk/illustrations", "my-talk"), ("talks/2026-11-my talk/06-deck/assets", "my-talk"),
                           ("notes/survey", "survey")):
            self.assertEqual(settings.board_id(Path(tempfile.gettempdir()) / path), name)

    def test_folder_written_relative_to_the_root_and_read_back(self):
        dest = Path(tempfile.gettempdir()).resolve() / "work" / "talk"
        for root, shown in (("", dest.as_posix()), (str(dest.parent), "talk"), (str(dest.parent / "other"), dest.as_posix())):
            with mock.patch.dict(settings.SETTINGS, root=root):
                self.assertEqual(settings.shown_folder(dest), shown)
                self.assertEqual(settings.named_folder(shown), dest)

    def test_a_settings_file_named_but_missing_is_an_error(self):
        with mock.patch.dict(os.environ, ILLUSTRATION_PICKER_SETTINGS=str(Path(tempfile.gettempdir()) / "no-such-file.json")):
            with self.assertRaises(OSError):
                settings.load_settings()


if __name__ == "__main__":
    unittest.main(verbosity=2)
