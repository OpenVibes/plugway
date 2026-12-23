// Task sets: small boards of their own, each with its plugs and one big rocker.
import * as api from "../api.js";
import { ask, button, field, h, run, sheet, toast } from "../ui.js";
import { appBySlug, follow, loadSets, state } from "../store.js";
import { ago, minutes, STATE_NAMES, until } from "../format.js";
import { rocker } from "../rocker.js";
import { sock } from "../sock.js";

export function mount(root) {
  const list = h("div", { class: "sets" });
  const tray = h("div", { class: "tray" });
  const loose = h("section", { class: "part" }, h("h2", {}, "All your apps"),
    h("p", { class: "dim" }, "Drag one onto a set to add it, or drag a plug off a set to take it out. Edit does the same with tick boxes."), tray);
  root.append(
    h("header", { class: "page-head" }, h("div", {}, h("h1", {}, "Sets"),
      h("p", { class: "lead" }, "The apps one kind of work needs, switched on together.")),
    button("New set", () => editSet(null), "primary")),
    list, loose);

  const save = async (set, change) => {
    try {
      await api.patch(`/sets/${set.id}`, change);
      await loadSets();
    } catch (error) {
      toast(error.message, "bad");
    }
  };

  function plug(app, set) {
    return h("a", {
      class: "plug", href: `#/app/${app.slug}`, draggable: "true", title: `${app.name}: ${STATE_NAMES[app.state]}`,
      ondragstart: (e) => {
        e.dataTransfer.setData("text/plain", app.slug);
        e.dataTransfer.effectAllowed = "move";
        dragged = { slug: app.slug, set };
      },
      ondragend: () => {
        // Dropped on no set: a plug that came from one is pulled out.
        if (dragged?.set) save(dragged.set, { apps: dragged.set.apps.filter((s) => s !== app.slug) });
        dragged = null;
      },
    }, sock(app.state, { size: 52, color: app.color }), h("span", {}, app.name));
  }

  function card(set) {
    const words = h("p", { class: "dim" });
    const title = h("h2", {});
    const plugs = h("div", { class: "set-plugs" });
    const power = rocker({
      label: `${set.name}, power`, on: set.on, big: true,
      toggle: async (on) => {
        const answer = await api.post(`/sets/${set.id}/switch`, { on });
        power.set({ on: answer.set.on });
        await loadSets();
      },
    });
    const over = (on) => (e) => { if (dragged) { e.preventDefault(); el.classList.toggle("over", on); } };
    const el = h("section", {
      class: "set", "aria-label": set.name, ondragover: over(true), ondragenter: over(true),
      ondragleave: (e) => { if (!el.contains(e.relatedTarget)) el.classList.remove("over"); },
      ondrop: (e) => {
        e.preventDefault();
        el.classList.remove("over");
        const { slug, set: from } = dragged ?? {};
        dragged = null;
        if (!slug || from?.id === set.id || set.apps.includes(slug)) return;
        save(set, { apps: [...set.apps, slug] });
      },
    },
    h("div", { class: "set-head" }, title, words, button("Edit", () => editSet(set), "small")),
    plugs,
    h("div", { class: "set-power" }, power));
    let drawn = "";
    // The card itself stays, so a switch that is still being answered keeps its place.
    const update = (next) => {
      set = next;
      const apps = set.apps.map(appBySlug).filter(Boolean);
      title.textContent = set.name;
      words.textContent = setWords(set);
      el.setAttribute("aria-label", set.name);
      power.setAttribute("aria-label", `${set.name}, power`);
      power.set({ on: set.on });
      const now = JSON.stringify(apps.map((a) => [a.slug, a.name, a.color, a.state]));
      if (now === drawn) return;
      drawn = now;
      plugs.replaceChildren(...apps.map((a) => plug(a, set)));
      if (!apps.length) plugs.append(h("p", { class: "dim" }, "No apps yet. Drag one here."));
    };
    update(set);
    return { el, update };
  }

  let dragged = null;
  const cards = new Map();
  function draw() {
    for (const id of cards.keys()) if (!state.sets.some((s) => s.id === id)) cards.delete(id);
    for (const set of state.sets) {
      if (cards.has(set.id)) cards.get(set.id).update(set);
      else cards.set(set.id, card(set));
    }
    const els = state.sets.map((s) => cards.get(s.id).el);
    if (els.length !== list.children.length || els.some((el, i) => list.children[i] !== el)) list.replaceChildren(...els);
    if (!els.length) {
      list.replaceChildren(h("div", { class: "empty" }, h("p", {}, "No sets yet. Make one for each kind of work, like “Paper” or “Accounts”.")));
    }
    tray.replaceChildren(...state.apps.map((a) => plug(a, null)));
    loose.hidden = !state.apps.length || !state.sets.length;
  }

  const drawUnlessDragging = () => { if (!dragged) draw(); };
  draw();
  const minute = setInterval(drawUnlessDragging, 30000);
  const off = follow({ sets: drawUnlessDragging, app: drawUnlessDragging, apps: drawUnlessDragging });
  return { destroy() { off(); clearInterval(minute); } };
}

function setWords(set) {
  if (!set.on) return set.last_call_at ? `Off. Last used ${ago(set.last_call_at)}.` : "Off.";
  return set.ends_at ? `On. Switches itself off in ${until(set.ends_at)} if nothing calls it.` : "On.";
}

function editSet(set) {
  const name = h("input", { type: "text", required: true, maxlength: 40, value: set?.name ?? "", "data-focus": true });
  const idle = h("input", { type: "number", min: 5, max: 1440, value: set?.idle_minutes ?? 120, required: true });
  const picks = state.apps.map((app) => {
    const box = h("input", { type: "checkbox", checked: Boolean(set?.apps.includes(app.slug)), value: app.slug });
    return h("label", { class: "pick" }, box, sock(app.state, { size: 34, color: app.color }), h("span", {}, app.name));
  });
  const save = h("button", { class: "btn primary" }, set ? "Save" : "Make the set");
  const form = h("form", {
    class: "stack",
    onsubmit: (e) => {
      e.preventDefault();
      const apps = [...form.querySelectorAll(".pick input:checked")].map((i) => i.value);
      run(save, async () => {
        const body = { name: name.value.trim(), apps, idle_minutes: Number(idle.value) };
        await (set ? api.patch(`/sets/${set.id}`, body) : api.post("/sets", body));
        await loadSets();
        box.close();
      });
    },
  },
  field("Name", name),
  h("fieldset", { class: "picks" }, h("legend", {}, "Apps"), picks),
  field("Switches itself off after", h("span", { class: "unit" }, idle, "minutes without a call"), `Now ${minutes(Number(idle.value))}.`),
  h("div", { class: "row end" }, set && button("Delete the set…", remove, "danger push"), save));
  const box = sheet({ title: set ? `Edit ${set.name}` : "New set", body: form });

  async function remove() {
    if (!(await ask({ title: `Delete ${set.name}?`, text: "Its apps stay plugged in and go back to their own mode.", choices: [["yes", "Delete", "danger"]] }))) return;
    await run(null, async () => {
      await api.del(`/sets/${set.id}`);
      await loadSets();
      box.close();
    });
  }
}
