<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Messages from AI assistants

[← Documentation index](README.md) · [User guide](user-guide.md) · [Operations](operations.md) · [Troubleshooting](troubleshooting.md)

**Last reviewed: 2026-12-25.**

An AI assistant that works on a computer in your network can show a short message on the display when you ask it to, for
example "tell me on the display when the tests are done". Afterwards the display continues with what it showed before.

---

## 1. Setting it up

**On the computer that runs iDotControl:**

```bash
./start.sh --lan
```

and in a second terminal window, while it is running:

```bash
./start.sh --mcp-setup
```

This prints a complete command that contains the access key, and ends.

**On every computer whose assistant may send messages,** paste that command into a terminal, once:

```bash
claude mcp add --transport http --scope user idotcontrol http://NAME.local:8032/mcp --header "Authorization: Bearer KEY"
```

Then start Claude Code anew. `claude mcp list` shows whether the connection works.

Other programs that support MCP over HTTP need the same three things in their own settings: the address, the header
`Authorization`, and its value `Bearer KEY`. `--mcp-setup` prints them as well.

| | |
|---|---|
| Name not found | Names ending in `.local` do not work in every network. Use the short name or the numeric address that `--mcp-setup` prints. The numeric one stops working when the computer gets another address |
| Only on the same computer | `--lan` is not necessary; use `127.0.0.1` as the name |
| Assistants in a browser or phone app | They run on the internet and cannot reach your network |

## 2. What an assistant can do

| Tool | Values | Effect |
|---|---|---|
| `show_message` | `text` up to 200 characters; optionally `seconds` 2–60 (10) and `colour`, by default the one chosen in the interface | Shows the message |
| `get_status` | – | Says whether the display is connected and what it shows |

Nothing else is offered: no settings, no saved pictures. The description of the tool tells assistants to send a message only
when you have asked for one. That is an instruction, not a lock; Claude Code also asks for permission before it uses a tool
for the first time.

## 3. How a message is shown

- Short text fills the screen, longer text scrolls through completely at least once, even if that takes longer.
- Several messages follow each other. Up to five can wait, further ones are refused.
- If you choose something else in the interface meanwhile, the message ends at once and your choice stays.
- Music and live drawing pause during the message and then continue.
- Emoji are not supported.

| Shown before | Afterwards |
|---|---|
| System values, clocks, patterns, pictures, animations, text, effects, music | Continues |
| Countdown | Starts again with the time that is left; it keeps counting during the message |
| Stopwatch | Continues, but **the display stops it during the message**, so that time is missing |
| Slideshow stored on the display, content from the phone app, anything shown before iDotControl connected | **Cannot be brought back**, as the display does not say what it shows. The built-in clock appears |

### Controls in the Text tab

| Control | Effect |
|---|---|
| Colour of messages | Used for every message, unless you ask an assistant for another colour |
| Show the text above as a message | The same without an assistant, for 10 seconds; for trying it out |
| AI assistants with the access key may send messages | Switches the access off and on, at once and without a restart. The key stays valid |

## 4. The access key

It lies in `~/.config/idotcontrol/mcp-key`, readable only by you, and is created at the first start. The interface never shows
it. Claude Code stores its copy in the settings of the other computer.

**To replace it,** for example because a computer was given away: delete the file, restart iDotControl, and set up the
remaining computers again (`claude mcp remove --scope user idotcontrol` first).

> The key protects `/mcp` only. With `--lan` the interface itself stays open to every device in the network, and nothing is
> encrypted → [operations.md](operations.md#3-use-in-the-home-network).
