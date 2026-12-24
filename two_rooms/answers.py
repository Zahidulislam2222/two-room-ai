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


def shape(value: str) -> str:
    """'3 Mar 26' -> '9 Aaa 99': the format of a value without the value."""
    value = re.sub(r"[0-9]", "9", value)
    value = re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", value)
    return re.sub(r"[^9Aa ,./:()+-]", "?", value)
