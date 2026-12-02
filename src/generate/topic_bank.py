"""Topic bank: load and lint (blueprint 3.1)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..settings import ROOT

BANK_PATH = ROOT / "data" / "topic_bank" / "topics.yaml"

STOP = set("a an the and or but if of to in on at for with by from as is are be been was were it its this that these those "
           "i my me we our you your they their there not no do does did so than then when while which who whom".split())
FIRST_PERSON = {"i", "my", "me", "we", "our", "us", "i'm", "ive", "i've"}
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@dataclass
class Topic:
    id: str
    title: str
    area: str
    tags: list[str]
    ticket: list[str]
    article: list[str]
    steps: list[str]


def load_bank(path: Path = BANK_PATH) -> list[Topic]:
    raw = yaml.safe_load(Path(path).read_text())["topics"]
    return [Topic(id=t["id"], title=t["title"], area=t["area"], tags=t["tags"], ticket=t["ticket"],
                  article=t["article"], steps=t["steps"]) for t in raw]


def content_words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in STOP and len(w) > 1}


def jaccard(a: str, b: str) -> float:
    A, B = content_words(a), content_words(b)
    return len(A & B) / len(A | B) if A | B else 0.0


def lint(topics: list[Topic] | None = None) -> list[str]:
    """Return rule violations (empty list = the bank is valid)."""
    topics = topics or load_bank()
    errs: list[str] = []
    if len(topics) != 30:
        errs.append(f"bank has {len(topics)} topics, expected 30")
    ids = [t.id for t in topics]
    if len(set(ids)) != len(ids):
        errs.append("duplicate topic ids")
    for t in topics:
        if len(t.ticket) != 3 or len(t.article) != 3:
            errs.append(f"{t.id}: needs exactly 3 ticket and 3 article phrasings")
        if not 3 <= len(t.steps) <= 5:
            errs.append(f"{t.id}: needs 3 to 5 steps, has {len(t.steps)}")
        if not 1 <= len(t.tags) <= 3:
            errs.append(f"{t.id}: needs 1 to 3 tags")
        for g in t.tags:
            if not SLUG.match(g):
                errs.append(f"{t.id}: tag {g!r} is not a lower-case hyphenated slug")
        for p in t.ticket:                       # rule 1: disjoint phrasing
            for a in t.article:
                if p.strip().lower() == a.strip().lower():
                    errs.append(f"{t.id}: ticket and article phrasings share a sentence: {p!r}")
                j = jaccard(p, a)
                if j > 0.5:
                    errs.append(f"{t.id}: Jaccard {j:.2f} > 0.5 between {p!r} and {a!r}")
        for a in t.article:                      # rule 2: impersonal articles
            if set(re.findall(r"[a-z']+", a.lower())) & FIRST_PERSON:
                errs.append(f"{t.id}: article phrasing is not impersonal: {a!r}")
        for s in t.steps:                        # rule 3: one short action each, impersonal
            if len(s.split()) > 25:
                errs.append(f"{t.id}: step has {len(s.split())} words (max 25): {s!r}")
            if set(re.findall(r"[a-z']+", s.lower())) & FIRST_PERSON:
                errs.append(f"{t.id}: step is not impersonal: {s!r}")
    return errs


def short_steps(topics: list[Topic] | None = None) -> list[str]:
    """Informational only: steps under 8 words (the blueprint's own starter topics contain some)."""
    topics = topics or load_bank()
    return [f"{t.id}: {s}" for t in topics for s in t.steps if len(s.split()) < 8]


def tag_map(topics: list[Topic] | None = None) -> list[tuple[str, str]]:
    topics = topics or load_bank()
    return sorted({(g, t.id) for t in topics for g in t.tags})
