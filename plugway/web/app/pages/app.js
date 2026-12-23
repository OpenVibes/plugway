// One app as a page of its own, for a link or a reload.
import { h, icon } from "../ui.js";
import { appBySlug } from "../store.js";
import { appView } from "../appview.js";

export function mount(root, at) {
  const slug = at.args[0];
  const back = h("a", { class: "back", href: "#/" }, icon("left", 16), "All sockets");
  if (!appBySlug(slug)) {
    root.append(back, h("h1", {}, "Not plugged in"), h("p", { class: "lead" }, "There is no app here by that name. It may be in the ", h("a", { href: "#/trash" }, "trash"), "."));
    return {};
  }
  const view = appView(slug);
  root.append(back, view.el);
  return { destroy: view.destroy };
}
