.PHONY: install test lint typecheck eval compare report demo sandbox up down

install:
	pip install -r requirements.txt

test:
	python -m pytest -q

lint:
	ruff check .

# Targets come from [tool.mypy] files in pyproject.toml (single source of truth,
# shared with CI and pre-commit).
typecheck:
	mypy

# ── Evals ─────────────────────────────────────────────────────────────────────

# Quick 5-problem smoke
eval:
	python -m evals.humaneval_runner --num_problems 5 --max_corrections 3

# Full 164-problem run
eval-full:
	python -m evals.humaneval_runner --num_problems 164 --max_corrections 3 --concurrency 8

# Multi-model comparison (default: 20 problems across configured models)
compare:
	python -m evals.compare --num_problems 20

# Print metrics summary from latest run
report:
	python -c "from evals.metrics import MetricsTracker; import json; print(json.dumps(MetricsTracker('evals/results/latest.json').summarize(), indent=2))"

# Generate eval report chart + markdown
eval-report:
	python -m evals.report evals/results/latest.json

# Review a GitHub PR:  make pr-review REPO=owner/repo PR=42
pr-review:
	python -m github_integration.pr_bot_cli $(REPO) $(PR) --suggest-patches

# ── App ───────────────────────────────────────────────────────────────────────

app:
	streamlit run ui/app.py

# Full demo sequence: build → eval → compare → UI
demo:
	bash scripts/smoke_demo.sh

# ── Docker ────────────────────────────────────────────────────────────────────

sandbox:
	docker build -t code-sandbox:latest -f sandbox/Dockerfile sandbox

up:
	docker compose up --build

down:
	docker compose down

# ── CI helpers ────────────────────────────────────────────────────────────────

ci: lint typecheck test
	@echo "All CI checks passed."
