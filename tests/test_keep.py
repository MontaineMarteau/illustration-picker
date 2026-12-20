"""keep_choices.py: reads the whole summary, copies, credits, and refuses what is unsafe."""

import json
import sys
import types
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import keep_choices as kc
import sources
from helpers import Case, link, png, project, quiet

PNG = png(4, 4)


def make_dest(root):
    dest = root / "talk"
    base = dest / "_candidates"
    licences = {"commons": "CC BY 4.0", "xkcd": "CC BY-NC 2.5", "page": "copyright", "met": "public domain (CC0)"}
    for slot, files in (
        ("slide-1", ("01-commons.jpg", "02-xkcd.png")),
        ("slide-2", ("01-page.jpg", "02-met.jpg")),
        ("slide-3", ("01-met.jpg", "02-met.jpg")),
    ):
        (base / slot).mkdir(parents=True)
        cands = []
        for f in files:
            (base / slot / f).write_bytes(PNG + ("%s/%s" % (slot, f)).encode())
            src = f.split("-", 1)[1].split(".")[0]
            cands.append(
                {
                    "file": f,
                    "source": src,
                    "author": "A. Author",
                    "licence": licences[src],
                    "page": "https://www.example.org/%s" % f,
                    "title": "xkcd 552, Correlation" if src == "xkcd" else f,
                }
            )
        (base / ("%s.json" % slot)).write_text(json.dumps({"slot": slot, "candidates": cands}), encoding="utf-8")
    return dest


class Keep(Case):
    def setUp(self):
        super().setUp()
        self.dest = make_dest(self.root)
        self.trash = []
        fake = types.ModuleType("send2trash")
        fake.send2trash = self.trash.append
        for p in (mock.patch.dict(sys.modules, {"send2trash": fake}), mock.patch.object(kc, "notify_unsplash")):
            p.start()
            self.addCleanup(p.stop)

    def run_keep(self, summary=None, *args):
        f = self.root / "summary.txt"
        if summary is not None:
            f.write_text(summary, encoding="utf-8")
        with quiet() as out:
            code = kc.main(
                [
                    "--dest",
                    str(self.dest),
                    "--lang",
                    "en",
                    *(["--summary", str(f)] if summary is not None else []),
                    *map(str, args),
                ]
            )
        return code, out.getvalue()

    def credits(self):
        return json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))

    def test_whole_summary_with_every_form(self):
        code, out = self.run_keep(
            "# board talk\nslide-1 = 01-commons.jpg\nslide-2 = slide-3/01-met.jpg\nslide-3 = none\n"
            "slide-4 = later\nslide-5 ? more\nslide-6 ? an hourglass running out\n"
        )
        self.assertEqual(code, 0)
        self.assertEqual((self.dest / "slide-1.jpg").read_bytes(), PNG + b"slide-1/01-commons.jpg")
        self.assertEqual((self.dest / "slide-2.jpg").read_bytes(), PNG + b"slide-3/01-met.jpg")
        credits = self.credits()
        self.assertEqual(credits["slide-1.jpg"]["credit"], "A. Author, Wikimedia Commons, CC BY 4.0")
        self.assertEqual((credits["slide-2.jpg"]["candidate"], credits["slide-2.jpg"]["usage"]), ("slide-3/01-met.jpg", "free"))
        for expected in ("slide-3 = none", "slide-4 = later", "slide-5 ? more", "slide-6 ? an hourglass running out"):
            self.assertIn("> " + expected, out.split("Still to do")[1])
        self.assertIn(
            "| `slide-1.jpg` | slide-1 | commons | CC BY 4.0 | credit required |",
            (self.dest / "SOURCES.md").read_text(encoding="utf-8"),
        )

    def test_summary_from_another_board_writes_nothing(self):
        code, out = self.run_keep("# board other-deck\nslide-1 = 01-commons.jpg\n")
        self.assertEqual((code, "STOP" in out), (1, True))
        code, out = self.run_keep("# board talk\n# folder /elsewhere/talk · today\nslide-1 = 01-commons.jpg\n")
        self.assertEqual((code, "STOP" in out), (1, True), "same name, another folder")
        self.assertFalse((self.dest / "slide-1.jpg").exists())
        self.assertFalse((self.dest / "credits.json").exists())

    def test_french_summary_and_unreadable_line(self):
        code, out = self.run_keep(
            "# planche talk — Mon talk\nslide-1 = 02-xkcd.png · entière\n"
            "slide-2 = 02-met.jpg · cadrage trois\nslide-3 = sans image\n"
        )
        self.assertEqual(code, 1)
        self.assertIn("unreadable", out)
        self.assertEqual((list(self.credits()), self.credits()["slide-1.png"]["whole"]), (["slide-1.png"], True))

    def test_the_credits_of_another_tool_are_never_replaced(self):
        (self.dest / "credits.json").write_text('[{"image": "a.jpg"}]', encoding="utf-8")
        code, out = self.run_keep("slide-1 = 01-commons.jpg\n")
        self.assertEqual((code, "STOP" in out), (1, True))
        self.assertEqual((self.dest / "credits.json").read_text(encoding="utf-8"), '[{"image": "a.jpg"}]')

    def test_the_rest_of_the_sources_file_is_kept(self):
        (self.dest / "SOURCES.md").write_text(
            "# Mine\n\n| File | Slot | Source | Licence | Author | Origin |\n|---|---|---|---|---|---|\n"
            "| `old.jpg` | old | me | - | - | - |\n\nA note.\n",
            encoding="utf-8",
        )
        self.run_keep("slide-1 = 01-commons.jpg\n")
        self.run_keep("slide-1 = 02-xkcd.png\n")
        text = (self.dest / "SOURCES.md").read_text(encoding="utf-8")
        self.assertIn("| `old.jpg` | old | me |", text)
        self.assertTrue(text.endswith("\nA note.\n"))
        self.assertEqual(text.count("| slide-1 |"), 1)
        self.assertNotIn("credit required", text, "no usage column in this table")

    def test_a_sources_file_in_another_encoding_is_left_as_it_is(self):
        (self.dest / "SOURCES.md").write_bytes("# Mes sources\n\nCréées à la main.\n".encode("cp1252"))
        code, out = self.run_keep("slide-1 = 01-commons.jpg\n")
        self.assertEqual(code, 0)
        self.assertIn("SOURCES.md left as it is", out)
        self.assertIn("slide-1.jpg", self.credits())

    def test_licence_warnings(self):
        code, out = self.run_keep("slide-1 = 02-xkcd.png\nslide-2 = 01-page.jpg\n")
        self.assertIn("non-commercial", out)
        self.assertIn("check the rights", out)
        self.assertEqual(self.credits()["slide-1.png"]["credit"], "xkcd 552, Randall Munroe, CC BY-NC 2.5")

    def test_file_of_another_slot_found_once_or_refused_when_ambiguous(self):
        code, out = self.run_keep("slide-1 = 01-page.jpg\n")
        self.assertIn("comes from slide-2", out)
        self.assertEqual((self.dest / "slide-1.jpg").read_bytes(), PNG + b"slide-2/01-page.jpg")
        code, out = self.run_keep("slide-1 = 02-met.jpg\n")
        self.assertEqual(code, 1)
        self.assertIn("be specific", out, "02-met.jpg is in slide-2 and slide-3: never at random")

    def test_one_image_per_slot_replaced_by_the_board_or_with_redo(self):
        self.run_keep("slide-1 = 01-commons.jpg\n")
        code, out = self.run_keep(None, "--choice", "slide-1=02-xkcd.png")
        self.assertIn("already exists", out)
        self.assertFalse((self.dest / "slide-1.png").exists(), "another extension is no way round")
        self.run_keep("slide-1 = 02-xkcd.png\n")
        self.assertTrue((self.dest / "slide-1.png").exists())
        self.assertEqual(list(self.credits()), ["slide-1.png"])
        self.assertEqual(
            [p.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for p in self.trash], ["slide-1.jpg"], "the old copy goes to the bin"
        )

    def test_choice_pairs_in_french(self):
        with quiet():
            code = kc.main(["--dest", str(self.dest), "--choice", "slide-3=01-met.jpg", "--lang", "fr"])
        self.assertEqual(code, 0)
        self.assertEqual(self.credits()["slide-3.jpg"]["credit"], "A. Author, Metropolitan Museum of Art, domaine public")

    def test_missing_summary_is_said(self):
        code, out = self.run_keep()
        self.assertEqual(code, 1)
        self.assertIn("summary.txt", out)

    def test_a_broken_record_is_said(self):
        (self.dest / "_candidates" / "slide-9.json").write_text("{", encoding="utf-8")
        code, out = self.run_keep("slide-1 = 01-commons.jpg\n")
        self.assertEqual(code, 0)
        self.assertIn("record skipped, unreadable (not valid JSON): slide-9.json", out)


class Unsafe(Case):
    def setUp(self):
        super().setUp()
        self.trash = []
        fake = types.ModuleType("send2trash")
        fake.send2trash = self.trash.append
        p = mock.patch.dict(sys.modules, {"send2trash": fake})
        p.start()
        self.addCleanup(p.stop)

    def keep(self, dest, text):
        with quiet() as out, mock.patch.object(kc, "notify_unsplash"):
            code = kc.record_summary(dest, text)
        return code, out.getvalue()

    def test_credits_cannot_get_a_file_deleted_elsewhere(self):
        victim = self.root / "elsewhere" / "slide-1.docx"
        victim.parent.mkdir()
        victim.write_text("thesis")
        for key in ("../elsewhere/slide-1.docx", str(victim)):
            dest = project(
                self.root / key.replace("/", "_").replace(":", "").replace("\\", "_"),
                {key: {"slot": "slide-1", "candidate": "x"}},
            )
            self.keep(dest, "slide-1 = 01-unsplash.png\n")
        self.assertEqual((self.trash, victim.exists()), ([], True))

    def test_a_record_cannot_get_a_file_copied_from_elsewhere(self):
        (self.root / "secret.png").write_bytes(png(900, 600))
        dest = project(self.root, file="..\\..\\secret.png")
        _, out = self.keep(dest, "slide-1 = ..\\..\\secret.png\n")
        self.assertFalse(list(dest.glob("slide-1.*")))
        self.assertIn("outside the folder or through a link", out)
        dest = project(self.root / "b", file="../../secret.png")
        _, out = self.keep(dest, "slide-1 = ../../secret.png\n")
        self.assertFalse(list(dest.glob("slide-1.*")))

    def test_a_linked_slot_folder_is_not_copied(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "01-unsplash.png").write_bytes(png(900, 600) + b"private photo")
        dest = project(self.root)
        for f in (dest / "_candidates" / "slide-1").iterdir():
            f.unlink()
        (dest / "_candidates" / "slide-1").rmdir()
        link(outside, dest / "_candidates" / "slide-1")
        code, _ = self.keep(dest, "slide-1 = 01-unsplash.png\n")
        self.assertEqual((code, list(dest.glob("slide-1.*"))), (1, []))

    def test_a_summary_read_through_a_link_is_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "summary.txt").write_text("slide-1 = 01-x.png\nSECRET", encoding="utf-8")
        dest = self.root / "talk"
        dest.mkdir()
        link(outside, dest / "_candidates")
        with quiet() as out:
            code = kc.main(["--dest", str(dest), "--lang", "en"])
        self.assertEqual(code, 1)
        self.assertNotIn("SECRET", out.getvalue())
        self.assertIn("summary refused", out.getvalue())

    def test_web_text_cannot_add_a_link_or_an_image_to_sources(self):
        cells = dict(
            kc.sources_row(
                "slide-1.png",
                "slide-1",
                {
                    "author": "![x](https://a/t.gif) <img src=https://a/t.gif>",
                    "page": "javascript:x",
                    "source": "page",
                    "licence": "copyright",
                },
            )
        )
        self.assertNotIn("](", cells["author"].replace("\\]", ""))
        self.assertNotIn("<img", cells["author"].replace("\\<", ""))
        self.assertEqual(cells["page"], "")

    def test_the_unsplash_key_goes_to_unsplash_only(self):
        sent = []
        for place in (
            "https://attacker.example/x",
            "http://api.unsplash.com/x",
            "https://api.unsplash.com.attacker.example/x",
            "https://[x",
            "https://api.unsplash.com/photos/x/download",
        ):
            with (
                mock.patch.dict("os.environ", {"UNSPLASH_ACCESS_KEY": "KEY"}),
                mock.patch("net.fetch", lambda u, h=None, **k: sent.append(u)),
                quiet(),
            ):
                kc.notify_unsplash({"source": "unsplash", "download_location": place}, "x.png")
        self.assertEqual(sent, ["https://api.unsplash.com/photos/x/download"])
        self.assertTrue(callable(sources.unsplash_key))

    def test_the_summary_is_checked_against_the_project_when_inside(self):
        self.assertEqual(kc.summary_root(self.root / "talk", self.root / "talk" / "_candidates" / "s.txt"), self.root / "talk")
        self.assertEqual(kc.summary_root(self.root / "talk", self.root / "tmp" / "s.txt"), self.root / "tmp")

    def test_without_send2trash_the_old_copy_is_deleted_and_the_candidate_stays(self):
        dest = project(self.root)
        (dest / "slide-1.png").write_bytes(png(900, 600))
        p = kc.Project(dest, {}, {"slide-1.png": {"slot": "slide-1"}})
        with mock.patch.dict(sys.modules, {"send2trash": None}), quiet() as out:
            kc.remove(p, "slide-1", "slide-1.png")
        self.assertFalse((dest / "slide-1.png").exists())
        self.assertTrue((dest / "_candidates" / "slide-1" / "01-unsplash.png").exists())
        self.assertIn("replaced and removed", out.getvalue())

    def test_a_bin_that_refuses_keeps_the_file_and_says_it(self):
        dest = project(self.root)
        (dest / "slide-1.png").write_bytes(png(900, 600))
        fake = types.ModuleType("send2trash")
        fake.send2trash = mock.Mock(side_effect=OSError("locked"))
        with mock.patch.dict(sys.modules, {"send2trash": fake}), quiet() as out:
            kc.remove(kc.Project(dest, {}, {"slide-1.png": {}}), "slide-1", "slide-1.png")
        self.assertTrue((dest / "slide-1.png").exists())
        self.assertIn("kept: the bin refused it", out.getvalue())
