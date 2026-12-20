"""Ablation of imperative negation in an offline bilingual routing baseline."""

import re

from .evaluate import PATTERNS, catalog, decide

# Ignore only a negative instruction at a clause boundary. A negative question about
# payment (e.g. "Has the invoice not been paid?") still expresses a payment intent.
BOUNDARY = re.compile(r"[,，。.;；!?！？\n]|\s+[-—]\s+")
DISMISS = re.compile(
    r"^(?:不要|别|不用|无需|忽略|不必|暂不)(?:查|看|管|考虑|核对|确认|处理|问|理会|查询)?|^(?:do not|don't|ignore|skip|disregard)\b"
)
EXTRA = {
    "finance": r"款.{0,2}打|打款|\bremittance\b",
    "procurement": r"快递|物流|\bparcel\b",
    "legal": r"违约金|解除合同|取消.{0,5}协议",
}


def route(row, arm):
    if arm == "baseline" or row["manual"] or row["bound"] or row["mode"] == "off":
        return decide(row, "intent")
    if arm not in ("scope", "scope_vocab"):
        raise ValueError(arm)
    pieces = [s.strip() for s in BOUNDARY.split(row["text"].casefold())]
    active = [s for s in pieces if not DISMISS.search(s)]
    domains = {
        a
        for a, p in PATTERNS.items()
        if any(re.search(p, s) or (arm == "scope_vocab" and re.search(EXTRA[a], s)) for s in active)
    }
    if len(domains) != 1:
        return "clarify"
    selected = next(iter(domains))
    return selected if selected in catalog(row) else "clarify"
