# -*- coding: utf-8 -*-
"""The slides of a deck as pictures, with the frame where each illustration goes: what lets
the board show a candidate in its real slide.

Optional: it needs PowerPoint on Windows, python-pptx, pywin32 and Pillow. Without them the
board shows the image alone.

The link between a slot and its slide is read in the .pptx, never guessed: python-pptx keeps
the name of an inserted file ("s-1.jpg") in the description of the picture. A slot called
"slide-3" is slide 3. A slide still waiting for its image has no frame: it is found by its
notes when the caller gives them, and the frame is then assumed.

The export works on a copy, the deck is never opened nor saved. It is kept in the cache and
redone only when the deck changes.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

from common import default_lang, say
from common import write_file
from settings import cache_dir, cache_root

WIDTH = 1600
PP_ALERTS_NONE = 1
FORCE_DISABLE_MACROS = 3  # msoAutomationSecurityForceDisable: Office enables macros by default under automation


def pictures(shapes, dx=0.0, dy=0.0, kx=1.0, ky=1.0):
    """The pictures of a slide and their place, groups included (their coordinates are relative)."""
    for f in shapes:
        if f.shape_type == 6:
            x = f._element.grpSpPr.xfrm
            if x is None or x.chExt is None or not x.chExt.cx or not x.chExt.cy:
                continue
            gx, gy = x.ext.cx / x.chExt.cx, x.ext.cy / x.chExt.cy
            yield from pictures(f.shapes, dx + kx * (x.off.x - x.chOff.x * gx),
                                dy + ky * (x.off.y - x.chOff.y * gy), kx * gx, ky * gy)
        elif f.shape_type == 13:
            yield f, dx + kx * f.left, dy + ky * f.top, kx * f.width, ky * f.height


def read_frames(deck, notes=None):
    """{ratio, frames: {file stem: frame}, slides: {slot: number}, largest: {number: frame}}.

    A frame is in fractions of the slide. notes gives the first words of the notes of each slot.
    """
    from pptx import Presentation
    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    frames, largest, texts = {}, {}, []
    for n, s in enumerate(prs.slides, 1):
        hidden = s._element.get("show") == "0"
        for pic, x, y, w, h in pictures(s.shapes):
            cropped = any(abs(v) > 0.002 for v in (pic.crop_left, pic.crop_right, pic.crop_top, pic.crop_bottom))
            geom = pic._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
            f = {"slide": n, "x": x / W, "y": y / H, "w": w / W, "h": h / H, "whole": not cropped,
                 "round": geom is not None and geom.get("prst") == "ellipse", "hidden": hidden}
            if f["w"] * f["h"] > max(0.04, (largest.get(n) or {"w": 0, "h": 0})["w"] * (largest.get(n) or {"w": 0, "h": 0})["h"]):
                largest[n] = f
            name = (pic._element.nvPicPr.cNvPr.get("descr") or "").strip().lower()
            if not re.search(r"\.(jpe?g|png|gif|webp|svg)$", name):
                continue
            # The same image on two slides: the one that is shown wins.
            stem = Path(name).stem
            if stem not in frames or (frames[stem]["hidden"] and not hidden):
                frames[stem] = f
        text = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
        texts.append(re.sub(r"\s+", " ", text))
    found = {}
    for slot, start in (notes or {}).items():
        start = re.sub(r"\s+", " ", start)[:60]
        n = next((i for i, x in enumerate(texts, 1) if start in x), None) if start else None
        if n:
            found[slot] = n
    return {"ratio": W / H, "frames": frames, "slides": found, "largest": {str(k): v for k, v in largest.items()}}


def export_with_powerpoint(deck, folder):
    """One PNG per slide. PowerPoint has a single instance, maybe the one in which the user is
    working: it is never closed unless this function started it."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        app, running = win32com.client.GetActiveObject("PowerPoint.Application"), True
    except Exception:
        app, running = win32com.client.Dispatch("PowerPoint.Application"), False
    alerts, security = app.DisplayAlerts, app.AutomationSecurity
    app.DisplayAlerts, app.AutomationSecurity = PP_ALERTS_NONE, FORCE_DISABLE_MACROS
    try:
        pres = app.Presentations.Open(str(deck), True, False, False)  # read only, without a window
        try:
            pres.Export(str(folder), "PNG", 1920, 1080)
        finally:
            pres.Close()
    finally:
        try:
            app.DisplayAlerts, app.AutomationSecurity = alerts, security
            if not running and app.Presentations.Count == 0:
                app.Quit()
        except Exception:
            pass


RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
HYPERLINK = ("http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
             "http://purl.oclc.org/ooxml/officeDocument/relationships/hyperlink")
MAX_PART = 10 * 1024 * 1024  # a part that lists relationships or types is a few kilobytes


def _elements(data):
    """[(namespace and name, attributes)] of an XML part, in order; a DTD is refused (entities)."""
    from xml.parsers import expat
    p, out = expat.ParserCreate(namespace_separator=" "), []

    def refuse(*a):
        raise ValueError("DTD in a part of the deck")
    p.StartDoctypeDeclHandler = p.EntityDeclHandler = refuse
    p.StartElementHandler = lambda name, attrs: out.append((name, attrs))
    p.Parse(data, True)
    return out


def _relationships(data):
    """The part rewritten from what it means, whatever its spelling (quotes, entities, prefixes,
    UTF-16): a target outside the deck becomes "missing", except a hyperlink."""
    from xml.sax.saxutils import quoteattr
    items = _elements(data)
    if not items or items[0][0] != RELS + " Relationships" or any(n != RELS + " Relationship" for n, _ in items[1:]):
        raise ValueError("unexpected relationships part")
    rows = []
    for _, a in items[1:]:
        a = {k: a[k] for k in ("Id", "Type", "Target", "TargetMode") if k in a}
        target, external = a.get("Target", ""), a.get("TargetMode", "").strip().lower() == "external"
        far = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:|^[\\/]{2}", target.strip())
        if (external and a.get("Type", "").strip() not in HYPERLINK) or (not external and far):
            a["Target"] = "missing"
        rows.append(" ".join("%s=%s" % (k, quoteattr(v)) for k, v in a.items()))
    body = "".join("<Relationship %s/>" % r for r in rows)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s">%s</Relationships>'
            % (RELS, body)).encode("utf-8")


def safe_copy(deck, copy):
    """Copy the deck for PowerPoint without what it would fetch from elsewhere when opening it:
    a picture, a video or an object linked to a web address, a network share (which sends the
    Windows password hash) or a file of this computer. Their target becomes a file that does not
    exist, so a linked picture shows empty; hyperlinks stay, they are only followed on a click.
    A deck with macros, whatever its name, is refused; the mark of a download is kept."""
    import shutil
    import zipfile
    with zipfile.ZipFile(deck) as z:
        items = z.infolist()
        names = [i.filename.lower() for i in items]
        if len(set(names)) != len(names) or any(n.endswith("vbaproject.bin") for n in names):
            raise RuntimeError("deck with macros or a part written twice")
        types = next((i for i in items if i.filename.lower() == "[content_types].xml"), None)
        if types is None or types.file_size > MAX_PART:
            raise RuntimeError("not a deck")
        if any("macroenabled" in v.lower() for _, a in _elements(z.read(types)) for v in a.values()):
            raise RuntimeError("deck with macros")
        with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as out:
            for item in items:
                if item.filename.lower().endswith(".rels"):
                    if item.file_size > MAX_PART:
                        raise RuntimeError("relationships part too large")
                    out.writestr(item, _relationships(z.read(item)))
                    continue
                with z.open(item) as src, out.open(item, "w", force_zip64=item.file_size > 0x7FFFFFFF) as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    if sys.platform == "win32":  # opened from a download, the copy is opened as one
        try:
            Path(str(copy) + ":Zone.Identifier").write_bytes(Path(str(deck) + ":Zone.Identifier").read_bytes())
        except OSError:
            pass


def export(deck, target, exporter=export_with_powerpoint):
    import io
    from images import pil
    Image = pil()
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="board-slides-", ignore_cleanup_errors=True) as tmp:
        copy, raw = Path(tmp) / "deck.pptx", Path(tmp) / "png"
        raw.mkdir()
        safe_copy(deck, copy)
        exporter(copy, raw)
        pngs = sorted(raw.glob("*.png"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
        if not pngs:
            raise RuntimeError("no slide exported")
        for i, p in enumerate(pngs, 1):
            with Image.open(p, formats=["PNG"]) as im:
                im = im.convert("RGB")
                im.thumbnail((WIDTH, WIDTH))
                out = io.BytesIO()
                im.save(out, "JPEG", quality=86)
                write_file(target / ("s%02d.jpg" % i), out.getvalue(), cache_root())
    return len(pngs)


def prepare(dest, deck, notes=None, redo=False, exporter=export_with_powerpoint, lang=None):
    """{ratio, frames, slides, largest, folder, deck}, or None when the slides cannot be shown."""
    lang = lang or default_lang()
    deck = Path(deck).resolve()
    if not deck.is_file() or deck.suffix.lower() != ".pptx":  # .pptm and the like carry macros
        say(lang, "slides_failed", err=deck.name)
        return None
    cache, stat = cache_dir(dest), deck.stat()
    signature = "2|%s|%d|%d" % (deck.name, stat.st_size, int(stat.st_mtime))
    record = cache / "slides.json"
    if record.exists() and not redo:
        d = json.loads(record.read_text(encoding="utf-8"))
        if d.get("signature") == signature:
            return d
    if exporter is export_with_powerpoint and sys.platform != "win32":
        say(lang, "slides_missing")
        return None
    say(lang, "slides_export", deck=deck.name)
    try:
        d = read_frames(deck, notes)
        d["count"] = export(deck, cache, exporter)
    except ImportError:
        say(lang, "slides_missing")
        return None
    except Exception as e:  # an unreadable deck or no PowerPoint does not stop the choice
        say(lang, "slides_failed", err="%s: %s" % (type(e).__name__, str(e)[:200]))
        return None
    d.update(signature=signature, deck=deck.name, folder=str(cache))
    write_file(record, json.dumps(d, ensure_ascii=False, indent=1), cache_root())
    return d


def slide_of(slot):
    """The number in "slide-3" or "diapo 3", else None."""
    m = re.fullmatch(r"(?:slide|diapo|diapositive)[-_ ]?0*(\d+)", slot, re.I)
    return int(m.group(1)) if m else None
