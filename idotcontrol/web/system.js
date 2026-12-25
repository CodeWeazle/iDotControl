"use strict";

// Values of the computer that runs iDotControl. It measures and draws them; this page chooses and shows them.

const systemBoxes = [...document.querySelectorAll("#system-values input")];
const metricOf = (box) => box.id.replace("system-", "");
let systemValues = {};

const showSystem = (metrics, perPage) => send("system", { metrics, perPage, seconds: number("system-seconds") });

// --- Order ----------------------------------------------------------------------------------------

const systemList = $("system-values");
const rowOf = (box) => box.closest("#system-values > div");
const boxesInOrder = () => [...systemList.querySelectorAll("input")];

function keepOrder() {
  $("system-order").value = boxesInOrder().map(metricOf).join();
  showSystemPages();
  // Like a change by hand, so that it is saved.
  $("system-order").dispatchEvent(new Event("change", { bubbles: true }));
}

// Values that a stored order does not know yet, for example after an update, stay at the end.
function applySystemOrder() {
  const names = value("system-order").split(",");
  const place = (box) => (names.includes(metricOf(box)) ? names.indexOf(metricOf(box)) : names.length);
  const sorted = [...systemBoxes].sort((one, other) => place(one) - place(other));
  // Moving rows takes the focus away, so only do it if something is different.
  if (sorted.some((box, index) => box !== boxesInOrder()[index])) systemList.append(...sorted.map(rowOf));
  showSystemPages();
}

function makeMovable(row, handle) {
  let moved = false;
  handle.onpointerdown = (event) => {
    if (event.button !== 0) return;
    handle.setPointerCapture(event.pointerId);
    row.classList.add("moving");
    moved = false;
  };
  handle.onpointermove = (event) => {
    if (!row.classList.contains("moving")) return;
    const middle = (each) => each.getBoundingClientRect().top + each.offsetHeight / 2;
    const others = [...systemList.children].filter((each) => each !== row);
    const next = others.find((each) => event.clientY < middle(each)) ?? null;
    if (next === row.nextElementSibling) return;
    // Moves the others around the row: moving the row itself would end the drag.
    while (row.nextElementSibling !== next) {
      const below = next === null || row.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING;
      if (below) row.before(row.nextElementSibling);
      else row.after(row.previousElementSibling);
    }
    moved = true;
    showSystemPages();
  };
  handle.onpointerup = handle.onpointercancel = () => {
    row.classList.remove("moving");
    if (moved) keepOrder();
    moved = false;
  };
  handle.onkeydown = (event) => {
    if (event.key === "ArrowUp" && row.previousElementSibling) row.after(row.previousElementSibling);
    else if (event.key === "ArrowDown" && row.nextElementSibling) row.before(row.nextElementSibling);
    else return;
    event.preventDefault();
    keepOrder();
  };
}

for (const box of systemBoxes) {
  const row = document.createElement("div");
  const label = box.closest("label");
  const name = label.textContent.trim();
  const handle = Object.assign(document.createElement("button"), { type: "button", textContent: "⠿", className: "handle" });
  handle.title = "Drag to change the order, or use the arrow keys";
  handle.setAttribute("aria-label", `Move ${name}`);
  const page = Object.assign(document.createElement("span"), { className: "page" });
  const only = Object.assign(document.createElement("button"), { type: "button", textContent: "Only" });
  only.title = "Show only this value as a bar chart, without changing pages";
  only.onclick = () => busy(only, () => showSystem([metricOf(box)], 1));
  label.replaceWith(row);
  row.append(handle, label, page, only);
  makeMovable(row, handle);
}

// --- Pages ----------------------------------------------------------------------------------------

function showSystemPages() {
  const perPage = number("system-per-page");
  let count = 0;
  for (const box of boxesInOrder()) {
    const shown = box.checked && systemValues[metricOf(box)];
    const page = shown ? Math.floor(count++ / perPage) + 1 : null;
    const badge = rowOf(box).querySelector(".page");
    badge.textContent = page ?? "";
    badge.title = page ? `On page ${page}` : "";
  }
  const pages = Math.ceil(count / perPage);
  $("system-pages").textContent = pages > 1
    ? `Your selection fills ${pages} pages that take turns.`
    : "Your selection fits on one page, so the display does not change pages.";
  $("system-pages").hidden = !count;
}

async function refreshSystem() {
  try {
    systemValues = (await request("/api/system")).values;
    for (const box of systemBoxes) {
      box.closest("label").querySelector("output").textContent = systemValues[metricOf(box)] ?? "not available";
    }
    showSystemPages();
  } catch (error) {
    $("message").textContent = error.message;
  }
}

document.querySelector("[data-tab=System]").addEventListener("change", showSystemPages);
$("system-show").onclick = () => busy($("system-show"), () =>
  showSystem(boxesInOrder().filter((box) => box.checked).map(metricOf), number("system-per-page")));

const systemColours = $("system-colours");
$("system-colours-open").onclick = () => systemColours.showModal();
$("system-colours-close").onclick = () => systemColours.close();
$("system-colours-standard").onclick = () => {
  for (const field of systemColours.querySelectorAll("input")) field.value = field.defaultValue;
};

setInterval(() => tab === "System" && !document.hidden && refreshSystem(), 3000);
