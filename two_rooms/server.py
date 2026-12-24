"""One small local web server with two doors.

/mcp      for the outside AI: only the question forms in gate.py.
the rest  for the owner: opens with the passphrase, which the outside AI never gets.
"""

import hmac
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, local_ai
from .gate import Gate, Refused
from .vault import VaultError, unseal

PAGE = Path(__file__).parent / "ui" / "index.html"
BIGGEST_REQUEST = 200_000
COOKIE = "two_rooms_owner"
MCP_VERSION = "2025-06-18"
WAIT_AFTER_WRONG = 1.0
CONTENT_POLICY = "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'"


class Room:
    """State shared by all requests."""

    def __init__(self, gate: Gate, vault: Path) -> None:
        self.gate, self.vault = gate, vault
        self.owner = ""  # set when the owner opens the room

    def unlock(self, passphrase: str) -> str:
        self.gate.records = unseal(passphrase, self.vault)
        self.owner = secrets.token_urlsafe(32)
        self.gate.audit.add("owner", "open the records room", f"{len(self.gate.records)} records")
        return self.owner

    def lock(self) -> None:
        self.gate.records, self.owner = [], ""
        self.gate.audit.add("owner", "close the records room", "closed")


def make_server(room: Room) -> ThreadingHTTPServer:
    profile = room.gate.profile
    hosts = {f"{h}:{profile.port}" for h in ("127.0.0.1", "localhost")}

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "two-rooms", ""

        def log_message(self, *_: Any) -> None:
            """Request lines are not printed: a terminal is readable by others."""

        def _send(self, status: int, body: bytes, kind: str = "application/json", cookie: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", CONTENT_POLICY)
            if cookie:
                self.send_header("Set-Cookie", f"{COOKIE}={cookie}; HttpOnly; SameSite=Strict; Path=/")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: Any, cookie: str = "") -> None:
            self._send(status, json.dumps(data).encode(), cookie=cookie)

        def _local(self) -> bool:
            """Refuse pages of other websites that try to talk to this computer."""
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts)

        def _is_owner(self) -> bool:
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == COOKIE and room.owner and hmac.compare_digest(value.encode(), room.owner.encode()):
                    return True
            return False

        def do_GET(self) -> None:
            if not self._local():
                return self._json(403, {"error": "only from this computer"})
            if self.path == "/":
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/mcp":
                return self._json(405, {"error": "use POST"})
            if self.path == "/api/room":
                return self._json(200, self._view() if self._is_owner() else {"open": False, "title": profile.title})
            return self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length") or 0)
            if not self._local():
                return self._json(403, {"error": "only from this computer"})
            if size > BIGGEST_REQUEST:
                return self._json(413, {"error": "too long"})
            try:
                body = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                return self._json(400, {"error": "not JSON"})
            if self.path == "/mcp":
                return self._mcp(body)
            if self.path == "/api/open":
                return self._open(body)
            if not self._is_owner():
                return self._json(401, {"error": "only for the owner"})
            return self._owner(body)

        # ---- owner ---------------------------------------------------------------------
        def _open(self, body: dict[str, Any]) -> None:
            try:
                return self._json(200, {"open": True}, cookie=room.unlock(str(body.get("passphrase", ""))))
            except (VaultError, OSError):
                time.sleep(WAIT_AFTER_WRONG)
                return self._json(403, {"error": "that did not open the room"})

        def _owner(self, body: dict[str, Any]) -> None:
            gate = room.gate
            try:
                if self.path == "/api/close":
                    room.lock()
                    return self._json(200, {"open": False})
                if self.path == "/api/decide":
                    gate.decide(str(body["id"]), body["yes"] is True)
                    return self._json(200, self._view())
                if self.path == "/api/tell":
                    gate.tell(str(body["id"]), str(body["what"]))
                    return self._json(200, self._view())
                if self.path == "/api/check":
                    gate.check_left_out(str(body["id"]))
                    return self._json(200, self._view())
                if self.path == "/api/read":
                    record = gate.records[int(body["index"])]
                    text = "\n".join(f"{k}: {v}" for k, v in record.items())
                    return self._json(200, {"answer": local_ai.read(profile.ai, text, str(body["question"])[:300])})
            except (Refused, local_ai.LocalAIError) as error:
                return self._json(409, {"error": str(error)})
            except (KeyError, IndexError, ValueError):
                return self._json(400, {"error": "the form is not filled in correctly"})
            return self._json(404, {"error": "not found"})

        def _view(self) -> dict[str, Any]:
            gate = room.gate
            return {"open": True, "title": profile.title, "person": profile.person, "model": profile.ai.model,
                    "fields": [f.name for f in profile.fields], "records": gate.records,
                    "programs": [vars(p) for p in gate.programs.values()], "log": gate.audit.entries[-60:],
                    "log_ok": gate.audit.broken_at() is None}

        # ---- outside AI ----------------------------------------------------------------
        def _mcp(self, message: Any) -> None:
            if not isinstance(message, dict) or "method" not in message:
                return self._json(400, {"error": "one message at a time"})
            if "id" not in message:
                return self._send(202, b"")
            method, params = message["method"], message.get("params") or {}
            result: dict[str, Any]
            if method == "initialize":
                result = {"protocolVersion": params.get("protocolVersion", MCP_VERSION), "capabilities": {"tools": {}},
                          "serverInfo": {"name": "two-rooms", "version": __version__},
                          "instructions": "You are outside the records room. You can ask these questions; you cannot see a record."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": room.gate.tools()}
            elif method == "tools/call":
                try:
                    answer, bad = json.dumps(room.gate.call(str(params.get("name")), params.get("arguments") or {}), indent=1), False
                except Refused as error:
                    answer, bad = str(error), True
                except Exception:  # noqa: BLE001 - details could hold a value from a record
                    answer, bad = "the records room could not answer", True
                result = {"content": [{"type": "text", "text": answer}], "isError": bad}
            else:
                return self._json(200, {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "unknown method"}})
            return self._json(200, {"jsonrpc": "2.0", "id": message["id"], "result": result})

    return ThreadingHTTPServer((profile.host, profile.port), Handler)
