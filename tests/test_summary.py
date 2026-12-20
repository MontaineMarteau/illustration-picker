"""summary.py: the summary is read with the words the board writes, in both languages, and with
the words of the settings."""

import _paths  # noqa: F401  (puts the scripts on the import path)
from helpers import Case
from summary import SummaryRefused, parse, read_choice


class Lines(Case):
    def test_header_choices_and_requests(self):
        s = parse(
            "# board talk — My talk\n# folder work/talk · 20/12/2026 16:30\nslide-1 = 01-a.jpg\nLogos = 06-l6.png, 11-l11.png\n"
            "slide-2 = none\nslide-3 ? more\nAnd read slide 4 again.\n```\n"
        )
        self.assertEqual((s.board, s.folder), ("talk", "work/talk"))
        self.assertEqual(s.choices, [("slide-1", "01-a.jpg"), ("Logos", "06-l6.png"), ("Logos", "11-l11.png")])
        self.assertEqual(s.todo, ["slide-2 = none", "slide-3 ? more", "And read slide 4 again."])

    def test_two_boards_in_one_text_are_refused(self):
        with self.assertRaises(SummaryRefused):
            parse("# board a\n# planche b\n")

    def test_french_words(self):
        s = parse("# planche talk — Mon talk\n# dossier work/talk · 20/12/2026\nslide-1 = sans image\nslide-2 = plus tard\n")
        self.assertEqual((s.board, s.folder, s.choices), ("talk", "work/talk", []))

    def test_the_words_of_the_settings_in_any_case(self):
        self.configure(lang="fr", text={"r_tint": "Couleur", "r_crop": "Recadrage"}, colours={"corail": "#F36C50"})
        self.assertEqual(
            read_choice("a.jpg · Couleur corail · recadrage 0 0 50 100")[1], {"tint": "corail", "crop": [0, 0, 50, 100]}
        )
        with self.assertRaises(ValueError):
            read_choice("a.jpg · teinte corail")


class Settings(Case):
    def test_crop_tint_whole_in_both_languages(self):
        self.configure(colours={"corail": "#F36C50"})
        self.assertEqual(
            read_choice("02-a.jpg · crop 21.8 0 56.4 100 · tint #123456"),
            ("02-a.jpg", {"crop": [21.8, 0, 56.4, 100], "tint": "#123456"}),
        )
        self.assertEqual(
            read_choice("02-a.jpg · cadrage 21,8 0 56,4 100 · teinte corail"),
            ("02-a.jpg", {"crop": [21.8, 0, 56.4, 100], "tint": "corail"}),
        )
        self.assertEqual(read_choice("02-a.jpg · entière · noir et blanc")[1], {"whole": True, "tint": "bw"})

    def test_a_part_that_cannot_be_read_is_refused(self):
        for value in (
            "02-a.jpg · cadrage trois",
            "02-a.jpg · crop 0 0 0 100",
            "02-a.jpg · crop 90 0 50 100",
            "02-a.jpg · tint <b>",
            "02-a.jpg · bold",
        ):
            with self.assertRaises(ValueError, msg=value):
                read_choice(value)
