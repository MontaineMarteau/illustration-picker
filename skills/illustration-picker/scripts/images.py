"""Image type and size read from the first bytes of the file, with the standard library, and
what Pillow does with an image: thumbnail, crop, colour.

Covers PNG, GIF, JPEG and WebP (lossy, lossless, extended); an SVG is recognised to be refused.
Without a size, a candidate cannot be judged: a 200 px image carries nothing on a full-width
slide. Thumbnails, crops and colours need Pillow; without it the board hides them.
"""

from __future__ import annotations

import io
import re
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from files import read_file, write_file
from messages import say
from rules import MAX_PIXELS, RASTER

PIL_FORMATS = ["PNG", "JPEG", "GIF", "WEBP"]  # the formats of rules.RASTER, as Pillow names them
MIN_PILLOW = (10, 3)  # older versions decode some images with known flaws


class ImageRefused(ValueError):
    """A file kept as an image that is not one: code not_image (another format) or damaged."""

    def __init__(self, name: str, code: str = "not_image") -> None:
        super().__init__("%s: %s" % (code, name))
        self.code = code


@contextmanager
def _decoding(name: str) -> Iterator[None]:
    """Pillow says a damaged file in many ways (SyntaxError, EOFError, struct.error...): here, one."""
    try:
        yield
    except ImportError:
        raise
    except Exception as e:  # the bytes are in memory: any error of the decoder means a damaged image
        raise ImageRefused(name, "damaged") from e


def image_info(data: bytes) -> tuple[str | None, int, int]:
    """(kind, width, height); kind is None when the bytes are not an image.

    kind is one of png, gif, jpg, webp and gives the file extension; "svg" for an SVG, without
    its size: it is never kept (it can carry a script)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return "png", w, h
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        w, h = struct.unpack("<HH", data[6:10])
        return "gif", w, h
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        w, h = _webp(data)
        return "webp", w, h
    if data[:2] == b"\xff\xd8":
        w, h = _jpeg(data)
        return "jpg", w, h
    head = data[:4096].lower()
    if b"<svg" in head and (
        head.lstrip().startswith(b"<?xml") or head.lstrip().startswith(b"<svg") or head.lstrip().startswith(b"<!--")
    ):
        return "svg", 0, 0
    return None, 0, 0


def _jpeg(data: bytes) -> tuple[int, int]:
    """Walk the JPEG segments up to the first frame header (SOFn)."""
    i, n = 2, len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:  # padding
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:  # no length
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2 : i + 4])[0]
        # SOF0 to SOF15, except DHT (C4), JPG (C8) and DAC (CC).
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5 : i + 9])
            return w, h
        i += 2 + length
    return 0, 0


def _webp(data: bytes) -> tuple[int, int]:
    chunk = data[12:16]
    if chunk == b"VP8 " and len(data) >= 30:
        w, h = struct.unpack("<HH", data[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if chunk == b"VP8L" and len(data) >= 25:
        b = data[21:25]
        w = 1 + (((b[1] & 0x3F) << 8) | b[0])
        h = 1 + (((b[3] & 0x0F) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
        return w, h
    if chunk == b"VP8X" and len(data) >= 30:
        w = 1 + int.from_bytes(data[24:27], "little")
        h = 1 + int.from_bytes(data[27:30], "little")
        return w, h
    return 0, 0


# --- Pillow ----------------------------------------------------------------------------


def _pillow_version() -> tuple[int, ...]:
    import PIL

    return tuple(int(x) for x in re.findall(r"\d+", PIL.__version__)[:2])


def pil() -> Any:
    """Pillow's Image module, with the pixel cap; ImportError when Pillow is missing or old."""
    from PIL import Image

    if _pillow_version() < MIN_PILLOW:
        raise ImportError("Pillow %d.%d or later is needed: pip install -U pillow" % MIN_PILLOW)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    return Image


def pil_open(source: Any) -> Any:
    """Open with Pillow, web image formats only."""
    return pil().open(source, formats=PIL_FORMATS)


def has_pillow() -> bool:
    """Pillow is there and recent enough; an old one is said."""
    try:
        import PIL.Image  # noqa: F401
    except ImportError:
        return False
    if _pillow_version() < MIN_PILLOW:
        say("old_pillow", need="%d.%d" % MIN_PILLOW)
        return False
    return True


def _turned(data: bytes) -> bool:
    """True when the EXIF orientation of a JPEG swaps width and height (a phone held upright)."""
    i = data[:65536].find(b"Exif\x00\x00")
    if data[:2] != b"\xff\xd8" or i < 0:
        return False
    tiff = data[i + 6 : i + 6 + 65536]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    try:
        start = struct.unpack(order + "I", tiff[4:8])[0]
        for k in range(struct.unpack(order + "H", tiff[start : start + 2])[0]):
            entry = tiff[start + 2 + 12 * k : start + 14 + 12 * k]
            if struct.unpack(order + "H", entry[:2])[0] == 0x0112:
                return struct.unpack(order + "H", entry[8:10])[0] >= 5
    except (struct.error, TypeError):
        pass
    return False


def shown_size(data: bytes) -> tuple[int, int]:
    """(width, height) as the browser shows the image, (0, 0) when unknown."""
    _, w, h = image_info(data)
    return (h, w) if _turned(data) else (w, h)


def _on_white(im: Any) -> Any:
    """RGB copy; a transparent drawing is laid on white, as in the page."""
    from PIL import Image

    if im.mode in ("RGB", "L"):
        return im.convert("RGB")
    im = im.convert("RGBA")
    ground = Image.new("RGB", im.size, "white")
    ground.paste(im, mask=im.getchannel("A"))
    return ground


def thumbnail(data: bytes, target: Path, root: Path, side: int = 520) -> bool:
    """A light copy for the wall of images: sixty originals at once make the page heavy.
    False when Pillow cannot read the image (a damaged file, a format of no web image)."""
    if Path(target).exists():
        return True
    try:
        pil()
        from PIL import ImageOps

        with _decoding(Path(target).name), pil_open(io.BytesIO(data)) as im:
            im.draft("RGB", (side * 2, side * 2))
            im = _on_white(ImageOps.exif_transpose(im))
            im.thumbnail((side, side))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=84)
        write_file(target, out.getvalue(), root)
    except (ImportError, OSError, ImageRefused):  # the page shows the original instead
        return False
    return True


def tint(im: Any, colour: str) -> Any:
    """Black and white ("bw"), or three tones of a colour: the same calculation as tones() in
    board.js, so that the image saved is the one that was seen."""
    from PIL import Image

    grey = im.convert("RGB").convert("L")
    if colour == "bw":
        return grey.convert("RGB")
    bands = []
    for i in (1, 3, 5):
        v = int(colour[i : i + 2], 16) / 255
        a, b, c = v * 0.15, v, v + (1 - v) * 0.88
        bands.append(
            grey.point(
                [round(255 * (a + (b - a) * x / 127.5 if x <= 127.5 else b + (c - b) * (x - 127.5) / 127.5)) for x in range(256)]
            )
        )
    return Image.merge("RGB", bands)


def save_copy(
    source: Path,
    target: Path,
    root: Path,
    crop: list[float] | None = None,
    colour: str | None = None,
    source_root: Path | None = None,
) -> None:
    """Copy the candidate, its bytes only; it is rewritten only when a crop (left, top, width,
    height in %) or a colour ("bw" or #rrggbb) was chosen. Raises OSError for a file that cannot
    be read or written, ImageRefused for a file that is not a web image or is damaged, ImportError
    when a crop or a colour needs Pillow. Neither file may leave root through a link; source_root is
    the limit of the candidate when it is kept elsewhere."""
    source, target = Path(source), Path(target)
    data = read_file(source, source_root or root)
    if image_info(data)[0] not in RASTER:
        raise ImageRefused(source.name)
    if not crop and not colour:
        write_file(target, data, root)
        return
    from PIL import ImageOps

    out = io.BytesIO()
    with _decoding(source.name), pil_open(io.BytesIO(data)) as im:
        profile = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = _on_white(im)
        if crop:
            (left, top, w, h), (W, H) = crop, im.size
            x0, y0 = round(left / 100 * W), round(top / 100 * H)
            im = im.crop(
                (x0, y0, min(W, max(x0 + 1, round((left + w) / 100 * W))), min(H, max(y0 + 1, round((top + h) / 100 * H))))
            )
        if colour:
            im, profile = tint(im, colour), None
        extra = {"icc_profile": profile} if profile else {}
        if target.suffix.lower() in (".jpg", ".jpeg"):
            im.convert("RGB").save(out, "JPEG", quality=93, subsampling=0, **extra)
        else:
            im.save(out, format=im.format or target.suffix.lstrip(".").upper().replace("JPG", "JPEG"), **extra)
    write_file(target, out.getvalue(), root)
