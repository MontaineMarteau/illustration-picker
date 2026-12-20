# -*- coding: utf-8 -*-
"""Personal settings, and the names used on disk.

Everything works without a settings file. One is read from the path in the
ILLUSTRATION_PICKER_SETTINGS variable, else from ~/.illustration-picker.json:

    {
      "keys": {"unsplash": "...", "pixabay": "..."},   your own free keys, see the README
      "lang": "fr",                          language of the board and the messages
      "colours": {"brand": "#007F9E"},       tints offered on the board
      "show_usage": false,                   hide what each licence allows
      "cache": "D:/cache/illustrations",     thumbnails and exported slides (default: the user cache)
      "root": "D:/work",                     folders are written relative to it in the summary
      "trust_proxy": true,                   names your computer cannot resolve go to the proxy (README)
      "cover_slots": "(cover|title)",        slots whose image fills the right half
      "text": {"later": "I will decide in the deck"},
      "format": {...}                        other file and key names, see Format
    }
"""
import hashlib
import json
import os
import re
from pathlib import Path

DEFAULTS = {
    "keys": {},
    "lang": "",
    "colours": {"blue": "#1F6FB2", "green": "#2E9E6B", "orange": "#E07B2A", "red": "#C8403A"},
    "show_usage": True,
    "cache": "",
    "root": "",
    "trust_proxy": False,
    "cover_slots": r"(cover|title|couverture|garde)",
    "text": {},
    "format": {},
}


def load_settings():
    """The settings of this machine; a missing file means the defaults, a broken one is an error."""
    named = os.environ.get("ILLUSTRATION_PICKER_SETTINGS", "")
    f = Path(named) if named else Path.home() / ".illustration-picker.json"
    if not named and not f.is_file():
        return dict(DEFAULTS)
    return dict(DEFAULTS, **json.loads(f.read_text(encoding="utf-8-sig")))


SETTINGS = load_settings()


def key(source, variable):
    """An access key: the environment variable first, then "keys" in the settings file."""
    return (os.environ.get(variable, "") or str(SETTINGS["keys"].get(source) or "")).strip()


class Format:
    """Reads and writes records and credits under the names chosen in the settings.

    The scripts only know the English names. "format" gives, for each kind of object, the
    name found on disk: {"folder": "_candidats", "record": {"slot": "slide"}, "candidate":
    {"file": "fichier"}, "frame": {...}, "place": {...}, "credit": {...}, "values": {"kind":
    {"drawing": "dessin"}}}. A key without a translation is kept as it is, both ways.
    """

    def __init__(self, spec=None):
        self.spec = spec or {}
        self.folder = self.spec.get("folder", "_candidates")
        self.board = self.spec.get("board", "board") + ".html"
        self.fresh = self.spec.get("fresh", "board-fresh") + ".html"

    def _rename(self, kind, d, reading):
        names = self.spec.get(kind, {})
        names = {v: k for k, v in names.items()} if reading else names
        out = {names.get(k, k): v for k, v in d.items()}
        for key, words in self.spec.get("values", {}).items():
            table = {v: k for k, v in words.items()} if reading else words
            if isinstance(out.get(names.get(key, key) if not reading else key), str):
                k = key if reading else names.get(key, key)
                out[k] = table.get(out[k], out[k])
        return out

    def _nested(self, d, reading):
        """A record and what it holds; on the way out, its own keys are translated last."""
        d = self._rename("record", d, True) if reading else dict(d)
        for key in ("candidates", "discarded"):
            if key in d:
                d[key] = [self._rename("candidate", c, reading) for c in d[key] or [] if isinstance(c, dict)]
        if d.get("frame"):
            d["frame"] = self._rename("frame", d["frame"], reading)
        if d.get("places"):
            frames = [self._rename("frame", p.get("frame" if not reading else self.spec.get("place", {}).get("frame", "frame")) or {}, reading)
                      for p in d["places"]]
            places = [self._rename("place", p, reading) for p in d["places"]]
            inner = "frame" if reading else self.spec.get("place", {}).get("frame", "frame")
            d["places"] = [dict(p, **{inner: f}) for p, f in zip(places, frames)]
        return d if reading else self._rename("record", d, False)

    def read_record(self, path, root=None):
        from common import read_file
        return self._nested(json.loads(read_file(path, root or Path(path).parent).decode("utf-8")), True)

    def write_record(self, path, record, root):
        from common import write_file
        write_file(path, json.dumps(self._nested(record, False), ensure_ascii=False, indent=2), root)

    def records(self, dest):
        """(file, record) for every readable record of the folder."""
        for f in sorted((Path(dest) / self.folder).glob("*.json"), key=natural):
            try:
                d = self.read_record(f, dest)
            except (ValueError, OSError, AttributeError):
                continue
            d.setdefault("slot", f.stem)
            yield f, d

    def read_credits(self, dest):
        """{image: credit}. A file that is not one of ours is an error: it must never be replaced."""
        from common import read_file
        f = Path(dest) / "credits.json"
        try:
            d = json.loads(read_file(f, dest).decode("utf-8")) if f.exists() or f.is_symlink() else {}
        except OSError as e:
            raise ValueError(str(e))
        if not isinstance(d, dict):
            raise ValueError("%s is not a list of credits" % f)
        return {k: self._rename("credit", v, True) if isinstance(v, dict) else v for k, v in d.items()}

    def write_credits(self, dest, credits):
        out = {k: self._rename("credit", v, False) if isinstance(v, dict) else v for k, v in credits.items()}
        from common import write_file
        write_file(Path(dest) / "credits.json", json.dumps(out, ensure_ascii=False, indent=2), dest)


FORMAT = Format(SETTINGS["format"])


def natural(path):
    """The numbers first, then the name: cover, part-1, slide-1, part-2, slide-2, slide-10."""
    stem = Path(path).stem
    return [int(x) for x in re.findall(r"\d+", stem)], stem.lower()


# Storage names, which do not say what the board is about.
GENERIC = re.compile(r"(assets|images?|medias?|visuels|visuals|photos?|illustrations?|travail|\d*-?deck(-v\d+)?)$", re.I)


def board_id(dest):
    """First telling folder above the images: "my-talk" for my-talk/illustrations.

    Written at the top of the summary and checked before anything is saved.
    """
    parts = [p for p in reversed(Path(dest).resolve().parts) if not GENERIC.match(p)]
    name = re.sub(r"^\d{4}-\d{2}(-\d{2})?-", "", parts[0]) if parts else ""
    return re.sub(r"[^A-Za-z0-9._-]", "-", name).strip("-") or "illustrations"


def cache_root():
    """Out of every project: a thumbnail shipped with a project could show another image than
    the file that would be kept."""
    if SETTINGS["cache"]:
        return Path(SETTINGS["cache"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "illustration-picker"


def cache_dir(dest):
    """Thumbnails and exported slides of one board."""
    dest = Path(dest).resolve()
    mark = hashlib.md5(str(dest).lower().encode("utf-8")).hexdigest()[:6]
    return cache_root() / ("%s-%s" % (board_id(dest), mark))


def shown_folder(dest):
    """The folder as the summary gives it: relative to the root of the settings when it is inside."""
    dest = Path(dest).resolve()
    try:
        return dest.relative_to(Path(SETTINGS["root"]).resolve()).as_posix() if SETTINGS["root"] else dest.as_posix()
    except ValueError:
        return dest.as_posix()


def named_folder(text):
    """The inverse of shown_folder()."""
    return (Path(text) if Path(text).is_absolute() else Path(SETTINGS["root"] or ".") / text).resolve()
