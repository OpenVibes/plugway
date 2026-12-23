# Changelog

## 0.1.0

The first version.

- One MCP server for all your others: agents get six tools (`apps`, `request_apps`, `find_tools`, `describe_tools`,
  `call`, `app_guide`), with pinned tools or every tool as a choice per profile.
- A key per agent with a profile: which apps, which tools, and which of them ask you first. A log of every call,
  usage numbers, and undo for changes.
- Four modes per app (always on, on demand, off, disconnected), task sets, health checks, and `plugway-power`, a host
  helper that starts and stops Compose projects and systemd user units.
- Apps that are commands (`npx`, `uvx`), run in a container apart from Plugway's data.
- A web app, the `plugway` command line (`scan`, `connect`, `disconnect` for Claude Code, Codex, Gemini CLI,
  Antigravity and OpenCode), an Android app, and `plugway demo`.
- Optional links to Ping Mail (answer approvals from the inbox) and WebYard (pause a site while its app sleeps).
