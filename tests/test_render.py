import io
import random
import unittest

from PIL import Image, ImageCms, ImageSequence

from idotcontrol import render
from idotcontrol.render import Frame

SIZE = (32, 32)
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


def noise(size, seed, colours=1 << 24):
    source = random.Random(seed)
    palette = [source.randbytes(3) for _ in range(min(colours, 5000))]
    return Image.frombytes("RGB", size, b"".join(source.choice(palette) for _ in range(size[0] * size[1])))


def decode(data):
    with Image.open(io.BytesIO(data)) as gif:
        return [(f.convert("RGB").tobytes(), f.info["duration"]) for f in ImageSequence.Iterator(gif)]


class GifTests(unittest.TestCase):
    def test_round_trip_is_exact_with_few_colours(self):
        frames = [Frame(noise(SIZE, n, 40), 100 + 50 * n) for n in range(5)]
        self.assertEqual(
            decode(render.encode_gif(frames)), [(f.image.tobytes(), f.duration_ms) for f in frames]
        )

    def test_round_trip_survives_a_full_lzw_table(self):
        frames = [Frame(noise((64, 64), n, 100), 100) for n in range(2)]
        self.assertEqual(
            [d for d, _ in decode(render.encode_gif(frames))], [f.image.tobytes() for f in frames]
        )

    def test_every_code_width_boundary_at_the_end(self):
        for width in range(200, 330):
            image = noise((width, 1), width, 200)
            data = render.encode_gif([Frame(image, 100)])
            with self.subTest(width), Image.open(io.BytesIO(data)) as gif:
                self.assertEqual(gif.convert("RGB").tobytes(), image.tobytes())

    def test_many_colours_use_equal_full_tables_and_complete_frames(self):
        frames = [Frame(noise(SIZE, n), 100) for n in range(3)]
        data = render.encode_gif(frames)
        self.assertEqual(len(decode(data)), 3)
        self.assertEqual(data.count(b"\x2c" + bytes(4) + b"\x20\x00\x20\x00\x87"), 3)

    def test_identical_frames_are_merged_and_keep_their_time(self):
        a, b = noise(SIZE, 1, 5), noise(SIZE, 2, 5)
        data = render.encode_gif([Frame(a, 100), Frame(a, 100), Frame(b, 100)])
        self.assertEqual([duration for _, duration in decode(data)], [200, 100])


class PictureTests(unittest.TestCase):
    def test_fits(self):
        wide = Image.new("RGB", (100, 50), WHITE)
        rows = {fit: render.fit_image(wide, SIZE, fit).getpixel((16, 0)) for fit in render.FITS}
        self.assertEqual(rows, {"cover": WHITE, "contain": BLACK, "stretch": WHITE})

    def test_transparency_becomes_black(self):
        image = render.fit_image(Image.new("RGBA", (8, 8), (255, 0, 0, 0)), SIZE)
        self.assertEqual(image.getpixel((5, 5)), BLACK)

    def test_embedded_colour_profile_is_applied(self):
        profile = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
        # Exchanging the red and green primaries gives a profile whose effect cannot be overlooked.
        red, green = profile.index(b"rXYZ"), profile.index(b"gXYZ")
        profile[red : red + 4], profile[green : green + 4] = b"gXYZ", b"rXYZ"
        image = Image.new("RGB", (64, 64), (255, 0, 0))
        image.info["icc_profile"] = bytes(profile)
        red, green, _ = render.fit_image(image, SIZE).getpixel((9, 9))
        self.assertLess(red, 20)
        self.assertGreater(green, 235)

    def test_unusable_colour_profile_is_ignored(self):
        image = Image.new("RGBA", (64, 64), (200, 100, 50, 255))
        image.info["icc_profile"] = b"broken"
        self.assertEqual(render.fit_image(image, SIZE).getpixel((9, 9)), (200, 100, 50))

    def test_contrast_darkens_middle_tones_only(self):
        def corrected(grey, contrast):
            return render.Correction(contrast).apply_colour((grey,) * 3)[0]

        self.assertEqual([corrected(grey, 0) for grey in (0, 128, 255)], [0, 128, 255])
        self.assertEqual([corrected(grey, 100) for grey in (0, 255)], [0, 255])
        self.assertGreater(corrected(128, 0), corrected(128, 50))
        self.assertGreater(corrected(128, 50), corrected(128, 100))

    def test_colour_strength_and_balance(self):
        self.assertEqual(render.Correction().apply_colour((180, 120, 90)), (180, 120, 90))
        red, green, _ = render.Correction(colour=50).apply_colour((180, 120, 120))
        self.assertGreater(red - green, 60)
        self.assertEqual(render.Correction(red=100, green=50, blue=0).apply_colour(WHITE), (255, 128, 0))

    def test_unreadable_file(self):
        with self.assertRaisesRegex(ValueError, "cannot be read"):
            render.load_media(b"not an image", SIZE, "cover", False)

    def test_animation_keeps_frames_and_durations(self):
        data = render.encode_gif([Frame(noise((50, 20), n, 9), 70 + 10 * n) for n in range(4)])
        frames = render.load_media(data, SIZE, "cover", False)
        self.assertEqual([f.duration_ms for f in frames], [70, 80, 90, 100])
        self.assertEqual({f.image.size for f in frames}, {SIZE})


class TextTests(unittest.TestCase):
    def test_static_text_uses_the_whole_screen(self):
        for text in ("A", "Hello", "Go for it now"):
            image = render.text_static(text, SIZE, render.DEFAULT_FONT, WHITE, BLACK)
            left, top, right, bottom = image.getbbox()
            with self.subTest(text):
                self.assertGreaterEqual(max(right - left, bottom - top), 28)

    def test_unreadably_small_text_is_refused(self):
        with self.assertRaisesRegex(ValueError, "use scrolling text"):
            render.text_static("Merry Christmas to all", SIZE, render.DEFAULT_FONT, WHITE, BLACK)

    def test_scrolling_text_reaches_full_height_and_enters_and_leaves(self):
        frames = render.text_scroll("Hg", SIZE, render.DEFAULT_FONT, WHITE, BLACK, 32, 30)
        self.assertIsNone(frames[0].image.getbbox())
        heights = [box[3] - box[1] for f in frames if (box := f.image.getbbox())]
        self.assertGreaterEqual(max(heights), 30)
        last = frames[-1].image.getbbox()
        self.assertTrue(last is None or last[2] <= 2)

    def test_long_text_stays_within_the_frame_limit(self):
        frames = render.text_scroll("W" * 200, SIZE, render.DEFAULT_FONT, WHITE, BLACK, 32, 5)
        self.assertLessEqual(len(frames), render.MAX_FRAMES)

    def test_cells_have_device_format(self):
        self.assertEqual([len(c) for c in render.text_cells("Hi", render.DEFAULT_FONT, True)], [64, 64])
        self.assertEqual([len(c) for c in render.text_cells("Hi", render.DEFAULT_FONT, False)], [16, 16])
        self.assertTrue(all(any(c) for c in render.text_cells("Hi", render.DEFAULT_FONT, True)))

    def test_cell_bit_order_puts_the_leftmost_pixel_first(self):
        cell = render.text_cells("L", render.DEFAULT_FONT, True)[0]
        columns = [x for y in range(32) for x in range(16) if cell[y * 2 + x // 8] >> (x % 8) & 1]
        # The stem of an L is on its left, so the left half holds most of the pixels.
        self.assertGreater(sum(x < 8 for x in columns), sum(x >= 8 for x in columns))

    def test_paths_are_not_fonts(self):
        with self.assertRaisesRegex(ValueError, "not installed"):
            render.load_font("/etc/passwd", 10)


if __name__ == "__main__":
    unittest.main()
