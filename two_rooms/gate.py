"""The slot in the wall: every question the outside AI may ask, and nothing else."""

import re
import threading
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import local_ai, runner
from .answers import HIDDEN, counts, number, shape
from .audit import Audit
from .config import Profile
from .invent import invent

CHOICE = re.compile(r"[a-z][a-z ]{0,23}")


class Refused(ValueError):
    """Shown to the outside AI. The text never contains anything from a record."""


@dataclass
class Program:
    id: str
    purpose: str
    source: str
    state: str = "waiting for the owner"
    rows: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    line: int = 0


class Gate:
    def __init__(self, profile: Profile, audit: Audit) -> None:
        self.profile, self.audit = profile, audit
        self.records: list[dict[str, str]] = []
        self.programs: dict[str, Program] = {}
        self.asked = 0
        self._busy = threading.Lock()

    # ---- what the outside AI can call -------------------------------------------------
    def tools(self) -> list[dict[str, Any]]:
        def tool(name: str, text: str, props: dict[str, Any] | None = None) -> dict[str, Any]:
            props = props or {}
            return {"name": name, "description": text,
                    "inputSchema": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}
        word = {"type": "string"}
        return [
            tool("describe_records", "Field names, field kinds and the number of records. No values."),
            tool("invent_records", "Made-up records with the same fields, to build and test with.",
                 {"how_many": {"type": "integer", "minimum": 1, "maximum": 50}}),
            tool("show_formats", "How the values of a date or phone field are written: digits become 9, letters become A.", {"field": word}),
            tool("ask_the_notes", "The local AI reads every note and picks one of your choices. You get how many of each. It is a small model: "
                 "name the choices inside the question, use three clearly different ones, and treat the counts as an estimate.",
                 {"question": word, "choices": {"type": "array", "items": word, "minItems": 2, "maxItems": 4}}),
            tool("offer_program", "Offer a Python program with 'def run(records, today)' that returns a list of dicts. "
                 "records is a list of dicts of text, today is a date. The owner reads it and runs it on the real records.",
                 {"purpose": word, "source": word}),
            tool("program_result", "Whether an offered program finished or failed. On failure: the kind of error and the line.", {"id": word}),
        ]

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        methods: dict[str, Callable[..., dict[str, Any]]] = {
            "describe_records": self._describe, "invent_records": self._invent, "show_formats": self._formats,
            "ask_the_notes": self._ask, "offer_program": self._offer, "program_result": self._result,
        }
        if name not in methods:
            raise Refused("there is no such question")
        if not self.records:
            raise Refused("the records room is closed; the owner has to open it")
        asked = name + (": " + str(args.get("question") or args.get("field") or args.get("purpose") or args.get("id"))[:300] if args else "")
        try:
            answer = methods[name](**args)
        except (Refused, local_ai.LocalAIError) as error:
            self.audit.add("outside AI", asked, f"refused: {error}")
            raise Refused(str(error)) from error
        except TypeError as error:
            self.audit.add("outside AI", asked, "refused: wrong question form")
            raise Refused("the question form is not filled in correctly") from error
        self.audit.add("outside AI", asked, self._short(name, answer))
        return answer

    @staticmethod
    def _short(name: str, answer: dict[str, Any]) -> str:
        if name == "invent_records":
            return f"{len(answer['records'])} made-up records"
        if name == "describe_records":
            return f"{len(answer['fields'])} field names, {answer['how_many']} records"
        return ", ".join(f"{k}: {v}" for k, v in (answer.get("counts") or answer.get("formats") or answer).items())

    def _describe(self) -> dict[str, Any]:
        shown = [{"name": f.name, "kind": f.kind, "show_formats": f.show_format} for f in self.profile.fields]
        return {"fields": shown, "how_many": number(len(self.records), self.profile.limits.smallest_count),
                "all_values_are_text": True}

    def _invent(self, how_many: int) -> dict[str, Any]:
        if not isinstance(how_many, int) or not 1 <= how_many <= 50:
            raise Refused("ask for 1 to 50 made-up records")
        return {"records": invent(self.profile, how_many)}

    def _formats(self, field: str) -> dict[str, Any]:
        if not any(f.name == field and f.show_format for f in self.profile.fields):
            raise Refused("formats are not shown for this field")
        found = Counter(shape(r.get(field, "")) for r in self.records)
        smallest = self.profile.limits.smallest_count
        return {"formats": {s: n if n >= smallest else "a few" for s, n in found.most_common(12)}}

    def _ask(self, question: str, choices: list[str]) -> dict[str, Any]:
        limits = self.profile.limits
        if not isinstance(question, str) or not 5 <= len(question) <= limits.question_chars:
            raise Refused(f"a question has 5 to {limits.question_chars} characters")
        if not isinstance(choices, list) or not 2 <= len(set(map(str, choices))) == len(choices) <= 4 \
                or not all(isinstance(c, str) and CHOICE.fullmatch(c) for c in choices):
            raise Refused("give 2 to 4 different choices in plain small letters")
        if self.asked >= limits.questions_per_session:
            raise Refused("no questions left in this session")
        with self._busy:
            self.asked += 1
            found = Counter(local_ai.choose(self.profile.ai, r[self.profile.note_field], question, choices) for r in self.records)
        return {"counts": counts(found, choices, limits.smallest_count), "exact": False}

    def _offer(self, purpose: str, source: str) -> dict[str, Any]:
        limits = self.profile.limits
        if len(self.programs) >= limits.programs_per_session:
            raise Refused("no programs left in this session")
        found = runner.problems(source, limits.program_bytes)
        if found:
            raise Refused("; ".join(found[:5]))
        program = Program(uuid.uuid4().hex[:8], purpose[:200], source)
        self.programs[program.id] = program
        return {"id": program.id, "state": program.state}

    def _result(self, id: str) -> dict[str, Any]:
        program = self.programs.get(id)
        if not program:
            raise Refused("there is no program with this id")
        if program.state == "failed":
            return {"state": "failed", "error": program.error, "line": program.line}
        if program.state == "finished":
            return {"state": "finished", "rows_for_the_owner": number(len(program.rows), self.profile.limits.smallest_count)}
        return {"state": program.state}

    # ---- what only the owner can do ----------------------------------------------------
    def decide(self, program_id: str, yes: bool, today: date | None = None) -> Program:
        program = self.programs[program_id]
        if program.state != "waiting for the owner":
            raise Refused("this program was already decided")
        if not yes:
            program.state = "refused by the owner"
        else:
            done = runner.run(program.source, self.records, (today or date.today()).isoformat(), self.profile.limits.program_seconds)
            program.state = "finished" if done.ok else "failed"
            program.rows, program.error, program.line = done.rows, done.error, done.line
        self.audit.add("owner", f"program {program.id}: {program.purpose}", program.state)
        return program


__all__ = ["HIDDEN", "Gate", "Program", "Refused"]
