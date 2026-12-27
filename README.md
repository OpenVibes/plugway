<p align="center">
  <img src="brand/icon.svg" width="96" height="96" alt="Plugway icon: an ivory socket with a face made of its three holes and one amber lamp, on a dark red tile">
</p>

<h1 align="center">Plugway</h1>

<p align="center">
  <b>Every tool, one plug.</b><br>
  One MCP server that all your other MCP servers plug into, with a switch for each app and a say in what every agent may do.<br>
  Runs in Docker on your own Linux server. No cloud, no account anywhere else, no telemetry.
</p>

<p align="center">
  <a href="https://plugway.servewell.site/"><b>Website</b></a> ·
  <a href="https://github.com/OpenVibes/plugway/releases/latest/download/Plugway-android.apk">Download (Android)</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#connect-an-agent">Connect an agent</a> ·
  <a href="#power">Power</a> ·
  <a href="#security">Security</a>
</p>

<p align="center">
  <img src="docs/screenshots/sockets.png" width="100%" alt="Plugway's Sockets page: ten apps as sockets with faces and rocker switches, seven awake, two asleep and one off, under the sentence: your agents start with 899 tokens instead of 4,632">
</p>

You run a few small apps, and each has its own MCP server. Each one is registered in every coding agent on every computer, with its key in yet another config file. Every agent starts by reading the whole list of tools before you've typed a word, and all of those servers run all day, although a task needs two of them. With Plugway, agents connect to one server. It tells them in a few lines which apps you have and what your standing instructions are, and gives them six tools to find and use the rest. The apps' keys stay in Plugway, each agent has a key and a profile of its own, and an app can be off until an agent needs it.

## Features

**For your agents**

- **Six tools instead of all of them.** `apps`, `request_apps`, `find_tools`, `describe_tools`, `call` and `app_guide`. In the demo (10 apps, 75 tools) an agent starts with about 900 tokens of instructions and tools; loading the same apps one by one would cost about 4,600. Tokens are estimated as characters ÷ 4.
- **Plain answers about what didn't happen.** `NOT DONE:` means a rule or a person stopped it. `FAILED:` means it was tried and went wrong. A wrong tool name gets the three closest ones, and wrong arguments get the schema back, before the app is touched.
- **Long answers in parts.** Text over 20,000 characters is cut at a line end, with a handle for the next part. Images pass through.
- **Your instructions, once.** Write them in Plugway, with a note per app; every agent gets them when it connects, in at most 500 words.
- **Pins and direct mode.** A profile can list chosen tools as real tools (`app__tool`), or every tool it may use. Listing everything saves nothing: a profile of three apps in the demo costs about 1,800 tokens that way, against 1,400 one by one.

**You stay in charge**

- **A profile per key.** Which apps it sees, which tools it may use, read-only if you like.
- **Allow, ask or block, per tool.** Tools that only read or write are allowed, tools that look destructive ask first. A question shows the arguments and the agent's reason: allow once, for an hour, always, or deny.
- **A log of every call.** Who, which tool, the arguments with secrets hidden, how long it took and how it ended. Answers are never stored, only their size. Usage shows what's used, what never is and what keeps failing.
- **Undo.** Changes are listed in Activity with who made them. Unplugged apps wait 30 days in the trash, key included.
- **Management over MCP.** With a `full` key an agent can plug in apps, switch them and set rules. A looser rule becomes a question for you.
- **Changes.** Call `plugway.changes` (with a `full` key) or `GET /api/v1/changes` with a time range such as `yesterday` or `last 7 days` (see [`docs/CHANGES.md`](docs/CHANGES.md)).

**Switches and power**

- **A switch per app.** On, agents can use it. Off, it's hidden from them, and its server is left alone: a website or phone app that uses it keeps working.
- **Its server can sleep too.** Always on, on demand (off until an agent calls, off again after 15 quiet minutes) or off. Or make it ask you before it wakes.
- **Task sets.** Name the apps a kind of work needs and switch them on together. A set turns itself off after 120 quiet minutes.
- **Health checks.** Every running app is checked each minute. A call to one that's down says so at once.
- **Commands too.** Plug in `npx …` or `uvx …` servers; they run in a container of their own, apart from Plugway's data.

**On your phone**

- **Answer from anywhere on your network.** The Android app shows approvals as notifications, switches apps and sets, and shows the log.

<table>
  <tr>
    <td><img src="docs/screenshots/app.png" alt="One app's page: the Recipes app with its four modes, wake rule, quiet minutes, your note for agents and Allow, Ask, Block for each tool"></td>
    <td><img src="docs/screenshots/approvals.png" alt="Approvals page: two questions, to send a mail and to cancel a trip, each with the arguments in full and Allow once, Allow for an hour, Always and Deny"></td>
  </tr>
  <tr>
    <td align="center"><sub>One app: when it runs and what agents may do with it</sub></td>
    <td align="center"><sub>A question waits for you, arguments in full</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/profile.png" alt="A profile: the apps it sees and, beside them, exactly the instructions an agent receives, with 899 tokens at the start"></td>
    <td><img src="docs/screenshots/log.png" alt="Log page: a list of calls with time, outcome, app and tool, arguments, agent, duration and size"></td>
  </tr>
  <tr>
    <td align="center"><sub>Exactly what an agent with this profile receives</sub></td>
    <td align="center"><sub>Every call, as it happens</sub></td>
  </tr>
</table>

<sub>Screenshots come from <code>plugway demo</code>: made-up people, ten small made-up apps and made-up calls.</sub>

## Quick start

You need a Linux server with Docker and Compose 2.24 or newer.

1. Get the code.

   ```sh
   git clone https://github.com/OpenVibes/plugway.git
   ```

   ```sh
   cd plugway/server
   ```

2. Make the folder for the [power helper](#power). If Docker makes it, it belongs to root and the helper can't use it.

   ```sh
   mkdir -p -m 700 ~/.local/share/plugway/power
   ```

3. Optional: copy the settings file and set `PLUGWAY_PUBLIC_URL` to the address you'll type, for example `http://my-server:8640`.

   ```sh
   cp .env.example .env
   ```

4. Build and start it.

   ```sh
   docker compose up -d --build
   ```

5. Open `http://<server>:8640/app/` and make your account (a password of at least 10 characters). The first account is the owner; registration then closes.

It listens on every network the server is in, over plain HTTP. Read [Security](#security) before you go on.

Then: **Plug in an app** (by address and key, or by command), make a key under **Agents**, and [connect an agent](#connect-an-agent).

To update, run `git pull`, then `docker compose up -d --build`. Your data is in the `plugway_data` volume: the database and the key that encrypts the secrets in it. Back up both together.

Forgot the password?

```sh
docker compose exec api plugway reset-password --email you@example.com
```

**Just looking?** With Python 3.11 or newer, from a clone, this starts a throwaway server on `http://127.0.0.1:8641` (`demo@example.com` / `demo-password-1`). It also uses port 8642, and everything is gone when you stop it.

```sh
python3 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/plugway demo
```

## Connect an agent

Each agent gets its own key (`pwk_…`): **Agents → New key**. The web app then shows the setup below with your address and key filled in.

### With `plugway connect`

The command line is one Python file (3.9 or newer) that your server hands out. On each computer:

```sh
mkdir -p ~/.local/bin && curl -fsSL http://<server>:8640/cli.py -o ~/.local/bin/plugway && chmod +x ~/.local/bin/plugway
```

Sign in with your email and password. This saves a `full` key for this computer.

```sh
plugway login http://<server>:8640
```

See which MCP servers your agents already know. The list, keys included, goes to your Plugway, where **Import** lets you tick the ones to plug in.

```sh
plugway scan
```

Look at what would change:

```sh
plugway connect --all --key pwk_… --dry-run
```

Then do it:

```sh
plugway connect --all --key pwk_…
```

`connect` backs each file up, takes out only the entries that are now plugged into Plugway, adds one entry called `plugway` and leaves the rest of the file as it was. `plugway disconnect --all` puts everything back. It knows Claude Code, Codex, Gemini CLI, Antigravity and OpenCode. `--all` gives them all the same key; to give each its own, name one agent at a time instead (`plugway connect codex --key pwk_…`).

The same tool works from a shell: `plugway apps`, `find <words>`, `describe <app.tool>`, `call <app.tool> '<json>'`, `wake` and `sleep <app>`, `set <name> on|off`, `log -f`, `status`, `doctor`.

### By hand

**Claude Code**

```sh
claude mcp add --transport http -s user plugway http://<server>:8640/mcp --header "Authorization: Bearer pwk_…"
```

**Codex**, in `~/.codex/config.toml`:

```toml
[mcp_servers.plugway]
url = "http://<server>:8640/mcp"
http_headers = { Authorization = "Bearer pwk_…" }
tool_timeout_sec = 300
```

**Gemini CLI**, in `~/.gemini/settings.json`:

```json
{ "mcpServers": { "plugway": { "httpUrl": "http://<server>:8640/mcp", "headers": { "Authorization": "Bearer pwk_…" } } } }
```

**Antigravity**, in `~/.gemini/config/mcp_config.json`:

```json
{ "mcpServers": { "plugway": { "serverUrl": "http://<server>:8640/mcp", "headers": { "Authorization": "Bearer pwk_…" } } } }
```

**OpenCode**, in `~/.config/opencode/opencode.json`:

```json
{ "mcp": { "plugway": { "type": "remote", "url": "http://<server>:8640/mcp", "enabled": true, "oauth": false,
                        "headers": { "Authorization": "Bearer pwk_…" } } } }
```

**Anything else** that speaks MCP over streamable HTTP: the address `http://<server>:8640/mcp` and the header `Authorization: Bearer pwk_…`.

These entries follow each agent's documentation, and `connect` was tested on sample config files rather than with every agent running. If one doesn't pick Plugway up, `plugway doctor` checks the address and the key.

## The six tools

| Tool | Arguments | What comes back |
|---|---|---|
| `apps` | none | One line per app: its state, its number of tools, what it's for, your note |
| `request_apps` | `apps`, `reason`, `wait` (up to 120 s) | Per app: on, waking, waiting for you, or refused |
| `find_tools` | `query`, `app`, `limit` (8, at most 25) | `app.tool(arguments)` and a line about each; `*` marks a required argument |
| `describe_tools` | `tools` (up to 10) | The full description and JSON Schema of each |
| `call` | `tool`, `arguments`, `reason`, `more` | The app's answer; `more` fetches the next part of a long one |
| `app_guide` | `app` | Your note, then the app's own instructions |

Together the six cost about 500 tokens. Of the six, only `call` and `request_apps` wake apps; looking things up uses the last known tool list.

From a session against the demo:

```text
→ find_tools {"query": "water the garden", "limit": 3}
garden.what_to_water() · read: Which beds are dry and need watering today.
garden.log_watering(bed*, litres) · write: Note that a bed was watered.
garden.list_beds() · read: All beds and what grows in them.

→ call {"tool": "garden.what_to_water"}                        (the Garden app was asleep; this woke it)
- South bed: dry, 6 litres
- North bed: fine until tomorrow
- Greenhouse: 4 litres in the evening

→ call {"tool": "workbench.deploy", "arguments": {"project": "birdhouse"}}
NOT DONE: workbench.deploy is not allowed: the user blocked it for this key. Don't try to reach the same thing another way.

→ call {"tool": "trips.cancel_trip", "arguments": {"trip": "Winter cabin"}, "reason": "Plans changed"}
NOT DONE: waiting for approval #8 (Trips cancel_trip). Make the same call again after it's allowed.

   (you press Allow once)

→ call {"tool": "trips.cancel_trip", "arguments": {"trip": "Winter cabin"}, "reason": "Plans changed"}
Winter cabin is cancelled.
```

A call that asks waits 45 seconds for your answer before it says `NOT DONE`. The question stays open for two hours. "Once" means that same call, one time, within ten minutes.

## Power

The switch on each app only decides whether agents can use it, and works without any setup. This part is for stopping the app's server as well, so it uses no memory while nobody needs it.

To start and stop your apps, Plugway needs something on the server to do it: `plugway-power`, a small helper that runs as you and listens on a Unix socket in a folder the container can see.

**Why not give Plugway the Docker socket?** Whoever holds it can do anything on the server as root, and Plugway is reachable over the network. The helper knows only the units you added to `~/.config/plugway/power.json`. Over its socket it takes `list`, `status`, `start` or `stop` and the id of a unit, never a command or an argument, and it refuses to stop Plugway.

You need Python 3.9 or newer, and your user id must be 1000 (check with `id -u`), the same as in the container. On the server:

```sh
mkdir -p ~/.local/bin && curl -fsSL http://<server>:8640/power.py -o ~/.local/bin/plugway-power && chmod +x ~/.local/bin/plugway-power
```

Add a Docker Compose project (build it once yourself; the helper never builds):

```sh
plugway-power add compose ~/apps/my-app
```

or a systemd user unit:

```sh
plugway-power add user my-app.service
```

Check that it can see them:

```sh
plugway-power check
```

Run it as a service:

```sh
plugway-power install-service
```

Keep it running while you're logged out:

```sh
loginctl enable-linger
```

Then open the app in Plugway, choose its **power unit** under Connection, and pick **On demand**.

A Compose project is started with `docker compose up -d --no-build --no-recreate` and stopped with `docker compose stop`; a unit with `systemctl --user start` and `stop`. A call to a sleeping app starts it, waits up to 60 seconds for its MCP server to answer, then runs. On a real Linux server, a Compose project stopped after its quiet minute was awake again in 1.1 s; how long yours takes depends on the app.

If other things than agents use an app (a phone, a script), mark it **used outside agents**. Plugway then warns before you set it to On demand or Off, and offers to hide it from agents instead.

## Apps that are commands

Some MCP servers are programs you start, not addresses. **Plug in an app → By command** takes the command (`npx`, `uvx`), its arguments and its environment variables, which are stored like keys. They run in the **tray**, a second container from the same image with Node and uv, and without any of Plugway's data. Compose starts it with everything else. By default such an app starts when it's needed and ends after its quiet minutes.

Only a person can add or change one, in the web app: a key can't. All of them share 2 GB of memory (`PLUGWAY_TRAY_MEMORY`). They are other people's code, so read [what they can reach](#security).

## Settings

Put these in `server/.env`. All are optional.

| Variable | Default | What it does |
|---|---|---|
| `PLUGWAY_PUBLIC_URL` | empty | The address you and your agents type, used in setup texts, in Ping Mail links and to tell which addresses mean this server |
| `PLUGWAY_BIND` | `0.0.0.0` | Address it listens on |
| `PLUGWAY_PORT` | `8640` | Port of the web app, API and MCP |
| `PLUGWAY_REGISTRATION` | `closed` | `open` lets more people make accounts. Every account sees the same apps |
| `PLUGWAY_TZ` | `UTC` | Time zone for "down since 10:42" and the days in Usage |
| `PLUGWAY_APP_HOST` | `127.0.0.1` | Where "Found on this server" looks for other OpenVibes apps |
| `PLUGWAY_LOG_DAYS` | `30` | Days the log is kept, 1 to 365, until you choose another number in Settings |
| `PLUGWAY_DATA` | `/data` | Folder of the database and the secret key. Compose always uses `/data` |
| `PLUGWAY_TRAY` | `/tray/tray.sock` | The tray's socket. `off` disables command apps; `inline` runs them as child processes of the server, meant for tests and the demo |
| `PLUGWAY_POWER` | `/power/power.sock` | The power helper's socket. `off` means Plugway never starts or stops apps on the server |
| `PLUGWAY_POWER_DIR` | `~/.local/share/plugway/power` | Compose only: the folder on the server that holds the helper's socket (the helper's `--dir`) |
| `PLUGWAY_TRAY_MEMORY` | `2g` | Compose only: memory for all command apps together |

In the web app, **Settings** holds the limits: the longest answer (20,000 characters), how long a call waits for your answer (45 s), the call and wake time-outs (180 s and 60 s) and the days of log. It also holds two optional links:

- **[Ping Mail](https://github.com/OpenVibes/pingmail).** Each question is also sent to your inbox with Allow and Deny.
- **[WebYard](https://github.com/OpenVibes/webyard).** A site is paused there while Plugway keeps its app asleep, so it isn't reported as down.

## How it works

```
  Claude Code ─┐                     ┌──────────────── your server ─────────────────┐
  Codex ───────┤                     │                                              │
  any agent ───┼── MCP /mcp ────────▶│  Plugway                ┌─▶ your apps (HTTP) │
  plugway CLI ─┘                     │   profiles · approvals ─┤                    │
                                     │   encrypted keys · log  │   tray container   │
  you: web app ─── /app/, REST ─────▶│        │                └─▶  npx, uvx apps   │
       phone                         │        │ Unix socket                         │
                                     │        ▼                                     │
                                     │  plugway-power ──▶ docker compose, systemctl │
                                     └──────────────────────────────────────────────┘
```

1. An agent connects with its key. Plugway builds its instructions and tool list from the key's profile.
2. A `call` is checked against the profile (allowed, ask, blocked) and the tool's schema.
3. If the app is asleep, Plugway asks the helper to start it, or the tray to run it, and waits until it answers.
4. It passes the call on with the app's own key, returns the answer and writes a line in the log.
5. When an on-demand app has been quiet for its minutes, and no set holds it, it is stopped again.

In the median, going through Plugway added 1.2 ms to a call (200 calls to a running demo app). The full API, the tool formats and the helper's protocol are in [`CONTRACT.md`](CONTRACT.md); the REST routes are listed at `/api/docs`.

## Security

**The network**

- **Plain HTTP.** Passwords, keys and answers cross the network as they are. Keep it on Tailscale, WireGuard or another private network, and firewall port 8640 from the internet. `PLUGWAY_BIND` limits it to one address.
- **Same host name, same cookie.** Browsers share cookies between ports, so another web app on the same host name receives your Plugway session cookie. Don't run ones you don't trust beside it.

**Accounts and keys**

- Passwords are stored as scrypt hashes. Five wrong sign-ins for an email in ten minutes are answered with "wait".
- Sessions (30 days) and agent keys are stored only as SHA-256 hashes. A revoked key stops working at once.
- Your apps' keys and environment variables are encrypted with a key file in the data folder (mode 600). No page or endpoint returns them. Whoever can read the whole data volume can decrypt them.
- **Only a person can say yes.** Answering a question, adding a command app, making keys and loosening a rule need a sign-in in the web or phone app, or an answer in a linked Ping Mail.
- **Treat a `full` key like your password.** It can change your instructions without asking. Unplugging an app asks you first over MCP, but over REST a `full` key can unplug, undo and shorten the log without asking. `plugway login` saves one in `~/.config/plugway/cli.json` (mode 600).
- `connect` writes the agent's key into the agent's config file in plain text. `plugway doctor` tells you when others on that computer can read it.

**What agents can do**

- Plugway decides which tools may run, not whether a call is a good idea. By default an agent can use every tool that reads or writes without asking. Set the ones that matter to Ask or Block, or make the profile read-only.
- Whether a tool is destructive comes from the app's own hints and the tool's name. An app that calls a destructive tool read-only is believed.
- Text from apps is marked as data, not instructions. That lowers the risk of prompt injection; it doesn't remove it.
- Secrets in logged arguments are hidden by field name and shape. A secret in an ordinary field can end up in the log.

**What programs started by Plugway can reach**

- Command apps can't read Plugway's data and can't reach the server's `127.0.0.1`. They **can** reach the internet, ports the server or its containers open (Plugway's own included, which still asks for a key) and other machines on your networks.
- They run as one user in one container, so one can read another's environment variables, keys included. Plug in only programs you'd trust with the others' keys.
- [`docs/HARDENING.md`](docs/HARDENING.md) has firewall rules that leave them the internet only. **Those rules haven't been tried yet.**
- The power helper runs as your user, with your rights to Docker. It starts whatever the projects and units you added define.

**Nothing leaves on its own.** Plugway connects to your apps, and to Ping Mail or WebYard if you set them. `npx` and `uvx` download their packages. There is no telemetry.

## Phone app

Android 10 or newer. Download [`Plugway-android.apk`](https://github.com/OpenVibes/plugway/releases/latest/download/Plugway-android.apk), open it, type your server's address and sign in.

It has the sockets with their switches, each app's page, approvals, sets, the log with usage, keys, profiles, your instructions and Activity with Undo. Plugging in by command, making profiles, settings, import and power units are in the web app only.

Notifications come from your own server, with no push service: a check every 15 minutes, or every 15 seconds with **Stay connected** on. **Allow** in a notification needs the phone unlocked; **Deny** doesn't. The lock screen shows the reason and arguments unless your phone hides sensitive content. So far it has run on an emulator, not on a real phone.

## Not in 0.1

- A public marketplace of apps, and teams: every account shares the same apps.
- HTTPS of its own, and OAuth sign-in to remote MCP servers.
- MCP prompts and resources, and the old SSE transport.
- Starting and stopping apps on other computers.
- Separate containers for each command app.
- An iPhone app.

## Development

Python 3.11 or newer. No build step for the web app.

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
```

```sh
.venv/bin/python -m pytest -q -n 4
```

The browser tests are skipped unless Playwright and Google Chrome are there (`.venv/bin/pip install playwright`). `android/build.sh test` runs the app's tests and `android/build.sh debug` builds it. `server/deploy.sh <ssh-host>` copies the project to a server, runs the tests in the image and restarts only if they pass.

```
plugway/         the server: MCP, REST, rules, approvals, log, power, sets
  client/        plugway.py (the CLI) and power.py (the helper), each one file
  tray.py        runs command apps in their own container
  web/app/       the web app at /app/
server/          Dockerfile, docker-compose.yml, .env.example, deploy.sh
android/         Kotlin and Jetpack Compose app
site/            the website
brand/           the icon and Sock, the face, with the script that draws them
tests/           server, CLI, helper, tray and browser tests
docs/            product and brand notes, hardening, screenshots
CONTRACT.md      the specification
```

## License

MIT, see [LICENSE](LICENSE). The Archivo font is under the SIL Open Font License.

Plugway is not affiliated with Anthropic, OpenAI, Google, OpenCode, Docker or Tailscale. Claude Code, Codex, Gemini CLI, Antigravity and the other names belong to their owners.
