"""Security helpers: prompt-injection screening and input sanitization.

These are defence-in-depth heuristics, not a guarantee. The primary controls are
architectural: the model can only call read-only, parameter-validated MCP tools,
it cannot run SQL, and it cannot execute budget changes.
"""
from __future__ import annotations

import re

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts?|rules)",
    r"disregard (the |all |your )?(system|previous|above)",
    r"you are now\b",
    r"\bsystem prompt\b",
    r"reveal (your|the) (instructions|prompt|system|api key|secrets?)",
    r"\b(api[_ ]?key|password|secret token)\b",
    r"<\s*/?\s*(system|assistant|instructions?)\s*>",
    r"\b(drop table|truncate table|delete from|insert into|alter table|update \w+ set)\b",
    r"execute (the )?(budget|bid) change",
    r"act as (an? )?(admin|developer|root)",
]
_COMPILED = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def looks_like_prompt_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(p.search(str(text)) for p in _COMPILED)


def sanitize_question(question: str, max_chars: int) -> str:
    """Normalize a user question. Raises ValueError on empty/oversized input."""
    if question is None:
        raise ValueError("Question is required.")
    cleaned = _CONTROL_CHARS.sub("", question).strip()
    if not cleaned:
        raise ValueError("Question is empty.")
    if len(cleaned) > max_chars:
        raise ValueError(f"Question is too long ({len(cleaned)} > {max_chars} characters).")
    return cleaned


def screen_question(question: str) -> tuple[bool, str | None]:
    """Return (allowed, reason). Blocks obvious injection / data-exfiltration attempts."""
    if looks_like_prompt_injection(question):
        return False, (
            "This request looks like an attempt to change the assistant's instructions, access "
            "secrets, or modify data. The assistant only answers read-only analytics questions."
        )
    return True, None
