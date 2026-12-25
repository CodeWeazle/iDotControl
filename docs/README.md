<div align="center">
  <img src="images/magiccode-logo.svg" alt="MagicCode" height="80" style="margin-bottom: 20px;">
</div>

# Documentation — index

Every document of iDotControl, and **which question each one answers**.

![Four displays: a clock pattern, system values, a picture and a message](images/displays.png)

> **Not sure where to start?**
>
> | If you want to… | Read |
> |---|---|
> | get the display running for the first time | [getting-started.md](getting-started.md) |
> | know what a button does | [user-guide.md](user-guide.md) |
> | find out why something does not work | [troubleshooting.md](troubleshooting.md) |

---

## Using it

| Document | Answers |
|---|---|
| [getting-started.md](getting-started.md) | What is needed · the first start · connecting the display · all start options · updating and removing |
| [user-guide.md](user-guide.md) | Every tab in turn, with pictures · matching the colours · building a clock · choosing what the system pages show |
| [mcp.md](mcp.md) | Messages from AI assistants on the display: setting it up, the access key, what happens afterwards |
| [troubleshooting.md](troubleshooting.md) | Symptom, cause and remedy, ordered by where the problem shows |
| [operations.md](operations.md) | Where the settings lie and what is in them · backup and moving to another computer · use in the home network and what that exposes |

## Building on it

| Document | Answers |
|---|---|
| [extending.md](extending.md) | Writing a music scene · driving the display from a Python script · adding a system value, a pattern element or a whole function |
| [api-reference.md](api-reference.md) | Every address of the local HTTP API, its values and its answers |
| [architecture.md](architecture.md) | Which file is responsible for what · how a picture travels to the display · the decisions behind it and what they cost |
| [development.md](development.md) | Setting up, testing without hardware, and the rules a change has to meet |
| [protocol-notes.md](protocol-notes.md) | What was measured on a real display, how certain it is, and **what has never been tried** |

---

## House style for a page in this directory

Checked by `tests/test_docs.py` rather than by this paragraph:

1. **The logo header** comes first, before the `# ` heading. The path is `images/…` from here and `docs/images/…`
   from the project root; a wrong one is invisible in the Markdown source.
2. **The navigation line** follows directly under the heading, so that no page is a dead end.
3. **This index links to the page.** A document nothing links to is a document nobody finds.
4. **All links work**, including those to a section.

The language is British English. A fact stands in one document, others link to it. Content that can become outdated
carries the date of its last review.
