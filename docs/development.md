<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Development

[← Documentation index](README.md) · [Architecture](architecture.md) · [Extending](extending.md) · [Protocol notes](protocol-notes.md)

**Last reviewed: 2026-12-25.**

---

## 1. Setting up

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
```

## 2. Everyday commands

| Task | Command |
|---|---|
| Run without hardware | `./start.sh --simulate --port 8040` |
| All tests, no Bluetooth needed | `.venv/bin/python -m unittest` |
| One test file | `.venv/bin/python -m unittest tests.test_monitor` |
| Format and check | `.venv/bin/ruff format . && .venv/bin/ruff check .` |
| Check the syntax of a script | `node --check idotcontrol/web/app.js` |

Changes in `idotcontrol/web/` need a reload of the page, changes in Python a new start.

## 3. Tests

| File | Covers |
|---|---|
| `tests/test_protocol.py` | Commands, byte by byte |
| `tests/test_render.py` | Scaling, colours, text, GIF encoding |
| `tests/test_patterns.py` | Reading and drawing patterns |
| `tests/test_monitor.py` | System values, pages, sensors |
| `tests/test_system.py` | Settings file, date format |
| `tests/test_server.py` | The API, together with the simulated display |
| `tests/test_main.py` | Starting twice |
| `tests/test_web.py` | The scripts of the interface fit together and to the page |
| `tests/test_docs.py` | This documentation: header, navigation, links, completeness |

`SimulatedLink` in `link.py` answers like a display and records what it receives. `written` holds every packet, `uploads` every
complete picture.

GitHub runs all tests and the format check on Linux and macOS with every push to `main` and every pull request
(`.github/workflows/tests.yml`): on Linux with the oldest supported Python and the newest one, on macOS with the newest.

**The interface itself is not operated by any test in the repository.** Operate changed parts by hand with `--simulate`.

**The simulated display is no proof.** It accepts what the real one may ignore: the real display confirms music scenes that do
not exist. What was only simulated has to be described as such.

## 4. Rules

1. **Unknown, zero and absent are different answers.** Show "not available" or `--`, never an invented value.
2. Every change in behaviour comes with a test, and the test must have failed without the change.
3. Everything works on macOS and Linux.
4. Tests never touch real hardware or files outside a temporary folder.
5. The changelog says what changed and why.
6. British English in code, interface and documentation.

## 5. Checks on the real display

By hand. Take care with anything that deletes stored slots or resets the display. Enter the result in
[protocol-notes.md](protocol-notes.md), with date, firmware, and whether it was **seen** or only **acknowledged**.

## 6. Versions and releases

`main` always works: it only receives states that passed all tests. A release is a tag `vX.Y.Z` on `main`, with the changes listed in
the [changelog](../CHANGELOG.md).

The version follows [Semantic Versioning](https://semver.org), `MAJOR.MINOR.PATCH`:

| Part | Grows with | Example |
|---|---|---|
| `PATCH` | Corrections only | 0.1.0 → 0.1.1 |
| `MINOR` | New functions; before 1.0.0 also incompatible changes | 0.1.1 → 0.2.0 |
| `MAJOR` | Incompatible changes from 1.0.0 on, for example of stored settings or the HTTP API | 0.9.0 → 1.0.0 |

A leading 0 means that anything can still change.

## 7. Contributing

Please open an issue or a pull request against `main`. Accepted changes appear there with the next update.

Reports about other sizes, firmware versions, Linux and Macs with Apple processors are especially welcome: say what you **saw** on
the display, not only what the program reported. Contributions are published under the licence of the project, the
[GNU General Public License](../LICENSE), version 3 or later. Do not copy code from projects without a compatible licence;
facts about the protocol may be used with a reference.
