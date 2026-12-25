<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Extending iDotControl

[← Documentation index](README.md) · [Architecture](architecture.md) · [API reference](api-reference.md) · [Development](development.md)

**Last reviewed: 2026-12-25.**

Ordered by effort. For own clocks and simple music bars nothing has to be programmed at all: use the
[Patterns](user-guide.md#patterns) tab.

---

## 1. An own music scene

Add an entry to the list in `idotcontrol/web/scenes.js` and reload the page. A button appears in the Music tab. This is a
complete scene, a bar that grows with the loudness:

```js
{
  name: "Bar",
  draw(pen, sound, { width, height }) {
    clearScreen(pen, width, height);
    pen.fillStyle = sound.beat ? "#ffffff" : "#ff8800";
    pen.fillRect(0, 0, Math.round(sound.level * width), height);
  },
},
```

`draw` is called about eleven times per second with:

| Value | Meaning |
|---|---|
| `pen` | 2D context of a canvas exactly as large as the display. It keeps its picture between calls |
| `sound.level` | Loudness from 0 to 1 |
| `sound.bands` | Loudness of each frequency from 0 to 1, low to high, one per column of the display |
| `sound.beat` | `true` when the loudness jumps |
| `sound.time` | Seconds since the scene started |
| `{ width, height }` | Size of the display |
| `memory` | An empty object as fourth value, for whatever the scene wants to keep between calls |

Use whole numbers and `fillRect()`, as lines and curves become blurred at this size. An error in a scene stops it and appears
in the interface.

## 2. A script of your own

`Display` can be used without the interface. End iDotControl first, since the display accepts one connection only. Save this
as `sky.py` in the project folder and run it with `.venv/bin/python sky.py`:

```python
import asyncio

from PIL import Image

from idotcontrol.display import Display
from idotcontrol.link import BleLink


async def main():
    display = Display(BleLink())
    found = await display.scan()
    await display.connect(found[0].address)
    await display.draw(Image.new("RGB", display.size, (0, 0, 80)))
    await display.disconnect()


asyncio.run(main())
```

| Method | Use |
|---|---|
| `draw(image)` | The fastest way to change the picture, about eleven times per second |
| `show_frames(frames)` | A picture or animation that the display then plays by itself |
| `show_frames(frames, slot, seconds)` | Stores it in slot 0 to 11 of the display instead |
| `send(command)` | A short command from `protocol.py`, for example `protocol.brightness(80)` |

Pictures must have exactly `display.size`; `render.fit_image()` scales any picture. The colour settings of the interface do not
apply to a script unless it sets `display.correction = render.Correction(contrast=60, colour=20)`.

If iDotControl is to keep running, a script can use its [HTTP API](api-reference.md) instead.

## 3. A further system value

1. `idotcontrol/monitor.py`: return it from `Monitor._measure()` as a `Reading`, or as `None` where the computer does not
   provide it. **Never return a zero for an unknown value.**
2. In the same file, add its name for the display to `LABELS`. Name and longest value must fit into 32 pixels together;
   `test_longest_texts_do_not_touch_their_labels` checks this.
3. `idotcontrol/web/index.html`: add a line with the id `system-…` to the list in the System tab.

Order, pages, chart and colours then work without further changes.

## 4. A further element for patterns

1. `idotcontrol/patterns.py`: add the type to `TEXT_ELEMENTS` and its content to `_text()`. Elements that are not text also
   need their own reading in `_element()` and drawing in `render()`.
2. `idotcontrol/web/patterns.js`: add its name to `ELEMENT_NAMES`.

Text can only use characters that exist in `idotcontrol/pixelfont.py`. A new one is needed in both sizes, small and medium.

## 5. A whole new function

1. **Command.** If the display needs a new one, add a pure function to `protocol.py` that checks its values and returns bytes.
   Record in [protocol-notes.md](protocol-notes.md) where the knowledge comes from and how certain it is.
2. **Action.** Add a method to `Controller` in `server.py` and enter it in `self.actions`. It is then available as
   `POST /api/<name>`. Decide two things:
   - Does the clock keep running meanwhile? Then add the name to `KEEPS_CLOCK`, and to `KEEPS_MUSIC` in `app.js`.
   - Does the content keep changing? Then use `_start_live()`, and add the name to `RESUMED` if it should continue after a
     restart.
3. **Interface.** Add a `<form data-tab="…">` to `index.html`; its tab appears by itself. Fields with an `id` are remembered by
   themselves. A button with `data-send` and `data-body` needs no JavaScript.
4. **Test and documentation.** A test with `SimulatedLink`, a line in [api-reference.md](api-reference.md), which a test
   demands, and an entry in the changelog.
