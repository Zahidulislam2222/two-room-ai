"""Search everything the outside AI has seen for every private value in the records."""

import contextlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .config import Profile

SHORTEST = 4  # parts of a name such as "Lee" match ordinary words; the full name is always searched
SENTENCE = 20


@dataclass(frozen=True)
class Proof:
    values: int
    files: int
    characters: int
    hits: dict[str, list[str]]
    dates: dict[str, list[str]]  # a date alone also turns up in ordinary text, so the owner looks at these
    shared: dict[str, list[str]]  # sentences whose wording, without the numbers, many notes share: it may cross the wall


def _sentences(note: str) -> set[str]:
    return {s.strip() for s in re.split(r"(?<=[.;])\s+", note) if len(s.strip()) >= SENTENCE}


def _wording(sentence: str) -> str:
    return re.sub(r"\d+", "9", sentence)


def private_values(profile: Profile, records: list[dict[str, str]]) -> set[str]:
    names = [f for f in profile.fields if f.private and f.kind != "note"]
    values: set[str] = set()
    for record in records:
        for f in names:
            value = record.get(f.name, "").strip()
            if not value:
                continue
            values.add(value)
            if f.kind == "text" and f.name in {"name", "client", "opponent"}:
                values |= {part for part in re.split(r"[\s,.]+", value) if len(part) >= SHORTEST}
        values |= _sentences(record.get(profile.note_field, ""))
    return values


def _text(path: Path) -> str:
    """A session file is JSON per line; reading the strings back undoes the escaping."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix != ".jsonl":
        return raw
    parts: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            parts.append(node)
            if node[:1] in "{[":
                with contextlib.suppress(ValueError):
                    walk(json.loads(node))
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for line in raw.splitlines():
        if line:
            walk(json.loads(line))
    return "\n".join(parts)


def search(profile: Profile, records: list[dict[str, str]], places: list[Path]) -> Proof:
    files = [f for p in places for f in ([p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file()))]
    texts = {f: _text(f).casefold() for f in files}
    values = private_values(profile, records)
    days = {r.get(f.name, "").strip() for r in records for f in profile.fields if f.kind == "date"}
    wording = Counter(w for r in records for w in {_wording(s) for s in _sentences(r.get(profile.note_field, ""))})
    hits: dict[str, list[str]] = {}
    dates: dict[str, list[str]] = {}
    shared: dict[str, list[str]] = {}
    for value in sorted(values):
        word = re.compile(r"(?<!\w)" + re.escape(value.casefold()) + r"(?!\w)")
        where = [f.name for f, text in texts.items() if word.search(text)]
        if where:
            common = wording[_wording(value)] >= profile.limits.smallest_count
            (dates if value in days else shared if common else hits)[value] = where
    return Proof(len(values), len(files), sum(map(len, texts.values())), hits, dates, shared)
