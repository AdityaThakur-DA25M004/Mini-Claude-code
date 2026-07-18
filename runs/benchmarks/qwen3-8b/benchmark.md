# Benchmark Report

**Benchmark ID:** `bench_a33f5e98dd44`  
**Suite:** `core`  
**Modes:** baseline, reasoning_loop, repository_advisor, review_agent, full_pipeline  
**Tasks:** 2  
**Baseline:** `baseline`

## Mode comparison (means across tasks)

| Metric | baseline | reasoning_loop | repository_advisor | review_agent | full_pipeline |
|---|---|---|---|---|---|
| task_success | 100% | 100% | 100% | 100% | 100% |
| correctness | n/a | 1.00 | n/a | 1.00 | 1.00 |
| task_completion | n/a | 0.00 | 0.00 | n/a | 0.00 |
| latency_ms | 200387ms | 232097ms (+31710ms ⚠️) | 238646ms (+38259ms ⚠️) | 196599ms (-3787ms ✅) | 272656ms (+72269ms ⚠️) |
| total_tokens | 9390.5 | 8128.0 (-1262.5 ✅) | 10306.0 (+915.5 ⚠️) | 9394.5 (+4.0 ⚠️) | 10401.5 (+1011.0 ⚠️) |
| tool_calls | 2.5 | 1.5 (-1.0 ✅) | 2.5 | 2.5 | 2.0 (-0.5 ✅) |
| duplicate_tool_calls | 1.0 | 0.0 (-1.0 ✅) | 1.0 | 1.0 | 0.5 (-0.5 ✅) |
| confidence_calibration | n/a | 0.27 | n/a | n/a | 0.19 |
| evidence_quality | 0.00 | 1.00 (+1.00 ✅) | 1.00 (+1.00 ✅) | 0.00 | 1.00 (+1.00 ✅) |
| repository_coverage | 0.00 | 0.00 | 0.54 (+0.54 ✅) | 0.00 | 0.46 (+0.46 ✅) |
| review_findings | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| verification_failures | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

## Success rate

| Mode | Success rate | Runs |
|---|---|---|
| baseline | 100% | 2 |
| reasoning_loop | 100% | 2 |
| repository_advisor | 100% | 2 |
| review_agent | 100% | 2 |
| full_pipeline | 100% | 2 |

## Deltas vs baseline

**reasoning_loop** — improved: prompt_tokens (-1692), total_tokens (-1262.5), estimated_cost (-0.0328), tool_calls (-1), duplicate_tool_calls (-1), retrieval_count (-0.5); regressed: iterations (+1.5), latency_ms (+31709.9), completion_tokens (+429.5), explored_files (-1)

**repository_advisor** — improved: retrieval_count (-0.5), repository_coverage (+0.5416), final_confidence (+0.39), evidence_quality (+1), explored_symbols (+2.5); regressed: iterations (+2.5), latency_ms (+38258.8), prompt_tokens (+798), completion_tokens (+117.5), total_tokens (+915.5), estimated_cost (+0.0111)

**review_agent** — improved: latency_ms (-3787.4), completion_tokens (-88), estimated_cost (-0.0062), retrieval_count (-0.5); regressed: prompt_tokens (+92), total_tokens (+4)

**full_pipeline** — improved: estimated_cost (-0.0051), tool_calls (-0.5), duplicate_tool_calls (-0.5), retrieval_count (-0.5), repository_coverage (+0.4583), final_confidence (+0.18); regressed: iterations (+2), latency_ms (+72268.9), prompt_tokens (+853), completion_tokens (+158), total_tokens (+1011), explored_files (-0.5)
