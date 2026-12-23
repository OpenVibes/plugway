// What the calls of 7 or 30 days add up to.
import * as api from "./api.js";
import { debounce, failed, h, loading, section, segmented } from "./ui.js";
import { appBySlug, follow } from "./store.js";
import { day, ms, num, plural } from "./format.js";

export function usage(root) {
  let days = 30;
  const body = h("div", {}, loading());
  root.append(segmented({ label: "Period", value: "30", options: [["7", "7 days"], ["30", "30 days"]], onchange: (v) => { days = Number(v); load(); } }), body);

  async function load() {
    try {
      draw(await api.get(`/usage?days=${days}`));
    } catch (error) {
      body.replaceChildren(failed(error, load));
    }
  }

  function draw(u) {
    const calls = u.days.reduce((n, d) => n + d.calls, 0);
    const errors = u.days.reduce((n, d) => n + d.errors, 0);
    const spare = u.never.reduce((n, t) => n + t.tokens, 0);
    if (!calls) {
      body.replaceChildren(h("p", { class: "empty" }, `No calls in the last ${days} days.`));
      return;
    }
    body.replaceChildren(
      h("p", { class: "headline small" }, `${plural(calls, "call")} in ${days} days, ${errors ? num(errors) : "none"} failed. About ${num(u.saved_tokens)} tokens saved.`),
      h("p", { class: "dim measure" }, `Saved is an estimate: in each of the ${plural(u.sessions, "session")} your agents started with Plugway's short list instead of every app's own tools. A token is counted as four characters.`),
      section("Calls per day", chart(u.days)),
      h("div", { class: "columns" },
        section("Most used", ranking(u.tools.map((t) => [t.ref, t.calls, `${ms(t.avg_ms)} on average`, true]))),
        h("div", {}, section("By app", ranking(u.apps.map((a) => [appBySlug(a.slug)?.name ?? a.slug, a.calls, `${ms(a.avg_ms)} on average`]))),
          section("By agent", ranking(u.agents.map((a) => [a.name, a.calls, ""]))))),
      h("div", { class: "columns" },
        section("Failing", u.failing.length
          ? h("ul", { class: "rows" }, u.failing.map((f) => h("li", {}, h("a", { class: "row-link", href: `#/log?q=${encodeURIComponent(f.ref)}` },
            h("code", {}, f.ref), h("span", { class: "side mark error" }, `${num(f.errors)} failed`), h("small", {}, f.last_error)))))
          : h("p", { class: "dim" }, "Nothing failed.")),
        section(`Never used (${u.never.length})`, u.never.length
          ? [h("p", { class: "dim" }, `They would cost ${num(spare)} tokens loaded directly. An app whose tools are all here can probably be unplugged.`), never(u.never)]
          : h("p", { class: "dim" }, "Every tool was used."))));
  }

  const off = follow({ resync: load, call: debounce(load, 1500) });
  load();
  return { destroy: off };
}

function chart(days) {
  const top = Math.max(1, ...days.map((d) => d.calls));
  return h("figure", { class: "chart" },
    h("div", { class: "chart-bars", role: "img", "aria-label": `Calls per day, at most ${top}.` }, days.map((d) => h("span", {
      title: `${day(`${d.date}T12:00:00`)}: ${plural(d.calls, "call")}${d.errors ? `, ${d.errors} failed` : ""}`,
      style: `height:${Math.max(1.5, (d.calls / top) * 100)}%`,
    }, d.errors > 0 && h("i", { style: `height:${(d.errors / Math.max(1, d.calls)) * 100}%` })))),
    h("figcaption", {}, h("span", {}, days.length ? day(`${days[0].date}T12:00:00`) : ""), h("span", {}, `most in a day: ${num(top)}`), h("span", {}, "today")));
}

function ranking(rows) {
  if (!rows.length) return h("p", { class: "dim" }, "No calls yet.");
  const top = Math.max(...rows.map((r) => r[1]), 1);
  return h("ol", { class: "ranking" }, rows.slice(0, 8).map(([name, n, more, mono]) => h("li", { title: more },
    h("span", { class: mono ? "mono" : "" }, name), h("b", {}, num(n)), h("i", { style: `width:${(n / top) * 100}%` }))));
}

function never(tools) {
  const apps = Map.groupBy ? Map.groupBy(tools, (t) => t.ref.split(".")[0]) : new Map([["", tools]]);
  return h("ul", { class: "rows" }, [...apps].map(([slug, list]) => h("li", {}, h("div", { class: "row-plain" },
    h("a", { href: `#/app/${slug}` }, appBySlug(slug)?.name ?? slug), h("span", { class: "side" }, plural(list.length, "tool")),
    h("small", { class: "mono" }, list.map((t) => t.ref.split(".").slice(1).join(".")).join(", "))))));
}
