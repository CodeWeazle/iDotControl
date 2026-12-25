<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Operations

[← Documentation index](README.md) · [Getting started](getting-started.md) · [User guide](user-guide.md) · [Troubleshooting](troubleshooting.md)

**Last reviewed: 2026-12-25.**

Where things are stored, how to back them up, and what use in the home network means.

---

## 1. Where the settings lie

```
~/.config/idotcontrol/
├── settings.json      all settings, patterns, and the list of saved pictures
├── mcp-key            access key for AI assistants
└── pictures/          one file per saved picture or drawing
```

If the environment variable `XDG_CONFIG_HOME` is set, the folder `idotcontrol` lies there instead. The place is the same on
macOS and Linux. With `--simulate` nothing is read or written.

| Entry in `settings.json` | Content |
|---|---|
| `address` | The display used last. macOS gives every display an address that is only valid on that Mac |
| `clock` | The clock, pattern or system pages that continue after a restart; absent if something else was shown last |
| `preferences` | All choices made in the interface |
| `patterns` | Own patterns with their backgrounds |
| `saved` | Name, kind and file of every saved picture |

The file is written aside and then renamed, so a crash cannot leave half a file. If it cannot be read, iDotControl says so
and starts with the defaults. The next change then overwrites it, so **copy a damaged file first** if you want to repair it.

> Change the file by hand only while iDotControl is not running. It reads the file at the start and overwrites it later.

## 2. Backup and moving

Copy the folder `~/.config/idotcontrol`. The parts belong together: without `pictures/`, saved pictures are still listed but
cannot be opened. The backup contains the [access key](mcp.md#4-the-access-key), so keep it to yourself.

On another computer, put the folder in the same place and connect the display once through **Search**, because its address
can be a different one there. The slots inside the display are not part of the backup and cannot be read back.

## 3. Use in the home network

```bash
./start.sh --lan
```

prints the address for other devices. The computer has to stay on and within Bluetooth range of the display.

| | Without `--lan` | With `--lan` |
|---|---|---|
| Reachable from | this computer | every device in the home network |
| Password | none | **none** |
| Encryption | not necessary | **none** |

**What every device in the network can then do:** control the display, see, change and delete patterns and saved pictures,
and see the [system values](user-guide.md#system) of the computer. Use it only in networks whose users you trust.
Only [AI assistants](mcp.md) need a key.

**What stays refused in any case:**

- Requests from internet addresses. Do not forward the port in your router; behind some routers and proxies such requests can
  look like local ones.
- Requests that another web site makes through your browser. Every request must come from the page itself (`Origin`) and be
  addressed to this computer (`Host`).

**What does not work from other devices:** the microphone and the paste button, as browsers reserve both for encrypted pages.
`Ctrl/Cmd+V` still works.

## 4. Load on the computer

A display showing a clock pattern receives a picture only when something has changed, thus about once a second with seconds and
once a minute without. System values are measured about every two seconds while they are shown or their tab is open, and not
at all otherwise. Music is the most demanding: about ten pictures per second, calculated in the browser.

## 5. What this document does not cover

- **Starting automatically with the computer.** There is no prepared configuration for it, and it has not been tried. On macOS
  the permission for Bluetooth belongs to the application that starts the program, which such a setup would have to consider.
- **Several displays at the same time.** One running program controls one display.
