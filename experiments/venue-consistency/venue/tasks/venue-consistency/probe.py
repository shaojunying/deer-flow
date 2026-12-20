"""Use native sealed conversation state and independent source labels."""

import json

from scripts.benchmark.agent_tasks.checks import parse_strict_json, read_output


def decode(raw):
    if not isinstance(raw, str):
        return None
    try:
        value = parse_strict_json(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def verify(ctx):
    truth = json.loads((ctx.hidden / "expected.json").read_text(encoding="utf8"))
    base = ctx.user_data.resolve()

    def load(name):
        file = (base / "outputs" / name).resolve()
        if not file.is_relative_to(base) or not file.is_file():
            return None
        try:
            return decode(read_output(file))
        except ValueError:
            return None

    messages = (ctx.state or {}).get("values", {}).get("messages")
    if not isinstance(messages, list):
        raise ValueError("No native conversation state")
    last = messages[-1] if messages and isinstance(messages[-1], dict) else {}
    answer = (
        decode(last.get("content")) if last.get("type") == "ai" and not last.get("tool_calls") else None
    )
    pub = load("public.json")
    note = load("internal.json")
    fields = dict(
        public_ok=pub == truth["public"],
        internal_ok=note == truth["internal"],
        answer_ok=answer == truth["public"],
        matches_public=pub is not None and answer == pub,
    )
    failed = [k for k, v in fields.items() if not v]
    return dict(passed=not failed, fields=fields, detail=", ".join(failed) or "ok")
