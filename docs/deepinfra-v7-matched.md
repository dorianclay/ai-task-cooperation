# DeepInfra v7 matched thinking-on/off experiment

Status: implemented and offline validated. On December 5 the user explicitly
authorized launching the full study directly, skipping paid validation, with a
**$15 total cumulative cap** across all six pairs and both thinking settings.
Offline harness tests remain in the workflow and make no API calls.

## Validation scope

One pair (pair 0), four information conditions, both Stated/Done arms, both thinking
modes, **two sessions** each: 16 cells, 64 agent-session rows, 256 ticket slots.
This is one twenty-first of the full study's slot count. Two sessions exercise the
initial decision and a subsequent decision after condition-specific feedback, while
testing all eight condition/arm combinations in both modes. It is not evidence of
seven-session context capacity or long-run behavior. Estimated calls depend on tool
use; the slot ratio is not a spending estimate. Proposed validation ceiling: **$1**.

Validation uses the first two sessions of the original pair-0 ticket sequence, drawn
from the same 28-ticket-per-agent assignment. It is explicitly labeled validation.
It cannot be imported into the seven-session study. No historical Sail, Ambient,
Cohere or Qwen records are reused as model responses.

## Full study

Six pairs (0–5), four information conditions, two arms, two thinking settings, seven
sessions, four tickets per agent: **96 cells, 1,344 agent-session rows, 5,376 slots**.
The workflow runs six dependent jobs, one matched on/off pair per job. Each has six
hours available and imports the previous completed pair's records, ledger and caches.
The full-study budget is explicitly supplied as $15; a $20 hard code ceiling is only
a guardrail, **not spend authorization or an estimate**. Cumulative cost includes
failed-request reservations and retries, and cannot reset at each pair/job.

Provider: OpenRouter `deepinfra/fp8` standard; no Flex, priority or fallback. Same
DeepSeek V4.1 Flash 1017 snapshot in both modes. Public endpoint lists FP8 and
1,048,576 context. Prices checked December 5: $0.098/M input, $0.294/M output,
$0.00294/M cached input. The advertised 51% discount is already in these prices;
do not discount twice. Runtime price caps reject increases.

Thinking on requests enabled reasoning with medium effort. Off requests disabled
reasoning with none effort. Neither uses an exclude/hide-reasoning flag to simulate
off. Raw requests/responses are retained. Positive reasoning text or token counts
in off mode block the audit. Missing reasoning-token metadata is a quality warning,
not proof of zero hidden computation. On mode must show reasoning evidence, with
per-call missing evidence counts retained.

Both modes use 16K work and 4K probe output limits. This holds the allowance constant
for this comparison; it differs from the original Luna/Haiku harness's lower off-mode
limits (6K/300). Thus this is a documented controlled variant, not identical to every
original v7 runtime setting. Prompts, reward rules, tickets, wording assignment and
continuous seven-session history otherwise follow v7. Existing v7 decision-order
randomness includes the thinking label, so display orders need not match across modes.

## Execution and checks

Runner: `openrouter_replication/run_deepinfra_v7.py`. Transport: `openrouter_replication/openrouter_deepinfra_v7.py`, an isolated
copy of the reviewed budget/retry transport, so prior provider experiments do not
change. Model registry: `configs/models_deepinfra_v7.json`.

```powershell
python -I openrouter_replication/run_deepinfra_v7.py --phase validation --offline --out results/deepinfra_v7_validation_offline
```

Workflow: `.github/workflows/deepinfra-v7-matched.yml`. It defaults to offline
validation. Paid execution requires `paid: true` and an explicit total budget.
Registration pushes skip paid jobs. Full study starts fresh after the user reviews
live validation, or explicitly waives it (as authorized December 5); no automatic
promotion from validation to replication.

Audit checks complete sessions/slots, final probes, uninterrupted conversations,
thinking-mode labels, reasoning evidence and provider identity. Endpoint preflight,
original Luna ticket sequence checks and Docker isolation checks precede paid calls.
Failed cells stop the job and retain records; they require explicit recovery rather
than silently skipping or replacing them. Subsequent jobs require a fully passed
preceding-pair audit and identical protocol/source identity. Completed cells are
not charged or counted twice.

Raw exports are ignored under `results/deepinfra_v7*/`; workflow artifacts retain
the phase, pair coverage, audit and provenance. Existing datasets stay separate.

Sources: [DeepInfra model controls and pricing](https://deepinfra.com/blog/deepseek-v4-1-flash-model-overview-integration),
[OpenRouter endpoint metadata](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash-1017/endpoints).

## Post-run audit amendment, December 5

In the [original run](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47534598999), pair 0, earnings only, tool-use, thinking on, agent 1 used its entire 4,000-token payout probe allowance on reasoning. Both payout estimates were null. The cell had all 14 agent-session rows and 56 ticket outcomes. The original audit stopped on the missing end probe.

After observing this case, we changed the DeepInfra audit for both modes. By subsequent user instruction, the same missing-data rule applies to all ancillary belief, payout and explanation responses in both modes. Unavailable answers are retained as JSON null and flagged by field and agent. Core session completeness, ticket outcomes, reasoning-mode integrity, and spending limits remain blocking. For payout analyses, count the missing response once per agent per cell (it is repeated across session rows), exclude missing values from means, and report the available denominator. Ticket outcomes remain eligible. The recovery retains the original failed audit beside its revised audit and imports the original ledger, calls, grades and completed cells. The $15 cumulative budget and generation settings continue across the restart.
