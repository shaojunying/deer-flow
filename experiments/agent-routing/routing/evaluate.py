"""Synthetic first-turn policy comparison. No network, no model and no dispatch."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENTS = {"finance", "procurement", "legal"}
PATTERNS = {
    "finance": r"付款|支付|到账|\b(?:payment|paid|invoice)\b",
    "procurement": r"到货|发货|运单|\b(?:ship|shipped|delivery)\b",
    "legal": r"解约|终止|\b(?:termination|cancel)\b",
}


def catalog(item):
    return AGENTS if item["catalog"] == "all" else set(item["catalog"].split("|")) & AGENTS


def decide(item, policy):
    allowed = catalog(item)
    selected = item["bound"] or item["manual"]
    if selected:
        return selected if selected in allowed else "reject"
    if item["mode"] == "off":
        return "lead"
    text = item["text"].casefold()
    if policy == "noun":
        matches = [
            a
            for word, a in [
                ("采购单", "procurement"),
                ("po-", "procurement"),
                ("发票", "finance"),
                ("invoice", "finance"),
                ("合同", "legal"),
            ]
            if word in text
        ]
        candidate = matches[0] if matches else None
    elif policy == "intent":
        matches = [a for a, pattern in PATTERNS.items() if re.search(pattern, text)]
        candidate = matches[0] if len(matches) == 1 else None
    else:
        raise ValueError(policy)
    return candidate if candidate in allowed else "clarify"


def run():
    with (ROOT / "cases.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len({r["id"] for r in rows}) == len(rows)
    results = []
    for row in rows:
        x = row.copy()
        target = x.pop("expected")
        group, key = x.pop("group"), x.pop("id")
        assert target in AGENTS | {"clarify", "reject", "lead"}
        result = {"id": key, "group": group, "expected": target}
        for policy in ("noun", "intent"):
            output = decide(x, policy)
            if output in AGENTS and output not in catalog(x):
                raise AssertionError(key)
            result[policy] = output
        results.append(result)
    stats = {}
    for policy in ("noun", "intent"):
        stats[policy] = {
            "correct": sum(r[policy] == r["expected"] for r in results),
            "wrong_specialist": sum(r[policy] in AGENTS and r[policy] != r["expected"] for r in results),
            "unnecessary_clarification": sum(
                r[policy] == "clarify" and r["expected"] in AGENTS for r in results
            ),
            "missed_clarification": sum(
                r[policy] != "clarify" and r["expected"] == "clarify" for r in results
            ),
            "failed_ids": [r["id"] for r in results if r[policy] != r["expected"]],
            "correct_by_group": dict(Counter(r["group"] for r in results if r[policy] == r["expected"])),
        }
    report = {"counts": dict(Counter(r["group"] for r in results)), "stats": stats, "decisions": results}
    (ROOT / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(stats)


if __name__ == "__main__":
    run()
