// Import: what `plugway scan` found on each computer, and the commands to run there.
import * as api from "../api.js";
import { ask, button, codeBlock, failed, h, loading, run, toast } from "../ui.js";
import { follow, loadApps } from "../store.js";
import { ago, plural } from "../format.js";

const AGENTS = { "claude-code": "Claude Code", codex: "Codex", gemini: "Gemini CLI", antigravity: "Antigravity", opencode: "OpenCode" };
const STATES = { separate: "not connected to Plugway", mixed: "connected, with others beside it", plugged: "connected only to Plugway" };
const ENTRY = { plugged: "Already plugged in", plugway: "This is Plugway", unsupported: "Can't be plugged in", new: "" };

export function mount(root) {
  const list = h("div", {}, loading());
  const origin = location.origin;
  root.append(
    h("h1", {}, "Import"),
    h("p", { class: "lead" }, "Bring over the MCP servers your agents already use, keys included."),
    h("ol", { class: "how" },
      h("li", {}, h("p", {}, "On that computer, get the command line and sign in with a full key."),
        codeBlock(`mkdir -p ~/.local/bin && curl -fsSL ${origin}/cli.py -o ~/.local/bin/plugway && chmod +x ~/.local/bin/plugway`), codeBlock(`plugway login ${origin}`)),
      h("li", {}, h("p", {}, "Let it look. It reads the agents' settings and changes nothing."), codeBlock("plugway scan")),
      h("li", {}, h("p", {}, "Plug in what you want below, then point the agents at Plugway. ", h("code", {}, "plugway disconnect"), " puts everything back."), codeBlock("plugway connect --all"))),
    list);

  let drawn = "";

  // `apps` arrives often; drawing the same list again would only clear the ticks.
  async function load(fresh = true) {
    try {
      const { machines } = await api.get("/import");
      const now = JSON.stringify(machines);
      if (!fresh && now === drawn) return;
      drawn = now;
      list.replaceChildren(...machines.map(machine));
      if (!machines.length) list.replaceChildren(h("p", { class: "empty" }, "No computer has reported yet."));
    } catch (error) {
      list.replaceChildren(failed(error, () => load()));
    }
  }

  function machine(m) {
    const fresh = m.agents.some((a) => a.entries.some((e) => e.status === "new"));
    const add = h("button", { class: "btn primary" }, "Plug in the ticked ones");
    const count = () => {
      const n = form.querySelectorAll("input:checked").length;
      add.disabled = !n;
      add.textContent = n ? `Plug in ${n}` : "Plug in";
    };
    const form = h("form", {
      onchange: count,
      onsubmit: (e) => {
        e.preventDefault();
        const entries = [...form.querySelectorAll("input:checked")].map((i) => ({ agent: i.dataset.agent, name: i.value }));
        run(add, async () => {
          const { added, skipped } = await api.post(`/import/${m.id}/add`, { entries });
          if (added.length) toast(`Plugged in: ${added.map((a) => a.name).join(", ")}.`);
          for (const s of skipped) toast(`${s.name}: ${s.why}`, "bad");
          await Promise.all([load(), loadApps()]);
        });
      },
    },
    m.agents.map((a) => h("fieldset", { class: "found" },
      h("legend", {}, AGENTS[a.agent] ?? a.agent, h("small", {}, STATES[a.state] ?? a.state)),
      h("p", { class: "dim mono" }, a.path),
      h("ul", {}, a.entries.map((e) => entry(a.agent, e))),
      !a.entries.length && h("p", { class: "dim" }, "No MCP servers in it."))),
    fresh && h("div", { class: "row end" }, add));
    count();
    return h("section", { class: "part" }, h("div", { class: "col-head" }, h("h2", {}, m.name),
      h("span", { class: "dim" }, `${m.os}, ${plural(m.agents.length, "agent")}, looked at ${ago(m.seen_at)}`),
      button("Forget", async () => {
        if (await ask({ title: `Forget ${m.name}?`, text: "What it reported is deleted, keys included. Apps you plugged in stay.", choices: [["yes", "Forget", "danger"]] })) {
          await run(null, async () => { await api.del(`/import/${m.id}`); await load(); });
        }
      }, "small")), form);
  }

  function entry(agent, e) {
    const isNew = e.status === "new";
    return h("li", {}, h("label", { class: "found-row" },
      h("input", { type: "checkbox", value: e.name, "data-agent": agent, checked: false, disabled: !isNew, "aria-label": `${e.name} from ${AGENTS[agent] ?? agent}` }),
      h("strong", {}, e.name), h("code", {}, e.url || e.command),
      h("span", { class: "dim" }, isNew ? (e.has_key ? "Key found" : "No key") : ENTRY[e.status]),
      e.status === "unsupported" && e.why && h("small", {}, `${e.why[0].toUpperCase()}${e.why.slice(1).replace(/\.$/, "")}.`)));
  }

  load();
  const again = () => load(false);
  return { destroy: follow({ apps: again, settings: again, resync: again }) };
}
