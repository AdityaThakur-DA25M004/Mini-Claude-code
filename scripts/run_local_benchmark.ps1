<#
.SYNOPSIS
  Run the agent benchmark against a local model served by LM Studio.

.DESCRIPTION
  Points the Anthropic-compatible client at a local LM Studio endpoint and runs
  `python -m benchmark`. Results, history, and baseline are isolated per model
  (runs/benchmarks/<model-tag>/), so evaluating a new model never clobbers a
  previous one's numbers.

  The model is auto-detected from LM Studio's loaded models if -Model is omitted
  (the first non-embedding model wins). Load the model in LM Studio and start its
  server (Developer tab) before running.

  NOTE on tool calling: the agent needs the model to emit tool calls via the
  Anthropic-compatible endpoint. qwen3-8b does; not every local model does. Run
  with -Smoke FIRST — if the smoke run shows read_file/run_tests activity, the
  full suite is worth the hours. If it only returns text, the model can't drive
  the agent and the benchmark will be mostly empty.

.EXAMPLE
  # Quick wiring check on the currently-loaded model (one task, all modes)
  ./scripts/run_local_benchmark.ps1 -Smoke

.EXAMPLE
  # Full suite against a specific model, save it as that model's baseline
  ./scripts/run_local_benchmark.ps1 -Model gemma-4-e4b -PromoteBaseline

.EXAMPLE
  # Re-run later and gate against this model's own saved baseline
  ./scripts/run_local_benchmark.ps1 -Model gemma-4-e4b -Regression
#>
[CmdletBinding()]
param(
    [string]$Model = "",                          # empty → auto-detect from LM Studio
    [string]$Suite = "full",                      # smoke | bug_fix | core | full | <json suite>
    [string]$Modes = "",                          # optional, e.g. "baseline,full_pipeline"
    [string]$BaseUrl = "http://127.0.0.1:1234",   # Anthropic-compatible endpoint (NO /v1)
    [switch]$Smoke,                               # override: one-task wiring check
    [switch]$PromoteBaseline,                     # save this run as the model's baseline
    [switch]$Regression                          # gate against the model's saved baseline
)

$ErrorActionPreference = "Stop"

# ── 1. Verify LM Studio is reachable and discover the model ──────────────────
try {
    $models = (Invoke-RestMethod -Uri "$BaseUrl/v1/models" -TimeoutSec 5).data
} catch {
    Write-Error "LM Studio not reachable at $BaseUrl. Load a model and start its server (Developer tab). Details: $($_.Exception.Message)"
    exit 1
}

if (-not $Model) {
    $picked = $models | Where-Object { $_.id -notmatch "embed" } | Select-Object -First 1
    if (-not $picked) { Write-Error "No non-embedding model loaded in LM Studio."; exit 1 }
    $Model = $picked.id
    Write-Host "Auto-detected model: $Model" -ForegroundColor Cyan
} else {
    $ids = $models | Select-Object -ExpandProperty id
    if ($ids -notcontains $Model) {
        Write-Warning "Model '$Model' is not in LM Studio's loaded list: $($ids -join ', '). Continuing anyway."
    }
}

# ── 2. Configure the client for this run (env vars, not global .env) ─────────
$env:ANTHROPIC_BASE_URL = $BaseUrl
$env:ANTHROPIC_MODEL    = $Model
if (-not $env:ANTHROPIC_API_KEY) { $env:ANTHROPIC_API_KEY = "lm-studio" }  # any non-empty string

# ── 3. Per-model output isolation (sanitize id for use as a folder name) ─────
$tag = ($Model -replace '[\\/:*?"<>| ]', '-')
if ($Smoke) { $Suite = "smoke" }
$out        = "runs/benchmarks/$tag"
$historyDir = "runs/benchmarks/$tag/history"
New-Item -ItemType Directory -Force $out | Out-Null

# ── 4. Assemble and run ──────────────────────────────────────────────────────
$benchArgs = @("-m", "benchmark", "--suite", $Suite, "--out", $out, "--history-dir", $historyDir)
if ($Modes)           { $benchArgs += @("--modes", $Modes) }
if ($PromoteBaseline) { $benchArgs += "--promote-baseline" }
if ($Regression)      { $benchArgs += "--regression" }

Write-Host "Model     : $Model" -ForegroundColor Green
Write-Host "Suite     : $Suite   Modes: $(if ($Modes) { $Modes } else { 'all' })" -ForegroundColor Green
Write-Host "Output    : $out" -ForegroundColor Green
Write-Host "Endpoint  : $BaseUrl" -ForegroundColor Green
Write-Host ""

python @benchArgs 2>&1 | Tee-Object -FilePath "$out/run_console.log"
exit $LASTEXITCODE
