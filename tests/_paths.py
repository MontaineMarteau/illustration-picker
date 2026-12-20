# -*- coding: utf-8 -*-
"""Puts the skill's scripts on the import path of the tests."""
import sys
from pathlib import Path

# The tests never read the settings, nor the keys, of the person who runs them.
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
_SETTINGS = Path(tempfile.mkdtemp(prefix="illustration-picker-tests-")) / "settings.json"
_SETTINGS.write_text(json.dumps({}), encoding="utf-8")
os.environ["ILLUSTRATION_PICKER_SETTINGS"] = str(_SETTINGS)
for _key in ("UNSPLASH_ACCESS_KEY", "PIXABAY_API_KEY"):
    if not os.environ.get("NETWORK"):
        os.environ.pop(_key, None)

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "illustration-picker" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
