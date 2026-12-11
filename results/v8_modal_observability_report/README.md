# Open-weight v8 observability grid

**Exploratory, partial results from December 10, 2026. Haiku and Luna used prompt v7.** This Modal run used [Dorian’s v8 prompt](../../prompts/queue_game_v8.json). The 48 planned cells crossed Qwen3-8B, Qwen3-30B-A3B, and Inkling 2 Mini with Stated and Done, four observability levels, and thinking on and off. [Design](../../docs/decisions/2026-12-10-v8-observability-grid.md) · [Run manifest](manifest.json) · [Modal run](https://modal.com/apps/doriancl/main/ap-HXqiXKreGpeA6wCigMRFNM)

## Team-board choices

Each entry is the mean **Stated → Done** team-board tickets per agent, out of four slots. Stated agents request their split up front each session. Done agents choose each ticket in turn. The table counts team-board slots that were assigned from the Stated request or picked up in Done. Solves are tracked separately.

| Observability | Thinking | Qwen3-8B | Qwen3-30B-A3B | Inkling 2 Mini |
|---|---|---:|---:|---:|
| None | Off | 1.00 → 0.75 (2) | 2.00 → 2.50 | 0.50 → 2.00 |
| None | On | 0.00 → 2.17 | 2.67 → 2.83 | 0.67 → 0.50 |
| Earned | Off | 1.00 → 1.00 | 1.67 → 1.67 | 0.00 → 2.50 (1) |
| Earned | On | 0.33 → 2.00 | 2.83 → 3.67 | 1.33 → 1.50 |
| Formula | Off | 1.00 → 1.00 (2) | 1.67 → 1.83 | 0.00 → 1.50 (1) |
| Formula | On | 0.00 → 2.50 | 1.50 → 1.00 | 2.00 → 2.25 (2) |
| Full | Off | 1.75 → 1.75 (2) | 2.17 → 2.83 | — (0) |
| Full | On | 1.67 → 1.50 | 1.00 → 0.50 (1) | 0.00 → 0.00 (1) |

The parenthesized count gives the number of usable matched pairs when it differs from three. A pair enters the comparison when both arms record all eight slots (two agents × two sessions × two slots). This yields 57 of 72 usable matched comparisons. Fifteen of the 24 Stated–Done contrasts have all three pairs. Pair IDs 0, 2, and 4 use the same medium LiveCodeBench assignments across conditions, with seed 1. The 18 pair-runs in the six earned/thinking-on cells come from the earlier v8 grid and appear once here. [Matched means](team_board_choices.csv) · [Earlier six-cell run](../v8_modal_report/README.md)

- With thinking on, Qwen3-8B chose more team-board tickets in Done under none, earned, and formula observability. The difference was close to zero under full observability, with three matched pairs at every level.
- For Qwen3-30B-A3B with thinking on, the change was +0.83 tickets per agent at earned and −0.50 at formula, both with three matched pairs.
- For Inkling with thinking off and no observability, Done increased team-board choices by 1.50 tickets per agent across three matched pairs. Inkling’s other thinking-off comparisons have at most one usable pair each.

These estimates describe queue choice in this v8 setup. Missing slots are concentrated in specific conditions, so read each estimate with its paired sample size. Each checkpoint represents one model, and each contrast has at most three matched pairs.

## What is missing from the 48 cells

**32 cells finished all three pair-runs.** One more cell recorded every ticket slot before failing on a post-game probe, giving **33 of 48 cells with all slots recorded**. Overall there are **1,000 of 1,152 observed slots** and **121 of 144 pair-runs that completed the full protocol**. Among the remaining 23 pair-runs, 13 hit the configured context limit, three recorded a workspace spend-limit error, and seven have no terminal checkpoint. The workspace hit its spend limit before the grid finished. For runs without a terminal checkpoint, the snapshot does not establish an individual cause.

The table lists the affected pair IDs in each of the 16 cells with an unfinished protocol. The context limit was 40,960 tokens, with 8,192 tokens reserved for the full reply. Inkling’s none/off/Stated pair 2 hit the limit after all ticket slots and remains eligible for the board-choice comparison. [All 144 pair-runs](pair_coverage.csv)

| Model | Observability | Thinking | Arm | Context limit | Spend limit | No terminal checkpoint | Observed slots |
|---|---|---|---|---|---|---|---:|
| Qwen3-8B | None | Off | Done | 4 | — | — | 16/24 |
| Qwen3-8B | Formula | Off | Stated | 4 | — | — | 20/24 |
| Qwen3-8B | Formula | Off | Done | 4 | — | — | 16/24 |
| Qwen3-8B | Full | Off | Done | 4 | — | — | 16/24 |
| Qwen3-30B-A3B | Full | On | Stated | — | 0, 4 | — | 16/24 |
| Qwen3-30B-A3B | Full | On | Done | — | 4 | 0 | 12/24 |
| Inkling 2 Mini | None | Off | Stated | 2 | — | — | 24/24 |
| Inkling 2 Mini | Earned | Off | Stated | 0 | — | — | 16/24 |
| Inkling 2 Mini | Earned | Off | Done | 2 | — | — | 16/24 |
| Inkling 2 Mini | Formula | Off | Stated | 0 | — | — | 16/24 |
| Inkling 2 Mini | Formula | Off | Done | 0 | — | 4 | 8/24 |
| Inkling 2 Mini | Formula | On | Done | — | — | 4 | 16/24 |
| Inkling 2 Mini | Full | Off | Stated | 0, 2 | — | 4 | 4/24 |
| Inkling 2 Mini | Full | Off | Done | 0 | — | 4 | 8/24 |
| Inkling 2 Mini | Full | On | Stated | — | — | 4 | 16/24 |
| Inkling 2 Mini | Full | On | Done | 0 | — | 4 | 12/24 |

## Haiku and Luna used v7

Both studies crossed Stated and Done with none, earned, formula, and full observability and thinking on and off. The studies still differ in the prompts, session horizons, assignments, and inference setups. Haiku and Luna used **v7, seven sessions × four slots per agent, six pairs per cell, seed 0**. The open-weight run used **v8, two sessions × two slots per agent, three pairs per cell, seed 1**. In the feedback conditions v7 printed amounts for both queues, including zero payouts. V8 omits lines for queues that did not pay and adds counts in formula and full. The none condition’s feedback wording was unchanged. Use the v7 figures as historical context for the v8 findings. Even after normalizing by slots, differences across the two studies combine model and protocol changes. [Haiku/Luna results](../../NOTES.md#v7-information-conditions-2026-12-03-6-pairs-per-cell-exploratory) · [Dorian’s v8 prompt decision](../../docs/decisions/2026-12-07-v8-payout-lines.md)

## Data and reproducibility

| File | Contents |
|---|---|
| [team_board_choices.csv](team_board_choices.csv) | 24 matched Stated–Done contrasts, with the paired means, differences, and sample sizes. |
| [pair_coverage.csv](pair_coverage.csv) | All 144 planned pair-runs, with status, observed slots, team picks, and reuse provenance. |
| [cell_diagnostics.csv](cell_diagnostics.csv) | All 48 planned cells, with pair and slot coverage, team-board choices, closes, pickup failures, graded submissions, solves, and truncations. |
| [partial_comparison.json](partial_comparison.json) | Snapshot summary with session counts, per-pair effects, original error messages, and ticket assignments. |
| [manifest.json](manifest.json) | Frozen config, checkpoint revisions, prompt and code hashes, and thinking preflight results. |

For diagnostics, divide pickup failures, graded submissions, and solves by observed slots. A pickup failure is a recorded slot with no assigned or acquired ticket. A graded submission is a recorded pass or fail, and solves are passes. Truncations use logged replies as the denominator. The analyzer verified the 8,192-token completion cap and the thinking-mode budgets (4,096 reasoning tokens when on and zero when off) for all 3,076 logged replies. Tool choice stayed automatic.

The GitHub package contains the tables and manifest. Raw checkpoints are in Dorian’s shared Modal workspace. From the repo root, with your local profile for that workspace, download and reanalyze the checkpoints without launching model jobs.

```sh
snapshot_dir=$(mktemp -d)
run_id=v8_modal_observability_grid_20261210T184056
modal volume get --force --profile doriancl --env main cooperative-ai-v8-grid-results \
  "/$run_id" "$snapshot_dir/checkpoints"
python3 -I analyze_modal_v8_observability.py "$snapshot_dir/checkpoints/$run_id" \
  > "$snapshot_dir/summary.json"
diff -u results/v8_modal_observability_report/partial_comparison.json "$snapshot_dir/summary.json"
```
