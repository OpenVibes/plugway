"""Looks at a call's arguments before the app does, so a small mistake costs one clear answer instead of a puzzling one."""

from __future__ import annotations

from difflib import get_close_matches
from typing import Any

from jsonschema.exceptions import best_match
from jsonschema.validators import Draft202012Validator, extend, validator_for
from referencing import Registry

from .foreign import loads, whole
from .secret import secret_name

LOOSE = ("patternProperties", "allOf", "anyOf", "oneOf", "$ref", "if")
NO_FETCHING: Registry[Any] = Registry()         # a $ref to an address must not make Plugway load it
NAMED = ("properties", "$defs", "definitions", "dependentSchemas")     # their keys are names, not keywords
VALUES = ("enum", "const", "default", "examples")
# An app's schema runs on Plugway's own time. Regular expressions can take for ever, and these follow references unbounded.
LEFT_OUT = ("$schema", "pattern", "patternProperties", "$dynamicRef", "$recursiveRef", "unevaluatedProperties", "unevaluatedItems")
MOST_REFS = 1000                # followed while looking at one call
LONGEST_NAME = 100


class BadArguments(Exception):
    pass


def as_object(value: Any) -> dict[str, Any]:
    """Arguments as an object; small models often send them as a JSON string."""
    for _ in range(2):
        if value is None or value == "":
            return {}
        if isinstance(value, dict):
            try:
                return whole(value)
            except ValueError as e:
                raise BadArguments(f"The arguments are {e}.") from None
        if not isinstance(value, str):
            break
        try:
            value = loads(value)
        except ValueError:
            break
    raise BadArguments("arguments must be a JSON object.")


class _TooMuch(Exception):
    pass


class Checker:
    """One schema, without the parts that could keep Plugway busy. Those are the app's to judge."""

    def __init__(self, schema: dict[str, Any]) -> None:
        base = validator_for(schema, default=Draft202012Validator)
        self.kind = extend(base, {"$ref": self._ref})
        self.follow = base.VALIDATORS["$ref"]
        self.schema = _tame(schema)
        self.shared = {k: self.schema[k] for k in ("$defs", "definitions") if k in self.schema}
        self.refs = 0

    def _ref(self, validator: Any, ref: Any, instance: Any, schema: Any) -> Any:
        self.refs += 1
        if self.refs > MOST_REFS:
            raise _TooMuch
        return self.follow(validator, ref, instance, schema)

    def on(self, schema: dict[str, Any]) -> Any:
        return self.kind(schema, registry=NO_FETCHING)

    def fits(self, name: str, value: Any) -> bool:
        return self.on({**self.shared, **self.schema["properties"][name]}).is_valid(value)


def _tame(schema: Any) -> Any:
    if isinstance(schema, list):
        return [_tame(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for k, v in schema.items():
        if k in LEFT_OUT or (k == "additionalProperties" and "patternProperties" in schema):
            continue
        out[k] = v if k in VALUES else {n: _tame(s) for n, s in v.items()} if k in NAMED and isinstance(v, dict) else _tame(v)
    return out


def _said(problem: Any) -> str:
    """The message without the value where that could be long or a secret: it also ends up in the log."""
    if isinstance(problem.instance, (dict, list)) or any(secret_name(p) for p in problem.absolute_path):
        return problem.message.replace(repr(problem.instance), "this value")
    return problem.message


def checked(schema: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    """The arguments, with numbers and lists that came as text put right. Raises BadArguments with what is wrong."""
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    try:
        out, checker = dict(args), Checker(schema)
        for k, v in args.items():
            if isinstance(v, str) and isinstance(props.get(k), dict) and not checker.fits(k, v):
                try:
                    better = loads(v)
                except ValueError:
                    continue
                if checker.fits(k, better):
                    out[k] = better
        problem = best_match(checker.on(checker.schema).iter_errors(out))
    except Exception:       # noqa: BLE001 - a broken schema is the app's mistake; the app judges the arguments itself
        return args
    if problem is not None:
        where = ".".join(str(p) for p in problem.absolute_path)
        raise BadArguments(f"{where + ': ' if where else ''}{_said(problem)[:300]}")
    if props and "additionalProperties" not in schema and not any(k in schema for k in LOOSE):
        for k in out:
            if k not in props:
                near = get_close_matches(k[:LONGEST_NAME], [p for p in props if len(p) <= LONGEST_NAME][:200], 1, 0.5)
                raise BadArguments(f"There is no argument called {k[:60]}." + (f" Did you mean {near[0]}?" if near else ""))
    return out
