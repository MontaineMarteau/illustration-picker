"""build_board.py: the data of the page comes from the records and is checked; the page speaks
both languages. The gestures are in test_page.py."""

import json
import shutil
import subprocess
from pathlib import Path

import _paths  # noqa: F401  (puts the scripts on the import path)
import build_board as bb
import settings
from helpers import Case, board_data, link, png, project, quiet


def make_board(root, credits=None):
    dest = root / "my-deck" / "illustrations"
    base = dest / "_candidates"
    for slot, files in (("slide-1", ("01-commons.jpg", "02-page.png", "03-page.png")), ("cover", ("01-met.jpg",))):
        (base / slot).mkdir(parents=True)
        for f in files:
            (base / slot / f).write_bytes(png(1600, 1000) if f == "01-commons.jpg" else png(4, 4))
    slide = {
        "slot": "slide-1",
        "what": "Survivors <b>only</b>",
        "recommended": ["02-page.png"],
        "candidates": [
            {
                "file": "01-commons.jpg",
                "source": "commons",
                "licence": "CC BY 4.0",
                "title": "</script><script>alert(1)</script>",
                "concept": "the plane",
            },
            {
                "file": "02-page.png",
                "source": "page",
                "licence": "copyright",
                "title": "Diagram",
                "concept": "the plane",
                "note": "shows the missing planes",
            },
            {"file": "09-gone.png", "source": "page", "title": "no longer on disk"},
        ],
        "discarded": [{"file": "03-page.png", "source": "page", "reason": "Rights: no answer from the author"}],
    }
    (base / "slide-1.json").write_text(json.dumps(slide), encoding="utf-8")
    cover = {
        "slot": "cover",
        "candidates": [{"file": "01-met.jpg", "source": "met", "licence": "public domain (CC0)", "title": "Lantern"}],
    }
    (base / "cover.json").write_text(json.dumps(cover), encoding="utf-8")
    if credits is not None:
        (dest / "credits.json").write_text(json.dumps(credits), encoding="utf-8")
    return dest


class Board(Case):
    def build(self, dest, **options):
        with quiet() as out:
            page_file, slots, n = bb.build(dest, **options)
        page = page_file.read_text(encoding="utf-8")
        data = board_data(page)
        return page_file, slots, n, page, {s["id"]: s for s in data["slots"]}, data, out.getvalue()

    def test_slots_candidates_and_recommendation(self):
        out, slots, n, _, by_id, data, _ = self.build(make_board(self.root), title="My deck")
        self.assertEqual((out.name, slots, n), ("board.html", 2, 3))
        self.assertEqual((data["title"], data["board"]), ("My deck", "my-deck"), "illustrations/ says nothing of the subject")
        self.assertEqual([s["id"] for s in data["slots"]], ["cover", "slide-1"])
        one = by_id["slide-1"]
        self.assertEqual(
            [(c["f"], c["rec"], c["usage"]) for c in one["cands"]],
            [("01-commons.jpg", False, "credit"), ("02-page.png", True, "copyright")],
        )
        self.assertEqual(
            [(c["f"], c["reason"]) for c in one["discarded"]], [("03-page.png", "Rights: no answer from the author")]
        )
        self.assertEqual((one["cands"][0]["w"], one["cands"][0]["kind"], one["cands"][1]["kind"]), (1600, "photo", "drawing"))
        self.assertIsNone(one["frame"], "without a deck the image is shown alone")

    def test_an_image_set_aside_by_taste_is_shown(self):
        dest = make_board(self.root)
        f = dest / "_candidates" / "slide-1.json"
        for reason in ("less fitting", "less interesting", "refused", "", None, True):
            d = json.loads(f.read_text(encoding="utf-8"))
            d["discarded"][0]["reason"] = reason
            f.write_text(json.dumps(d), encoding="utf-8")
            one = self.build(dest)[4]["slide-1"]
            self.assertEqual(([c["f"] for c in one["cands"] if c.get("last")], one["discarded"]), (["03-page.png"], []), reason)

    def test_the_reasons_that_hide_an_image(self):
        for reason in (
            "unsuitable: nudity",
            "Off topic",
            "quality",
            "hors sujet",
            "inadaptée : arme",
            "rights",
            "Duplicate of 02",
            "brand: a logo",
            'refused: "no folded paper"',
            "droits",
            "refusée : « pas de collage »",
        ):
            self.assertTrue(bb.HIDES.match(reason), reason)

    def test_choices_already_recorded_come_back(self):
        dest = make_board(
            self.root, {"slide-1.png": {"slot": "slide-1", "candidate": "02-page.png", "crop": [10, 0, 50, 100], "tint": "bw"}}
        )
        kept = self.build(dest)[4]["slide-1"]["kept"]
        self.assertEqual((kept["f"], kept["crop"], kept["tint"]), ("02-page.png", [10, 0, 50, 100], "bw"))
        out, _, _, _, by_id, _, _ = self.build(dest, anew=True)
        self.assertEqual((out.name, by_id["slide-1"]["kept"]), ("board-anew.html", None))

    def test_an_old_credit_finds_its_candidate_by_content(self):
        dest = make_board(self.root, {"slide-1.png": {"slot": "slide-1"}})
        shutil.copy(dest / "_candidates" / "slide-1" / "01-commons.jpg", dest / "slide-1.png")
        self.assertEqual(self.build(dest)[4]["slide-1"]["kept"]["f"], "01-commons.jpg")

    def test_credits_of_another_tool_do_not_stop_the_board(self):
        self.assertIsNone(self.build(make_board(self.root, [{"image": "a.jpg"}]))[4]["slide-1"]["kept"])

    def test_the_deck_says_where_the_image_goes(self):
        dest = make_board(self.root)
        folder = dest / "slides"
        folder.mkdir()
        (folder / "s01.jpg").write_bytes(b"x")
        frame = {"slide": 1, "x": 0.5, "y": 0.1, "w": 0.4, "h": 0.6, "whole": False, "round": False}
        deck = {"ratio": 4 / 3, "folder": str(folder), "frames": {}, "slides": {}, "largest": {"1": frame}}
        _, _, _, _, by_id, data, _ = self.build(dest, deck=deck)
        self.assertAlmostEqual(data["ratio"], 4 / 3)
        self.assertEqual((by_id["slide-1"]["frame"]["x"], by_id["slide-1"]["img"][-7:]), (0.5, "s01.jpg"))
        self.assertEqual((by_id["cover"]["frame"]["h"], by_id["cover"]["img"]), (1, None), "a cover takes the right half")

    def test_content_written_elsewhere_names_and_orders_the_slides(self):
        content = {"slide-1": {"title": "The plane", "rank": 0}, "cover": {"title": "My talk", "rank": 1}}
        _, _, _, _, by_id, data, _ = self.build(make_board(self.root), content=content)
        self.assertEqual([s["id"] for s in data["slots"]], ["slide-1", "cover"])
        self.assertEqual(by_id["slide-1"]["title"], "The plane")

    def test_one_image_for_every_place_of_a_web_page(self):
        dest = make_board(self.root)
        (dest / "page.png").write_bytes(png(1200, 630))
        f = dest / "_candidates" / "cover.json"
        frame = {"x": 0, "y": 0, "w": 0.4, "h": 1}
        f.write_text(
            json.dumps(
                dict(
                    json.loads(f.read_text(encoding="utf-8")), places=[{"title": "Article", "image": "page.png", "frame": frame}]
                )
            ),
            encoding="utf-8",
        )
        s = self.build(dest)[4]["cover"]
        self.assertEqual((s["frame"], s["places"][0]["title"]), (frame, "Article"))
        self.assertAlmostEqual(s["ratio"], 1200 / 630)

    def test_slots_in_natural_order(self):
        names = sorted(("slide-10.json", "slide-2.json", "cover.json", "slide-1.json"), key=settings.natural)
        self.assertEqual([n[:-5] for n in names], ["cover", "slide-1", "slide-2", "slide-10"])

    def test_no_record_no_page(self):
        with quiet():
            self.assertEqual(bb.build(self.root)[0], None)

    def test_a_damaged_image_does_not_stop_the_board(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        import io

        dest = make_board(self.root)
        out = io.BytesIO()
        Image.new("RGB", (900, 600), "teal").save(out, "PNG")
        data = out.getvalue()
        (dest / "_candidates" / "cover" / "01-met.jpg").write_bytes(data[:60] + b"XXXX" + data[64:])
        cover = self.build(dest)[4]["cover"]
        self.assertEqual(cover["cands"][0]["mini"], cover["cands"][0]["src"], "the original is shown instead")

    def test_a_broken_record_and_a_hidden_slot_name_are_said(self):
        dest = make_board(self.root)
        (dest / "_candidates" / "slide-9.json").write_text("{", encoding="utf-8")
        (dest / "_candidates" / "slide-8.json").write_text(json.dumps({"slot": "hidden​", "candidates": []}), encoding="utf-8")
        out = self.build(dest)[6]
        self.assertIn("record skipped, unreadable (not valid JSON): slide-9.json", out)
        self.assertIn("slot skipped", out)


class Unsafe(Case):
    def test_text_from_the_web_cannot_close_the_script(self):
        with quiet():
            page = bb.build(make_board(self.root))[0].read_text(encoding="utf-8")
        self.assertEqual(page.count("</script>"), 1)
        self.assertNotIn("<script>alert(1)", page)

    def test_the_board_drops_a_forged_tint_crop_and_link(self):
        credits = {
            "slide-1.png": {
                "slot": "slide-1",
                "candidate": "01-unsplash.png",
                "crop": ["<b>", 0, 1, 1],
                "tint": '"><img src=x onerror=alert(1)>',
            }
        }
        dest = project(self.root, credits, page="javascript:alert(1)")
        with quiet():
            page = bb.build(dest)[0].read_text(encoding="utf-8")
        s = board_data(page)["slots"][0]
        self.assertEqual((s["kept"]["tint"], s["kept"]["crop"], s["cands"][0]["page"]), ("", None, ""))
        self.assertNotIn("insertAdjacentHTML", page)

    def test_a_folder_name_cannot_add_code_to_the_board(self):
        dest = project(self.root / "{{DATA}} x")
        with quiet():
            page = bb.build(dest, title="{{JS}} {{DATA}}")[0].read_text(encoding="utf-8")
        self.assertEqual(page.count("const data = "), 1)
        self.assertIn('{{DATA}} x/talk">{{JS}} {{DATA}}</h1>', page)
        self.assertNotIn('"board": ', page.split("<script>")[0])

    def test_a_file_of_another_format_under_an_image_name_is_never_shown(self):
        dest = project(self.root)
        (dest / "_candidates" / "slide-1" / "01-unsplash.png").write_bytes(
            b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 900 600\nshowpage\n"
        )
        with quiet():
            self.assertIsNone(bb.build(dest)[0])

    def test_a_linked_slot_folder_is_not_shown(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "01-unsplash.png").write_bytes(png(900, 600) + b"private photo")
        dest = project(self.root)
        for f in (dest / "_candidates" / "slide-1").iterdir():
            f.unlink()
        (dest / "_candidates" / "slide-1").rmdir()
        link(outside, dest / "_candidates" / "slide-1")
        with quiet():
            self.assertIsNone(bb.build(dest)[0])

    def test_the_storage_key_does_not_say_the_folder(self):
        with quiet():
            data = board_data(bb.build(make_board(self.root))[0].read_text(encoding="utf-8"))
        self.assertNotIn(self.root.name, data["key"])
        self.assertEqual(len(data["key"]), 24)


class Script(Case):
    def test_javascript_parses(self):
        if not shutil.which("node"):
            self.skipTest("node not installed")
        with quiet():
            page = bb.build(make_board(self.root))[0].read_text(encoding="utf-8")
        f = self.root / "board.js"
        # The page has one inline script (checked in test_text_from_the_web_cannot_close_the_script).
        f.write_text(page.split("<script>", 1)[1].rsplit("</script>", 1)[0], encoding="utf-8")
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_page_files_exist(self):
        for name in ("board.html", "board.js", "board.css"):
            self.assertTrue(Path(bb.PAGE / name).is_file(), name)
