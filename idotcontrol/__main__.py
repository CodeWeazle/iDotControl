"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import webbrowser
from pathlib import Path

from aiohttp import web

from . import __version__, mcp
from .display import Display
from .link import BleLink, LinkError, SimulatedLink
from .server import Controller, create_app


def lan_address() -> str | None:
    """This computer's address in the home network, or None without a network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Only selects the network interface: connecting a datagram socket sends nothing.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        return probe.getsockname()[0]


def in_use(port: int) -> bool:
    """Whether a program already answers on this port of this computer."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="idotcontrol", description="Control an iDotMatrix LED display")
    parser.add_argument("--port", type=int, default=8032, help="local port (default: 8032)")
    parser.add_argument("--lan", action="store_true", help="also allow devices in the home network")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--simulate", action="store_true", help="use a simulated display")
    parser.add_argument("--scan", action="store_true", help="list displays in range and exit")
    parser.add_argument(
        "--mcp-setup", action="store_true", help="show how AI assistants get access, with the key, and exit"
    )
    parser.add_argument("--verbose", action="store_true", help="log Bluetooth answers and requests")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("idotcontrol").setLevel(logging.DEBUG if options.verbose else logging.INFO)
    if not options.verbose:
        logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "idotcontrol"
    key_file = None if options.simulate else config / "mcp-key"
    if options.mcp_setup:
        if key_file is None:
            parser.error("--mcp-setup cannot be combined with --simulate, which prints its own key")
        name = f"{socket.gethostname().partition('.')[0]}.local"
        print(mcp.setup_text(mcp.load_key(key_file), key_file, name, lan_address(), options.port))
        return

    # Checked before connecting, because a second program would compete for the display.
    if not options.scan and in_use(options.port):
        raise SystemExit(
            f"Port {options.port} is already in use, probably because iDotControl is running: "
            f"http://127.0.0.1:{options.port}\nQuit it with Ctrl+C in its window, or choose another --port."
        )

    link = SimulatedLink() if options.simulate else BleLink()
    if options.scan:
        try:
            found = asyncio.run(link.scan(8))
        except LinkError as error:
            raise SystemExit(str(error)) from error
        for item in found:
            print(f"{item.name}  {item.address}  {item.rssi} dBm")
        if not found:
            raise SystemExit("No display found. Is it switched on, and is the phone app closed?")
        return

    settings = None if options.simulate else config / "settings.json"
    try:
        key = mcp.load_key(key_file)
    except (OSError, ValueError) as error:
        logging.warning("AI assistants have no access, the key cannot be used: %s", error)
        key = None
    app = create_app(Controller(Display(link), settings), options.lan, key)
    url = f"http://127.0.0.1:{options.port}"

    async def announce(app: web.Application) -> None:
        print(f"iDotControl is running at {url} (Ctrl+C to stop)")
        if options.lan:
            address = lan_address()
            other = f"http://{address}:{options.port}" if address else "unknown, no network found"
            print(f"Address for other devices in the home network: {other}")
        if options.simulate:
            print(f"Access key for AI assistants during this simulation: {key}")
        if not options.no_browser:
            asyncio.get_running_loop().call_later(0.5, webbrowser.open, url)

    app.on_startup.append(announce)
    web.run_app(app, host="0.0.0.0" if options.lan else "127.0.0.1", port=options.port, print=None)


if __name__ == "__main__":
    main()
