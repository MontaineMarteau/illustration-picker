"""Real calls to every keyless source, only with NETWORK=1.

A failure here means a third-party API changed or is down, not that the code is
wrong: two of them changed between October and December 2026.
"""

import io
import os
import unittest
from unittest import mock

import _paths  # noqa: F401
import find_candidates as fc
import net
import sources


@unittest.skipUnless(os.environ.get("NETWORK"), "real calls only with NETWORK=1")
class Network(unittest.TestCase):
    def quiet(self):
        return mock.patch("sys.stdout", io.StringIO())

    def test_commons_answers_and_serves_its_thumbnails(self):
        with self.quiet() as out:
            cands = sources.from_commons("lighthouse", n=2)
        if not cands and "too busy" in out.getvalue():  # Commons' own words, whatever our language
            self.skipTest("Commons search is overloaded right now, twice in a row")
        self.assertTrue(cands, "Commons returns nothing: User-Agent refused (429) or API changed")
        self.assertGreater(len(net.fetch(cands[0]["url"], timeout=30)), fc.MIN_BYTES)

    def test_openverse_answers(self):
        with self.quiet():
            cands = sources.from_openverse("owl", n=3)
        self.assertTrue(cands, "Openverse returns nothing: daily quota used up, or API changed")

    def test_met_and_art_institute_answer(self):
        with self.quiet():
            found = {c["source"] for c in sources.from_museums("lantern", n=2)}
        self.assertEqual(found, {"met", "aic"})

    @unittest.skipUnless(os.environ.get("PIXABAY_API_KEY"), "no PIXABAY_API_KEY")
    def test_pixabay_answers_and_flags_ai(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            cands = sources.from_pixabay("owl", drawings=True, n=6)
        self.assertEqual((len({c["page"] for c in cands}), out.getvalue()), (6, ""))

    def test_xkcd_answers(self):
        with self.quiet():
            cands = sources.from_xkcd("correlation", n=2)
        self.assertTrue(cands)


if __name__ == "__main__":
    unittest.main(verbosity=2)
