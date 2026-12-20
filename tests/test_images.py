"""images.py: type and size read from the header without Pillow; thumbnail, crop and colour with
it, web formats only."""

import struct
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import images
from helpers import Case, png, quiet, real_png


def jpeg(w, h, orientation=None):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    exif = b""
    if orientation:
        tiff = (
            b"II*\x00"
            + struct.pack("<I", 8)
            + struct.pack("<H", 1)
            + struct.pack("<HHII", 0x0112, 3, 1, orientation)
            + b"\x00\x00\x00\x00"
        )
        exif = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + tiff
    dqt = b"\xff\xdb" + struct.pack(">H", 4) + b"\x00\x00"
    sof = b"\xff\xc2" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + exif + dqt + sof + b"\xff\xd9"


class Types(Case):
    def test_png_jpeg_gif(self):
        self.assertEqual(images.image_info(png(1920, 1080)), ("png", 1920, 1080))
        self.assertEqual(images.image_info(jpeg(1600, 900)), ("jpg", 1600, 900))
        self.assertEqual(images.image_info(b"GIF89a" + struct.pack("<HH", 640, 480) + b"\x00" * 20), ("gif", 640, 480))

    def test_webp_lossy_lossless_extended(self):
        lossy = (
            b"RIFF"
            + b"\x00" * 4
            + b"WEBP"
            + b"VP8 "
            + b"\x00" * 4
            + b"\x00\x00\x00"
            + b"\x9d\x01\x2a"
            + struct.pack("<HH", 1200, 800)
            + b"\x00" * 10
        )
        self.assertEqual(images.image_info(lossy), ("webp", 1200, 800))
        bits = (1000 - 1) | ((700 - 1) << 14)
        lossless = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"VP8L" + b"\x00" * 4 + b"\x2f" + struct.pack("<I", bits)
        self.assertEqual(images.image_info(lossless), ("webp", 1000, 700))
        extended = (
            b"RIFF"
            + b"\x00" * 4
            + b"WEBP"
            + b"VP8X"
            + b"\x00" * 4
            + b"\x00" * 4
            + (1999).to_bytes(3, "little")
            + (1499).to_bytes(3, "little")
        )
        self.assertEqual(images.image_info(extended), ("webp", 2000, 1500))

    def test_an_svg_is_recognised_to_be_refused_and_an_error_page_is_no_image(self):
        self.assertEqual(images.image_info(b'<?xml version="1.0"?><svg width="800px" height="600">')[0], "svg")
        self.assertEqual(images.image_info(b"<!doctype html><html><body>429</body></html>")[0], None)
        self.assertEqual(images.image_info(b"")[0], None)

    def test_a_photo_taken_upright_is_shown_upright(self):
        self.assertEqual(images.shown_size(jpeg(4000, 3000)), (4000, 3000))
        self.assertEqual(images.shown_size(jpeg(4000, 3000, orientation=6)), (3000, 4000))
        self.assertEqual(images.shown_size(jpeg(4000, 3000, orientation=3)), (4000, 3000))


class WithPillow(Case):
    def test_thumbnail_of_a_web_image_and_nothing_for_another_format(self):
        target = self.root / "t.jpg"
        self.assertTrue(images.thumbnail(real_png(1600, 900), target, self.root))
        from PIL import Image

        with Image.open(target) as im:
            self.assertEqual(im.size, (520, 293))
        eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 900 600\nshowpage\n"
        self.assertFalse(images.thumbnail(eps, self.root / "u.jpg", self.root))
        self.assertFalse((self.root / "u.jpg").exists())

    def test_crop_and_colour_are_applied_and_the_bytes_kept_otherwise(self):
        source = self.root / "a.png"
        source.write_bytes(real_png(200, 100, (200, 40, 40)))
        images.save_copy(source, self.root / "same.png", self.root)
        self.assertEqual((self.root / "same.png").read_bytes(), source.read_bytes(), "no crop nor colour: the bytes as they are")
        images.save_copy(source, self.root / "crop.png", self.root, crop=[25, 0, 50, 100], colour="bw")
        from PIL import Image

        with Image.open(self.root / "crop.png") as im:
            r, g, b = im.convert("RGB").getpixel((10, 10))
            self.assertEqual((im.size, r == g == b), ((100, 100), True))

    def test_only_a_web_image_is_copied(self):
        (self.root / "a.png").write_bytes(b"%!PS-Adobe-3.0\n")
        with self.assertRaises(images.ImageRefused):
            images.save_copy(self.root / "a.png", self.root / "b.png", self.root)

    def test_an_old_pillow_is_said_not_a_crash(self):
        real_png(1, 1)  # skips without Pillow
        with mock.patch.object(images, "_pillow_version", lambda: (9, 4)):
            with self.assertRaises(ImportError):
                images.pil()
            with quiet() as out:
                self.assertFalse(images.has_pillow())
        self.assertIn("Pillow 10.3 or later", out.getvalue())

    def test_a_damaged_image_gives_no_thumbnail_and_no_copy(self):
        data = real_png(300, 200)
        damaged = data[:60] + b"XXXX" + data[64:]  # a chunk type broken after the header
        self.assertEqual(images.image_info(damaged)[0], "png", "the header alone looks right")
        self.assertFalse(images.thumbnail(damaged, self.root / "t.jpg", self.root))
        (self.root / "a.png").write_bytes(damaged)
        with self.assertRaises(images.ImageRefused) as caught:
            images.save_copy(self.root / "a.png", self.root / "b.png", self.root, crop=[0, 0, 50, 50])
        self.assertEqual(caught.exception.code, "damaged")

    def test_a_decompression_bomb_gives_no_thumbnail(self):
        real_png(1, 1)  # skips without Pillow
        self.assertFalse(images.thumbnail(png(10000, 8900, bytes(30000)), self.root / "b.jpg", self.root))
