<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# HTTP API

[← Documentation index](README.md) · [Architecture](architecture.md) · [Extending](extending.md) · [Troubleshooting](troubleshooting.md)

**Last reviewed: 2026-12-25.**

What the interface uses, and what scripts and home automation can use as well. Base address: `http://127.0.0.1:8032`.

There is no promise of stability: the API serves the interface of the same version. `tests/test_docs.py` checks that every
address is listed here.

---

## 1. Conventions

```bash
curl -X POST http://127.0.0.1:8032/api/text \
  -H 'Content-Type: application/json' \
  -d '{"text": "Hello", "kind": "static", "font": "Default", "colour": "#ffb000", "background": "#000000"}'
```

- Actions are `POST` with a JSON object, `{}` if there is nothing to say.
- The answer to an action is `{"result": …, "state": …}`. `result` is `null` unless stated otherwise.
- Colours are texts such as `"#ff8800"`. Pixels are raw RGB, row by row, as base64: 3072 bytes for 32×32.
- `null` means unknown, never zero.

| Status | Meaning |
|---|---|
| 200 | Done |
| 400 | A value is missing or wrong; `error` explains it |
| 403 | The request comes from a web site or device that is not allowed → [operations.md](operations.md#3-use-in-the-home-network) |
| 404, 405 | There is no such address |
| 502 | The display could not be reached or refused; `error` explains it |

## 2. Reading

| Address | Answer |
|---|---|
| `GET /api/state` | The state, see below |
| `GET /api/fonts` | Names of all fonts for `text` |
| `GET /api/system` | `{"values": {"cpu": "45%", "sink": null, …}}`, `null` where not available |
| `GET /api/preferences` | `values`, `patterns`, `saved` and `revision` |
| `GET /api/saved/{id}` | The saved file, unchanged |
| `GET /api/saved/{id}/thumbnail` | A PNG of 64×64 pixels |

The state:

| Field | Meaning |
|---|---|
| `connected` | `true` or `false` |
| `name`, `firmware`, `protected` | The display; `null` as long as none was connected |
| `size` | `[32, 32]` |
| `showing` | What is shown, in words; `"Unknown"` right after connecting |
| `preview` | Pixels of it, `null` if the display draws by itself. Without the correction of colours |
| `progress` | Share of the running upload from 0 to 1, otherwise `null` |
| `revision` | Grows with every change of preferences, patterns and saved pictures |

## 3. Display

| `POST /api/…` | Values | Effect |
|---|---|---|
| `scan` | – | `result`: list of `address`, `name`, `rssi`. Takes five seconds |
| `connect` | `address` | Connects and remembers the display |
| `disconnect` | – | |
| `brightness` | `value` 5–100 | |
| `power` | `on` | Screen on or off |
| `rotate` | `on` | Upside down |
| `freeze` | – | Holds or continues an animation |
| `time` | – | Sets the clock |
| `eco` | `on`, `start`, `end` as `"22:00"`, `level` 0–100 | Night dimming |
| `reset` | – | Restarts the display |

## 4. Content

| `POST /api/…` | Values |
|---|---|
| `text` | `text`, `font`, `colour`, `background`, `kind`: `static`; `scroll` with `height` 5–32 and `speed` 5–100; `device` with `large`, `effect` 0–8, `speed` 5–100, `colourMode` 0–5 |
| `media` | In the address: `fit` (`cover`, `contain`, `stretch`), `pixelArt` (`true`, `false`), optionally `slot` 0–11 with `seconds`. The body is the file itself, up to 20 MB |
| `draw` | `pixels`, optionally `label` for `showing`. The fastest way to show a picture |
| `animation` | `frames`: list of pixels, up to 500; `duration` 20–10,000 ms; optionally `slot` with `seconds` |
| `delete-slots` | `slots`: list of 0–11. Cannot be undone |
| `colour` | `colour` |
| `effect` | `style` 0–6, `colours`: two to seven |
| `clock` | `style` 0–7, `date`, `hour24`, `colour` |
| `countdown` | `mode` 0 stop, 1 start with `minutes` and `seconds`, 2 pause, 3 resume |
| `stopwatch` | `mode` 0 reset, 1 start, 2 pause, 3 resume |
| `scoreboard` | `left`, `right`, 0–999 |
| `system` | `metrics`: names as in `GET /api/system`, in the desired order; `perPage` 1, 2 or 4; `seconds` 2–600 |
| `test-picture` | – |
| `message` | `text` up to 200 characters, optionally `seconds` 2–60 (10) and `colour` (the preference `message-colour`). Shows it for this time, then what was there before |

The `result` of `message` is `{"shown": true, "seconds": 10}` as soon as it is visible, or `"shown": false` if it waits behind
others. While a message is shown, `draw`, `music-level`, `music-bands` and `pattern-sound` are answered at once, and only the last
one is carried out afterwards.

Slots count from **0** here and from 1 in the interface.

```bash
curl -X POST 'http://127.0.0.1:8032/api/media?fit=cover' --data-binary @picture.png
```

AI assistants use `POST /mcp` instead, which needs a key → [mcp.md](mcp.md).

## 5. Music

| `POST /api/…` | Values |
|---|---|
| `music` | `mode` 1–4, `sensitivity` 0–100. The display listens |
| `music-level` | `scene` 1–5, `level` 1–7. One step |
| `music-bands` | `scene` 1–5, `bands`: eight heights 0–15. One step |

A step shows a moment; send them continuously. The display never confirms them.

## 6. Patterns, saved pictures and preferences

| `POST /api/…` | Values | Effect |
|---|---|---|
| `pattern-save` | `name` up to 30 characters, `data` | Replaces one of the same name |
| `pattern-delete` | `pattern`: its name | |
| `pattern-show` | `pattern` | Shows it and keeps it up to date |
| `pattern-preview` | `data` | `result`: `pixels`, and `boxes` with `[x, y, width, height]` of each element. Shows nothing |
| `pattern-sound` | `pattern`, `level` 0–1, `bands`: up to 64 values 0–1 | One step with sound |
| `saved` | In the address: `name` up to 40 characters, `kind` (`picture`, `drawing`). The body is the file | `result`: its id. Replaces one of the same name and kind |
| `saved-delete` | `id` | |
| `preferences` | `values`: object of texts or true/false; `null` removes one | Changed colour settings take effect at once |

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

### 6.2 File of a drawing

```json
{"width": 32, "height": 32, "duration": 200, "frames": ["…base64…"]}
```
