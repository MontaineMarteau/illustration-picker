# -*- coding: utf-8 -*-
"""Image type and size read from the header, without Pillow."""
import struct
import unittest
import zlib

import _paths  # noqa: F401
from images import image_info


def png(w, h):
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    return b"\x89PNG\r\n\x1a\n" + chunk + b"\x00" * 64


def jpeg(w, h):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    dqt = b"\xff\xdb" + struct.pack(">H", 4) + b"\x00\x00"
    sof = b"\xff\xc2" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + dqt + sof + b"\xff\xd9"


class Types(unittest.TestCase):

    def test_png(self):
        self.assertEqual(image_info(png(1920, 1080)), ("png", 1920, 1080))

    def test_jpeg_progressive_after_other_segments(self):
        self.assertEqual(image_info(jpeg(1600, 900)), ("jpg", 1600, 900))

    def test_gif(self):
        self.assertEqual(image_info(b"GIF89a" + struct.pack("<HH", 640, 480) + b"\x00" * 20),
                         ("gif", 640, 480))

    def test_webp_lossy(self):
        data = (b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8 " + b"\x00" * 4 + b"\x00\x00\x00"
                + b"\x9d\x01\x2a" + struct.pack("<HH", 1200, 800) + b"\x00" * 10)
        self.assertEqual(image_info(data), ("webp", 1200, 800))

    def test_webp_lossless(self):
        w, h = 1000, 700
        bits = (w - 1) | ((h - 1) << 14)
        data = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8L" + b"\x00" * 4 + b"\x2f" + struct.pack("<I", bits)
        self.assertEqual(image_info(data), ("webp", 1000, 700))

    def test_webp_extended(self):
        data = (b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8X" + b"\x00" * 4 + b"\x00" * 4
                + (1999).to_bytes(3, "little") + (1499).to_bytes(3, "little"))
        self.assertEqual(image_info(data), ("webp", 2000, 1500))

    def test_svg_with_size_or_viewbox(self):
        self.assertEqual(image_info(b'<?xml version="1.0"?><svg width="800px" height="600">'),
                         ("svg", 800, 600))
        self.assertEqual(image_info(b'<svg xmlns="x" viewBox="0 0 1024 512"></svg>'),
                         ("svg", 1024, 512))

    def test_an_html_error_page_is_not_an_image(self):
        self.assertEqual(image_info(b"<!doctype html><html><body>429</body></html>")[0], None)
        self.assertEqual(image_info(b"")[0], None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
