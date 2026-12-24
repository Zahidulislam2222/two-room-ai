"""python -m two_rooms <command>"""

import argparse
import csv
import getpass
import json
import shutil
import socket
import sys
import time
from pathlib import Path

from . import local_ai, practice, prove
from .audit import Audit
from .config import Profile, load
from .gate import Gate
from .server import Room, make_server
from .vault import VaultError, seal, unseal

HOME = Path(__file__).resolve().parents[1]


def _secret(again: bool = False) -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Passphrase (nothing is shown while you type): ")
    if again and getpass.getpass("The same passphrase again: ") != first:
        raise VaultError("the two passphrases are different")
    return first


def _rows(path: Path, profile: Profile) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = [dict(r) for r in csv.DictReader(file)]
    names = [f.name for f in profile.fields]
    if not rows or any(set(r) != set(names) for r in rows):
        raise VaultError(f"the first line of the file must be: {','.join(names)}")
    for number, row in enumerate(rows, 2):
        if None in row.values() or None in row:
            raise VaultError(f"line {number} of the file has a missing or an extra column")
    return rows


def _identifiers(record: dict[str, str]) -> list[str]:
    """What a cleaned note must no longer contain."""
    full = record.get("name") or record.get("client") or ""
    own = [*full.split(), *record.get("opponent", "").split()]
    note = record["note"]
    people = [n for n in practice.FIRST + practice.LAST if n in note]
    places = [p.removeprefix("the ") for p in ("the Dunford quarry", "Calder boatyard", "the Ashmere print shop") if p.removeprefix("the ") in note]
    streets = [s for s in practice.STREETS if s in note]
    return sorted({x for x in [*(o for o in own if o in note), *people, *places, *streets] if x})


def clean_test(profile: Profile, records: list[dict[str, str]]) -> dict[str, int | float]:
    """How many notes still name somebody after the local AI removed all names?"""
    started, tested, left = time.time(), 0, 0
    for record in records:
        wanted = _identifiers(record)
        if not wanted:
            continue
        tested += 1
        cleaned = local_ai.remove_names(profile.ai, record["note"])
        missed = [w for w in wanted if w in cleaned]
        left += bool(missed)
        print(f"{tested:3}  {'STILL THERE: ' + ', '.join(missed) if missed else 'clean'}", flush=True)
    return {"notes_with_a_name": tested, "still_naming_somebody": left, "seconds": round(time.time() - started, 1)}


def _open_to_network(port: int) -> bool | None:
    """Does the local AI also answer on this computer's network address? None: this computer has no such address now."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # a documentation address; nothing is sent, it only picks our own address
            address = probe.getsockname()[0]
        except OSError:
            return None
    if address.startswith("127."):
        return None
    try:
        with socket.create_connection((address, port), timeout=1):
            return True
    except OSError:
        return False


def check(profile: Profile, vault: Path) -> int:
    results = [("records file is locked", vault.exists() and vault.read_bytes()[:9] == b"TWOROOMS1")]
    results.append(("no open copy next to it", not list(vault.parent.glob("*.csv"))))
    try:
        local_ai.choose(profile.ai, "He is well.", "Is he well?", ["yes", "no"])
        results.append((f"local AI answers ({profile.ai.model})", True))
    except local_ai.LocalAIError:
        results.append((f"local AI answers ({profile.ai.model})", False))
    reachable = _open_to_network(int(profile.ai.url.rsplit(":", 1)[1].strip("/")))
    if reachable is None:
        print("??   local AI is closed to the network: could not check, this computer is offline")
    else:
        results.append(("local AI is closed to the network", not reachable))
    for name, good in results:
        print(f"{'OK  ' if good else 'FIX '} {name}")
    return 0 if all(good for _, good in results) else 1


def start_workshop(profile: Profile, folder: Path, room: Path) -> None:
    """A clean folder for Claude Code: its door to the records room, and rules that keep it out of the room itself."""
    shutil.copytree(HOME / "starter", folder, dirs_exist_ok=True)
    hooks = folder / ".claude"
    settings = json.loads((hooks / "settings.json").read_text(encoding="utf-8"))
    settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = f'"{Path(sys.executable).as_posix()}" "$CLAUDE_PROJECT_DIR/.claude/hooks/guard.py"'
    (hooks / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    (hooks / "hooks" / "room.txt").write_text(room.resolve().name + "\n", encoding="utf-8")
    (folder / ".mcp.json").write_text(json.dumps({"mcpServers": {"records-room": {
        "type": "http", "url": f"http://{profile.host}:{profile.port}/mcp"}}}, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="two_rooms", description="Private records in one room, a frontier AI in the other.")
    parser.add_argument("command", choices=["practice", "lock", "workshop", "check", "open", "clean-test", "prove"])
    parser.add_argument("profile", type=Path, help="profiles/clinic.toml")
    parser.add_argument("--room", type=Path, required=True, help="folder of the records room")
    parser.add_argument("--file", type=Path, help="your list as CSV (lock)")
    parser.add_argument("--workshop", type=Path, help="folder where Claude Code works (workshop, prove)")
    parser.add_argument("--session", type=Path, action="append", default=[], help="Claude Code session file or folder (prove)")
    args = parser.parse_args(argv)
    profile = load(args.profile)
    args.room.mkdir(parents=True, exist_ok=True)
    vault = args.room / f"{profile.name}.vault"
    try:
        if args.command == "practice":
            seal(practice.SETS[profile.name](), _secret(again=True), vault)
            print(f"locked practice records in {vault.name}")
        elif args.command == "lock":
            rows = _rows(args.file, profile)
            seal(rows, _secret(again=True), vault)
            print(f"locked {len(rows)} records in {vault.name}. Now move {args.file.name} off this computer or delete it.")
        elif args.command == "workshop":
            start_workshop(profile, args.workshop, args.room)
            print(f"workshop ready: open {args.workshop} and start claude")
        elif args.command == "check":
            return check(profile, vault)
        elif args.command == "clean-test":
            print(json.dumps(clean_test(profile, unseal(_secret(), vault)), indent=1))
        elif args.command == "prove":
            places = [p for p in [args.workshop, *args.session] if p]
            if not places or any(not p.exists() for p in places):
                raise VaultError("give an existing --workshop folder and --session, the folder where Claude Code keeps its sessions")
            found = prove.search(profile, unseal(_secret(), vault), places)
            if not args.session or not found.files:
                raise VaultError("nothing was proved: --session is missing or the folders are empty")
            print(f"searched {found.characters:,} characters in {found.files} files for {found.values} private values")
            print(f"names, phones, addresses, record numbers and notes found: {len(found.hits)}")
            for value, where in found.hits.items():
                print(f"  {value!r} in {', '.join(where)}")
            print(f"sentences worded like {profile.limits.smallest_count} or more notes (allowed to cross): {len(found.shared)}")
            for value, where in found.shared.items():
                print(f"  {value!r} in {', '.join(where)}")
            print(f"dates that match one in the records: {len(found.dates)}")
            for value, where in found.dates.items():
                print(f"  {value} in {', '.join(where)}")
            return 1 if found.hits else 0
        else:
            server = make_server(Room(Gate(profile, Audit(args.room / "log.jsonl")), vault))
            print(f"{profile.title}: http://{profile.host}:{profile.port}  (stop with Ctrl+C)", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("closed")
    except (VaultError, local_ai.LocalAIError) as error:
        print(f"stopped: {error}", file=sys.stderr)
        return 1
    return 0
