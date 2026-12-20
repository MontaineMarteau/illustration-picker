"""settings.py: files layered, values checked, other names on disk read and written without loss."""

import json
import os
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import settings
from helpers import Case

OTHER_NAMES = {
    "folder": "_cands",
    "record": {"slot": "place", "candidates": "found", "discarded": "aside", "frame": "box", "places": "views"},
    "candidate": {"file": "name", "kind": "sort"},
    "frame": {"whole": "full"},
    "place": {"image": "shot", "frame": "box"},
    "credit": {"credit": "line", "slot": "place", "tint": "colour"},
    "values": {"kind": {"drawing": "sketch"}, "tint": {"bw": "grey"}},
}


class Loading(Case):
    def write(self, name, data):
        f = self.root / name
        f.write_text(json.dumps(data), encoding="utf-8")
        return f

    def test_files_add_up_and_a_palette_replaces(self):
        home = self.write(
            "home.json", {"keys": {"unsplash": "u"}, "colours": {"a": "#000000", "b": "#111111"}, "text": {"copy": "Go"}}
        )
        mine = self.write("mine.json", {"keys": {"pixabay": "p"}, "colours": {"brand": "#007F9E"}, "lang": "fr"})
        s = settings.load([home, mine], root="/work")
        self.assertEqual(s["keys"], {"unsplash": "u", "pixabay": "p"})
        self.assertEqual(s["colours"], {"brand": "#007F9E"}, "a palette is replaced as a whole")
        self.assertEqual((s["text"], s["lang"], s["root"], s["show_usage"]), ({"copy": "Go"}, "fr", "/work", True))

    def test_a_settings_file_named_but_missing_or_broken_is_an_error(self):
        missing = {settings.ENV_FILE: str(self.root / "no-such-file.json")}
        with mock.patch.dict(os.environ, missing), self.assertRaises(settings.SettingsError):
            settings.load()
        broken = self.root / "broken.json"
        broken.write_text("{", encoding="utf-8")
        with self.assertRaises(settings.SettingsError) as caught:
            settings.load([broken])
        self.assertEqual(caught.exception.where, broken)

    def test_values_are_checked(self):
        for bad in (
            {"colours": {"brand": "teal"}},
            {"lang": "de"},
            {"cover_slots": "("},
            {"trust_proxy": "yes"},
            {"text": []},
            {"options": {"--dest": 5}},
            {"text": {"r_none": 7}},
        ):
            with self.assertRaises(settings.SettingsError, msg=bad):
                settings.load([self.write("bad.json", bad)])

    def test_an_error_names_the_file_that_brought_it(self):
        home, project = self.write("home.json", {"lang": "de"}), self.write("project.json", {"show_usage": False})
        with self.assertRaises(settings.SettingsError) as caught:
            settings.load([home, project])
        self.assertEqual(caught.exception.where, home)

    def test_the_variable_then_the_keys_of_the_settings(self):
        self.configure(keys={"unsplash": " from-file "})
        with mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": ""}):
            self.assertEqual(settings.key("unsplash", "UNSPLASH_ACCESS_KEY"), "from-file")
        with mock.patch.dict(os.environ, {"UNSPLASH_ACCESS_KEY": "from-env"}):
            self.assertEqual(settings.key("unsplash", "UNSPLASH_ACCESS_KEY"), "from-env")
        self.configure()
        with mock.patch.dict(os.environ, {"PIXABAY_API_KEY": ""}):
            self.assertEqual(settings.key("pixabay", "PIXABAY_API_KEY"), "")


class Names(Case):
    def setUp(self):
        super().setUp()
        (self.root / "_cands").mkdir()
        self.format = settings.Format(OTHER_NAMES)

    def test_a_record_in_other_words_comes_back_as_it_was(self):
        raw = {
            "place": "S-1",
            "box": {"slide": 3, "x": 0.5, "full": True},
            "to_keep": [1],
            "found": [{"name": "01-a.png", "sort": "sketch"}],
            "aside": [{"name": "02-b.png"}],
            "views": [{"shot": "page.png", "box": {"x": 0, "full": False}}],
        }
        f = self.root / "_cands" / "S-1.json"
        f.write_text(json.dumps(raw), encoding="utf-8")
        d = self.format.read_record(f)
        self.assertEqual((d["slot"], d["frame"]["slide"], d["frame"]["whole"]), ("S-1", 3, True))
        self.assertEqual(
            (d["candidates"][0]["kind"], d["places"][0]["image"], d["places"][0]["frame"]["whole"]),
            ("drawing", "page.png", False),
        )
        self.format.write_record(f, d, self.root)
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), raw)

    def test_credits_in_other_words(self):
        self.format.write_credits(self.root, {"a.png": {"credit": "Jane", "slot": "S-1", "tint": "bw"}})
        self.assertEqual(
            json.loads((self.root / "credits.json").read_text(encoding="utf-8")),
            {"a.png": {"line": "Jane", "place": "S-1", "colour": "grey"}},
        )
        self.assertEqual(self.format.read_credits(self.root)["a.png"]["tint"], "bw")

    def test_a_broken_record_is_said_and_does_not_hide_the_others(self):
        (self.root / "_cands" / "a.json").write_text("{", encoding="utf-8")
        (self.root / "_cands" / "c.json").write_text("[]", encoding="utf-8")
        (self.root / "_cands" / "b.json").write_text('{"place": "b"}', encoding="utf-8")
        found, skipped = self.format.records(self.root)
        self.assertEqual([d["slot"] for _, d in found], ["b"])
        self.assertEqual([(f.name, e.code) for f, e in skipped], [("a.json", "not_json"), ("c.json", "not_record")])

    def test_credits_of_another_tool_are_an_error(self):
        (self.root / "credits.json").write_text('[{"image": "a.jpg"}]', encoding="utf-8")
        with self.assertRaises(settings.CreditsError) as caught:
            self.format.read_credits(self.root)
        self.assertEqual(caught.exception.code, "not_credits")


class Folders(Case):
    def test_the_board_is_named_after_its_subject(self):
        for path, name in (
            ("talks/my-talk/illustrations", "my-talk"),
            ("talks/2026-11-my talk/deck/assets", "my-talk"),
            ("notes/survey", "survey"),
        ):
            self.assertEqual(settings.board_id(self.root / path), name)

    def test_more_folder_names_that_say_nothing(self):
        self.assertEqual(settings.board_id(self.root / "2026-11-talk/06-deck/assets"), "06-deck")
        self.configure(generic_folders=r"\d*-?deck")
        self.assertEqual(settings.board_id(self.root / "2026-11-talk/06-deck/assets"), "talk")

    def test_folder_written_relative_to_the_root_and_read_back(self):
        dest = self.root / "work" / "talk"
        for root, shown in (("", dest.as_posix()), (str(dest.parent), "talk"), (str(dest.parent / "other"), dest.as_posix())):
            self.configure(root=root)
            self.assertEqual(settings.shown_folder(dest), shown)
            self.assertEqual(settings.named_folder(shown), dest)

    def test_the_cache_is_out_of_the_project(self):
        self.configure(cache=str(self.root / "cache"))
        self.assertEqual(settings.cache_dir(self.root / "talk" / "illustrations").parent, self.root / "cache")
        self.assertTrue(Path(settings.cache_dir("x").name).name.startswith("x-"))
