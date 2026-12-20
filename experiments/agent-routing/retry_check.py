"""Local-only experiment on ambiguous retry outcomes. No hosted service."""

import asyncio
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gateway_check import MARKERS, configure, ensure


def experiment(gw, gate, release, calls):
    for a in ("finance", "procurement"):
        gw.call("POST", "/api/agents", json={"name": a, "soul": MARKERS[a]})
    thread = gw.create_thread()
    base = f"/api/threads/{thread}/runs"
    headers = dict(gw.headers)
    headers["Idempotency-Key"] = str(uuid.uuid4())

    def post(agent="finance", prompt="Has PO-123 been paid?"):
        return gw.client.post(
            base,
            json={
                "assistant_id": agent,
                "input": {"messages": [{"role": "user", "content": prompt}]},
                "on_disconnect": "continue",
            },
            headers=headers,
        )

    def check(response):
        ensure(response.status_code in (200, 201, 202), f"Unexpected HTTP status {response.status_code}")
        return response.json()["run_id"]

    try:
        first = check(post())
        ensure(gate.wait(10), "Scripted call did not reach barrier")
        with ThreadPoolExecutor(max_workers=3) as worker:
            retry = [worker.submit(post) for _ in range(3)]
            ids = [check(r.result(8)) for r in retry]
        ensure(ids == [first] * 3, "Retry run identity changed")
        changed = post(prompt="Has PO-999 been paid?")
        other = post(agent="procurement")
        print("During run", changed.status_code, other.status_code, "calls", len(calls))
    finally:
        release.set()
    end = time.monotonic() + 20
    while gw.run(thread, first)["status"] in ("pending", "running"):
        ensure(time.monotonic() < end, "timeout")
        time.sleep(0.05)
    final = gw.run(thread, first)
    ensure(
        final["status"] == "success" and final["assistant_id"] == "finance", "Terminal run was not finance"
    )
    ensure(check(post()) == first, "Late retry received different identity")
    late_changed = post(prompt="Has PO-999 been paid?")
    late_other = post(agent="procurement")
    details = gw.call("GET", base)
    statuses = [r.status_code for r in [changed, other, late_changed, late_other]]
    print("Final status", statuses, "run count", len(details), "calls", calls)
    ensure(statuses == [409] * 4, "Conflict contract not met")
    ensure(
        len(calls) == 1 and calls[0] == ["finance"] and len(details) == 1 and details[0]["run_id"] == first,
        "Duplicate business effect",
    )
    return {
        "concurrent_retries": len(ids),
        "late_retry": True,
        "same_id": True,
        "conflicts_during": statuses[:2],
        "conflicts_after": statuses[2:],
        "run_count": len(details),
        "model_roles": calls.copy(),
    }


def main():
    with TemporaryDirectory(prefix="df-retry-") as tmp:
        configure(Path(tmp))
        from app.gateway.app import create_app
        from scripts.benchmark.agent_tasks.runtime.gateway import Gateway
        from scripts.benchmark.agent_tasks.runtime.scripted_model import (
            ScriptedChatModel,
        )
        from starlette.testclient import TestClient

        real = ScriptedChatModel._agenerate
        gate, release = threading.Event(), threading.Event()
        seen = []

        async def delayed(self, messages, *args, **kwargs):
            system = " ".join(str(m.content) for m in messages if m.type == "system")
            seen.append([a for a, marker in MARKERS.items() if marker in system])
            gate.set()
            ensure(await asyncio.to_thread(release.wait, 15), "Barrier timed out")
            return await real(self, messages, *args, **kwargs)

        with patch.object(ScriptedChatModel, "_agenerate", delayed), TestClient(create_app()) as client:
            gw = Gateway(client)
            gw.login()
            data = experiment(gw, gate, release, seen)
            (Path(__file__).parent / "retry-results.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
