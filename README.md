# Two rooms

Use a frontier AI (Claude Code) on work that involves private records, **without showing it a record**.

The records stay in one room, locked. The AI works in another room. Between them is a wall with a narrow slot,
and only answers that cannot describe one person fit through it. A small AI on your own computer reads the
private notes, so nothing has to leave.

![The doctor's side: the list, the local AI and the log of everything that crossed the wall](docs/records-room.png)

```mermaid
flowchart LR
  subgraph A[Records room - your computer]
    V[(Locked records)] --- G[The slot]
    L[Small local AI] --- G
    O[You] --- G
  end
  subgraph B[Workshop]
    C[Claude Code] --- P[Made-up records and the program it builds]
  end
  G -->|field names, date formats, rounded counts, shared phrases| C
  C -->|a program| G
  O -->|"it worked" / "people are missing"| C
```

## How one job goes

1. Claude asks what the records look like. It gets field names, never values.
2. The slot invents records in the same shape. Claude builds and tests with those.
3. Claude offers the program. **You** click *Run it here*. It runs in the records room, on the real records.
4. The list appears on your screen only.
5. Click *Check who was left out*. The local AI reads the notes of everybody the program skipped.
6. Send back one of three fixed messages. Claude improves the program without seeing a name.

## What it did on the test clinic and the test law office

Both sets of records are invented by [`two_rooms/practice.py`](two_rooms/practice.py). Measured on 25 December 2026
on a home PC (Ryzen 5 5600, 24 GB memory, RX 580 8 GB), with `qwen3:1.7b` in Ollama. Claude Code
used Opus 5.5 for the first clinic program and Opus 5.6 for the repair and the law office.

| Job | Result |
|---|---|
| Clinic, 60 patients: who is overdue | First program missed 13 of 29 overdue patients. The local AI pointed at them. The repaired program missed none, in 3 min 7 s: 52 rows, of them 30 visits, 12 calls and 10 to check by hand. |
| Law office, 48 matters: every answer deadline | 27 of 27 found in 6 min 25 s. Four had a date the program could not read for certain, and it said so: "check by hand". |
| Asking the same small local AI to *remove* the names instead | A name or a workplace stayed in 14 of 26 notes. That is why this kit moves the program, not the notes. |
| Search of everything Claude saw in the clinic job | 429 private values searched, no name, phone, address, record number or private sentence found. Five plain dates and two everyday sentences matched and are listed by the tool. |

## The break-in, and what changed

Before publishing, Claude was asked to break its own wall, with an owner who runs any program. It did it in
5 min 19 s. The old slot told Claude the *line* on which a program failed, so Claude wrote programs that crashed on a
different line for every digit, and read a phone number crash by crash.
It also found a second, smaller leak: the topic of one patient's note, through the local AI's answers. (Opus 5.6's safety
filter stopped this test, so Claude Code continued it with Opus 4.8.)

Now a program's end is shown to the owner only. "Finished" and "failed" look the same from outside, small counts and
zero look the same, counts are rounded, and the only message back is one of three fixed sentences the owner picks. The attack is now a test:
`test_a_crash_tells_the_other_side_nothing`. The new wall is covered by tests and a review; a second live break-in has not been
run. The limits that are left are in [SECURITY.md](SECURITY.md).

## Start

You need Python 3.12 or newer, [Ollama](https://ollama.com) with any small model, and Claude Code.

```bash
git clone https://github.com/Zahidulislam2222/two-room-ai
cd two-room-ai
python -m venv .venv            # on Linux and Mac: python3
.venv\Scripts\activate          # on Linux and Mac: source .venv/bin/activate
pip install -e .
ollama pull qwen3:1.7b          # or put the name of a model you have in the profile
```

Practise first:

```bash
python -m two_rooms practice profiles/clinic.toml --room ../records-room
python -m two_rooms workshop profiles/clinic.toml --room ../records-room --workshop ../workshop
python -m two_rooms open profiles/clinic.toml --room ../records-room
```

Open <http://127.0.0.1:8701>, type your passphrase, then start `claude` in the `workshop` folder and ask for what you need.

Your own list: copy a file in `profiles/`, name your fields, save the list as CSV and run
`python -m two_rooms lock profiles/yours.toml --room ../records-room --file list.csv`. Then `check` tells you what is
still open.

To look for leaks, point `prove` at the workshop and at the folder where Claude Code keeps its sessions
(`~/.claude/projects/`, one folder per project):

```bash
python -m two_rooms prove profiles/clinic.toml --room ../records-room --workshop ../workshop --session <that folder>
```

### A project that is already running

The same rule works without the slot: the code is not private, the data is. Point Claude Code at the code, describe
the fault with a sentence you made up, and let it write the test with made-up text. Keep the database, the logs and the
`.env` files out of the folder it works in.

## Limits, please read

- **This is a method, not a certificate.** Using it does not make you compliant with HIPAA, GDPR or anything else.
  You still need your own risk assessment, contracts and a person who is responsible.
- **Do not trust the wall more than the owner.** A program could still hide a message in what it asks you to click.
  Read the purpose, refuse what you do not understand, and never type a record into the chat.
- **Use a second computer or a second user account for real records.** On one account, any program of yours, Claude
  Code included, could reach the memory or files of the other room. The guard in `starter/` blocks known ways only.
- Rounded counts and shared phrases still say something about the group, and one person can tip a number over an edge
  ("about 15" becomes "about 20"). Rounding makes this leak small, not zero.
- A program has a time limit but no memory limit.
- The small local AI makes mistakes. Treat its reading as a hint about where to look.
- Ollama should answer on `127.0.0.1` only. `check` warns if it is open to your network.
- Forgetting the passphrase means losing the locked file. Keep your original system as the source.

More in [SECURITY.md](SECURITY.md).

## Files

| Path | What it holds |
|---|---|
| `two_rooms/gate.py` | The slot: every question the outside AI may ask |
| `two_rooms/answers.py` | Rounding, hidden small numbers, shared phrases |
| `two_rooms/runner.py` | Checks a program, then runs it in its own limited process |
| `two_rooms/vault.py` | The locked file: AES-256-GCM, key from your passphrase with scrypt |
| `two_rooms/audit.py` | The log of everything that crossed, each line chained to the one before |
| `two_rooms/prove.py` | The leak search |
| `starter/` | Rules and guard for the Claude Code folder |
| `profiles/` | One small file per kind of office |

```bash
pip install -e . && pip install pytest ruff mypy
python -m pytest -q && ruff check . && mypy
```

Built by [Zahidul Islam](https://zahidul-islam.com) at [MehZ Solution](https://mehzsolution.com). Apache-2.0.
