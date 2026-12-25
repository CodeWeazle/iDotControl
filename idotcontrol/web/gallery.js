"use strict";

// Saved pictures (Picture tab) and drawings (Draw tab). iDotControl keeps the files, so all devices see them.

let savedItems = [];
let savedDrawing = null; // The drawing as it was last saved or opened, to notice unsaved changes.

const drawingText = () => JSON.stringify({
  width: state.size[0], height: state.size[1], duration: number("duration"), frames: frames.map(toBase64),
});

const SHELVES = {
  picture: {
    title: "Picture",
    chosen: null,
    content() {
      const file = $("file").files[0];
      if (!file) $("message").textContent = "Please choose or paste a picture first";
      return file;
    },
    suggestion() {
      const name = $("file").files[0].name.replace(/\.[^.]*$/, "").slice(0, 40).trim();
      // Browsers call everything from the clipboard the same.
      return ["", "clipboard", "image"].includes(name) ? null : name;
    },
    open: (blob, item) => showFile(new File([blob], item.name)),
  },
  drawing: {
    title: "Drawing",
    chosen: null,
    content: drawingText,
    suggestion: () => null,
    mayOpen: () => !frames.some((pixels) => pixels.some(Boolean)) || drawingText() === savedDrawing
      || confirm("The current drawing is not saved. Discard it?"),
    async open(blob) {
      const drawing = JSON.parse(await blob.text());
      if ([drawing.width, drawing.height].join() !== state.size.join()) {
        throw new Error("This drawing was made for a display of another size");
      }
      frames = drawing.frames.map(toBytes);
      current = 0;
      history = [];
      $("duration").value = drawing.duration;
      savedDrawing = drawingText();
      showFrames();
      if (!state.connected) return;
      if (frames.length > 1) await send("animation", { frames: drawing.frames, duration: drawing.duration });
      else await send("draw", { pixels: drawing.frames[0] });
    },
  },
};

function choose(kind, item) {
  SHELVES[kind].chosen = item?.id ?? null;
  $(`${kind}-name`).value = item?.name ?? "";
  showSaved(savedItems);
}

// A new picture must not be saved over the one opened before.
const forgetPicture = () => choose("picture", null);
$("file").addEventListener("change", forgetPicture);

async function openSaved(kind, item) {
  const shelf = SHELVES[kind];
  if (shelf.mayOpen && !shelf.mayOpen()) return;
  try {
    const response = await fetch(`/api/saved/${item.id}`);
    if (!response.ok) throw new Error((await response.json()).error);
    const opened = shelf.open(await response.blob(), item);
    choose(kind, item);
    await opened;
  } catch (error) {
    $("message").textContent = error.message;
  }
}

function freeName(kind) {
  const used = savedItems.filter((item) => item.kind === kind).map((item) => item.name);
  let count = 1;
  while (used.includes(`${SHELVES[kind].title} ${count}`)) count++;
  return `${SHELVES[kind].title} ${count}`;
}

async function saveItem(kind) {
  const shelf = SHELVES[kind];
  const content = shelf.content();
  if (!content) return;
  const name = $(`${kind}-name`).value.trim() || shelf.suggestion() || freeName(kind);
  const existing = savedItems.find((item) => item.kind === kind && item.name === name);
  if (existing && existing.id !== shelf.chosen && !confirm(`${name} is already saved. Replace it?`)) return;
  const { ok, result } = await post(`/api/saved?${new URLSearchParams({ kind, name })}`, {
    headers: { "Content-Type": "application/octet-stream" }, body: content,
  });
  if (!ok) return;
  const item = { id: result, name, kind };
  savedItems = [...savedItems.filter((each) => each !== existing), item];
  if (kind === "drawing") savedDrawing = content;
  choose(kind, item);
}

async function deleteItem(kind) {
  const item = savedItems.find((each) => each.id === SHELVES[kind].chosen);
  if (!item || !confirm(`Delete ${item.name}?`)) return;
  const { ok } = await send("saved-delete", { id: item.id });
  if (!ok) return;
  savedItems = savedItems.filter((each) => each.id !== item.id);
  if (kind === "drawing") savedDrawing = null;
  choose(kind, null);
}

function showSaved(items) {
  savedItems = items;
  for (const [kind, shelf] of Object.entries(SHELVES)) {
    const mine = items.filter((item) => item.kind === kind).sort((a, b) => a.name.localeCompare(b.name));
    if (!mine.some((item) => item.id === shelf.chosen)) shelf.chosen = null;
    $(`saved-${kind}s`).replaceChildren(...mine.map((item) => {
      const button = Object.assign(document.createElement("button"), { type: "button", title: item.name });
      const image = Object.assign(document.createElement("img"), { src: `/api/saved/${item.id}/thumbnail`, alt: "" });
      const caption = Object.assign(document.createElement("span"), { textContent: item.name });
      button.append(image, caption);
      button.setAttribute("aria-pressed", item.id === shelf.chosen);
      button.onclick = () => openSaved(kind, item);
      return button;
    }));
    if (!mine.length) $(`saved-${kind}s`).textContent = "None saved yet";
    $(`${kind}-delete`).disabled = shelf.chosen === null;
  }
}

for (const kind of Object.keys(SHELVES)) {
  $(`${kind}-save`).onclick = () => busy($(`${kind}-save`), () => saveItem(kind));
  $(`${kind}-delete`).onclick = () => deleteItem(kind);
}
showSaved([]);
