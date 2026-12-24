"""Made-up records with the right fields. Built from the profile only; the real records are never read here."""

from datetime import date, timedelta

from .config import Profile

NUMBERS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
NOTES = [
    "Sample note. Problem is better. Come back in 6 weeks.",
    "Sample note. No change since the last visit. Wants a call about the results.",
    "Sample note. Finished. Nothing more to do.",
    "Sample note. New question about the plan. Come back in 3 months.",
]
FIRST_DAY = date(1901, 1, 5)  # no living person has a date this old, so a made-up date is never mistaken for a real one


def invent(profile: Profile, how_many: int) -> list[dict[str, str]]:
    out = []
    for i in range(how_many):
        words = f"{NUMBERS[i % 10]}" + (f" {NUMBERS[i // 10]}" if i >= 10 else "")
        record = {}
        for n, f in enumerate(profile.fields):
            record[f.name] = {
                "text": f"Sample {f.name.replace('_', ' ')} {words}", "id": f"SAMPLE-{i + 1:03d}",
                "date": (FIRST_DAY + timedelta(days=11 * i + 3 * n)).isoformat(),
                "phone": f"000-0{i:03d}", "note": NOTES[i % len(NOTES)],
            }[f.kind]
        out.append(record)
    return out
