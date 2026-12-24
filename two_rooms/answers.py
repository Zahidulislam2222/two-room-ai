"""The only shapes of answer that may leave the records room. None of them can hold a name."""

import re
from collections import Counter

NOT_SHOWN = "not shown"
STEP = 5


def about(value: int) -> str:
    """Rounded, so a difference between two answers rarely points at one person. It can still tip a number over an edge."""
    return f"about {STEP * round(value / STEP)}"


def counts(values: Counter[str], choices: list[str], smallest: int) -> dict[str, str]:
    few = f"{smallest - 1} or fewer"  # zero is included on purpose: "nobody" and "one person" must look the same
    out = {c: about(values[c]) if values[c] >= smallest else few for c in choices}
    shown = sorted((c for c in choices if values[c] >= smallest), key=lambda c: values[c])
    if shown and sum(values.values()) - sum(values[c] for c in shown) < smallest:  # the small rest could be worked out from the total
        out[shown[0]] = NOT_SHOWN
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
    """'3 Mar 26' -> '9 Aaa 9': how a value is written, without the value. 9 is one or two digits, 9999 is four."""
    value = re.sub(r"\d+", lambda m: "9999" if len(m.group()) == 4 else "9" if len(m.group()) < 3 else "999", value)
    value = re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", value)
    return re.sub(r"[^9Aa ,./:()+-]", "?", value)
