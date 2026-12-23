"""Finding a tool from a few plain words: BM25 over names, titles, descriptions, argument names, app names and notes."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Iterable

from .apps import Apps, Tool
from .kinds import split_name

K1, B = 1.4, 0.6
WEIGHTS = {"name": 3.2, "title": 1.6, "app": 1.8, "description": 1.0, "args": 0.7, "about": 0.35}
WORTH = 0.2                 # a result this much worse than the best one is noise
SYNONYM = 0.55              # what a related word counts, compared to the word itself
STOP = set("a an the of to in on at for from with and or is are be it its this that these those my me i you your we our what which who how "
           "do does did can could would should will please all any some there their them as by into about one want need use using".split())
GROUPS = [g.split() for g in (
    "delete remove trash erase discard", "create add new make insert", "edit update change modify set rename", "find search lookup query",
    "show get read view open fetch display", "list all browse overview", "email mail message letter inbox", "send post deliver",
    "picture photo image snapshot", "money spend expense cost payment budget transaction", "schedule plan calendar agenda",
    "task chore todo job", "trip travel journey itinerary", "book novel title", "plant flower crop vegetable", "recipe meal dish cook dinner",
    "weather forecast rain temperature", "run execute start launch", "stop cancel end abort", "buy purchase shop shopping groceries",
    "note page document doc", "paper article pdf", "build compile render", "log history record", "reply answer respond", "borrow loan lend checkout",
    "finish complete done mark", "new unread unseen recent latest",
    "fail failure error problem crash log", "wipe reset clear purge", "download export", "upload import", "album folder collection", "water irrigate",
    "switch power toggle", "statistics stats summary report total")]


def stem(w: str) -> str:
    """Takes common English endings off, just enough that notes, noting and note meet."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    for end in ("ing", "ed"):
        if w.endswith(end) and len(w) - len(end) >= 3 and re.search("[aeiouy]", w[:-len(end)]):
            w = w[:-len(end)]
            w = w[:-1] if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz" else w
            return w.rstrip("e") if len(w) > 3 else w
    if len(w) > 4 and w.endswith(("ses", "xes", "zes", "ches", "shes")):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


RELATED: dict[str, set[str]] = {}
for group in GROUPS:
    stems = {stem(w) for w in group}
    for w in stems:
        RELATED.setdefault(w, set()).update(stems - {w})


def terms(text: str) -> list[str]:
    return [stem(w) for w in split_name(text) if w not in STOP]


@dataclass(frozen=True, slots=True)
class Doc:
    tool: Tool
    weights: dict[str, float]
    own: frozenset[str]         # the words of the tool itself, without those its app lends to all of its tools
    size: float


def make_doc(tool: Tool, app_name: str, app_words: str) -> Doc:
    props = tool.schema.get("properties")
    fields = {"name": tool.name, "title": tool.title, "app": f"{app_name} {tool.app}", "description": tool.description[:4000],
              "args": " ".join(props) if isinstance(props, dict) else "", "about": app_words}
    weights: dict[str, float] = {}
    for field, text in fields.items():
        found = Counter(terms(text))
        if field in ("app", "about"):
            found = Counter(set(found))
        for w, n in found.items():
            weights[w] = weights.get(w, 0) + WEIGHTS[field] * n
    own = frozenset(terms(" ".join(text for field, text in fields.items() if field not in ("app", "about"))))
    return Doc(tool, weights, own, sum(weights.values()) or 1.0)


class Search:
    def __init__(self, apps: Apps, builtin: Callable[[], Iterable[Tool]]) -> None:
        self.apps, self.builtin = apps, builtin
        self._made_for = -1
        self._docs: list[Doc] = []
        self._holders: Counter[str] = Counter()
        self._mean = 1.0

    def _refresh(self) -> None:
        if self._made_for == self.apps.version:
            return
        self._docs = [make_doc(t, a["name"], f"{a['about']} {a['note']}") for a in self.apps.connected() for t in self.apps.tools(a["id"])]
        self._docs += [make_doc(t, "Plugway", "") for t in self.builtin()]
        self._holders = Counter(w for d in self._docs for w in d.own)
        self._mean = sum(d.size for d in self._docs) / max(1, len(self._docs))
        self._made_for = self.apps.version

    def find(self, query: str, allowed: Callable[[Tool], bool], limit: int = 8) -> list[Tool]:
        """The best tools for a query among those `allowed` lets through, best first."""
        self._refresh()
        asked = list(dict.fromkeys(terms(query)))[:24]
        if not asked:
            return []
        scored = []
        for d in self._docs:
            s = self._score(d, asked)
            if s > 0 and allowed(d.tool):
                scored.append((-s, d.tool.ref, d.tool))
        scored.sort(key=lambda x: x[:2])
        return [t for s, _, t in scored[:limit] if s <= scored[0][0] * WORTH]

    def _score(self, d: Doc, asked: list[str]) -> float:
        total, hits = 0.0, 0.0
        for w in asked:
            best, own = self._term(d, w), w in d.own
            for other in RELATED.get(w, ()):
                best, own = max(best, SYNONYM * self._term(d, other)), own or other in d.own
            total += best
            hits += 1 if own else 0.5 if best else 0
        return total * (0.5 + 0.5 * hits / len(asked))      # a tool that covers more of the question wins

    def _term(self, d: Doc, w: str) -> float:
        tf = d.weights.get(w, 0.0)
        if not tf:
            return 0.0
        n = len(self._docs)
        idf = math.log(1 + (n - self._holders[w] + 0.5) / (self._holders[w] + 0.5))
        return idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * d.size / self._mean))
