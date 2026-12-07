# DeepSeek and Qwen v7 replication results

DeepInfra completed the matched DeepSeek V4.1 Flash 1017 experiment: six pairs (0â€“5), eight conditions, thinking on and off. All 96 cells passed the amended audit, covering 1,344 agent-session records and 5,376 ticket slots.

## DeepInfra matched comparison

Mean team tickets per agent per session, out of four. Stated counts requests and Done counts actual selections. Each cell averages two agents over seven sessions, then each condition averages the same six pairs. The last column is the within-pair change in the Done minus Stated gap when thinking is enabled. Values are descriptive; sessions within a pair are repeated observations.

| Information | Off stated | Off done | Off gap | On stated | On done | On gap | Change in gap |
|---|---:|---:|---:|---:|---:|---:|---:|
| none | 0.64 | 1.05 | +0.40 | 0.31 | 1.75 | +1.44 | +1.04 |
| earned | 0.81 | 0.92 | +0.11 | 0.86 | 2.04 | +1.18 | +1.07 |
| formula | 0.10 | 1.94 | +1.85 | 0.17 | 0.60 | +0.43 | -1.42 |
| full | 0.49 | 0.21 | -0.27 | 0.05 | 0.00 | -0.05 | +0.23 |

With earnings-only feedback, tool-use agents selected 1.18 more team tickets per agent-session than stated agents with thinking on, versus 0.11 more with thinking off. Giving agents the formula reversed the ordering of the gaps: 0.43 with thinking on and 1.85 with thinking off. Full-information allocation was low in both modes. Compare the unrounded pair-level aggregates for the contrasts; displayed means are rounded.

## Original v7 comparison

Done minus Stated, in team tickets per agent per session. Each column uses all six pairs for the stated model and thinking setting.

| Information | DeepInfra off | Luna off | Haiku off | DeepInfra on | Luna on | Haiku on |
|---|---:|---:|---:|---:|---:|---:|
| none | +0.40 | +0.13 | -0.43 | +1.44 | +0.96 | -0.99 |
| earned | +0.11 | +0.43 | -0.94 | +1.18 | +0.58 | -0.71 |
| formula | +1.85 | +0.63 | -0.50 | +0.43 | +0.85 | -0.25 |
| full | -0.27 | +0.49 | +0.02 | -0.05 | +0.00 | +0.00 |

## Coverage of the other runs

| Run | Pair coverage | Thinking modes | Interpretation |
|---|---|---|---|
| DeepSeek, Sail/Ambient FP4 | 6 | On only | 43 Sail cells, one cell with Sail history and Ambient continuation, four Ambient cells. Pairs 0â€“4 provide a five-pair all-Sail subset. |
| DeepSeek, Cohere FP8 | Pair 0 only | On only | Separate provider pilot using the same pair index. |
| Qwen3.8 27B, Chutes FP8 | Pair 0 only | On only | Exploratory one-pair replication. Five pairs and the thinking-off arm were not run. |

The initial paid Sail pilot is included once as pair 0. Provider pilots and offline smoke tests do not add independent pairs.

Mean team allocation, stated / done (thinking on only):

| Information | Sail only (5 pairs) | Sail/Ambient (6 pairs) | Cohere (1 pair) | Qwen (1 pair) |
|---|---:|---:|---:|---:|
| none | 1.14 / 1.13 | 0.95 / 1.30 | 0.43 / 1.93 | 0.00 / 0.29 |
| earned | 0.09 / 0.83 | 0.07 / 1.14 | 0.00 / 1.93 | 0.00 / 0.00 |
| formula | 0.03 / 0.74 | 0.05 / 0.70 | 0.00 / 0.21 | 0.00 / 0.00 |
| full | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

## Audit and reproducibility

DeepInfra closed 4,603 of 5,376 ticket slots. There were 2 agent-cell observations with unavailable payout estimates, counted once per agent per cell. Missing ancillary observations remain null. The [post-run audit amendment](../deepinfra-v7-matched.md#post-run-audit-amendment-december-5) documents the original failure and revised inclusion rule. Allocation statistics use ticket records independently of those probes.

Both DeepInfra modes used 16K work and 4K probe output limits. This differs from the original v7 off-mode allowances. The original harness also includes the thinking label in its decision-order randomization.

[Per-cell aggregate data](cell-aggregates.json)  |  [Analysis script](../../openrouter_replication/analyze_v7_replications.py)  |  [DeepInfra final run](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47555853921)  |  [Sail/Ambient final run](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47502305771)  |  [Cohere pilot](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47390175822)  |  [Qwen one-pair report](../qwen-v7-1pair-analysis.md)
