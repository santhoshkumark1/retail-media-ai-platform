"""FastAPI backend.

    uvicorn backend.main:app --reload        # docs at http://localhost:8000/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agents.campaign_agent import ask
from backend import analytics, observability, recommendations
from backend.analytics import Filters
from backend.config import get_settings
from backend.ingestion import ingest_from_retailer_api, ingest_upload
from backend.retailer_api import router as simulated_retailer_router
from backend.validation import SchemaError
from database import db
from workflows.reporting import run_and_log


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Retail Media AI Analytics API",
    version="1.0.0",
    description="Campaign analytics, AI assistant and reporting. All campaign data is SYNTHETIC; "
                "retailer APIs under /simulated-retailers are local simulations.",
)
app.include_router(simulated_retailer_router)

RetailerName = Literal["Amazon", "Walmart", "Target"]


def _filters(start_date: date | None, end_date: date | None, retailer: list[RetailerName] | None) -> Filters:
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "start_date must be on or before end_date")
    return Filters(start_date=start_date, end_date=end_date, retailers=list(retailer or []))


# ---------------------------------------------------------------- health
@app.get("/health")
def health():
    cov = analytics.data_coverage()
    return {"status": "ok", "agent_mode": get_settings().resolved_agent_mode(), "data": cov}


# ---------------------------------------------------------------- metrics
@app.get("/metrics/summary")
def metrics_summary(start_date: date | None = None, end_date: date | None = None,
                    retailer: list[RetailerName] | None = Query(None)):
    return analytics.kpi_summary(_filters(start_date, end_date, retailer))


@app.get("/metrics/campaigns")
def metrics_campaigns(start_date: date | None = None, end_date: date | None = None,
                      retailer: list[RetailerName] | None = Query(None),
                      sort_by: Literal["roas", "ad_spend", "attributed_revenue", "ctr", "cpc", "cvr", "acos",
                                       "conversions", "campaign_profit"] = "roas",
                      ascending: bool = False, limit: int = Query(50, ge=1, le=500)):
    df = analytics.campaign_metrics(_filters(start_date, end_date, retailer), sort_by, ascending, limit)
    return {"count": len(df), "campaigns": analytics.df_records(df, 4)}


@app.get("/metrics/retailers")
def metrics_retailers(start_date: date | None = None, end_date: date | None = None):
    return {"retailers": analytics.df_records(analytics.retailer_comparison(_filters(start_date, end_date, None)), 4)}


@app.get("/metrics/underperforming")
def metrics_underperforming(roas_threshold: float = Query(2.0, gt=0, le=50), min_spend: float = Query(1000, ge=0),
                            start_date: date | None = None, end_date: date | None = None):
    df = analytics.underperforming_campaigns(roas_threshold, min_spend, _filters(start_date, end_date, None))
    return {"count": len(df), "campaigns": analytics.df_records(df, 4)}


@app.get("/metrics/changes")
def metrics_changes(period_days: int = Query(14, ge=7, le=45), only_declines: bool = True):
    return analytics.declining_campaigns(period_days) if only_declines else analytics.performance_change(period_days)


@app.get("/metrics/trend")
def metrics_trend(freq: Literal["D", "W"] = "W", by: Literal["retailer", "campaign_type"] | None = None):
    return {"trend": analytics.df_records(analytics.trend(freq=freq, by=by), 4)}


# ---------------------------------------------------------------- ingestion
@app.post("/ingest/upload")
async def ingest_file(file: UploadFile = File(...)):
    content = await file.read()
    try:
        return ingest_upload(content, file.filename or "upload.csv", engine=db.get_engine())
    except SchemaError as exc:
        raise HTTPException(422, str(exc)) from exc


class RetailerPull(BaseModel):
    start_date: date
    end_date: date


@app.post("/ingest/retailer/{retailer}")
def ingest_retailer(retailer: Literal["amazon", "walmart", "target"], body: RetailerPull):
    """Pull from the SIMULATED retailer API (served by this same app) and ingest."""
    import httpx

    with httpx.Client(base_url=get_settings().api_base_url, timeout=60) as client:
        try:
            return ingest_from_retailer_api(retailer, str(body.start_date), str(body.end_date), client=client)
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"Simulated retailer API error: {exc}") from exc


# ---------------------------------------------------------------- AI assistant
class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    mode: Literal["llm", "claude", "offline"] | None = None  # "claude" = older name for "llm"
    queue_recommendations: bool = True


@app.post("/assistant/ask")
async def assistant_ask(req: AskRequest):
    s = get_settings()
    if req.mode in {"llm", "claude"} and not s.llm_key_present:
        raise HTTPException(400, f"LLM mode requested but no API key is configured for provider '{s.llm_provider}'")
    result = await ask(req.question, req.mode, req.queue_recommendations)
    return result.to_dict()


# ---------------------------------------------------------------- recommendations (human-in-the-loop)
@app.get("/recommendations")
def list_recs(status: Literal["pending", "approved", "rejected"] | None = None):
    df = recommendations.list_recommendations(status)
    return {"count": len(df), "recommendations": analytics.df_records(df, 4) if not df.empty else []}


class Decision(BaseModel):
    status: Literal["approved", "rejected"]
    reviewer: str = Field(..., min_length=1, max_length=100)
    note: str = Field("", max_length=1000)


@app.post("/recommendations/{rec_id}/decision")
def decide(rec_id: int, d: Decision):
    if not recommendations.decide(rec_id, d.status, d.reviewer, d.note):
        raise HTTPException(409, "Recommendation not found or already decided")
    return {"id": rec_id, "status": d.status, "executed": False,
            "note": "Decision recorded. No budget change is executed by this system."}


# ---------------------------------------------------------------- reports
@app.post("/reports/weekly")
def weekly_report(week_end: date | None = None):
    try:
        r = run_and_log("api", week_end)
    except RuntimeError as exc:
        raise HTTPException(422, str(exc)) from exc
    return r


@app.get("/reports/download/{filename}")
def download_report(filename: str):
    reports_dir = get_settings().reports_dir.resolve()
    path = (reports_dir / filename).resolve()
    if path.parent != reports_dir or path.suffix not in {".xlsx", ".md"} or not path.exists():
        raise HTTPException(404, "Report not found")  # also blocks path traversal
    return FileResponse(path, filename=path.name)


# ---------------------------------------------------------------- observability
@app.get("/observability/llm-calls")
def llm_calls(limit: int = Query(100, ge=1, le=1000)):
    df = observability.llm_call_log(limit)
    return {"note": "tokens and latency are measured; cost is an estimate from list prices",
            "calls": analytics.df_records(df, 6) if not df.empty else []}

