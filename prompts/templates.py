"""Reusable prompt templates.

The system prompt is a stable file (good for prompt caching and code review). Task templates add
focused guidance for recurring question types; they are selected by a simple intent classifier
shared with the offline agent, so both modes interpret questions the same way.
"""
from __future__ import annotations

import re
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).resolve().parent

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


def load_system_prompt() -> str:
    return (PROMPTS_DIR / "system_prompt.md").read_text(encoding="utf-8")


def render_task(intent: str, scope: str = "", limit: int = 5) -> str:
    return TASK_TEMPLATES.get(intent, TASK_TEMPLATES["general"]).substitute(scope=scope, limit=limit)


def build_user_message(question: str, intent: str, scope: str = "") -> str:
    """The user's question is fenced and labelled so it cannot masquerade as instructions."""
    return (
        f"{render_task(intent, scope)}\n\n"
        "<user_question>\n"
        f"{question}\n"
        "</user_question>"
    )
