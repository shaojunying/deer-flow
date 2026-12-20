"""Same-key first requests released together into a real single-worker local Gateway."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import uuid4

from gateway_check import MARKERS, configure, ensure


def race(gw, agents):
    import time

    from scripts.benchmark.agent_tasks.runtime.gateway import wait_terminal

    thread = gw.create_thread()
    base = "/api/threads/" + thread + "/runs"
    headers = gw.headers | {"Idempotency-Key": str(uuid4())}
    barrier = Barrier(2, timeout=15)

    def send(agent):
        body = dict(
            assistant_id=agent,
            input={"messages": [dict(role="user", content="Synthetic order request")]},
            on_disconnect="continue",
        )
        barrier.wait()
        return gw.client.post(base, json=body, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as executor:
        pair = list(executor.map(send, agents))
    statuses = [r.status_code for r in pair]
    ids = {r.json()["run_id"] for r in pair if r.is_success}
    ensure(len(ids) == 1, f"Unexpected first admissions {statuses}, {len(ids)} distinct IDs")
    rid = next(iter(ids))
    done = wait_terminal(gw, thread, rid, time.monotonic() + 20)
    records = gw.call("GET", base)
    ensure(
        done and done["status"] == "success" and len(records) == 1 and records[0]["run_id"] == rid,
        "Expected one success",
    )
    for agent, response in zip(agents, pair):
        if response.is_success:
            ensure(done["assistant_id"] == agent, "Winner does not match accepted assistant")
    expected = [200, 200] if agents[0] == agents[1] else [200, 409]
    ensure(sorted(statuses) == expected, f"{agents} got {statuses}, wanted {expected}")
    return {
        "requests": agents,
        "statuses": statuses,
        "winner": done["assistant_id"],
        "unique_runs": len(records),
    }


def main():
    with TemporaryDirectory(prefix="routing-first-") as tmp:
        configure(Path(tmp))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from starlette.testclient import TestClient

        with TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            for a in ("finance", "procurement"):
                gw.call("POST", "/api/agents", json={"name": a, "soul": MARKERS[a]})
            cases = [
                ("finance", "finance"),
                ("finance", "procurement"),
                ("procurement", "finance"),
                ("procurement", "procurement"),
            ]
            rows = [race(gw, agents) for agents in cases]
            print(rows)
            (Path(__file__).parent / "race-results.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
