// What changed, by whom, with Undo.
import * as api from "../api.js";
import { button, failed, h, loading, run, toast } from "../ui.js";
import { appBySlug, follow, loadAll } from "../store.js";
import { clock } from "../format.js";

const VIA = { web: "on the web", phone: "on the phone", mcp: "through an agent", cli: "from the command line", plugway: "by itself" };

export function mount(root) {
  const list = h("ul", { class: "rows" });
  const body = h("div", {}, loading());
  const more = button("Show older", () => load(), "", { hidden: true });
  root.append(h("h1", {}, "Activity"), h("p", { class: "lead" }, "Every change, by you, an agent or Plugway itself."), body, more);
  const shown = new Map();
  let before = null;

  // A fresh load renews the newest rows and keeps the older ones already on the page.
  async function load(fresh = false) {
    try {
      const { items, next_before } = await api.get(`/activity${api.query({ before: fresh ? "" : before ?? "", limit: 50 })}`);
      for (const item of items) shown.set(item.id, item);
      if (!fresh || before === null) {
        before = next_before ?? "";
        more.hidden = !next_before;
      }
      list.replaceChildren(...[...shown.values()].sort((a, b) => b.id - a.id).map(row));
      body.replaceChildren(list.childElementCount ? list : h("p", { class: "empty" }, "Nothing has changed yet."));
    } catch (error) {
      body.replaceChildren(failed(error, () => load(true)));
    }
  }

  function row(item) {
    const undo = button("Undo", () => run(undo, async () => {
      const done = await api.post(`/activity/${item.id}/undo`);
      shown.set(item.id, done.item);
      toast("Undone.");
      await Promise.all([load(true), loadAll()]);
    }), "small");
    const app = appBySlug(item.app);
    return h("li", {}, h("div", { class: "row-plain changes" },
      h("span", { class: item.undone ? "undone" : "" }, item.text),
      h("span", { class: "side" }, item.undone ? h("span", { class: "dim" }, "Undone") : item.undoable && undo),
      h("small", {}, `${clock(item.at)} · ${item.who === "Plugway" ? "Plugway" : `${item.who} ${VIA[item.via] ?? ""}`}`, item.app && [" · ", app ? h("a", { href: `#/app/${app.slug}` }, app.name) : item.app])));
  }

  load(true);
  const fresh = () => load(true);
  // The server sends `settings` with every new line here.
  return { destroy: follow({ settings: fresh, resync: fresh }) };
}
