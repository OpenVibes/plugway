# Changelog

## 0.1.2

- `plugway.changes` and `GET /api/v1/changes`: what changed in Plugway, when, and who did it, with time ranges in words such
  as `yesterday` or `last 7 days` (`docs/CHANGES.md`). `recent_activity`, `recent_calls`, `list_apps` and `list_sets` take
  `from` and `to` too. Keys, addresses with passwords and what was in a call never appear.
- Agents with a full key are told that every app has `changes`. The greeting may have 500 words instead of 400, so the
  apps' own descriptions stay whole.

## 0.1.1

- An app's switch now decides whether agents can use it, and leaves its server running. It used to stop the server, and
  did nothing but complain for apps that Plugway can't start or stop. An app that is asleep keeps its switch on, because a
  call wakes it.
- When its server runs (always, on demand, off) is a separate choice on the app's page, shown only for apps linked to a
  power unit, with a button to wake it or let it sleep right now.
- "Disconnected" is now called "Hidden from agents". The API keeps its names.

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
