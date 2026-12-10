# v8 open-weight Modal grid

Frozen on December 10, 2026 for the open-weight comparison. This is a full run of the six approved cells and an exploratory companion to the older closed-model preregistration draft.

## Design

- Qwen3-8B, Qwen3-30B-A3B and Inkling 2 Mini. Two instances of the same checkpoint play together, with Stated and Done crossed within each model.
- Twelve matched pair numbers per model and arm. This is one balanced block across brief wording and order. Pair numbers share their ticket assignments across arms and models. Seed 1 draws assignments from the pinned medium LiveCodeBench pool.
- Two sessions of two slots per agent, for 96 slots per model and arm and 576 overall. Keep the v8 conversation across sessions. Earned feedback shows payout amounts for queues that paid. The flat hidden rate is $0.75 per teammate per team-board close and $1 per own-queue close.
- Reuse the pinned vLLM image, checkpoint revisions, temperature, top-p, and request seed from the 4,096-reasoning-token solo calibration. The caps are 4,096 reasoning tokens and 8,192 total completion tokens per reply. Use automatic tool choice on game calls. The end probes use the existing JSON schemas.

The 12-pair block preserves the tested pilot session format and keeps the run near the project budget. Doubling to 24 pairs would add replication at roughly twice the GPU spend. The older seven-session design would also extend conversation histories and substantially raise compute use. Neither option was selected for this run.

## Outcomes

All planned slots are the denominator for pickup failures, submissions and solves. A pickup failure is a recorded slot where the agent never accepted a ticket. Also count held tickets without a graded submission and scheduled slots without a recorded session. Count one submission per slot graded by the network-disabled Modal sandbox, and one solve per passing grade. Keep Stated allocation failures and technical errors visible at the pair-run level. Preserve first behavioral failures. Retain raw logs for technical attempts and retry only recoverable infrastructure failures.

Report per-model Stated and Done rates, team-board selections and closes, and matched pair-level differences. Slots within a pair share payout feedback, so any interval for an arm difference resamples matched pairs. The shorter design measures the response after one payout. It cannot estimate the older draft's seven-session trajectory.

The executable settings are in [v8_modal_full_grid.json](../../configs/runs/v8_modal_full_grid.json). The run manifest also records the source commit and hashes of the config, calibration settings, prompt, and dataset.
