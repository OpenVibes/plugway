# Plugway: what it does and how it behaves

## The problem

You run ten or twenty small apps, and each has its own MCP server. Each one is registered separately in every coding agent on every
computer, with its key in yet another config file. Every agent then starts by reading a list of a hundred and sixty tool names and pages of
instructions before you've typed a word, and small local models drown in it. And all of those servers run all day, although a
task needs two of them.

## The answer

One plug. Agents connect only to Plugway. It tells them in a few lines which apps exist and what your standing instructions are, and gives
them six tools: see the apps, ask for the ones a task needs, find a tool, read its details, call it, read an app's guide. The keys live in Plugway.
Each agent's key has a profile: which apps, which tools, and which of them ask you first. And each app has a switch: agents can use
it, or it's hidden from them. The switch never stops the app's server. That is a separate choice, for apps linked to a power unit: always on, on
demand (off until an agent needs it, off again after 15 quiet minutes) or off.

## The web app (`/app/`)

Calm, dark, works at 360 px. Top bar: Sock, **Sockets**, **Sets**, **Tools**, **Agents**, **Log**, a bell with the number of waiting
approvals, and the account menu (Instructions, Import, Activity, Settings, Trash, Sign out). ⌘K (Ctrl K) opens a jump box over apps, tools, sets and pages.
Everything updates live from `/events`; nothing needs a reload. Every page has its own address (`#/app/texloft`).

1. **Sockets** (home). The extension board: a grid of small sockets, about 150 px, each with Sock's face in its state, the app's name, its colour as
   the plug's collar, the state in words ("Asleep", "On · sleeps in 12 min"), and its rocker switch. Clicking the rocker hides the app from agents or gives it back; clicking the socket opens it from
   where it sits into its details (see `motion-patterns`, "a tile that opens into its details"). Above the grid one sentence with the numbers: "9 apps,
   4 awake. Your agents start with 940 tokens instead of 31,200." Filters (All, On, Asleep, Off, Trouble) dim and sink the rest; they don't reshuffle.
   A last empty socket with a dashed outline is **Plug in an app**.
2. **An app.** Its state and since when, the big rocker, and when its server runs: three modes as a segmented choice with one sentence each, or one sentence when Plugway can't start or stop it.
   For On demand: the wake rule (by itself / ask me first), the quiet minutes, and a button to wake it or let it sleep now. Your note for agents (edited in place). Its tools, grouped read / write / danger, each with Allow / Ask / Block for the chosen profile, its token cost and how often it was called.
   What it costs loaded directly against through Plugway. Connection: address, key ("ends in x9Qz", Replace), power unit, "used outside agents" and what for. The app's own instructions. Its last calls. Refresh, Unplug.
   Choosing On demand or Off for an app that is used outside agents shows a plain warning and offers to hide it from agents instead.
3. **Plug in an app.** Three ways in one sheet: *Found on this server* (the catalogue, found ones first; needs only the key), *By address* (URL, how the key is sent, key), *By command* (`npx …`, environment variables).
   **Test** reads it before saving and shows its name, tool count and cost.
4. **Sets.** Each set is a small extension board of its own with its plugs and one big rocker: "Paper: Texloft, Refgrove, Paperloft." Make, rename, add and remove apps by dragging or by ticking. Shows when it will switch itself off.
5. **Tools.** Every tool in one searchable table: app, tool, kind, cost, calls in 30 days, and Allow / Ask / Block for the profile picked at the top. Filter by app, kind and policy. Select many and set them together. Never used in 30 days is a filter too. Pin a tool.
6. **Agents.** Two columns: **Keys** (name, profile, last seen, last agent, calls today; make one, change its profile, revoke) and **Profiles** (apps, compact or direct, read only, wake rules, pins). Making a key shows it once with
   ready-to-paste setup for Claude Code, Codex, Gemini CLI, Antigravity, OpenCode, and any other MCP client. **Preview**: exactly what an agent with this profile receives at the start, with its size in tokens next to what the apps would cost one by one.
7. **Approvals** (the bell, `#/approvals`). Waiting ones first as cards: who asks, for which app and tool, the reason, the arguments in full, and the buttons **Allow once**, **Allow for an hour**, **Always**, **Deny**. Below: what was answered before. Keyboard: A allows once, D denies.
   Empty: Sock asleep, "Nothing needs you."
8. **Log.** Calls as they happen: time, agent, app.tool, the arguments in one line, duration, size, and a plain mark for ok, error, refused, waiting. Filters on everything. A row opens its details. Second tab **Usage**: calls per day, most used, never used (candidates to unplug), failing, tokens saved (says it's an estimate and how it's worked out).
9. **Instructions.** Your standing instructions in a large plain editor, the notes per app below it, and beside it the live preview with words and tokens and the 400-word limit.
10. **Import.** For each computer that ran `plugway scan`: its agents and the MCP entries found, what is already plugged in, and tick boxes to plug the rest in. The two commands to run (`plugway login`, `plugway scan`) with copy buttons, then `plugway connect`.
11. **Activity, Settings, Trash.** What changed, by whom, with Undo. Limits and time-outs, links (Ping Mail, WebYard) with Test, the power helper and the tray with their state and the install commands, sessions, password.

First run: a welcome page makes the owner account; then a short empty state with three steps: plug in an app, make a key, connect an agent. Each ticks itself when done.

## The phone app (Android)

For the three things you want away from the desk: answer an approval, switch something on or off, see what your agents are doing.

- Bottom tabs: **Sockets**, **Approvals** (with a count), **Sets**, **Log**, **You**.
- First start: the server's address (typed, never built in; remembered), sign in. Clear message when the network isn't reachable ("Is Tailscale on?").
- **Sockets:** the same sockets in a grid of three, rocker switches, pull to refresh. An app's page: modes, wake rule, quiet minutes, note, tools with their policies for a profile, last calls. Plug in by address and key too.
- **Approvals:** cards with the same four answers; swipe is not used for answers. History below.
- **Sets**, **Log** with Usage, and under **You**: keys (make, revoke; share the setup text), profiles (view, read-only switch, mode, apps), instructions (edit), activity with Undo, theme, notifications, server, sign out.
- **Notifications** come from the app's own server only: a WorkManager check of `/feed` every 15 minutes, and an optional **Stay connected** foreground service that reads it every 15 seconds for instant approvals. Channels: *Approvals* (sound), *App trouble* (quiet), *Stay connected* (silent).
  An approval notification has **Allow** (once) and **Deny**; it disappears when answered elsewhere. Already-seen events never notify twice.
- The rocker answers at once and settles when the server confirms; if it fails, it tips back with the reason.

## Words used on screen

plug in / unplug (add / remove), switch on / off (agents can use it, or it's hidden from them), always on / on demand / off (when its server runs), asleep / awake, wakes by itself / asks me first, quiet minutes (idle time), agents, keys, profiles, sets.
Never "server instance", "endpoint", "resource".

## Left out of 0.1 on purpose

A public marketplace, teams, OAuth for remote servers, MCP prompts and resources, power control on other computers.
