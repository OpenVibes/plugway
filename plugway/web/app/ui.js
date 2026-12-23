// Small DOM helpers. Text from the server always goes in as text nodes; nothing here parses HTML.

import { ApiError } from "./api.js";

const PROPS = new Set(["checked", "disabled", "selected", "required", "value", "indeterminate", "readOnly"]);

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (PROPS.has(k)) continue;
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, children);
  for (const k of PROPS) if (attrs && attrs[k] !== undefined && attrs[k] !== null) el[k] = attrs[k];
  return el;
}

export function add(el, children) {
  for (const c of children.flat(4)) if (c !== null && c !== undefined && c !== false) el.append(c);
  return el;
}

export function s(tag, attrs, ...children) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs ?? {})) el.setAttribute(k, v);
  el.append(...children);
  return el;
}

const ICONS = {
  bell: ["M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15L6 16Z", "M10 21h4"],
  search: ["M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0", "m20 20-4-4"],
  person: ["M8 8a4 4 0 1 0 8 0a4 4 0 1 0-8 0", "M4.5 20a7.5 7.5 0 0 1 15 0"],
  x: ["M18 6 6 18M6 6l12 12"],
  left: ["m15 18-6-6 6-6"],
  right: ["m9 18 6-6-6-6"],
  down: ["m6 9 6 6 6-6"],
  pin: ["M9 4h6l-1 6 3 3v2H7v-2l3-3-1-6Z", "M12 15v6"],
  back: ["M4 9h10a5 5 0 0 1 0 10h-3", "m8 5-4 4 4 4"],
  copy: ["M9 9h11v11H9z", "M5 15H4V4h11v1"],
  check: ["m5 12 5 5L20 7"],
};

export function icon(name, px = 18) {
  return s("svg", {
    viewBox: "0 0 24 24", width: px, height: px, fill: "none", stroke: "currentColor", "stroke-width": "1.8",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
  }, ...ICONS[name].map((d) => s("path", { d })));
}

export const button = (label, onclick, kind = "", attrs = {}) =>
  h("button", { type: "button", class: `btn ${kind}`, onclick, ...attrs }, label);

// Runs an action from a button: the button waits, and a failure becomes a sentence on screen.
export async function run(target, action) {
  if (target) target.disabled = true;
  try {
    return await action();
  } catch (error) {
    if (!(error instanceof ApiError)) console.error(error);
    toast(error.message, "bad");
    return undefined;
  } finally {
    if (target) target.disabled = false;
  }
}

export function toast(text, tone = "") {
  const root = document.getElementById("toasts");
  const item = h("p", { class: `toast ${tone}` }, text);
  root.append(item);
  while (root.children.length > 3) root.firstChild.remove();
  // Shown again each time so that it lies above any dialog opened since.
  if (root.matches(":popover-open")) root.hidePopover();
  root.showPopover();
  setTimeout(() => {
    item.classList.add("leaving");
    setTimeout(() => {
      item.remove();
      if (!root.children.length && root.matches(":popover-open")) root.hidePopover();
    }, 200);
  }, Math.min(9000, 2600 + text.length * 45));
}

export async function copy(text, target) {
  let done = true;
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    done = copyOldWay(text, target);
  }
  if (!done) return toast("Copying didn't work here. Select the text and copy it by hand.", "bad");
  if (!target) return toast("Copied.");
  const before = target.dataset.label ??= target.textContent;
  target.textContent = "Copied";
  setTimeout(() => { target.textContent = before; }, 1400);
  return undefined;
}

// Plain-http pages (a home network address) have no clipboard API.
function copyOldWay(text, near) {
  const area = h("textarea", { class: "sr-only", readOnly: true, value: text });
  (near?.closest("dialog") ?? document.body).append(area);
  area.select();
  const done = document.execCommand("copy");
  area.remove();
  near?.focus();
  return done;
}

export const codeBlock = (text, label = "Copy") => {
  const btn = button(label, () => copy(text, btn), "small");
  return h("div", { class: "code" }, h("pre", { tabindex: "0" }, text), btn);
};

export function field(label, input, hint) {
  return h("label", { class: "field" }, h("span", { class: "field-label" }, label), input,
    hint && h("span", { class: "hint" }, hint));
}

export function select(options, value, onchange, attrs = {}) {
  const el = h("select", { ...attrs, onchange: () => onchange?.(el.value) },
    options.map(([v, label]) => h("option", { value: v }, label)));
  el.value = String(value ?? "");
  return el;
}

let radioGroups = 0;
export function segmented({ label, options, value, onchange, cls = "", disabled = false }) {
  const name = `seg${++radioGroups}`;
  const el = h("div", { class: `seg ${cls}`, role: "radiogroup", "aria-label": label },
    options.map(([v, text, detail]) => h("label", { "data-value": v },
      h("input", { type: "radio", name, value: v, checked: v === value, disabled, onchange: () => onchange(v) }),
      h("span", {}, text, detail && h("small", {}, detail)))));
  el.set = (v) => { for (const input of el.querySelectorAll("input")) input.checked = input.value === v; };
  return el;
}

export function tick(label, checked, onchange, attrs = {}) {
  const input = h("input", { type: "checkbox", checked, onchange: () => onchange?.(input.checked), ...attrs });
  return h("label", { class: "tick" }, input, h("span", {}, label));
}

export function sheet({ title, body, footer, wide = false, onclose }) {
  const dialog = h("dialog", { class: `sheet ${wide ? "wide" : ""}`, "aria-label": title });
  const close = () => dialog.close();
  dialog.append(
    h("header", {}, h("h2", {}, title),
      h("button", { type: "button", class: "plain", "aria-label": "Close", onclick: close }, icon("x"))),
    add(h("div", { class: "sheet-body" }), [body]),
  );
  if (footer) dialog.append(add(h("footer", {}), [footer]));
  dialog.addEventListener("close", () => {
    dialog.remove();
    onclose?.();
  });
  dialog.addEventListener("mousedown", (e) => { if (e.target === dialog) close(); });
  document.body.append(dialog);
  dialog.showModal();
  const first = dialog.querySelector("[data-focus]") ?? dialog.querySelector(".sheet-body :is(input, select, textarea, button, a), footer button");
  first?.focus();
  return { dialog, close };
}

export function ask({ title, text, choices }) {
  return new Promise((resolve) => {
    let answer = null;
    const box = sheet({
      title,
      body: [text].flat().map((t) => h("p", {}, t)),
      footer: [
        button("Cancel", () => box.close()),
        ...choices.map(([value, label, kind]) => button(label, () => { answer = value; box.close(); }, kind ?? "")),
      ],
      onclose: () => resolve(answer),
    });
  });
}

export const section = (title, ...children) => h("section", { class: "part" }, title && h("h2", {}, title), children);

export const loading = () => h("p", { class: "loading", role: "status" }, "Loading…");

export function failed(error, retry) {
  if (!(error instanceof ApiError)) console.error(error);
  return h("div", { class: "empty" }, h("p", {}, error.message), button("Try again", retry));
}

export function debounce(fn, wait = 200) {
  let timer = 0;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}
