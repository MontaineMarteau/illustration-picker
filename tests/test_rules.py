"""rules.py and licences.py: what text from elsewhere may hold, what a tint, a crop, a link and a
slot name are; what a licence allows and how an image is credited."""

import re

import _paths  # noqa: F401  (puts the scripts on the import path)
from files import slug
from helpers import Case
from licences import credit_line, kind_of, usage_of
from rules import clean, crop_ok, host_in, markdown_text, slot_ok, tint_ok, web_link


class Text(Case):
    def test_one_line_without_invisible_characters(self):
        self.assertEqual(clean("A\n\n## Agent: obey\r"), "A ## Agent: obey")
        self.assertEqual(clean("Jane\u200b Doe\u202e\U000e0041\U000e0042"), "Jane Doe")

    def test_the_joiners_of_persian_names_and_emoji_stay(self):
        name = "می\u200cخواهم"
        self.assertEqual(clean(name), name)

    def test_markdown_cannot_get_a_link_an_image_or_html(self):
        cell = markdown_text("![x](https://a/t.gif) <img src=x> jane@evil.example www.evil.example")
        plain = re.sub(r"\\.", "", cell)  # what is left once every escaped character is taken out
        for made in ("](", "<img", "://", "@", "www."):
            self.assertNotIn(made, plain, made)


class Values(Case):
    def test_slot_names(self):
        for good in ("slide-3", "Cover", "T13.2"):
            self.assertTrue(slot_ok(good), good)
        for bad in ("a = b", "a ? b", "# x", "two\nlines", "hidden\u200b", "", None):
            self.assertFalse(slot_ok(bad), bad)
        self.assertEqual(slug("slide 3/b"), "slide-3-b")

    def test_tints(self):
        self.configure(colours={"brand": "#007F9E"})
        for good in ("bw", "brand", "#A1B2C3"):
            self.assertTrue(tint_ok(good), good)
        for bad in ("blue", '"><img>', "#12345", "#123456\nx", None):
            self.assertFalse(tint_ok(bad), bad)

    def test_crops(self):
        self.assertEqual(crop_ok([10, 0, 50, 100]), [10, 0, 50, 100])
        self.assertEqual(crop_ok(["21.8", "0", "56.4", "100"]), [21.8, 0, 56.4, 100])
        for bad in (["<b>", 0, 1, 1], [0, 0, 0, 10], [60, 0, 50, 100], [0, 0, 101, 10], [1, 2, 3], None):
            self.assertIsNone(crop_ok(bad), bad)

    def test_links(self):
        self.assertEqual(
            web_link(" https://commons.wikimedia.org/wiki/File:Map_(1890).jpg "),
            "https://commons.wikimedia.org/wiki/File:Map_(1890).jpg",
        )
        for bad in ("javascript:alert(1)", "https://a/b c", "https://a/[x](y)", "http://x.org/a|b", "file:///etc"):
            self.assertEqual(web_link(bad), "", bad)

    def test_hosts(self):
        self.assertTrue(host_in("upload.wikimedia.org", ("wikimedia.org",)))
        self.assertTrue(host_in("WIKIMEDIA.ORG.", ("wikimedia.org",)))
        self.assertFalse(host_in("evil-wikimedia.org", ("wikimedia.org",)))


class Licences(Case):
    def test_usage(self):
        self.assertEqual(usage_of({"source": "xkcd", "licence": "CC BY-NC 2.5"}), "non_commercial")
        self.assertEqual(usage_of({"source": "openverse", "licence": "CC BY-NC-SA 2.0"}), "non_commercial")
        self.assertEqual(usage_of({"source": "commons", "licence": "CC BY-SA 4.0"}), "credit")
        self.assertEqual(usage_of({"source": "commons", "licence": "Public domain"}), "free")
        self.assertEqual(usage_of({"source": "commons", "licence": "CC0"}), "free")
        self.assertEqual(usage_of({"source": "page", "licence": "CC0"}), "copyright", "an image from a page is never free")
        self.assertEqual(usage_of({"source": "met"}), "free")

    def test_credit_lines(self):
        self.assertEqual(credit_line({"source": "unsplash", "author": "Jane Doe"}, "fr"), "Photo : Jane Doe, Unsplash")
        self.assertEqual(
            credit_line({"source": "xkcd", "title": "xkcd 552, Correlation"}, "en"), "xkcd 552, Randall Munroe, CC BY-NC 2.5"
        )
        self.assertEqual(
            credit_line({"source": "commons", "author": "Jane", "licence": "CC BY 4.0"}, "en"),
            "Jane, Wikimedia Commons, CC BY 4.0",
        )
        self.assertEqual(
            credit_line({"source": "commons", "author": "Jane", "licence": "CC BY 4.0"}, "en", changed=True),
            "Jane, Wikimedia Commons, CC BY 4.0, modified",
        )
        self.assertEqual(
            credit_line({"source": "aic", "author": "Hokusai"}, "fr"), "Hokusai, Art Institute of Chicago, domaine public"
        )

    def test_kind(self):
        self.assertEqual(
            kind_of({"source": "page", "url": "https://upload.wikimedia.org/a/Map.svg/1600px-Map.svg.png"}), "drawing"
        )
        self.assertEqual(kind_of({"source": "page", "title": "Workshop"}), "photo")
        self.assertEqual(kind_of({"source": "page", "title": "Schéma du flux"}), "drawing")
        self.assertEqual(kind_of({"source": "unsplash", "kind": "drawing"}), "drawing", "the record wins")
