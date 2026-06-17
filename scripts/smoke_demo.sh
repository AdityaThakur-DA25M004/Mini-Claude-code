#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# smoke_demo.sh — one-command demo sequence
#
# 1. Builds the Docker sandbox image
# 2. Runs a 5-problem HumanEval smoke eval
# 3. Runs a 10-problem multi-model comparison (if OPENAI_API_KEY is set)
# 4. Prints the leaderboard table
# 5. Launches the Streamlit UI
#
# Usage: bash scripts/smoke_demo.sh
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$SCRIPT_DIR")"

echo ""
echo "═══════════════════════════════════════════════════"
echo "  Mini Claude Code — smoke demo"
echo "═══════════════════════════════════════════════════"
echo ""

cd "$ROOT"

# ── 1. Build sandbox image ───────────────────────────────────────────────────
echo "[1/5] Building Docker sandbox image…"
if command -v docker &>/dev/null; then
    docker build -t code-sandbox:latest -f sandbox/Dockerfile sandbox/ --quiet && echo "  ✓ code-sandbox:latest built"
else
    echo "  ⚠ Docker not found — sandbox will use subprocess fallback"
fi

# ── 2. Smoke eval (5 problems) ───────────────────────────────────────────────
echo ""
echo "[2/5] Running HumanEval smoke (5 problems)…"
python -m evals.humaneval_runner --num_problems 5 --max_corrections 2
echo "  ✓ Results written to evals/results/latest.json"

# ── 3. Multi-model comparison (optional) ────────────────────────────────────
echo ""
echo "[3/5] Multi-model comparison (10 problems)…"
if [[ -n "${OPENAI_API_KEY:-}" ]]; then
    python -m evals.compare --num_problems 10 --models claude-3-5-sonnet-latest gpt-4o
else
    echo "  ⚠ OPENAI_API_KEY not set — skipping OpenAI comparison"
    python -m evals.compare --num_problems 10 --models claude-3-5-sonnet-latest
fi

# ── 4. Print metrics summary ─────────────────────────────────────────────────
echo ""
echo "[4/5] Metrics summary:"
python -c "
from evals.metrics import MetricsTracker
import json, pathlib
m = MetricsTracker('evals/results/latest.json').summarize()
print(f'  pass@1          : {m[\"pass_at_1\"]:.1%}')
print(f'  avg latency     : {m[\"avg_latency_s\"]:.1f}s')
print(f'  total cost      : \${m[\"total_cost_usd\"]:.4f}')
print(f'  model           : {m[\"model\"]}')
print(f'  prompt_version  : {m[\"prompt_version\"]}')
"

# ── 5. Launch Streamlit ───────────────────────────────────────────────────────
echo ""
echo "[5/5] Starting Streamlit UI at http://localhost:8501 …"
echo "  Press Ctrl+C to stop."
echo ""
streamlit run ui/app.py --server.address=0.0.0.0
