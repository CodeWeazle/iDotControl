<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Protocol notes

[← Documentation index](README.md) · [Architecture](architecture.md) · [Extending](extending.md) · [Development](development.md)

General description: [PROTOCOL.md](https://github.com/arterialist/idotmatrix-protocol/blob/main/docs/PROTOCOL.md) and
[DEVICE-PROTOCOL.md](https://github.com/IOKernel/idotmatrix-api-client/blob/main/docs/DEVICE-PROTOCOL.md). This file
holds only own measurements and decisions where those two disagree.

## Measured on 2026-12-25

Display `IDM-…`, 32x32, firmware 4.15, macOS 12.7 with bleak 3.1. "Accepted" means acknowledged by the display;
what it looked like was not checked by eye.

- Device info: `09 00 01 80 04 0f 01 03 00`, so screen type 3 is 32x32.
- Largest write: 514 bytes. Pictures take about 0.55 s, a 19.5 KB GIF with 123 frames 1.8 s.
- Upload acknowledgements have the same form as on the 64x64: `05 00 <type> 00 <status>`. A complete 32x32 live
  frame is answered with status 1, a finished picture, GIF or text with status 3.
- Uploading immediately after connecting broke the connection in 2 of 6 attempts. With a pause of one second it
  worked in 22 of 22. The cause is unknown; `Display` waits and also repeats a broken upload once.
- A countdown start sent directly after a text upload got no acknowledgement within 1.5 s. Seen once.
- Accepted: clock style 3, effect 0, solid colour, scoreboard, stopwatch, countdown stop, music scenes 1 and 12.
- The stopwatch stands still while other content is shown, and continues from there with mode 3 (resume). Seen once, with a
  picture shown for ten seconds. No command is known that sets it to a certain time.
- Drawing mode `05 00 04 01 <n>`: 0 leaves, 1 enters and clears, 2 leaves and keeps the picture, 3 enters without clearing.
  With 0 the built-in clock flashes up until the next content arrives (seen). 2 and 3 come from the description
  in another project. 3 must not be used while a clock runs: it stays visible underneath (seen). With 2
  a scrolling message followed live pictures without a disturbance (seen once).
- A countdown started again with the remaining time after such an interruption shows the right time. Seen once.
- Music scenes: only 1 to 4 change the picture (seen). Higher numbers are acknowledged but ignored, so
  an acknowledgement does not prove that a scene exists. The protocol description says 1 to 12.
- The ten scenes of the phone app are something else: there the phone listens and streams sound data. Five follow the
  loudness, `06 00 00 02 <level 1-7> <scene 1-5>`; five show frequencies, `21 00 01 02 <scene 0-4>` and 16 heights,
  the second half mirroring the first. The formats come from
  [IDotMatrix-ESP32-Emulator](https://github.com/piggei/IDotMatrix-ESP32-Emulator) and
  [idotmatrix-ha](https://github.com/dallanwagz/idotmatrix-ha), which recorded the phone app. The display takes 23
  steps per second without dropping the connection and never acknowledges them. Heights above 12 were not in the
  recordings; 15 as the maximum is a guess.
- Live frames of 32x32 pixels, each confirmed as a whole: 5.8 per second when every packet is confirmed, 11.3 per
  second when not, with 114 of 114 frames confirmed. Hence live frames are sent without packet confirmation.
- The frequency packet has to be 33 bytes long, as its first byte says: the 21 bytes above plus 12 more, for which the
  start of the packet is repeated. With 21 bytes the display takes the missing 12 from whatever comes next. After an
  odd number of steps the next upload was therefore lost (8 of 8), after an even number it never was. With
  33 bytes it worked every time (12 of 12, 9 of them odd).
- With the date flag of the clock command the display alternates between time and date by itself (seen).
  None of the sources knows a command for the format of the date.
- Sending the picture that is already shown takes 0.3 s instead of 0.55 s.
- Pictures sent unchanged look washed out, darker middle tones visibly change that (seen). The assumed
  reason is that the LEDs follow the values directly, without the curve of a monitor; **not measured**. Hence the
  adjustable contrast in the Device tab.

## Where the sources disagree

| Subject | Used here | Alternative | Reason |
|---|---|---|---|
| Clock arguments | flags, red, green, blue; date `0x80`, 24 hours `0x40` | flags, date, temperature, weather | Tried on hardware by the client project |
| Night dimming | enabled first, then times | enabled after the times | Follows the client project; **not tried here** |
| Weekday | Monday is 1, Sunday 7 | Sunday is 0 | Follows the client project; **not tried here** |
| Status 2 during live frames | next chunk | out of memory | Tried on hardware by the client project |

## Not tried on the real display

Storing and deleting slots, night dimming, restart, rotation, freeze, screen on and off, brightness.
