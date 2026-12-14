"""Structured output contract for the campaign assistant (validated with Pydantic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.recommendations import ACTION_TYPES

ActionType = Literal[
    "reduce_budget", "review_bids_and_targeting", "review_bids", "review_conversion_drivers",
    "refresh_creative", "consider_budget_increase",
]
assert set(ActionType.__args__) == set(ACTION_TYPES)  # keep enum and rules in sync


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeyMetric(_Strict):
    name: str = Field(description="Metric name, e.g. 'roas' or 'ad_spend'")
    entity: str = Field(description="What it describes: campaign_id, retailer, or 'all'")
    value: float = Field(description="Raw value copied from the tool result")
    source_tool: str = Field(description="Name of the tool that returned this value")


class MetricValue(_Strict):
    name: str
    value: float


class Recommendation(_Strict):
    campaign_id: str
    action_type: ActionType
    rationale: str
    supporting_metrics: list[MetricValue]


class AgentAnswer(_Strict):
    answer: str
    key_metrics: list[KeyMetric]
    recommendations: list[Recommendation]
    caveats: list[str]


def answer_json_schema() -> dict:
    """JSON schema for Claude structured outputs (every object closed, every field required)."""
    schema = AgentAnswer.model_json_schema()

    def close(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for v in node.values():
                close(v)
        elif isinstance(node, list):
            for v in node:
                close(v)

    close(schema)
    return schema
