---
name: testing
description: Write and run tests for this project (pytest on SQLite and PostgreSQL, MCP integration tests, agent tests with a fake Claude client, offline evals). Use when adding features, fixing bugs, or when asked to test or verify something.
---

# Testing

## Run
- Everything (SQLite, hermetic): `make test`
- Against PostgreSQL with the read-only role:
  `TEST_DATABASE_URL=postgresql+psycopg2://retail_app:...@localhost:5432/retail_media_test`
  `TEST_READONLY_DATABASE_URL=postgresql+psycopg2://retail_readonly:...@localhost:5432/retail_media_test make test`
- One file: `.venv/bin/python -m pytest tests/test_mcp_server.py -q`
- Behavioural regression: `make eval` (offline, deterministic, free)

## Where tests go
| Change | Test file |
|---|---|
| metric formula | `tests/test_metrics.py` (hand-computed expected values) |
| validation / ingestion / simulated API | `tests/test_validation_ingestion.py` |
| analytics, reports, read-only DB | `tests/test_analytics_reporting.py` (compare with `evaluations/reference.py`) |
| REST endpoints | `tests/test_api.py` (FastAPI `TestClient`) |
| MCP tools | `tests/test_mcp_server.py` (real stdio server + client) |
| agent, grounding, schema, injection | `tests/test_agent.py` |

## Rules
- Never call the real Claude API in tests. Use the `FakeMessages` pattern in `tests/test_agent.py`.
- Expected numbers come from hand calculation or `evaluations/reference.py`, never from the code under test.
- Add a negative control when testing a checker (prove it fails on bad input).
- A failing test is information: fix the cause, do not loosen the assertion without explaining why.
