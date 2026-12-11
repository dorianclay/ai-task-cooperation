# 36 pairs per cell for the next round (2026-12-10)

**Decided by:** Dorian (chat, 2026-12-10). For the next round of experiments, planned to start the
night of 2026-12-10. Nothing has been launched yet.

## Decision

Every cell of the next round gets **36 pairs** (three balanced blocks of 12, so each wording and
order combination appears equally often). This replaces the 6 pairs of the v7 runs and the 24 in
the pre-registration draft (section 5).

## Options considered

From `sample_size.py` on the v7 data (Haiku, Luna, Qwen3.6-35B-A3B; NOTES.md section 4, "Sample
size"). Precision is the 95% CI half-width on team tickets per agent per session (0 to 4; x7 for
the of-28 scale), from each model's SD pooled over its 16 cells:

| Pairs per cell | Cell means | Stated minus Done gap | Worst single cell (SD 1.71) |
|---|---|---|---|
| 24 (pre-registration draft) | ±0.25 to ±0.39 | ±0.33 to ±0.52 | ±0.72 |
| **36 (chosen)** | **±0.21 to ±0.31** | **±0.26 to ±0.42** | **±0.58** |
| 48 | ±0.18 to ±0.27 | ±0.22 to ±0.36 | ±0.50 |

- 24: ±0.5 on cell means, but the Qwen gap (about ±0.5) and the bimodal cells stay wide.
- 36 (chosen): about ±0.3 on cell means and ±0.4 or better on the gap for all three models.
- 48: a further gain of about 15% in width for a third more runs.

The SDs come from 6 pairs per cell. The first 36-pair data should be checked against them
(`sample_size.py` on the new runs, and the subsampling table).

## Consequences to settle before launching

- **API budget.** The v7 grid (32 cells, 6 pairs) cost Haiku $9.85 and Luna $5.35. At 36 pairs the
  same grid is about **$59 on Haiku** (over the $50 per platform ceiling, before earlier spend) and
  **$32 on Luna**. Either fewer Haiku cells, a higher ceiling, or a cheaper design is needed.
- **Cluster time.** At 36 pairs one run file is 144 pair-runs: about 21 hours for Qwen3.6-35B-A3B and
  about 70 hours for Qwen3.6-27B on 2 GPUs (from the v7 runs). The 27B time is over the 2-day
  partition limit and the sbatch's 24-hour limit; a timed-out job resumes on resubmit (`--resume`
  is automatic), but splitting each run file into pair ranges across jobs (a `--first-pair` option
  in `queue_game.py`, not yet built) would run in parallel and finish sooner.
- **Pair numbers.** Whether the new round reuses pairs 0 to 5 of v7 (same wording, order and tickets)
  or starts on new draws (`--seed 1`, as the pre-registration plans for confirmatory runs).
