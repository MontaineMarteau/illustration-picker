# -*- coding: utf-8 -*-
"""Image type and size read from the first bytes of the file, with the standard library.

Covers PNG, GIF, JPEG, WebP (lossy, lossless, extended) and SVG. Without a size, a
candidate cannot be judged: a 200 px image carries nothing on a full-width slide.
"""
import re
import struct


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
