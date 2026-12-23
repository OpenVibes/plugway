// Unplugged apps, kept for 30 days with their keys.
import * as api from "../api.js";
import { ask, button, failed, h, loading, run, toast } from "../ui.js";
import { loadApps } from "../store.js";
import { day } from "../format.js";
import { sock } from "../sock.js";

export function mount(root) {
  const body = h("div", {}, loading());
  root.append(h("h1", {}, "Trash"), h("p", { class: "lead" }, "Unplugged apps stay here for 30 days, key included."), body);

  async function load() {
    try {
      const { apps } = await api.get("/trash");
      body.replaceChildren(apps.length ? h("ul", { class: "rows" }, apps.map(row)) : h("p", { class: "empty" }, "The trash is empty."));
    } catch (error) {
      body.replaceChildren(failed(error, load));
    }
  }

  function row(app) {
    const back = button("Plug back in", () => run(back, async () => {
      await api.post(`/trash/${app.id}/restore`);
      toast(`${app.name} is plugged in again.`);
      await Promise.all([load(), loadApps()]);
    }), "small");
    return h("li", {}, h("div", { class: "trash-row" }, sock("disconnected", { size: 44, color: app.color }),
      h("div", {}, h("strong", {}, app.name), h("small", {}, `Unplugged on ${day(app.removed_at)}, gone for good on ${day(app.gone_at)}`)),
      back,
      button("Delete now…", async () => {
        const yes = await ask({ title: `Delete ${app.name} for good?`, text: "Its key and rules go with it. This can't be undone.", choices: [["yes", "Delete", "danger"]] });
        if (yes) await run(null, async () => { await api.del(`/trash/${app.id}`); await load(); });
      }, "small danger")));
  }

  load();
  return {};
}
