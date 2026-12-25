import struct
import tempfile
import threading
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from idotcontrol import monitor, pixelfont, smc
from idotcontrol.monitor import LABELS, PER_PAGE, Monitor, Reading, Slideshow

SIZE = (32, 32)


class NoSmc:
    def read(self, key):
        return None

    def temperature(self, *keys):
        return None


class FakeSmc(NoSmc):
    def read(self, key):
        return {"F0Ac": 3100.0, "F0Mx": 6200.0}.get(key)

    def temperature(self, *keys):
        return 52.4 if "Th1H" in keys else 87.0


Times = namedtuple("Times", "user system idle")


class SmcTests(unittest.TestCase):
    def test_number_formats(self):
        self.assertEqual(smc.decode(b"sp78", bytes((71, 64))), 71.25)
        self.assertEqual(smc.decode(b"sp78", bytes((0x80, 0))), -128)
        self.assertEqual(smc.decode(b"fpe2", (2775 * 4).to_bytes(2, "big")), 2775)
        self.assertEqual(smc.decode(b"flt ", struct.pack("<f", 41.5)), 41.5)
        self.assertIsNone(smc.decode(b"ui8 ", b"\x01"))

    def test_missing_and_impossible_sensors_are_skipped(self):
        chip = smc.Smc.__new__(smc.Smc)
        chip.read = {"A": None, "B": -128.0, "C": 55.0}.get
        self.assertEqual(chip.temperature("A", "B", "C"), 55)
        self.assertIsNone(chip.temperature("A", "B"))


class MonitorTests(unittest.TestCase):
    def test_real_measurement_gives_every_value_or_none(self):
        values = Monitor(NoSmc()).read()
        self.assertEqual(set(values), set(LABELS))
        for name in ("cpu", "memory", "disk"):
            self.assertRegex(values[name].text, r"^\d{1,3}%$")

    def test_processor_load_is_right_in_every_thread(self):
        # The server measures in changing threads.
        times = [Times(0.0, 0.0, 0.0)]
        now = [100.0]
        results = []

        def measure():
            results.append(source.read()["cpu"].text)

        def wait(seconds):
            now[0] += seconds
            times[0] = Times(times[0].user + 0.25, 0.0, times[0].idle + 0.75)

        with (
            mock.patch.object(monitor.psutil, "cpu_times", lambda percpu=False: times[0]),
            mock.patch.object(monitor.time, "monotonic", lambda: now[0]),
            mock.patch.object(monitor.time, "sleep", wait),
        ):
            source = Monitor(NoSmc())
            for _ in range(3):
                thread = threading.Thread(target=measure)
                thread.start()
                thread.join()
                wait(2)
        self.assertEqual(results, ["25%"] * 3)

    def test_history_is_even_and_starts_again_after_a_break(self):
        now = [100.0]

        def wait(seconds):
            now[0] += seconds

        with (
            mock.patch.object(monitor.time, "monotonic", lambda: now[0]),
            mock.patch.object(monitor.time, "sleep", wait),
        ):
            source = Monitor(NoSmc())
            for _ in range(9):  # Asked twice as often as values are recorded.
                source.read()
                wait(1.0)
            self.assertEqual(len(source.history("memory")), 5)
            wait(60)
            source.read()
            self.assertEqual(len(source.history("memory")), 1)

    def test_sensors_of_a_mac(self):
        with (
            mock.patch.object(monitor.psutil, "sensors_temperatures", dict, create=True),
            mock.patch.object(monitor.psutil, "sensors_fans", dict, create=True),
        ):
            values = Monitor(FakeSmc()).read()
        self.assertEqual(
            [values[name].text for name in ("temperature", "sink", "fan")], ["87°", "52°", "3100"]
        )
        self.assertEqual(values["fan"].share, 0.5)

    def test_sensors_of_linux(self):
        heat = {
            "nvme": [SimpleNamespace(current=30.0)],
            "coretemp": [SimpleNamespace(current=c) for c in (61.0, 64.0)],
        }
        fans = {"thinkpad": [SimpleNamespace(current=2400)]}
        with (
            mock.patch.object(monitor.psutil, "sensors_temperatures", lambda: heat, create=True),
            mock.patch.object(monitor.psutil, "sensors_fans", lambda: fans, create=True),
        ):
            values = Monitor(NoSmc()).read()
        self.assertEqual((values["temperature"].text, values["fan"].text), ("64°", "2400"))
        self.assertIsNone(values["sink"])

    def test_traffic_of_virtual_adapters_is_not_counted(self):
        def traffic(folder, **adapters):
            counters = {
                name: SimpleNamespace(bytes_recv=down, bytes_sent=up) for name, (down, up) in adapters.items()
            }
            with (
                mock.patch.object(monitor, "LINUX_NETWORK", folder),
                mock.patch.object(monitor.psutil, "net_io_counters", lambda pernic: counters),
            ):
                return monitor._traffic()

        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for adapter in ("enp3s0", "wlan0"):
                (folder / adapter / "device").mkdir(parents=True)
            for adapter in ("lo", "docker0", "veth1"):
                (folder / adapter).mkdir()
            virtual = {"lo": (500, 500), "docker0": (70, 80), "veth1": (80, 70)}
            with self.subTest("Linux"):
                self.assertEqual(traffic(folder, enp3s0=(1, 2), wlan0=(10, 20), **virtual), (11, 22))
            with self.subTest("inside a container"):
                self.assertEqual(traffic(folder, **virtual), (150, 150))
            with self.subTest("macOS"):
                adapters = {
                    "lo0": (500, 500),
                    "en0": (1, 2),
                    "en3": (10, 20),
                    "utun0": (9, 9),
                    "bridge0": (9, 9),
                }
                self.assertEqual(traffic(folder / "missing", **adapters), (11, 22))
            with self.subTest("no network"):
                self.assertIsNone(traffic(folder, lo=(500, 500)))

    def test_rates_stay_short(self):
        for value, text in (
            (0, "0K"),
            (850_000, "850K"),
            (999_600, "1.0M"),
            (1_234_567, "1.2M"),
            (9_960_000, "10M"),
        ):
            self.assertEqual(monitor._rate(value).text, text)


class PageTests(unittest.TestCase):
    def test_longest_texts_do_not_touch_their_labels(self):
        longest = {"load": "10.5", "fan": "6200", "download": "1.2M", "upload": "999K", "uptime": "999D"}
        for name, label in LABELS.items():
            text = longest.get(name, "100°" if name in ("temperature", "sink") else "100%")
            with self.subTest(name):
                self.assertLess(
                    pixelfont.layout(label, "small")[0] + pixelfont.layout(text, "small")[0], SIZE[0]
                )
                self.assertLessEqual(pixelfont.layout(text, "medium")[0], SIZE[0])

    def test_pages_take_turns_and_leave_out_missing_values(self):
        values = {name: Reading("50%", 0.5) for name in LABELS} | {"disk": None}
        now = [0.0]
        source = SimpleNamespace(read=lambda: values)
        show = Slideshow(source, ["cpu", "memory", "disk", "fan"], 2, 5, SIZE, lambda: now[0])
        expected = [
            monitor.draw_page(names, values, SIZE, PER_PAGE[2]).tobytes()
            for names in (["cpu", "memory"], ["fan"])
        ]
        for seconds, page in ((0, 0), (4.9, 0), (5.1, 1), (10.1, 0)):
            now[0] = seconds
            image, pause = show.picture()
            with self.subTest(seconds):
                self.assertEqual(image.tobytes(), expected[page])
                self.assertLessEqual(pause, monitor.REFRESH_SECONDS)

    def test_values_keep_the_chosen_order(self):
        values = {name: Reading("5%", 0.5) for name in LABELS}
        show = Slideshow(SimpleNamespace(read=lambda: values), ["fan", "cpu"], 2, 5, SIZE)
        self.assertEqual(
            show.picture()[0].tobytes(),
            monitor.draw_page(["fan", "cpu"], values, SIZE, PER_PAGE[2]).tobytes(),
        )

    def test_chart_has_one_column_per_reading_with_the_newest_on_the_right(self):
        history = [Reading("50%", 0.5, monitor.GOOD), Reading("100%", 1.0, monitor.CRITICAL)]
        image = monitor.draw_chart("cpu", history, SIZE)
        column = lambda x: [image.getpixel((x, y)) for y in range(8, 32)]  # noqa: E731
        self.assertEqual(column(31), [monitor.STANDARD[monitor.CRITICAL]] * 24)
        self.assertEqual(column(30), [(0, 0, 0)] * 12 + [monitor.STANDARD[monitor.GOOD]] * 12)
        self.assertEqual(set(column(29)), {(0, 0, 0)})

    def test_chart_of_values_without_maximum_follows_the_largest(self):
        image = monitor.draw_chart("download", [monitor._rate(1000), monitor._rate(4000)], SIZE)
        lit = [sum(image.getpixel((x, y)) != (0, 0, 0) for y in range(8, 32)) for x in (30, 31)]
        self.assertEqual(lit, [6, 24])

    def test_single_value_stays_without_changing(self):
        history = [Reading("50%", 0.5)]
        source = SimpleNamespace(read=lambda: {"cpu": history[-1]}, history=lambda name: history)
        now = [0.0]
        show = Slideshow(source, ["cpu"], 1, 5, SIZE, lambda: now[0])
        first = show.picture()[0].tobytes()
        now[0] = 100
        self.assertEqual(show.picture()[0].tobytes(), first)
        self.assertEqual(first, monitor.draw_chart("cpu", history, SIZE).tobytes())

    def test_chosen_colours_are_used_on_pages_and_charts(self):
        chosen = {name: (number, 1, 2) for number, name in enumerate(monitor.STANDARD, start=50)}
        rows = {
            "cpu": monitor.GOOD,
            "memory": monitor.WARNING,
            "disk": monitor.CRITICAL,
            "uptime": monitor.PLAIN,
        }
        values = {
            name: Reading("5%", 0.5 if name != "uptime" else None, level) for name, level in rows.items()
        }
        page = monitor.draw_page(list(rows), values, SIZE, "small", chosen)
        used = {colour for _, colour in page.getcolors()}
        self.assertEqual(used - {(0, 0, 0), monitor.TRACK}, set(chosen.values()))
        chart = monitor.draw_chart("cpu", [values["cpu"]], SIZE, chosen)
        self.assertEqual(
            {colour for _, colour in chart.getcolors()},
            {(0, 0, 0), chosen[monitor.LABEL], chosen[monitor.GOOD]},
        )

    def test_failing_sensor_is_not_shown_as_zero(self):
        failed = monitor.draw_page(["cpu"], {"cpu": None}, SIZE, "small")
        zero = monitor.draw_page(["cpu"], {"cpu": Reading("0%", 0)}, SIZE, "small")
        dashes = monitor.draw_page(["cpu"], {"cpu": Reading("--")}, SIZE, "small")
        self.assertNotEqual(failed.tobytes(), zero.tobytes())
        self.assertEqual(failed.tobytes(), dashes.tobytes())
