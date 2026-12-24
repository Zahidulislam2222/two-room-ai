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
from .answers import about, common_phrases, counts, shape
from .audit import Audit
from .config import Profile
from .invent import invent

NO_ANSWER = "could not tell"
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
    message: str = ""  # what the owner chose to tell the other side
    left_out: dict[str, list[int]] = field(default_factory=dict)  # local AI's choice -> records the list left out, for the owner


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
            tool("show_formats", "How the values of a date or phone field are written, without the values.", {"field": word}),
            tool("common_phrases", "Phrases that at least as many different notes share as the smallest count allows. Read these before you "
                 "write a program that searches the notes; people write the same thing in different ways."),
            tool("ask_the_notes", "The local AI reads every note and picks one of your choices. You get how many of each. It is a small model: "
                 "name the choices inside the question, use three clearly different ones, and treat the counts as an estimate.",
                 {"question": word, "choices": {"type": "array", "items": word, "minItems": 2, "maxItems": 4}}),
            tool("offer_program", "Offer a Python program with 'def run(records, today)' that returns a list of dicts. "
                 "records is a list of dicts of text, today is a date. The owner reads it and runs it on the real records.",
                 {"purpose": word, "source": word}),
            tool("program_result", "Whether the owner ran the program, and the owner's message about it. You are not told by the program itself.",
                 {"id": word}),
        ]

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        methods: dict[str, Callable[..., dict[str, Any]]] = {
            "describe_records": self._describe, "invent_records": self._invent, "show_formats": self._formats,
            "ask_the_notes": self._ask, "offer_program": self._offer, "program_result": self._result,
            "common_phrases": self._phrases,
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
        if name == "common_phrases":
            return f"{len(answer['phrases'])} phrases that many notes share"
        return ", ".join(f"{k}: {v}" for k, v in (answer.get("counts") or answer.get("formats") or answer).items())

    def _describe(self) -> dict[str, Any]:
        shown = [{"name": f.name, "kind": f.kind, "show_formats": f.show_format} for f in self.profile.fields]
        return {"fields": shown, "how_many": about(len(self.records)),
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
        return {"formats": {s: about(n) for s, n in found.most_common() if n >= smallest},
                "legend": "9: one or two digits, 9999: four digits, A and a: letters. "
                          f"Ways used by {smallest - 1} or fewer records are never shown, so always handle a value you cannot read."}

    def _phrases(self) -> dict[str, Any]:
        private = [f.name for f in self.profile.fields if f.private and f.kind == "text"]
        words = {w for r in self.records for name in private for w in re.findall(r"[^\W\d_]+", r.get(name, "").lower())}
        notes = [r.get(self.profile.note_field, "") for r in self.records]
        found = common_phrases(notes, words, self.profile.limits.smallest_count)
        return {"phrases": {p: about(n) for p, n in found.items()}, "digits_are_shown_as": "9"}

    def _ask(self, question: str, choices: list[str]) -> dict[str, Any]:
        if self.asked >= self.profile.limits.questions_per_session:
            raise Refused("no questions left in this session")
        self.asked += 1
        found = Counter(self._sort(list(range(len(self.records))), question, choices))
        return {"counts": counts(found, choices, self.profile.limits.smallest_count), "exact": False}

    def _sort(self, which: list[int], question: str, choices: list[str]) -> list[str]:
        """The local AI picks a choice for each of these records."""
        limits = self.profile.limits
        if not isinstance(question, str) or not 5 <= len(question) <= limits.question_chars:
            raise Refused(f"a question has 5 to {limits.question_chars} characters")
        if not isinstance(choices, list) or not 2 <= len(set(map(str, choices))) == len(choices) <= 4 \
                or not all(isinstance(c, str) and CHOICE.fullmatch(c) for c in choices):
            raise Refused("give 2 to 4 different choices in plain small letters")
        with self._busy:
            return [self._pick(self.records[i][self.profile.note_field], question, choices) for i in which]

    def _pick(self, note: str, question: str, choices: list[str]) -> str:
        """One note the local AI cannot sort must not change the whole answer into a refusal."""
        try:
            return local_ai.choose(self.profile.ai, note, question, choices)
        except local_ai.UnreadableAnswer:
            return NO_ANSWER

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
        if program.state in {"running", "finished", "failed"}:  # these look the same from outside, also in time
            return {"state": "the owner has the result", "message": program.message or "the owner has not sent a message yet"}
        return {"state": program.state}

    # ---- what only the owner can do ----------------------------------------------------
    def decide(self, program_id: str, yes: bool, today: date | None = None) -> Program:
        program = self.programs[program_id]
        if program.state != "waiting for the owner":
            raise Refused("this program was already decided")
        if not yes:
            program.state = "refused by the owner"
        else:
            program.state = "running"
            done = runner.run(program.source, self.records, (today or date.today()).isoformat(), self.profile.limits.program_seconds)
            program.state = "finished" if done.ok else "failed"
            program.rows, program.error, program.line = done.rows, done.error, done.line
        self.audit.add("owner", f"program {program.id}: {program.purpose}", program.state)
        return program

    def tell(self, program_id: str, what: str) -> Program:
        """The only way a result crosses the wall: the owner picks one of these three messages. They never carry a detail."""
        program = self.programs[program_id]
        if what == "worked" and program.state == "finished":
            program.message = "it worked"
        elif what == "missing" and program.state == "finished":
            program.message = "records are missing from the list; read common_phrases again"
        elif what == "failed" and program.state == "failed":
            program.message = "it failed on the real records; make it handle every value it cannot read"
        else:
            raise Refused("this message does not fit the result")
        self.audit.add("owner", f"message about program {program.id}", program.message)
        return program

    def check_left_out(self, program_id: str) -> Program:
        """The local AI reads everybody the list does not mention. Only the owner sees the outcome."""
        program = self.programs[program_id]
        if program.state != "finished":
            raise Refused("this works after a program has finished")
        key = next(f.name for f in self.profile.fields if f.kind == "id")
        listed = {str(v) for row in program.rows for v in row.values()}
        left_out = [i for i, r in enumerate(self.records) if r[key] not in listed]
        choices = list(self.profile.check_choices)
        answers = self._sort(left_out, self.profile.check_question, choices)
        found = {c: [i for i, a in zip(left_out, answers, strict=True) if a == c] for c in [*choices, NO_ANSWER]}
        program.left_out = {c: who for c, who in found.items() if who or c != NO_ANSWER}
        self.audit.add("owner", "ask the local AI who was left out", f"{len(left_out)} records read")
        return program
