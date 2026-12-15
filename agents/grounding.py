"""Grounding checks: is every number in an answer traceable to a tool result?

Checks
  1. key_metrics: each value must match a number in the named tool's output.
  2. answer text: every number written in the prose must match some tool output number,
     allowing display transforms (fraction -> percent, rounding to the shown precision).
  3. recommendations: campaign_id must have appeared in a tool result.

Heuristic exemptions (documented, deliberately narrow): small whole numbers <= 60 without
units (day counts, list lengths such as "3 campaigns", "14 days") and calendar dates/years.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\$?\d[\d,]*(?:\.\d+)?\s*(?:%|x\b|k\b|K\b)?")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# Dates written in prose ("November 23–29, 2026", "Nov 17, 2026", "November 2026"): the year is not a metric.
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
PROSE_DATE_RE = re.compile(rf"\b{_MONTH}\s+(?:\d{{1,2}}(?:\s*[–-]\s*(?:{_MONTH}\s+)?\d{{1,2}})?,?\s+)?(?:19|20)\d{{2}}\b")
CAMPAIGN_RE = re.compile(r"\b[A-Z]{3}-C\d{3}\b")


@dataclass
class GroundingReport:
    numbers_checked: int = 0
    unsupported_numbers: list[str] = field(default_factory=list)
    key_metrics_checked: int = 0
    unsupported_key_metrics: list[str] = field(default_factory=list)
    unsupported_campaign_ids: list[str] = field(default_factory=list)

    @property
    def unsupported_claims(self) -> int:
        return len(self.unsupported_numbers) + len(self.unsupported_key_metrics) + len(self.unsupported_campaign_ids)

    @property
    def grounded(self) -> bool:
        return self.unsupported_claims == 0

    def as_dict(self) -> dict:
        return {"grounded": self.grounded, "unsupported_claims": self.unsupported_claims,
                "numbers_checked": self.numbers_checked, "unsupported_numbers": self.unsupported_numbers,
                "key_metrics_checked": self.key_metrics_checked,
                "unsupported_key_metrics": self.unsupported_key_metrics,
                "unsupported_campaign_ids": self.unsupported_campaign_ids}


def collect_numbers(obj) -> list[float]:
    out: list[float] = []
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(collect_numbers(v))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(collect_numbers(v))
    elif isinstance(obj, str):
        for m in NUMBER_RE.finditer(DATE_RE.sub(" ", obj)):  # numbers inside tool-provided strings
            v = _parse(m.group())
            if v is not None:
                out.append(v[0])
    return out


def collect_strings(obj) -> str:
    if isinstance(obj, dict):
        return " ".join(collect_strings(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return " ".join(collect_strings(v) for v in obj)
    return str(obj) if isinstance(obj, str) else ""


def _parse(token: str) -> tuple[float, int, str] | None:
    """-> (value, decimals shown, unit) where unit in {'%', 'x', 'k', ''}."""
    t = token.strip().replace("$", "").replace(",", "").replace(" ", "")
    unit = ""
    if t[-1:] in "%xkK":
        unit, t = t[-1].lower(), t[:-1]
    try:
        value = float(t)
    except ValueError:
        return None
    decimals = len(t.split(".")[1]) if "." in t else 0
    return value, decimals, unit


def _matches(shown: float, decimals: int, unit: str, truth: list[float]) -> bool:
    candidates = []
    for v in truth:
        candidates += [v, abs(v)]
        if unit == "%" or unit == "":
            candidates += [v * 100, abs(v) * 100]  # fraction shown as percent
        if unit == "k":
            candidates += [v / 1000, abs(v) / 1000]
    tol = 0.5 * 10 ** (-decimals) + 1e-9  # rounding to the displayed precision
    if unit == "k" or decimals == 0:
        tol = max(tol, 0.5)
    return any(abs(shown - c) <= tol or (c and abs(shown - c) / abs(c) <= 0.005) for c in candidates)


def check_grounding(answer: dict, tool_results: list[tuple[str, dict]]) -> GroundingReport:
    rep = GroundingReport()
    all_numbers = [n for _, r in tool_results for n in collect_numbers(r)]
    by_tool: dict[str, list[float]] = {}
    for name, r in tool_results:
        by_tool.setdefault(name, []).extend(collect_numbers(r))
    tool_text = " ".join(collect_strings(r) for _, r in tool_results)

    for km in answer.get("key_metrics", []):
        rep.key_metrics_checked += 1
        truth = by_tool.get(km.get("source_tool"), [])
        if not any(abs(km["value"] - t) <= max(1e-6, abs(t) * 0.001) for t in truth):
            rep.unsupported_key_metrics.append(f"{km.get('name')}={km.get('value')} ({km.get('source_tool')})")

    text = PROSE_DATE_RE.sub(" ", DATE_RE.sub(" ", answer.get("answer", "")))
    text = CAMPAIGN_RE.sub(" ", text)
    for m in NUMBER_RE.finditer(text):
        parsed = _parse(m.group())
        if parsed is None:
            continue
        value, decimals, unit = parsed
        if unit == "" and decimals == 0 and abs(value) <= 60 and "$" not in m.group():
            continue  # counts / day windows
        rep.numbers_checked += 1
        if not _matches(value, decimals, unit, all_numbers):
            rep.unsupported_numbers.append(m.group().strip())

    for rec in answer.get("recommendations", []):
        if rec.get("campaign_id") not in tool_text:
            rep.unsupported_campaign_ids.append(rec.get("campaign_id"))
    return rep
