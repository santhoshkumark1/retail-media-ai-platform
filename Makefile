.PHONY: setup data seed api app scheduler mcp test lint eval report
PY=.venv/bin/python

setup:      ## create venv and install deps
	python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
data:       ## regenerate the synthetic dataset (seeded, deterministic)
	$(PY) -m data.generate_synthetic_data
seed:       ## create schema + load synthetic data
	$(PY) -m database.bootstrap
api:
	.venv/bin/uvicorn backend.main:app --reload --port 8000
app:
	.venv/bin/streamlit run app/Dashboard.py
scheduler:
	$(PY) -m workflows.scheduler
report:     ## manual run of the weekly report workflow
	$(PY) -m workflows.scheduler --run-now
mcp:        ## run the MCP server on stdio
	$(PY) -m mcp_server.server
test:
	$(PY) -m pytest -q
lint:
	.venv/bin/ruff check .
eval:
	$(PY) -m evaluations.run_evals --mode offline --runs 3
