<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# HTTP API

[← Documentation index](README.md) · [Architecture](architecture.md) · [Extending](extending.md) · [Troubleshooting](troubleshooting.md)

**Last reviewed: 2026-12-25.**

What the interface uses, and what scripts and home automation can use as well. Base address: `http://127.0.0.1:8032`.

There is no promise of stability: the API serves the interface of the same version. `tests/test_docs.py` checks that every
address is listed here, and that the examples work.

---

## 1. How a request looks

Everything that changes something is a `POST` with a JSON object as its body. This shows a text:

```bash
curl -X POST http://127.0.0.1:8032/api/text \
  -H 'Content-Type: application/json' \
  -d '{"text": "Hello", "kind": "static", "font": "Default", "colour": "#ffb000", "background": "#000000"}'
```

For every other function, replace the address and the text after `-d` with the address and the body from the tables below. All
bodies there are complete examples that work as they are, except that `…` stands for data of your own. Functions without
values get `{}`.

The answer:

```json
{"result": null, "state": {"connected": true, "showing": "Text", "…": "…"}}
```

`state` is described [below](#21-the-state). `result` is `null` unless the table says otherwise. If something is wrong, the
answer has another status and says why, for example `{"error": "Missing value: colour"}`:

| Status | Meaning |
|---|---|
| 200 | Done |
| 400 | A value is missing or wrong |
| 403 | The request comes from a web site or device that is not allowed → [operations.md](operations.md#3-use-in-the-home-network) |
| 404, 405 | There is no such address |
| 502 | The display could not be reached or refused |

In all requests and answers:

- **Colours** are texts such as `"#ff8800"`.
- **Pixels** are raw RGB, row by row from the top left, as base64: 3072 bytes for 32×32.
- **`null`** means unknown, never zero.
- **All values shown are needed**, unless they are called optional.

## 2. Reading

| Address | Answer |
|---|---|
| `GET /api/state` | What the display is doing, [see below](#21-the-state) |
| `GET /api/fonts` | Names of all fonts for `POST /api/text` |
| `GET /api/system` | Values of the computer: `{"values": {"cpu": "45%", "sink": null, …}}`, `null` where not available |
| `GET /api/preferences` | Everything stored: `values` (choices in the interface), `patterns`, `saved` (pictures and drawings) and `revision` |
| `GET /api/saved/{id}` | The file of a saved picture or drawing, unchanged |
| `GET /api/saved/{id}/thumbnail` | A small PNG of it, 64×64 pixels |

### 2.1 The state

| Field | Meaning |
|---|---|
| `connected` | `true` or `false` |
| `name`, `firmware`, `protected` | The display; `null` as long as none was connected |
| `size` | `[32, 32]` |
| `showing` | What is shown, in words; `"Unknown"` right after connecting |
| `preview` | Pixels of it, `null` if the display draws by itself. Without the correction of colours |
| `progress` | Share of the running upload from 0 to 1, otherwise `null` |
| `revision` | Grows with every change of preferences, patterns and saved pictures |

## 3. Connection and settings of the display

| Address | Body | What it does |
|---|---|---|
| `POST /api/scan` | `{}` | Searches for displays for five seconds. `result` is a list of `address`, `name` and `rssi`, the signal strength |
| `POST /api/connect` | `{"address": "AA:BB:CC:DD:EE:FF"}` | Connects to a display found by `scan`, and again at every start |
| `POST /api/disconnect` | `{}` | Ends the connection, for example to use the phone app |
| `POST /api/brightness` | `{"value": 60}` | Brightness in percent, 5–100 |
| `POST /api/power` | `{"on": false}` | Switches the screen off, or on with `true` |
| `POST /api/rotate` | `{"on": true}` | Turns the picture upside down, `false` turns it back |
| `POST /api/freeze` | `{}` | Holds an animation; the same request again continues it |
| `POST /api/time` | `{}` | Sets the clock of the display to the time of the computer |
| `POST /api/eco` | `{"on": true, "start": "22:00", "end": "07:00", "level": 10}` | Dims the display every night to `level` percent, 0–100 |
| `POST /api/reset` | `{}` | Restarts the display |

## 4. Showing something

| Address | Body | What it shows |
|---|---|---|
| `POST /api/message` | `{"text": "Tests done", "seconds": 10, "colour": "#00ff00"}` | A text for a short time, then what was there before → [4.1](#41-messages) |
| `POST /api/text` | `{"text": "Hello", "kind": "static", "font": "Default", "colour": "#ffb000", "background": "#000000"}` | A text that stays, also scrolling or with effects → [4.2](#42-text) |
| `POST /api/media?fit=cover` | The file itself, not JSON | A picture or GIF → [4.3](#43-pictures-and-animations) |
| `POST /api/draw` | `{"pixels": "…"}` | A picture from pixels, the fastest way. Optional: `label`, the name for `showing` |
| `POST /api/animation` | `{"frames": ["…", "…"], "duration": 200}` | Up to 500 pictures from pixels, each for `duration` milliseconds, 20–10,000 |
| `POST /api/clock` | `{"style": 3, "date": true, "hour24": true, "colour": "#ffffff"}` | A clock of the display → [4.4](#44-clocks-and-colour-effects) |
| `POST /api/system` | `{"metrics": ["cpu", "memory", "disk"], "perPage": 2, "seconds": 5}` | Values of the computer → [4.5](#45-system-values) |
| `POST /api/countdown` | `{"mode": 1, "minutes": 5, "seconds": 0}` | A countdown, up to 59 minutes and 59 seconds. `mode`: 1 start, 2 pause, 3 resume, 0 stop. Only starting needs a time |
| `POST /api/stopwatch` | `{"mode": 1}` | A stopwatch. `mode`: 1 start, 2 pause, 3 resume, 0 back to zero |
| `POST /api/scoreboard` | `{"left": 2, "right": 1}` | Two scores, 0–999 |
| `POST /api/colour` | `{"colour": "#ff8800"}` | The whole screen in one colour |
| `POST /api/effect` | `{"style": 0, "colours": ["#ff0000", "#0060ff"]}` | A moving colour effect with two to seven colours → [4.4](#44-clocks-and-colour-effects) |
| `POST /api/test-picture` | `{}` | The picture for [matching the colours](user-guide.md#matching-the-colours) |
| `POST /api/delete-slots` | `{"slots": [0, 1]}` | Nothing: it deletes these pictures from the slideshow stored in the display, 0–11. **Cannot be undone** |

### 4.1 Messages

| Value | Meaning |
|---|---|
| `text` | Up to 200 characters. About 12 fill the screen, longer texts scroll |
| `seconds` | Optional, 2–60, otherwise 10. A longer text scrolls through at least once |
| `colour` | Optional, otherwise the colour chosen in the interface |

`result` is `{"shown": true, "seconds": 10}` as soon as the message is visible, or `"shown": false` if it waits behind others.
While a message is shown, `draw`, `music-level`, `music-bands` and `pattern-sound` are answered at once, and only the last one is
carried out afterwards.

AI assistants use `POST /mcp` instead, which needs a key → [mcp.md](mcp.md).

### 4.2 Text

`text`, `font`, `colour` and `background` are always needed. `font` is a name from `GET /api/fonts`; `Default` always exists.
`kind` decides about the rest:

| `kind` | Further values |
|---|---|
| `static` fills the screen | – |
| `scroll` scrolls | `height` of the letters, 5–32 pixels; `speed`, 5–100 pixels per second |
| `device` uses the effects of the display | `large`, `true` or `false`; `effect`; `speed`, 5–100; `colourMode` |

- `effect`: 0 replace, 1 scroll left, 2 scroll right, 3 scroll up, 4 scroll down, 5 blink, 6 fade, 7 Tetris, 8 fill
- `colourMode`: 0 white, 1 the value of `colour`, 2–5 different rainbows

```json
{"text": "Good morning", "kind": "scroll", "font": "Default", "colour": "#ffb000", "background": "#000000",
 "height": 20, "speed": 35}
```

### 4.3 Pictures and animations

The body is the file, up to 20 MB, and the values are part of the address:

```bash
curl -X POST 'http://127.0.0.1:8032/api/media?fit=cover' --data-binary @picture.png
```

| Value | Meaning |
|---|---|
| `fit` | `cover` fills the screen and crops the edges, `contain` adds black bars, `stretch` distorts |
| `pixelArt` | Optional; `true` keeps hard edges when the size changes |
| `slot`, `seconds` | Optional, see below |

**Storing in the display:** with `slot` (0–11) and `seconds`, `media`, `animation` and `text` of the kinds `static` and `scroll` put
the picture into the slideshow that the display plays by itself, replacing what is in this slot. Slots count from **0** here and
from 1 in the interface.

### 4.4 Clocks and colour effects

| Number | `style` of `clock` | `style` of `effect` |
|---|---|---|
| 0 | Rainbow outline | Horizontal gradient |
| 1 | Christmas tree | Coloured sparkles on black |
| 2 | Checkers | White sparkles on changing colour |
| 3 | Solid colour | Vertical stripes |
| 4 | Hourglass | Diagonal stripes, right |
| 5 | Alarm clock | Diagonal stripes on black, left |
| 6 | Outlines | Coloured sparkles |
| 7 | Rainbow corners | – |

For a clock, `date` shows the date from time to time, and `hour24` chooses between 24 and 12 hours. Clocks of your own are
[patterns](#6-patterns).

### 4.5 System values

| Value | Meaning |
|---|---|
| `metrics` | Names as in `GET /api/system`, in the order in which they should appear. Those the computer does not provide are left out |
| `perPage` | 4 small ones, 2 large ones, or 1 as a bar chart |
| `seconds` | Time until the next page, 2–600 |

## 5. Music

| Address | Body | What it does |
|---|---|---|
| `POST /api/music` | `{"mode": 1, "sensitivity": 50}` | The display listens with its own microphone. `mode` is the scene, 1–4; `sensitivity` 0–100 |
| `POST /api/music-level` | `{"scene": 1, "level": 5}` | Shows how loud it is at this moment, 1–7. `scene` 1–5 |
| `POST /api/music-bands` | `{"scene": 1, "bands": [3, 7, 12, 15, 11, 8, 4, 2]}` | Shows eight bars, low sounds first, each 0–15 high. `scene` 1–5 |

The last two show a single moment, so send them continuously. The display never confirms them.

## 6. Patterns

Patterns are the clocks and music displays from the editor in the interface.

| Address | Body | What it does |
|---|---|---|
| `POST /api/pattern-save` | `{"name": "My clock", "data": {"background": null, "hour24": true, "elements": [{"type": "time", "x": 3, "y": 1, "font": "medium", "colour": "#ffffff"}]}}` | Saves a pattern, replacing one of the same name. `name` has up to 30 characters, `data` [see below](#61-data-of-a-pattern) |
| `POST /api/pattern-show` | `{"pattern": "My clock"}` | Shows a saved pattern and keeps it up to date |
| `POST /api/pattern-sound` | `{"pattern": "My clock", "level": 0.6, "bands": [0.2, 0.8, 0.5]}` | Shows it with the sound of this moment: `level` and up to 64 `bands`, all 0–1 |
| `POST /api/pattern-preview` | `{"data": {"background": null, "hour24": true, "elements": []}}` | Shows nothing on the display. `result` has the `pixels`, and `boxes` with `[x, y, width, height]` of each element |
| `POST /api/pattern-delete` | `{"pattern": "My clock"}` | Deletes it |

### 6.1 Data of a pattern

```json
{
  "background": null,
  "hour24": true,
  "elements": [
    {"type": "time", "x": 3, "y": 1, "font": "medium", "colour": "#ffffff"},
    {"type": "bars", "x": 0, "y": 10, "width": 32, "height": 22, "count": 8,
     "direction": "up", "colour": "#00c050", "colour2": "#ff2000"}
  ]
}
```

| Type | Values besides `x`, `y` (−64 to 64) and `colour` |
|---|---|
| `time`, `hours`, `minutes`, `seconds`, `date`, `year`, `weekday` | `font`: `small`, `medium`, `large`, `wide`, `huge` |
| `text` | `font`, `text` up to 40 characters |
| `progress` | `width`, `height`, 1–64 |
| `bars` | `width`, `height`, `count` 1–64, `direction` (`up`, `down`, `left`, `right`, `centre`), `colour2` for the loud end |

`background` is `null` or pixels in the size of the display.

## 7. Saved pictures and preferences

| Address | Body | What it does |
|---|---|---|
| `POST /api/saved?name=Sunset&kind=picture` | The file itself, not JSON | Saves a picture in iDotControl, replacing one of the same name and kind. `name` has up to 40 characters, `kind` is `picture` or `drawing`. `result` is its id |
| `POST /api/saved-delete` | `{"id": "…"}` | Deletes it. The ids are in `GET /api/preferences` |
| `POST /api/preferences` | `{"values": {"message-colour": "#00ff00"}}` | Changes choices of the interface, here the colour of messages. Values are texts, `true` or `false`; `null` removes one. Changed colour settings take effect at once |

### 7.1 File of a drawing

```json
{"width": 32, "height": 32, "duration": 200, "frames": ["…base64…"]}
```
