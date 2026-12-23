// Your standing instructions, the note per app, and beside them what an agent really gets.
import * as api from "../api.js";
import { button, failed, h, loading, run, section, toast } from "../ui.js";
import { currentProfile, follow, state } from "../store.js";
import { num, tokensOf, words } from "../format.js";
import { noteEditor } from "../appedit.js";

const OWN_LIMIT = 300; // more of your own words than this and Plugway refuses to save

export function mount(root) {
  let saved = "";
  let limit = 400;
  let seen = null;
  const own = h("p", { class: "dim", role: "status" });
  const area = h("textarea", { class: "editor", rows: 14, "aria-label": "Your standing instructions", placeholder: "For example: Ask before you delete anything. Answer in British English.", oninput: draw,
    onkeydown: (e) => { if ((e.metaKey || e.ctrlKey) && (e.key === "s" || e.key === "Enter")) { e.preventDefault(); if (!save.disabled) save.click(); } } });
  const save = button("Save", () => run(save, async () => {
    take(await api.put("/instructions", { text: area.value }));
    toast("Saved. Every agent gets them at its next start.");
    await loadPreview();
  }).then(draw), "primary");
  const undo = button("Discard changes", () => { area.value = saved; draw(); }, "link");
  const paper = h("div", {}, loading());
  const notes = h("div", { class: "notes" });
  const form = h("div", { hidden: true }, area, h("div", { class: "row" }, save, undo, own));
  const wait = loading();

  root.append(
    h("header", { class: "page-head" }, h("div", {}, h("h1", {}, "Instructions"),
      h("p", { class: "lead" }, "What every agent should know before it does anything for you."))),
    h("div", { class: "columns wide-right" },
      h("div", {}, wait, form, section("Notes per app", h("p", { class: "dim" }, "One line about an app, shown to agents next to its name."), notes)),
      h("section", { class: "stick" }, h("h2", {}, "What an agent reads"), paper)));

  function take(answer) {
    saved = answer.text;
    limit = answer.limit_words;
  }

  async function load() {
    try {
      const dirty = area.value !== saved;
      take(await api.get("/instructions"));
      if (!dirty) area.value = saved;
      wait.hidden = true;
      form.hidden = false;
      await loadPreview();
    } catch (error) {
      wait.replaceChildren(failed(error, load));
    }
  }

  async function loadPreview() {
    try {
      seen = await api.get(`/profiles/${currentProfile().id}/preview`);
      draw();
    } catch (error) {
      paper.replaceChildren(failed(error, loadPreview));
    }
  }

  function draw() {
    const dirty = area.value !== saved;
    const mine = words(area.value);
    save.disabled = !dirty || mine > OWN_LIMIT;
    undo.hidden = !dirty;
    own.textContent = `${num(mine)} of ${OWN_LIMIT} words of your own.`;
    own.classList.toggle("over-limit", mine > OWN_LIMIT);
    if (!seen) return;
    // The person's words come first, so a draft can be shown in their place before it is saved.
    const mineSaved = saved.trim();
    const starts = seen.instructions.startsWith(mineSaved);
    const text = dirty && starts ? `${area.value.trim()}${seen.instructions.slice(mineSaved.length)}`.trim() : seen.instructions;
    const total = words(text);
    paper.replaceChildren(
      h("p", {}, h("strong", {}, `${num(total)} of ${num(limit)} words`), `, about ${num(tokensOf(text))} tokens${dirty ? ". A draft, not saved yet." : "."}${total > limit ? " Notes and descriptions are shortened to fit; your own words never are." : ""}`),
      h("pre", { class: "paper", tabindex: "0" }, text));
  }

  const drawNotes = () => {
    if (notes.contains(document.activeElement)) return;
    notes.replaceChildren(...state.apps.map((a) => noteEditor(a, { heading: a.name })));
  };
  drawNotes();
  load();
  const off = follow({ settings: load, resync: load, apps: drawNotes, app: () => { drawNotes(); if (area.value === saved) loadPreview(); } });
  return { destroy: off };
}
