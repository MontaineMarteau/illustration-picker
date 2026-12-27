"""The board in a real browser: click, drag, type, crop, then compare the saved images with
what was on screen. A script can be valid, raise no error, and still not answer to a click.

Skipped without playwright and Pillow:
    pip install playwright pillow python-pptx && playwright install chromium
"""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import build_board as bb
import keep_choices as kc
import messages
import slides

try:
    from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat
    from playwright.sync_api import sync_playwright

    MISSING = ""
except ImportError as e:
    MISSING = str(e)


def draw(path, w, h, seed):
    """Every area of the image can be recognised: a wrong crop shows in the comparison."""
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for i in range(8):
        for j in range(6):
            d.rectangle(
                [i * w // 8, j * h // 6, (i + 1) * w // 8, (j + 1) * h // 6],
                fill=((i * 34 + seed * 40) % 256, (j * 48 + seed * 25) % 256, (i * j * 9 + seed * 70) % 256),
            )
    im.save(path, **({"quality": 95} if path.suffix == ".jpg" else {}))


def make(root):
    dest = root / "my-talk" / "illustrations"
    base = dest / "_candidates"
    for g, slot in enumerate(("cover", "slide-2", "slide-10")):
        (base / slot).mkdir(parents=True)
        cands = []
        for n in (1, 2, 3, 101):
            name = "%02d-%s" % (n, "openverse.png" if n == 2 else "unsplash.jpg")
            draw(base / slot / name, *((900, 600) if n != 3 else (500, 800)), seed=g * 5 + n % 7)
            cands.append(
                {
                    "file": name,
                    "source": "openverse" if n == 2 else "unsplash",
                    "author": "Author %d" % n,
                    "licence": "CC BY-SA 4.0" if n == 2 else "Unsplash License",
                    "title": "</script> Image <b>%d</b>" % n,
                    "concept": "drawings" if n == 2 else "photos",
                    "page": "https://example.org/%d" % n,
                }
            )
        draw(base / slot / "50-page.jpg", 900, 600, 3)
        (base / (slot + ".json")).write_text(
            json.dumps(
                {
                    "slot": slot,
                    "what": "What the image shows",
                    "recommended": ["03-unsplash.jpg"],
                    "frame": {"x": 0.5, "y": 0.1, "w": 0.4, "h": 0.6},
                    "candidates": cands,
                    "discarded": [{"file": "50-page.jpg", "source": "page", "reason": "duplicate"}],
                }
            ),
            encoding="utf-8",
        )
    return dest


def distance(a, b):
    """Mean difference per pixel, 0 to 255, edges left out (half a line is interpolated there)."""
    b = ImageOps.fit(b.convert("RGB"), a.size)
    zone = (4, 4, a.size[0] - 4, a.size[1] - 4)
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(zone), b.crop(zone))).mean) / 3


@unittest.skipIf(MISSING, MISSING)
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception:
            cls.browser = cls.pw.chromium.launch(channel="msedge")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.dest = make(self.root)
        messages.set_lang("en")
        self.addCleanup(messages.set_lang, None)
        self.context = self.browser.new_context(viewport={"width": 1646, "height": 850}, locale="en-GB")
        self.addCleanup(self.context.close)
        self.p, self.errors = self.context.new_page(), []
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        # Without a deck nor frames the image is shown alone; these boards have simulated slides.
        self.content = {
            "cover": {"title": "My talk", "rank": 0},
            "slide-2": {"title": "Two", "rank": 1},
            "slide-10": {"title": "Ten", "rank": 2},
        }
        self.open()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def open(self, **options):
        with contextlib.redirect_stdout(io.StringIO()):
            out = bb.build(self.dest, content=self.content, **options)[0]
        self.p.goto(out.as_uri())
        self.ready()

    def ready(self):
        self.p.wait_for_function("document.documentElement.dataset.ready === '1'")
        self.p.wait_for_timeout(200)

    summary = property(lambda s: s.p.locator("#summary").input_value())
    lines = property(lambda s: [x for x in s.summary.splitlines() if not x.startswith("#")])
    shown = property(lambda s: s.p.eval_on_selector_all("#grids > .grid > .card", "l => l.map(x => x.dataset.ref)"))
    status = property(lambda s: s.p.locator("#status").inner_text())

    def card(self, ref):
        return self.p.locator('#grids .card[data-ref="%s"]' % ref)

    def button(self, ref, name):
        self.card(ref).hover()  # the buttons of an image only show under the mouse
        self.card(ref).locator("." + name).click()

    def slot(self, name):
        return self.p.locator('#slots .slot[data-slot="%s"]' % name)

    def photo(self):
        self.p.wait_for_timeout(250)
        return Image.open(io.BytesIO(self.p.locator("#stage .frame").screenshot())).convert("RGB")

    def record(self, text):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(kc, "notify_unsplash"):
            code = kc.record_summary(self.dest, text)
        return code, out.getvalue()

    def test_another_local_page_cannot_write_lines_into_the_summary(self):
        """Browser storage is shared by every local page: what it holds is checked again."""
        import re

        self.p.evaluate("""() => {
            localStorage.setItem(KEY, JSON.stringify({cover: '01-unsplash.jpg'}));
            const tint = '#123456\\nslide-2 = 03-unsplash.jpg';
            localStorage.setItem(KEY + ':state', JSON.stringify({crops: {'cover|cover/01-unsplash.jpg': {tint}}}));
            const hidden = 'calm\\u200b\\u202e' + String.fromCodePoint(0xE0041, 0xE0042);
            const ideas = {'slide-2': 'warm light\\nslide-10 = 01-unsplash.jpg', 'slide-10': hidden};
            localStorage.setItem(KEY + ':ideas', JSON.stringify(ideas));
        }""")
        self.p.reload()
        self.ready()
        self.assertEqual([x for x in self.lines if re.match(r"^\S+ = ", x)], ["cover = 01-unsplash.jpg"])
        self.assertEqual([x for x in self.lines if x.startswith("slide-2")], ["slide-2 ? warm light slide-10 = 01-unsplash.jpg"])
        self.assertNotIn(self.root.name, " ".join(self.p.evaluate("Object.keys(localStorage)")))
        self.assertEqual([x for x in self.lines if x.startswith("slide-10")], ["slide-10 ? calm"])

    def test_everything_is_reached_with_the_wheel(self):
        p = self.p
        for w, h, least in ((1646, 850, 0.7), (823, 850, 0.6), (1366, 620, 0.7)):
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(300)
            b = p.locator("#grids").bounding_box()
            self.assertGreaterEqual(b["width"] * b["height"] / (w * h), least, "the screen belongs to the images")
            self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            p.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
            for _ in range(20):
                p.mouse.wheel(0, 900)
            p.wait_for_timeout(200)
            self.assertLessEqual(
                p.evaluate(
                    "Math.max(...[...document.querySelectorAll('#grids > .grid > .card')]"
                    ".map(x => x.getBoundingClientRect().bottom))"
                ),
                h + 1,
            )

    def test_the_two_zones_are_told_apart(self):
        """On a screenshot, the document of the user is not mistaken for the images found."""
        p = self.p
        title, count = p.locator("#zone-document"), p.locator("#count")
        self.assertEqual((title.inner_text(), count.inner_text()), ("Your presentation", "4 for “My talk”"))
        p.locator('#filter button[data-k="drawing"]').click()
        self.slot("slide-10").click()
        self.assertEqual(count.inner_text(), "1 for “Ten”", "the count is the one of the images on screen")
        self.assertEqual(p.locator("#slots .number").all_inner_texts(), ["", "2", "10"], "the number of the slide, not a rank")
        light = """s => { const c = getComputedStyle(document.querySelector(s)).backgroundColor.match(/\\d+/g).map(Number);
            return (c[0] + c[1] + c[2]) / 3; }"""
        self.assertLess(p.evaluate(light, "#side"), 60)
        self.assertGreater(p.evaluate(light, "#wall"), 230)
        p.locator("#lang").click()
        self.assertEqual((title.inner_text(), count.inner_text()), ("Votre présentation", "1 pour « Ten »"))

    def test_the_text_of_the_dark_side_can_be_read(self):
        """WCAG AA: 4.5 to 1 between a text and the background it is written on."""
        self.card("cover/01-unsplash.jpg").hover()
        faint = self.p.evaluate("""() => {
            const rgb = s => s.match(/[\\d.]+/g).map(Number);
            const lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
                return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
            const back = n => { for (; n; n = n.parentElement) { const c = rgb(getComputedStyle(n).backgroundColor);
                if (c.length < 4 || c[3] > 0) return c.slice(0, 3); } return [255, 255, 255]; };
            return $$('#side *').filter(n => !n.closest('.picture') && !n.disabled && n.offsetParent &&
                [...n.childNodes].some(t => t.nodeType === 3 && t.data.trim())).map(n => {
                const a = lum(rgb(getComputedStyle(n).color).slice(0, 3)), b = lum(back(n));
                return [n.id || n.className, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)]; }).filter(x => x[1] < 4.5);
        }""")
        self.assertEqual(faint, [])

    def test_click_hover_discard_filter(self):
        p = self.p
        self.assertEqual(
            [r.split("/")[1] for r in self.shown],
            ["03-unsplash.jpg", "101-unsplash.jpg", "01-unsplash.jpg", "02-openverse.png"],
            "the recommended one, then the most recent, even beyond 99",
        )
        self.card("cover/01-unsplash.jpg").hover()
        self.assertEqual((p.locator("#preview .frame img").count(), self.lines), (1, []), "hovering tries, it does not choose")
        self.assertIn("free to use", p.locator("#usage").inner_text())
        p.mouse.move(5, 5)
        self.assertEqual(p.locator("#preview .frame img").count(), 0)
        self.card("cover/01-unsplash.jpg").click()
        self.assertEqual(self.lines, ["cover = 01-unsplash.jpg"])
        self.assertEqual(self.summary.splitlines()[0], "# board my-talk — my-talk")
        self.card("cover/01-unsplash.jpg").click()
        self.assertEqual(self.lines, [])
        self.card("cover/101-unsplash.jpg").dblclick()
        self.assertEqual(self.lines, ["cover = 101-unsplash.jpg"], "a double click does not undo")
        self.button("cover/101-unsplash.jpg", "discard")
        self.assertEqual((self.lines, "cover/101-unsplash.jpg" in self.shown), ([], False))
        fold = p.locator("details.fold")
        self.assertEqual(fold.locator("summary").inner_text(), "Discarded images (2)")
        fold.locator("summary").click()
        fold.locator('.card[data-ref="cover/101-unsplash.jpg"] .restore').click()
        self.assertIn("cover/101-unsplash.jpg", self.shown)
        p.locator('#filter button[data-k="drawing"]').click()
        self.assertEqual(self.shown, ["cover/02-openverse.png"])

    def test_drag_undo_keyboard(self):
        p = self.p
        self.card("cover/01-unsplash.jpg").click()
        self.card("cover/01-unsplash.jpg").drag_to(self.slot("slide-10"))
        self.assertEqual(self.lines, ["slide-10 = cover/01-unsplash.jpg"])
        self.slot("slide-10").drag_to(self.slot("slide-2"))
        self.assertEqual(self.lines, ["slide-2 = cover/01-unsplash.jpg"])
        p.locator("#toast button").click()
        self.assertEqual(self.lines, ["slide-10 = cover/01-unsplash.jpg"])
        self.slot("slide-2").click()
        for key in ("ArrowRight", "ArrowRight", "ArrowRight", "Enter"):
            p.keyboard.press(key)
        self.assertEqual(self.lines[0], "slide-2 = 01-unsplash.jpg")
        p.keyboard.press("x")
        self.assertNotIn("slide-2/01-unsplash.jpg", self.shown)
        p.keyboard.press("u")
        self.assertIn("slide-2/01-unsplash.jpg", self.shown)
        p.keyboard.press(" ")
        self.assertTrue(p.locator("#viewer").is_visible())
        p.keyboard.press("Escape")
        self.assertFalse(p.locator("#viewer").is_visible())

    def test_requests_and_language(self):
        p = self.p
        self.button("cover/02-openverse.png", "like")
        self.button("cover/03-unsplash.jpg", "discard")
        self.assertEqual(self.lines, ["cover ? like 02-openverse.png", "cover x 03-unsplash.jpg"])
        self.slot("slide-2").click()
        p.locator("#none").click()
        p.locator("#idea").click()
        p.keyboard.type("a harbour in xmas, under snow")
        self.assertEqual(self.lines[2], "slide-2 ? a harbour in xmas, under snow", "X and U are letters here")
        p.locator('#menu button[data-v="NONE"]').click()
        self.assertEqual(self.lines[2], "slide-2 = none")
        p.locator("#lang").click()
        self.assertEqual((p.locator("#adjust").inner_text(), self.lines[2]), ("Recadrer", "slide-2 = sans image"))
        self.assertEqual(p.locator("html").get_attribute("lang"), "fr")
        code, out = self.record(self.summary)
        self.assertEqual(code, 0, "a summary in French is read the same")
        self.assertIn("cover ? comme 02-openverse.png", out)
        p.reload()
        self.ready()
        self.assertEqual((p.locator("#adjust").inner_text(), len(self.lines)), ("Recadrer", 3), "language and choices survive")

    def test_the_saved_image_is_the_one_on_screen(self):
        p, seen = self.p, {}
        self.slot("slide-2").click()
        self.card("slide-2/01-unsplash.jpg").click()
        p.locator("#adjust").click()
        b = p.locator("#stage .frame").bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        p.locator("#zoom").fill("2")
        p.mouse.move(x, y)
        p.mouse.down()
        p.mouse.move(x - 70, y + 40, steps=5)
        p.mouse.up()
        p.locator('#tints [data-c="red"]').click()
        seen["slide-2.jpg"] = self.photo()
        p.locator("#v-close").click()
        self.slot("cover").click()
        self.card("cover/02-openverse.png").click()
        self.assertTrue(self.lines[0].endswith("02-openverse.png · whole"), "a drawing is not cut without being asked")
        p.locator("#adjust").click()
        p.locator('#fit [data-whole="0"]').click()
        p.locator('#tints [data-c="bw"]').click()
        seen["cover.png"] = self.photo()
        p.locator("#v-close").click()
        code, out = self.record(self.summary + "\n\nAnd read slide 4 again.")
        self.assertEqual(code, 0, out)
        self.assertIn("read slide 4 again", out)
        for name, view in seen.items():
            self.assertLess(distance(view, Image.open(self.dest / name)), 4, name)
        self.assertGreater(distance(seen["slide-2.jpg"], Image.open(self.dest / "_candidates/slide-2/01-unsplash.jpg")), 20)
        credits = json.loads((self.dest / "credits.json").read_text(encoding="utf-8"))
        self.assertTrue(credits["cover.png"]["credit"].endswith("CC BY-SA 4.0, modified"))
        self.open()
        self.assertEqual(self.lines, [], "what is saved leaves the summary")
        self.slot("slide-2").click()
        p.locator("#adjust").click()
        self.assertLess(distance(seen["slide-2.jpg"], self.photo()), 2, "and comes back with its crop")

    def test_one_image_for_every_place_of_a_web_page(self):
        draw(self.dest / "page.png", 1200, 630, 1)
        draw(self.dest / "card.png", 600, 500, 2)
        f = self.dest / "_candidates" / "cover.json"
        f.write_text(
            json.dumps(
                dict(
                    json.loads(f.read_text(encoding="utf-8")),
                    places=[
                        {"title": "Article", "image": "page.png", "frame": {"x": 0, "y": 0, "w": 0.4, "h": 1}},
                        {"title": "List", "image": "card.png", "frame": {"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.4}},
                    ],
                )
            ),
            encoding="utf-8",
        )
        self.open()
        other = self.p.locator("#elsewhere .frame img")
        self.card("cover/01-unsplash.jpg").click()
        self.assertEqual((len(self.lines), other.count()), (1, 1))
        self.assertEqual(self.p.locator("#zone-document").inner_text(), "Your page")
        self.assertEqual(other.get_attribute("src"), self.p.locator("#preview .frame img").get_attribute("src"))
        before = other.bounding_box()["width"]
        self.p.evaluate("(() => { adjust('cover', image('cover'), {z: 2}); render(); })()")
        self.assertGreater(other.bounding_box()["width"], before * 1.2, "the crop follows everywhere")

    def test_several_images_for_a_set_of_logos(self):
        f = self.dest / "_candidates" / "cover.json"
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), multiple=True)), encoding="utf-8")
        self.open()
        for n in ("03-unsplash.jpg", "01-unsplash.jpg"):
            self.card("cover/" + n).click()
        self.assertEqual(self.lines, ["cover = 01-unsplash.jpg, 03-unsplash.jpg"])
        self.content = {}
        self.open()
        self.assertEqual(self.p.locator("#zone-document").inner_text(), "Your document", "no slide here")
        self.assertEqual(self.record(self.summary)[0], 0)
        self.assertTrue((self.dest / "cover-01-unsplash.jpg").exists() and (self.dest / "cover-03-unsplash.jpg").exists())
        self.open()
        self.assertEqual((self.lines, self.p.locator("#grids .taken").count()), ([], 2))
        self.card("cover/01-unsplash.jpg").click()
        self.record(self.summary)
        self.assertFalse((self.dest / "cover-01-unsplash.jpg").exists(), "the summary gives the whole list")

    def test_without_pillow_the_choice_still_works(self):
        with mock.patch.object(bb, "has_pillow", return_value=False):
            self.open()
        self.card("cover/01-unsplash.jpg").click()
        self.assertFalse(self.p.locator("#adjust").is_visible())
        self.p.keyboard.press(" ")
        self.assertFalse(self.p.locator("#zoom").is_visible())
        self.assertEqual(self.lines, ["cover = 01-unsplash.jpg"])


@unittest.skipIf(MISSING, MISSING)
class Frames(unittest.TestCase):
    def test_read_in_the_deck_groups_included(self):
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as e:
            self.skipTest(str(e))
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        for name in ("a.jpg", "b.png"):
            draw(root / name, 400, 200, 2)
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(10), Inches(5)
        s = prs.slides.add_slide(prs.slide_layouts[6])
        img = s.shapes.add_picture(str(root / "a.jpg"), Inches(5), Inches(1), Inches(4), Inches(3))
        img.crop_left = img.crop_right = 0.2
        s.notes_slide.notes_text_frame.text = "a first note long enough to be recognised"
        s = prs.slides.add_slide(prs.slide_layouts[6])
        g = s.shapes.add_group_shape(
            [
                s.shapes.add_picture(str(root / "b.png"), Inches(1), Inches(1), Inches(2), Inches(1)),
                s.shapes.add_textbox(Inches(4), Inches(3), Inches(1), Inches(1)),
            ]
        )
        g.left, g.top, g.width, g.height = Inches(2), Inches(1), Inches(8), Inches(3)
        prs.save(str(root / "deck.pptx"))
        d = slides.read_frames(root / "deck.pptx", {"intro": "a first note long enough"})
        for name, n, want, whole in (("a", 1, (0.5, 0.2, 0.4, 0.6), False), ("b", 2, (0.2, 0.2, 0.4, 0.2), True)):
            f = d["frames"][name]
            self.assertEqual((f["slide"], f["whole"]), (n, whole))
            for k, v in zip("xywh", want, strict=True):
                self.assertAlmostEqual(f[k], v, places=2)
        self.assertEqual((d["slides"], d["largest"]["1"]["x"]), ({"intro": 1}, 0.5))

    def test_a_slot_called_slide_3_is_slide_3(self):
        self.assertEqual([slides.slide_of(x) for x in ("slide-3", "Diapo 12", "cover", "slide-3b")], [3, 12, None, None])


if __name__ == "__main__":
    unittest.main(verbosity=2)
