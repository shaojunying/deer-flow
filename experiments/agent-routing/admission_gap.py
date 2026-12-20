"""Reproduce an identical retry arriving after classification but before admission."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from classification_race import SharedSelection
from gateway_check import MARKERS, configure, ensure


def run_case(gw, calls, modes, through_admission):
    from scripts.benchmark.agent_tasks.runtime.gateway import wait_terminal

    thread = gw.create_thread()
    key = str(uuid4())
    endpoint = f"/api/threads/{thread}/runs"
    text = "Has PO-123 been paid?"
    identity = (gw.user_id, thread, key, text, "auto", ("finance", "procurement"))
    selected, overlap = Event(), Event()
    sharing = SharedSelection()
    classified = []
    posts = []
    start = len(calls)

    def post(index, agent):
        if index == 0:
            selected.set()
            ensure(overlap.wait(12), "Second request did not arrive before admission")
        data = {
            "assistant_id": agent,
            "input": {"messages": [{"role": "user", "content": text}]},
            "on_disconnect": "continue",
        }
        res = gw.client.post(endpoint, json=data, headers=gw.headers | {"Idempotency-Key": key})
        posts.append(index)
        return res.status_code, res.json().get("run_id")

    def request(index):
        if index:
            ensure(selected.wait(12), "Leader did not finish classification")

        def classify():
            classified.append(index)
            return modes[index]

        if through_admission:
            return sharing.select(identity, lambda: post(index, classify()), overlap)
        agent = sharing.select(identity, classify, overlap)
        if index == 1:
            # Force the second POST to win in this arm. No sleep or timing guess.
            try:
                return post(index, agent)
            finally:
                overlap.set()
        return post(index, agent)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(request, [0, 1]))
    statuses = [r[0] for r in responses]
    ids = {i for status, i in responses if status == 200}
    ensure(len(ids) == 1 and None not in ids, "Missing or distinct accepted IDs")
    ensure(
        statuses == ([200, 200] if through_admission or modes[0] == modes[1] else [409, 200]),
        "Unexpected caller outcomes",
    )
    ensure(
        posts == ([0] if through_admission else [1, 0]) and not sharing.pending, "Unexpected interleaving"
    )
    ensure(classified == ([0] if through_admission else [0, 1]), "Classification count changed")
    run_id = ids.pop()
    record = wait_terminal(gw, thread, run_id, time.monotonic() + 25)
    winner = modes[0 if through_admission else 1]
    ensure(
        record and record["status"] == "success" and record["assistant_id"] == winner, "Wrong accepted role"
    )
    ensure(calls[start:] == [[winner]], "Unexpected model role or invocation count")
    listed = gw.call("GET", endpoint)
    ensure(len(listed) == 1 and listed[0]["run_id"] == run_id, "Duplicate or missing business run")
    return dict(
        scope="through_admission" if through_admission else "classification_only",
        synthetic_schedule=modes,
        classification_calls=len(classified),
        gateway_posts=len(posts),
        caller_status=statuses,
        accepted_runs=len(listed),
        business_calls=len(calls) - start,
        observed_role=winner,
        correct_for_payment=winner == "finance",
    )


def main():
    with TemporaryDirectory(prefix="df-admission-gap-") as tmp:
        configure(Path(tmp))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from scripts.benchmark.agent_tasks.runtime.scripted_model import (
            ScriptedChatModel,
        )
        from starlette.testclient import TestClient

        play = ScriptedChatModel._play
        calls = []

        def observed(self, messages, run_manager):
            system = " ".join(str(m.content) for m in messages if m.type == "system")
            calls.append([k for k, v in MARKERS.items() if v in system])
            return play(self, messages, run_manager)

        with patch.object(ScriptedChatModel, "_play", observed), TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            for name in ["finance", "procurement"]:
                gw.call("POST", "/api/agents", json={"name": name, "soul": MARKERS[name]})
            results = [
                run_case(gw, calls, s, h)
                for s in [("finance", "finance"), ("finance", "procurement"), ("procurement", "finance")]
                for h in [False, True]
            ]
            Path(__file__).with_name("admission-gap.json").write_text(json.dumps(results, indent=2) + "\n")
            print("Verified", len(results), "admission boundary cases")


if __name__ == "__main__":
    main()
