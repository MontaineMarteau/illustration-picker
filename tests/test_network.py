# -*- coding: utf-8 -*-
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


@unittest.skipUnless(os.environ.get("NETWORK"), "real calls only with NETWORK=1")
class Network(unittest.TestCase):

    def quiet(self):
        return mock.patch("sys.stdout", io.StringIO())

    def test_commons_answers_and_serves_its_thumbnails(self):
        with self.quiet():
            cands = fc.from_commons("lighthouse", n=2)
        self.assertTrue(cands, "Commons returns nothing: User-Agent refused (429) or API changed")
        self.assertGreater(len(fc.fetch(cands[0]["url"], binary=True, timeout=30)), fc.MIN_BYTES)

    def test_openverse_answers(self):
        with self.quiet():
            cands = fc.from_openverse("owl", n=3)
        self.assertTrue(cands, "Openverse returns nothing: daily quota used up, or API changed")

    def test_met_and_art_institute_answer(self):
        with self.quiet():
            sources = {c["source"] for c in fc.from_museums("lantern", n=2)}
        self.assertEqual(sources, {"met", "aic"})

    def test_xkcd_answers(self):
        with self.quiet():
            cands = fc.from_xkcd("correlation", n=2)
        self.assertTrue(cands)


if __name__ == "__main__":
    unittest.main(verbosity=2)
