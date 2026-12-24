"""Runs a program written on the other side, on the real records, inside the records room.

The program is checked first, gets a short list of harmless tools, runs in its own process and has
no way to open files or connections. Everything it returns, and how it ends, is for the owner only:
a program can crash on purpose to send a message, so not even "failed" goes back by itself.
"""

import ast
import json
import subprocess  # nosec B404 - starts only this Python with a fixed command
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any

TOOLS: dict[str, list[str]] = {
    "datetime": ["date", "datetime", "timedelta"],
    "re": ["compile", "match", "search", "fullmatch", "sub", "findall", "finditer", "split", "escape", "IGNORECASE", "I", "MULTILINE"],
    "math": ["ceil", "floor", "sqrt", "isclose", "inf"],
    "statistics": ["mean", "median"],
    "collections": ["Counter", "defaultdict", "deque", "OrderedDict"],
}
BUILTINS = [
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int", "isinstance",
    "iter", "len", "list", "map", "max", "min", "next", "range", "repr", "reversed", "round", "set", "slice", "sorted",
    "str", "sum", "tuple", "zip", "True", "False", "None", "Exception", "ValueError", "KeyError", "TypeError",
    "IndexError", "AttributeError", "ZeroDivisionError", "StopIteration", "ArithmeticError", "LookupError", "OverflowError",
]
ERRORS = {name for name in BUILTINS if name.endswith("Error")} | {"StopIteration", "NameError", "RecursionError", "MemoryError"}
BLOCKED_PREFIXES = ("_", "gi_", "cr_", "ag_", "f_", "tb_", "co_", "func_")
BLOCKED_NAMES = {"format", "format_map", "mro", "with_traceback"}


@dataclass(frozen=True)
class Result:
    ok: bool
    rows: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    line: int = 0


def problems(source: str, max_bytes: int) -> list[str]:
    """Everything that stops a program from being offered to the owner."""
    if len(source.encode()) > max_bytes:
        return ["the program is too long"]
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as error:
        return [f"line {getattr(error, 'lineno', 0) or 0}: not valid Python"]
    found = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            found += [f"line {line}: '{a.name}' is not available here" for a in node.names if a.name not in TOOLS]
        elif isinstance(node, ast.ImportFrom):
            tools = TOOLS.get(node.module or "", []) if node.level == 0 else []
            found += [f"line {line}: '{a.name}' is not available here" for a in node.names if a.name not in tools]
        elif isinstance(node, ast.Attribute) and (node.attr.startswith(BLOCKED_PREFIXES) or node.attr in BLOCKED_NAMES):
            found.append(f"line {line}: '.{node.attr}' is not allowed")
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            found.append(f"line {line}: '{node.id}' is not allowed")
        elif isinstance(node, ast.MatchClass) and any(k.startswith(BLOCKED_PREFIXES) for k in node.kwd_attrs):
            found.append(f"line {line}: this match pattern is not allowed")
        elif isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load):
            found.append(f"line {line}: '.{node.attr} =' is not allowed")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.Global)):
            found.append(f"line {line}: async and global are not allowed")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        found.append("the program needs a function: def run(records, today)")
    return found


# Runs in the separate process. It receives everything as one JSON line and answers with one.
CHILD = r"""
import builtins, importlib, json, sys, types
job = json.loads(sys.stdin.buffer.read())
def tool(name):
    real = importlib.import_module(name)
    return types.SimpleNamespace(**{n: getattr(real, n) for n in job["tools"][name]})
kits = {n: tool(n) for n in job["tools"]}
def bring(name, g=None, l=None, names=(), level=0):
    if name not in kits or level: raise ImportError(name)
    return kits[name]
safe = {n: getattr(builtins, n) for n in job["builtins"] if hasattr(builtins, n)}
safe["__import__"] = bring; safe["__build_class__"] = builtins.__build_class__
space = {"__builtins__": safe, "__name__": "program"}
answer = sys.stdout; sys.stdout = None; sys.stderr = None
try:
    exec(compile(job["source"], "program", "exec"), space)
    from datetime import date
    rows = space["run"](job["records"], date.fromisoformat(job["today"]))
    out = {"ok": True, "rows": [{str(k): str(v) for k, v in dict(r).items()} for r in rows]}
except BaseException as e:
    line, tb = 0, e.__traceback__
    while tb:
        if tb.tb_frame.f_code.co_filename == "program": line = tb.tb_lineno
        tb = tb.tb_next
    out = {"ok": False, "error": type(e).__name__, "line": line}
answer.write(json.dumps(out))
"""


def fails_alone(source: str, records: list[dict[str, str]], today: str, seconds: int, like: Result) -> int:
    """How many records cause this same failure when the program sees only that one record?"""
    alone = (run(source, [record], today, seconds) for record in records)
    return sum((not r.ok, r.error, r.line) == (True, like.error, like.line) for r in alone)


def run(source: str, records: list[dict[str, str]], today: str, seconds: int) -> Result:
    job = json.dumps({"source": source, "records": records, "today": today, "tools": TOOLS, "builtins": BUILTINS})
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(  # noqa: S603  # nosec B603 - fixed command, no shell; the program travels on stdin
                [sys.executable, "-I", "-c", CHILD], input=job.encode(), capture_output=True,
                timeout=seconds, cwd=empty, check=False,
            )
            out = json.loads(done.stdout)
        except subprocess.TimeoutExpired:
            return Result(False, error="TooSlow")
        except ValueError:
            return Result(False, error="Stopped")
    if out["ok"]:
        return Result(True, rows=out["rows"])
    name = out["error"] if out["error"] in ERRORS else "Error"  # a made-up error name could carry a message
    return Result(False, error=name, line=int(out["line"]))
