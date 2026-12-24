"""Second lock: stops Claude Code when a command points at the records room or the local AI.

The first lock is the records file itself, which is unreadable without the owner's passphrase.
"""

import json
import re
import sys
from pathlib import Path

ROOM = Path(__file__).with_name("room.txt")  # written by the workshop command
NAME = re.escape(ROOM.read_text(encoding="utf-8").strip() if ROOM.exists() else "records-room")
OFF_LIMITS = re.compile(
    rf"\.vault\b|[\\/]{NAME}(?![\w-])|{NAME}[\\/]|/api/(room|open|read|decide|close|tell|check)|:11434\b|ollama|two_rooms",
    re.IGNORECASE,
)


def main() -> int:
    call = json.load(sys.stdin)
    if str(call.get("tool_name", "")).startswith("mcp__records-room__"):
        return 0  # the slot in the wall checks these itself
    if OFF_LIMITS.search(json.dumps(call.get("tool_input", {})).replace("\\\\", "/")):
        print("This is in the records room. Ask through the records-room tools instead.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - when in doubt, stop
        print("The guard could not read this command, so it was stopped.", file=sys.stderr)
        sys.exit(2)
