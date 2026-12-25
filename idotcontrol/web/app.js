"use strict";

const $ = (id) => document.getElementById(id);
const value = (id) => $(id).value;
const number = (id) => Number($(id).value);
const checked = (id) => $(id).checked;

const canvas = $("screen");
const context = canvas.getContext("2d");

let state = { connected: false, size: [32, 32], preview: null, showing: "Unknown", progress: null };
let tab = "Device";

// --- Server ---------------------------------------------------------------------------------------

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("iDotControl is not running any more. Please start it again.");
  }
  // The page is always read afresh from disk, so after an update it can be newer than the running program.
  const outdated = [404, 405].includes(response.status);
  const data = await response.json().catch(() => ({
    error: outdated
      ? "iDotControl was updated while it was running. Please quit it, start it again and reload this page."
      : `Unexpected answer (${response.status})`,
  }));
  if (!response.ok) throw new Error(data.error);
  return data;
}

// Everything that replaces the picture ends the music; these actions leave it running.
const KEEPS_MUSIC = /\/api\/(brightness|power|rotate|freeze|time|eco|scan|message|pattern-(save|delete|preview)|saved-delete|saved\?.*)$/;

async function post(path, options, fromMusic = false) {
  if (!fromMusic && !KEEPS_MUSIC.test(path)) stopMusic();
  try {
    const { result, state: next } = await request(path, { method: "POST", ...options });
    $("message").textContent = "";
    applyState(next);
    return { ok: true, result };
  } catch (error) {
    $("message").textContent = error.message;
    return { ok: false };
  }
}

const send = (action, body = {}, fromMusic = false) =>
  post(`/api/${action}`, { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }, fromMusic);

async function busy(button, work) {
  button.disabled = true;
  try {
    return await work();
  } finally {
    button.disabled = false;
  }
}

function applyState(next) {
  const resized = next.size.join() !== state.size.join();
  state = next;
  if (preferencesReady && state.revision !== revision) loadPreferences(false);
  if (resized) resetFrames();
  const size = state.size.join("×");
  $("status").textContent = state.connected
    ? `Connected: ${state.name}, ${size}, firmware ${state.firmware ?? "unknown"}${state.protected ? ", password protected" : ""}`
    : "Not connected";
  $("progress").classList.toggle("active", state.progress !== null);
  $("progress").value = state.progress ?? 0;
  render();
}

async function poll() {
  try {
    applyState(await request("/api/state"));
  } catch (error) {
    $("status").textContent = error.message;
  }
  setTimeout(poll, state.progress === null ? 1500 : 250);
}

// --- Large screen ---------------------------------------------------------------------------------

function toBytes(base64) {
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
}

function toBase64(bytes) {
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text);
}

// Tabs that show something of their own on the large screen instead of what is on the display.
const canvasSources = {
  Draw: {
    pixels: () => frames[current],
    caption: () => `Drawing: frame ${current + 1} of ${frames.length}`,
  },
};

function render() {
  const [columns, rows] = state.size;
  const stage = $("stage");
  // Whole device pixels per LED keep the grid even at every window size.
  const ratio = window.devicePixelRatio || 1;
  const cell = Math.max(1, Math.floor(Math.min(stage.clientWidth / columns, stage.clientHeight / rows) * ratio));
  if (canvas.width !== columns * cell || canvas.height !== rows * cell) {
    canvas.width = columns * cell;
    canvas.height = rows * cell;
    canvas.style.width = `${canvas.width / ratio}px`;
    canvas.style.height = `${canvas.height / ratio}px`;
  }
  const source = canvasSources[tab];
  const pixels = source ? source.pixels() : state.preview && toBytes(state.preview);
  canvas.classList.toggle("editing", Boolean(source));
  context.fillStyle = "#000";
  context.fillRect(0, 0, canvas.width, canvas.height);
  const gap = cell >= 6 ? Math.max(1, Math.round(cell / 12)) : 0;
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < columns; x++) {
      const at = (y * columns + x) * 3;
      const lit = pixels && (pixels[at] || pixels[at + 1] || pixels[at + 2]);
      context.fillStyle = lit ? `rgb(${pixels[at]},${pixels[at + 1]},${pixels[at + 2]})` : "#15181b";
      context.fillRect(x * cell, y * cell, cell - gap, cell - gap);
    }
  }
  source?.overlay?.(cell);
  if (source) $("caption").textContent = source.caption();
  else if (state.preview) $("caption").textContent = `On the display: ${state.showing}`;
  else if (state.showing === "Unknown") $("caption").textContent = "What the display shows is not known yet";
  else $("caption").textContent = `On the display: ${state.showing} (generated by the display, no preview)`;
}

new ResizeObserver(render).observe($("stage"));

// --- Tabs and general buttons ---------------------------------------------------------------------

function showTab(name) {
  tab = name;
  for (const form of document.querySelectorAll("form")) form.classList.toggle("active", form.dataset.tab === name);
  for (const button of $("tabs").children) button.setAttribute("aria-selected", button.textContent === name);
  render();
}

for (const form of document.querySelectorAll("form")) {
  const button = document.createElement("button");
  button.textContent = form.dataset.tab;
  button.setAttribute("role", "tab");
  button.onclick = () => showTab(form.dataset.tab);
  $("tabs").append(button);
  form.addEventListener("submit", (event) => event.preventDefault());
}

for (const button of document.querySelectorAll("[data-send]")) {
  button.onclick = () => busy(button, () => send(button.dataset.send, JSON.parse(button.dataset.body)));
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
}

function togglePanel() {
  const wide = document.body.classList.toggle("wide");
  $("hide").textContent = wide ? "Show panel" : "Hide panel";
}

$("fullscreen").onclick = toggleFullscreen;
$("hide").onclick = togglePanel;
document.addEventListener("keydown", (event) => {
  if (event.target.matches("input, textarea, select")) return;
  if ((event.metaKey || event.ctrlKey) && event.key === "z" && tab === "Draw") {
    event.preventDefault();
    undo();
  }
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key === "f") toggleFullscreen();
  if (event.key === "h") togglePanel();
});

// The same setting twice: at the top for quick access, and in the Device tab next to the colours.
for (const [id, other] of [["brightness", "day-brightness"], ["day-brightness", "brightness"]]) {
  $(id).oninput = () => { $(other).value = value(id); };
  $(id).onchange = () => send("brightness", { value: number(id) });
}
// iDotControl applies these as soon as they are saved, which happens after every change.
$("led-default").onclick = () => {
  for (const id of ["picture-contrast", "picture-colour", "led-red", "led-green", "led-blue"]) $(id).value = $(id).defaultValue;
};

// --- Device ---------------------------------------------------------------------------------------

$("scan").onclick = () => busy($("scan"), async () => {
  $("found").textContent = "Searching…";
  const { ok, result } = await send("scan");
  const nothing = state.connected
    ? "No other display found. The connected one does not show up in searches."
    : "No display found. Is it switched on, and is the phone app closed?";
  $("found").textContent = ok && !result.length ? nothing : "";
  for (const item of result ?? []) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `Connect to ${item.name}`;
    button.onclick = () => busy(button, () => send("connect", { address: item.address }));
    $("found").append(button);
  }
});
$("disconnect").onclick = () => send("disconnect");
$("eco-send").onclick = () =>
  send("eco", { on: checked("eco-on"), start: value("eco-start"), end: value("eco-end"), level: number("eco-level") });
$("reset").onclick = () => confirm("Restart the display? Its settings go back to their defaults.") && send("reset");

// --- Text -----------------------------------------------------------------------------------------

function showTextOptions() {
  for (const part of document.querySelectorAll("[data-kind]")) {
    part.classList.toggle("active", part.dataset.kind === value("text-kind"));
  }
}
$("text-kind").onchange = showTextOptions;
$("text-form").addEventListener("submit", (event) => {
  const device = value("text-kind") === "device";
  busy(event.submitter ?? $("text-form").querySelector(".primary"), () => send("text", {
    text: value("text"), kind: value("text-kind"), font: value("font"),
    colour: value("text-colour"), background: value("text-background"),
    height: number("text-height"), speed: number(device ? "device-speed" : "text-speed"),
    effect: number("text-effect"), colourMode: number("text-colour-mode"), large: checked("text-large"),
  }));
});

$("text-message").addEventListener("click", (event) =>
  busy(event.target, () => send("message", { text: value("text"), colour: value("message-colour") })));

// --- Pictures -------------------------------------------------------------------------------------

function sendFile(extra = {}) {
  const file = $("file").files[0];
  if (!file) {
    $("message").textContent = "Please choose a picture first";
    return;
  }
  const query = new URLSearchParams({ fit: value("fit"), pixelArt: checked("pixel-art"), ...extra });
  return post(`/api/media?${query}`, { headers: { "Content-Type": "application/octet-stream" }, body: file });
}

const NO_PICTURE = "There is no picture in the clipboard";

// Goes through the file input, so that fit and slot can still be changed afterwards.
function showFile(file) {
  const transfer = new DataTransfer();
  transfer.items.add(file);
  $("file").files = transfer.files;
  forgetPicture();
  showTab("Picture");
  return sendFile();
}

$("media-form").addEventListener("submit", () => busy($("media-form").querySelector(".primary"), () => sendFile()));
$("picture-adjust").onclick = () => showTab("Device");
$("store").onclick = () => busy($("store"), () => sendFile({ slot: number("slot") - 1, seconds: number("seconds") }));
$("clear-slot").onclick = () => send("delete-slots", { slots: [number("slot") - 1] });
$("clear-slots").onclick = () =>
  confirm("Delete everything stored in the 12 slots of the display?") && send("delete-slots", { slots: [...Array(12).keys()] });
document.addEventListener("dragover", (event) => event.preventDefault());
document.addEventListener("drop", (event) => {
  event.preventDefault();
  if (event.dataTransfer.files.length) showFile(event.dataTransfer.files[0]);
});
document.addEventListener("paste", (event) => {
  const file = [...event.clipboardData.files].find((each) => each.type.startsWith("image/"));
  if (file) {
    event.preventDefault();
    showFile(file);
  } else if (tab === "Picture" && !event.target.matches("input, textarea")) {
    $("message").textContent = NO_PICTURE;
  }
});
$("paste").onclick = () => busy($("paste"), async () => {
  let items;
  try {
    items = await navigator.clipboard.read();
  } catch {
    $("message").textContent = "The browser did not allow access to the clipboard. Please press Ctrl/Cmd+V instead.";
    return;
  }
  for (const item of items) {
    const type = item.types.find((each) => each.startsWith("image/"));
    if (type) return showFile(new File([await item.getType(type)], "clipboard", { type }));
  }
  $("message").textContent = NO_PICTURE;
});

// --- Drawing --------------------------------------------------------------------------------------

let frames = [];
let current = 0;
let history = [];
let tool = "pen";
let last = null;
let sending = false;
let pending = false;

function resetFrames() {
  frames = [new Uint8Array(state.size[0] * state.size[1] * 3)];
  current = 0;
  history = [];
  showFrames();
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
  current = index;
  history = [];
  showFrames();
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

const colourBytes = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));

function setPixel(x, y, colour) {
  const [width, height] = state.size;
  if (x >= 0 && y >= 0 && x < width && y < height) frames[current].set(colour, (y * width + x) * 3);
}

function stamp(x, y) {
  const colour = tool === "eraser" ? [0, 0, 0] : colourBytes(value("pen-colour"));
  const size = Math.min(8, Math.max(1, number("pen-size")));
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
  const pixels = frames[current];
  const read = (px, py) => pixels.slice((py * width + px) * 3, (py * width + px) * 3 + 3).join();
  const target = read(x, y);
  const colour = colourBytes(value("pen-colour"));
  if (target === colour.join()) return;
  const open = [[x, y]];
  while (open.length) {
    const [px, py] = open.pop();
    if (px < 0 || py < 0 || px >= width || py >= height || read(px, py) !== target) continue;
    setPixel(px, py, colour);
    open.push([px + 1, py], [px - 1, py], [px, py + 1], [px, py - 1]);
  }
}

function position(event) {
  const box = canvas.getBoundingClientRect();
  return {
    x: Math.floor(((event.clientX - box.left) / box.width) * state.size[0]),
    y: Math.floor(((event.clientY - box.top) / box.height) * state.size[1]),
  };
}

function remember() {
  history.push(frames[current].slice());
  if (history.length > 100) history.shift();
}

function selectTool(name) {
  tool = name;
  for (const button of $("tools").children) button.setAttribute("aria-pressed", button.dataset.tool === name);
}

canvas.addEventListener("pointerdown", (event) => {
  if (tab !== "Draw" || event.button !== 0) return;
  const at = position(event);
  if (tool === "pick") {
    const start = (at.y * state.size[0] + at.x) * 3;
    const colour = [...frames[current].slice(start, start + 3)];
    $("pen-colour").value = `#${colour.map((part) => part.toString(16).padStart(2, "0")).join("")}`;
    selectTool("pen");
    return;
  }
  remember();
  if (tool === "fill") {
    flood(at.x, at.y);
    showFrames();
  } else {
    canvas.setPointerCapture(event.pointerId);
    last = at;
    stamp(at.x, at.y);
    render();
  }
  pushLive();
});
canvas.addEventListener("pointermove", (event) => {
  if (!last) return;
  const at = position(event);
  if (at.x === last.x && at.y === last.y) return;
  line(last, at);
  last = at;
  render();
  pushLive();
});
for (const name of ["pointerup", "pointercancel"]) {
  canvas.addEventListener(name, () => {
    if (last) showFrames();
    last = null;
  });
}

function undo() {
  if (!history.length) return;
  frames[current] = history.pop();
  showFrames();
  pushLive();
}

for (const button of $("tools").children) button.onclick = () => selectTool(button.dataset.tool);
for (const colour of ["#ffffff", "#ff3b30", "#ff9500", "#ffe000", "#34c759", "#00d0ff", "#0060ff", "#af52de", "#ff5fa2"]) {
  const button = Object.assign(document.createElement("button"), { type: "button", title: colour });
  button.style.background = colour;
  button.onclick = () => { $("pen-colour").value = colour; };
  $("palette").append(button);
}
$("undo").onclick = undo;
$("clear").onclick = () => {
  remember();
  frames[current].fill(0);
  showFrames();
  pushLive();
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

// --- Clock, timer, effects ------------------------------------------------------------------------

// Standard colour of each clock style, by style number. Christmas tree, checkers, solid colour and alarm clock
// follow the original faces; no original colour is known for the others, which use the colour of the text tab.
const CLOCK_COLOURS = ["#ffb000", "#ff0000", "#ffaa00", "#0060ff", "#ffb000", "#ffa500", "#ffb000", "#ffb000"];
const clockKey = () => `clock-colour-${value("clock-style")}`;

function showClockColour() {
  $("clock-colour").value = clockChoices[clockKey()] ?? CLOCK_COLOURS[number("clock-style")];
}

$("clock-style").onchange = showClockColour;
$("clock-colour").onchange = () => { clockChoices[clockKey()] = value("clock-colour"); };
$("clock-standard").onclick = () => {
  delete clockChoices[clockKey()];
  showClockColour();
};
$("clock-form").addEventListener("submit", () => send("clock", {
  style: number("clock-style"), date: checked("clock-date"), hour24: checked("clock-24"), colour: value("clock-colour"),
}));
$("countdown-start").onclick = () => send("countdown", { mode: 1, minutes: number("minutes"), seconds: number("secs") });

const sendScore = () => send("scoreboard", { left: number("left"), right: number("right") });
$("left").onchange = $("right").onchange = sendScore;
for (const button of document.querySelectorAll("[data-score]")) {
  button.onclick = () => {
    const input = $(button.dataset.score);
    input.value = Math.min(999, Math.max(0, Number(input.value) + Number(button.dataset.step)));
    sendScore();
  };
}
$("score-reset").onclick = () => {
  $("left").value = $("right").value = 0;
  sendScore();
};

$("solid").onchange = () => send("colour", { colour: value("solid") });

function addEffectColour(colour) {
  if ($("effect-colours").children.length >= 7) return;
  $("effect-colours").append(Object.assign(document.createElement("input"), { type: "color", value: colour, ariaLabel: "Effect colour" }));
}
["#ff0000", "#ffd000", "#00c050", "#0060ff"].forEach(addEffectColour);
$("more").onclick = () => addEffectColour("#c000ff");
$("fewer").onclick = () => $("effect-colours").children.length > 2 && $("effect-colours").lastChild.remove();
$("effect-send").onclick = () => send("effect", {
  style: number("effect"), colours: [...$("effect-colours").children].map((input) => input.value),
});

// --- Remembering choices --------------------------------------------------------------------------
//
// iDotControl keeps the choices, so they survive a restart and are the same on every device.

const clockChoices = {}; // Only colours the user chose; all other styles use their standard colour.
let preferencesReady = false;
let revision = 0;
let stored = {};
let saveTimer = null;

// Left out: patterns, pictures and drawings are saved by name, files cannot be restored, microphones differ per device, the clock colour is kept per style.
const remembered = [...document.querySelectorAll("input[id], select[id], textarea[id]")].filter(
  (field) => field.type !== "file" && !["microphone", "clock-colour", "day-brightness", "picture-name", "drawing-name"].includes(field.id)
    && !field.closest("[data-tab=Patterns]"));

function currentChoices() {
  const choices = { tab, ...clockChoices };
  for (const field of remembered) {
    if (field.type === "checkbox") choices[field.id] = field.checked;
    else choices[field.id] = field.value !== "" && field.checkValidity() ? field.value : stored[field.id];
  }
  choices["effect-colours"] = [...$("effect-colours").children].map((input) => input.value).join();
  return choices;
}

function applyChoices(choices, first) {
  for (const field of remembered) {
    const choice = choices[field.id];
    if (choice === undefined) continue;
    if (field.type === "checkbox") field.checked = choice;
    else if (field === document.activeElement) continue; // Never change what is being typed.
    else if (field.tagName !== "SELECT" || [...field.options].some((option) => option.value === choice)) field.value = choice;
  }
  if (choices["effect-colours"]) {
    $("effect-colours").replaceChildren();
    choices["effect-colours"].split(",").forEach(addEffectColour);
  }
  for (const key of Object.keys(clockChoices)) delete clockChoices[key];
  for (const [key, choice] of Object.entries(choices)) if (key.startsWith("clock-colour-")) clockChoices[key] = choice;
  $("day-brightness").value = value("brightness");
  showClockColour();
  showTextOptions();
  // Another device may look at another tab.
  if (first && [...$("tabs").children].some((button) => button.textContent === choices.tab)) showTab(choices.tab);
}

async function loadPreferences(first) {
  // Own changes that are not saved yet are newer than anything the server knows.
  if (saveTimer) return;
  try {
    const answer = await request("/api/preferences");
    revision = answer.revision;
    stored = answer.values;
    applyChoices(stored, first);
    showPatterns(answer.patterns);
    showSaved(answer.saved);
    applySystemOrder();
  } catch (error) {
    $("message").textContent = error.message;
  }
}

async function savePreferences() {
  clearTimeout(saveTimer);
  saveTimer = null;
  const choices = currentChoices();
  const changes = {};
  for (const [key, choice] of Object.entries(choices)) if (choice !== undefined && choice !== stored[key]) changes[key] = choice;
  for (const key of Object.keys(stored)) if (key.startsWith("clock-colour-") && !(key in choices)) changes[key] = null;
  if (!Object.keys(changes).length) return;
  stored = Object.fromEntries(Object.entries({ ...stored, ...changes }).filter(([, choice]) => choice !== null));
  try {
    const answer = await request("/api/preferences", {
      method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ values: changes }),
    });
    // If more than our own change happened, the next status brings the rest.
    if (answer.state.revision === revision + 1) revision += 1;
  } catch (error) {
    $("message").textContent = `Your choice could not be saved: ${error.message}`;
  }
}

// Clicks count too, because many buttons change fields.
for (const name of ["change", "click"]) {
  document.addEventListener(name, () => {
    if (!preferencesReady) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(savePreferences, 300);
  });
}
window.addEventListener("pagehide", () => saveTimer && savePreferences());

// Takes over clock colours that are still kept in the browser.
function adoptOldColours() {
  for (const key of Object.keys(localStorage).filter((each) => /^clock-colour-[0-7]$/.test(each))) {
    clockChoices[key] ??= localStorage.getItem(key);
    localStorage.removeItem(key);
  }
  showClockColour();
}

// --- Start ----------------------------------------------------------------------------------------

async function start() {
  resetFrames();
  showTextOptions();
  showTab("Device");
  try {
    $("font").append(...(await request("/api/fonts")).map((name) => new Option(name)));
  } catch (error) {
    $("message").textContent = error.message;
  }
  await loadPreferences(true);
  adoptOldColours();
  preferencesReady = true;
  savePreferences();
  poll();
}

// Waits for the scripts after this one, which add buttons and the patterns.
window.addEventListener("load", start);
