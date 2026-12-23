"""/api/docs: every address of the REST API on one plain page. FastAPI's own page runs a script from another host, and on
this origin such a script could do everything the signed-in person can."""

from __future__ import annotations

from html import escape
from typing import Any

STYLE = """
:root{color-scheme:light dark;--ground:#fbf5ea;--text:#2a0810;--dim:#75605a;--line:#e7dac6;--panel:#fff}
@media(prefers-color-scheme:dark){:root{--ground:#160b0e;--text:#f6ecda;--dim:#b9a79c;--line:#3a2529;--panel:#211316}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:60rem;padding:2rem 1rem 4rem;background:var(--ground);color:var(--text);font:16px/1.5 system-ui,sans-serif}
h1{margin:0}h2{margin:2.2rem 0 .6rem;font-size:1.15rem;text-transform:capitalize}
a{color:inherit}p{max-width:42rem}code{font:.88rem/1.5 ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere}
ul{list-style:none;margin:0;padding:0;background:var(--panel);border:1px solid var(--line);border-radius:10px}
li{display:grid;grid-template-columns:4.6rem 1fr;gap:.1rem .5rem;padding:.6rem .9rem}li+li{border-top:1px solid var(--line)}
li small{grid-column:2;color:var(--dim);font-size:.88rem}
"""
HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Plugway API</title><link rel="icon" href="/app/icon.svg"><style>{style}</style></head><body><h1>Plugway API</h1>
<p>Send <code>Authorization: Bearer pwk_…</code>, a key with the scope full or read. Everything is JSON, also as a schema:
<a href="/api/openapi.json">openapi.json</a>. Agents don't need any of this: they connect to <code>/mcp</code>.</p>"""


def _kind(schema: dict[str, Any]) -> str:
    if "$ref" in schema:
        return "object"
    if options := schema.get("anyOf"):
        return " or ".join(dict.fromkeys(k for o in options if (k := _kind(o)) != "null"))
    if "enum" in schema or "const" in schema:
        return ", ".join(str(v) for v in schema.get("enum") or [schema["const"]] if v != "")
    return f"list of {_kind(schema['items'])}" if schema.get("type") == "array" and schema.get("items") else str(schema.get("type") or "any")


def _fields(names: list[tuple[str, dict[str, Any], bool]]) -> str:
    return " · ".join(f"<code>{escape(n)}{'*' if needed else ''}</code> {escape(_kind(s))}" for n, s, needed in names)


def _body(op: dict[str, Any], models: dict[str, Any]) -> list[tuple[str, dict[str, Any], bool]]:
    schema = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
    model = models.get(str(schema.get("$ref", "")).rpartition("/")[2], schema)
    return [(n, s, n in model.get("required", ())) for n, s in model.get("properties", {}).items()]


def api_page(schema: dict[str, Any]) -> str:
    models, groups = schema.get("components", {}).get("schemas", {}), dict[str, list[str]]()
    for path, methods in schema["paths"].items():
        for method, op in methods.items():
            asked = [(p["name"], p.get("schema", {}), bool(p.get("required"))) for p in op.get("parameters", []) if p.get("in") == "query"]
            lines = [f"{title}: {_fields(names)}" for title, names in (("Query", asked), ("Body", _body(op, models))) if names]
            groups.setdefault((op.get("tags") or ["other"])[0], []).append(
                f"<li><b>{method.upper()}</b><code>{escape(path)}</code>{''.join(f'<small>{line}</small>' for line in lines)}</li>")
    parts = [f"<h2>{escape(tag)}</h2><ul>{''.join(rows)}</ul>" for tag, rows in groups.items()]
    return HEAD.replace("{style}", STYLE) + "".join(parts) + "<p>* is required.</p></body></html>"
