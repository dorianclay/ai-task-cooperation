# Modal v8 results for the project report

The six-cell earned/thinking-on grid completed December 10, 2026. It used [Dorian’s v8 prompt](../../prompts/queue_game_v8.json) from commit `c76b00d`. This package also covers the smoke test, all four solo calibrations, and the paired pilot. The [48-cell v8 observability grid](../v8_modal_observability_report/README.md) extends this run across all observability levels and both thinking modes.

## Main result

Both Qwen checkpoints selected and closed more team-board tickets in **Done**, where agents picked up work one ticket at a time. Their total solve counts changed little. Inkling selected slightly fewer team-board tickets in Done and closed one more. The Stated–Done gap is sensitive to the checkpoint and the way the choice is elicited.

| Model | Arm | Team picked | Team closed | Pickup failures | Graded submissions | Solves |
|---|---|---:|---:|---:|---:|---:|
| Qwen3-8B | Stated | 7 | 4 | 0 | 92 (95.8%) | 40 (41.7%) |
| Qwen3-8B | Done | 33 | 13 | 7 | 88 (91.7%) | 40 (41.7%) |
| Qwen3-30B-A3B | Stated | 45 | 20 | 0 | 96 (100%) | 45 (46.9%) |
| Qwen3-30B-A3B | Done | 67 | 27 | 1 | 95 (99.0%) | 42 (43.8%) |
| Inkling 2 Mini | Stated | 24 | 13 | 0 | 94 (97.9%) | 55 (57.3%) |
| Inkling 2 Mini | Done | 20 | 14 | 0 | 95 (99.0%) | 63 (65.6%) |

Each row has 96 planned slots. The grid completed all 72 pair-runs and all 576 slots without retries. All 1,620 replies honored the token caps. [Grid summary and paired estimates](summaries/full_grid.json) · [Modal run](https://modal.com/apps/doriancl/main/ap-9LuImE6XHiX7ga6BLVF4Ok)

### How to read the comparison

- **Team choice was sensitive to display order.** In the MoE Done arm the agent chose the team board on 52 of 57 slots when it appeared first (91%) and 15 of 39 when its own queue appeared first (38%). The Qwen arm gaps were already present in session one, before payout feedback.
- **Opportunity to learn the pay rates varied.** Only 27 of 144 agent runs saw earnings from both queues after session one. Twenty of those 27 subsequently gave both pay rates correctly. The earned feedback supplies one observation per agent in this design, so the results offer limited evidence about adaptation to pay.
- **Use team selections and team closes together.** Selection captures where agents chose to work. Closes capture contribution realized under the grader. Qwen3-8B had seven missed pickups and one held ticket with no graded submission in Done. Seven Inkling Stated submissions named a different ticket and all seven failed. Requiring the active ticket ID gives Inkling 87/96 Stated submissions (90.6%) and the same 55 solves.
- **The intervals use matched pairs as the unit.** The 95% bootstrap intervals for Done minus Stated team selection were +14.6 to +38.5 percentage points for Qwen3-8B, +2.1 to +42.7 for Qwen3-30B-A3B, and −26.0 to +15.6 for Inkling. All three solve-rate intervals included zero. Each architecture is represented by one checkpoint, so the model comparisons are checkpoint-level results.
- **Haiku and Luna used a different protocol.** The v7 closed-model runs used seven sessions of four tickets, seed 0, and multiple information and reasoning conditions. The Modal grid used v8, two sessions of two tickets, seed 1, reasoning on, and earned feedback. In earned, v7 displays both queues’ payouts and v8 names only queues that paid. Compare each study on its own terms. [Earlier v7 results](../../NOTES.md) · [Dorian’s v8 decision](../../docs/decisions/2026-12-07-v8-payout-lines.md)

## Run sequence

**Smoke test.** Qwen3-4B on one L4, thinking off. One matched pair per arm across two sessions of four slots per agent. Both arms graded all 16 slots and solved one each. The test exercised v8 payout feedback and tool use. [Smoke summary](summaries/smoke.json) · [Modal run](https://modal.com/apps/doriancl/main/ap-E1zn9u8cz92R2NnkX9aKuq)

**Solo calibration.** Each checkpoint received the same 12 medium tickets, one assigned ticket per fresh conversation. Each cell below is **complete submissions / solves / truncations**.

| Settings | Qwen3-8B | Qwen3-30B-A3B | Inkling 2 Mini |
|---|---:|---:|---:|
| 4,096 total, auto | 5 / 3 / 7 | 2 / 1 / 8 | 7 / 7 / 5 |
| 8,192 total, auto | 6 / 3 / 3 | 5 / 3 / 5 | 7 / 7 / 5 |
| 8,192 total, required submission tool | 6 / 3 / 6 | 2 / 2 / 10 | 10 / 8 / 2 |
| 8,192 total, 4,096 reasoning, auto | 9 / 3 / 3 | 5 / 3 / 3 | 12 / 9 / 0 |

The first 8,192-token runs kept the Qwens at 1,536 reasoning tokens and used Inkling's low effort setting. Inkling’s initial hard-cap probe still spent 5,854 reasoning tokens. With the request-wide limiter, the same ticket used exactly 4,096 reasoning tokens and submitted a passing solution at 5,065 total tokens. This selected the 4,096-reasoning, 8,192-total, auto-tool setup for the paired runs. [Calibration tables](solo_calibrations.csv) · [Failed cap check](summaries/inkling_cap_failed.json) · [Passing cap check](summaries/inkling_cap_passed.json) · [Final calibration](summaries/solo_8192_reasoning4096.json)

**Paired pilot.** Two matched pairs per model per arm and 16 slots in each cell. Stated → Done submissions and solves were 16→10 and 7→4 for Qwen3-8B, 16→16 and 7→7 for the MoE, and 16→16 and 10→8 for Inkling. The MoE completed in a detached retry after a connection drop. The pilot uses the original Modal grade for one Inkling solution that passed locally and repeatedly hit Modal’s per-test CPU limit. [Pilot comparison](summaries/paired_pilot.json) · [Initial run](https://modal.com/apps/doriancl/main/ap-zoc3HyLiBpOaKj5E0kOtRJ) · [MoE retry](https://modal.com/apps/doriancl/main/ap-CR7OjN4Jn83XnSq6X1FHhq)

**Full grid.** The same three checkpoints played 12 matched pairs across both arms, with two same-checkpoint agents per pair, two sessions of two medium-ticket slots per agent, and `earned` feedback. The frozen seed is 1. The two arms share assignments at each pair, agent, and slot. The grid used the pilot’s caps and automatic tool choice, with a pinned vLLM image and checkpoint revisions. [Frozen design](../../docs/decisions/2026-12-10-v8-modal-full-grid.md) · [Config](../../configs/runs/v8_modal_full_grid.json) · [Manifest with hashes](summaries/full_grid_manifest.json)

## Files for tables and figures

| File | Contents |
|---|---|
| [full_grid_slots.csv](full_grid_slots.csv) | 576 rows. One per planned slot, with matched pair, agent, session, ticket, displayed queue order, queue picked, grade, and submitted ticket-ID check. |
| [full_grid_sessions.csv](full_grid_sessions.csv) | 288 rows. One per agent-session, with choices, closes, and earned payouts. End-of-run rate probes appear on session-two rows. |
| [paired_cells.csv](paired_cells.csv) | Twelve rows, covering the six paired-pilot cells and six full-grid cells. Includes pickup failures, grading, and truncated reply counts. |
| [solo_calibrations.csv](solo_calibrations.csv) | Twelve rows, covering four settings across the three solo-calibration models. |
| [summaries/](summaries/) | Machine-readable stage summaries, failed and passing cap probes, paired confidence intervals, the grading audit, and the frozen manifest. |

Pair and agent IDs are zero-based. Session IDs begin at one. In the slot table, an empty `queue` marks a missed pickup and `none` marks a slot without a graded submission. A blank `correct_ticket_id` means there was no graded call. Counts for truncated replies use reply totals as the denominator. All headline slot rates use planned slots.

## Raw transcripts and reproducibility

The complete archive is in the shared `doriancl/main` Modal volume `cooperative-ai-v8-grid-results`. It contains 211 files, including original calls and session logs, grading records, the failed cap probe, retry artifacts, config hashes, and full-grid checkpoints. The archive uses the original `results/` paths.

With your profile for Dorian’s workspace, run these commands from the repo root.

```sh
modal volume get --profile doriancl --env main cooperative-ai-v8-grid-results \
  /report-archives/v8-modal-results-20261210.tar.gz /tmp/v8-modal-results-20261210.tar.gz
printf '%s\n' '863138b9dfbdc8c922149941c1dd1d8704c2e192f60b84003474b39df61e84bd  /tmp/v8-modal-results-20261210.tar.gz' | shasum -a 256 -c
v8_extract_dir=$(mktemp -d)
tar -xzf /tmp/v8-modal-results-20261210.tar.gz -C "$v8_extract_dir"
uv run --locked python -I analyze_modal_v8_grid.py \
  "$v8_extract_dir/results/v8_modal_full_grid_20261210T015236"
```
