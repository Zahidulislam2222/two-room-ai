"""Search everything the outside AI has seen for every private value in the records."""

import contextlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .config import Profile

SHORTEST = 4  # parts of a name such as "Lee" match ordinary words; the full name is always searched


@dataclass(frozen=True)
class Proof:
    values: int
    files: int
    characters: int
    hits: dict[str, list[str]]
    dates: dict[str, list[str]]  # a date alone also turns up in ordinary text, so the owner looks at these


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
        note = record.get(profile.note_field, "")
        values |= {s.strip() for s in re.split(r"(?<=[.;])\s+", note) if len(s.strip()) >= 20}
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
    hits: dict[str, list[str]] = {}
    dates: dict[str, list[str]] = {}
    for value in sorted(values):
        word = re.compile(r"(?<!\w)" + re.escape(value.casefold()) + r"(?!\w)")
        where = [f.name for f, text in texts.items() if word.search(text)]
        if where:
            (dates if value in days else hits)[value] = where
    return Proof(len(values), len(files), sum(map(len, texts.values())), hits, dates)
