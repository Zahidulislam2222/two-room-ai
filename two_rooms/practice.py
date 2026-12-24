"""Practice records, so the kit can be tried without touching a real file. Every person here is invented."""

import random
from datetime import date, timedelta

FIRST = ["Harold", "Marcus", "Theo", "Walter", "Desmond", "Felix", "Ivan", "Rafael", "Stuart", "Cedric", "Omar", "Leonard",
         "Victor", "Alfred", "Bruno", "Hector", "Nolan", "Percy", "Rupert", "Silas"]
LAST = ["Finchley", "Oakhurst", "Bramwell", "Castellan", "Dunmore", "Everhart", "Fairbrook", "Grantham", "Holloway",
        "Ivesdale", "Jessup", "Kilbride", "Langford", "Merrick", "Northcott", "Ormsby", "Pemberly", "Quillan", "Ravenhill", "Stroud"]
STREETS = ["Tanner Row", "Mill Bank", "Quarry Lane", "Foundry Street", "Orchard Rise", "Harbour Walk", "Station Yard", "Chapel Hill"]
TOWNS = ["Wexcombe", "Dunford", "Ashmere", "Port Calder"]
CLINIC_START = [
    "Right knee still swollen after the fall at {place}.", "Blood pressure high again, he forgot the evening tablets.",
    "Cough for three weeks, worse at night.", "Lower back pain since lifting stock at {place}.",
    "Sugar level is better than last time.", "Shoulder moves well now after the exercises.",
    "Cut on the left hand from work at {place}, clean and closing.", "Sleeps badly since he changed shifts at {place}.",
]
CLINIC_END = {
    "return": ["Wants to be seen again in {n} weeks.", "Come back in {n} weeks for a check.",
               "Book him again in {n} weeks, sooner if it gets worse."],
    "call": ["Asked us to ring him about the blood test.", "Please call him when the x-ray is back.",
             "His son {kin} will ring for the results."],
    "done": ["All settled, no further visit needed.", "Discharged today, he was very happy.",
             "Nothing more to do, he knows the signs to watch for."],
}
PLACES = ["the {last} bakery", "the Dunford quarry", "Calder boatyard", "the Ashmere print shop", "his brother's garage"]
LAW_START = [
    "Boundary fence on {street} moved by the neighbour.", "Unpaid invoice for roof work at {street}.",
    "Lease ended early, deposit not returned.", "Van damaged in the yard of {place}.",
    "Partnership split over the sale of {place}.", "Late delivery, he lost the season's orders.",
]
LAW_END = {
    "deadline": ["The answer is due within {n} days of service.", "We must reply within {n} days or lose by default.",
                 "Court gave {n} days to respond."],
    "waiting": ["Waiting for the other side, no date set.", "Talks go on, nothing filed yet."],
    "closed": ["Settled last week, file can be closed.", "He decided not to go on."],
}


def _written(d: date, r: random.Random) -> str:
    """People write dates in more than one way."""
    day = str(d.day)
    return r.choices([d.isoformat(), f"{day} {d:%b} {d:%y}", f"{d:%d/%m/%Y}"], weights=[55, 25, 20])[0]


def _people(count: int, r: random.Random) -> list[str]:
    everyone = [f"{a} {b}" for a in FIRST for b in LAST]
    return r.sample(everyone, count)


def clinic(count: int = 60, today: date = date(2026, 12, 25), seed: int = 11) -> list[dict[str, str]]:
    r = random.Random(seed)  # noqa: S311  # nosec B311 - practice data, not security
    out = []
    for i, name in enumerate(_people(count, r)):
        first, last = name.split()
        end = r.choices(["return", "call", "done"], weights=[50, 27, 23])[0]
        place = r.choice(PLACES).format(last=last)
        note = " ".join([r.choice(CLINIC_START).format(place=place),
                         r.choice(CLINIC_END[end]).format(n=r.choice([2, 4, 6, 8]), kin=r.choice([f for f in FIRST if f != first]))])
        out.append({
            "record_no": f"MR-{4100 + i * 7}", "name": name, "born": _written(date(1948, 1, 1) + timedelta(days=r.randrange(18000)), r),
            "phone": f"555-01{r.randrange(100):02d}", "address": f"{r.randrange(2, 98)} {r.choice(STREETS)}, {r.choice(TOWNS)}",
            "last_visit": _written(today - timedelta(days=r.randrange(5, 160)), r), "note": note,
        })
    return out


def law(count: int = 48, today: date = date(2026, 12, 25), seed: int = 23) -> list[dict[str, str]]:
    r = random.Random(seed)  # noqa: S311  # nosec B311 - practice data, not security
    people = _people(count * 2, r)
    out = []
    for i in range(count):
        client, opponent = people[i], people[count + i]
        end = r.choices(["deadline", "waiting", "closed"], weights=[50, 27, 23])[0]
        street = f"{r.randrange(2, 98)} {r.choice(STREETS)}"
        note = " ".join([r.choice(LAW_START).format(street=street, place=r.choice(PLACES).format(last=opponent.split()[1])),
                         r.choice(LAW_END[end]).format(n=r.choice([14, 21, 30]))])
        out.append({"matter_no": f"2026-{300 + i * 3}", "client": client, "opponent": opponent, "phone": f"555-01{r.randrange(100):02d}",
                    "served_on": _written(today - timedelta(days=r.randrange(1, 28)), r), "note": note})
    return out


SETS = {"clinic": clinic, "law": law}
