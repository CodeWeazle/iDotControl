import struct
import unittest
import zlib
from datetime import datetime

from idotcontrol import protocol as p


class CommandTests(unittest.TestCase):
    def test_exact_bytes(self):
        cases = {
            "05 00 04 80 32": p.brightness(50),
            "05 00 07 01 00": p.screen_power(False),
            "05 00 06 80 01": p.rotate(True),
            "04 00 03 80": p.reset(),
            # 25 December 2026 is a Friday, day 5 when Monday is 1.
            "0b 00 01 80 1a 0c 19 05 0e 20 07": p.set_time(datetime(2026, 12, 25, 14, 32, 7)),
            "0a 00 02 80 01 16 00 07 1e 0a": p.eco(True, (22, 0), (7, 30), 10),
            "08 00 06 01 c3 01 02 03": p.clock(3, True, True, (1, 2, 3)),
            "07 00 08 80 01 05 1e": p.countdown(1, 5, 30),
            "05 00 09 80 03": p.stopwatch(3),
            "08 00 0a 80 e7 03 02 00": p.scoreboard(999, 2),
            "07 00 02 02 0a 0b 0c": p.solid_colour((10, 11, 12)),
            "08 00 03 02 04 5a 02 01 02 03 04 05 06": p.effect(4, [(1, 2, 3), (4, 5, 6)]),
            "06 00 0b 80 01 32": p.music(1, 50),
            "06 00 00 02 07 05": p.music_level(5, 7),
            # Recorded from the phone app by the dallanwagz/idotmatrix-ha project.
            "21 00 01 02 02 0a 05 04 02 02 04 02 02 02 02 04 02 02 04 05 0a"
            " 21 00 01 02 02 0a 05 04 02 02 04 02": p.music_bands(3, [10, 5, 4, 2, 2, 4, 2, 2]),
            "07 00 02 01 02 00 0b": p.delete_slots([0, 11]),
        }
        for expected, actual in cases.items():
            with self.subTest(expected):
                self.assertEqual(actual.hex(" "), expected)

    def test_bands_packet_is_as_long_as_it_announces(self):
        packet = p.music_bands(1, [0] * 8)
        self.assertEqual(len(packet), packet[0])

    def test_out_of_range_values_are_refused(self):
        for build in (
            lambda: p.brightness(4),
            lambda: p.brightness(101),
            lambda: p.clock(8, True, True, (0, 0, 0)),
            lambda: p.countdown(1, 60, 0),
            lambda: p.scoreboard(1000, 0),
            lambda: p.effect(0, [(0, 0, 0)]),
            lambda: p.music(5, 50),
            lambda: p.delete_slots([12]),
            lambda: p.eco(True, (24, 0), (7, 0), 10),
        ):
            with self.assertRaises(ValueError):
                build()


class UploadTests(unittest.TestCase):
    def test_media_header_and_continuation(self):
        payload = bytes(range(256)) * 20
        first, second = p.media_chunks(payload, p.TYPE_GIF, 3, 30)
        fields = struct.unpack("<HHBIIHB", first[:16])
        self.assertEqual(fields, (4112, 1, 0, 5120, zlib.crc32(payload), 30, 3))
        self.assertEqual(second[4], 2)
        self.assertEqual(first[16:] + second[16:], payload)

    def test_full_32x32_frame_fits_one_diy_chunk(self):
        chunks = p.diy_chunks(bytes(3072))
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0][:9].hex(" "), "09 0c 00 00 00 00 0c 00 00")

    def test_text_packet(self):
        packet = p.text_packet([bytes(64)] * 2, True, 1, 80, 1, (1, 2, 3), None)
        self.assertEqual(len(packet), 16 + 14 + 2 * 68)
        self.assertEqual(packet[2], 3)
        self.assertEqual(packet[15], 12)
        self.assertEqual(packet[16:30].hex(" "), "02 00 00 01 01 50 01 01 02 03 00 00 00 00")
        with self.assertRaises(ValueError):
            p.text_packet([bytes(64)] * 61, True, 1, 80, 1, (1, 2, 3), None)


class DeviceInfoTests(unittest.TestCase):
    def test_known_unknown_and_foreign_answers(self):
        info = p.parse_device_info(bytes.fromhex("090001800509010400"))
        self.assertEqual((info.firmware, info.size, info.protected), ("5.09", (64, 64), False))
        self.assertIsNone(p.parse_device_info(bytes.fromhex("090001800509016300")).size)
        self.assertIsNone(p.parse_device_info(bytes.fromhex("0500048001")))


if __name__ == "__main__":
    unittest.main()
