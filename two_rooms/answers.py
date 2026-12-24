"""The only shapes of answer that may leave the records room. None of them can hold a name."""

import re
from collections import Counter

HIDDEN = "hidden (too few to show)"


def number(value: int, smallest: int) -> int | str:
    """Small counts can point at one person, so they are not given out. Zero is safe."""
    return value if value == 0 or value >= smallest else HIDDEN


def counts(values: Counter[str], choices: list[str], smallest: int) -> dict[str, int | str]:
    out = {c: number(values[c], smallest) for c in choices}
    hidden = [c for c in choices if out[c] == HIDDEN]
    shown = sorted((c for c in choices if out[c] != HIDDEN and values[c] > 0), key=lambda c: values[c])
    if len(hidden) == 1 and shown:  # one hidden number could be worked out from the total
        out[shown[0]] = HIDDEN
    return out


def common_phrases(notes: list[str], private_words: set[str], smallest: int, longest: int = 5) -> dict[str, int]:
    """Phrases that many different notes share. A phrase in only a few notes could describe one person, so it stays inside.

    Capital letters mark names, so a word with one ends the phrase; only the first word of a sentence may have one.
    """
    seen: Counter[str] = Counter()
    for note in notes:
        here: set[str] = set()
        for sentence in re.split(r"(?<=[.;!?])\s+|\n", note):
            run: list[str] = []
            for i, raw in enumerate(re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*|\d+|[.,;:!?]", sentence)):
                word = "9" if raw.isdigit() else raw.lower() if i == 0 else raw
                if not (word.islower() or word == "9") or word in private_words:
                    run = []
                    continue
                run = [*run, word][-longest:]
                here |= {" ".join(run[-n:]) for n in range(1, len(run) + 1)}
        seen.update(here)
    shared = {p: n for p, n in seen.items() if n >= smallest}
    whole = {p: n for p, n in shared.items() if not any(f" {p} " in f" {q} " and shared[q] >= n for q in shared if q != p)}
    return dict(sorted(whole.items(), key=lambda x: -x[1])[:40])


def shape(value: str) -> str:
    """'3 Mar 26' -> '9 Aaa 99': the format of a value without the value."""
    value = re.sub(r"[0-9]", "9", value)
    value = re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", value)
    return re.sub(r"[^9Aa ,./:()+-]", "?", value)
