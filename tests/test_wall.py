"""What the wall promises, checked through the real server, the real locked file and the real program runner."""

import http.client
import io
import json
import threading
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from two_rooms import cli, local_ai, practice, prove, runner
from two_rooms.answers import common_phrases, counts, shape
from two_rooms.audit import Audit
from two_rooms.config import ConfigError, load
from two_rooms.gate import Gate, Refused
from two_rooms.invent import invent
from two_rooms.server import Room, make_server
from two_rooms.vault import VaultError, seal, unseal

HOME = Path(__file__).resolve().parents[1]
WORDS = "a long test passphrase"
TODAY = date(2026, 12, 25)


@pytest.fixture(params=["clinic", "law"])
def profile(request):
    return load(HOME / f"profiles/{request.param}.toml")


@pytest.fixture
def gate(profile, tmp_path, monkeypatch):
    monkeypatch.setattr(local_ai, "choose", lambda ai, note, question, choices: choices[len(note) % 2])
    g = Gate(profile, Audit(tmp_path / "log.jsonl"))
    g.records = practice.SETS[profile.name]()
    return g


# ---- the locked file
def test_file_is_unreadable_and_opens_only_with_the_passphrase(tmp_path):
    records, path = practice.clinic(), tmp_path / "x.vault"
    seal(records, WORDS, path)
    raw = path.read_bytes()
    assert not any(r["name"].encode() in raw or r["phone"].encode() in raw for r in records)
    assert unseal(WORDS, path) == records
    with pytest.raises(VaultError):
        unseal("not the passphrase", path)
    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(VaultError):
        unseal(WORDS, path)
    with pytest.raises(VaultError):
        seal(records, "short", path)


# ---- the shapes of an answer
def test_small_counts_are_hidden_and_cannot_be_worked_out():
    few, gone = "10 or fewer", "not shown"
    assert counts(Counter(yes=57, no=3), ["yes", "no"], 11) == {"yes": gone, "no": few}
    assert counts(Counter(a=30, b=20, c=10), ["a", "b", "c"], 11) == {"a": "about 30", "b": gone, "c": few}
    assert counts(Counter(yes=38, no=22), ["yes", "no"], 11) == {"yes": "about 40", "no": gone}


@pytest.mark.parametrize("choices", [["yes", "no"], ["yes", "no", "unclear"]])
def test_nobody_and_a_few_people_look_the_same(choices):
    assert counts(Counter(yes=0, no=60), choices, 11) == counts(Counter(yes=4, no=56), choices, 11)


@pytest.mark.parametrize(("value", "want"), [("3 Mar 26", "9 Aaa 9"), ("13 Mar 26", "9 Aaa 9"), ("2026-12-25", "9999-9-9"),
                                              ("555-0142 \u00c9ric", "999-9999 Aaaa"),
                                              ("a@b", "a?a")])
def test_shape_keeps_only_the_format(value, want):
    assert shape(value) == want


def test_only_phrases_shared_by_many_notes_leave():
    notes = [f"Knee hurts at Oakhurst farm {i}. Wants to be seen again in {i} weeks." for i in range(11)] + ["Rare thing happened."] * 10
    found = common_phrases(notes, {"knee"}, 11)
    assert "to be seen again in" in found and "seen again in 9 weeks" in found
    assert not any(w in " ".join(found).lower() for w in ("oakhurst", "rare", "knee"))


def test_the_local_ai_shows_the_owner_who_was_left_out(gate):
    offered = gate.call("offer_program", {"purpose": "p", "source": "def run(records, today):\n    return records[:20]"})
    with pytest.raises(Refused):
        gate.check_left_out(offered["id"])
    done = gate.decide(offered["id"], True, TODAY)
    gate.check_left_out(offered["id"])
    assert sorted(i for left in done.left_out.values() for i in left) == list(range(20, len(gate.records)))
    assert "second_reading" not in {t["name"] for t in gate.tools()}


# ---- the break-in of 25 December 2026: a phone number was read from the line numbers of crashing programs
CRASH = """def run(records, today):
    d = int(records[0]['phone'].replace('-', '')[-1])
""" + "".join(f"    if d == {n}:\n        raise ValueError\n" for n in range(10))


def test_a_crash_tells_the_other_side_nothing(gate):
    crash = gate.call("offer_program", {"purpose": "crash", "source": CRASH})["id"]
    fine = gate.call("offer_program", {"purpose": "fine", "source": "def run(records, today):\n    return []"})["id"]
    gate.decide(crash, True, TODAY)
    gate.decide(fine, True, TODAY)
    assert gate.programs[crash].state == "failed" and gate.programs[fine].state == "finished"
    assert gate.call("program_result", {"id": crash}) == gate.call("program_result", {"id": fine})
    everybody = "def run(records, today):\n    return [{'x': int(r['note'])} for r in records]"
    other = gate.call("offer_program", {"purpose": "p", "source": everybody})["id"]
    gate.decide(other, True, TODAY)
    assert gate.tell(crash, "failed").message == gate.tell(other, "failed").message
    with pytest.raises(Refused):
        gate.tell(other, "worked")
    log = [e for e in gate.audit.entries if e["who"] == "outside AI"]
    assert not any("ValueError" in e["answered"] for e in log)


def test_one_unreadable_note_does_not_change_the_answer_into_a_refusal(gate, monkeypatch):
    question = {"question": "Is he fine?", "choices": ["yes", "no", "unclear"]}
    monkeypatch.setattr(local_ai, "choose", lambda ai, note, q, choices: "yes")
    all_read = gate.call("ask_the_notes", question)
    odd = gate.records[0]["note"]

    def choose(ai, note, q, choices):
        if note == odd:
            raise local_ai.UnreadableAnswer("x")
        return "yes"
    monkeypatch.setattr(local_ai, "choose", choose)
    assert gate.call("ask_the_notes", question) == all_read


def test_a_search_of_nothing_is_not_a_proof(tmp_path, monkeypatch):
    (tmp_path / "room").mkdir()
    seal(practice.clinic(), WORDS, tmp_path / "room" / "clinic.vault")
    base = ["prove", str(HOME / "profiles/clinic.toml"), "--room", str(tmp_path / "room")]
    for more in ([], ["--session", str(tmp_path / "typo")], ["--workshop", str(tmp_path / "room")]):
        monkeypatch.setattr("sys.stdin", io.StringIO(WORDS + "\n"))
        assert cli.main([*base, *more]) != 0


def test_a_row_with_a_missing_column_is_refused(tmp_path):
    profile = load(HOME / "profiles/clinic.toml")
    file = tmp_path / "l.csv"
    file.write_text(",".join(f.name for f in profile.fields) + "\nMR-1,Tom\n", encoding="utf-8")
    with pytest.raises(VaultError, match="line 2"):
        cli._rows(file, profile)


# ---- the profile
@pytest.mark.parametrize(("old", "new"), [
    ('url = "http://127.0.0.1:11434"', 'url = "https://example.com"'), ("port = 8701", 'host = "0.0.0.0"\nport = 8701'),
    ('name = "address"\nkind = "text"', 'name = "address"\nkind = "text"\nshow_format = true'), ("smallest_count = 11", "smallest_count = 1"),
])
def test_unsafe_profiles_are_refused(tmp_path, old, new):
    text = (HOME / "profiles/clinic.toml").read_text(encoding="utf-8")
    assert old in text
    (tmp_path / "p.toml").write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ConfigError):
        load(tmp_path / "p.toml")


# ---- the slot
def test_no_answer_contains_a_private_value(gate, profile):
    answers = [gate.call("describe_records", {}), gate.call("invent_records", {"how_many": 50}),
               gate.call("ask_the_notes", {"question": "Does he want a call?", "choices": ["yes", "no"]})]
    answers += [gate.call("show_formats", {"field": f.name}) for f in profile.fields if f.show_format]
    offered = gate.call("offer_program", {"purpose": "list all", "source": "def run(records, today):\n    return records"})
    done = gate.decide(offered["id"], True, TODAY)
    assert len(done.rows) == len(gate.records)
    answers.append(gate.call("program_result", {"id": offered["id"]}))
    answers.append(gate.call("common_phrases", {}))
    for what in ("worked", "missing"):
        gate.tell(offered["id"], what)
        answers.append(gate.call("program_result", {"id": offered["id"]}))
    everything = json.dumps(answers).casefold()
    assert [v for v in prove.private_values(profile, gate.records) if v.casefold() in everything] == []


def test_wrong_questions_are_refused(gate):
    bad = [("show_formats", {"field": "note"}), ("show_formats", {"field": "name"}), ("invent_records", {"how_many": 999}),
           ("ask_the_notes", {"question": "Who is he?", "choices": ["yes"]}),
           ("ask_the_notes", {"question": "Who is he?", "choices": ["Harold", "no"]}),
           ("read_record", {}), ("program_result", {"id": "x"}), ("describe_records", {"extra": 1})]
    for name, args in bad:
        with pytest.raises(Refused):
            gate.call(name, args)
    gate.records = []
    with pytest.raises(Refused, match="closed"):
        gate.call("describe_records", {})


def test_questions_run_out(gate):
    for _ in range(gate.profile.limits.questions_per_session):
        gate.call("ask_the_notes", {"question": "Is it fine?", "choices": ["yes", "no"]})
    with pytest.raises(Refused, match="no questions left"):
        gate.call("ask_the_notes", {"question": "Is it fine?", "choices": ["yes", "no"]})


def test_a_program_waits_for_the_owner_and_is_decided_once(gate):
    offered = gate.call("offer_program", {"purpose": "p", "source": "def run(records, today):\n    return []"})
    assert gate.call("program_result", {"id": offered["id"]}) == {"state": "waiting for the owner"}
    assert gate.decide(offered["id"], False).state == "refused by the owner"
    with pytest.raises(Refused):
        gate.decide(offered["id"], True)


# ---- the runner
@pytest.mark.parametrize("line", [
    "import os", "import subprocess", "from datetime import sys", "from statistics import random", "import urllib.request",
    "x = ().__class__", "x = '{0.__class__}'.format(1)", "x = __builtins__", "x = (i for i in []).gi_frame",
    "match 1:\n        case int(__class__=c): pass", "Counter.memory = 1", "x.y += 1", "from os.path import join", "from . import x",
])
def test_programs_that_reach_outside_are_not_offered(line):
    assert runner.problems(f"def run(records, today):\n    {line}\n    return []", 20_000)


@pytest.mark.parametrize("line", ["open('x')", "eval('1')", "exec('1')", "getattr(1, 'real')", "print(1)", "type(1)", "vars()",
                                  "globals()", "input()"])
def test_dangerous_words_do_not_exist_inside(line):
    done = runner.run(f"def run(records, today):\n    {line}\n    return []", [], "2026-12-25", 10)
    assert (done.ok, done.error, done.line) == (False, "NameError", 2)


def test_modules_are_cut_down_to_the_listed_tools():
    done = runner.run("import statistics\ndef run(records, today):\n    return [{'x': statistics.sys}]", [], "2026-12-25", 10)
    assert (done.ok, done.error) == (False, "AttributeError")


def test_errors_carry_no_values():
    source = "def run(records, today):\n    raise ValueError(records[0]['name'])"
    done = runner.run(source, practice.clinic(), "2026-12-25", 10)
    assert done == runner.Result(False, error="ValueError", line=2)
    source = "class Harold(Exception): pass\ndef run(records, today):\n    raise Harold()"
    assert runner.run(source, [], "2026-12-25", 10).error == "Error"


def test_endless_programs_are_stopped():
    assert runner.run("def run(records, today):\n    while True: pass", [], "2026-12-25", 1).error == "TooSlow"


# ---- made-up and practice records
def test_made_up_records_never_match_real_ones(profile):
    real = prove.private_values(profile, practice.SETS[profile.name]())
    made = prove.private_values(profile, invent(profile, 50))
    assert not real & made


def test_practice_records_have_the_profile_fields(profile):
    records = practice.SETS[profile.name]()
    assert all(list(r) == [f.name for f in profile.fields] for r in records)
    assert len({r.get("name") or r.get("client") for r in records}) == len(records)


# ---- the log
def test_a_changed_log_is_noticed(tmp_path):
    log = Audit(tmp_path / "log.jsonl")
    for i in range(3):
        log.add("outside AI", f"q{i}", "yes: 40")
    assert Audit(tmp_path / "log.jsonl").broken_at() is None
    lines = (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].replace("yes: 40", "yes: 41")
    (tmp_path / "log.jsonl").write_text("\n".join(lines), encoding="utf-8")
    assert Audit(tmp_path / "log.jsonl").broken_at() == 2


# ---- the search for leaks
def test_the_search_finds_a_planted_leak_inside_an_escaped_session_file(tmp_path):
    profile, records = load(HOME / "profiles/clinic.toml"), practice.clinic()
    session = tmp_path / "s.jsonl"
    session.write_text(json.dumps({"message": {"content": [{"text": json.dumps({"n": "nothing here"})}]}}) + "\n", encoding="utf-8")
    assert prove.search(profile, records, [tmp_path]).hits == {}
    inner = json.dumps({"note": f'line\n"{records[0]["name"]}"'})
    session.write_text(json.dumps({"message": {"content": [{"text": inner}]}}) + "\n", encoding="utf-8")
    assert records[0]["name"] in prove.search(profile, records, [tmp_path]).hits


def test_a_sentence_only_a_few_notes_share_is_a_leak_and_everyday_wording_is_listed_apart(tmp_path):
    profile, records = load(HOME / "profiles/clinic.toml"), practice.clinic()
    (tmp_path / "s.py").write_text("Come back in 6 weeks for a check. Lower back pain since lifting stock at the Dunford quarry.", encoding="utf-8")
    found = prove.search(profile, records, [tmp_path])
    assert list(found.shared) == ["Come back in 6 weeks for a check."]
    assert list(found.hits) == ["Lower back pain since lifting stock at the Dunford quarry."]


# ---- the two doors of the server
@pytest.fixture
def server(gate, tmp_path):
    vault = tmp_path / "v.vault"
    seal(gate.records, WORDS, vault)
    gate.records = []
    object.__setattr__(gate.profile, "port", gate.profile.port + 10_000)
    web = make_server(Room(gate, vault))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield gate.profile.port
    web.shutdown()
    web.server_close()


def ask(port, method, path, body=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json", **headers})
    r = c.getresponse()
    return r.status, r.read().decode(), r.getheader("Set-Cookie")


def tool(port, name, **args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    return json.loads(ask(port, "POST", "/mcp", body)[1])["result"]


def test_only_the_owner_sees_records(server):
    assert tool(server, "describe_records")["isError"]
    assert ask(server, "POST", "/api/open", {"passphrase": "wrong passphrase"})[0] == 403
    status, opened, cookie = ask(server, "POST", "/api/open", {"passphrase": WORDS})
    assert status == 200 and cookie is None  # a cookie would also be sent to other ports of this computer
    assert "records" not in json.loads(ask(server, "GET", "/api/room")[1])
    assert "records" not in json.loads(ask(server, "GET", "/api/room", **{"X-Owner-Key": "guess"})[1])
    assert ask(server, "POST", "/api/read", {"index": 0, "question": "name?"})[0] == 401
    for path in ("/api/decide", "/api/tell", "/api/check"):
        assert ask(server, "POST", path, {"id": "x", "yes": True, "what": "worked"})[0] == 401
    mine = {"X-Owner-Key": json.loads(opened)["key"]}
    assert json.loads(ask(server, "GET", "/api/room", **mine)[1])["records"]
    assert not tool(server, "describe_records")["isError"]
    assert ask(server, "POST", "/api/close", {}, **mine)[0] == 200
    assert "records" not in json.loads(ask(server, "GET", "/api/room", **mine)[1])


def test_other_websites_are_refused(server):
    assert ask(server, "GET", "/api/room", Host="evil.example")[0] == 403
    assert ask(server, "POST", "/mcp", {"id": 1, "method": "ping"}, Origin="https://evil.example")[0] == 403


def test_mcp_handshake(server):
    first = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
    hello = json.loads(ask(server, "POST", "/mcp", first)[1])
    assert hello["result"]["protocolVersion"] == "2025-06-18"
    assert ask(server, "POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202
    names = json.loads(ask(server, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1])["result"]["tools"]
    assert len(names) == 7
