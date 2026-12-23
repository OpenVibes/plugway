// Everything about one app. The same view fills the opened socket and the page #/app/<slug>.
import * as api from "./api.js";
import { button, failed, h, icon, loading, run, section, segmented, toast, ask } from "./ui.js";
import { appBySlug, follow, loadApps, on, putApp } from "./store.js";
import { num, plural, stateSentence, tokensOf } from "./format.js";
import { noteEditor, patchApp } from "./appedit.js";
import { sock } from "./sock.js";
import { appRocker, setMode, sleepNow, wakeNow } from "./power.js";
import { markdown } from "./md.js";
import { appTools } from "./apptools.js";
import { connection } from "./appconn.js";
import { callList } from "./calls.js";

const MODES = [
  ["always", "Always on", "Runs all the time and answers at once."],
  ["on_demand", "On demand", "Off until an agent needs it, off again when it's quiet."],
  ["off", "Off", "Its server stays stopped. Agents are told so."],
];

export function appView(slug, { onclose = null, onstep = null } = {}) {
  let app = appBySlug(slug);
  const face = sock(app.state, { size: 92, color: app.color, blinks: true });
  const title = h("h1", {});
  const about = h("p", { class: "lead" });
  const sentence = h("p", { class: "state-line", role: "status" });
  const power = appRocker(app, { big: true });
  const modes = segmented({ label: "When its server runs", options: MODES, value: app.mode, cls: "modes", onchange: changeMode });
  const fixed = h("p", { class: "dim" }, "Its server runs all the time. Plugway can only let it sleep when it's linked to a power unit, under Connection.");
  const demand = h("div", { class: "demand" });
  const rest = h("div", {}, loading());
  const live = [];

  const el = h("article", { class: "app-view" },
    h("header", { class: "app-head" },
      face,
      h("div", { class: "app-title", "data-line": true }, title, about),
      power,
      onclose && h("div", { class: "app-nav" },
        h("button", { type: "button", class: "plain", "aria-label": "Previous app", onclick: () => onstep(-1) }, icon("left")),
        h("button", { type: "button", class: "plain", "aria-label": "Next app", onclick: () => onstep(1) }, icon("right")),
        h("button", { type: "button", class: "plain", "aria-label": "Close", onclick: onclose }, icon("x")))),
    h("div", { class: "part", "data-line": true }, sentence, modes, fixed, demand),
    h("div", { "data-line": true }, rest));

  if (onstep) {
    el.tabIndex = -1;
    el.addEventListener("keydown", (e) => {
      const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!by || e.target.closest("input, textarea, select, pre")) return;
      e.preventDefault();
      onstep(by);
    });
  }

  function draw() {
    title.textContent = app.name;
    about.textContent = app.about;
    face.dataset.state = app.state;
    sentence.textContent = stateSentence(app);
    sentence.dataset.state = app.state;
    power.update(app);
    modes.set(app.mode);
    const given = app.mode !== "disconnected";
    modes.hidden = !given || !app.power.can;
    fixed.hidden = !given || app.power.can;
    drawDemand();
  }

  async function changeMode(mode) {
    try {
      const done = await setMode(app, mode);
      if (!done) modes.set(app.mode);
    } catch (error) {
      modes.set(app.mode);
      toast(error.message, "bad");
    }
  }

  function drawDemand() {
    const awake = app.state !== "asleep";
    const key = app.mode === "on_demand" ? `${app.wake_rule}/${app.idle_minutes}/${awake}` : "";
    demand.hidden = !key;
    if (!key || demand.dataset.key === key) return;
    demand.dataset.key = key;
    const save = (change) => patchApp(app, change).then((ok) => { if (!ok) { demand.dataset.key = ""; drawDemand(); } });
    demand.replaceChildren(
      h("div", { class: "line" }, h("span", {}, "When an agent needs it"),
        segmented({
          label: "When an agent needs it", value: app.wake_rule,
          options: [["auto", "It wakes by itself"], ["ask", "Ask me first"]], onchange: (wake_rule) => save({ wake_rule }),
        })),
      h("label", { class: "line" }, h("span", {}, "Falls asleep after"),
        h("span", { class: "unit" }, h("input", {
          type: "number", min: 1, max: 1440, value: app.idle_minutes, inputmode: "numeric",
          onchange: (e) => { if (e.target.reportValidity()) save({ idle_minutes: Number(e.target.value) }); },
        }), "quiet minutes")),
      h("div", { class: "line" }, h("span", {}, "Right now"),
        button(awake ? "Let it sleep" : "Wake it", (e) => run(e.currentTarget, () => (awake ? sleepNow(app) : wakeNow(app))), "small")));
  }

  async function load() {
    try {
      const answer = await api.get(`/apps/${encodeURIComponent(slug)}`);
      app = answer.app;
      draw();
      drawRest(answer);
    } catch (error) {
      rest.replaceChildren(failed(error, load));
    }
  }

  function drawRest({ guide, tools }) {
    live.splice(0).forEach((end) => end());
    const list = appTools(app, tools);
    const link = connection(app, (next) => { app = next; });
    const calls = callList({ app: app.slug, limit: 8, short: true });
    live.push(list.destroy, link.destroy, calls.destroy);
    rest.replaceChildren(
      noteEditor(app),
      section("Tools", list.el),
      section("What it costs", ...costs(app)),
      section("Connection", link.el),
      section("The app's own instructions", guide.trim()
        ? h("details", {}, h("summary", {}, `Read them (${plural(tokensOf(guide), "token")}, only loaded when an agent asks)`), markdown(guide))
        : h("p", { class: "dim" }, "It has none.")),
      section("Last calls", calls.el),
      h("div", { class: "row part" },
        button("Refresh its tools", (e) => run(e.currentTarget, refresh)),
        button("Unplug…", unplug, "danger")));
  }

  async function refresh() {
    const { app: next, added, removed } = await api.post(`/apps/${app.slug}/refresh`);
    putApp(next);
    const news = [added.length && `New: ${added.join(", ")}.`, removed.length && `Gone: ${removed.join(", ")}.`].filter(Boolean);
    toast(news.join(" ") || `${plural(next.tools, "tool")}, the same as before.`);
    await load();
  }

  async function unplug() {
    const yes = await ask({
      title: `Unplug ${app.name}?`,
      text: "Agents lose it at once. It stays in the trash for 30 days, key included, and can be plugged back in from there.",
      choices: [["yes", "Unplug", "danger"]],
    });
    if (!yes) return;
    await run(null, async () => {
      await api.del(`/apps/${app.slug}`);
      toast(`${app.name} is unplugged.`);
      if (onclose) onclose();
      else location.hash = "#/";
      await loadApps();
    });
  }

  const off = follow({ app(next) { if (next.id === app.id) { app = next; draw(); } } });
  const minute = setInterval(draw, 15000);
  const offResync = on("resync", load);
  draw();
  load();
  return {
    el, sock: face, name: app.name,
    destroy() { off(); offResync(); clearInterval(minute); live.forEach((end) => end()); },
  };
}

function costs(app) {
  const line = tokensOf(`- ${app.slug} (asleep, wakes when called, ${app.tools} tools): ${app.about}${app.note ? ` Note: ${app.note}` : ""}`);
  const share = Math.max(0.6, (line / Math.max(1, app.tokens_direct)) * 100);
  return [
    h("div", { class: "compare" },
      h("span", {}, "Loaded directly"), h("span", { class: "bar-line" }, h("i", { style: "width:100%" })), h("b", {}, num(app.tokens_direct)),
      h("span", {}, "Through Plugway"), h("span", { class: "bar-line" }, h("i", { style: `width:${Math.min(100, share)}%` })), h("b", {}, `about ${num(line)}`)),
    h("p", { class: "dim" }, "Tokens at the start of every session. Through Plugway an app is one line; its tools are read only when they are needed."),
  ];
}
