# Two rooms: notes for agents

- Checks: `python -m pytest -q`, `ruff check .`, `mypy`, `bandit -q -ll -r two_rooms starter`. Run all after a change.
- Nothing that depends on one record may reach `Gate.call`. New answer? Add a test that two record sets differing in one
  person give the same answer.
- Results of programs go to the owner. The outside side gets only the messages in `Gate.tell`.
- Settings live in `profiles/*.toml`, read once by `config.py`. No model name, port or limit in other files.
- One dependency (`cryptography`). Add another only for a need the standard library cannot meet.
- `rooms/` holds local practice files and is ignored by git. Never read or print a passphrase.
