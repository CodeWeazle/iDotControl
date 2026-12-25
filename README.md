<div align="center">
  <img src="docs/images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# iDotControl

**Control your iDotMatrix LED pixel display from a Mac or Linux PC.** iDotControl is a free, open-source alternative to the
iDotMatrix phone app: a small program on your computer talks to the display over Bluetooth, and you operate it in the
browser. No phone, no account, no cloud.

[![Tests](https://github.com/CodeWeazle/iDotControl/actions/workflows/tests.yml/badge.svg)](https://github.com/CodeWeazle/iDotControl/actions/workflows/tests.yml)
![Licence: GPL v3 or later](https://img.shields.io/badge/licence-GPL--3.0--or--later-20814D)
![Python 3.11 or newer](https://img.shields.io/badge/python-3.11%2B-20814D)
![macOS and Linux](https://img.shields.io/badge/runs%20on-macOS%20%7C%20Linux-20814D)
![No cloud](https://img.shields.io/badge/cloud-none-20814D)

![Four displays: a clock pattern, system values, a picture and a message](docs/images/displays.png)

<div align="center">
  <img src="docs/images/real-display.gif" alt="A real display showing processor load, memory, temperatures and fan speed" width="360"><br>
  <em>Filmed on a real 32×32 display: the values of the computer in alternating pages</em>
</div>

## What it can do

- 🕒 **Clocks of your own.** Arrange time, date and bars with the mouse, on a background you have drawn.
- 📈 **Your computer at a glance.** Load, memory, temperatures and more, in alternating pages or as a chart.
- 🎵 **Music you can see.** Scenes that follow the microphone; a new one takes a few lines of JavaScript.
- 🖼️ **Pictures and GIFs.** Drop, paste, save. Colours and contrast are adjusted for LEDs.
- ✏️ **Pixel art.** Draw live on the display, frame by frame if you like.
- 🤖 **Messages from AI assistants.** The built-in [MCP server](docs/mcp.md) lets Claude Code and others write on the
  display: *"Show Done in green on the display when the tests have passed, or Failed in red."* Afterwards the display
  continues with what it showed before.

Also included: scrolling text, countdown, stopwatch, scoreboard, colour effects, night dimming, and a local
[HTTP API](docs/api-reference.md) for your own scripts.

![The interface with system values on the display](docs/images/system.png)

## Quick start

You need Python 3.11 or newer, and BlueZ on Linux; Debian and Ubuntu also need the package `python3-venv`.
No display at hand? Add `--simulate` to try everything on a simulated one.

```bash
git clone https://github.com/CodeWeazle/iDotControl.git
cd iDotControl
./start.sh
```

The first start sets everything up, then the browser opens. Close the phone app and choose **Device → Search → Connect**.
→ [Getting started](docs/getting-started.md) in detail

> **Use from other devices:** `./start.sh --lan` opens the interface to your home network, **without a password and without
> encryption**. Read [what that means](docs/operations.md#3-use-in-the-home-network) first, and never forward the port to the
> internet.

## Will it work with my display?

| | |
|---|---|
| 32×32 pixels, firmware 4.15 | ✅ Developed and used with it |
| 16×16, 32×8, 64×16, 64×64 | ❔ Recognised, but never tried. Reports are welcome |
| macOS | ✅ Developed on an Intel Mac with macOS 12. Not tried on Apple processors |
| Linux | 🟡 All automatic tests pass, and the search works with a real Bluetooth adapter. Not tried with a real display yet |
| Windows | ❌ Not supported |

Not included: the phone app's online gallery, alarms, password protection and firmware updates.

## Documentation

| Document | Answers |
|---|---|
| [User guide](docs/user-guide.md) | What every tab does |
| [Messages from AI assistants](docs/mcp.md) | Access for Claude Code and others, with a key |
| [Troubleshooting](docs/troubleshooting.md) | Why something does not work |
| [Operations](docs/operations.md) | Where settings lie, backup, use in the home network |
| [Extending](docs/extending.md) | Own music scenes, scripts and functions |
| [All documents](docs/README.md) | API, architecture, development, protocol notes |

## Licence and sources

iDotControl is free software under the [GNU General Public License](LICENSE), version 3 or later: you may use, change and pass
it on, as long as changed versions you pass on stay free as well. It comes without any warranty. The MagicCode name and logo
are not covered by this licence.

The protocol knowledge comes from [idotmatrix-protocol](https://github.com/arterialist/idotmatrix-protocol),
[idotmatrix-api-client](https://github.com/IOKernel/idotmatrix-api-client) and the other projects named in the
[protocol notes](docs/protocol-notes.md), together with own measurements. No code was copied from them. Thank you for your work!

This is an independent project, **not affiliated with or endorsed by the maker of the iDotMatrix displays**. Product names belong
to their owners and are only used to say what the program works with.
