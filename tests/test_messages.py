"""messages.py: both languages say the same things, every text is used, the words of the
summary stay unambiguous, a wrapper names its own options."""

import os
import re
import urllib.error
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401  (puts the scripts on the import path)
import messages
import settings
from files import FileRefused
from helpers import Case
from net import AddressRefused

SCRIPTS = Path(messages.__file__).resolve().parent


class Texts(Case):
    def test_both_languages_have_the_same_keys(self):
        for table in (messages.BOARD_TEXT, messages.MESSAGES, messages.USAGE_LABELS):
            self.assertEqual(set(table["fr"]), set(table["en"]))

    def test_every_word_of_the_board_is_used_and_none_is_missing(self):
        board = "".join((SCRIPTS / "board" / f).read_text(encoding="utf-8") for f in ("board.html", "board.js"))
        called = set(re.findall(r"tr\('([a-z_0-9]+)'", board)) | set(re.findall(r'data-t[tp]?="([a-z_]+)"', board))
        named = set(re.findall(r"'([a-z]+_[a-z_0-9]+|[a-z]+)'", board))
        self.assertFalse(called - {"c_", "u_"} - set(messages.BOARD_TEXT["en"]), "words missing")
        unused = {k for k in messages.BOARD_TEXT["en"] if k not in called | named and not k.startswith(("u_", "c_"))}
        self.assertFalse(unused, "words never shown")

    def test_every_message_is_said(self):
        code = "".join(f.read_text(encoding="utf-8") for f in SCRIPTS.glob("*.py") if f.name != "messages.py")
        said = set(re.findall(r'"([a-z_0-9]+)"', code))  # a key is said where its name is written
        dynamic = {k for k in messages.MESSAGES["en"] if k.startswith("why_")}  # reason() builds their keys
        self.assertFalse(set(messages.MESSAGES["en"]) - said - dynamic, "messages never said")


class Language(Case):
    def test_the_variable_then_the_settings_then_the_system(self):
        messages.set_lang(None)
        with mock.patch.dict(os.environ, {"ILLUSTRATION_PICKER_LANG": "fr"}):
            self.assertEqual(messages.lang(), "fr")
        messages.set_lang(None)
        self.configure(lang="en")
        with mock.patch.dict(os.environ, {"ILLUSTRATION_PICKER_LANG": ""}):
            self.assertEqual(messages.lang(), "en")

    def test_a_wrapper_names_its_options(self):
        self.configure(options={"--redo": "--again"})
        self.assertIn("--again", messages.t("exists", slot="s", name="n"))
        self.assertNotIn("--redo", messages.t("exists", slot="s", name="n"))


class Reasons(Case):
    def test_a_reason_is_short_translated_and_never_an_address(self):
        self.assertEqual(messages.reason(FileRefused("outside", "/x")), "outside the folder or through a link")
        self.assertEqual(messages.reason(AddressRefused("local_address")), "local address")
        self.assertEqual(messages.reason(urllib.error.URLError(AddressRefused("unknown_name"))), "unknown name")
        self.assertEqual(messages.reason(urllib.error.HTTPError("https://a/?key=SECRET", 429, "", {}, None)), "HTTP 429")
        self.assertEqual(messages.reason(TimeoutError()), "timed out")
        self.assertEqual(messages.reason(ValueError("https://a/?key=SECRET")), "ValueError")
        messages.set_lang("fr")
        self.assertEqual(messages.reason(AddressRefused("local_address")), "adresse locale")


class SummaryWords(Case):
    def test_the_settings_change_the_words_of_their_language(self):
        self.configure(lang="fr", text={"r_later": "après le deck"})
        texts = messages.board_texts()
        self.assertEqual((texts["fr"]["r_later"], texts["en"]["r_later"]), ("après le deck", "later"))

    def test_an_unknown_key_or_an_ambiguous_word_is_refused(self):
        refused = ({"r_lattter": "x"}, {"r_none": "later"}, {"r_none": "a\nb"}, {"r_none": ""}, {"r_whole": "noir et blanc"})
        self.configure(lang="en")
        for text in refused:
            self.configure(text=text)
            with self.assertRaises(settings.SettingsError, msg=text):
                messages.board_texts()
