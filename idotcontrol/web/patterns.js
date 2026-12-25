"use strict";

// Editor for own patterns. iDotControl draws them; this page only edits the description and shows the result.

const FONT_NAMES = {
  small: "Small (3×5)", medium: "Medium (5×7)", large: "Large (6×10)", wide: "Wide (10×14)", huge: "Huge (9×15)",
};
const DIRECTION_NAMES = { up: "Up", down: "Down", left: "To the left", right: "To the right", centre: "From the centre" };
const ELEMENT_NAMES = {
  time: "Time", hours: "Hours", minutes: "Minutes", seconds: "Seconds", date: "Date", year: "Year", weekday: "Weekday",
  text: "Text", progress: "Seconds line", bars: "Music bars",
};
const isText = (element) => element.type !== "bars" && element.type !== "progress";

const label = (type, x, y, font, colour) => ({ type, x, y, font, colour });
const bars = (more) => ({
  type: "bars", x: 0, y: 0, width: 32, height: 32, count: 16, direction: "up", colour: "#00c050", colour2: "#ff2000", ...more,
});
const TEMPLATES = {
  "Large clock": [label("hours", 6, 0, "huge", "#ffb000"), label("minutes", 6, 16, "huge", "#00d0ff")],
  "Clock with date": [
    label("time", 3, 3, "medium", "#ffb000"), label("weekday", 1, 14, "small", "#34c759"),
    label("date", 13, 14, "small", "#ffffff"), label("year", 8, 22, "small", "#af52de"),
    { type: "progress", x: 0, y: 30, width: 32, height: 1, colour: "#ff3b30" },
  ],
  "Bars": [bars({})],
  "Mirrored bars": [bars({ direction: "centre", colour: "#0060ff", colour2: "#ff5fa2" })],
  "Bars with clock": [bars({ y: 10, height: 22, count: 8 }), label("time", 3, 1, "medium", "#ffffff")],
};

let savedPatterns = {};
let openedName = null;
let draft = { background: null, hour24: true, elements: [] };
let selected = -1;
let preview = null;
let previewRunning = false;
let previewAgain = false;
let dragging = null;

const newDraft = (elements = []) => ({ background: null, hour24: checked("clock-24"), elements: structuredClone(elements) });
const patternKind = (pattern) => (pattern.elements.some((element) => element.type === "bars") ? "music" : "clock");

// --- Large screen ---------------------------------------------------------------------------------

canvasSources.Patterns = {
  pixels: () => preview?.pixels,
  caption: () => "Preview of the pattern. Drag elements to move them.",
  overlay(cell) {
    const box = preview?.boxes[selected];
    if (!box) return;
    context.strokeStyle = "#fff";
    context.setLineDash([4, 4]);
    context.lineWidth = 2;
    context.strokeRect(box[0] * cell, box[1] * cell, box[2] * cell, box[3] * cell);
    context.setLineDash([]);
  },
};

// One request at a time; what changes meanwhile is drawn afterwards.
async function refreshPreview() {
  if (previewRunning) {
    previewAgain = true;
    return;
  }
  previewRunning = true;
  try {
    do {
      previewAgain = false;
      const { ok, result } = await send("pattern-preview", { data: draft });
      if (ok) {
        preview = { pixels: toBytes(result.pixels), boxes: result.boxes };
        if (tab === "Patterns") render();
      }
    } while (previewAgain);
  } finally {
    previewRunning = false;
  }
}
// Keeps the time and the made-up sound moving. After a mistake it waits, so that the message stays readable.
setInterval(() => tab === "Patterns" && !$("message").textContent && refreshPreview(), 500);

canvas.addEventListener("pointerdown", (event) => {
  if (tab !== "Patterns" || event.button !== 0 || !preview) return;
  const at = position(event);
  // The topmost element wins, which is the one drawn last.
  select(preview.boxes.findLastIndex(([x, y, width, height]) => (
    at.x >= x && at.y >= y && at.x < x + width && at.y < y + height)));
  if (!draft.elements[selected]) return;
  canvas.setPointerCapture(event.pointerId);
  const { x, y } = draft.elements[selected];
  dragging = { from: at, x, y };
});
canvas.addEventListener("pointermove", (event) => {
  if (!dragging) return;
  const at = position(event);
  const element = draft.elements[selected];
  const limit = (each) => Math.min(64, Math.max(-64, each));
  const [x, y] = [limit(dragging.x + at.x - dragging.from.x), limit(dragging.y + at.y - dragging.from.y)];
  if (x === element.x && y === element.y) return;
  Object.assign(element, { x, y });
  changed();
});
for (const name of ["pointerup", "pointercancel"]) canvas.addEventListener(name, () => { dragging = null; });

// --- Panel ----------------------------------------------------------------------------------------

function keepDraft() {
  localStorage.setItem("pattern-draft", JSON.stringify({ name: value("pattern-name"), openedName, draft }));
}

function changed() {
  keepDraft();
  $("message").textContent = "";
  showFields();
  refreshPreview();
}

function select(index) {
  selected = index;
  showElements();
  render();
}

function showElements() {
  $("pattern-elements").replaceChildren(...draft.elements.map((element, index) => {
    const button = Object.assign(document.createElement("button"), {
      type: "button", textContent: element.type === "text" && element.text ? `“${element.text}”` : ELEMENT_NAMES[element.type],
    });
    button.setAttribute("aria-pressed", index === selected);
    button.onclick = () => select(index);
    return button;
  }));
  buildFields();
}

// Inputs are rebuilt only when another element is selected, otherwise they would lose the focus while typing.
function buildFields() {
  const element = draft.elements[selected];
  $("element-fields").replaceChildren();
  $("element-actions").hidden = !element;
  if (!element) return;
  const add = (key, text, input) => {
    const wrapper = document.createElement("label");
    input.dataset.key = key;
    wrapper.append(text, input);
    $("element-fields").append(wrapper);
    input.addEventListener("input", () => {
      if (input.type === "number") {
        if (input.value === "" || !input.checkValidity()) return;
        element[key] = Number(input.value);
      } else element[key] = input.value;
      changed();
    });
  };
  const input = (type, more = {}) => Object.assign(document.createElement("input"), { type, ...more });
  const choice = (names) => {
    const list = document.createElement("select");
    list.append(...Object.entries(names).map(([key, name]) => new Option(name, key)));
    return list;
  };
  if (element.type === "text") add("text", "Text (A to Z, digits, : . / - % °)", input("text", { maxLength: 40 }));
  add("x", "From the left", input("number", { min: -64, max: 64 }));
  add("y", "From the top", input("number", { min: -64, max: 64 }));
  if (isText(element)) add("font", "Size", choice(FONT_NAMES));
  else {
    add("width", "Width", input("number", { min: 1, max: 64 }));
    add("height", "Height", input("number", { min: 1, max: 64 }));
  }
  if (element.type === "bars") {
    add("count", "Bars (1 follows the loudness)", input("number", { min: 1, max: 64 }));
    add("direction", "Direction", choice(DIRECTION_NAMES));
    add("colour", "Colour when quiet", input("color"));
    add("colour2", "Colour when loud", input("color"));
  } else add("colour", "Colour", input("color"));
  showFields();
}

function showFields() {
  const element = draft.elements[selected];
  for (const field of $("element-fields").querySelectorAll("[data-key]")) {
    if (field !== document.activeElement) field.value = element[field.dataset.key];
  }
  $("pattern-24").checked = draft.hour24;
}

function openDraft(name, pattern) {
  openedName = name || null;
  $("pattern-name").value = name;
  draft = structuredClone(pattern);
  select(-1);
  changed();
}

const sameAsSaved = (name) => JSON.stringify(savedPatterns[name]) === JSON.stringify(draft);

function mayReplace() {
  return !draft.elements.length || sameAsSaved(value("pattern-name").trim())
    || confirm("The changes to the current pattern are not saved. Discard them?");
}

$("element-type").append(...Object.entries(ELEMENT_NAMES).map(([key, name]) => new Option(name, key)));
$("element-add").onclick = () => {
  const type = value("element-type");
  if (type === "bars") draft.elements.push(bars({ y: 16, height: 16 }));
  else if (type === "progress") draft.elements.push({ type, x: 0, y: 31, width: 32, height: 1, colour: "#ffffff" });
  else draft.elements.push({ ...label(type, 1, 1, "medium", "#ffffff"), ...(type === "text" && { text: "HELLO" }) });
  select(draft.elements.length - 1);
  changed();
};
$("element-delete").onclick = () => {
  draft.elements.splice(selected, 1);
  select(-1);
  changed();
};
$("element-front").onclick = () => {
  draft.elements.push(...draft.elements.splice(selected, 1));
  select(draft.elements.length - 1);
  changed();
};

for (const [name, elements] of Object.entries(TEMPLATES)) {
  const button = Object.assign(document.createElement("button"), { type: "button", textContent: name });
  button.onclick = () => mayReplace() && openDraft("", newDraft(elements));
  $("templates").append(button);
}
$("pattern-new").onclick = () => mayReplace() && openDraft("", newDraft());
$("pattern-24").onchange = () => {
  draft.hour24 = checked("pattern-24");
  changed();
};
$("pattern-name").onchange = changed;

$("background-use").onclick = () => {
  draft.background = toBase64(frames[current]);
  changed();
};
$("background-edit").onclick = () => {
  // As a frame of its own, so that the current drawing is not lost.
  frames.push(draft.background ? toBytes(draft.background) : new Uint8Array(state.size[0] * state.size[1] * 3));
  current = frames.length - 1;
  history = [];
  $("live").checked = false;
  showFrames();
  showTab("Draw");
};
$("background-clear").onclick = () => {
  draft.background = null;
  changed();
};

async function savePattern() {
  const name = value("pattern-name").trim();
  if (name in savedPatterns && name !== openedName && !sameAsSaved(name)
      && !confirm(`There is already a pattern called ${name}. Replace it?`)) return null;
  const { ok } = await send("pattern-save", { name, data: draft });
  if (!ok) return null;
  openedName = name;
  keepDraft();
  showPatterns({ ...savedPatterns, [name]: structuredClone(draft) });
  return name;
}

$("pattern-save").onclick = () => busy($("pattern-save"), savePattern);
$("pattern-show").onclick = () => busy($("pattern-show"), async () => {
  const name = await savePattern();
  if (name) await playPattern(name, null);
});
$("pattern-delete").onclick = async () => {
  const name = value("pattern-name").trim();
  if (!(name in savedPatterns)) {
    $("message").textContent = "This pattern is not saved";
    return;
  }
  if (!confirm(`Delete the pattern ${name}?`)) return;
  const { ok } = await send("pattern-delete", { pattern: name });
  if (!ok) return;
  const { [name]: _, ...others } = savedPatterns;
  showPatterns(others);
  openDraft("", newDraft());
};

// --- Buttons for finished patterns ----------------------------------------------------------------

function playPattern(name, button) {
  if (patternKind(savedPatterns[name]) === "clock") return send("pattern-show", { pattern: name });
  const started = startMusic(button, (sound) => (
    send("pattern-sound", { pattern: name, level: sound.level, bands: sound.bands }, true)));
  if (music) music.pattern = name;
  return started;
}

function showPatterns(patterns) {
  savedPatterns = patterns;
  const names = Object.keys(patterns).sort((a, b) => a.localeCompare(b));
  const fill = (id, list, onclick, hint) => {
    $(id).replaceChildren(...list.map((name) => {
      const button = Object.assign(document.createElement("button"), { type: "button", textContent: name });
      button.onclick = () => onclick(name, button);
      return button;
    }));
    if (!list.length) $(id).textContent = hint;
  };
  for (const [id, kind] of [["pattern-clocks", "clock"], ["pattern-scenes", "music"]]) {
    const matching = names.filter((name) => patternKind(patterns[name]) === kind);
    fill(id, matching, playPattern, "None yet. Create one in the Patterns tab.");
  }
  for (const button of $("pattern-scenes").children) {
    button.dataset.pattern = button.textContent;
    button.setAttribute("aria-pressed", isPlaying(button.textContent));
  }
  fill("pattern-list", names, (name) => mayReplace() && openDraft(name, patterns[name]), "None saved yet");
}

showPatterns({});
draft = newDraft(TEMPLATES["Clock with date"]);
try {
  // Unsaved work survives closing the page.
  const kept = JSON.parse(localStorage.getItem("pattern-draft"));
  if (Array.isArray(kept?.draft?.elements)) {
    draft = kept.draft;
    openedName = kept.openedName;
    $("pattern-name").value = kept.name;
  }
} catch {
  // An unreadable draft is replaced by the template.
}
showElements();
$("pattern-24").checked = draft.hour24;
