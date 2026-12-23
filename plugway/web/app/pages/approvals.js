// What waits for a person, answered with four buttons or with A and D.
import * as api from "../api.js";
import { add, button, failed, h, loading, toast } from "../ui.js";
import { follow, setPending } from "../store.js";
import { ago, clock, until } from "../format.js";
import { sock } from "../sock.js";

const ANSWERS = { once: "Allowed once", hour: "Allowed for an hour", always: "Always allowed" };
const BY = { web: "here", phone: "on the phone", mail: "by Ping Mail" };

function what(a) {
  return a.kind === "wake" ? `wake ${a.app.name}` : `use ${a.app.name}: ${a.tool}`;
}

function outcome(a) {
  if (a.status === "expired") return "Nobody answered in time";
  if (a.status === "denied") return "Denied";
  return ANSWERS[a.decision] ?? "Allowed";
}

export function mount(root) {
  const waiting = h("div", { class: "approvals" });
  const past = h("div", {}, loading());
  const more = button("Show older ones", () => loadPast(), "", { hidden: true });
  root.append(h("h1", {}, "Approvals"),
    h("p", { class: "lead" }, "What an agent may only do after you say yes. It waits for your answer here."), waiting,
    h("section", { class: "part" }, h("h2", {}, "Answered before"), past, more));
  let pending = [];
  let before = "";
  let first = true;

  async function load() {
    try {
      const answer = await api.get("/approvals?status=pending&limit=50");
      // Oldest first, so a new one never moves the card you are about to answer.
      pending = answer.approvals.sort((a, b) => a.id - b.id);
      setPending(answer.pending);
      draw();
      if (first && document.activeElement?.contains(root)) waiting.querySelector(".approval")?.focus();
      first = false;
    } catch (error) {
      waiting.replaceChildren(failed(error, load));
    }
  }

  async function loadPast(fresh = false) {
    if (fresh) before = "";
    try {
      const { approvals } = await api.get(`/approvals${api.query({ status: "all", before, limit: 50 })}`);
      const done = approvals.filter((a) => a.status !== "pending");
      if (!before) past.replaceChildren(h("ul", { class: "rows past" }));
      past.firstChild.append?.(...done.map(pastRow));
      if (!past.querySelector("li")) past.replaceChildren(h("p", { class: "dim" }, "Nothing yet."));
      before = approvals.at(-1)?.id ?? "";
      more.hidden = approvals.length < 50;
    } catch (error) {
      past.replaceChildren(failed(error, () => loadPast(true)));
    }
  }

  function pastRow(a) {
    return h("li", {}, h("div", { class: "row-plain" },
      h("strong", {}, `${a.agent} wanted to ${what(a)}`),
      h("span", { class: `side mark ${a.status === "allowed" ? "ok" : "refused"}` }, outcome(a)),
      h("small", {}, [clock(a.decided_at ?? a.created_at), a.decided_by && `answered ${BY[a.decided_by]}`, a.reason && `“${a.reason}”`,
        a.status === "allowed" && a.decision === "once" && !a.used && "not used yet"].filter(Boolean).join(" · "))));
  }

  function card(a) {
    const buttons = h("div", { class: "row answers" },
      button("Allow once", () => answer(a, "once"), "primary", { "aria-keyshortcuts": "A" }),
      button("Allow for an hour", () => answer(a, "hour")),
      button("Always", () => answer(a, "always"), "", { title: a.kind === "wake" ? `${a.profile.name} may always wake ${a.app.name}` : `${a.profile.name} may always use this tool` }),
      button("Deny", () => answer(a, "deny"), "danger", { "aria-keyshortcuts": "D" }));
    let args = a.args;
    try { args = JSON.stringify(JSON.parse(a.args), null, 2); } catch { /* cut short by the server: shown as it is */ }
    return add(h("article", { class: "approval", tabindex: "0", "data-id": a.id, "aria-label": `${a.agent} wants to ${what(a)}` }), [
      sock(a.kind === "wake" ? "asleep" : "on", { size: 60, color: a.app.color }),
      h("div", { class: "approval-body" },
        h("h2", {}, a.agent, a.kind === "wake" ? " wants to wake " : " wants to use ", a.kind === "wake" ? a.app.name : h("code", {}, `${a.app.slug}.${a.tool}`)),
        a.reason && h("p", { class: "reason" }, `“${a.reason}”`),
        a.kind === "tool" && args && args !== "{}" && h("pre", { tabindex: "0" }, args),
        h("p", { class: "dim" }, `Asked ${ago(a.created_at)}${a.key ? ` with the key “${a.key.name}”` : ""}, profile ${a.profile.name}. Lapses in ${until(a.expires_at)}.`),
        buttons),
    ]);
  }

  async function answer(a, decision) {
    const el = waiting.querySelector(`[data-id="${a.id}"]`);
    el?.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    const index = pending.findIndex((p) => p.id === a.id);
    try {
      await api.post(`/approvals/${a.id}`, { decision });
      toast(decision === "deny" ? `Denied. ${a.agent} is told so.` : `${ANSWERS[decision]}.`);
    } catch (error) {
      toast(error.message, "bad");
    }
    await Promise.all([load(), loadPast(true)]);
    [...waiting.querySelectorAll(".approval")].at(Math.min(index, pending.length - 1))?.focus();
  }

  function draw() {
    const active = document.activeElement;
    const focused = active?.closest?.(".approval")?.dataset.id;
    const pressed = active?.localName === "button" ? active.textContent : "";
    waiting.replaceChildren(...pending.map(card));
    if (!pending.length) waiting.replaceChildren(h("div", { class: "empty" }, sock("asleep", { size: 88 }), h("p", {}, "Nothing needs you.")));
    else waiting.append(h("p", { class: "dim keys-hint" }, h("kbd", {}, "A"), " allows once, ", h("kbd", {}, "D"), " denies the one with the outline."));
    if (!focused) return;
    const again = waiting.querySelector(`[data-id="${focused}"]`);
    ([...again?.querySelectorAll("button") ?? []].find((b) => b.textContent === pressed) ?? again)?.focus();
  }

  function keys(e) {
    if (e.metaKey || e.ctrlKey || e.altKey || e.repeat || document.querySelector("dialog[open]") || e.target.closest("input, textarea, select")) return;
    const decision = { a: "once", d: "deny" }[e.key.toLowerCase()];
    if (!decision || !pending.length) return;
    const card = document.activeElement?.closest?.(".approval");
    if (!card) {
      waiting.querySelector(".approval").focus();
      return;
    }
    if (card.querySelector("button:disabled")) return;
    answer(pending.find((p) => String(p.id) === card.dataset.id), decision);
  }

  document.addEventListener("keydown", keys);
  const minute = setInterval(draw, 30000);
  const off = follow({ approval: () => { load(); loadPast(true); }, resync: () => { load(); loadPast(true); } });
  load();
  loadPast(true);
  return { destroy() { document.removeEventListener("keydown", keys); clearInterval(minute); off(); } };
}
