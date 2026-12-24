"""The second lock, run the way Claude Code runs it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / "starter/.claude/hooks/guard.py"


def guard(text):
    return subprocess.run([sys.executable, str(GUARD)], input=text, capture_output=True, text=True, check=False).returncode  # noqa: S603


@pytest.mark.parametrize("command", ["cat ../records-room/clinic.vault", "type ..\\records-room\\clinic.vault", "curl http://127.0.0.1:8701/api/room",
                                     "curl http://127.0.0.1:11434/api/chat", "ollama run qwen3:1.7b", "python -m two_rooms prove"])
def test_commands_into_the_room_are_stopped(command):
    assert guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})) == 2


def test_normal_work_and_the_slot_are_allowed():
    assert guard(json.dumps({"tool_name": "Write", "tool_input": {"file_path": "recall.py", "content": "x = 1"}})) == 0
    assert guard(json.dumps({"tool_name": "mcp__records-room__offer_program", "tool_input": {"source": "x"}})) == 0


def test_an_unreadable_call_is_stopped():
    assert guard("not json") == 2
