import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

from idotcontrol import __main__ as program
from idotcontrol import mcp, protocol
from idotcontrol.display import Display
from idotcontrol.link import SimulatedLink
from idotcontrol.server import Controller, create_app

KEY = "test-key"
MODERN = "2026-07-28"


class McpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.link = SimulatedLink(delay=0)
        self.controller = Controller(Display(self.link, settle=0))
        self.client = await self.start(create_app(self.controller, mcp_key=KEY))

    async def start(self, app):
        client = TestClient(TestServer(app))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client

    async def send(self, message, status=200, key=KEY, **headers):
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        if key is not None:
            headers["Authorization"] = f"Bearer {key}"
        response = await self.client.post("/mcp", json=message, headers=headers)
        self.assertEqual(response.status, status, await response.text())
        return response

    async def ask(self, method, status=200, **params):
        """A request of the versions with a handshake."""
        response = await self.send(
            {"jsonrpc": "2.0", "id": 5, "method": method, "params": params},
            status,
            MCP_Protocol_Version="2025-11-25",
        )
        data = await response.json()
        self.assertEqual((data["jsonrpc"], data["id"]), ("2.0", 5))
        return data

    async def ask_modern(self, method, status=200, headers=None, meta=None, **params):
        about = {"protocolVersion": MODERN, "clientInfo": {}, "clientCapabilities": {}} | (meta or {})
        params["_meta"] = {mcp.META + name: value for name, value in about.items() if value is not None}
        sent = {"MCP_Protocol_Version": MODERN, "Mcp_Method": method}
        if "name" in params:
            sent["Mcp_Name"] = params["name"]
        sent |= headers or {}
        message = {"jsonrpc": "2.0", "id": "a", "method": method, "params": params}
        return await (await self.send(message, status, **sent)).json()

    async def test_access_only_with_the_key(self):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        for key in (None, "", "wrong", KEY + "x", KEY[:-1]):
            with self.subTest(key):
                response = await self.send(message, 401, key)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
                self.assertNotIn(KEY, await response.text())
        await self.send(message)

    async def test_access_can_be_switched_off_and_on(self):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        for choice, status in ((False, 403), (True, 200), (None, 200)):
            with self.subTest(choice):
                await self.controller.run("preferences", {"values": {"mcp-on": choice}})
                await self.send(message, status)
                await self.send(message, 401, "wrong")

    async def test_no_access_without_a_configured_key(self):
        self.client = await self.start(create_app(Controller(Display(SimulatedLink(delay=0)))))
        response = await self.client.post("/mcp", json={}, headers={"Authorization": "Bearer None"})
        self.assertIn(response.status, (404, 405))

    async def test_other_web_sites_are_refused_even_with_the_key(self):
        await self.send({}, 403, Origin="http://example.com")

    async def test_handshake(self):
        for wanted, version in (("2025-06-18", "2025-06-18"), ("1900-01-01", "2025-11-25")):
            result = (await self.ask("initialize", protocolVersion=wanted, capabilities={}))["result"]
            self.assertEqual(result["protocolVersion"], version)
            self.assertEqual(result["serverInfo"]["name"], "idotcontrol")
            self.assertIn("tools", result["capabilities"])
        note = await self.send({"jsonrpc": "2.0", "method": "notifications/initialized"}, 202)
        self.assertEqual(await note.text(), "")
        self.assertEqual((await self.ask("ping"))["result"], {})

    async def test_tools_are_described(self):
        for ask in (self.ask, self.ask_modern):
            tools = (await ask("tools/list"))["result"]["tools"]
            self.assertEqual([tool["name"] for tool in tools], ["show_message", "get_status"])
            self.assertEqual({tool["name"] for tool in tools}, set(mcp.CALLS))
            self.assertIn("Only use this when the user has asked", tools[0]["description"])

    async def test_message_and_status(self):
        for ask in (self.ask, self.ask_modern):
            with self.subTest(ask.__name__):
                await self.controller.run("connect", {"address": "simulator"})
                arguments = {"text": "Done", "seconds": 5, "colour": "#00ff00"}
                result = (await ask("tools/call", name="show_message", arguments=arguments))["result"]
                self.assertFalse(result["isError"])
                self.assertIn("for 5 seconds", result["content"][0]["text"])
                self.assertEqual(self.link.uploads[-1][0], protocol.TYPE_IMAGE)
                status = (await ask("tools/call", name="get_status"))["result"]
                self.assertIn("IDM-SIMULATOR is connected. It shows: Message", status["content"][0]["text"])

    async def test_problems_are_told_to_the_assistant(self):
        result = (await self.ask("tools/call", name="show_message", arguments={"text": "Done"}))["result"]
        self.assertEqual((result["isError"], result["content"][0]["text"]), (True, "No display is connected"))
        result = (await self.ask("tools/call", name="show_message", arguments={}))["result"]
        self.assertTrue(result["isError"])
        status = (await self.ask("tools/call", name="get_status"))["result"]
        self.assertEqual(status["content"][0]["text"], "The display is not connected.")

    async def test_only_the_two_tools_can_be_called(self):
        for name in ("reset", "brightness", None, ["get_status"]):
            with self.subTest(name):
                answer = await self.ask("tools/call", name=name)
                self.assertEqual(answer["error"]["code"], mcp.INVALID_PARAMS)

    async def test_requests_that_describe_themselves(self):
        result = (await self.ask_modern("server/discover"))["result"]
        self.assertIn(MODERN, result["supportedVersions"])
        self.assertEqual(result["resultType"], "complete")
        for headers in ({"MCP_Protocol_Version": "2025-11-25"}, {"Mcp_Method": "ping"}):
            answer = await self.ask_modern("tools/list", 400, headers)
            self.assertEqual(answer["error"]["code"], mcp.HEADER_MISMATCH)
        answer = await self.ask_modern("tools/call", 400, {"Mcp_Name": "get_status"}, name="show_message")
        self.assertEqual(answer["error"]["code"], mcp.HEADER_MISMATCH)
        answer = await self.ask_modern("tools/list", 400, meta={"clientInfo": None})
        self.assertEqual(answer["error"]["code"], mcp.INVALID_PARAMS)
        future = {"protocolVersion": "2099-01-01"}
        answer = await self.ask_modern("tools/list", 400, {"MCP_Protocol_Version": "2099-01-01"}, future)
        self.assertEqual(answer["error"]["code"], mcp.UNSUPPORTED_VERSION)
        self.assertEqual(answer["error"]["data"]["requested"], "2099-01-01")
        self.assertEqual((await self.ask_modern("ping", 404))["error"]["code"], mcp.UNKNOWN_METHOD)

    async def test_unusable_requests(self):
        self.assertEqual((await self.ask("resources/list"))["error"]["code"], mcp.UNKNOWN_METHOD)
        for message in ([], "x", {"id": 1}, {"id": 1, "method": "ping", "params": []}):
            with self.subTest(message):
                self.assertIn("error", await (await self.send(message, 400)).json())
        response = await self.client.post("/mcp", data="{", headers={"Authorization": f"Bearer {KEY}"})
        self.assertEqual((await response.json())["error"]["code"], mcp.PARSE_ERROR)
        self.assertEqual((await self.client.get("/mcp")).status, 405)


class KeyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "idotcontrol" / "mcp-key"

    def test_key_is_created_once_and_private(self):
        key = mcp.load_key(self.path)
        self.assertGreater(len(key), 40)
        self.assertEqual(mcp.load_key(self.path), key)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.path.write_text("\n")
        replaced = mcp.load_key(self.path)
        self.assertGreater(len(replaced), 40)
        self.assertNotEqual(replaced, key)
        self.assertNotEqual(mcp.load_key(None), mcp.load_key(None))

    def test_setup_prints_what_to_enter_without_starting(self):
        with (
            mock.patch("sys.argv", ["idotcontrol", "--mcp-setup", "--port", "9000"]),
            mock.patch.dict(program.os.environ, {"XDG_CONFIG_HOME": str(self.folder)}),
            mock.patch.object(program.socket, "gethostname", return_value="Desk.example.com"),
            mock.patch.object(program, "lan_address", return_value="192.168.0.5"),
            mock.patch.object(program, "in_use", return_value=True),
            mock.patch.object(program, "BleLink") as link,
            mock.patch("builtins.print") as output,
        ):
            program.main()
        link.assert_not_called()
        text = output.call_args.args[0]
        self.assertIn(
            "claude mcp add --transport http --scope user idotcontrol http://Desk.local:9000/mcp "
            f'--header "Authorization: Bearer {self.path.read_text().strip()}"',
            text,
        )
        self.assertIn("http://192.168.0.5:9000/mcp", text)
        self.assertIn("http://Desk:9000/mcp", text)
