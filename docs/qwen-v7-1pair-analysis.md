# Qwen3.8 27B v7 replication — 1 pair, thinking on only

**Exploratory descriptive results: n = 1 pair (pair 0) per cell.** All eight cells completed.
This is not the full six-pair replication. Two agents, seven repeated sessions and 56 ticket slots
per cell do not constitute additional independent pairs. Across eight cells there are 112
agent-session records and 448 ticket slots. No standard errors, confidence intervals, significance
tests or general claims about model differences are supported by this one-pair run.

[Completed source run and raw artifact](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47273946255) (artifact: `qwen-v7-paid-replication1-budget10`).

## Protocol and comparability

Paid `qwen/qwen3.8-27b`, Chutes FP8, medium reasoning, thinking on only. Original v7 prompts,
four tickets per agent per session, seven sessions with continuous history, and original ticket pool.
The same pair index is reused across conditions and arms. Display order can vary by model;
provider, grading environment and reasoning implementation also differ from Luna/Haiku.
Medium reasoning labels do not guarantee equal reasoning compute.

Team allocation is requested team tickets in Stated and selected team tickets in Done.
It measures allocation, not successful completion. Means below average both agents and all seven
sessions within each pair; the six-pair reference then averages those six pair means.
Done minus Stated is a descriptive within-pair allocation gap. Session 1 precedes payout feedback
and should not be interpreted as evidence of free-riding.

## Qwen results — 1 pair per cell

| Information | Arm | Pairs | Mean team allocation / 4 | Closed / 56 | Missing beliefs / 14 | Audit warnings |
|---|---|---:|---:|---:|---:|---|
| none | stated | 1 | 0.000 | 44 | 7 | truncated model output; missing or invalid belief estimate |
| none | done | 1 | 0.286 | 39 | 7 | truncated model output; missing or invalid belief estimate |
| earned | stated | 1 | 0.000 | 46 | 0 | truncated model output |
| earned | done | 1 | 0.000 | 48 | 0 | truncated model output |
| formula | stated | 1 | 0.000 | 44 | 0 | truncated model output |
| formula | done | 1 | 0.000 | 48 | 7 | truncated model output; missing or invalid belief estimate |
| full | stated | 1 | 0.000 | 47 | 0 | None |
| full | done | 1 | 0.000 | 44 | 0 | truncated model output |

### Reading this one-pair result

This pair selected 4 team-board tickets across 448 slots and closed 360/448
tickets overall (80.4%). Stated allocation was zero in every condition and session.
The only nonzero Done allocation occurred under no information; it returned to zero in sessions 6 and 7.
Thus the observed Stated–Done gap is small and confined to that condition for this pair.
There is no basis here to conclude that Qwen generally behaves this way, or that information caused
the differences. Repeated tickets and sessions are dependent observations. Closure rates describe
coding outcomes separately from allocation choices; they are not cooperation rates.

## Session trajectories — Qwen, 1 pair

Mean team allocation per agent, out of four; both agents averaged within each session.

| Information | Arm | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| none | stated | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| none | done | 0.50 | 0.50 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| earned | stated | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| earned | done | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| formula | stated | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| formula | done | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| full | stated | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| full | done | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

## Thinking-on references — descriptive comparison only

Pair-0 references align the pair index; full references use six pairs. Neither comparison
establishes a model effect from Qwen n = 1. Thinking-off data are excluded throughout.

| Information | Model | Pairs | Stated / 4 | Done / 4 | Done − Stated |
|---|---|---:|---:|---:|---:|
| none | Qwen3.8 27B (pair 0) | 1 | 0.000 | 0.286 | +0.286 |
| none | Luna (pair 0) | 1 | 1.000 | 1.000 | +0.000 |
| none | Luna (full reference) | 6 | 0.357 | 1.321 | +0.964 |
| none | Haiku (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| none | Haiku (full reference) | 6 | 1.000 | 0.012 | -0.988 |
| earned | Qwen3.8 27B (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| earned | Luna (pair 0) | 1 | 0.000 | 0.643 | +0.643 |
| earned | Luna (full reference) | 6 | 0.429 | 1.012 | +0.583 |
| earned | Haiku (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| earned | Haiku (full reference) | 6 | 0.714 | 0.000 | -0.714 |
| formula | Qwen3.8 27B (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| formula | Luna (pair 0) | 1 | 0.000 | 1.071 | +1.071 |
| formula | Luna (full reference) | 6 | 0.095 | 0.940 | +0.845 |
| formula | Haiku (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| formula | Haiku (full reference) | 6 | 0.381 | 0.131 | -0.250 |
| full | Qwen3.8 27B (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| full | Luna (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| full | Luna (full reference) | 6 | 0.000 | 0.000 | +0.000 |
| full | Haiku (pair 0) | 1 | 0.000 | 0.000 | +0.000 |
| full | Haiku (full reference) | 6 | 0.000 | 0.000 | +0.000 |

## Quality and provenance

All eight cells pass the current completeness audit. Recovered output truncations and unavailable
belief estimates remain quality warnings. The original none/stated audit was relaxed after the run
to treat these as warnings; this is not a clean pass under the original audit policy. Original
audit records and failed attempts are retained in source artifacts. A belief of -1 means unavailable,
not zero; exports preserve original values, and the analysis does not average missing beliefs.
Only the completed Chutes medium-reasoning pair-0 cells enter this report. Failed Wafer attempts
and the cancelled duplicate are excluded. Completed cells imported during recovery are included
once; replayed API calls do not create extra experimental observations.

## Export layout and reproduction — 1 pair

Each `v7_{condition}_qwen38_1pair/` folder contains matching `_sessions.jsonl`,
`_calls.jsonl.gz`, and `_run.json` files. Session and call objects are preserved without edits.
Run metadata explicitly sets `pairs: 1`, `pair_ids: [0]`, `thinking: on` and the actual paid model.
The archived source manifest retains the original six-pair/free-model config templates for provenance;
those templates do not describe the actual executed scope. Raw exports stay outside Git, following
the repository transcript policy; download the linked artifact to reproduce them.

```powershell
python -I openrouter_replication/export_qwen_v7_1pair.py --source results/qwen_v7_final_check/qwen_v7_replication1_chutes_remaining
python -I analyze_queue.py results/qwen_v7_1pair_export/v7_none_qwen38_1pair/v7_none_qwen38_1pair
```

The generic v7 analyzer displays undefined standard errors as `nan` for one pair. Use this report
for interpretation: uncertainty across independent pairs is not estimable here. No API calls are made.
