"""files.py: a project is read and written inside its folder only, never through a link."""

import os

import _paths  # noqa: F401  (puts the scripts on the import path)
from files import FileRefused, inside, read_file, relative_to, write_file
from helpers import Case, link


class Inside(Case):
    def test_a_name_never_leaves_its_folder(self):
        for name in ("../x.png", "..\\x.png", "/etc/x.png", "C:/Users/x.png", "//server/share/x.png", "\\\\server\\share\\x.png"):
            self.assertIsNone(inside(self.root, name, flat=True), name)
        self.assertIsNone(inside(self.root, "a/b.png", flat=True), "flat: no sub-folder")
        self.assertEqual(inside(self.root, "slide-1.png", flat=True), self.root / "slide-1.png")

    def test_a_name_that_only_starts_with_two_dots_stays(self):
        self.assertEqual(inside(self.root, "..notes.png", flat=True), self.root / "..notes.png")

    def test_relative_to(self):
        self.assertEqual(relative_to(self.root / "a" / "b.txt", self.root), "a/b.txt")
        self.assertIsNone(relative_to(self.root.parent / "c.txt", self.root))


class Links(Case):
    def setUp(self):
        super().setUp()
        self.outside = self.root / "outside"
        self.outside.mkdir()

    def test_nothing_is_read_through_a_linked_folder(self):
        (self.outside / "summary.txt").write_text("SECRET")
        (self.root / "talk").mkdir()
        link(self.outside, self.root / "talk" / "_candidates")
        with self.assertRaises(FileRefused) as caught:
            read_file(self.root / "talk" / "_candidates" / "summary.txt", self.root / "talk")
        self.assertEqual(caught.exception.code, "outside")

    def test_nothing_is_written_in_a_linked_folder(self):
        link(self.outside, self.root / "hooks")
        with self.assertRaises(FileRefused):
            write_file(self.root / "hooks" / "pre-commit", b"x", self.root)
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_nothing_is_written_through_a_file_link(self):
        victim = self.outside / "config"
        victim.write_text("original")
        try:
            os.symlink(victim, self.root / "slide-1.png")
        except OSError:
            self.skipTest("no right to make a file link here")
        with self.assertRaises(FileRefused):
            write_file(self.root / "slide-1.png", b"x", self.root)
        self.assertEqual(victim.read_text(), "original")


class Reading(Case):
    def test_a_large_file_is_refused(self):
        (self.root / "big.txt").write_bytes(b"x" * 100)
        with self.assertRaises(FileRefused) as caught:
            read_file(self.root / "big.txt", self.root, limit=10)
        self.assertEqual(caught.exception.code, "too_large")

    def test_a_folder_is_not_a_plain_file(self):
        (self.root / "a.png").mkdir()
        with self.assertRaises(OSError):
            read_file(self.root / "a.png", self.root)

    def test_written_in_one_step(self):
        write_file(self.root / "a" / "credits.json", "{}", self.root)
        self.assertEqual(read_file(self.root / "a" / "credits.json", self.root), b"{}")
        self.assertEqual([p.name for p in (self.root / "a").iterdir()], ["credits.json"], "no temporary file left")
