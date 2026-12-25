import base64
import unittest
from datetime import datetime
from unittest import mock

from idotcontrol import patterns, pixelfont

SIZE = (32, 32)
NOW = datetime(2026, 12, 25, 9, 5, 29)
RED, BLUE = (255, 0, 0), (0, 0, 255)
TIME = {"type": "time", "x": 2, "y": 3, "font": "medium", "colour": "#ff0000"}
BARS = {
    "type": "bars", "x": 0, "y": 0, "width": 32, "height": 32,
    "colour": "#ff0000", "colour2": "#0000ff", "direction": "up", "count": 4,
}  # fmt: skip


def make(*elements, background=None, hour24=True):
    return patterns.parse({"background": background, "hour24": hour24, "elements": list(elements)})


def draw(pattern, now=NOW, **sound):
    return patterns.render(pattern, SIZE, now, **sound)


class FontTests(unittest.TestCase):
    def test_both_fonts_know_the_same_characters_and_a_time_fits(self):
        self.assertEqual(set(pixelfont._SMALL_GLYPHS), set(pixelfont._MEDIUM_GLYPHS))
        self.assertEqual({font: pixelfont.layout("09:05", font)[:2] for font in ("small", "medium")},
                         {"small": (17, 5), "medium": (25, 7)})  # fmt: skip
        self.assertEqual(pixelfont.layout("09", "huge")[:2], (21, 15))


class RenderTests(unittest.TestCase):
    def text(self, kind, **more):
        pattern = make(TIME | {"type": kind} | more, hour24=more.pop("hour24", True))
        return patterns._text(pattern.elements[0], pattern, NOW)

    def test_texts(self):
        with (
            mock.patch("idotcontrol.patterns.date_pattern", return_value="dd.MM.y"),
            mock.patch("idotcontrol.patterns.weekday", return_value="FR"),
        ):
            kinds = ("time", "hours", "minutes", "seconds", "date", "year", "weekday")
            self.assertEqual(
                [self.text(kind) for kind in kinds], ["09:05", "09", "05", "29", "25.12.", "2026", "FR"]
            )
        self.assertEqual(self.text("text", text="hi 5"), "HI 5")

    def test_twelve_hour_clock(self):
        pattern = make(TIME, hour24=False)
        hours = [patterns._text(pattern.elements[0], pattern, NOW.replace(hour=h)) for h in (0, 9, 12, 13)]
        self.assertEqual(hours, ["12:05", "9:05", "12:05", "1:05"])

    def test_element_is_drawn_inside_its_box_on_the_background(self):
        background = base64.b64encode(bytes(BLUE) * 1024).decode()
        image, boxes = draw(make(TIME, background=background))
        self.assertEqual(boxes, [(2, 3, 25, 7)])
        red = [(x, y) for y in range(32) for x in range(32) if image.getpixel((x, y)) == RED]
        self.assertEqual((min(red)[0], min(y for _, y in red)), (2, 3))
        self.assertEqual((max(red)[0], max(y for _, y in red)), (26, 9))
        self.assertEqual(image.getpixel((31, 31)), BLUE)

    def test_bars_follow_the_sound_in_every_direction(self):
        ends = {"up": (0, 31), "down": (0, 0), "left": (31, 0), "right": (0, 0)}
        for direction, quiet_end in ends.items():
            with self.subTest(direction):
                pattern = make(BARS | {"direction": direction})
                image, _ = draw(pattern, bands=[1, 0, 0, 0])
                self.assertEqual(image.getpixel(quiet_end), RED)
                lit = sum(any(image.getpixel((x, y))) for x in range(32) for y in range(32))
                self.assertEqual(lit, 7 * 32)
                self.assertIsNone(draw(pattern, bands=[0] * 32)[0].getbbox())

    def test_centred_bars_are_symmetric_and_a_single_bar_uses_the_level(self):
        image, _ = draw(make(BARS | {"direction": "centre", "count": 1}), level=0.5)
        self.assertEqual(image.getbbox(), (0, 8, 32, 24))
        self.assertEqual(image.getpixel((0, 8)), image.getpixel((0, 23)))

    def test_more_bars_than_room_do_not_fail(self):
        image, _ = draw(make(BARS | {"width": 5, "count": 64}), bands=[1] * 32)
        self.assertEqual(image.getbbox(), (0, 0, 5, 32))

    def test_progress(self):
        pattern = make({"type": "progress", "x": 0, "y": 30, "width": 32, "height": 1, "colour": "#ff0000"})
        self.assertEqual(draw(pattern)[0].getbbox(), (0, 30, 16, 31))
        self.assertEqual(draw(pattern, NOW.replace(second=59))[0].getbbox(), (0, 30, 32, 31))

    def test_kind(self):
        self.assertEqual((make(TIME).kind, make(TIME, BARS).kind), ("clock", "music"))

    def test_background_of_another_size_is_explained(self):
        with self.assertRaisesRegex(ValueError, "another size"):
            draw(make(TIME, background=base64.b64encode(bytes(768)).decode()))


class ParseTests(unittest.TestCase):
    def test_bad_patterns(self):
        for elements in (
            [TIME | {"type": "alarm"}],
            [TIME | {"x": 1.5}],
            [TIME | {"x": True}],
            [TIME | {"font": "/etc/passwd"}],
            [TIME | {"colour": "red"}],
            [TIME | {"type": "text", "text": "ä"}],
            [TIME | {"type": "text", "text": "A" * 41}],
            [BARS | {"count": 0}],
            [BARS | {"width": 65}],
            [BARS | {"direction": "in"}],
            ["time"],
            [TIME] * 21,
        ):
            with self.subTest(elements[0]), self.assertRaises(ValueError):
                make(*elements)
        for data in (
            None,
            [],
            {},
            {"elements": [], "hour24": 1},
            {"elements": [], "hour24": True, "background": "?"},
        ):
            with self.subTest(data), self.assertRaises(ValueError):
                patterns.parse(data)


if __name__ == "__main__":
    unittest.main()
