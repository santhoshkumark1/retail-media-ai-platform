"""LLM / tool observability.

MEASURED  : input/output tokens (from the API's `usage` field), latency (wall clock), errors.
ESTIMATED : cost in USD = tokens x public list price below (OpenAI: the prices set in
            OPENAI_INPUT_PRICE_PER_MTOK / OPENAI_OUTPUT_PRICE_PER_MTOK). Excludes caching discounts,
            taxes and negotiated rates; treat as an order-of-magnitude estimate.
"""
from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler

import pandas as pd
from sqlalchemy import insert, select
from sqlalchemy.engine import Engine

from backend.config import get_settings
from database import db

# USD per 1M tokens (input, output). Anthropic list prices as of Nov 2026.
PRICE_PER_MTOK = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def model_prices(model: str) -> tuple[float, float] | None:
    if model in PRICE_PER_MTOK:
        return PRICE_PER_MTOK[model]
    if model and model == os.getenv("OPENAI_MODEL"):
        pin, pout = os.getenv("OPENAI_INPUT_PRICE_PER_MTOK"), os.getenv("OPENAI_OUTPUT_PRICE_PER_MTOK")
        if pin and pout:
            return float(pin), float(pout)
    return None


def estimate_cost_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    prices = model_prices(model)
    if prices is None or input_tokens is None or output_tokens is None:
        return None
    pin, pout = prices
    return round(input_tokens / 1e6 * pin + output_tokens / 1e6 * pout, 6)


def get_logger() -> logging.Logger:
    logger = logging.getLogger("retail_media_ai")
    if not logger.handlers:
        logs = get_settings().logs_dir
        logs.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(logs / "agent.jsonl", maxBytes=5_000_000, backupCount=3)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def log_event(event: str, **fields) -> None:
    """Structured JSON-lines execution log. Never pass secrets or full prompts here."""
    get_logger().info(json.dumps({"event": event, "ts": pd.Timestamp.now("UTC").isoformat(), **fields}, default=str))


def record_llm_call(request_id: str, mode: str, model: str | None, input_tokens: int | None,
                    output_tokens: int | None, latency_ms: float, status: str, error: str | None = None,
                    engine: Engine | None = None) -> None:
    cost = estimate_cost_usd(model or "", input_tokens, output_tokens)
    try:
        with (engine or db.get_engine()).begin() as conn:
            conn.execute(insert(db.llm_calls).values(
                request_id=request_id, mode=mode, model=model, input_tokens=input_tokens,
                output_tokens=output_tokens, estimated_cost_usd=cost, latency_ms=round(latency_ms, 1),
                status=status, error=(error or "")[:2000] or None))
    except Exception as exc:  # observability must never break the user request
        log_event("observability_write_failed", error=str(exc))
    log_event("llm_call", request_id=request_id, mode=mode, model=model, input_tokens=input_tokens,
              output_tokens=output_tokens, estimated_cost_usd=cost, latency_ms=round(latency_ms, 1),
              status=status, error=error)


def record_tool_calls(request_id: str, calls, engine: Engine | None = None) -> None:
    if not calls:
        return
    rows = [{"request_id": request_id, "tool_name": c.name, "args_json": json.dumps(c.arguments)[:2000],
             "latency_ms": round(c.latency_ms, 1), "status": "error" if c.is_error else "ok",
             "error": (c.error or "")[:2000] or None} for c in calls]
    try:
        with (engine or db.get_engine()).begin() as conn:
            conn.execute(insert(db.tool_calls), rows)
    except Exception as exc:
        log_event("observability_write_failed", error=str(exc))
    for r in rows:
        log_event("tool_call", **r)


def llm_call_log(limit: int = 500, engine: Engine | None = None) -> pd.DataFrame:
    with (engine or db.get_engine()).connect() as conn:
        return pd.DataFrame(conn.execute(
            select(db.llm_calls).order_by(db.llm_calls.c.id.desc()).limit(limit)).mappings().all())


def tool_call_log(limit: int = 1000, engine: Engine | None = None) -> pd.DataFrame:
    with (engine or db.get_engine()).connect() as conn:
        return pd.DataFrame(conn.execute(
            select(db.tool_calls).order_by(db.tool_calls.c.id.desc()).limit(limit)).mappings().all())
