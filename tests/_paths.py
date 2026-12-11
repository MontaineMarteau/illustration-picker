# -*- coding: utf-8 -*-
"""Puts the skill's scripts on the import path of the tests."""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "illustration-picker" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
