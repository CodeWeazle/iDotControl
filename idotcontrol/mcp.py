"""Access for AI assistants through the Model Context Protocol (MCP), at /mcp.

Written by hand because two tools need only a few requests of the protocol, while its library would bring a
second web server along. Two generations of the protocol are in use: earlier versions begin with a handshake,
since 2026-07-28 every request describes itself. Nothing is remembered between requests in either case.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web

from . import __version__, messages, render
from .display import DisplayError
from .link import LinkError

if TYPE_CHECKING:
    from .server import Controller

HANDSHAKE_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
"""Versions with a handshake that can use this kind of connection, newest first."""
VERSIONS = ("2026-07-28", *HANDSHAKE_VERSIONS)

META = "io.modelcontextprotocol/"
PARSE_ERROR, INVALID_REQUEST, UNKNOWN_METHOD, INVALID_PARAMS = -32700, -32600, -32601, -32602
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022

INSTRUCTIONS = "Shows short messages on the user's LED display. Only send one when the user has asked for it."

TOOLS = [
    {
        "name": "show_message",
        "title": "Show a message on the LED display",
        "description": (
            "Show a short text on the user's small LED display for a few seconds; what was shown before "
            "continues afterwards. Only use this when the user has asked for a message on the display, for "
            "example to be told when a task is finished. Keep it short: about 12 characters fill the screen, "
            "longer text scrolls. Do not include confidential details, because other people may see it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": render.MAX_TEXT,
                    "description": "The message. Emoji are not supported.",
                },
                "seconds": {
                    "type": "integer",
                    "minimum": messages.MIN_SECONDS,
                    "maximum": messages.MAX_SECONDS,
                    "default": messages.DEFAULT_SECONDS,
                    "description": "How long to show it. Longer text always scrolls through at least once.",
                },
                "colour": {
                    "type": "string",
                    "pattern": "^#[0-9a-fA-F]{6}$",
                    "description": (
                        "Text colour, such as #00ff00. Leave it out unless the user asks for a colour: "
                        "they have chosen one for all messages."
                    ),
                },
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "get_status",
        "title": "Status of the LED display",
        "description": "Say whether the user's LED display is connected and what it is showing.",
        "inputSchema": {"type": "object", "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


# --- Access key ------------------------------------------------------------------------------------


def load_key(path: Path | None) -> str:
    """The access key from its own file, created on first use. Without a path it only lasts for this run."""
    if path and path.exists():
        key = path.read_text(encoding="ascii").strip()
        if key:
            return key
        path.unlink()  # An empty key would let everybody in.
    key = secrets.token_urlsafe(32)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Readable by the user alone from the very beginning.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(key + "\n")
    return key


def _has_key(request: web.Request, key: str) -> bool:
    scheme, _, given = request.headers.get("Authorization", "").partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(), key.encode())


# --- Tools -----------------------------------------------------------------------------------------


async def _show_message(controller: Controller, arguments: dict[str, Any]) -> str:
    result = await controller.run("message", arguments)
    if result["shown"]:
        return f"The message is on the display now, for {result['seconds']} seconds."
    return "Another message is being shown. This one is queued and follows."


async def _get_status(controller: Controller, arguments: dict[str, Any]) -> str:
    state = controller.state()
    if not state["connected"]:
        return "The display is not connected."
    return f"The display {state['name']} is connected. It shows: {state['showing']}."


CALLS: dict[str, Callable[[Controller, dict[str, Any]], Awaitable[str]]] = {
    "show_message": _show_message,
    "get_status": _get_status,
}


async def _call(controller: Controller, params: dict[str, Any]) -> dict[str, Any]:
    name, arguments = params.get("name"), params.get("arguments") or {}
    if not isinstance(name, str) or name not in CALLS:
        raise ProtocolError(INVALID_PARAMS, f"Unknown tool: {name}")
    if not isinstance(arguments, dict):
        raise ProtocolError(INVALID_PARAMS, "arguments must be an object")
    try:
        text, failed = await CALLS[name](controller, arguments), False
    except (ValueError, LinkError, DisplayError) as error:
        # Part of the result rather than an error of the protocol, so that the assistant can react to it.
        text, failed = str(error), True
    return {"content": [{"type": "text", "text": text}], "isError": failed}


# --- Protocol --------------------------------------------------------------------------------------


class ProtocolError(Exception):
    def __init__(self, code: int, message: str, status: int = 200, data: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = {"code": code, "message": message} | ({"data": data} if data else {})


def _reply(number: Any, status: int = 200, **content: Any) -> web.Response:
    return web.json_response({"jsonrpc": "2.0", "id": number, **content}, status=status)


def _check_description(request: web.Request, message: dict[str, Any], meta: dict[str, Any]) -> None:
    """Since 2026-07-28 a request repeats parts of its content in headers, and both have to agree."""
    version, header = meta.get(META + "protocolVersion"), request.headers.get("MCP-Protocol-Version")
    expected = {"MCP-Protocol-Version": version, "Mcp-Method": message["method"]}
    if message["method"] == "tools/call":
        # Names that need the encoding for special characters do not exist here, so they never match.
        expected["Mcp-Name"] = message["params"].get("name")
    for name, value in expected.items():
        if request.headers.get(name) != value:
            raise ProtocolError(HEADER_MISMATCH, f"The header {name} does not match the request", 400)
    if version not in VERSIONS or version in HANDSHAKE_VERSIONS:
        data = {"supported": list(VERSIONS), "requested": header}
        raise ProtocolError(UNSUPPORTED_VERSION, "Unsupported protocol version", 400, data)
    for name in ("clientInfo", "clientCapabilities"):
        if not isinstance(meta.get(META + name), dict):
            raise ProtocolError(INVALID_PARAMS, f"Missing in _meta: {META}{name}", 400)


async def _answer(
    controller: Controller, method: str, params: dict[str, Any], modern: bool
) -> dict[str, Any]:
    server = {"name": "idotcontrol", "title": "iDotControl", "version": __version__}
    about = {"capabilities": {"tools": {}}, "instructions": INSTRUCTIONS}
    # The answers never change while the program runs, but it may be updated.
    cache = {"ttlMs": 300_000, "cacheScope": "private"}
    if method == "tools/call":
        result = await _call(controller, params)
    elif method == "tools/list":
        result = {"tools": TOOLS} | (cache if modern else {})
    elif method == "server/discover" and modern:
        result = {"supportedVersions": list(VERSIONS)} | about | cache
    elif method == "initialize" and not modern:
        wanted = params.get("protocolVersion")
        version = wanted if wanted in HANDSHAKE_VERSIONS else HANDSHAKE_VERSIONS[0]
        result = {"protocolVersion": version, "serverInfo": server} | about
    elif method == "ping" and not modern:
        result = {}
    else:
        raise ProtocolError(UNKNOWN_METHOD, f"Unknown method: {method}", 404 if modern else 200)
    return result | {"resultType": "complete", "_meta": {META + "serverInfo": server}} if modern else result


def _parse(text: str) -> dict[str, Any]:
    try:
        message = json.loads(text)
    except ValueError as error:
        raise ProtocolError(PARSE_ERROR, "The request is not valid JSON", 400) from error
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        raise ProtocolError(INVALID_REQUEST, "Expected a single request", 400)
    message.setdefault("params", {})
    if not isinstance(message["params"], dict):
        raise ProtocolError(INVALID_PARAMS, "params must be an object", 400)
    return message


def handler(controller: Controller, key: str) -> Callable[[web.Request], Awaitable[web.Response]]:
    """Answer requests that carry the access key."""

    async def handle(request: web.Request) -> web.Response:
        if not _has_key(request, key):
            error = {"error": "The access key is missing or wrong. See: idotcontrol --mcp-setup"}
            return web.json_response(error, status=401, headers={"WWW-Authenticate": "Bearer"})
        if not controller.assistants_allowed:
            return web.json_response({"error": "Access is switched off in iDotControl"}, status=403)
        number = None
        try:
            message = _parse(await request.text())
            number = message.get("id")
            if number is None:
                return web.Response(status=202)  # Notifications are not answered, and none matters here.
            meta = message["params"].get("_meta")
            meta = meta if isinstance(meta, dict) else {}
            header = request.headers.get("MCP-Protocol-Version")
            modern = message["method"] != "initialize" and (
                META + "protocolVersion" in meta or header not in (None, *HANDSHAKE_VERSIONS)
            )
            if modern:
                _check_description(request, message, meta)
            result = await _answer(controller, message["method"], message["params"], modern)
        except ProtocolError as error:
            return _reply(number, error.status, error=error.body)
        return _reply(number, result=result)

    return handle


# --- Instructions for the user ---------------------------------------------------------------------


def setup_text(key: str, path: Path, name: str, address: str | None, port: int) -> str:
    """What to enter on the computers whose assistants may send messages."""
    url = f"http://{name}:{port}/mcp"
    short = f"http://{name.partition('.')[0]}:{port}/mcp"
    numeric = f"http://{address}:{port}/mcp" if address else "unknown, no network found"
    return f"""\
Claude Code: run this command once on every computer whose assistant may send messages.

  claude mcp add --transport http --scope user idotcontrol {url} --header "Authorization: Bearer {key}"

Other programs with MCP support (type "HTTP" or "Streamable HTTP"):

  Address:  {url}
  Header:   Authorization
  Value:    Bearer {key}

If a computer does not find the name {name}, use one of these addresses instead:

  Short name:  {short}
  Numeric:     {numeric} (changes with the network)

iDotControl has to run with --lan, otherwise only this computer reaches it.

The key is stored in {path}
Treat it like a password. To replace it, delete that file, restart iDotControl and run this command again."""
