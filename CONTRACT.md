# Plugway contract (v1, frozen)

Plugway is one MCP server that all your other MCP servers plug into. Agents connect only to Plugway, which shows them
six small tools instead of hundreds, keeps every app's key in its own vault, decides what each agent may do, logs every
call, and switches the servers themselves on and off so only the apps a task needs are running.

Slogan: "Every tool, one plug."

This file is the single source of truth for the parts that are built in parallel: **core** and **power** (the server),
**clients** (the CLI, the power helper, the stdio tray), **web** and **android**. Field names here are frozen. Additions
are allowed only as optional fields or parameters, and must be listed in the final report. What each screen does is in
`docs/PRODUCT.md`; how it looks is in `docs/BRAND.md`.

Words: an **app** is one MCP server plugged into Plugway. An **agent** is a program that connects to Plugway (Claude
Code, Codex…). A **key** is what an agent signs in with. A **profile** says what a key may see and do.

## 1. Layout

```
plugway/
  config.py db.py auth.py deps.py bus.py secret.py app.py cli.py demo.py catalog.py     # CORE
  upstream.py apps.py health.py search.py tokens.py                                      # CORE
  gateway.py welcome.py profiles.py policies.py approvals.py calls.py activity.py        # CORE
  manage.py mcp_server.py routes_*.py                                                    # CORE
  power.py sets.py importer.py links.py                                                  # POWER
  tray.py                      # CLIENTS: runs stdio servers in their own container (stdlib only)
  client/plugway.py            # CLIENTS: the CLI served at /cli.py (one stdlib file, Python 3.9+)
  client/power.py              # CLIENTS: the host helper served at /power.py (one stdlib file, Python 3.9+)
  web/app/                     # WEB: the web app at /app/ (vanilla ES modules, no build step)
  web/landing/                 # a copy of site/, made by server/deploy.sh; not in git
tests/                         # tests/clients/ belongs to CLIENTS, tests/web/ to WEB, the rest to CORE and POWER
server/                        # Dockerfile, docker-compose.yml, .env.example, deploy.sh
android/ site/ brand/ docs/
```

Python 3.13 in the image (3.11+ supported), FastAPI, `mcp<2`, SQLite (WAL), `httpx`, `cryptography`. No GPL/AGPL
libraries. No build step for the web app.

## 2. Basics

- Settings come from environment variables: `PLUGWAY_DATA` (/data), `PLUGWAY_BIND` (0.0.0.0), `PLUGWAY_PORT` (8640),
  `PLUGWAY_PUBLIC_URL`, `PLUGWAY_REGISTRATION` (closed|open), `PLUGWAY_TZ` (UTC), `PLUGWAY_TRAY` (path of the tray's unix
  socket, default `/tray/tray.sock`; `inline` starts stdio servers as child processes, for tests and `plugway demo`;
  `off`), `PLUGWAY_POWER` (path of the power helper's socket, default `/power/power.sock`; `off`),
  `PLUGWAY_APP_HOST` (127.0.0.1, where the catalogue looks for apps), `PLUGWAY_LOG_DAYS` (30).
- `/` landing page, `/app/` web app, `/api/docs`, `/api/v1/…`, `/mcp`, `/cli.py`, `/power.py`.
- `GET /api/v1/health` (no auth) → `{"app":"plugway","version":"0.1.0","ok":true}`.
- Errors: HTTP status + `{"detail":"<one human sentence that says what to do>"}`.
- Times are ISO 8601 UTC (`2026-12-23T10:00:00Z`) or null. Ids are integers. App references accept the id or the slug.
- Lists are never null.

## 3. Auth

- Email + password (scrypt, at least **10** characters). The first account is the owner; registration then closes unless
  `PLUGWAY_REGISTRATION=open`. 0.1 has one shared space: every account sees the same apps.
- Sessions `pws_…` (30 days, sliding) and keys `pwk_…`; both stored only as SHA-256 hashes. The server accepts the
  HttpOnly, SameSite=Strict cookie `pws` or `Authorization: Bearer <token>`. Android uses the bearer form.
- Requests authenticated by cookie that change anything must send `X-Plugway: 1`, otherwise 403.
- 5 failed sign-ins per email in 10 minutes → 429.
- Key scopes: `agent` (only `/mcp`, the gateway tools; the default), `full` (`agent` + the management tools + REST),
  `read` (REST GET only; for dashboards).
- **Only a person can say yes.** Answering an approval, adding or changing a stdio app, making or revoking keys, loosening
  a policy, and reading anything about key values needs a session (web or phone); a `full` key gets 403 for these.
  The one exception: an approval answered through a linked Ping Mail account.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | /auth/state | – | `{needs_owner, registration_open, version}` (no auth) |
| POST | /auth/register | `{email,password,name?,device?}` | `{token,user}` |
| POST | /auth/login | `{email,password,device?}` | `{token,user}` |
| POST | /auth/logout | – | `{ok:true}` |
| POST | /auth/logout-all | – | `{ok:true}` (voids every session; keys stay) |
| GET | /auth/me | – | `{user}` |
| POST | /auth/password | `{current,new}` | `{ok:true}` (voids the other sessions) |
| GET | /keys | – | `{keys:[Key]}` |
| POST | /keys | `{name,scope,profile_id?}` | `{key:Key,token:"pwk_…"}` (shown once) |
| PATCH | /keys/{id} | `{name?,profile_id?}` | `{key}` |
| DELETE | /keys/{id} | – | `{ok:true}` (works no more, at once, for every app) |

`User` = `{id,email,name,role:"owner"|"member",created_at}`.
`Key` = `{id,name,scope,profile_id,profile_name,prefix:"pwk_ab12",created_at,last_used_at,last_agent:"claude-code 2.1"|null,calls_24h}`.

All paths below are under `/api/v1`. GET needs a session or a `full`/`read` key; the rest a session or a `full` key
(minus the list above).

## 4. Apps

```json
{
  "id": 3, "slug": "texloft", "name": "Texloft", "about": "Your LaTeX documents.", "color": "#9ADCF0",
  "transport": "http",
  "url": "http://127.0.0.1:8950/mcp", "auth": "bearer", "header_name": "", "has_key": true, "key_tail": "x9Qz",
  "command": "", "args": [], "env_names": [],
  "state": "asleep", "state_since": "2026-12-23T10:00:00Z", "error": null, "latency_ms": 12,
  "mode": "on_demand", "wake_rule": "auto", "idle_minutes": 15, "held": false, "sleeps_at": null, "wake_ms": 4200,
  "power": {"kind": "helper", "unit": "compose:texloft", "can": true},
  "outside_use": false, "outside_note": "",
  "note": "Ask before you build the thesis.",
  "tools": 26, "tokens_direct": 4120, "refreshed_at": "2026-12-23T09:00:00Z",
  "last_call_at": null, "calls_24h": 14, "errors_24h": 0, "builtin": false
}
```

- `transport`: `http` (streamable HTTP) or `stdio` (a command Plugway's tray runs). `auth`: `bearer|header|none`.
  Environment variables of stdio apps are secrets: only their names are ever returned.
- `state`: `on`, `asleep` (off until needed), `waking`, `off`, `down` (should be on but doesn't answer), `disconnected`.
- `mode`: `always`, `on_demand`, `off`, `disconnected`. `wake_rule`: `auto` (wakes by itself) or `ask` (asks a person).
- `power.kind`: `stdio` (Plugway starts the process itself), `helper` (a unit of the power helper) or `none`. `can` is
  false when nothing can start or stop it; then `on_demand` and `off` answer 409 `"Plugway can't start or stop Texloft. Link
  it to a power unit first, or hide it from agents instead."`.
- `held`: switched on by a person, so it doesn't fall asleep until switched off. `sleeps_at`: when it will fall asleep.
- `outside_use`: other things than agents use this server (a phone, a scanner). Choosing `off` or `on_demand` for it needs
  `"confirm": true`, otherwise 409 with a sentence that quotes `outside_note`.
- The built-in app `plugway` (id 0, `builtin: true`) is never in `/apps`; see §8.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | /apps | – | `{apps:[App], totals:{apps,on,asleep,off,down,disconnected,tools,tokens_direct,tokens_through}}` |
| POST | /apps/test | same as POST /apps | `{ok:true,server,tools,tokens_direct,about}` or 502 |
| POST | /apps | `{name,about?,color?,note?,transport,url?,auth?,header_name?,key?,command?,args?,env?:{},mode?,unit?,outside_use?,outside_note?,force?}` | `{app}`; 502 when it can't be read, unless `force` |
| GET | /apps/{app} | – | `{app, guide:"<the app's own instructions>", tools:[Tool]}` |
| PATCH | /apps/{app} | any of the fields above, plus `wake_rule`, `idle_minutes`, `confirm`; `key:""` removes the key | `{app}` |
| DELETE | /apps/{app} | – | `{ok:true}` (to the trash for 30 days, key included) |
| POST | /apps/{app}/refresh | – | `{app, added:[…], removed:[…]}` |
| POST | /apps/{app}/connect | – | `{app}` |
| POST | /apps/{app}/disconnect | – | `{app}` |
| POST | /apps/{app}/power | `{on:bool,confirm?}` | `{app}`; `on:true` sets `held`, answers at once with `waking` |
| GET | /trash | – | `{apps:[{id,slug,name,color,removed_at,gone_at}]}` |
| POST | /trash/{id}/restore | – | `{app}` |
| DELETE | /trash/{id} | – | `{ok:true}` |
| GET | /catalog | – | `{apps:[{slug,name,about,color,url,key_prefix,key_where,found:bool,plugged:bool}]}` |
| GET | /power/units | – | `{connected:bool,error,units:[{id,name,kind,state:"running"|"stopped"|"partial"|"unknown",app:"texloft"|null}]}` |

A `null` mode is not allowed. New apps start in `always` when they have no power control and in `on_demand` when stdio.

## 5. Tools and policies

`Tool` = `{app,name,ref:"texloft.build",title,description,args:[{name,type,required,description}],kind:"read"|"write"|"danger",
tokens,policy:"allow"|"ask"|"block",policy_from:"default"|"profile",pinned:bool,calls_30d,errors_30d,last_called_at}`.
With `?schema=1` it also carries `schema` (the full JSON Schema).

- `kind` comes from the tool's own hints (`readOnlyHint` → read, `destructiveHint: true` → danger); without hints, from its
  name (readers like `list_`, `get_`, `search_`; dangerous like `delete`, `remove`, `trash`, `purge`, `reset`, `revoke`).
- Default policy: read → allow, write → allow, danger → ask. A `read_only` profile blocks everything that isn't read.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | /tools | `?profile=1&app=&q=&policy=&kind=&schema=0` | `{tools:[Tool], total}` (policies as that profile sees them; default: the default profile) |
| PUT | /profiles/{id}/policies | `{policies:[{ref,policy|null}]}` (null = back to default) | `{profile, changed}` |

## 6. Profiles, instructions, task sets

`Profile` = `{id,name,is_default,mode:"compact"|"direct",apps:"all"|["texloft",…],set_id:int|null,read_only:bool,
wake:{"daytrail":"auto"|"ask"},pins:["paperloft.search_notes"],keys,policies,tokens:{instructions,tools,total,direct}}`.
`tokens` = what an agent with this profile is given at the start, and `direct` = what the same apps would cost loaded one by one.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | /profiles | – | `{profiles:[Profile]}` |
| POST | /profiles | `{name,mode?,apps?,set_id?,read_only?,wake?,pins?}` | `{profile}` |
| PATCH | /profiles/{id} | same | `{profile}` |
| DELETE | /profiles/{id} | – | `{ok:true}`; 409 for the default one or while keys use it |
| GET | /profiles/{id}/preview | – | `{instructions, tools:[{name,description,tokens}], tokens:{…}}` (exactly what the agent receives) |
| GET | /instructions | – | `{text, words, tokens, limit_words:500, updated_at}` |
| PUT | /instructions | `{text}` | same |
| GET | /sets | – | `{sets:[Set]}` |
| POST | /sets | `{name,apps:[slug],idle_minutes?}` | `{set}` |
| PATCH | /sets/{id} | same | `{set}` |
| DELETE | /sets/{id} | – | `{ok:true}` |
| POST | /sets/{id}/switch | `{on:bool}` | `{set}` (waking happens in the background) |

`Set` = `{id,name,apps:[slug],on:bool,on_since,idle_minutes:120,last_call_at,ends_at}`. Apps in a set that is on stay awake;
when it's switched off, or after `idle_minutes` without a call to any of them, they go back to their own mode.

## 7. Approvals, calls, activity, live events

`Approval` = `{id,kind:"tool"|"wake",status:"pending"|"allowed"|"denied"|"expired",app:{slug,name,color},tool:"build"|null,
args:"{…}" (pretty JSON, secrets hidden, at most 2000 characters),reason,agent,key:{id,name}|null,profile:{id,name},
created_at,expires_at,decided_at,decided_by:"web"|"phone"|"mail"|null,decision:"once"|"hour"|"always"|null,used:bool}`.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | /approvals | `?status=pending|all&before=&limit=50` | `{approvals:[…], pending:n}` |
| POST | /approvals/{id} | `{decision:"once"|"hour"|"always"|"deny"}` | `{approval}`; 409 when already answered |
| GET | /calls | `?app=&tool=&key=&status=&q=&before=&limit=50` | `{calls:[Call], next_before}` |
| GET | /calls/{id} | – | `{call}` with `args` in full (secrets hidden) |
| GET | /usage | `?days=7|30` | `{days:[{date,calls,errors}],tools:[{ref,calls,errors,avg_ms}],never:[{ref,tokens}],failing:[{ref,errors,last_error}],apps:[{slug,calls,errors,avg_ms}],agents:[{name,calls}],saved_tokens,sessions}` |
| GET | /activity | `?before=&limit=50` | `{items:[{id,at,who,via:"web"|"phone"|"mcp"|"cli"|"plugway",text,app:slug|null,undoable,undone}],next_before}` |
| GET | /changes | `?from=&to=&kinds=&actor=&limit=50&cursor=` | `{changes:[{id,at,kind,object,title,actor,summary,can_undo,undone}],next_cursor}` (also MCP `plugway.changes`, `docs/CHANGES.md`; `from`/`to` on `/activity`, `/calls`, `/apps`, `/sets` and their management tools) |
| POST | /activity/{id}/undo | – | `{item}`; 409 when the thing changed again since |
| GET | /events | – | Server-Sent Events, see below |
| GET | /feed | `?since=<cursor>` | `{cursor,pending,events:[{id,at,kind,title,text,approval:Approval|null,app:slug|null}]}` |

- `Call` = `{id,at,agent,key:{id,name}|null,app,tool,ref,args:"short",ms,chars,status:"ok"|"error"|"refused"|"waiting",
  message:"what went wrong"|null,note:"woke Texloft in 4.2 s"|null}`. Answers themselves are never stored, only their size.
- Decision `once` lets that same call (same key, tool and arguments) through for 10 minutes; `hour` lets that key use that
  tool (or wake that app) for an hour; `always` writes the profile's policy (or wake rule).
- `/feed` is for the phone: without `since` it only returns the cursor. Kinds: `approval`, `answered`, `down`, `back`.
- `/events` sends `event: <type>` + JSON: `app` `{app}`, `apps` `{}` (list changed), `approval` `{approval,pending}`, `call` `{call}`,
  `sets` `{}`, `profiles` `{}`, `settings` `{}`, and a comment line every 20 s. A client refetches what a `{}` event names.

## 8. MCP at `/mcp`

Streamable HTTP, stateless with JSON answers, `Authorization: Bearer pwk_…` (scope `agent` or `full`). Tools and
`instructions` depend on the key's profile. `serverInfo.name` is `plugway`.

### Compact mode (the default): six tools

| Tool | Arguments | Answer (text) |
|---|---|---|
| `apps` | – | One line per app: `- texloft (asleep, wakes when called, 26 tools): Your LaTeX documents. Note: …` |
| `request_apps` | `apps:[slug]`, `reason`, `wait?` (seconds, ≤ 120) | One line per app: on, waking, waiting for the person, refused |
| `find_tools` | `query`, `app?`, `limit?` (8, ≤ 25) | `paperloft.search_notes(query*, limit) · read: Search the user's notes…` |
| `describe_tools` | `tools:["app.tool",…]` (≤ 10) | Description in full + JSON Schema of each |
| `call` | `tool:"app.tool"`, `arguments:{}`, `reason?`, `more?` | The app's answer (text and images as they came) |
| `app_guide` | `app` | The person's note, then the app's own instructions |

- The names, the number of tools and their short descriptions are part of the contract: all six definitions together stay
  under **1,000 tokens** (characters / 4), checked by a test.
- Annotations: `call` is not read-only; the others are (`request_apps` may wake things).
- `call` with `arguments` given as a JSON string is accepted. A tool name without its app is accepted when only one app
  has it. An unknown name answers `FAILED: …` with the three closest names. Missing or wrong arguments are caught before
  the app is called, and the answer includes the tool's schema.
- **Big answers:** text over the limit (`answer_limit`, 20,000 characters) is cut at a line end and followed by
  `[cut: 20,000 of 83,412 characters. Next part: call(more="m_4f2a")]`. `call(more=…)` pages through; handles live 30 minutes
  and belong to the key. Images pass through unchanged.
- **Prefixes** that never change: `NOT DONE: ` = the action did not happen because of a rule or a person (blocked, waiting,
  denied, asleep and access requested, not in your profile). `FAILED: ` = it was tried and went wrong (`isError: true`), for example
  `FAILED: SmartShop is down since 10:42.` Small models claim that a refused action was done unless it is said this plainly.
- An `ask` tool: Plugway makes an approval, waits up to `ask_wait_s` (45), then answers `NOT DONE: waiting for approval #12
  (Texloft build). Make the same call again after it's allowed.` The same call again finds the same approval.

### Pins and direct mode

- A profile's pins are also listed as real tools named `app__tool`, with the app's own schema. In direct mode every allowed
  tool is, plus `apps`, `request_apps`, `app_guide` and `more(handle)`. Same policies, waking, log and prefixes.
- Names are at most 64 characters; a longer one is cut and given a short hash.
- Blocked tools are never listed and `find_tools` leaves them out; Ask tools are marked `asks the person first`.

### Instructions (the welcome text)

1. The person's own instructions. 2. Three lines on how to use the six tools. 3. One line per visible app, with its note.
At most 500 words in all (400 before 0.1.2) (`limit_words`): notes are shortened first, then the abouts; the person's own instructions are never
cut (saving more than 300 words of them is refused with 400). Text that comes from apps is marked as data.

### Management tools (keys with scope `full`)

They are the tools of the built-in app `plugway`, so they cost nothing in the tool list: `find_tools("power")` finds
`plugway.power_app`, and `call` runs it. `list_apps`, `add_app` (http only), `update_app`, `remove_app`, `connect_app`,
`disconnect_app`, `power_app`, `set_power_mode`, `list_sets`, `save_set`, `switch_set`, `set_instructions`, `set_app_note`, `set_policy`,
`recent_calls`, `usage`, `recent_activity`, `undo`. Every change is in `/activity` with who did it and can be undone.
`set_policy` applies a stricter rule at once; a looser one becomes an approval for the person.

## 9. Power

Rules Plugway follows:

- Every call resets the app's idle timer. An `on_demand` app stops after `idle_minutes` without calls, unless `held`, in a set
  that is on, or in the middle of a call.
- Waking: start the server, wait until its MCP answers (`wake_timeout_s`, 60), refresh the tool list, run the call. Calls that arrive
  meanwhile wait for the same wake-up. `find_tools`, `describe_tools` and `app_guide` never wake anything: the last tool list is kept.
- Wake rule `ask` (the profile's own rule wins over the app's): the call answers `NOT DONE: Texloft is asleep. Access requested
  (#12); try again in a minute.` and makes a `wake` approval. `request_apps(wait=…)` can wait for the answer.
- On start-up Plugway applies every app's mode again: `always` started, `on_demand` left asleep, `off` stopped only if Plugway
  stopped it before.
- Health: every connected app that should be on gets an MCP `initialize` every 60 s (5 s time-out). Two misses in a row → `down`, and
  calls answer `FAILED: … is down since …` at once. The first good answer → `on`.

### The power helper (`plugway-power`, on the host)

A user service with a unix socket (mode 0600) in a folder that is mounted into the container. One JSON object per line:
`{"op":"list"}` → `{"ok":true,"units":[{"id":"compose:texloft","name":"Texloft","kind":"compose","state":"stopped"}]}`;
`{"op":"status"|"start"|"stop","unit":"compose:texloft"}` → `{"ok":true,"state":"running"}` or `{"ok":false,"error":"…"}`.

It only knows the units in `~/.config/plugway/power.json`:
`{"units":[{"id":"compose:texloft","name":"Texloft","kind":"compose","dir":"~/apps/texloft"},{"id":"user:press","name":"Press","kind":"systemd-user","unit":"press.service"}]}`.
Nothing else is accepted, no command or argument ever comes over the socket, and it refuses to stop Plugway itself.
`compose` starts with `docker compose up -d --no-build --no-recreate` and stops with `docker compose stop` in that folder;
`systemd-user` uses `systemctl --user start|stop`.

### The stdio tray

A second container without any of Plugway's data, on a bridge network (it can reach the internet but not the host's
127.0.0.1). For each stdio app the server opens the tray's unix socket and sends one line
`{"command":"npx","args":["-y","…"],"env":{…}}`; the tray answers `{"ok":true}` or `{"ok":false,"error":"…"}`, then passes the process's
stdin and stdout through, line by line. Closing the connection ends the process and its children. When the process ends by itself
the last line is `{"tray":"exit","code":1,"stderr":"<last 2000 characters>"}`.

## 10. Import and connect

`GET /import` → `{machines:[{id,name,os,seen_at,agents:[{agent:"claude-code",path,state:"separate"|"mixed"|"plugged",entries:[{name,
transport,url,command,has_key,status:"new"|"plugged"|"plugway"|"unsupported",app:slug|null}]}]}]}`.
`POST /import/report` (full key, from the CLI) sends one machine with the keys, which stay encrypted and are forgotten after 24 h.
`POST /import/{machine}/add` `{entries:[{agent,name}]}` → `{added:[App],skipped:[{name,why}]}` (a session; stdio entries allowed because a person clicked).
The same address found in several agents becomes one app. `127.0.0.1`, the machine's own name and the server's address count as the same host
when the port and path match an app that is already plugged in. `DELETE /import/{machine}` forgets it.

`agent` names: `claude-code`, `codex`, `gemini`, `antigravity`, `opencode`.

The CLI (`plugway`, one stdlib file): `login <server>`, `status`, `apps`, `find <words>`, `describe <app.tool>…`, `call <app.tool> ['<json>']`,
`wake|sleep <app>`, `set <name> on|off`, `log [-f]`, `scan` (finds MCP entries on this computer and reports them),
`connect <agent>…|--all [--dry-run]`, `disconnect <agent>…` (puts back what connect removed), `doctor`.
Config `~/.config/plugway/cli.json` (0600). `connect` backs the file up first, removes only entries that are plugged into Plugway, adds one
entry `plugway`, keeps everything else in the file (comments and order in TOML included), and never prints a key.

## 11. Settings and links

`GET /settings` → `{answer_limit,ask_wait_s,call_timeout_s,wake_timeout_s,log_days,public_url,timezone,version,
helper:{connected,error,units},tray:{connected,error},links:{pingmail:{url,has_key,on,error},webyard:{url,has_key,on,error}}}`.
`PATCH /settings` takes the first five and `links:{pingmail:{url?,key?,on?}}`. `POST /settings/links/{pingmail|webyard}/test` → `{ok,detail}`.

- **Ping Mail** (optional): a new approval is also sent as a question with the choices Allow / Deny; the answer counts as the person's.
- **WebYard** (optional): when Plugway puts an app to sleep, the site with the same host and port is set to paused, and live again on waking.
- Plugway works fully without either.

## 12. Demo

`plugway demo [--port 8641]`: a throwaway server on 127.0.0.1 with a temporary data folder and the account `demo@example.com` /
`demo-password-1`. It starts real little MCP servers with made-up data (Recipes, Garden, Ledger, Trips, Library, Photos, Chores, Weather,
Postbox, Workbench) and a stand-in power helper, so calls, waking, sleeping, approvals and the log all really work.
`PLUGWAY_DEMO_TICK=1` makes made-up agents call things now and then (default on; `0` stops it). Every screenshot and layout check uses it.
It prints a ready `pwk_` key for an agent.
