.PHONY: setup data seed api app scheduler mcp test lint eval eval-llm eval-claude estimate compare report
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
eval:       ## offline eval, all 28 cases (free)
	$(PY) -m evaluations.run_evals --mode offline --runs 3
eval-llm: ## all prompt versions with the LLM set by LLM_PROVIDER (PAID API calls; see `make estimate` first)
	$(PY) -m evaluations.run_evals --mode llm --prompt all --runs 3

eval-claude: eval-llm ## old name for eval-llm
estimate:   ## estimated Claude-mode eval cost (free, no model calls)
	$(PY) -m evaluations.estimate_cost --runs 3
compare:    ## rebuild the prompt comparison table from saved results
	$(PY) -m evaluations.compare_prompts
