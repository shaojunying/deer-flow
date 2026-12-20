"""Compare independent and shared classification before explicit local Gateway admission.

The classifier is a deterministic schedule, not a live model. The single-flight
object covers only overlapping selections. Each caller still submits separately.
"""

import json
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Lock
from unittest.mock import patch
from uuid import uuid4

from gateway_check import MARKERS, configure, ensure


class SharedSelection:
    """Join exactly matching in-flight requests only. No result cache."""

    def __init__(self):
        self.lock = Lock()
        self.pending = {}

    def select(self, identity, classify, joined):
        with self.lock:
            future = self.pending.get(identity)
            if future is None:
                future = self.pending[identity] = Future()
                leader = True
            else:
                leader = False
        if not leader:
            joined.set()
            return future.result(timeout=15)
        try:
            result = classify()
            future.set_result(result)
            return result
        except BaseException as error:
            future.set_exception(error)
            raise
        finally:
            with self.lock:
                del self.pending[identity]


def pair(gw, calls, modes, shared):
    from scripts.benchmark.agent_tasks.runtime.gateway import wait_terminal

    thread = gw.create_thread()
    key = str(uuid4())
    base = f"/api/threads/{thread}/runs"
    prompt = "Has PO-123 been paid?" if modes[0] != "clarify" else "Check PO-123"
    identity = (gw.user_id, thread, key, prompt, "auto", ("finance", "procurement"))
    flight = SharedSelection()
    barrier = Barrier(2, timeout=15)
    entered = Event()
    joined = Event()
    choices = []
    observed = len(calls)

    def classify(index):
        if index == 0:
            entered.set()
            ensure(joined.wait(15), "No overlap")
        else:
            joined.set()
        return modes[index]

    def run(index):
        if index:
            ensure(entered.wait(15), "Leader did not enter")

        def invoke():
            choices.append(index)
            return classify(index)

        role = flight.select(identity, invoke, joined) if shared else invoke()
        barrier.wait()
        if role == "clarify":
            return role, None, None
        body = {
            "assistant_id": role,
            "input": {"messages": [{"role": "user", "content": prompt}]},
            "on_disconnect": "continue",
        }
        resp = gw.client.post(base, json=body, headers=gw.headers | {"Idempotency-Key": key})
        return role, resp.status_code, resp.json()["run_id"] if resp.is_success else None

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(run, (0, 1)))
    ensure(not flight.pending, "Stale in-flight entry")
    ensure(sorted(choices) == ([0] if shared else [0, 1]), "Incorrect classification count")
    if modes[0] == "clarify":
        ensure(replies == [("clarify", None, None)] * 2, "Unexpected dispatch")
        expected_winner = None
    else:
        ids = {rid for _, _, rid in replies if rid is not None}
        ensure(len(ids) == 1, "Expected a single admitted run")
        record = wait_terminal(gw, thread, next(iter(ids)), time.monotonic() + 20)
        ensure(record and record["status"] == "success", "Missing successful run")
        expected_winner = record["assistant_id"]
        ensure(
            all(role == expected_winner for role, status, _ in replies if status == 200),
            "Unexpected winner",
        )
        statuses = sorted(status for _, status, _ in replies)
        ensure(
            statuses == ([200, 409] if modes[0] != modes[1] and not shared else [200, 200]),
            "Unexpected status",
        )
    records = gw.call("GET", base)
    ensure(len(records) == int(expected_winner is not None), "Duplicate admission")
    if records:
        ensure(records[0]["run_id"] == record["run_id"], "Run list mismatch")
    ensure(calls[observed:] == ([[expected_winner]] if records else []), "Unexpected model invocation")
    return dict(
        strategy="shared" if shared else "independent",
        classifier_schedule=modes,
        classifications=len(choices),
        decisions=[a for a, _, _ in replies],
        http=[s for _, s, _ in replies],
        runs=len(records),
        business_calls=len(calls) - observed,
        winner=expected_winner,
    )


def main():
    with TemporaryDirectory(prefix="df-select-") as folder:
        configure(Path(folder))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from scripts.benchmark.agent_tasks.runtime.scripted_model import (
            ScriptedChatModel,
        )
        from starlette.testclient import TestClient

        play = ScriptedChatModel._play
        calls = []

        def observe(self, messages, run_manager):
            system = " ".join(str(m.content) for m in messages if m.type == "system")
            calls.append([k for k, v in MARKERS.items() if v in system])
            return play(self, messages, run_manager)

        with patch.object(ScriptedChatModel, "_play", observe), TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            for agent in ("finance", "procurement"):
                gw.call("POST", "/api/agents", json={"name": agent, "soul": MARKERS[agent]})
            rows = []
            for mode in [
                ("finance", "finance"),
                ("finance", "procurement"),
                ("procurement", "finance"),
                ("clarify", "clarify"),
            ]:
                for shared in [False, True]:
                    rows.append(pair(gw, calls, mode, shared))
            print(json.dumps(rows))
            Path(__file__).with_name("classification-results.json").write_text(
                json.dumps(rows, indent=2) + "\n"
            )


if __name__ == "__main__":
    main()
