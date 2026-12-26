<div align="center">
  <img src="docs/images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## Unreleased

- **Drawing:** lines, rectangles and ellipses, filled or as an outline; areas can be marked, moved, cut, copied, pasted, turned
  and mirrored, also from one frame to another; redo, and keys for all tools. The tools have moved to a bar on the left, so that
  the panel on the right does not overflow.
- **Tabs** have a band of their own, and lines separate the sections below, so that a tab is not mistaken for a button.
- **API reference** names the full address of every function, with an example that works as it is, and says what the numbers of
  clocks, effects and modes mean. A test tries all examples.
- **README** says at the start what iDotControl is an alternative to, and shows an example of a message from an AI assistant
  and a recording of a real display.

## 0.1.1 (2026-12-25)

- **Installation on Debian and Ubuntu:** without the package `python3-venv` the start script left an incomplete `.venv`
  behind and failed even after the package had been installed. Now it names the missing package every time and sets
  everything up as soon as it is there.
- **`DOWN` and `UP`** only count real network adapters. Those of containers, virtual machines and VPNs were added, so
  internal traffic appeared and other traffic counted twice.
- **No build warnings** during the installation with a recent `pip`; the files of the interface are declared as a package.

## 0.1.0 (2026-12-25)

First public version.

- **Interface** in the browser with a large preview and full-screen mode. All choices are remembered and shared between
  devices; clocks, patterns and system values continue after a restart.
- **Text** that fills the screen or scrolls, in any installed font, and the built-in effects of the display.
- **Messages** that are shown for a few seconds, after which the display continues with what it showed before. AI
  assistants can send them through `/mcp`, protected by an access key and with a switch to turn this off.
- **Pictures and GIFs** from a file, by drag and drop or from the clipboard, saved by name, and in the slideshow of the display.
- **Drawing** live on the display, with frame-by-frame animations and PNG export.
- **Clocks** of the display, with the date in the format of the system settings, and an editor for clocks and music
  displays of your own.
- **Music** scenes driven by the microphone of the computer or of the display. Own scenes are a few lines in
  `idotcontrol/web/scenes.js`.
- **System values** such as load, memory, disk, temperatures and fan, in alternating pages or as a bar chart.
- **Countdown, stopwatch, scoreboard and colour effects.**
- **Colours** adjusted to LEDs: contrast, colour strength and the shares of red, green and blue, with a test picture.
- **Home network** access with `--lan`, for private addresses only.
- **HTTP API** for scripts, a simulated display for working without hardware, and documentation in `docs/`.
