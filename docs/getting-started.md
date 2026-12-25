<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Getting started

[← Documentation index](README.md) · [User guide](user-guide.md) · [Troubleshooting](troubleshooting.md) · [Operations](operations.md)

**Last reviewed: 2026-12-25.**

From an empty computer to a picture on the display.

---

## 1. What you need

| | |
|---|---|
| Display | An iDotMatrix display. Developed and tested with **32×32** pixels, firmware 4.15 |
| Computer | macOS or Linux with Bluetooth, within a few metres of the display |
| Python | 3.11 or newer; `python3 --version` shows it |
| Linux only | BlueZ, with the `bluetooth` service running |
| Debian and Ubuntu only | The package for virtual environments: `sudo apt install python3-venv` |
| Browser | A current one; the interface opens in it |

Other sizes the displays can report (16×16, 32×8, 64×16, 64×64) are recognised, but **have never been tried**. The
system pages are designed for 32×32.

## 2. First start

```bash
git clone https://github.com/CodeWeazle/iDotControl.git
cd iDotControl
./start.sh
```

The first start creates the folder `.venv`, installs the libraries into it and therefore needs the internet. This takes
about a minute. Every later start is immediate.

The browser opens at <http://127.0.0.1:8032>. The terminal has to stay open; **`Ctrl+C`** in it ends the program.

> **macOS** asks once whether the application you start it from, usually Terminal, may use Bluetooth. Without this
> permission no display is ever found. It can be changed in the privacy settings of the system, under Bluetooth.

## 3. Connecting the display

1. Switch the display on.
2. **Close the phone app completely.** The display accepts a single connection, and the phone keeps it.
3. In the **Device** tab choose **Search**, which takes about five seconds, then **Connect to …**.

The line at the top then shows name, size and firmware. The display is remembered: from now on iDotControl connects to it
at every start by itself.

4. Choose **Show test picture** and [match the colours](user-guide.md#matching-the-colours). This is worth doing once,
   because LEDs look quite different from a monitor.

## 4. Start options

Options are written after the script, for example `./start.sh --lan`.

| Option | Effect |
|---|---|
| `--lan` | Phones, tablets and other computers in the home network can use the interface too. **There is no password** → [operations.md](operations.md#3-use-in-the-home-network) |
| `--port 8040` | Another port than 8032 |
| `--no-browser` | Does not open the browser |
| `--simulate` | Uses a simulated display, for trying things out without hardware. Nothing is stored |
| `--scan` | Lists the displays in range and exits |
| `--mcp-setup` | Prints how AI assistants get access, with the key, and exits → [mcp.md](mcp.md) |
| `--verbose` | Prints the answers of the display and all requests |
| `--version` | Prints the version |

## 5. What happens at the end

When iDotControl ends, most content stays on the display. Content that only iDotControl can keep up to date does not,
because it would show an old value: clocks with a date, own clock patterns and system values are replaced by the built-in
clock of the display.

At the next start, whichever of these was shown last continues by itself.

## 6. Updating

```bash
git pull
./start.sh
```

End the running program first. The script notices when a new version needs other libraries and installs them. Reload the
page in the browser afterwards.

## 7. Removing

Delete the project folder and the folder with the settings, `~/.config/idotcontrol`. The latter also contains your saved
pictures. Nothing else is installed on the computer.
