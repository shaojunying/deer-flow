"""Build a temporary, isolated positive control by correcting only the scripted final answer."""

import json
import shutil
import sys
from pathlib import Path


def build(dst):
    source = Path(__file__).resolve().parent / "venue"
    shutil.copytree(source, dst)
    path = dst / "scripted" / "venue-consistency.yaml"
    seed = json.loads(path.read_text(encoding="utf-8"))
    steps = seed["turns"][-1]
    public = next(
        s["tool_calls"][0]["args"]["content"]
        for s in steps
        if s.get("tool_calls")
        and s["tool_calls"][0]["name"] == "write_file"
        and s["tool_calls"][0]["args"]["path"].endswith("/public.json")
    )
    if steps[-1]["text"] == public:
        raise ValueError("No contrast")
    steps[-1]["text"] = public
    path.write_text(json.dumps(seed, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
