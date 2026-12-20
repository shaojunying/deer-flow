"""Require paired coverage and actual delivery. Preserve semantic failures in the denominator."""

import json
from pathlib import Path

from compare import cases
from routing.evaluate import AGENTS

ROOT = Path(__file__).resolve().parent
ARMS = ("baseline", "scope_vocab")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def grade(receipts):
    data = {i: (s, g, t, r) for s, i, g, t, r in cases()}
    seen = set()
    reports = {
        s: {
            a: dict(
                n=0,
                correct=0,
                misrouted=[],
                needless_clarification=[],
                missed_clarification=[],
                no_run=0,
                runs=0,
            )
            for a in ARMS
        }
        for s in ("pilot", "challenge")
    }
    for x in receipts:
        key = x["id"]
        arm = x["arm"]
        require(key in data and arm in ARMS and (key, arm) not in seen, "invalid or duplicate arm")
        seen.add((key, arm))
        split, group, want, item = data[key]
        require(x["expected"] == want and x["split"] == split, "stale truth")
        action = x["decision"]
        require(action in AGENTS | {"lead", "clarify", "reject"}, "unknown action")
        require(
            type(x["prior_runs"]) is int and x["prior_runs"] == int(bool(item["bound"])), "wrong history"
        )
        does_run = action not in ("clarify", "reject")
        require(
            type(x["new_runs"]) is int and x["new_runs"] == int(does_run), "duplicate or missing execution"
        )
        actual = x["assistant_id"]
        if does_run:
            require(actual == ("lead_agent" if action == "lead" else action), "decision and run disagree")
            require(x["retry_same_id"] is True, "retry duplicated a run")
            markers = [[actual]] if action in AGENTS else [[]]
        else:
            require(actual is None and x["retry_same_id"] is None, "fake abstention")
            markers = []
        require(x["seen_markers"] == markers, "wrong model inputs")
        require(x["correct"] is (want == action), "score disagrees with expected action")
        s = reports[split][arm]
        s["n"] += 1
        s["runs"] += int(does_run)
        s["no_run"] += int(not does_run)
        if action == want:
            s["correct"] += 1
        else:
            if does_run:
                s["misrouted"].append(key)
            if not does_run and want in AGENTS:
                s["needless_clarification"].append(key)
            if want == "clarify":
                s["missed_clarification"].append(key)
    require(len(seen) == len(data) * len(ARMS), "incomplete pairs")
    return reports


if __name__ == "__main__":
    rows = json.loads((ROOT / "gateway-results.json").read_text())
    result = grade(rows)
    print(json.dumps(result, ensure_ascii=False))
    (ROOT / "gateway-summary.json").write_text(json.dumps(result, indent=2) + "\n")
