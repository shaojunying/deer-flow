"""Issue #9052: vary classification order independently of Gateway admission.

The replay adapter is local to one identical synthetic pair, not a host selector.
Only the explicit-control arm sends two different assistant IDs to the Gateway.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

from gateway_check import MARKERS, configure, ensure

ROLES = ("finance", "procurement")


def trial(gw, observations, *, first, winner, mode="auto", late=False):
    """Two auto callers share user, thread, key, text and mode. Force only the schedule."""
    from scripts.benchmark.agent_tasks.runtime.gateway import wait_terminal

    thread = gw.create_thread()
    path = f"/api/threads/{thread}/runs"
    key = str(uuid4())
    text = "Has PO-123 been paid?"
    headers = gw.headers | {"Idempotency-Key": key}
    start = len(observations)
    ready = Barrier(2, timeout=15)
    one_done, both_done, created = Event(), Event(), Event()
    completed = []
    accepted = {}
    posts = []

    def wait(signal):
        ensure(signal.wait(15), "Schedule did not reach its next step")

    def classify(i):
        # Both callers enter before either scripted classification can finish.
        ready.wait()
        if i != first:
            wait(one_done)
            if late:
                wait(created)
        completed.append(i)
        (one_done if i == first else both_done).set()
        return ROLES[i]

    def issue(agent):
        body = {
            "assistant_id": agent,
            "input": {"messages": [{"role": "user", "content": text}]},
            "on_disconnect": "continue",
        }
        response = gw.client.post(path, json=body, headers=headers)
        posts.append(response.status_code)
        if response.status_code == 409:
            return None
        ensure(response.status_code == 200, f"Unexpected status {response.status_code}")
        record = response.json()
        ensure(
            record["assistant_id"] == agent and record["thread_id"] == thread, "Admission identity mismatch"
        )
        return record["run_id"], record["assistant_id"]

    def caller(i):
        agent = classify(i) if mode == "auto" else ROLES[i]
        # An event orders the actual POSTs. No sleeps; publish only a successful creation.
        if i == winner:
            if mode == "auto" and not late:
                wait(both_done)
            record = issue(agent)
            ensure(record is not None, "First POST did not create a run")
            accepted["record"] = record
            created.set()
            return record
        wait(created)
        if mode == "explicit":
            return issue(agent)
        # Test-only oracle. A real selector would need a durable request-to-run lookup.
        # Read the winning run back rather than returning a classification result.
        record = gw.run(thread, accepted["record"][0])
        ensure(record["thread_id"] == thread, "Replayed a different thread")
        return record["run_id"], record["assistant_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(caller, (0, 1)))
    rid, role = accepted["record"]
    ensure(role == ROLES[winner], "Unexpected chosen assistant")
    if mode == "auto":
        ensure(completed == [first, 1 - first] and posts == [200], "Wrong auto schedule")
        ensure(replies == [(rid, role)] * 2, "Callers disagree on run or role")
    else:
        ensure(not completed and posts == [200, 409], "Explicit change was not rejected")
        ensure(replies[winner] == (rid, role) and replies[1 - winner] is None, "Unexpected explicit reuse")
    terminal = wait_terminal(gw, thread, rid, time.monotonic() + 30)
    ensure(
        terminal and terminal["status"] == "success" and terminal["assistant_id"] == role,
        "Wrong terminal role",
    )
    rows = gw.call("GET", path)
    ensure([(r["run_id"], r["assistant_id"]) for r in rows] == [(rid, role)], "Duplicate or wrong run")
    ensure(observations[start:] == [[role]], "Expected one business call with the winning role")
    return dict(
        mode=mode,
        classifier_completions=[ROLES[j] for j in completed],
        classification_count=len(completed),
        late_classification=late,
        admitted_role=role,
        post_statuses=posts,
        caller_roles=[r[1] if r else None for r in replies],
        same_run_id=all(r is not None and r[0] == rid for r in replies),
        runs=len(rows),
        business_calls=len(observations) - start,
        model_role=observations[start][0],
        first_classified_won=completed[0] == winner if completed else None,
        correct_for_payment=role == "finance",
    )


def main():
    with TemporaryDirectory(prefix="df-first-created-") as tmp:
        configure(Path(tmp))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from scripts.benchmark.agent_tasks.runtime.scripted_model import ScriptedChatModel
        from starlette.testclient import TestClient

        play = ScriptedChatModel._play
        observed = []

        def observe(self, messages, run_manager):
            system = " ".join(str(m.content) for m in messages if m.type == "system")
            observed.append([k for k, v in MARKERS.items() if v in system])
            return play(self, messages, run_manager)

        with patch.object(ScriptedChatModel, "_play", observe), TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            for agent in ROLES:
                gw.call("POST", "/api/agents", json={"name": agent, "soul": MARKERS[agent]})
            rows = [trial(gw, observed, first=f, winner=w) for f, w in product(range(2), repeat=2)]
            rows.extend(trial(gw, observed, first=i, winner=i, late=True) for i in range(2))
            rows.extend(trial(gw, observed, first=None, winner=i, mode="explicit") for i in range(2))
            Path(__file__).with_name("first-created.json").write_text(json.dumps(rows, indent=2) + "\n")
            for row in rows:
                print(
                    row["mode"],
                    row["classifier_completions"],
                    "late",
                    row["late_classification"],
                    "POST",
                    row["post_statuses"],
                    "winner",
                    row["admitted_role"],
                    "callers",
                    row["caller_roles"],
                    "runs",
                    row["runs"],
                    "model calls",
                    row["business_calls"],
                )


if __name__ == "__main__":
    main()
