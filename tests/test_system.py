import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from idotcontrol.system import Settings, date_pattern, format_date, from_strftime, weekday

DAY = date(2026, 3, 5)


class DateTests(unittest.TestCase):
    def test_formats(self):
        for pattern, expected in {
            "dd/MM/y": "05/03\n2026",
            "dd.MM.yy": "05.03.\n2026",
            "M/d/yy": "3/5\n2026",
            "y-MM-dd": "2026\n03-05",
            "yy年M月d日": "2026\n3/5",
            "nonsense": "2026\n03-05",
        }.items():
            with self.subTest(pattern):
                self.assertEqual(format_date(DAY, pattern), expected)

    def test_linux_formats(self):
        for pattern, expected in {
            "%d/%m/%Y": "05/03\n2026",
            "%d.%m.%Y": "05.03.\n2026",
            "%m/%d/%Y": "03/05\n2026",
            "%F": "2026\n03-05",
            "%e.%-m.%Y": "05.03.\n2026",
        }.items():
            with self.subTest(pattern):
                self.assertEqual(format_date(DAY, from_strftime(pattern)), expected)

    def test_this_system_has_a_usable_format(self):
        self.assertIn("2026", format_date(DAY, date_pattern()))


class WeekdayTests(unittest.TestCase):
    def test_names_are_reduced_to_letters_the_pixel_fonts_have(self):
        for name, expected in {"Do.": "DO", "jeu.": "JEU", "mié": "MIE", "木": "THU", "": "THU"}.items():
            with self.subTest(name), mock.patch("idotcontrol.system._weekday_name", return_value=name):
                self.assertEqual(weekday(DAY), expected)

    def test_this_system(self):
        self.assertRegex(weekday(DAY), "^[A-Z]{1,3}$")


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "new" / "settings.json"

    def test_values_survive_and_can_be_removed(self):
        settings = Settings(self.path)
        settings.set("a", 1)
        settings.set("b", 2)
        settings.set("b", None)
        settings.set("never set", None)
        self.assertEqual(Settings(self.path).values, {"a": 1})

    def test_damaged_file_is_ignored(self):
        self.path.parent.mkdir()
        for content in ("{", "[]"):
            self.path.write_text(content)
            self.assertEqual(Settings(self.path).values, {})
        Settings(self.path).set("a", 1)
        self.assertEqual(json.loads(self.path.read_text()), {"a": 1})


if __name__ == "__main__":
    unittest.main()
