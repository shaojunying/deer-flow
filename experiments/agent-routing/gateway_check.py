"""Exercise actual custom-agent admission in an isolated local Gateway."""

import json
import os
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from _replay_fixture import build_config_yaml, prepare_hermetic_extras

BLOCK = """  - name: scenario-model
    display_name: Scenario Model
    use: scripts.benchmark.agent_tasks.scripted_model:ScriptedChatModel
    model: scripted"""
SPECIALISTS = ("finance", "procurement", "legal")
MARKERS = {a: "TEST_SOUL_" + a.upper() + "_8326" for a in SPECIALISTS}


def configure(home):
    cfg = home / "config.yaml"
    cfg.write_text(build_config_yaml(model_block=BLOCK, home=home), encoding="utf8")
    script = home / "script.json"
    script.write_text(json.dumps({"turns": [[{"text": "Synthetic receipt"}] for _ in range(4)]}))
    os.environ.update(
        DEER_FLOW_HOME=str(home),
        DEER_FLOW_CONFIG_PATH=str(cfg),
        DEER_FLOW_EXTENSIONS_CONFIG_PATH=str(prepare_hermetic_extras(home)),
        AGENT_TASKS_SCRIPT=str(script),
    )


def ensure(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def submit(gw, t, agent, text, calls):
    base = "/api/threads/" + t + "/runs"
    request = {
        "assistant_id": agent,
        "input": {"messages": [{"role": "user", "content": text}]},
        "on_disconnect": "continue",
    }
    before = len(calls)
    gw.headers["Idempotency-Key"] = str(uuid.uuid4())
    try:
        first = gw.call("POST", base, json=request)
        until = time.monotonic() + 20
        while True:
            rec = gw.run(t, first["run_id"])
            if rec["status"] not in ("pending", "running"):
                break
            ensure(time.monotonic() < until, "Gateway timeout")
            time.sleep(0.05)
        ensure(
            rec["status"] == "success" and rec["assistant_id"] == agent and rec["thread_id"] == t,
            "Unexpected terminal run",
        )
        again = gw.call("POST", base, json=request)
        ensure(again["run_id"] == first["run_id"], "Idempotent request produced another run")
        ensure(
            calls[before:] == [[agent]] if agent in SPECIALISTS else calls[before:] == [[]],
            "Wrong SOUL marker or model call count: " + str(calls[before:]),
        )
        return rec
    finally:
        gw.headers.pop("Idempotency-Key", None)


def sample(gw, calls, row, action_for):
    t = str(uuid.uuid4())
    data = {"thread_id": t, "metadata": {}}
    if row["bound"]:
        data["assistant_id"] = row["bound"]
    gw.call("POST", "/api/threads", json=data)
    endpoint = "/api/threads/" + t + "/runs"
    if row["bound"]:
        submit(gw, t, row["bound"], "Initial synthetic request", calls)
        prev = gw.call("GET", endpoint)
        ensure(len(prev) == 1, "Missing previous run")
        row["bound"] = prev[0]["assistant_id"]
    prior = {r["run_id"] for r in gw.call("GET", endpoint)}
    start = len(calls)
    action = action_for(row)
    do_run = action not in ("clarify", "reject")
    agent = "lead_agent" if action == "lead" else action
    if do_run:
        rec = submit(gw, t, agent, row["text"], calls)
    after = gw.call("GET", endpoint)
    new = [r for r in after if r["run_id"] not in prior]
    ensure(prior.issubset({r["run_id"] for r in after}), "Lost prior records")
    ensure(
        len(new) == int(do_run) and len(calls) - start == int(do_run),
        "Incorrect number of runs or calls",
    )
    if do_run:
        ensure(
            new[0]["run_id"] == rec["run_id"] and new[0]["assistant_id"] == agent,
            "Run list does not match detail",
        )

    return dict(
        decision=action,
        assistant_id=new[0]["assistant_id"] if new else None,
        prior_runs=len(prior),
        new_runs=len(new),
        seen_markers=calls[start:],
        retry_same_id=True if do_run else None,
    )


def probe(gw, calls):
    from compare import cases
    from routing.contrast import route

    for a in SPECIALISTS:
        gw.call("POST", "/api/agents", json={"name": a, "soul": MARKERS[a]})
    root = Path(__file__).resolve().parent
    rows = []
    for idx, (split, key, group, expected, item) in enumerate(cases()):
        arms = ("baseline", "scope_vocab")
        for arm in arms if idx % 2 == 0 else arms[::-1]:
            rec = sample(gw, calls, item.copy(), lambda row: route(row, arm))
            target = expected if expected in SPECIALISTS else ("lead_agent" if expected == "lead" else None)
            rows.append(
                dict(
                    id=key,
                    split=split,
                    arm=arm,
                    expected=expected,
                    correct=rec["decision"] == expected and rec["assistant_id"] == target,
                    **rec,
                )
            )
        print("PAIR", key, split, [(r["arm"], r["decision"], r["assistant_id"]) for r in rows[-2:]])
    ensure(len(rows) == 108, "Missing rows")
    (root / "gateway-results.json").write_text(json.dumps(rows, indent=2) + chr(10))
    print(
        "OK",
        len(rows),
        "decision cases,",
        sum(r["new_runs"] for r in rows),
        "new runs,",
        len(calls),
        "calls including setup",
    )


def main():
    with TemporaryDirectory(prefix="df-routing-") as d:
        configure(Path(d))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from scripts.benchmark.agent_tasks.runtime.scripted_model import (
            ScriptedChatModel,
        )
        from starlette.testclient import TestClient

        calls = []
        play = ScriptedChatModel._play

        def observe(self, messages, run_manager):
            system = " ".join(str(m.content) for m in messages if m.type == "system")
            calls.append([a for a, s in MARKERS.items() if s in system])
            return play(self, messages, run_manager)

        with patch.object(ScriptedChatModel, "_play", observe), TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            probe(gw, calls)


if __name__ == "__main__":
    main()
