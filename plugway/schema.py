"""The database schema as a list of migrations. To change it, append a script; never edit one that has shipped."""

from __future__ import annotations

V1 = """
CREATE TABLE users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  password TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'member',          -- owner | member
  created_at REAL NOT NULL
);

CREATE TABLE sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  hash TEXT UNIQUE NOT NULL,
  device TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL, last_used_at REAL NOT NULL, expires_at REAL NOT NULL
);

CREATE TABLE profiles(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  is_default INTEGER NOT NULL DEFAULT 0,
  mode TEXT NOT NULL DEFAULT 'compact',         -- compact | direct
  apps TEXT NOT NULL DEFAULT '"all"',           -- "all" or a list of app ids
  set_id INTEGER,
  read_only INTEGER NOT NULL DEFAULT 0,
  wake TEXT NOT NULL DEFAULT '{}',              -- app id → auto | ask
  pins TEXT NOT NULL DEFAULT '[]',              -- [[app id, tool], …]
  created_at REAL NOT NULL
);
INSERT INTO profiles(name, is_default, created_at) VALUES('Everyday', 1, strftime('%s', 'now'));

CREATE TABLE keys(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  scope TEXT NOT NULL,                          -- agent | full | read
  profile_id INTEGER NOT NULL REFERENCES profiles(id),
  prefix TEXT NOT NULL,
  hash TEXT UNIQUE NOT NULL,
  created_at REAL NOT NULL, last_used_at REAL, last_agent TEXT
);

CREATE TABLE apps(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  about TEXT NOT NULL DEFAULT '',
  about_by TEXT NOT NULL DEFAULT 'app',         -- app (taken from its own instructions) | person
  color TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  transport TEXT NOT NULL DEFAULT 'http',       -- http | stdio
  url TEXT NOT NULL DEFAULT '',
  auth TEXT NOT NULL DEFAULT 'none',            -- bearer | header | none
  header_name TEXT NOT NULL DEFAULT '',
  secret TEXT,                                  -- encrypted
  command TEXT NOT NULL DEFAULT '',
  args TEXT NOT NULL DEFAULT '[]',
  env TEXT,                                     -- encrypted JSON
  mode TEXT NOT NULL DEFAULT 'always',          -- always | on_demand | off | disconnected
  mode_before TEXT,                             -- the mode to go back to on connect
  wake_rule TEXT NOT NULL DEFAULT 'auto',       -- auto | ask
  idle_minutes INTEGER NOT NULL DEFAULT 15,
  held INTEGER NOT NULL DEFAULT 0,
  unit TEXT NOT NULL DEFAULT '',                -- the power helper's unit
  stopped_by_us INTEGER NOT NULL DEFAULT 0,
  outside_use INTEGER NOT NULL DEFAULT 0,
  outside_note TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'on',
  state_since REAL,
  error TEXT,
  latency_ms INTEGER,
  wake_ms INTEGER,
  guide TEXT NOT NULL DEFAULT '',
  server TEXT NOT NULL DEFAULT '',              -- name, version and a mark of the guide, to notice updates
  refreshed_at REAL,
  last_call_at REAL,
  created_at REAL NOT NULL,
  removed_at REAL                               -- in the trash since
);
CREATE UNIQUE INDEX apps_slug ON apps(slug) WHERE removed_at IS NULL;

CREATE TABLE tools(
  app_id INTEGER NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  schema TEXT NOT NULL,
  kind TEXT NOT NULL,                           -- read | write | danger
  tokens INTEGER NOT NULL,
  position INTEGER NOT NULL,
  PRIMARY KEY(app_id, name)
);

CREATE TABLE policies(
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  app_id INTEGER NOT NULL,                      -- 0 is the built-in app plugway
  tool TEXT NOT NULL,
  policy TEXT NOT NULL,                         -- allow | ask | block
  PRIMARY KEY(profile_id, app_id, tool)
);

CREATE TABLE approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                           -- tool | wake
  status TEXT NOT NULL DEFAULT 'pending',       -- pending | allowed | denied | expired
  app_id INTEGER NOT NULL,
  app_slug TEXT NOT NULL, app_name TEXT NOT NULL, app_color TEXT NOT NULL DEFAULT '',
  tool TEXT,
  args TEXT NOT NULL DEFAULT '{}',              -- pretty, secrets hidden
  args_mark TEXT NOT NULL DEFAULT '',           -- keyed hash of the exact arguments
  once_only INTEGER NOT NULL DEFAULT 0,         -- may never become a standing permission
  reason TEXT NOT NULL DEFAULT '',
  agent TEXT NOT NULL DEFAULT '',
  key_id INTEGER, key_name TEXT,
  profile_id INTEGER NOT NULL, profile_name TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL,
  decided_at REAL, decided_by TEXT, decision TEXT,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX approvals_status ON approvals(status);
CREATE INDEX approvals_find ON approvals(key_id, app_id, tool);

CREATE TABLE calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  agent TEXT NOT NULL DEFAULT '',
  key_id INTEGER, key_name TEXT,
  app_id INTEGER NOT NULL, app TEXT NOT NULL,
  tool TEXT NOT NULL,
  args TEXT NOT NULL DEFAULT '',                -- secrets hidden
  ms INTEGER NOT NULL DEFAULT 0,
  chars INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,                         -- ok | error | refused | waiting
  message TEXT, note TEXT,
  cleared INTEGER NOT NULL DEFAULT 0            -- past log_days: only counted, its details are gone
);
CREATE INDEX calls_at ON calls(at);
CREATE INDEX calls_app ON calls(app_id, at);
CREATE INDEX calls_key ON calls(key_id, at);

CREATE TABLE starts(                            -- an agent connected and was given its tools
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL, key_id INTEGER, agent TEXT NOT NULL DEFAULT '',
  through INTEGER NOT NULL, direct INTEGER NOT NULL
);
CREATE INDEX starts_at ON starts(at);

CREATE TABLE activity(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  who TEXT NOT NULL,
  via TEXT NOT NULL,                            -- web | phone | mcp | cli | plugway
  text TEXT NOT NULL,
  app TEXT,
  undo TEXT,                                    -- JSON; keys inside stay encrypted
  undone INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE feed(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  kind TEXT NOT NULL,                           -- approval | answered | down | back
  title TEXT NOT NULL, text TEXT NOT NULL,
  approval_id INTEGER, app TEXT
);

CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""

V2 = """
CREATE TABLE sets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  apps TEXT NOT NULL DEFAULT '[]',              -- app ids
  on_since REAL,                                -- NULL while it is off
  idle_minutes INTEGER NOT NULL DEFAULT 120,
  created_at REAL NOT NULL
);

CREATE TABLE machines(                          -- what `plugway scan` found on a computer
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  os TEXT NOT NULL DEFAULT '',
  seen_at REAL NOT NULL,
  agents TEXT NOT NULL,                         -- without any secret
  secrets TEXT                                  -- encrypted, forgotten after a day
);

ALTER TABLE approvals ADD COLUMN mail_id INTEGER;   -- the question in Ping Mail
"""

MIGRATIONS: list[str] = [V1, V2]
