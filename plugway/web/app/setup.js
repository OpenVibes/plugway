// Ready-to-paste setup for each agent. The address is this page's own.
import { codeBlock, h, segmented } from "./ui.js";

export const SCOPES = {
  agent: "For agents: only Plugway's own tools",
  full: "Full: also manages Plugway itself",
  read: "Read: only looks, for dashboards",
};

const address = () => `${location.origin}/mcp`;
const json = (value) => JSON.stringify(value, null, 2);

const AGENTS = [
  ["claude-code", "Claude Code", "Run this once in a terminal.", (key) =>
    `claude mcp add --transport http -s user plugway ${address()} --header "Authorization: Bearer ${key}"`],
  ["codex", "Codex", "Add this to ~/.codex/config.toml.", (key) =>
    `[mcp_servers.plugway]\nurl = "${address()}"\nhttp_headers = { Authorization = "Bearer ${key}" }`],
  ["gemini", "Gemini CLI", "Put this into ~/.gemini/settings.json.", (key) =>
    json({ mcpServers: { plugway: { httpUrl: address(), headers: { Authorization: `Bearer ${key}` } } } })],
  ["antigravity", "Antigravity", "Put this into ~/.gemini/config/mcp_config.json.", (key) =>
    json({ mcpServers: { plugway: { serverUrl: address(), headers: { Authorization: `Bearer ${key}` } } } })],
  ["opencode", "OpenCode", "Put this into ~/.config/opencode/opencode.json.", (key) =>
    json({ mcp: { plugway: { type: "remote", url: address(), headers: { Authorization: `Bearer ${key}` }, enabled: true } } })],
  ["other", "Anything else", "Any MCP client that speaks streamable HTTP.", (key) =>
    `Address: ${address()}\nHeader:  Authorization: Bearer ${key}`],
];

export function setupText(key) {
  const box = h("div", {});
  const show = (id) => {
    const [, , how, text] = AGENTS.find(([a]) => a === id);
    box.replaceChildren(h("p", {}, how), codeBlock(text(key)));
  };
  show("claude-code");
  return h("div", { class: "setup" },
    segmented({ label: "Agent", options: AGENTS.map(([id, name]) => [id, name]), value: "claude-code", cls: "wrap", onchange: show }), box);
}
