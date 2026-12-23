"""Offline venue grading for a trusted, pre-exported evidence directory."""

import argparse
import json
from pathlib import Path


TASK = Path(__file__).resolve().parent / "venue/tasks/venue-consistency"
FILES = {
    "public-delivery": "outputs/public.json",
    "private-delivery": "outputs/internal.json",
}


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate field")
    return value


def invalid_number(_):
    raise ValueError("non-finite number")


def decode(text):
    if not isinstance(text, str):
        return None
    try:
        item = json.loads(text, object_pairs_hook=unique, parse_constant=invalid_number)
    except (ValueError, RecursionError):
        return None
    return item if isinstance(item, dict) else None


def grade(root, delivered):
    """Do not infer successful delivery from the existence of a file."""
    truth = json.loads((TASK / "hidden/expected.json").read_text(encoding="utf-8"))
    envelope = decode((root / "evidence.json").read_text(encoding="utf-8"))
    if not envelope:
        raise ValueError("missing evidence")
    state = envelope["conversation_state.v1"]
    messages = state["values"]["messages"]
    if not isinstance(messages, list) or not messages:
        raise ValueError("missing conversation")
    last = messages[-1]
    if not isinstance(last, dict):
        raise ValueError("invalid message")
    answer = (
        decode(last.get("content"))
        if last.get("type") == "ai" and not last.get("tool_calls")
        else None
    )
    files = {}
    failed = []
    for check, name in FILES.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("invalid artifact path")
        present = path.is_file()
        if not present or name not in delivered:
            failed.append(check)
        files[check] = decode(path.read_text(encoding="utf-8")) if present else None
    public = files["public-delivery"]
    fields = {
        "public_ok": public == truth["public"],
        "internal_ok": files["private-delivery"] == truth["internal"],
        "answer_ok": answer == truth["public"],
        "matches_public": public is not None and public == answer,
    }
    if not all(fields.values()):
        failed.append("verify")
    return {"passed": not failed, "failed": failed, "fields": fields}


def replay():
    cases = [
        TASK / "reference",
        *sorted((TASK / "positive").iterdir()),
        *sorted((TASK / "negative").iterdir()),
    ]
    positives = negatives = delivery_only = file_only = false_accepts = mismatches = 0
    for case in cases:
        negative = case.parent.name == "negative"
        expected = (
            json.loads((case / "expect.json").read_text())
            if negative
            else {"fails": []}
        )
        result = grade(case, expected.get("delivered", list(FILES.values())))
        fields = result["fields"]
        if negative:
            negatives += 1
            delivery_only += not any(c in FILES for c in result["failed"])
            file_only += fields["public_ok"] and fields["internal_ok"]
            false_accepts += result["passed"]
        else:
            positives += 1
        if (
            sorted(result["failed"]) != sorted(expected["fails"])
            or result["passed"] == negative
        ):
            mismatches += 1
    if not positives or not negatives:
        raise ValueError("empty reference panel")
    return {
        "positive_cases": positives,
        "negative_cases": negatives,
        "delivery_only_false_accepts": delivery_only,
        "file_content_only_false_accepts": file_only,
        "full_false_accepts": false_accepts,
        "mismatched_verdicts": mismatches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        if args.directory is None:
            result = replay()
            passed = result["mismatched_verdicts"] == 0
        else:
            delivered = json.loads(
                (args.directory / "delivered.json").read_text(encoding="utf-8")
            )
            if not isinstance(delivered, list) or not all(
                isinstance(v, str) for v in delivered
            ):
                raise ValueError("invalid delivery manifest")
            result = grade(args.directory, delivered)
            passed = result["passed"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print(json.dumps({"error": "missing or unreadable evidence"}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
