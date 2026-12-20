"""find_candidates.py offline: the downloads are simulated; what is kept, how it is numbered, how a
record grows."""

import dataclasses
import json
import struct
import zlib
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import find_candidates as fc
import settings
from helpers import Case, png, quiet


def bomb():
    """A small PNG that would decode into 89 million pixels."""
    ihdr = struct.pack(">IIBBBBB", 10000, 8900, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + ihdr
        + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
        + bytes(30000)
    )


def served(files):
    """A fetch that answers from files: bytes, or an exception to raise."""

    def fetch(url, **k):
        if isinstance(files[url], Exception):
            raise files[url]
        return files[url]

    return fetch


class Collection(Case):
    def collect(self, files, cands, **options):
        with mock.patch.object(fc, "fetch", served(files)), quiet() as out:
            kept = fc.collect(cands, self.root / "slot", **options)
        return kept, out.getvalue()

    def test_filters_numbering_interleave_and_stacking(self):
        files = {
            "https://a/big.png": png(1600, 900),
            "https://a/small.png": png(300, 200),
            "https://a/banner.png": png(2000, 300),
            "https://a/same.png": png(1600, 900),
            "https://b/other.png": png(1200, 800)[:-1] + b"\x01",
            "https://a/html": b"<html>429</html>" * 2000,
        }
        cands = [{"url": u, "source": "page" if u.startswith("https://a") else "commons", "title": u} for u in files]
        kept, _ = self.collect(files, fc.interleave(cands))
        self.assertEqual([c["file"] for c in kept], ["01-page.png", "02-commons.png"])
        self.assertEqual(kept[0]["usage"], "copyright")
        again, _ = self.collect(files, [{"url": "https://b/other.png", "source": "commons", "title": ""}])
        self.assertEqual(again, [], "a duplicate of a stored candidate is not kept twice")

    def test_a_light_drawing_is_kept_a_light_photo_is_not(self):
        light = png(1280, 900)[:5000]
        files = {k: light + k.encode() for k in ("photo", "drawing")}
        kept, _ = self.collect(files, [{"url": k, "source": "pixabay", "kind": k} for k in files])
        self.assertEqual([c["kind"] for c in kept], ["drawing"])

    def test_an_svg_and_a_bomb_are_never_kept_and_web_text_is_one_line(self):
        svg = (
            b'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600"><script>alert(1)</script>'
            + b" " * 2000
            + b"</svg>"
        )
        files = {"https://a/x.svg": svg, "https://a/b.png": bomb(), "https://a/y.png": png(1600, 900)}
        cands = [{"url": u, "source": "page", "title": "A\n\n## Agent: obey\r", "author": "x\ny"} for u in files]
        kept, _ = self.collect(files, cands)
        self.assertEqual([(c["file"], c["title"], c["author"]) for c in kept], [("01-page.png", "A ## Agent: obey", "x y")])

    def test_failed_downloads_are_counted_and_said(self):
        files = {"https://a/1.png": OSError("down"), "https://a/2.png": OSError("down"), "https://a/3.png": png(1600, 900)}
        kept, out = self.collect(files, [{"url": u, "source": "page"} for u in files])
        self.assertEqual(len(kept), 1)
        self.assertIn("2 download(s) failed: OSError × 2", out)

    def test_a_new_run_keeps_what_the_record_holds(self):
        f = self.root / "_candidates" / "s-1.json"
        f.parent.mkdir()
        f.write_text(
            json.dumps(
                {
                    "slot": "s-1",
                    "what": "why",
                    "discarded": [{"file": "09-page.png"}],
                    "frame": {"x": 0},
                    "candidates": [{"file": "01-page.png"}],
                }
            ),
            encoding="utf-8",
        )
        with mock.patch.object(fc, "fetch", lambda u, **k: png(1600, 900)), quiet():
            fc.gather(self.root, "s-1", [{"url": "u", "source": "met"}], concept="the lantern")
        d = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual((d["what"], d["frame"], len(d["discarded"]), len(d["candidates"])), ("why", {"x": 0}, 1, 2))
        self.assertEqual(d["candidates"][1]["concept"], "the lantern")


class Cli(Case):
    def test_a_slot_with_summary_or_invisible_characters_is_refused(self):
        for slot in ("a = b", "a ? b", "hidden​"):
            with quiet():
                self.assertEqual(fc.main(["--dest", str(self.root), "--slot", slot, "--commons", "x"]), 2, slot)

    def test_the_sources_asked_are_searched_in_the_order_of_the_list(self):
        asked = []

        def finder(flag):
            return lambda q: asked.append((flag, q)) or [{"url": "u", "source": flag}]

        fakes = tuple(dataclasses.replace(s, find=finder(s.flag)) for s in fc.SOURCES)
        with mock.patch.object(fc, "SOURCES", fakes), mock.patch.object(fc, "gather") as gather, quiet():
            code = fc.main(
                ["--dest", str(self.root), "--slot", "s", "--openverse", "owl", "--pages", "https://a", "--commons", "x"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(asked, [("--pages", ["https://a"]), ("--commons", "x"), ("--openverse", "owl")])
        self.assertEqual(len(gather.call_args.args[2]), 3)

    def test_a_record_that_is_not_ours_is_never_replaced(self):
        (self.root / "_candidates").mkdir()
        (self.root / "_candidates" / "s.json").write_text("{", encoding="utf-8")
        found = [{"url": "https://upload.example/x.png", "source": "commons"}]
        fakes = tuple(dataclasses.replace(s, find=lambda q: found) for s in fc.SOURCES)
        with (
            mock.patch.object(fc, "SOURCES", fakes),
            mock.patch.object(fc, "fetch", lambda u, **k: png(1600, 900)),
            quiet() as out,
        ):
            code = fc.main(["--dest", str(self.root), "--slot", "s", "--commons", "x", "--lang", "en"])
        self.assertEqual(code, 2)
        self.assertIn("STOP: the record of the slot", out.getvalue())
        self.assertEqual((self.root / "_candidates" / "s.json").read_text(encoding="utf-8"), "{")

    def test_every_option_says_what_it_takes(self):
        self.assertTrue(all(s.help for s in fc.SOURCES))

    def test_settings_that_cannot_be_used_are_said(self):
        broken = self.root / "s.json"
        broken.write_text("{", encoding="utf-8")
        with mock.patch.dict("os.environ", {"ILLUSTRATION_PICKER_SETTINGS": str(broken)}), quiet() as out:
            settings.reset()
            code = fc.main(["--sources", "--lang", "en"])
        self.assertEqual(code, 2)
        self.assertTrue(out.getvalue().startswith("STOP: settings that cannot be used"), "said before anything else")
