import asyncio
import base64
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from idotcontrol import protocol, render
from idotcontrol.display import Display, DisplayError
from idotcontrol.link import LinkError, SimulatedLink
from idotcontrol.monitor import Monitor, Reading
from idotcontrol.server import LAN, Controller, _is_allowed, create_app


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.link = SimulatedLink(delay=0)
        self.display = Display(self.link, settle=0)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings = Path(self.folder.name) / "sub" / "settings.json"
        app = create_app(Controller(self.display, self.settings))
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, action, status=200, **body):
        response = await self.client.post(f"/api/{action}", json=body)
        data = await response.json()
        self.assertEqual(response.status, status, data)
        return data

    async def state(self):
        return await (await self.client.get("/api/state")).json()

    async def connect(self):
        return await self.post("connect", address="simulator")

    async def test_scan_connect_and_remember(self):
        found = (await self.post("scan"))["result"]
        self.assertEqual(found[0]["name"], "IDM-SIMULATOR")
        state = (await self.connect())["state"]
        self.assertTrue(state["connected"])
        self.assertEqual(state["size"], [32, 32])
        self.assertEqual(json.loads(self.settings.read_text())["address"], "simulator")

    async def test_not_connected_is_reported(self):
        data = await self.post("brightness", 502, value=50)
        self.assertEqual(data["error"], "No display is connected")

    async def test_every_simple_action(self):
        await self.connect()
        for action, body in {
            "brightness": {"value": 50},
            "power": {"on": True},
            "rotate": {"on": True},
            "freeze": {},
            "time": {},
            "eco": {"on": True, "start": "22:00", "end": "07:00", "level": 10},
            "clock": {"style": 1, "date": True, "hour24": True, "colour": "#ffffff"},
            "countdown": {"mode": 1, "minutes": 1, "seconds": 0},
            "stopwatch": {"mode": 1},
            "scoreboard": {"left": 1, "right": 2},
            "colour": {"colour": "#ff0000"},
            "effect": {"style": 0, "colours": ["#ff0000", "#00ff00"]},
            "music": {"mode": 1, "sensitivity": 50},
            "music-level": {"scene": 1, "level": 7},
            "music-bands": {"scene": 5, "bands": [0, 1, 2, 3, 4, 5, 6, 15]},
            "delete-slots": {"slots": [0]},
            "reset": {},
            "disconnect": {},
        }.items():
            with self.subTest(action):
                await self.post(action, **body)

    async def test_drawing_mode_is_entered_once_and_left_before_other_content(self):
        await self.connect()
        await self.correct()
        self.link.written.clear()
        pixels = bytes(range(256)) * 12
        for _ in range(2):
            state = (await self.post("draw", pixels=base64.b64encode(pixels).decode()))["state"]
        self.assertEqual(base64.b64decode(state["preview"]), pixels)
        self.assertEqual(self.link.uploads[-1], (protocol.TYPE_DIY, 13, pixels))
        await self.post("stopwatch", mode=1)
        short = [data for data in self.link.written if len(data) < 20]
        self.assertEqual(short, [protocol.diy_mode(True), protocol.diy_mode(False), protocol.stopwatch(1)])

    async def test_picture_and_slot(self):
        await self.connect()
        gif = render.encode_gif(
            [render.Frame(Image.effect_noise((64, 64), n * 40 + 40).convert("RGB"), 100) for n in range(3)]
        )
        response = await self.client.post("/api/media?fit=cover&slot=4&seconds=30", data=gif)
        self.assertEqual(response.status, 200, await response.text())
        kind, slot, payload = self.link.uploads[-1]
        self.assertEqual((kind, slot, payload[:6]), (protocol.TYPE_GIF, 4, b"GIF89a"))
        self.assertGreater(len(payload), protocol.CHUNK_SIZE)

    async def correct(self, contrast=0, colour=0, **shares):
        values = {"picture-contrast": str(contrast), "picture-colour": str(colour)}
        await self.post(
            "preferences", values=values | {f"led-{name}": str(share) for name, share in shares.items()}
        )

    async def test_colour_settings_apply_to_everything_at_once_but_not_to_the_preview(self):
        await self.connect()
        grey = "#808080"
        pixels = base64.b64encode(bytes([128]) * 32 * 32 * 3).decode()
        for action, body, kind in (
            ("draw", {"pixels": pixels}, protocol.TYPE_DIY),
            ("animation", {"frames": [pixels], "duration": 100}, protocol.TYPE_IMAGE),
        ):
            with self.subTest(action):
                await self.correct()
                await self.post(action, **body)
                self.assertEqual(self.link.uploads[-1][2][:3], bytes([128] * 3))
                await self.correct(60, blue=50)
                self.assertEqual(
                    (self.link.uploads[-1][0], self.link.uploads[-1][2][:3]), (kind, bytes([69, 69, 34]))
                )
                state = await (await self.client.get("/api/state")).json()
                self.assertEqual(base64.b64decode(state["preview"])[:3], bytes([128] * 3))
                await self.correct(blue=100)
        await self.post("colour", colour=grey)
        await self.correct(60)
        self.assertEqual(self.link.written[-1], protocol.solid_colour((69, 69, 69)))
        again = Controller(Display(SimulatedLink(delay=0), settle=0), self.settings)
        self.assertEqual(again.display.correction, render.Correction(60))

    async def test_colour_settings_do_not_bring_an_old_picture_back(self):
        await self.connect()
        await self.post("test-picture")
        await self.post("stopwatch", mode=1)
        count = len(self.link.uploads)
        await self.correct(33)
        self.assertEqual(len(self.link.uploads), count)

    async def test_unusable_colour_settings_count_as_not_set(self):
        await self.correct("x", "500", red="-1")
        self.assertEqual(self.display.correction, render.Correction(60, 20))

    async def save(self, data, status=200, kind="picture", name="Cat"):
        response = await self.client.post("/api/saved", params={"kind": kind, "name": name}, data=data)
        answer = await response.json()
        self.assertEqual(response.status, status, answer)
        return answer

    @staticmethod
    def png(colour):
        file = io.BytesIO()
        Image.new("RGB", (90, 60), colour).save(file, "PNG")
        return file.getvalue()

    @staticmethod
    def drawing(**changes):
        frames = [base64.b64encode(bytes([shade]) * 32 * 32 * 3).decode() for shade in (200, 10)]
        return json.dumps({"width": 32, "height": 32, "duration": 150, "frames": frames} | changes).encode()

    async def saved(self):
        return (await (await self.client.get("/api/preferences")).json())["saved"]

    def files(self):
        return sorted(path.name for path in (self.settings.parent / "pictures").iterdir())

    async def test_saved_items_come_back_unchanged(self):
        for kind, data, shade in (
            ("picture", self.png("red"), (255, 0, 0)),
            ("drawing", self.drawing(), (200,) * 3),
        ):
            with self.subTest(kind):
                saved = (await self.save(data, kind=kind))["result"]
                response = await self.client.get(f"/api/saved/{saved}")
                self.assertEqual(await response.read(), data)
                self.assertEqual(response.content_type, "application/octet-stream")
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                thumbnail = await (await self.client.get(f"/api/saved/{saved}/thumbnail")).read()
                with Image.open(io.BytesIO(thumbnail)) as image:
                    self.assertEqual((image.format, image.getpixel((32, 32))), ("PNG", shade))
        again = Controller(self.display, self.settings)
        self.assertEqual([each["kind"] for each in again.gallery.entries], ["picture", "drawing"])
        self.assertEqual(again.gallery.read(saved), data)

    async def test_saving_under_the_same_name_replaces_and_deleting_removes_the_file(self):
        first = await self.save(self.png("red"))
        second = await self.save(self.png("blue"))
        self.assertGreater(second["state"]["revision"], first["state"]["revision"])
        await self.save(self.drawing(), kind="drawing")
        ids = [each["id"] for each in await self.saved()]
        self.assertEqual((ids[0], len(ids), self.files()), (second["result"], 2, sorted(ids)))
        await self.post("saved-delete", id=ids[0])
        self.assertEqual([each["id"] for each in await self.saved()], ids[1:])
        self.assertEqual(self.files(), ids[1:])

    async def test_only_usable_items_are_saved_and_only_listed_files_are_served(self):
        for kind, name, data in (
            ("picture", "Cat", b"<script>alert(1)</script>"),
            ("picture", " ", self.png("red")),
            ("picture", "x" * 41, self.png("red")),
            ("other", "Cat", self.png("red")),
            ("drawing", "Cat", b"[]"),
            ("drawing", "Cat", self.drawing(width=31)),
            ("drawing", "Cat", self.drawing(frames=[])),
            ("drawing", "Cat", self.drawing(duration="fast")),
        ):
            with self.subTest(kind=kind, name=name):
                await self.save(data, 400, kind, name)
        self.assertEqual(await self.saved(), [])
        await self.connect()  # Creates the settings file.
        for path in ("..%2Fsettings.json", "unknown"):
            self.assertEqual((await self.client.get(f"/api/saved/{path}")).status, 400)

    async def test_system_values_keep_running_and_continue_after_a_restart(self):
        readings = {"cpu": Reading("45%", 0.45), "fan": None}
        with mock.patch.object(Monitor, "read", lambda monitor: dict(readings)):
            listed = await (await self.client.get("/api/system")).json()
            self.assertEqual(listed["values"], {"cpu": "45%", "fan": None})
            await self.connect()
            choice = {"metrics": ["cpu", "fan"], "perPage": 4, "seconds": 2}
            state = (await self.post("system", **choice))["state"]
            self.assertEqual(state["showing"], "System values")
            first = self.link.uploads[-1]
            readings["cpu"] = Reading("99%", 0.99)
            async with asyncio.timeout(10):
                while self.link.uploads[-1] == first:
                    await asyncio.sleep(0.02)
            colours = {"system-colour-label": "#0102ff", "system-colour-good": "red"}
            await self.post("preferences", values=colours)
            async with asyncio.timeout(10):
                while bytes((1, 2, 255)) not in base64.b64decode((await self.state())["preview"]):
                    await asyncio.sleep(0.02)
            again = Controller(Display(SimulatedLink(delay=0), settle=0), self.settings)
            await again.resume()
            self.assertEqual(again.showing, "System values")
            await again.close()
            self.assertEqual(
                again.display.link.written[-1][2:4], protocol.clock(0, False, True, (0, 0, 0))[2:4]
            )
            for wrong in (
                {"metrics": []},
                {"metrics": ["fan"]},
                {"metrics": ["x"]},
                {"perPage": 3},
                {"seconds": 1},
            ):
                with self.subTest(wrong):
                    await self.post("system", 400, **(choice | wrong))
            await self.post("stopwatch", mode=1)
            self.assertNotIn("clock", json.loads(self.settings.read_text()))

    async def test_all_kinds_of_text(self):
        await self.connect()
        common = {"text": "Hi", "font": "Default", "colour": "#ffffff", "background": "#000000"}
        await self.post("text", kind="static", **common)
        await self.post("text", kind="scroll", height=32, speed=30, **common)
        await self.post("text", kind="device", large=True, effect=1, speed=80, colourMode=1, **common)
        kinds = [kind for kind, _, _ in self.link.uploads]
        self.assertEqual(kinds, [protocol.TYPE_IMAGE, protocol.TYPE_GIF, protocol.TYPE_TEXT])

    async def test_bad_input_is_explained(self):
        await self.connect()
        for action, body in (
            ("brightness", {"value": 200}),
            ("brightness", {}),
            ("power", {"on": "false"}),
            ("colour", {"colour": "red"}),
            ("draw", {"pixels": "AAAA"}),
            ("music-bands", {"scene": 1, "bands": [1]}),
            ("music-bands", {"scene": 1, "bands": [16] * 8}),
            ("music-level", {"scene": 6, "level": 1}),
            ("delete-slots", {"slots": []}),
            ("countdown", {"mode": 1, "minutes": 0, "seconds": 0}),
        ):
            with self.subTest(action, body=body):
                self.assertTrue((await self.post(action, 400, **body))["error"])

    async def test_rejection_by_the_display_is_an_error(self):
        await self.connect()
        self.link._answer = lambda data: bytes((5, 0, data[2], data[3], 0))
        data = await self.post("stopwatch", 502, mode=1)
        self.assertEqual(data["error"], "The display rejected this setting")
        with self.assertRaises(DisplayError):
            await self.display.show_frames([render.Frame(Image.new("RGB", (32, 32)), 0)])

    async def test_lost_connection_is_restored(self):
        await self.connect()
        await self.link.disconnect()
        await self.post("stopwatch", mode=1)
        self.assertTrue(self.display.connected)

    async def test_upload_is_repeated_once_when_the_connection_breaks(self):
        await self.connect()
        original, failures = self.link.write, 1

        async def flaky(data, confirm=True):
            nonlocal failures
            if len(data) > 100 and failures:
                failures -= 1
                await self.link.disconnect()
                raise LinkError("gone")
            await original(data, confirm)

        self.link.write = flaky
        pixels = base64.b64encode(bytes(3072)).decode()
        await self.post("draw", pixels=pixels)
        self.assertEqual((len(self.link.uploads), self.display.dropped), (1, 1))
        # The new connection starts outside the drawing mode, so it has to be entered again.
        self.assertEqual(self.link.written.count(protocol.diy_mode(True)), 2)
        failures = 2
        self.assertEqual((await self.post("draw", 502, pixels=pixels))["error"], "gone")

    async def test_drawing_mode_clears_on_entering_and_keeps_the_picture_on_leaving(self):
        await self.connect()
        self.link.written.clear()
        image = Image.new("RGB", (32, 32))
        await self.display.draw(image)
        await self.display.send(protocol.stopwatch(1))
        switches = [data for data in self.link.written if data[2:4] == b"\x04\x01"]
        self.assertEqual(switches, [bytes((5, 0, 4, 1, 1)), bytes((5, 0, 4, 1, 2))])

    async def test_drawing_works_on_displays_that_refuse_to_keep_the_picture(self):
        await self.connect()
        answer = self.link._answer
        refused = bytes((5, 0, 4, 1, 2))
        self.link._answer = lambda data: bytes((5, 0, 4, 1, 0)) if data == refused else answer(data)
        self.link.written.clear()
        await self.display.draw(Image.new("RGB", (32, 32)))
        await self.display.send(protocol.stopwatch(1))
        switches = [data[4] for data in self.link.written if data[2:4] == b"\x04\x01"]
        self.assertEqual(switches, [1, 2, 0])

    def test_own_name_may_be_followed_by_a_local_domain(self):
        request = mock.Mock(app={LAN: True}, remote="192.168.0.9")
        for name in ("Desk.local", "desk", "desk.example.com"):
            for host, allowed in (
                ("desk", True),
                ("desk.local", True),
                ("Desk.home.local:8032", True),
                ("desk.a.b.local", True),
                (name, True),
                ("desk.evil.com", False),
                ("desk.local.evil.com", False),
                ("evil.home.local", False),
                ("evildesk.home.local", False),
                ("home.desk.local", False),
            ):
                request.host = host
                with self.subTest(name=name, host=host), mock.patch("socket.gethostname", return_value=name):
                    self.assertEqual(_is_allowed(request), allowed)
        request.app = {LAN: False}
        request.host = "desk.home.local"
        with mock.patch("socket.gethostname", return_value="desk"):
            self.assertFalse(_is_allowed(request))

    async def test_unconfirmed_upload_is_repeated_once(self):
        await self.connect()
        answer, silent = self.link._answer, 1

        def sometimes_silent(data):
            nonlocal silent
            if len(data) > 100 and silent:
                silent -= 1
                return b""
            return answer(data)

        self.link._answer = sometimes_silent
        with mock.patch("idotcontrol.display.UPLOAD_TIMEOUT", 0.05):
            frames = [render.Frame(Image.new("RGB", (32, 32)), 0)]
            await self.display.show_frames(frames)
            self.assertEqual((len(self.link.uploads), self.display.dropped), (1, 1))
            silent = 2
            with self.assertRaisesRegex(DisplayError, "did not confirm"):
                await self.display.show_frames(frames)

    async def test_sound_data_leaves_the_drawing_mode_and_does_not_wait(self):
        await self.connect()
        await self.post("draw", pixels=base64.b64encode(bytes(3072)).decode(), label="Spectrum")
        self.assertEqual((await (await self.client.get("/api/state")).json())["showing"], "Spectrum")
        self.link.written.clear()
        start = time.monotonic()
        await self.post("music-level", scene=2, level=3)
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(self.link.written, [protocol.diy_mode(False), protocol.music_level(2, 3)])

    CLOCK = {"style": 1, "date": True, "hour24": True, "colour": "#ff0000"}

    def rhythm(self, clock, date):
        for name, seconds in (("CLOCK_SECONDS", clock), ("DATE_SECONDS", date)):
            patch = mock.patch(f"idotcontrol.server.{name}", seconds)
            patch.start()
            self.addCleanup(patch.stop)

    async def test_clock_alternates_with_our_own_date(self):
        self.rhythm(0.05, 0.05)
        await self.connect()
        self.link.written.clear()
        await self.post("clock", **self.CLOCK)
        async with asyncio.timeout(10):
            while len(self.link.uploads) < 2:
                await asyncio.sleep(0.01)
        clock = protocol.clock(1, False, True, (255, 0, 0))
        self.assertGreaterEqual(self.link.written.count(clock), 2)
        self.assertGreaterEqual(len(self.link.uploads), 2)
        kind, _, pixels = self.link.uploads[0]
        self.assertEqual(kind, protocol.TYPE_DIY)
        self.assertEqual({pixels[i : i + 3] for i in range(0, 3072, 3)}, {b"\0\0\0", b"\xff\0\0"})

    async def test_clock_without_date_is_left_alone(self):
        self.rhythm(0.02, 0.02)
        await self.connect()
        await self.post("clock", **(self.CLOCK | {"date": False}))
        await asyncio.sleep(0.15)
        self.assertEqual(self.link.uploads, [])

    async def test_other_content_ends_the_date_but_settings_do_not(self):
        self.rhythm(0.05, 0.05)
        await self.connect()
        await self.post("clock", **self.CLOCK)
        await self.post("brightness", value=50)
        await self.post("scoreboard", 400, left=1000, right=0)
        async with asyncio.timeout(10):
            while not self.link.uploads:
                await asyncio.sleep(0.01)
        await self.post("scoreboard", left=1, right=0)
        self.link.written.clear()
        await asyncio.sleep(0.2)
        self.assertEqual(self.link.written, [])
        self.assertNotIn("clock", json.loads(self.settings.read_text()))

    async def test_restart_continues_the_clock_and_never_leaves_a_date_behind(self):
        self.rhythm(0.05, 30)
        await self.connect()
        await self.post("clock", **self.CLOCK)
        async with asyncio.timeout(10):
            while not self.display._drawing:
                await asyncio.sleep(0.01)
        clock = protocol.clock(1, False, True, (255, 0, 0))
        await self.client.close()
        self.assertEqual(self.link.written[-1], clock)
        link = SimulatedLink(delay=0)
        client = TestClient(TestServer(create_app(Controller(Display(link, settle=0), self.settings))))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        async with asyncio.timeout(10):
            while clock not in link.written:
                await asyncio.sleep(0.01)

    PATTERN = {
        "background": None,
        "hour24": True,
        "elements": [{"type": "seconds", "x": 0, "y": 0, "font": "large", "colour": "#00ff00"}],
    }
    MUSIC = {
        "background": None,
        "hour24": True,
        "elements": [
            {"type": "bars", "x": 0, "y": 0, "width": 32, "height": 32, "count": 8, "direction": "up"}
            | {"colour": "#00ff00", "colour2": "#ff0000"}
        ],
    }

    async def test_pattern_clock_runs_and_continues_after_a_restart(self):
        await self.connect()
        await self.post("pattern-save", name="Mine", data=self.PATTERN)
        state = (await self.post("pattern-show", pattern="Mine"))["state"]
        self.assertEqual(state["showing"], "Pattern Mine")
        async with asyncio.timeout(5):
            while len({pixels for _, _, pixels in self.link.uploads}) < 2:
                await asyncio.sleep(0.02)
        await self.client.close()
        # A picture of a clock would stand still, so the display's own clock takes over.
        self.assertEqual(self.link.written[-1], protocol.clock(0, False, True, (0, 255, 0)))
        link = SimulatedLink(delay=0)
        client = TestClient(TestServer(create_app(Controller(Display(link, settle=0), self.settings))))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        async with asyncio.timeout(5):
            while not link.uploads:
                await asyncio.sleep(0.01)

    async def test_other_content_ends_a_pattern(self):
        await self.connect()
        await self.post("pattern-save", name="Mine", data=self.PATTERN)
        await self.post("pattern-show", pattern="Mine")
        await self.post("pattern-preview", data=self.PATTERN)
        await self.post("stopwatch", mode=1)
        self.link.written.clear()
        await asyncio.sleep(1.2)
        self.assertEqual(self.link.written, [])

    async def test_music_pattern(self):
        await self.connect()
        await self.post("pattern-save", name="Loud", data=self.MUSIC)
        await self.post("pattern-sound", pattern="Loud", level=1, bands=[1] * 32)
        self.assertEqual(self.link.uploads[-1][2][:3], b"\xff\0\0")
        await self.post("pattern-sound", 400, pattern="Loud", level=2, bands=[])
        await self.post("pattern-sound", 400, pattern="Missing", level=1, bands=[])

    async def test_patterns_are_stored_and_deleted(self):
        await self.post("pattern-save", name=" Mine ", data=self.PATTERN)
        stored = await (await self.client.get("/api/preferences")).json()
        self.assertEqual(stored["patterns"], {"Mine": self.PATTERN})
        preview = (await self.post("pattern-preview", data=self.PATTERN))["result"]
        self.assertEqual((len(preview["pixels"]), preview["boxes"]), (4096, [[0, 0, 14, 10]]))
        await self.post("pattern-delete", pattern="Mine")
        await self.post("pattern-delete", 400, pattern="Mine")
        for name, data in (
            ("", self.PATTERN),
            ("a" * 31, self.PATTERN),
            ("a", self.PATTERN | {"elements": []}),
        ):
            await self.post("pattern-save", 400, name=name, data=data)

    async def test_preferences_are_merged_and_survive(self):
        await self.post("preferences", values={"clock-style": "1", "clock-date": False, "text": "Hi"})
        state = (await self.post("preferences", values={"text": None, "tab": "Clock"}))["state"]
        self.assertEqual(state["revision"], 2)
        expected = {"clock-style": "1", "clock-date": False, "tab": "Clock"}
        self.assertEqual((await (await self.client.get("/api/preferences")).json())["values"], expected)
        self.assertEqual(json.loads(self.settings.read_text())["preferences"], expected)
        for values in ([], {"Bad key": "1"}, {"a": 1}, {"a": "x" * 1001}):
            await self.post("preferences", 400, values=values)

    async def test_other_web_sites_are_refused(self):
        for headers in ({"Origin": "https://example.com"}, {"Host": "example.com"}):
            with self.subTest(headers):
                response = await self.client.post("/api/scan", json={}, headers=headers)
                self.assertEqual(response.status, 403)

    async def lan_client(self, remote="192.168.1.20"):
        client = TestClient(
            TestServer(create_app(Controller(Display(SimulatedLink(delay=0), settle=0)), lan=True))
        )
        await client.start_server()
        self.addAsyncCleanup(client.close)
        patch = mock.patch("aiohttp.web.BaseRequest.remote", remote)
        patch.start()
        self.addCleanup(patch.stop)
        return client

    async def status(self, client, host, origin=None):
        headers = {"Host": host} | ({"Origin": origin} if origin else {})
        return (await client.post("/api/scan", json={}, headers=headers)).status

    async def test_home_network_is_refused_by_default(self):
        self.assertEqual(await self.status(self.client, "192.168.1.10:8032"), 403)

    async def test_home_network_can_be_allowed(self):
        client = await self.lan_client()
        address = "192.168.1.10:8032"
        with mock.patch("socket.gethostname", return_value="My-Mac.local"):
            for host in (address, "my-mac.local:8032", "my-mac:8032"):
                self.assertEqual(await self.status(client, host, f"http://{host}"), 200, host)
            self.assertEqual(await self.status(client, "example.com"), 403)
            self.assertEqual(await self.status(client, "8.8.8.8"), 403)
            self.assertEqual(await self.status(client, address, "https://example.com"), 403)

    async def test_internet_addresses_are_refused_in_the_home_network_mode(self):
        client = await self.lan_client(remote="8.8.8.8")
        self.assertEqual(await self.status(client, "192.168.1.10:8032"), 403)

    async def test_browser_asks_for_a_newer_interface_every_time(self):
        for path in ("/", "/static/app.js"):
            with self.subTest(path):
                response = await self.client.get(path)
                self.assertEqual(response.headers.get("Cache-Control"), "no-cache")
                again = await self.client.get(path, headers={"If-None-Match": response.headers["Etag"]})
                self.assertEqual((again.status, again.headers.get("Cache-Control")), (304, "no-cache"))

    async def test_interface_is_served(self):
        for path in (
            "/",
            "/static/app.js",
            "/static/icon.svg",
            "/static/icon.png",
            "/static/scenes.js",
            "/static/music.js",
            "/static/patterns.js",
            "/static/gallery.js",
            "/static/system.js",
            "/static/style.css",
            "/api/fonts",
            "/api/state",
        ):
            self.assertEqual((await self.client.get(path)).status, 200, path)


if __name__ == "__main__":
    unittest.main()
