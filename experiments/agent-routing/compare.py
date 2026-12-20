"""Use exact paired outcomes. Keep unavailable, ambiguous and needless-abstention counts separate."""

import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from routing.contrast import route
from routing.evaluate import AGENTS, catalog

ROOT = Path(__file__).resolve().parent
ARMS = ("baseline", "scope", "scope_vocab")


def cases():
    val = ROOT / "routing/challenge.csv"
    if (
        sha256(val.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        != (ROOT / "routing/challenge.sha256").read_text().split()[0]
    ):
        raise ValueError("Frozen inputs changed")
    seen = set()
    for split, name in [("pilot", "cases.csv"), ("challenge", "challenge.csv")]:
        with (ROOT / "routing" / name).open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                key = r.pop("id")
                if key in seen:
                    raise ValueError("Duplicate ID")
                seen.add(key)
                yield split, key, r.pop("group"), r.pop("expected"), r


def score(arm, rows):
    outcomes = Counter()
    for r in rows:
        a = r[arm]
        gold = r["expected"]
        if a == gold:
            outcomes["correct"] += 1
        if a in AGENTS and a != gold:
            outcomes["wrong_dispatch"] += 1
        if a == "clarify" and gold in AGENTS:
            outcomes["needless_clarification"] += 1
        if a != "clarify" and gold == "clarify":
            outcomes["missed_clarification"] += 1
        if a in AGENTS and a not in catalog(r):
            outcomes["unavailable_dispatch"] += 1
    return {
        k: outcomes[k]
        for k in [
            "correct",
            "wrong_dispatch",
            "needless_clarification",
            "missed_clarification",
            "unavailable_dispatch",
        ]
    } | {
        "wins": [r["id"] for r in rows if r[arm] == r["expected"] != r["baseline"]],
        "losses": [r["id"] for r in rows if r[arm] != r["expected"] == r["baseline"]],
        "failures": [r["id"] for r in rows if r[arm] != r["expected"]],
    }


def evaluate():
    result = {}
    for split in ["pilot", "challenge"]:
        rows = [
            dict(
                id=i,
                group=group,
                catalog=row["catalog"],
                expected=target,
                **{a: route(row, a) for a in ARMS},
            )
            for s, i, group, target, row in cases()
            if split == s
        ]
        scores = {arm: score(arm, rows) for arm in ARMS}
        result[split] = {"n": len(rows), "stats": scores, "rows": rows}
    return result


if __name__ == "__main__":
    data = evaluate()
    for name, split in data.items():
        print(name, split["n"], split["stats"])
    (ROOT / "comparison.json").write_text(json.dumps(data, indent=2) + "\n")
