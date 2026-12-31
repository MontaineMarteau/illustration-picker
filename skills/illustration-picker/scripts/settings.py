"""Personal settings, and the names used on disk.

Everything works without a settings file. The files read, each one over the previous:
~/.illustration-picker.json, then the file named by ILLUSTRATION_PICKER_SETTINGS. A program
that uses the scripts as a library calls configure() with its own files and values instead.

    {
      "keys": {"unsplash": "...", "pixabay": "..."},  your own free keys, see the README
      "lang": "fr",                         language of the board and the messages
      "colours": {"brand": "#007F9E"},      tints offered on the board; replace the default ones
      "show_usage": false,                  hide what each licence allows
      "cache": "D:/cache/illustrations",    thumbnails and exported slides (default: the user cache)
      "candidates": "D:/cache/candidates",  candidates and boards, out of a synchronised project
                                            (default: in the project, see candidates_dir)
      "root": "D:/work",                    folders are written relative to it in the summary
      "trust_proxy": true,                  names your computer cannot resolve go to the proxy (README)
      "cover_slots": "(cover|title)",       slots whose image fills the right half
      "generic_folders": "work|drafts",     more folder names that do not name a board
      "text": {"later": "I will decide in the deck"},  words of the board, see messages.BOARD_TEXT
      "options": {"--dest": "--assets"},    option names shown in the messages, for a wrapper
      "format": {...}                       other file and key names, see Format
    }

Dictionaries add up from one file to the next, key by key; "colours" is a palette, replaced
as a whole.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from files import read_file, slug, write_file

HOME_FILE = Path.home() / ".illustration-picker.json"
ENV_FILE = "ILLUSTRATION_PICKER_SETTINGS"

DEFAULTS: dict[str, Any] = {
    "keys": {},
    "lang": "",
    "colours": {"blue": "#1F6FB2", "green": "#2E9E6B", "orange": "#E07B2A", "red": "#C8403A"},
    "show_usage": True,
    "cache": "",
    "candidates": "",
    "root": "",
    "trust_proxy": False,
    "cover_slots": r"(cover|title|couverture|garde)",
    "generic_folders": "",
    "text": {},
    "options": {},
    "format": {},
}
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


class SettingsError(ValueError):
    """Settings that cannot be used: why, and where when it is known (a file, or "values" for
    those given to configure())."""

    def __init__(self, why: str, where: Path | str | None = None) -> None:
        super().__init__("%s: %s" % (where, why) if where else why)
        self.why, self.where = why, where


def _merge(base: dict, more: dict) -> dict:
    out = dict(base)
    for k, v in more.items():
        out[k] = _merge(out[k], v) if k != "colours" and isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise SettingsError(str(e), path) from e
    if not isinstance(data, dict):
        raise SettingsError("not a JSON object", path)
    return data


def _check(s: dict, path: Path | str) -> dict:
    for name, kind in (
        ("keys", dict),
        ("colours", dict),
        ("text", dict),
        ("options", dict),
        ("format", dict),
        ("lang", str),
        ("cache", str),
        ("candidates", str),
        ("root", str),
        ("cover_slots", str),
        ("generic_folders", str),
        ("show_usage", bool),
        ("trust_proxy", bool),
    ):
        if not isinstance(s[name], kind):
            raise SettingsError("%s must be a %s" % (name, kind.__name__), path)
    for name in ("keys", "text", "options"):
        bad = [k for k, v in s[name].items() if not isinstance(v, str)]
        if bad:
            raise SettingsError("%s: the values must be text: %s" % (name, ", ".join(map(str, bad))), path)
    if s["lang"] not in ("", "fr", "en"):
        raise SettingsError("lang must be fr or en", path)
    bad = [n for n, c in s["colours"].items() if not (isinstance(c, str) and COLOUR.fullmatch(c))]
    if bad:
        raise SettingsError("colours must be #rrggbb: %s" % ", ".join(bad), path)
    for name in ("cover_slots", "generic_folders"):
        try:
            re.compile(s[name])
        except re.error as e:
            raise SettingsError("%s: %s" % (name, e), path) from e
    return s


def default_files() -> list[Path]:
    named = os.environ.get(ENV_FILE, "")
    return ([HOME_FILE] if HOME_FILE.is_file() else []) + ([Path(named)] if named else [])


def load(files: list[Path | str] | None = None, **values: Any) -> dict[str, Any]:
    """The settings: the defaults, each file over the previous, then values."""
    files = default_files() if files is None else [Path(f) for f in files]
    s = dict(DEFAULTS)
    for f in files:  # checked file by file: an error is said with the file that brought it
        s = _check(_merge(s, _read(f)), f)
    return _check(_merge(s, values), "values")


_current: dict[str, Any] | None = None
_format: Format | None = None


def configure(files: list[Path | str] | None = None, **values: Any) -> dict[str, Any]:
    """Set the settings of this process; files None means the default ones."""
    global _current, _format
    _current, _format = load(files, **values), None
    return _current


def reset() -> None:
    """Forget the settings of this process: they are read again on next use."""
    global _current, _format
    _current, _format = None, None


def get() -> dict[str, Any]:
    """The settings of this process, read on first use."""
    return _current if _current is not None else configure()


def peek() -> dict[str, Any]:
    """The settings when they can be read, else the defaults: what saying that they cannot
    needs (the language, the names of the options)."""
    try:
        return get()
    except SettingsError:
        return dict(DEFAULTS)


def key(source: str, variable: str) -> str:
    """An access key: the environment variable first, then "keys" in the settings."""
    return (os.environ.get(variable, "") or str(get()["keys"].get(source) or "")).strip()


# --- Names on disk --------------------------------------------------------------------


class RecordError(ValueError):
    """A record or credits.json that is not ours. code says why: not_json, not_record,
    not_credits; a file that cannot be read raises files.FileRefused or OSError instead."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class CreditsError(ValueError):
    """credits.json is unreadable, or written by another tool: it must never be replaced. code
    says why, for messages.reason()."""

    def __init__(self, cause: Exception) -> None:
        super().__init__(str(cause))
        self.code = getattr(cause, "code", None)


class Format:
    """Reads and writes records and credits under the names chosen in the settings.

    The scripts only know the English names. "format" gives, for each kind of object, the name
    found on disk: {"folder": "_candidats", "board": "planche", "anew": "planche-vierge",
    "record": {"slot": "slide"}, "candidate": {"file": "fichier"}, "frame": {...}, "place": {...},
    "credit": {...}, "values": {"kind": {"drawing": "dessin"}}}. A key without a translation is
    kept as it is, both ways.
    """

    KINDS = ("record", "candidate", "frame", "place", "credit")

    def __init__(self, spec: dict | None = None) -> None:
        spec = spec or {}
        self.folder = spec.get("folder", "_candidates")
        self.board = spec.get("board", "board") + ".html"
        self.anew = spec.get("anew", "board-anew") + ".html"
        self._out = {kind: dict(spec.get(kind, {})) for kind in self.KINDS}
        self._in = {kind: {v: k for k, v in names.items()} for kind, names in self._out.items()}
        self._values_out = {k: dict(words) for k, words in spec.get("values", {}).items()}
        self._values_in = {k: {v: w for w, v in words.items()} for k, words in self._values_out.items()}

    def _from_disk(self, kind: str, d: dict) -> dict:
        out = {self._in[kind].get(k, k): v for k, v in d.items()}
        for k, table in self._values_in.items():
            if isinstance(out.get(k), str):
                out[k] = table.get(out[k], out[k])
        return out

    def _to_disk(self, kind: str, d: dict) -> dict:
        d = dict(d)
        for k, table in self._values_out.items():
            if isinstance(d.get(k), str):
                d[k] = table.get(d[k], d[k])
        return {self._out[kind].get(k, k): v for k, v in d.items()}

    def _with_frame(self, kind: str, d: dict, reading: bool) -> dict:
        """A place, or a record: the object, and the frame it holds."""
        d = self._from_disk(kind, d) if reading else dict(d)
        if isinstance(d.get("frame"), dict):
            d["frame"] = (self._from_disk if reading else self._to_disk)("frame", d["frame"])
        return d if reading else self._to_disk(kind, d)

    def record_from_disk(self, d: dict) -> dict:
        r = self._with_frame("record", d, True)
        for k in ("candidates", "discarded"):
            if k in r:
                r[k] = [self._from_disk("candidate", c) for c in r[k] or [] if isinstance(c, dict)]
        if isinstance(r.get("places"), list):
            r["places"] = [self._with_frame("place", p, True) for p in r["places"] if isinstance(p, dict)]
        return r

    def record_to_disk(self, r: dict) -> dict:
        r = dict(r)
        for k in ("candidates", "discarded"):
            if k in r:
                r[k] = [self._to_disk("candidate", c) for c in r[k] or []]
        if isinstance(r.get("places"), list):
            r["places"] = [self._with_frame("place", p, False) for p in r["places"]]
        return self._with_frame("record", r, False)

    def read_record(self, path: Path | str, root: Path | str | None = None) -> dict:
        """A record; RecordError when it is not one, OSError when it cannot be read."""
        d = _json_of(read_file(path, root or Path(path).parent))
        if not isinstance(d, dict):
            raise RecordError("not_record")
        return self.record_from_disk(d)

    def write_record(self, path: Path | str, record: dict, root: Path | str) -> None:
        write_file(path, json.dumps(self.record_to_disk(record), ensure_ascii=False, indent=2), root)

    def records(self, dest: Path | str) -> tuple[list[tuple[Path, dict]], list[tuple[Path, Exception]]]:
        """([(file, record)], [(file, error)]): the records of the folder, and those that cannot
        be read, for the caller to say."""
        found, skipped = [], []
        folder, limit = candidates_dir(dest, self.folder)
        for f in sorted(folder.glob("*.json"), key=natural):
            try:
                d = self.read_record(f, limit)
            except (RecordError, OSError) as e:
                skipped.append((f, e))
                continue
            d.setdefault("slot", f.stem)
            found.append((f, d))
        return found, skipped

    def read_credits(self, dest: Path | str) -> dict:
        """{image: credit}; CreditsError for a file that is not ours."""
        f = Path(dest) / "credits.json"
        if not (f.exists() or f.is_symlink()):
            return {}
        try:
            d = _json_of(read_file(f, dest))
            if not isinstance(d, dict):
                raise RecordError("not_credits")
        except (OSError, RecordError) as e:
            raise CreditsError(e) from e
        return {k: self._from_disk("credit", v) if isinstance(v, dict) else v for k, v in d.items()}

    def write_credits(self, dest: Path | str, credits: dict) -> None:
        out = {k: self._to_disk("credit", v) if isinstance(v, dict) else v for k, v in credits.items()}
        write_file(Path(dest) / "credits.json", json.dumps(out, ensure_ascii=False, indent=2), dest)


def _json_of(data: bytes) -> object:
    try:
        return json.loads(data.decode("utf-8-sig"))
    except ValueError as e:
        raise RecordError("not_json") from e


def fmt() -> Format:
    """The names on disk of the current settings."""
    global _format
    if _format is None:
        _format = Format(get()["format"])
    return _format


# --- Folders ----------------------------------------------------------------------------


def natural(path: Path | str) -> tuple[list[int], str]:
    """The numbers first, then the name: cover, part-1, slide-1, part-2, slide-2, slide-10."""
    stem = Path(path).stem
    return [int(x) for x in re.findall(r"\d+", stem)], stem.lower()


# Storage names, which do not say what the board is about; "generic_folders" adds to them.
GENERIC = r"assets|images?|medias?|visuals|visuels|photos?|illustrations?|slides|deck"


def board_id(dest: Path | str) -> str:
    """First telling folder above the images, without a date in front: "my-talk" for
    2026-05-my-talk/illustrations. Written at the top of the summary and checked before
    anything is saved."""
    extra = get()["generic_folders"]
    generic = re.compile("(%s%s)$" % (GENERIC, "|" + extra if extra else ""), re.I)
    parts = [p for p in reversed(Path(dest).resolve().parts) if not generic.match(p)]
    name = re.sub(r"^\d{4}-\d{2}(-\d{2})?-", "", parts[0]) if parts else ""
    return slug(name).strip("-") or "illustrations"


def cache_root() -> Path:
    """Out of every project: a thumbnail shipped with a project could show another image than
    the file that would be kept."""
    if get()["cache"]:
        return Path(get()["cache"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "illustration-picker"


def cache_dir(dest: Path | str) -> Path:
    """Thumbnails and exported slides of one board."""
    dest = Path(dest).resolve()
    mark = hashlib.md5(str(dest).lower().encode("utf-8"), usedforsecurity=False).hexdigest()[:6]
    return cache_root() / ("%s-%s" % (board_id(dest), mark))


def candidates_dir(dest: Path | str, name: str = "") -> tuple[Path, Path]:
    """Where the records, the candidates and the board of dest are, and the folder that none of
    these files may leave through a link: the project by default. With the setting "candidates",
    they are kept there under the same path as in "root", or under the name of the board when
    dest is not in it; only the images kept are written in the project."""
    name = name or fmt().folder
    if not get()["candidates"]:
        return Path(dest) / name, Path(dest)
    shown = Path(shown_folder(dest))
    folder = Path(get()["candidates"]) / (cache_dir(dest).name if shown.is_absolute() else shown) / name
    return folder, folder


def shown_folder(dest: Path | str) -> str:
    """The folder as the summary gives it: relative to "root" of the settings when inside."""
    dest, root = Path(dest).resolve(), get()["root"]
    try:
        return dest.relative_to(Path(root).resolve()).as_posix() if root else dest.as_posix()
    except ValueError:
        return dest.as_posix()


def named_folder(text: str) -> Path:
    """The inverse of shown_folder()."""
    return (Path(text) if Path(text).is_absolute() else Path(get()["root"] or ".") / text).resolve()
