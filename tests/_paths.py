"""Puts the skill's scripts on the import path, and gives the tests settings of their own: no
settings file of the person who runs them, no key (but those of the environment with
NETWORK=1), and a cache in a temporary folder removed at the end."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "illustration-picker" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

CACHE = Path(tempfile.mkdtemp(prefix="illustration-picker-tests-"))
atexit.register(shutil.rmtree, CACHE, True)
os.environ.pop("ILLUSTRATION_PICKER_SETTINGS", None)
os.environ.pop("ILLUSTRATION_PICKER_LANG", None)
if not os.environ.get("NETWORK"):
    for _key in ("UNSPLASH_ACCESS_KEY", "PIXABAY_API_KEY"):
        os.environ.pop(_key, None)

import settings  # noqa: E402

settings.HOME_FILE = CACHE / "no-home-settings.json"
settings.configure([], cache=str(CACHE))
