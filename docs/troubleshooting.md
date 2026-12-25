<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Troubleshooting

[← Documentation index](README.md) · [Getting started](getting-started.md) · [User guide](user-guide.md) · [Operations](operations.md)

**Last reviewed: 2026-12-25.**

Symptom, cause, remedy. Ordered by where the problem shows.

> **The two most frequent causes.** The phone app still holds the only connection to the display, or iDotControl was
> updated but not started again.

---

## 1. Starting

| Symptom | Cause and remedy |
|---|---|
| "Port 8032 is already in use" | iDotControl is already running, probably in another terminal. Use it at the address shown, or end it there with `Ctrl+C` |
| "iDotControl needs Python 3.11 or newer" | Install a newer Python; the script finds it by itself, even beside an older one |
| "ensurepip is not available" on Debian or Ubuntu | Install the package that the message names, usually `sudo apt install python3-venv`, and start again |
| "No module named pip" | Version 0.1.0 does not repair an incomplete `.venv`: delete this folder and start again |
| The installation of the libraries fails | The first start, and some updates, need the internet. Start again; the script continues where necessary |
| `Permission denied` for `start.sh` | The file lost its permission when it was copied: `chmod +x start.sh` |

## 2. Connecting

| Symptom | Cause and remedy |
|---|---|
| "No display found" | Is it switched on and near? Is the phone app closed completely, not just in the background? |
| Never found on macOS, although the phone sees it | Bluetooth is not allowed for the application you start from. Privacy settings of the system → Bluetooth |
| "Bluetooth is not available" on Linux | Start the service: `systemctl status bluetooth` shows its state |
| "No other display found. The connected one does not show up in searches" | Nothing is wrong: a connected display does not announce itself |
| The connection breaks | iDotControl connects again and repeats the upload once by itself. If it happens often, reduce the distance |

## 3. Pictures and colours

| Symptom | Cause and remedy |
|---|---|
| Everything looks pale or tinted | → [Matching the colours](user-guide.md#matching-the-colours) |
| Dark pictures disappear into black | Contrast is set too high for them; move it to the left |
| Fine pixel graphics look blurred | Choose **Pixel art** in the Picture tab |
| The large screen stays dark | The display draws this content itself, there is no preview. The line below the screen says so |
| "Too much text to be readable on one screen" | Use **Scroll** |

## 4. Clock and date

| Symptom | Cause and remedy |
|---|---|
| The display alternates between two pictures | **Show date** is switched on in the Clock tab: five seconds of date every half minute |
| The date has the wrong format | It follows the date settings of the system. iDotControl reads them once, so start it again after a change |
| The date no longer appears | iDotControl draws it, so it has to be running |
| The built-in clock appears instead of an own pattern | iDotControl was ended → [What happens at the end](getting-started.md#5-what-happens-at-the-end) |

## 5. Music

| Symptom | Cause and remedy |
|---|---|
| "Browsers only allow the microphone on the computer that runs iDotControl" | The page was opened from another device, or under another address than `127.0.0.1` or `localhost`. The scenes under **Microphone in the display** work everywhere |
| "The microphone cannot be used" | The permission was refused. Allow it in the browser for this page, and in the privacy settings of the system for the browser |
| Nothing moves | Raise **Sensitivity**, check the chosen **Microphone** |

## 6. System values

| Symptom | Cause and remedy |
|---|---|
| "not available" | This computer or system does not provide the value. Temperatures on Linux need a driver that the program `sensors` can also read |
| Values differ slightly from other programs | They measure over another period. iDotControl measures about every two seconds |
| `DISK` differs from the size of the system disk | It is the disk with your home folder |

## 7. The page itself

| Symptom | Cause and remedy |
|---|---|
| "iDotControl was updated while it was running" | The page is new, the program is still the old one. End it with `Ctrl+C`, start it again, reload the page |
| "iDotControl is not running any more" | The program has ended. Start it again |
| "This request is not allowed" | The page was opened under a name iDotControl does not know. Use the address printed at the start |
| Other devices cannot open the page | Was it started with `--lan`? Does the firewall allow incoming connections for Python? Are both in the same network, not in a guest network? |

## 8. Messages from AI assistants

| Symptom | Cause and remedy |
|---|---|
| Error 401, or the assistant asks for a login | The key is missing or was replaced. Set it up again → [mcp.md](mcp.md#1-setting-it-up) |
| Error 403 | The access is switched off in the **Text** tab, the address uses a name iDotControl does not know (Claude Code may call this a rejected `Authorization` header), or iDotControl runs without `--lan` |
| Error 404 or 405 | An older version is still running. End it with `Ctrl+C` and start it again |
| No connection | Is iDotControl running with `--lan`? Try the other addresses that `--mcp-setup` prints |
| The built-in clock appears after a message | What was shown before cannot be brought back → [mcp.md](mcp.md#3-how-a-message-is-shown) |

## 9. If nothing helps

```bash
./start.sh --verbose
```

shows every request and every answer of the display.

```bash
./start.sh --simulate --port 8040
```

uses a simulated display. If the problem occurs there as well, it is not caused by Bluetooth or the display.
