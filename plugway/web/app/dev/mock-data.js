// The demo's ten apps and their tools, all made up.
// Tool lines: "kind name | what it does | args" (a * marks a required argument).

export const at = (minutes) => new Date(Date.now() + minutes * 60000).toISOString().replace(/\.\d+Z$/, "Z");

const TOOLS = {
  recipes: `read list_recipes | List recipes, newest first. | tag, limit:integer
read search_recipes | Find recipes by words in their title, ingredients or steps. | query*, limit:integer
read get_recipe | One recipe in full, with amounts for any number of people. | id*:integer, servings:integer
write add_recipe | Save a new recipe. | title*, ingredients*:array, steps*:array, tags:array
write edit_recipe | Change parts of a recipe. The old version is kept. | id*:integer, title, ingredients:array, steps:array
write plan_week | Fill a week with dinners from the saved recipes. | people:integer, avoid:array
read shopping_list | What to buy for the planned dinners. | days:integer
danger delete_recipe | Delete a recipe and its pictures. | id*:integer`,
  garden: `read list_beds | Every bed with what grows in it. |
read get_plant | One plant: when it was sown, watered and fed. | id*:integer
read due_today | What needs water, food or a cut today. |
write log_watering | Note that a bed was watered. | bed*, litres:number
write add_plant | Put a new plant into a bed. | name*, bed*, sown
write move_plant | Move a plant to another bed. | id*:integer, bed*
danger remove_plant | Remove a plant and its history. | id*:integer`,
  ledger: `read list_accounts | Accounts with their balance. |
read search_entries | Find entries by text, amount or date. | query*, from, to, limit:integer
read monthly_report | Income and spending of one month, by category. | month*
read get_receipt | The scanned receipt of an entry. | entry*:integer
write add_entry | Book an entry between two accounts. | amount*:number, from*, to*, note, date
write categorise | Put entries into a category. | entries*:array, category*
write attach_receipt | Attach a scanned receipt to an entry. | entry*:integer, file*
danger delete_entry | Delete an entry for good. | entry*:integer
danger reset_month | Delete every entry of a month so it can be imported again. | month*`,
  trips: `read list_trips | Trips, past and planned. | year:integer
read get_trip | A trip with its days, places and bookings. | id*:integer
read search_places | Places you saved, by name or by distance. | query, near, km:number
write plan_day | Put places into a day, in an order that makes sense. | trip*:integer, date*, places*:array
write add_booking | Save a booking with its reference. | trip*:integer, kind*, reference
danger cancel_booking | Cancel a booking with the provider. | id*:integer`,
  library: `read search_notes | Search the notes by meaning and by words. | query*, limit:integer
read get_note | A note in full. | id*:integer
read list_books | Books, with how far you are in each. | status
read get_book | One book with its highlights. | id*:integer
read list_highlights | Highlights of one book or all of them. | book:integer, limit:integer
write add_note | Write a new note. | title*, text*, tags:array
write append_note | Add text to the end of a note. | id*:integer, text*
write set_progress | Note the page you have reached. | book*:integer, page*:integer
danger trash_note | Move a note to the trash. | id*:integer`,
  photos: `read search_photos | Find photos by what is in them, by place or by date. | query*, from, to, limit:integer
read get_photo | One photo, resized. | id*, width:integer
read list_albums | Every album with its size. |
write create_album | Make an album from photos. | name*, photos*:array
write add_tags | Tag photos. | photos*:array, tags*:array
write share_album | Make a link to an album. | album*:integer, days:integer
danger delete_photos | Delete photos from every album. | photos*:array`,
  chores: `read list_chores | Chores with who does them and when. | who
write done | Tick a chore off. | id*:integer
write assign | Give a chore to somebody. | id*:integer, who*
danger remove_chore | Remove a chore and its history. | id*:integer`,
  weather: `read get_forecast | The forecast for a place, by the hour or by the day. | place*, days:integer
read get_rain | Will it rain in the next two hours? | place*
read get_history | What the weather was on a date. | place*, date*`,
  postbox: `read list_messages | Messages in a folder, newest first. | folder, limit:integer
read search_messages | Search every folder. | query*, from, to
read get_message | A message with its attachments. | id*
write create_draft | Write a draft. It is not sent. | to*:array, subject*, text*
write file_message | Move a message to a folder. | id*, folder*
danger send_draft | Send a draft. | id*
danger empty_trash | Delete everything in the trash. |`,
  workbench: `read list_projects | Projects with their last build. |
read read_log | The end of a build log. | build*:integer, lines:integer
write build | Build a project. | project*, target
danger run_script | Run one of the project's own scripts. | project*, script*, args:array
danger reset_project | Throw away every change since the last commit. | project*`,
};

const APPS = [
  ["recipes", "Recipes", "What you cook, and what to buy for it.", "#FF9F68", { state: "on", mode: "on_demand", unit: "compose:recipes", sleeps: 12, calls: 23, last: -3, note: "Two of us eat no mushrooms." }],
  ["garden", "Garden", "Beds, plants and when they were last watered.", "#8CCB5E", { state: "off", mode: "off", unit: "compose:garden", since: -4300 }],
  ["ledger", "Ledger", "Accounts, entries and receipts.", "#6EC6B8", { state: "on", mode: "always", unit: "compose:ledger", calls: 9, last: -41, since: -9000, outside: "The scanner on my phone sends receipts to it.", note: "Amounts are in euros. Never book anything older than this year." }],
  ["trips", "Trips", "Trips, places and bookings.", "#5AA9E6", { state: "asleep", mode: "on_demand", unit: "compose:trips", calls: 2, last: -260 }],
  ["library", "Library", "Notes, books and highlights.", "#C9A0F0", { state: "on", mode: "always", unit: null, calls: 41, last: -1, since: -20000 }],
  ["photos", "Photos", "Every photo, searchable by what is in it.", "#F27BA5", { state: "on", mode: "on_demand", unit: "user:photos", held: true, calls: 6, last: -75, since: -90 }],
  ["chores", "Chores", "Who does what, and when.", "#F2C94C", { state: "disconnected", mode: "disconnected", unit: "compose:chores", since: -11000 }],
  ["weather", "Weather", "Forecasts and past weather.", "#7FB7D9", { state: "asleep", mode: "on_demand", stdio: true, calls: 4, last: -130 }],
  ["postbox", "Postbox", "Your mail: read, file and draft.", "#E5534B", { state: "down", mode: "always", unit: "compose:postbox", since: -18, calls: 11, failed: 3, last: -19, error: "It answered 502 twice in a row." }],
  ["workbench", "Workbench", "Your projects, their builds and scripts.", "#B8B08D", { state: "asleep", mode: "on_demand", unit: "compose:workbench", wake: "ask", calls: 7, last: -180, note: "Never run a script on a Friday." }],
];

function parseTools(slug, text) {
  return text.split("\n").map((row, i) => {
    const [head, description, args = ""] = row.split("|").map((p) => p.trim());
    const [kind, name] = head.split(" ");
    const list = args.split(",").map((a) => a.trim()).filter(Boolean).map((a) => {
      const [label, type = "string"] = a.split(":");
      return { name: label.replace("*", ""), type, required: label.endsWith("*"), description: "" };
    });
    const calls = kind === "danger" ? (i + slug.length) % 2 : ((i * 7 + slug.length * 5) % 9 === 0 || slug === "chores" ? 0 : ((i * 37 + slug.length * 11) % 58) + 1);
    return {
      app: slug, name, ref: `${slug}.${name}`, title: name.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()), description, args: list,
      kind, tokens: 74 + Math.ceil(description.length / 4) + list.length * 34, calls_30d: calls,
      errors_30d: calls > 30 && i % 3 === 0 ? 2 : 0, last_called_at: calls ? at(-60 * (i + 1) * 3) : null,
    };
  });
}

export const allTools = Object.entries(TOOLS).flatMap(([slug, text]) => parseTools(slug, text));

export function buildApps() {
  return APPS.map(([slug, name, about, color, o], i) => {
    const tools = allTools.filter((t) => t.app === slug);
    return {
      id: i + 1, slug, name, about, color,
      transport: o.stdio ? "stdio" : "http", url: o.stdio ? "" : `http://127.0.0.1:${9001 + i}/mcp`, auth: o.stdio ? "none" : "bearer",
      header_name: "", has_key: !o.stdio, key_tail: o.stdio ? "" : ["x9Qz", "k2Lm", "77Tb", "pW3e", "a0Rc"][i % 5],
      command: o.stdio ? "npx" : "", args: o.stdio ? ["-y", "@example/weather-mcp"] : [], env_names: o.stdio ? ["WEATHER_KEY"] : [],
      state: o.state, state_since: at(o.since ?? -200), error: o.error ?? null, latency_ms: o.state === "on" ? 9 + i * 3 : null,
      mode: o.mode, wake_rule: o.wake ?? "auto", idle_minutes: 15, held: Boolean(o.held), sleeps_at: o.sleeps ? at(o.sleeps) : null, wake_ms: o.unit || o.stdio ? 2100 + i * 160 : null,
      power: { kind: o.stdio ? "stdio" : o.unit ? "helper" : "none", unit: o.unit ?? null, can: Boolean(o.stdio || o.unit) },
      outside_use: Boolean(o.outside), outside_note: o.outside ?? "", note: o.note ?? "",
      tools: tools.length, tokens_direct: tools.reduce((n, t) => n + t.tokens, 0) + 180, refreshed_at: at(-190),
      last_call_at: o.last ? at(o.last) : null, calls_24h: o.calls ?? 0, errors_24h: o.failed ?? 0, builtin: false,
    };
  });
}

export const GUIDES = {
  recipes: "# Recipes\n\nAmounts are for **two people** unless you ask otherwise.\n\n- Use `search_recipes` before `list_recipes`; it is faster.\n- `plan_week` never repeats a dinner within ten days.\n\n```\nplan_week(people=2, avoid=[\"mushrooms\"])\n```",
  library: "Search first, then read. `search_notes` finds by meaning, so ask it a question.\n\nQuote a note's title when you use it.",
  postbox: "Drafts are never sent by themselves. <b>send_draft</b> is a separate step.",
  workbench: "1. `list_projects` shows the names.\n2. `build` answers when the build is done.\n3. `read_log` shows what went wrong.",
};

export const CATALOG = [
  ["recipes", "Recipes", "What you cook, and what to buy for it.", "#FF9F68", "rcp_", "Recipes, Settings, Keys", true],
  ["library", "Library", "Notes, books and highlights.", "#C9A0F0", "lib_", "Library, Settings, API", true],
  ["sketchpad", "Sketchpad", "Drawings and whiteboards.", "#F7A072", "skp_", "Sketchpad, your picture, Keys", true],
  ["radio", "Radio", "Stations and recordings.", "#9ADCF0", "rad_", "Radio, Settings, Keys", true],
  ["cellar", "Cellar", "What is in the cellar, and until when it is good.", "#B56576", "cel_", "Cellar, Account", false],
];

export const INSTRUCTIONS = "Ask before you delete, send or buy anything.\nAnswer in British English and keep it short.\nDates are day first. The week starts on Monday.\nWhen a tool fails, say what failed. Never pretend it worked.";

export const GATEWAY_TOOLS = [
  ["apps", "The person's apps, one line each: name, state, what it is for.", 48],
  ["request_apps", "Ask for the apps a task needs, with the reason. Wakes them or asks the person.", 118],
  ["find_tools", "Find tools by what they do. Answers with names and arguments.", 112],
  ["describe_tools", "Full description and arguments of up to ten tools.", 84],
  ["call", "Run a tool: tool=\"app.tool\", arguments={}. NOT DONE means it did not happen.", 176],
  ["app_guide", "The person's note about an app, and the app's own instructions.", 58],
];
