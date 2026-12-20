# -*- coding: utf-8 -*-
"""Image type and size read from the first bytes of the file, with the standard library.

Covers PNG, GIF, JPEG, WebP (lossy, lossless, extended) and SVG. Without a size, a
candidate cannot be judged: a 200 px image carries nothing on a full-width slide.

Thumbnails, crops and colours need Pillow; without it the board hides them.
"""
import io
import re
import struct
from pathlib import Path

from common import read_file, write_file


def image_info(data):
    """(kind, width, height); kind is None when the bytes are not an image.

    kind is one of png, gif, jpg, webp, svg and gives the file extension.
    An SVG without width, height or viewBox comes back with a size of 0 x 0.
    """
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
    if b"<svg" in head and (head.lstrip().startswith(b"<?xml") or head.lstrip().startswith(b"<svg")
                            or head.lstrip().startswith(b"<!--")):
        w, h = _svg(data)
        return "svg", w, h
    return None, 0, 0


def _jpeg(data):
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
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        # SOF0 to SOF15, except DHT (C4), JPG (C8) and DAC (CC).
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + length
    return 0, 0


def _webp(data):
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


_NUM = r"\s*=\s*[\"']\s*([0-9.]+)\s*(?:px)?\s*[\"']"


def _svg(data):
    head = data[:8192].decode("utf-8", "replace")
    tag = re.search(r"<svg\b[^>]*>", head, re.I | re.S)
    if not tag:
        return 0, 0
    tag = tag.group(0)
    w = re.search(r"\swidth" + _NUM, tag, re.I)
    h = re.search(r"\sheight" + _NUM, tag, re.I)
    if w and h:
        return int(float(w.group(1))), int(float(h.group(1)))
    box = re.search(r"viewBox\s*=\s*[\"']\s*[-0-9.]+[\s,]+[-0-9.]+[\s,]+([0-9.]+)[\s,]+([0-9.]+)",
                    tag, re.I)
    if box:
        return int(float(box.group(1))), int(float(box.group(2)))
    return 0, 0


# --- Files on disk --------------------------------------------------------------------

MAX_PIXELS = 40_000_000  # a small file can decode into gigabytes


# The formats of images on the web. Pillow reads many more (EPS through Ghostscript, WMF, PSD,
# TIFF...), and a file in a project folder can be any of them under a .jpg name.
RASTER = ("png", "jpg", "gif", "webp")
PIL_FORMATS = ["PNG", "JPEG", "GIF", "WEBP"]


MIN_PILLOW = (10, 3)  # older versions decode some images with known flaws


def _pillow_version():
    import PIL
    return tuple(int(x) for x in re.findall(r"\d+", PIL.__version__)[:2])


def pil():
    from PIL import Image
    if _pillow_version() < MIN_PILLOW:
        raise RuntimeError("Pillow %d.%d or later is needed: pip install -U pillow" % MIN_PILLOW)
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    return Image


def pil_open(source):
    """Open with Pillow, web image formats only."""
    return pil().open(source, formats=PIL_FORMATS)


def has_pillow():
    try:
        import PIL.Image  # noqa: F401
    except ImportError:
        return False
    if _pillow_version() < MIN_PILLOW:
        import sys
        print("Pillow %d.%d or later is needed for thumbnails, crops and colours: pip install -U pillow"
              % MIN_PILLOW, file=sys.stderr)
        return False
    return True


def _turned(data):
    """True when the EXIF orientation of a JPEG swaps width and height (a phone held upright)."""
    i = data[:65536].find(b"Exif\x00\x00")
    if data[:2] != b"\xff\xd8" or i < 0:
        return False
    tiff = data[i + 6:i + 6 + 65536]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    try:
        start = struct.unpack(order + "I", tiff[4:8])[0]
        for k in range(struct.unpack(order + "H", tiff[start:start + 2])[0]):
            entry = tiff[start + 2 + 12 * k:start + 14 + 12 * k]
            if struct.unpack(order + "H", entry[:2])[0] == 0x0112:
                return struct.unpack(order + "H", entry[8:10])[0] >= 5
    except (struct.error, TypeError):
        pass
    return False


def shown_size(path, data=None):
    """(width, height) as the browser shows the file, (0, 0) when unknown."""
    data = Path(path).read_bytes() if data is None else data
    _, w, h = image_info(data)
    return (h, w) if _turned(data) else (w, h)


def _on_white(im):
    """RGB copy; a transparent drawing is laid on white, as in the page."""
    from PIL import Image
    if im.mode in ("RGB", "L"):
        return im.convert("RGB")
    im = im.convert("RGBA")
    ground = Image.new("RGB", im.size, "white")
    ground.paste(im, mask=im.getchannel("A"))
    return ground


def thumbnail(path, target, root, side=520):
    """A light copy for the wall of images: sixty originals at once make the page heavy.
    Returns False when the file cannot be read (an SVG, a damaged file)."""
    if Path(target).exists():
        return True
    try:
        from PIL import ImageOps
        with pil_open(path) as im:
            im.draft("RGB", (side * 2, side * 2))
            im = _on_white(ImageOps.exif_transpose(im))
            im.thumbnail((side, side))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=84)
        write_file(target, out.getvalue(), root)
        return True
    except Exception:
        return False


def tint(im, colour):
    """Black and white ("bw"), or three tones of a colour: the same calculation as tones() in
    board.js, so that the image saved is the one that was seen."""
    from PIL import Image
    grey = im.convert("RGB").convert("L")
    if colour == "bw":
        return grey.convert("RGB")
    bands = []
    for i in (1, 3, 5):
        v = int(colour[i:i + 2], 16) / 255
        a, b, c = v * 0.15, v, v + (1 - v) * 0.88
        bands.append(grey.point([round(255 * (a + (b - a) * x / 127.5 if x <= 127.5
                                              else b + (c - b) * (x - 127.5) / 127.5)) for x in range(256)]))
    return Image.merge("RGB", bands)


def save_copy(source, target, root, crop=None, colour=None):
    """Copy the candidate, its bytes only; it is rewritten only when a crop (left, top, width,
    height in %) or a colour was chosen. Only an image is copied."""
    source, target = Path(source), Path(target)
    data = read_file(source, root)
    if image_info(data)[0] not in RASTER:
        raise OSError("not an image: %s" % source.name)
    if not crop and not colour:
        write_file(target, data, root)
        return
    from PIL import ImageOps
    out = io.BytesIO()
    with pil_open(io.BytesIO(data)) as im:
        profile = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = _on_white(im)
        if crop:
            (left, top, w, h), (W, H) = crop, im.size
            x0, y0 = round(left / 100 * W), round(top / 100 * H)
            im = im.crop((x0, y0, min(W, max(x0 + 1, round((left + w) / 100 * W))),
                          min(H, max(y0 + 1, round((top + h) / 100 * H)))))
        if colour:
            im, profile = tint(im, colour), None
        extra = {"icc_profile": profile} if profile else {}
        if target.suffix.lower() in (".jpg", ".jpeg"):
            im.convert("RGB").save(out, "JPEG", quality=93, subsampling=0, **extra)
        else:
            im.save(out, format=im.format or target.suffix.lstrip(".").upper().replace("JPG", "JPEG"), **extra)
    write_file(target, out.getvalue(), root)
