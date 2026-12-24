"""A log of everything that crossed the slot. Each line carries the hash of the line before it."""

import hashlib
import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

START = "0" * 64


class Audit:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.entries: list[dict[str, Any]] = []
        if path.exists():
            self.entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    @staticmethod
    def _hash(entry: dict[str, Any]) -> str:
        body = {k: v for k, v in entry.items() if k != "hash"}
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    def add(self, who: str, asked: str, answered: str) -> dict[str, Any]:
        with self._lock:
            entry: dict[str, Any] = {
                "n": len(self.entries) + 1, "time": datetime.now(UTC).isoformat(timespec="seconds"),
                "who": who, "asked": asked, "answered": answered,
                "previous": self.entries[-1]["hash"] if self.entries else START,
            }
            entry["hash"] = self._hash(entry)
            with self.path.open("a", encoding="utf-8") as log:
                log.write(json.dumps(entry) + "\n")
            self.entries.append(entry)
            return entry

    def broken_at(self) -> int | None:
        """Number of the first changed line, or None when the whole log is intact."""
        previous = START
        for i, entry in enumerate(self.entries, 1):
            if entry["n"] != i or entry["previous"] != previous or entry["hash"] != self._hash(entry):
                return i
            previous = entry["hash"]
        return None
