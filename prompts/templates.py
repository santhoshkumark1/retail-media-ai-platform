"""Reusable prompt templates and versioned system prompts.

System prompts are versioned files in prompts/versions/ (v1 basic, v2 structured, v3 few-shot). Each
file is stable text (good for prompt caching and code review) with a small front matter block. To change
a prompt, add a new version instead of editing an old one, so earlier eval results stay comparable.

Task templates add focused guidance for recurring question types; they are selected by a simple intent
classifier shared with the offline agent, so both modes interpret questions the same way. A prompt version
can turn task templates off (v1 does, to act as a true zero-shot baseline).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).resolve().parent
VERSIONS_DIR = PROMPTS_DIR / "versions"
DEFAULT_PROMPT_VERSION = "v2"  # the version the app uses unless PROMPT_VERSION says otherwise

TASK_TEMPLATES: dict[str, Template] = {
    "lowest_roas": Template(
        "Task: identify the campaigns with the lowest ROAS$scope. Use get_campaign_metrics with "
        "sort_by='roas' and ascending=true. Report campaign_id, retailer, ROAS and spend for the bottom $limit."
    ),
    "best_retailer": Template(
        "Task: determine which retailer performs best. Use compare_retailers. Rank primarily by ROAS, and "
        "mention revenue, ACoS and profit so the trade-off between efficiency and scale is visible."
    ),
    "decline_diagnosis": Template(
        "Task: explain why performance declined$scope. Use analyze_performance_change "
        "(only_declines=true unless a specific campaign or retailer is named). For each declining campaign, "
        "name the primary driver (CTR, CVR, CPC, AOV or impressions) with its % change."
    ),
    "budget_review": Template(
        "Task: list campaigns that should be reviewed for budget adjustments. Use get_budget_review_candidates. "
        "Return them as `recommendations` (they will go to a human approval queue; nothing is executed)."
    ),
    "weekly_report": Template(
        "Task: generate the weekly campaign performance report. Use generate_weekly_report and summarise the "
        "headline KPIs with week-over-week changes, the best retailer, and items needing attention. "
        "Mention the Excel file path."
    ),
    "general": Template("Task: answer the question using the most relevant tool(s)."),
}

INTENT_RULES: list[tuple[str, str]] = [
    ("weekly_report", r"\b(report|summary|summarize|summarise)\b"),
    ("budget_review", r"\b(budget|reallocat\w*|adjust\w*|should .* review|review .* campaigns?|cut|scale up|increase spend)\b"),
    ("decline_diagnosis", r"\b(why|declin\w*|drop\w*|fell|fall\w*|decreas\w*|worse\w*|down)\b"),
    ("best_retailer", r"\b(retailers?|amazon|walmart|target)\b.*\b(best|top|perform\w*|compare|comparison|vs|versus|leading)\b"
                      r"|\b(best|top|compare)\b.*\bretailers?\b"),
    ("lowest_roas", r"\b(lowest|worst|weakest|poorest|bottom|underperform\w*)\b"),
]


def classify_intent(question: str) -> str:
    q = question.lower()
    for intent, pattern in INTENT_RULES:
        if re.search(pattern, q):
            return intent
    return "general"


class PromptVersionError(ValueError):
    pass


@dataclass(frozen=True)
class PromptVersion:
    version: str
    name: str
    description: str
    use_task_templates: bool
    system: str
    path: Path


def _parse(path: Path) -> PromptVersion:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise PromptVersionError(f"{path.name}: missing front matter")
    header, body = text[4:].split("\n---\n", 1)
    meta = dict(line.split(":", 1) for line in header.strip().splitlines())
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    for key in ("version", "name", "description", "use_task_templates"):
        if key not in meta:
            raise PromptVersionError(f"{path.name}: front matter needs '{key}'")
    if not body.strip():
        raise PromptVersionError(f"{path.name}: empty prompt")
    return PromptVersion(meta["version"], meta["name"], meta["description"],
                         meta["use_task_templates"].lower() == "true", body.strip() + "\n", path)


def list_prompt_versions() -> dict[str, PromptVersion]:
    versions = {}
    for path in sorted(VERSIONS_DIR.glob("v*.md")):
        pv = _parse(path)
        versions[pv.version] = pv
    return versions


def get_prompt_version(version: str | None = None) -> PromptVersion:
    version = version or DEFAULT_PROMPT_VERSION
    versions = list_prompt_versions()
    if version not in versions:
        raise PromptVersionError(f"unknown prompt version {version!r}; choose one of {sorted(versions)}")
    return versions[version]


def load_system_prompt(version: str | None = None) -> str:
    return get_prompt_version(version).system


def render_task(intent: str, scope: str = "", limit: int = 5) -> str:
    return TASK_TEMPLATES.get(intent, TASK_TEMPLATES["general"]).substitute(scope=scope, limit=limit)


def build_user_message(question: str, intent: str, scope: str = "", use_task_templates: bool = True) -> str:
    """The user's question is fenced and labelled so it cannot masquerade as instructions."""
    task = f"{render_task(intent, scope)}\n\n" if use_task_templates else ""
    return f"{task}<user_question>\n{question}\n</user_question>"
