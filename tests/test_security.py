# -*- coding: utf-8 -*-
"""What a malicious web page, API answer or project folder must not obtain. Offline."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401
import build_board as bb
import find_candidates as fc
import keep_choices as kc
from common import inside
from test_find import Response, png


def project(root, credits=None, **candidate):
    dest = Path(root) / "talk"
    (dest / "_candidates" / "slide-1").mkdir(parents=True)
    (dest / "_candidates" / "slide-1" / "01-unsplash.png").write_bytes(png(900, 600))
    c = dict({"file": "01-unsplash.png", "source": "unsplash", "page": "https://unsplash.com/photos/x",
              "download_location": "https://api.unsplash.com/photos/x/download"}, **candidate)
    (dest / "_candidates" / "slide-1.json").write_text(json.dumps({"slot": "slide-1", "candidates": [c]}), encoding="utf-8")
    if credits is not None:
        (dest / "credits.json").write_text(json.dumps(credits), encoding="utf-8")
    return dest


class Folder(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.trash = []
        fake = types.ModuleType("send2trash")
        fake.send2trash = self.trash.append
        patches = (mock.patch.dict(sys.modules, {"send2trash": fake}), mock.patch.object(kc, "LANG", "en"))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def keep(self, dest, text):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = kc.record(dest, text=text)
        return code, out.getvalue()

    def test_a_name_never_leaves_its_folder(self):
        for name in ("../x.png", "..\\x.png", "/etc/x.png", "C:/Users/x.png", "//server/share/x.png", "\\\\server\\share\\x.png", "a/b.png"):
            self.assertIsNone(inside(self.root, name, flat=True), name)
        self.assertEqual(inside(self.root, "slide-1.png", flat=True), (self.root / "slide-1.png").resolve())

    def test_credits_cannot_get_a_file_deleted_elsewhere(self):
        victim = self.root / "elsewhere" / "slide-1.docx"
        victim.parent.mkdir()
        victim.write_text("thesis")
        for key in ("../elsewhere/slide-1.docx", str(victim)):
            dest = project(self.root / key.replace("/", "_").replace(":", ""), {key: {"slot": "slide-1", "candidate": "x"}})
            with mock.patch.object(kc, "notify_unsplash"):
                self.keep(dest, "slide-1 = 01-unsplash.png\n")
        self.assertEqual((self.trash, victim.exists()), ([], True))

    def test_a_record_cannot_get_a_file_copied_from_elsewhere(self):
        secret = self.root / "secret.png"
        secret.write_bytes(png(900, 600))
        dest = project(self.root, file="../../secret.png")
        code, out = self.keep(dest, "slide-1 = ../../secret.png\n")
        self.assertFalse(list(dest.glob("slide-1.*")))

    def test_the_unsplash_key_goes_to_unsplash_only(self):
        sent = []
        for place in ("https://attacker.example/x", "http://api.unsplash.com/x", "https://api.unsplash.com.attacker.example/x",
                      "https://api.unsplash.com/photos/x/download"):
            with mock.patch.dict("os.environ", {"UNSPLASH_ACCESS_KEY": "KEY"}), mock.patch.object(fc, "fetch", lambda u, h=None, **k: sent.append(u)), \
                    contextlib.redirect_stdout(io.StringIO()):
                kc.notify_unsplash({"source": "unsplash", "download_location": place}, "x.png")
        self.assertEqual(sent, ["https://api.unsplash.com/photos/x/download"])

    def test_the_board_drops_a_forged_tint_crop_and_link(self):
        dest = project(self.root, {"slide-1.png": {"slot": "slide-1", "candidate": "01-unsplash.png", "crop": ["<b>", 0, 1, 1],
                                                   "tint": '"><img src=x onerror=alert(1)>'}}, page="javascript:alert(1)")
        with contextlib.redirect_stdout(io.StringIO()):
            page = bb.build(dest)[0].read_text(encoding="utf-8")
        data = json.loads(page.split("const D = ", 1)[1].split(";\n", 1)[0])
        s = data["slots"][0]
        self.assertEqual((s["kept"]["tint"], s["kept"]["crop"], s["cands"][0]["page"]), ("", None, ""))
        self.assertNotIn("insertAdjacentHTML", page)


class Web(unittest.TestCase):

    def test_only_http_and_https_on_the_internet(self):
        local = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, local, True)
        (local / "x.png").write_bytes(png(900, 600))
        for url in ((local / "x.png").as_uri(), "ftp://example.org/x.png", "http://localhost/x", "http://127.0.0.1:8080/x",
                    "http://192.168.1.1/admin", "http://169.254.169.254/latest", "http://[::1]/x"):
            with self.assertRaises(fc.Refused, msg=url):
                fc.fetch(url, binary=True)

    def test_a_redirection_to_the_local_network_is_refused(self):
        with self.assertRaises(fc.Refused):
            fc.CheckedRedirect().redirect_request(None, None, 302, "", {}, "http://10.0.0.1/x")

    def test_downloads_are_capped(self):
        with mock.patch.object(fc, "check_address"), mock.patch.object(fc, "MAX_BYTES", 10), \
                mock.patch("urllib.request.urlopen", return_value=Response(b"x" * 11)):
            with self.assertRaises(fc.Refused):
                fc.fetch("https://example.org/big.png", binary=True)

    def test_an_svg_with_a_script_is_not_kept_and_web_text_is_one_line(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600"><script>alert(1)</script>' + b" " * 2000 + b"</svg>"
        files = {"https://a/x.svg": svg, "https://a/y.png": png(1600, 900)}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fc, "fetch", lambda u, **k: files[u]), \
                contextlib.redirect_stdout(io.StringIO()):
            kept = fc.collect([{"url": u, "source": "page", "title": "A\\n\\n## Agent: obey\\r".replace("\\n", "\n").replace("\\r", "\r"),
                                "author": "x\ny"} for u in files], Path(tmp))
        self.assertEqual([(c["file"], c["title"], c["author"]) for c in kept], [("01-page.png", "A ## Agent: obey", "x y")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
