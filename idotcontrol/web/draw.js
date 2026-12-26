"use strict";

// The Draw tab: the bar of tools beside the large screen, drawing, marked areas and animation frames.

let frames = [];
let current = 0;
let history = []; // Earlier states of the current frame, for undo.
let undone = [];
let tool = "pen";
let stroke = null; // What the pointer is doing while it is pressed.
let area = null; // The marked area. Once moved it has its own pixels, and base is the picture below it.
let clip = null; // The copied area.
let sending = false;
let pending = false;

// --- Frames ---------------------------------------------------------------------------------------

function setFrames(next, index = 0) {
  frames = next;
  current = index;
  history = [];
  undone = [];
  area = stroke = null;
  showFrames();
}

const emptyFrame = () => new Uint8Array(state.size[0] * state.size[1] * 3);

function resetFrames() {
  clip = null; // Positions and areas of another size make no sense.
  setFrames([emptyFrame()]);
}

function showFrames() {
  const [width, height] = state.size;
  $("frames").replaceChildren(...frames.map((pixels, index) => {
    const thumb = Object.assign(document.createElement("canvas"), { width, height, title: `Frame ${index + 1}` });
    thumb.classList.toggle("active", index === current);
    thumb.getContext("2d").putImageData(toImage(pixels), 0, 0);
    thumb.onclick = () => selectFrame(index);
    return thumb;
  }));
  render();
}

function toImage(pixels) {
  const image = new ImageData(...state.size);
  for (let i = 0; i < pixels.length / 3; i++) {
    image.data.set([pixels[i * 3], pixels[i * 3 + 1], pixels[i * 3 + 2], 255], i * 4);
  }
  return image;
}

function selectFrame(index) {
  setFrames(frames, index);
  pushLive();
}

// One request at a time: while it runs, only the newest state is remembered.
async function pushLive() {
  if (!checked("live") || !state.connected) return;
  if (sending) {
    pending = true;
    return;
  }
  sending = true;
  let ok = true;
  do {
    pending = false;
    ({ ok } = await send("draw", { pixels: toBase64(frames[current]) }));
  } while (pending && ok);
  sending = pending = false;
}

function frameChanged() {
  showFrames();
  pushLive();
}

// --- Undo -----------------------------------------------------------------------------------------

function remember() {
  history.push(frames[current].slice());
  if (history.length > 100) history.shift();
  undone = [];
}

function goBack(from, to) {
  if (!from.length || stroke) return;
  to.push(frames[current]);
  frames[current] = from.pop();
  area = null;
  frameChanged();
}
const undo = () => goBack(history, undone);
const redo = () => goBack(undone, history);

// --- Pixels ---------------------------------------------------------------------------------------

const BLACK = [0, 0, 0];
const colourBytes = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
const penColour = () => colourBytes(value("pen-colour"));
const penSize = () => Math.min(8, Math.max(1, number("pen-size")));

function setPixel(x, y, colour, pixels = frames[current]) {
  const [width, height] = state.size;
  if (x >= 0 && y >= 0 && x < width && y < height) pixels.set(colour, (y * width + x) * 3);
}

function getPixel(x, y, pixels = frames[current]) {
  const [width, height] = state.size;
  if (x < 0 || y < 0 || x >= width || y >= height) return BLACK;
  return pixels.slice((y * width + x) * 3, (y * width + x) * 3 + 3);
}

function stamp(x, y) {
  const colour = tool === "eraser" ? BLACK : penColour();
  const size = penSize();
  const start = Math.floor((size - 1) / 2);
  for (let dy = 0; dy < size; dy++) for (let dx = 0; dx < size; dx++) setPixel(x - start + dx, y - start + dy, colour);
}

function line(from, to) {
  const steps = Math.max(Math.abs(to.x - from.x), Math.abs(to.y - from.y), 1);
  for (let i = 0; i <= steps; i++) {
    stamp(Math.round(from.x + ((to.x - from.x) * i) / steps), Math.round(from.y + ((to.y - from.y) * i) / steps));
  }
}

function flood(x, y) {
  const [width, height] = state.size;
  const target = getPixel(x, y).join();
  const colour = penColour();
  if (target === colour.join()) return;
  const open = [[x, y]];
  while (open.length) {
    const [px, py] = open.pop();
    if (px < 0 || py < 0 || px >= width || py >= height || getPixel(px, py).join() !== target) continue;
    setPixel(px, py, colour);
    open.push([px + 1, py], [px - 1, py], [px, py + 1], [px, py - 1]);
  }
}

// --- Shapes ---------------------------------------------------------------------------------------

const boxOf = (a, b) => ({
  x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x) + 1, height: Math.abs(a.y - b.y) + 1,
});

function insideEllipse(x, y, { width, height }) {
  const corner = (x === 0 || x === width - 1) && (y === 0 || y === height - 1);
  if (corner && width > 2 && height > 2) return false; // Otherwise the smallest circle would be a square.
  return ((x + 0.5) / (width / 2) - 1) ** 2 + ((y + 0.5) / (height / 2) - 1) ** 2 <= 1;
}

// The outline is what remains when the inside is taken away as often as the pen is wide. This way it never
// grows beyond the area that was drawn.
function drawShape(box, filled) {
  const { width, height } = box;
  let inside = Array.from({ length: height }, (_, y) => Array.from({ length: width }, (_, x) => (
    tool === "rectangle" || insideEllipse(x, y, box))));
  const whole = inside;
  for (let step = 0; step < penSize(); step++) {
    const before = inside;
    inside = before.map((row, y) => row.map((_, x) => (
      row[x] && row[x - 1] && row[x + 1] && before[y - 1]?.[x] && before[y + 1]?.[x])));
  }
  const colour = penColour();
  whole.forEach((row, y) => row.forEach((lit, x) => {
    if (lit && (filled || !inside[y][x])) setPixel(box.x + x, box.y + y, colour);
  }));
}

// With Shift: squares, circles, and lines that are level, upright or diagonal.
function regular(from, to) {
  const [dx, dy] = [to.x - from.x, to.y - from.y];
  const length = Math.max(Math.abs(dx), Math.abs(dy));
  if (tool !== "line") return { x: from.x + (dx < 0 ? -length : length), y: from.y + (dy < 0 ? -length : length) };
  const angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * (Math.PI / 4);
  return { x: from.x + Math.round(Math.cos(angle)) * length, y: from.y + Math.round(Math.sin(angle)) * length };
}

// --- Marked areas ---------------------------------------------------------------------------------

const contains = (box, at) => at.x >= box.x && at.y >= box.y && at.x < box.x + box.width && at.y < box.y + box.height;

function eachPixel({ width, height }, work) {
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) work(x, y, (y * width + x) * 3);
}

function takeOut(box) {
  const pixels = new Uint8Array(box.width * box.height * 3);
  eachPixel(box, (x, y, at) => pixels.set(getPixel(box.x + x, box.y + y), at));
  return pixels;
}

function blacken(box, pixels) {
  eachPixel(box, (x, y) => setPixel(box.x + x, box.y + y, BLACK, pixels));
}

// From now on the area floats above the rest, so that moving it destroys nothing.
function lift() {
  if (area.pixels) return;
  area.pixels = takeOut(area);
  area.base = frames[current].slice();
  blacken(area, area.base);
}

function putDown() {
  frames[current] = area.base.slice();
  eachPixel(area, (x, y, at) => {
    const colour = area.pixels.slice(at, at + 3);
    if (colour.some(Boolean)) setPixel(area.x + x, area.y + y, colour); // Black is off, so it covers nothing.
  });
}

function moveArea(x, y) {
  lift();
  const [width, height] = state.size;
  area.x = Math.min(width - 1, Math.max(1 - area.width, x)); // Something always stays visible to be grabbed.
  area.y = Math.min(height - 1, Math.max(1 - area.height, y));
  putDown();
}

function copyArea() {
  const box = area ?? { x: 0, y: 0, width: state.size[0], height: state.size[1] };
  const { x, y, width, height } = box;
  clip = { x, y, width, height, pixels: box.pixels?.slice() ?? takeOut(box), from: current };
  // Replaces a picture that may still be in the clipboard, so that pasting brings this area.
  document.execCommand("copy");
  render();
}

function deleteArea() {
  if (!area) return;
  remember();
  if (area.pixels) frames[current] = area.base.slice();
  else blacken(area, frames[current]);
  area = null;
  frameChanged();
}

function cutArea() {
  if (!area) return;
  copyArea();
  clip.from = null;
  deleteArea();
}

function pasteArea() {
  if (!clip) return;
  remember();
  selectTool("select");
  const { x, y, width, height, pixels, from } = clip;
  area = { x, y, width, height, pixels: pixels.slice(), base: frames[current].slice() };
  // In the same frame it would lie exactly on the original and look as if nothing had happened.
  const step = from === current && width < state.size[0] ? 2 : 0;
  moveArea(x + step, y + step);
  frameChanged();
}

const TURNS = {
  "flip-x": (x, y, { width }) => [width - 1 - x, y],
  "flip-y": (x, y, { height }) => [x, height - 1 - y],
  rotate: (x, y, { height }) => [y, height - 1 - x],
};

// Changes the marked area, or the whole picture if there is none.
function turn(kind) {
  const whole = !area;
  remember();
  area ??= { x: 0, y: 0, width: state.size[0], height: state.size[1] };
  lift();
  const old = { ...area };
  if (kind === "rotate") {
    [area.width, area.height] = [old.height, old.width];
    area.x += Math.floor((old.width - old.height) / 2);
    area.y += Math.floor((old.height - old.width) / 2);
  }
  area.pixels = new Uint8Array(old.pixels.length);
  eachPixel(area, (x, y, at) => {
    const [fromX, fromY] = TURNS[kind](x, y, old);
    const source = (fromY * old.width + fromX) * 3;
    area.pixels.set(old.pixels.slice(source, source + 3), at);
  });
  putDown();
  if (whole) area = null;
  frameChanged();
}

// --- Pointer --------------------------------------------------------------------------------------

function position(event) {
  const box = canvas.getBoundingClientRect();
  return {
    x: Math.floor(((event.clientX - box.left) / box.width) * state.size[0]),
    y: Math.floor(((event.clientY - box.top) / box.height) * state.size[1]),
  };
}

const onScreen = ({ x, y }) => ({
  x: Math.min(state.size[0] - 1, Math.max(0, x)), y: Math.min(state.size[1] - 1, Math.max(0, y)),
});

// What a tool does when the pointer is pressed (start) and moved (move).
const freehand = {
  start(at) { remember(); stamp(at.x, at.y); },
  move(at) { line(stroke.last, at); },
};
const shape = {
  start(at, event) {
    remember();
    stroke.base = frames[current].slice();
    this.move(at, event);
  },
  move(at, event) {
    const to = event.shiftKey ? regular(stroke.from, at) : at;
    stroke.box = boxOf(stroke.from, to);
    frames[current] = stroke.base.slice();
    if (tool === "line") line(stroke.from, to);
    else drawShape(stroke.box, checked("shape-filled"));
  },
};
const ACTIONS = {
  pen: freehand,
  eraser: freehand,
  line: shape,
  rectangle: shape,
  ellipse: shape,
  fill: {
    start(at) { remember(); flood(at.x, at.y); },
  },
  pick: {
    start(at) {
      $("pen-colour").value = `#${[...getPixel(at.x, at.y)].map((part) => part.toString(16).padStart(2, "0")).join("")}`;
      selectTool("pen");
      stroke = null;
    },
  },
  select: {
    start(at) {
      if (area && contains(area, at)) stroke.grabbed = { x: area.x, y: area.y };
      else area = null;
    },
    move(at) {
      if (!stroke.grabbed) {
        area = boxOf(onScreen(stroke.from), onScreen(at));
        return;
      }
      if (!stroke.moved) remember();
      stroke.moved = true;
      moveArea(stroke.grabbed.x + at.x - stroke.from.x, stroke.grabbed.y + at.y - stroke.from.y);
    },
  },
};

canvas.addEventListener("pointerdown", (event) => {
  if (tab !== "Draw" || event.button !== 0 || stroke) return;
  canvas.setPointerCapture(event.pointerId);
  const at = position(event);
  stroke = { from: at, last: at, pointer: event.pointerId };
  ACTIONS[tool].start(at, event);
  render();
  if (tool !== "select") pushLive();
});
canvas.addEventListener("pointermove", (event) => {
  if (tab !== "Draw") return;
  const at = position(event);
  canvas.classList.toggle("movable", tool === "select" && Boolean(area) && contains(area, at));
  if (!stroke || stroke.pointer !== event.pointerId || (at.x === stroke.last.x && at.y === stroke.last.y)) return;
  ACTIONS[tool].move?.(at, event);
  stroke.last = at;
  render();
  if (tool !== "select" || stroke.moved) pushLive();
});
for (const name of ["pointerup", "pointercancel"]) {
  canvas.addEventListener(name, (event) => {
    if (stroke?.pointer !== event.pointerId) return;
    stroke = null;
    showFrames();
  });
}

function escape() {
  if (stroke?.base) {
    frames[current] = history.pop();
    stroke = null;
    pushLive();
  } else {
    area = null;
  }
  showFrames();
}

canvasSources.Draw = {
  pixels: () => frames[current],
  caption() {
    if (stroke?.box) return `${stroke.box.width}×${stroke.box.height}`;
    if (area) return `Area ${area.width}×${area.height}: drag it or use the arrow keys`;
    return `Drawing: frame ${current + 1} of ${frames.length}`;
  },
  overlay(cell) {
    updateTools();
    if (!area) return;
    // Black below white, so that the frame is visible on every colour.
    for (const [colour, dashes] of [["#000", []], ["#fff", [5, 5]]]) {
      context.strokeStyle = colour;
      context.setLineDash(dashes);
      context.lineWidth = 2;
      context.strokeRect(area.x * cell, area.y * cell, area.width * cell, area.height * cell);
    }
    context.setLineDash([]);
  },
};

// --- Bar of tools ---------------------------------------------------------------------------------

function selectTool(name) {
  tool = name;
  if (name !== "select") area = null;
  render();
}

// Name, shortcut, and the lines of the icon in a square of 24.
const TOOLS = {
  pen: ["Pen", "p", "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"],
  eraser: ["Eraser", "e", "M9 19l-5-5L14 4l6 6-9 9zM8 10l6 6M9 19h11"],
  fill: ["Fill a connected area", "b", "M5 12l7-7 7 7-7 7zM5 12h14M12 5L9 2M21 16v4"],
  pick: ["Pick a colour from the drawing", "i", "M4 20l1-4 8-8 3 3-8 8zM12 7l5 5M15 8l3-3 1 1-3 3"],
  line: ["Line (with Shift: level, upright or diagonal)", "l", "M5 19L19 5"],
  rectangle: ["Rectangle (with Shift: square)", "r", "M4 6h16v12H4z"],
  ellipse: ["Ellipse (with Shift: circle)", "o", "M12 5a8 7 0 1 0 0 14a8 7 0 1 0 0-14"],
  select: ["Mark an area to move, copy or turn it", "s", "M4 8V4h4M11 4h2M16 4h4v4M20 11v2M20 16v4h-4M13 20h-2M8 20H4v-4M4 13v-2"],
};
const EDITS = {
  undo: ["Undo (Ctrl/Cmd+Z)", undo, "M9 6L4 10l5 4M4 10h10a5 5 0 0 1 0 10h-3"],
  redo: ["Redo (Ctrl/Cmd+Shift+Z)", redo, "M15 6l5 4-5 4M20 10H10a5 5 0 0 0 0 10h3"],
  cut: ["Cut the marked area (Ctrl/Cmd+X)", cutArea, "M7 4l9 12M17 4L8 16M8 16a2.5 2.5 0 1 0-2 4a2.5 2.5 0 0 0 2-4M16 16a2.5 2.5 0 1 1 2 4a2.5 2.5 0 0 1-2-4"],
  copy: ["Copy the marked area, or everything (Ctrl/Cmd+C)", copyArea, "M9 9h11v11H9zM15 9V4H4v11h5"],
  paste: ["Paste (Ctrl/Cmd+V)", pasteArea, "M8 5H5v16h14V5h-3M8 3h8v4H8zM12 10v7M9 14l3 3 3-3"],
  rotate: ["Turn right by 90°", () => turn("rotate"), "M19 12a7 7 0 1 1-3-6M16 2v4h-4"],
  "flip-x": ["Mirror left and right", () => turn("flip-x"), "M12 3v18M9 7L3 17h6zM15 7l6 10h-6z"],
  "flip-y": ["Mirror top and bottom", () => turn("flip-y"), "M3 12h18M7 9l10-6v6zM7 15l10 6v-6z"],
};

function iconButton(parent, label, path, onclick) {
  const button = Object.assign(document.createElement("button"), { type: "button", title: label, onclick });
  button.setAttribute("aria-label", label);
  button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
  $(parent).append(button);
  return button;
}

const toolButtons = {};
for (const [name, [label, key, path]] of Object.entries(TOOLS)) {
  toolButtons[name] = iconButton("tools", `${label} – ${key.toUpperCase()}`, path, () => selectTool(name));
}
const editButtons = {};
for (const [name, [label, work, path]] of Object.entries(EDITS)) {
  editButtons[name] = iconButton("edits", label, path, () => work());
}

function updateTools() {
  for (const [name, button] of Object.entries(toolButtons)) button.setAttribute("aria-pressed", name === tool);
  editButtons.undo.disabled = !history.length;
  editButtons.redo.disabled = !undone.length;
  editButtons.cut.disabled = !area;
  editButtons.paste.disabled = !clip;
}

for (const colour of ["#ffffff", "#ff3b30", "#ff9500", "#ffe000", "#34c759", "#00d0ff", "#0060ff", "#af52de", "#ff5fa2"]) {
  const button = Object.assign(document.createElement("button"), { type: "button", title: colour });
  button.style.background = colour;
  button.onclick = () => { $("pen-colour").value = colour; };
  $("palette").append(button);
}

// --- Keyboard and clipboard -----------------------------------------------------------------------

const typing = (event) => event.target.matches?.("input:not([type=color], [type=checkbox]), textarea, select");
const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

function drawingKey(event) {
  const key = event.key.toLowerCase();
  if (event.metaKey || event.ctrlKey) {
    if (event.altKey) return null;
    if (key === "z") return event.shiftKey ? redo : undo;
    if (key === "y") return redo;
    if (key === "c" && !String(getSelection())) return copyArea;
    if (key === "x") return cutArea;
    if (key === "a") {
      return () => {
        selectTool("select");
        area = { x: 0, y: 0, width: state.size[0], height: state.size[1] };
        render();
      };
    }
    return null; // Pasting arrives as an event of its own.
  }
  if (event.altKey) return null;
  if (key === "escape") return escape;
  if (area && ["delete", "backspace"].includes(key)) return deleteArea;
  if (area && ARROWS[event.key]) {
    const [dx, dy] = ARROWS[event.key];
    return () => {
      remember();
      moveArea(area.x + dx, area.y + dy);
      frameChanged();
    };
  }
  const name = Object.keys(TOOLS).find((each) => TOOLS[each][1] === key);
  return name ? () => selectTool(name) : null;
}

document.addEventListener("keydown", (event) => {
  if (tab !== "Draw" || typing(event) || document.querySelector("dialog[open]")) return;
  const work = drawingKey(event);
  if (!work) return;
  event.preventDefault();
  if (!stroke || work === escape) work();
});
document.addEventListener("copy", (event) => {
  if (tab !== "Draw" || typing(event) || String(getSelection())) return;
  event.clipboardData.setData("text/plain", "iDotControl drawing");
  event.preventDefault();
});
document.addEventListener("paste", (event) => {
  if (tab === "Draw" && !typing(event) && !event.defaultPrevented) pasteArea();
});

// --- Panel ----------------------------------------------------------------------------------------

$("clear").onclick = () => {
  remember();
  frames[current].fill(0);
  area = null;
  frameChanged();
};
$("save-png").onclick = () => {
  const [width, height] = state.size;
  const picture = Object.assign(document.createElement("canvas"), { width, height });
  picture.getContext("2d").putImageData(toImage(frames[current]), 0, 0);
  Object.assign(document.createElement("a"), { href: picture.toDataURL(), download: "drawing.png" }).click();
};
$("send-drawing").onclick = () => busy($("send-drawing"), () => send("draw", { pixels: toBase64(frames[current]) }));
$("add-frame").onclick = () => {
  frames.splice(current + 1, 0, frames[current].slice());
  selectFrame(current + 1);
};
$("delete-frame").onclick = () => {
  if (frames.length === 1) return;
  frames.splice(current, 1);
  selectFrame(Math.min(current, frames.length - 1));
};
$("play").onclick = () =>
  busy($("play"), () => send("animation", { frames: frames.map(toBase64), duration: number("duration") }));
