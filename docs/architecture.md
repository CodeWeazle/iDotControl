<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Architecture

[← Documentation index](README.md) · [API reference](api-reference.md) · [Extending](extending.md) · [Protocol notes](protocol-notes.md)

**Last reviewed: 2026-12-25.**

Which part is responsible for what, how a picture reaches the display, and why it was built this way.

---

## 1. Shape

```
   Browser                    this computer, or any device with --lan
  ┌──────────────────────────────────────────────────────────┐
  │ app.js · draw.js · music.js · scenes.js                  │
  │ patterns.js · gallery.js · system.js   plain JavaScript  │
  └───────────────────────────┬──────────────────────────────┘
                              │ HTTP, JSON
   iDotControl (Python)       │
  ┌───────────────────────────▼──────────────────────────────┐
  │ server.py     requests, validation, what is being shown  │
  │ mcp.py        access for AI assistants                   │
  │ messages.py   messages for a limited time                │
  ├──────────────┬──────────────┬─────────────┬──────────────┤
  │ render.py    │ patterns.py  │ monitor.py  │ gallery.py   │
  │ pictures,    │ pixelfont.py │ smc.py      │ system.py    │
  │ text, GIF    │ own clocks   │ measuring   │ storing      │
  ├──────────────┴──────────────┴─────────────┴──────────────┤
  │ display.py    order, colours, confirmations, reconnecting│
  ├──────────────────────────────────────────────────────────┤
  │ protocol.py   commands as bytes                          │
  ├──────────────────────────────────────────────────────────┤
  │ link.py       Bluetooth, or a simulated display          │
  └───────────────────────────┬──────────────────────────────┘
                              │ Bluetooth Low Energy
                        ┌─────▼─────┐
                        │  Display  │
                        └───────────┘
```

A layer knows only those below it. `protocol.py`, `render.py`, `patterns.py` and `pixelfont.py` contain no Bluetooth and keep no
state, so they can be tested with plain values.

| Library | For |
|---|---|
| `aiohttp` | Local web server |
| `bleak` | Bluetooth on macOS and Linux |
| `pillow` | Pictures and fonts |
| `psutil` | System values |

The interface uses no framework and needs no build step.

## 2. The way of a picture

1. The browser sends the file, or the pixels of a drawing.
2. `render.py` applies an embedded colour profile and scales it to exactly the size of the display.
3. `server.py` ends whatever kept changing until then, and keeps the picture as preview.
4. `display.py` applies the correction of colours, waits for its turn and connects again if necessary.
5. A single picture is sent as raw pixels, an animation as GIF, in packets of up to 4096 bytes.
6. The display confirms every packet. If it does not, or the connection breaks, the upload is repeated **once** from the start.

Live content (drawing, patterns, system values, own scenes) uses a faster mode of the display meant for drawing by hand: each
picture is confirmed as a whole instead of packet by packet.
Leaving this mode in the plain way shows the built-in clock for a moment. `display.py` therefore asks the display to keep the
picture, and a short message over live content is drawn in the same mode.

## 3. Content that keeps changing

A clock with date, a clock pattern and the system pages are run by a task in `server.py`, not by the browser. They therefore
continue when the page is closed. Only one such task exists at a time.

| Event | What happens |
|---|---|
| Something else is shown | The task ends first, so it cannot overwrite the new content |
| Showing the new content fails | The task continues |
| iDotControl ends | The built-in clock of the display takes over |
| iDotControl starts | The last one continues, from `clock` in the settings |

A message (`messages.py`) borrows the display: the task ends, and is started again afterwards. For everything else `server.py`
remembers how it was sent, and sends it again. The entry `clock` in the settings stays unchanged meanwhile.

The task is asked to stop rather than cancelled. Cancelling could cut a Bluetooth packet in half, and the display would take
the beginning of the next command for the missing rest.

## 4. Several open pages

Each page asks for the state every 1.5 seconds. Its `revision` grows with every change of preferences, patterns or saved
pictures; a page that sees a new number loads them again. A choice of its own that is not saved yet takes precedence.

## 5. Decisions

| Decision | Reason | Cost |
|---|---|---|
| Interface in the browser | The same on macOS and Linux, uses the full screen, works on phones | A terminal has to stay open |
| Own GIF encoder | The display garbles GIFs with partial frames or colour tables of different sizes, which common encoders produce | About 80 lines to maintain |
| One second of waiting after connecting | Uploads right after connecting broke the connection in 2 of 6 attempts, with the pause in none of 22 | One second per connection |
| iDotControl draws the date | The display has one fixed date format and no command to change it | The date needs the running program |
| Correction of colours directly before sending | It applies to everything, and stored content stays unchanged and can be corrected anew | The preview differs from the display on purpose |
| Pictures are saved as originals | Fit and colours can be changed later | More disk space |
| Processor load from the counters of the system | The ready-made function of `psutil` starts at 0 in every thread, and iDotControl measures in changing threads | Own calculation |
| Sensors of a Mac through its SMC driver | macOS has no public interface, and its own tool needs administrator rights | Undocumented; tried on an Intel Mac only |
| MCP without its official library | Two tools need few requests, the library would bring a second web server along | New versions of the protocol have to be added by hand |
| No password | It is meant for one computer; `--lan` is a deliberate choice | Everyone in the network can use it |

Measurements behind these decisions are in [protocol-notes.md](protocol-notes.md).

## 6. Security

- Without `--lan` the server is only reachable from the computer itself.
- `Host` and `Origin` of every request are checked, so that a web site open in the same browser cannot control the display.
- `/mcp` needs an access key, which is compared in constant time and stored readable only by the user.
- Fonts are chosen by name and saved pictures by an id from the list. Neither accepts a path.
- Saved files are never delivered in a form the browser would open as a page.
- Uploads are limited to 20 MB, animations to 500 frames.
- Nothing is sent to the internet while it is running. Sound is evaluated in the browser and not stored.
