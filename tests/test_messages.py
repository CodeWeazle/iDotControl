import asyncio
import base64
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

from idotcontrol import messages, protocol, render
from idotcontrol.display import Display
from idotcontrol.link import LinkError, SimulatedLink
from idotcontrol.server import Controller, create_app

SIZE = (32, 32)
COLOUR = "#ffffff"
FALLBACK = protocol.clock(0, False, True, (255, 255, 255))
compose = messages.compose


def pixels(value):
    return base64.b64encode(bytes([value]) * 32 * 32 * 3).decode()


class ComposeTests(unittest.TestCase):
    def test_short_text_fills_the_screen_for_the_wanted_time(self):
        frames, seconds = compose("  Build\n done ", 7, (255, 0, 0), SIZE)
        self.assertEqual((len(frames), seconds), (1, 7))
        same, _ = compose("Build done", 7, (255, 0, 0), SIZE)
        self.assertEqual(frames[0].image.tobytes(), same[0].image.tobytes())

    def test_long_text_scrolls_through_completely(self):
        frames, seconds = compose("The build has finished and every test is green", 2, (255, 0, 0), SIZE)
        once = sum(frame.duration_ms for frame in frames) / 1000
        self.assertGreater(once, 2)
        self.assertEqual(seconds, once)
        _, longer = compose("The build has finished and every test is green", 60, (255, 0, 0), SIZE)
        self.assertGreaterEqual(longer, 60)
        self.assertAlmostEqual(longer / once, round(longer / once))

    def test_limits(self):
        for text, seconds in ((" \n", 10), ("x" * (render.MAX_TEXT + 1), 10), ("x", 1), ("x", 61)):
            with self.subTest(text[:3], seconds=seconds), self.assertRaises(ValueError):
                compose(text, seconds, (255, 0, 0), SIZE)


class CountdownTests(unittest.TestCase):
    def test_remaining_time(self):
        countdown = messages.Countdown()
        with mock.patch.object(messages.time, "monotonic") as now:
            now.return_value = 100
            countdown.change(1, 90)
            now.return_value = 110.5
            self.assertEqual(countdown.commands(), [protocol.countdown(1, 1, 20)])
            countdown.change(2, 0)
            now.return_value = 200
            self.assertEqual(countdown.commands(), [protocol.countdown(1, 1, 20), protocol.countdown(2)])
            countdown.change(3, 0)
            now.return_value = 500
            self.assertEqual(countdown.commands(), [protocol.countdown(1, 0, 1)])
            countdown.change(0, 0)
            self.assertEqual(countdown.commands(), [protocol.countdown(0)])


class MessageTests(unittest.IsolatedAsyncioTestCase):
    seconds = 0.15

    async def asyncSetUp(self):
        self.link = SimulatedLink(delay=0)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings = Path(self.folder.name) / "settings.json"
        self.controller = Controller(Display(self.link, settle=0), self.settings)
        self.client = TestClient(TestServer(create_app(self.controller)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        # Real messages last for at least two seconds.
        patch = mock.patch.object(messages, "compose", lambda *all: (compose(*all)[0], self.seconds))
        patch.start()
        self.addCleanup(patch.stop)
        await self.post("connect", address="simulator")
        await self.post("preferences", values={"picture-contrast": "0", "picture-colour": "0"})

    async def post(self, action, status=200, **body):
        response = await self.client.post(f"/api/{action}", json=body)
        data = await response.json()
        self.assertEqual(response.status, status, data)
        return data

    async def message(self, text="Hi", status=200, **body):
        return await self.post("message", status, text=text, **body)

    async def over(self):
        async with asyncio.timeout(5):
            await self.controller.messages._task

    def picture(self, text):
        return compose(text, 5, (255, 176, 0), SIZE)[0][0].image.tobytes()

    async def test_message_is_visible_when_the_answer_arrives(self):
        data = await self.message()
        self.assertTrue(data["result"]["shown"])
        self.assertEqual(data["state"]["showing"], "Message")
        self.assertEqual(
            self.link.uploads[-1], (protocol.TYPE_IMAGE, protocol.SLOT_SHOW_NOW, self.picture("Hi"))
        )

    async def test_built_in_content_returns(self):
        text = {"text": "a", "kind": "device", "font": "Default", "colour": COLOUR, "background": "#000000"}
        text |= {"large": True, "effect": 1, "speed": 50, "colourMode": 1}
        for action, body, label in (
            ("clock", {"style": 2, "date": False, "hour24": True, "colour": COLOUR}, "Clock"),
            ("effect", {"style": 0, "colours": ["#ff0000", "#00ff00"]}, "Colour effect"),
            ("music", {"mode": 1, "sensitivity": 50}, "Music visualiser"),
            ("music-level", {"scene": 1, "level": 7}, "Music from the computer's microphone"),
            ("scoreboard", {"left": 1, "right": 2}, "Scoreboard"),
            ("colour", {"colour": "#ff0000"}, "Solid colour"),
            ("text", text, "Built-in text"),
        ):
            with self.subTest(action):
                state = (await self.post(action, **body))["state"]
                command = self.link.written[-1]
                await self.message()
                self.assertNotEqual(self.link.written[-1], command)
                await self.over()
                self.assertEqual(self.link.written[-1], command)
                self.assertEqual((self.controller.showing, state["showing"]), (label, label))
                self.assertEqual(self.controller.state()["preview"], state["preview"])

    async def test_pictures_return(self):
        for action, body in (
            ("draw", {"pixels": pixels(9)}),
            ("animation", {"frames": [pixels(9), pixels(99)], "duration": 100}),
        ):
            with self.subTest(action):
                await self.post(action, **body)
                before = self.link.uploads[-1]
                await self.message()
                self.assertNotEqual(self.link.uploads[-1], before)
                await self.over()
                self.assertEqual(self.link.uploads[-1], before)

    async def test_countdown_and_stopwatch_continue(self):
        await self.post("countdown", mode=1, minutes=2, seconds=0)
        self.controller._countdown.since -= 30  # As if it had been running for a while.
        await self.message()
        await self.over()
        self.assertIn(self.link.written[-1], (protocol.countdown(1, 1, 30), protocol.countdown(1, 1, 29)))
        for mode, again in ((1, 3), (2, 2), (3, 3), (0, 0)):
            with self.subTest(mode):
                await self.post("stopwatch", mode=mode)
                await self.message()
                await self.over()
                self.assertEqual(self.link.written[-1], protocol.stopwatch(again))

    async def test_unknown_content_is_followed_by_a_clock(self):
        await self.message()
        await self.over()
        self.assertEqual((self.link.written[-1], self.controller.showing), (FALLBACK, "Clock"))
        await self.post("reset")
        restarts = self.link.written.count(protocol.reset())
        await self.message()
        await self.over()
        self.assertEqual(self.link.written.count(protocol.reset()), restarts)
        self.assertEqual(self.link.written[-1], FALLBACK)

    async def test_system_values_continue_and_stay_stored(self):
        body = {"metrics": ["cpu"], "perPage": 1, "seconds": 60}
        await self.post("system", **body)
        await self.message()
        self.assertIsNone(self.controller._clock)
        stored = json.loads(self.settings.read_text())["clock"]
        self.assertEqual(stored, {"action": "system"} | body)
        await self.over()
        async with asyncio.timeout(5):
            while self.controller.showing != "System values":
                await asyncio.sleep(0.01)
        self.assertEqual(self.link.uploads[-1][0], protocol.TYPE_DIY)
        self.assertFalse(self.controller._clock.stop.is_set())
        self.assertEqual(json.loads(self.settings.read_text())["clock"], stored)

    async def test_clock_with_date_continues_with_the_clock(self):
        with (
            mock.patch("idotcontrol.server.CLOCK_SECONDS", 0.05),
            mock.patch("idotcontrol.server.DATE_SECONDS", 9),
        ):
            await self.post("clock", style=2, date=True, hour24=True, colour=COLOUR)
            async with asyncio.timeout(5):
                while not self.link.uploads:  # The date is shown now.
                    await asyncio.sleep(0.01)
        await self.message()
        await self.over()
        self.assertEqual(self.link.written[-1], protocol.clock(2, False, True, (255, 255, 255)))
        self.assertFalse(self.controller._clock.stop.is_set())
        self.assertIsNone(self.controller._clock.farewell)

    async def test_short_message_over_live_pictures_never_leaves_the_drawing_mode(self):
        await self.post("system", metrics=["cpu"], perPage=1, seconds=60)
        self.link.written.clear()
        await self.message()
        self.assertEqual(self.link.uploads[-1], (protocol.TYPE_DIY, 13, self.picture("Hi")))
        await self.over()
        async with asyncio.timeout(5):
            while self.controller.showing != "System values":
                await asyncio.sleep(0.01)
        # Switching would show the built-in clock for a moment.
        self.assertEqual([data for data in self.link.written if data[2:4] == b"\x04\x01"], [])

    async def test_long_message_over_live_pictures_scrolls(self):
        await self.post("draw", pixels=pixels(9))
        await self.message("The build has finished and every test is green")
        self.assertEqual(self.link.uploads[-1][0], protocol.TYPE_GIF)

    async def test_several_messages_follow_each_other(self):
        await self.post("draw", pixels=pixels(9))
        self.assertTrue((await self.message("A"))["result"]["shown"])
        self.assertFalse((await self.message("B"))["result"]["shown"])
        self.assertFalse((await self.message("C"))["result"]["shown"])
        await self.over()
        shown = [data for _, _, data in self.link.uploads[1:4]]
        self.assertEqual(shown, [self.picture(text) for text in "ABC"])
        self.assertEqual(self.link.uploads[-1][2], bytes([9]) * 3072)

    async def test_the_queue_is_limited(self):
        self.seconds = 30
        for _ in range(messages.MAX_WAITING + 1):
            await self.message()
        self.assertIn("Too many", (await self.message(status=400))["error"])

    async def test_something_else_ends_the_message_for_good(self):
        await self.post("draw", pixels=pixels(9))
        self.seconds = 30
        await self.message()
        await self.post("scoreboard", left=1, right=2)
        await self.over()
        self.assertEqual(self.link.written[-1], protocol.scoreboard(1, 2))
        self.assertEqual(self.controller.showing, "Scoreboard")

    async def test_waiting_messages_interrupt_the_new_choice(self):
        self.seconds = 30
        await self.message("A")
        self.seconds = 0.1
        await self.message("B")
        await self.post("scoreboard", left=1, right=2)
        await self.over()
        self.assertEqual(self.link.uploads[-1][2], self.picture("B"))
        self.assertEqual(self.link.written[-1], protocol.scoreboard(1, 2))

    async def test_a_mistake_does_not_end_the_message(self):
        await self.post("scoreboard", left=1, right=2)
        await self.message()
        await self.post("scoreboard", 400, left=1, right=2000)
        self.assertTrue(self.controller.messages.active)
        await self.over()
        self.assertEqual(self.link.written[-1], protocol.scoreboard(1, 2))

    async def test_music_waits_for_the_end_of_the_message(self):
        self.seconds = 0.4
        await self.post("music-level", scene=1, level=1)
        await self.message()
        sent = len(self.link.written)
        start = time.monotonic()
        for level in (2, 3, 4):
            state = (await self.post("music-level", scene=1, level=level))["state"]
            self.assertEqual(state["showing"], "Message")
        self.assertGreater(time.monotonic() - start, 0.12)  # Not a busy loop.
        self.assertEqual(len(self.link.written), sent)
        await self.over()
        self.assertEqual(self.link.written[-1], protocol.music_level(1, 4))
        await self.post("music-level", scene=1, level=5)
        self.assertEqual(self.link.written[-1], protocol.music_level(1, 5))

    async def test_flow_that_begins_during_a_message_replaces_the_clock(self):
        await self.post("system", metrics=["cpu"], perPage=1, seconds=60)
        await self.message()
        await self.post("draw", pixels=pixels(7))
        await self.over()
        self.assertEqual(self.link.uploads[-1][2], bytes([7]) * 3072)
        self.assertIsNone(self.controller._clock)
        self.assertNotIn("clock", json.loads(self.settings.read_text()))

    async def test_unusable_step_does_not_prevent_the_return(self):
        await self.post("scoreboard", left=1, right=2)
        await self.message()
        await self.post("music-level", scene=1, level=99)
        with self.assertLogs("idotcontrol.messages", "WARNING"):
            await self.over()
        self.assertEqual(self.link.written[-1], protocol.scoreboard(1, 2))

    async def test_brightness_does_not_end_the_message(self):
        await self.message()
        await self.post("brightness", value=50)
        self.assertEqual(self.controller.showing, "Message")
        self.assertTrue(self.controller.messages.active)

    async def test_failure_is_reported_and_the_clock_continues(self):
        await self.post("system", metrics=["cpu"], perPage=1, seconds=60)
        with mock.patch.object(self.controller.display, "show_frames", side_effect=LinkError("gone")):
            long = "The build has finished and every test is green"
            self.assertEqual((await self.message(long, status=502))["error"], "gone")
            await self.over()
        self.assertIsNotNone(self.controller._clock)

    async def test_without_a_display(self):
        await self.post("disconnect")
        self.assertEqual((await self.message(status=502))["error"], "No display is connected")
        self.assertFalse(self.controller.messages.active)

    async def test_chosen_colour_is_used_unless_another_is_given(self):
        def picture(*colour):
            return compose("Hi", 5, colour, SIZE)[0][0].image.tobytes()

        await self.post("preferences", values={"message-colour": "#00ff00"})
        await self.message()
        self.assertEqual(self.link.uploads[-1][2], picture(0, 255, 0))
        await self.over()
        await self.message(colour="#0000ff")
        self.assertEqual(self.link.uploads[-1][2], picture(0, 0, 255))
        await self.over()
        await self.post("preferences", values={"message-colour": "green"})
        await self.message()
        self.assertEqual(self.link.uploads[-1][2], picture(255, 176, 0))

    async def test_wrong_values(self):
        for body in ({"text": ""}, {"text": 5}, {"seconds": 1}, {"seconds": "x"}, {"colour": "red"}):
            with self.subTest(body):
                await self.message(**{"status": 400} | body)

    async def test_closing_goes_back_at_once_and_leaves_a_clock(self):
        await self.post("system", metrics=["cpu"], perPage=1, seconds=60)
        self.seconds = 30
        await self.message("A")
        await self.message("B")
        async with asyncio.timeout(5):
            await self.controller.close()
        self.assertEqual(self.link.written[-1], FALLBACK)
        self.assertNotIn(self.picture("B"), [data for _, _, data in self.link.uploads])
