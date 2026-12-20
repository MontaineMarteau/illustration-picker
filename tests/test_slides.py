"""slides.py: the copy handed to PowerPoint fetches nothing from elsewhere and holds no macro, however
its parts are written; the slides of a deck are read and exported once (a fake exporter stands
for PowerPoint)."""

import xml.etree.ElementTree as ET
import zipfile
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import slides
from helpers import Case, quiet, real_png

IMG = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Override PartName="/ppt/presentation.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>'
)
UNC = "\\\\attacker.example\\share\\a.png"


def rels(*items, ns=slides.RELS):
    return '<Relationships xmlns="%s">%s</Relationships>' % (ns, "".join(items))


class SafeCopy(Case):
    def deck(self, name, parts, types=TYPES):
        deck = self.root / name
        with zipfile.ZipFile(deck, "w") as z:
            z.writestr("[Content_Types].xml", types)
            for part, data in parts.items():
                z.writestr(part, data)
        return deck

    def test_a_link_outside_the_deck_points_to_nothing_however_written(self):
        base = '<Relationship Id="rId1" Type="%s" Target="%s" TargetMode="External"/>' % (IMG, UNC)
        variants = {
            "plain": ("_rels/slide1.xml.rels", rels(base), "utf-8"),
            "quotes": (
                "_rels/slide1.xml.rels",
                "<Relationships xmlns='%s'><Relationship Id='rId1' Type='%s' Target='%s' TargetMode='External'/></Relationships>"
                % (slides.RELS, IMG, UNC),
                "utf-8",
            ),
            "spaces": (
                "_rels/slide1.xml.rels",
                '<Relationships xmlns="%s"><Relationship Id = "rId1" Type = "%s" '
                'Target = "%s" TargetMode = "External"/></Relationships>' % (slides.RELS, IMG, UNC),
                "utf-8",
            ),
            "entity": ("_rels/slide1.xml.rels", rels(base.replace("External", "&#69;xternal")), "utf-8"),
            "utf16": ("_rels/slide1.xml.rels", '<?xml version="1.0" encoding="UTF-16"?>' + rels(base), "utf-16"),
            "trick": (
                "_rels/slide1.xml.rels",
                '<Relationships xmlns="%s" xmlns:xType="urn:x/hyperlink">%s</Relationships>' % (slides.RELS, base),
                "utf-8",
            ),
            "prefix": (
                "_rels/slide1.xml.rels",
                '<r:Relationships xmlns:r="%s"><r:Relationship Id="rId1" Type="%s" '
                'Target="%s" TargetMode="External"/></r:Relationships>' % (slides.RELS, IMG, UNC),
                "utf-8",
            ),
            "case": ("_rels/slide1.xml.RELS", rels(base), "utf-8"),
            "order": (
                "_rels/slide1.xml.rels",
                rels('<Relationship Id="rId1" Type="%s" Target="%s?a&gt;b" TargetMode="External"/>' % (IMG, UNC)),
                "utf-8",
            ),
        }
        for label, (name, xml, enc) in variants.items():
            copy = self.root / (label + "-copy.pptx")
            slides.safe_copy(self.deck(label + ".pptx", {"ppt/slides/" + name: xml.encode(enc)}), copy)
            part = zipfile.ZipFile(copy).read("ppt/slides/" + name)
            self.assertNotIn(b"attacker", part, label)
            self.assertEqual(ET.fromstring(part)[0].get("Target"), "missing", label)

    def test_hyperlinks_and_inner_parts_stay(self):
        hyper = '<Relationship Id="rId2" Type="%s" Target="https://example.org/" TargetMode="External"/>' % slides.HYPERLINK[0]
        inner = '<Relationship Id="rId3" Type="%s" Target="../media/image1.png"/>' % IMG
        deck = self.deck("kept.pptx", {"ppt/slides/_rels/slide1.xml.rels": rels(hyper, inner), "ppt/media/image1.png": b"PNG"})
        slides.safe_copy(deck, self.root / "copy.pptx")
        with zipfile.ZipFile(self.root / "copy.pptx") as z:
            out = z.read("ppt/slides/_rels/slide1.xml.rels").decode()
            self.assertEqual(z.read("ppt/media/image1.png"), b"PNG")
        self.assertIn("https://example.org/", out)
        self.assertIn("../media/image1.png", out)

    def test_a_deck_with_macros_or_a_doctype_is_refused(self):
        for macro in ("macroEnabled", "MacroEnabled", "macro&#69;nabled"):
            deck = self.deck("m.pptx", {}, TYPES.replace("presentation.main+xml", "presentation.%s.main+xml" % macro))
            with self.assertRaises(slides.DeckRefused, msg=macro) as caught:
                slides.safe_copy(deck, self.root / "c.pptx")
            self.assertEqual(caught.exception.code, "macros")
        deck = self.deck("d.pptx", {"ppt/slides/_rels/slide1.xml.rels": '<!DOCTYPE x [<!ENTITY a "b">]>' + rels()})
        with self.assertRaises(slides.DeckRefused) as caught:
            slides.safe_copy(deck, self.root / "c.pptx")
        self.assertEqual(caught.exception.code, "bad_part")
        (self.root / "n.pptx").write_bytes(b"not a zip")
        with self.assertRaises(slides.DeckRefused):
            slides.safe_copy(self.root / "n.pptx", self.root / "c.pptx")


class Prepare(Case):
    def test_exported_once_then_read_from_the_cache(self):
        try:
            from pptx import Presentation
        except ImportError:
            self.skipTest("python-pptx is not installed")
        png = real_png(1920, 1080)
        prs = Presentation()
        for _ in range(2):
            prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(self.root / "deck.pptx")
        calls = []

        def exporter(copy, folder):
            calls.append(copy.name)
            for i in (1, 2):
                (folder / ("Slide%d.PNG" % i)).write_bytes(png)

        self.configure(cache=str(self.root / "cache"))
        with quiet() as out:
            d = slides.prepare(self.root / "talk", self.root / "deck.pptx", exporter=exporter)
            again = slides.prepare(self.root / "talk", self.root / "deck.pptx", exporter=exporter)
        self.assertEqual((d["count"], calls, again["count"]), (2, ["deck.pptx"], 2), "exported once, from a copy")
        self.assertTrue(any((self.root / "cache").glob("*/s01.jpg")))
        self.assertIn("export through PowerPoint", out.getvalue())

    def test_only_a_pptx_and_without_powerpoint_said(self):
        (self.root / "deck.pptm").write_bytes(b"x")
        with quiet() as out:
            self.assertIsNone(slides.prepare(self.root, self.root / "deck.pptm"))
        self.assertIn("slides not exported", out.getvalue())
        (self.root / "deck.pptx").write_bytes(b"x")
        with mock.patch.object(slides.sys, "platform", "linux"), quiet() as out:
            self.assertIsNone(slides.prepare(self.root, self.root / "deck.pptx"))
        self.assertIn("PowerPoint on Windows", out.getvalue())

    def test_slide_numbers_in_slot_names(self):
        self.assertEqual([slides.slide_of(x) for x in ("slide-3", "Diapo 12", "cover", "slide-3b")], [3, 12, None, None])
