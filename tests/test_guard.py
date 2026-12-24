"""The second lock, run the way Claude Code runs it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from two_rooms.cli import start_workshop
from two_rooms.config import load

HOME = Path(__file__).resolve().parents[1]
GUARD = HOME / "starter/.claude/hooks/guard.py"


def guard(text, script=GUARD):
    return subprocess.run([sys.executable, str(script)], input=text, capture_output=True, text=True, check=False).returncode  # noqa: S603


@pytest.mark.parametrize("command", ["cat ../records-room/clinic.vault", "type ..\\records-room\\clinic.vault", "curl http://127.0.0.1:8701/api/room",
                                     "curl http://127.0.0.1:11434/api/chat", "ollama run qwen3:1.7b", "python -m two_rooms prove"])
def test_commands_into_the_room_are_stopped(command):
    assert guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})) == 2


def test_normal_work_and_the_slot_are_allowed():
    assert guard(json.dumps({"tool_name": "Write", "tool_input": {"file_path": "recall.py", "content": "x = 1"}})) == 0
    assert guard(json.dumps({"tool_name": "mcp__records-room__offer_program", "tool_input": {"source": "x"}})) == 0


def test_an_unreadable_call_is_stopped():
    assert guard("not json") == 2


def test_the_guard_knows_the_real_name_of_the_room_and_uses_this_python(tmp_path):
    start_workshop(load(HOME / "profiles/clinic.toml"), tmp_path / "workshop", tmp_path / "praxis akten")
    script = tmp_path / "workshop/.claude/hooks/guard.py"
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": 'cat "../praxis akten/log.jsonl"'}})
    assert guard(call) == 0 and guard(call, script) == 2
    assert Path(sys.executable).as_posix() in (tmp_path / "workshop/.claude/settings.json").read_text(encoding="utf-8")
