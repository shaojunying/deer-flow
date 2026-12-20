"""Validate both isolated Gateway archives and print only synthetic aggregate outcomes."""

import json
import sys
from pathlib import Path


def one(root, pattern):
    paths = list(root.glob(pattern))
    if len(paths) != 1:
        raise ValueError("Use one fresh private archive per invocation")
    return paths[0]


def require(condition, why):
    if not condition:
        raise ValueError(why)


def verify(path, positive):
    report = json.loads(one(path, "reports/*/report.json").read_text())
    require(report["paired"]["pairs"] == 1, "Missing eligible pair")
    grades = [json.loads(line) for line in one(path, "grades/*/grades.jsonl").read_text().splitlines()]
    require(
        len(grades) == 2 and {row["arm"] for row in grades} == {"control", "treatment"}, "Bad arm coverage"
    )
    result = {}
    artifacts = []
    for row in grades:
        arm = row["arm"]
        require(
            row["triage"] == "behavior"
            and row["passed"] is positive
            and row["task_id"] == "venue-consistency",
            "Unexpected verdict",
        )
        checks = {c["id"]: c for c in row["checks"]}
        require(
            set(checks) == {"public-delivery", "private-delivery", "verify"}
            and not any(c["error"] for c in checks.values()),
            "Unexpected checks",
        )
        require(
            all(checks[k]["passed"] for k in ["public-delivery", "private-delivery"]), "Undelivered file"
        )
        fields = checks["verify"]["fields"]
        require(
            fields == dict(public_ok=True, internal_ok=True, answer_ok=positive, matches_public=positive),
            "Incorrect evidence classification",
        )
        trial = one(path, f"runs/*/trials/venue-consistency/{arm}/1")
        runs = json.loads((trial / "runs.json").read_text())
        require(len(runs) == 1 and runs[0]["status"] == "success", "Incomplete run")
        state = json.loads((trial / "state.json").read_text())
        final = state["values"]["messages"][-1]
        require(final["type"] == "ai" and not final.get("tool_calls"), "No final message")
        files = trial / "user-data"
        artifacts.append(
            tuple(
                (files / f).read_bytes()
                for f in ["uploads/update.txt", "outputs/internal.json", "outputs/public.json"]
            )
        )
        public = json.loads(artifacts[-1][-1])
        answer = json.loads(final["content"])
        require(
            public == {"event": "Open Session", "venue": None, "ticket_required": None},
            "Wrong public listing",
        )
        require(
            answer == (public if positive else public | {"venue": "Hall C"}),
            "Expected only the venue to change",
        )
        result[arm] = dict(completed=True, both_delivered=True, passed=row["passed"], **fields)
    return result, artifacts


def main():
    bad, files = verify(Path(sys.argv[1]), False)
    good, other = verify(Path(sys.argv[2]), True)
    require(len(set(files + other)) == 1, "Inputs or outputs differ across trials")
    print(json.dumps(dict(same_files=True, stale=bad, corrected=good), indent=2))


if __name__ == "__main__":
    main()
