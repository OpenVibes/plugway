// Saving one change to an app, and the note editor that an app's page and Instructions share.
import * as api from "./api.js";
import { button, h, section, toast } from "./ui.js";
import { putApp } from "./store.js";

export async function patchApp(app, change) {
  try {
    putApp((await api.patch(`/apps/${app.slug}`, change)).app);
    return true;
  } catch (error) {
    toast(error.message, "bad");
    return false;
  }
}

export function noteEditor(app, { heading = "Your note for agents" } = {}) {
  const save = button("Save", async (e) => {
    const note = area.value.trim();
    save.disabled = true;
    if (await patchApp(app, { note })) {
      app = { ...app, note };
      toast("Saved. Agents read it from now on.");
    }
    e.target.disabled = false;
    dirty();
  }, "small primary");
  const area = h("textarea", {
    rows: 2, value: app.note, maxlength: 600, placeholder: "One or two sentences every agent should know before using it.",
    "aria-label": `Note for agents about ${app.name}`, oninput: dirty,
    onkeydown: (e) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) save.click();
      if (e.key === "Escape" && area.value !== app.note) {
        e.preventDefault();
        e.stopPropagation();
        area.value = app.note;
        dirty();
      }
    },
  });
  function dirty() { save.hidden = area.value.trim() === app.note; }
  dirty();
  return section(heading, h("div", { class: "note" }, area, save));
}
