"""What several test files need: images, answers of a server, projects, settings and language
put back after each test."""

import contextlib
import io
import json
import os
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import _paths
import messages
import settings


def png(w, h, filler=bytes(range(256)) * 80):
    """A PNG header of w x h followed by filler: enough for image_info and the size thresholds,
    not for Pillow."""
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    return b"\x89PNG\r\n\x1a\n" + chunk + filler


def real_png(w, h, colour=(40, 120, 200)):
    """A PNG Pillow can open; skips the test without Pillow."""
    try:
        from PIL import Image
    except ImportError:
        raise unittest.SkipTest("Pillow is not installed") from None
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, "PNG")
    return out.getvalue()


class Response:
    """What an opener returns: a body read once, and headers."""

    def __init__(self, body, headers=None):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.headers = headers or {}

    def read(self, size=-1):
        size = len(self.body) if size is None or size < 0 else size
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@contextlib.contextmanager
def quiet():
    """What the scripts print, captured: yields the buffer."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        yield out


class Case(unittest.TestCase):
    """A test with a temporary folder (self.root), in English, with the default settings; what a
    test changes in them is put back."""

    lang = "en"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="illustration-picker-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        messages.set_lang(self.lang)
        self.addCleanup(messages.set_lang, None)
        self.addCleanup(settings.configure, [], cache=str(_paths.CACHE))

    def configure(self, **values):
        """Settings of this test only."""
        settings.configure([], **dict({"cache": str(_paths.CACHE)}, **values))


def link(target, place):
    """A link as git makes them when it clones; a junction on Windows without the right to make one."""
    try:
        os.symlink(target, place, target_is_directory=Path(target).is_dir())
    except OSError:
        if os.name != "nt" or not Path(target).is_dir():
            raise unittest.SkipTest("no right to make a link here") from None
        import _winapi

        _winapi.CreateJunction(str(target), str(place))


def project(root, credits=None, **candidate):
    """<root>/talk: one slot, slide-1, with one Unsplash candidate; credits.json when given."""
    dest = Path(root) / "talk"
    (dest / "_candidates" / "slide-1").mkdir(parents=True)
    (dest / "_candidates" / "slide-1" / "01-unsplash.png").write_bytes(png(900, 600))
    c = dict(
        {
            "file": "01-unsplash.png",
            "source": "unsplash",
            "page": "https://unsplash.com/photos/x",
            "download_location": "https://api.unsplash.com/photos/x/download",
        },
        **candidate,
    )
    (dest / "_candidates" / "slide-1.json").write_text(json.dumps({"slot": "slide-1", "candidates": [c]}), encoding="utf-8")
    if credits is not None:
        (dest / "credits.json").write_text(json.dumps(credits), encoding="utf-8")
    return dest


def board_data(page):
    """The data written into a board page."""
    return json.loads(page.split("const data = ", 1)[1].split(";\n", 1)[0])
