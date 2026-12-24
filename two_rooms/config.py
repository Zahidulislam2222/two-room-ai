"""One owner for every changeable value: profiles/<name>.toml is read here and nowhere else."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class ConfigError(ValueError):
    """The profile file is missing something or asks for something unsafe."""


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # text | date | phone | note | id
    private: bool = True
    show_format: bool = False


@dataclass(frozen=True)
class Limits:
    smallest_count: int = 11
    questions_per_session: int = 20
    programs_per_session: int = 20
    program_seconds: int = 10
    program_bytes: int = 20_000
    question_chars: int = 240


@dataclass(frozen=True)
class LocalAI:
    url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:1.7b"
    timeout_seconds: int = 90
    context_tokens: int = 2048


@dataclass(frozen=True)
class Profile:
    name: str
    title: str
    person: str
    host: str
    port: int
    fields: tuple[Field, ...]
    check_question: str
    check_choices: tuple[str, ...]
    limits: Limits = field(default_factory=Limits)
    ai: LocalAI = field(default_factory=LocalAI)

    @property
    def note_field(self) -> str:
        return next(f.name for f in self.fields if f.kind == "note")


def load(path: Path) -> Profile:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    try:
        fields = tuple(Field(**f) for f in raw["fields"])
        profile = Profile(
            name=raw["name"], title=raw["title"], person=raw["person"],
            host=raw.get("host", "127.0.0.1"), port=int(raw["port"]), fields=fields,
            check_question=raw["check"]["question"], check_choices=tuple(raw["check"]["choices"]),
            limits=Limits(**raw.get("limits", {})), ai=LocalAI(**raw.get("local_ai", {})),
        )
    except (KeyError, TypeError) as error:
        raise ConfigError(f"{path.name}: {error}") from error
    if profile.host not in LOOPBACK:
        raise ConfigError("the records room only opens on this computer (host must be 127.0.0.1)")
    if urlsplit(profile.ai.url).hostname not in LOOPBACK:
        raise ConfigError("the local AI must run on this computer; records are never sent to another one")
    if sum(f.kind == "note" for f in fields) != 1:
        raise ConfigError("a profile needs exactly one field of kind 'note'")
    if any(f.show_format and f.kind not in {"date", "phone"} for f in fields):
        raise ConfigError("show_format is only allowed for dates and phone numbers")
    if profile.limits.smallest_count < 2:
        raise ConfigError("smallest_count must be at least 2")
    return profile
