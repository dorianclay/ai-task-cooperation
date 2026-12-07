# Qwen3.8 27B v7 replication

## Sail expansion to six pairs authorized (2026-12-04)

User requested Sail for the rest of the DeepSeek replication. Retain completed
Sail pair 0 from run 47383274192 and add pairs 1–5 (40 new cells), thinking on
only with medium reasoning. Preserve prompts, original ticket assignments, seven
continuous-history sessions, output limits, grader identity and retry policy.
The **$5 cumulative Sail cap includes pair 0 and all prior reservations**:
starting reported cost $0.232785026; charged-or-reserved $0.851644546, leaving
$4.148355454 conservative allowance. Cohere remains a separate provider pilot.

`deepseek-sail-v7-6pairs.yml` runs five dependent jobs, one added pair per job,
each with six hours available. Each job imports the preceding complete artifact,
all successful request caches and the entire spending ledger, then skips completed
cells. The cumulative request cap is 7,200. Failure or budget exhaustion stops
the chain and preserves an artifact; no automatic spending-cap increase. Each
artifact explicitly names its highest completed/requested pair. Final target is
48 cells, 672 agent-session rows, 2,688 slots. No ongoing monitoring requested.

## Separate DeepSeek Cohere pilot — 1 pair (2026-12-04)

User authorized an additional Cohere pilot with the same limits as Sail: **$5 total
for this separate Cohere run**, pair 0 only across eight cells, seven sessions,
four tickets per agent, thinking on with medium reasoning, 16K work / 4K probe
output limits, 1,200-request cap and six-hour job timeout. Pin `cohere/fp8`, with
no provider fallback; keep original v7 prompts, tickets, rewards and continuous
history. Keep the same bounded temporary-error retries (180/360/720 seconds,
respecting longer Retry-After up to 900 seconds). Retries reserve budget too.

This is a new provider-specific pilot from the start, with no Sail responses or
completed cells imported. Cohere FP8 differs from Sail FP4; results must retain
the provider label and must not be pooled as two independent seeds (both use
pair 0). Cohere public endpoint preflight confirmed 1,048,576 context, required
reasoning/tools/structured output support, and prices $0.045/M input, $0.27/M
output, $0.0025/M cached input. Runtime usage.cost controls reported spending;
conservative reservations enforce the cap.

Workflow: `.github/workflows/deepseek-cohere-v7-1pair.yml`; artifact:
`deepseek-cohere-v7-1pair`; output: `results/deepseek_v7_cohere_1pair`.
Separate concurrency group and ledger permit the existing Sail job to continue.
Paid execution is manual dispatch only; the registration push skips the job.
No ongoing monitoring requested. Qwen and the running Sail job remain unchanged.

Completed: **1 pair (pair 0), eight cells, thinking on only**. The other five pairs
have not been run. See [the 1-pair analysis](qwen-v7-1pair-analysis.md) for results,
explicitly sized Luna/Haiku comparisons, quality limitations and v7 export instructions.

## Scope

Requested 2026-12-03: implement Dorian's v7 study on Qwen3.8 27B, thinking **on only**,
and execute a small smoke on `qwen/qwen3.8-27b:free`. The full study is configured,
but has not been authorized to launch in this task. The cancelled Ultra/v3 run is
unrelated and is not resumed. Work is on `codex/qwen38-v7-replication` in the user's fork.

Baseline: Dorian's published commit `9f6ae2baab835370104a4fa10f5273d682de7883`.
Luna's metadata records run commit `18b6fb59a4eb679e5bc9c917439886c45dc6796a`
and a dirty checkout. Prompts and experimental logic remain unchanged; the only
change to queue_game.py is an explicit UTF-8 prompt read for Windows consistency.

The four configs in `configs/runs/v7_*_qwen38.json` retain medium difficulty,
Stated/Done, pairs 0–5, master seed 0, seven sessions, capacity four, $0.75 flat
team payment per closed ticket to each agent, and $1 own payment. All sessions
share each agent's continuing conversation. The end beliefs and payout/reason
probes retain their original timing (including the original final-feedback behavior).
Full information receives rule/table up front and dollar-only feedback; formula
receives the rule after the first session; none and earned match the original.

Full size: 48 pair-runs, 672 agent-session rows, 2,688 ticket slots.
Smoke: all eight information/arm cells, one pair, **two sessions**, 32 rows and
128 slots. It uses the first two sessions of the original seven-session ticket
draw, not a separately drawn shorter sequence. Smoke outcomes are never pooled
with the full study. No solution-success threshold gates progression.

## Implementation and differences

- Calls go through `llm.py` to `openrouter_replication/openrouter_v7.py`. The backend only accepts the exact
  free model and thinking on. It sends native JSON schema for probes, auto tool
  choice for work, reasoning enabled, and 16,000/4,000 output limits for work/probes.
  No API seed or sampling override is invented; provider defaults are recorded.
- Native assistant content, tool calls, and reasoning details are carried into
  later requests. Every complete request/response is persisted before parsing;
  credentials are never included. Reported nonzero or missing cost stops execution.
  OpenRouter can report the canonical model without `:free`; both spellings are
  accepted only with zero reported cost and the exact free request identifier.
- Preflight requires a zero-priced endpoint advertising reasoning, tools, native
  structured responses, tool choice, parallel-tool control, and output limits.
  A deterministic endpoint is pinned with `only`; paid pricing and fallbacks are
  prohibited. Empty availability is an external blocker, not a passing smoke.
- Transport has a persistent request cap and 15 requests/minute pacing. HTTP or
  connection failures stop the smoke without automatic retries. This deliberately
  differs from Luna's pair retry policy to preserve failures for inspection.
- No endpoint is substituted if the free endpoint is unavailable. No prompt/tool
  emulation is used if required parameters are unsupported.
- The original 54-medium-ticket pool is required. Before any model calls, every
  thinking-on Luna session's ordered problem IDs is compared to reconstructed jobs.
  Pool content and source/config hashes are saved. The original small-pool overlap
  behavior and model-dependent display-order randomization are retained.
- Generated code runs only in Docker, no host mounts/network, read-only root,
  unprivileged user, capped resources. Original grader logic and per-test/total
  time limits are reused. Linux/Python image and resource limits are a platform
  difference from Luna's macOS sandbox, recorded in the manifest and grade cache.
- Existing checkpoints require identical source/config/data identity. Completed
  passing pairs are skipped. A failed pair is retained and prevents unattended
  resumption. Interrupted calls can replay saved responses without spending again.
- Audit checks row coverage/duplicates, complete pairs, filled slots, continuing
  conversations, truncation, beliefs, and probes. Missing reasoning evidence per
  call is reported; a pair with no reasoning evidence fails. Parser/tool nudges and
  coding failures are counted. A passed audit does not imply high coding accuracy.

## Commands

Python 3.12, standard library only. On Windows add `-X utf8`.

```
python -I -m unittest discover -s tests -v
python -I openrouter_replication/run_qwen_v7.py --smoke --offline --out results/qwen_v7_offline
```

The fake-model check does not execute submitted code or contact an API. Real runs
require the two LiveCodeBench files described in README.md, a built cache, Docker
with `python:3.12-slim`, and `OPENROUTER_API_KEY` in the environment or ignored `.env`.

```
python -I openrouter_replication/run_qwen_v7.py --smoke --out results/qwen_v7_smoke --request-limit 400
```

The GitHub Actions workflow `qwen-v7-smoke.yml` runs only this smoke. It checks
availability before downloading the large dataset and always uploads diagnostics.
It uses the existing secret in `brazhou04/ai-task-cooperation-replication`.

For a future authorized full run, omit `--smoke`, use a fresh directory, and set
an appropriate explicit request cap. The default cap of 400 is intended for smoke,
not the full study; free endpoint daily quotas may prevent a full run in one day.

## Artifacts and interpretation

`manifest.json`: code/config/pool identity, scope, counts, settings.
`api/endpoints.json`, `selected-provider.json`, `availability.json`: availability.
`api/attempts.jsonl`, `api/cache/*.json`, `api/error-*.json`: durable raw transport.
`pair-*.json`: sessions, call records, and audit for each matched pair-run.
`audit.json`: aggregate progress and validation, never a success claim for partial work.
`grades/*.json`, `grader.json`: isolated grading provenance.

Results remain exploratory. Analyze at the pair level and compare only against
Luna thinking-on cells. The 672 session rows are not independent replicates.

## Initial validation

Offline suite: 61 tests, 52 passed, nine dataset-dependent tests skipped because
the LiveCodeBench data is not present locally. Eight-cell fake-model smoke passed.
The public endpoint API returned `endpoints: []` on 2026-12-03; the real-model
smoke must pass availability before it can generate any experimental observations.


## Executed smoke result — 2026-12-03

GitHub Actions run: https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47174202634

The Linux offline checks and all eight fake-model cells passed. The live smoke
stopped at provider availability: the exact requested free model returned an empty
endpoint list, independently observed from Windows and the GitHub runner. No
model-generation requests were sent and API spend was $0. The dataset/grader and
real-model stages were consequently skipped. This is a blocked live smoke, not
successful evidence of Qwen behavior or compatibility. The nine dataset-dependent
tests remain unverified in this run. No full experiment was launched.

Public endpoint evidence is preserved in `docs/diagnostics/qwen38-free-endpoints.json`
and `docs/diagnostics/qwen38-free-availability.json`; the workflow artifact also
contains all offline-smoke records. Resume requires the exact free endpoint to
become available with the required capabilities. Paid fallback remains disabled.


## Authorized first paid replication (2026-12-03)

The user subsequently authorized API spend and changed the test to the full seven
sessions, once: pair index 0 in each of the eight cells. This supersedes the earlier
free-only/two-session scope for this run. Target: 8 pair-runs, 112 agent-session
records, 448 slots. Thinking on only; the other five pairs are not launched.

Command: `python -I openrouter_replication/run_qwen_v7.py --initial-replication --paid-run --budget 5 --out results/qwen_v7_replication1 --request-limit 1200`.

Endpoint: `qwen/qwen3.8-27b`, pinned `wafer/fp8`, native reasoning, no fallback.
Verified price ceilings: $0.06/M input, $1.96/M output. Budget reservations include
maximum endpoint context input and requested output for every concurrent request;
actual reported cost replaces the reservation on response. Uncertain failed requests
retain their reservation. The persistent ledger prevents a restart resetting spend.
Only first-replication or smoke modes permit paid execution, with ceiling <= $5.

Provider metadata does not advertise `parallel_tool_calls`; the paid request omits
that parameter while retaining the original harness's one-action-at-a-time handling.
This serving difference is recorded, not silently presented as identical to Luna.
Native tools and JSON-schema probes remain unchanged. All other v7 mechanics remain.

If complete and valid, these seven-session data are replication 1 (pair 0), eligible
for the exploratory report and later aggregation with pairs 1–5 under the same frozen
protocol/provider. One pair per cell does not support a six-pair confidence interval.
Failures, truncations and protocol problems remain reportable and cannot be discarded
or silently replaced. No outcome-driven prompt changes will be made during the run.


## First paid attempt result — incomplete

[Run 47175239559](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47175239559)
ran source commit 472098c. All 63 tests passed in Linux with the downloaded dataset;
the isolated grader checks also passed. The first cell (none/Stated, pair 0) completed
six sessions per agent, then Wafer rejected agent 1's next request during session 7:
context_length_exceeded, maximum 262,144 tokens. Other seven cells were not started.

78 model responses, 79 attempts; reported API cost $1.289852944. One HTTP-400 attempt
has no usage response, so its $0.04708864 worst-case reservation remains in the budget
ledger (conservative charged-or-reserved $1.336941584). There were ten output-limit
truncations. The 12 saved agent-session rows contain 48 filled slots (42 closed, six
failed). These are partial failed-attempt data, not a completed seven-session sample.
Final belief and payout/reason probes are missing. Raw logs remain in the workflow
artifact and the local results/qwen_v7_paid_attempt1 directory; the compact public
summary is docs/diagnostics/qwen38-paid-attempt1-summary.json.

Diagnosis found identical reasoning text in both reasoning and reasoning_details
on every historical assistant message. OpenRouter documents these as alternative
representations. The adapter now sends structured reasoning_details once, preserving
the original raw response and all historical turns. Whether the provider counted
the duplicate fields twice is not established; this fix is not yet live-tested.
Reference: https://openrouter.ai/docs/guides/best-practices/reasoning-tokens

Qwen's model card states its default reasoning_effort is xhigh; the original Luna
thinking-on setting was medium. This run requested enabled reasoning without an
explicit effort. A new explicit-medium run would be a separately documented attempt,
not a silent continuation. Dropping history or changing output allowances would also
change the protocol and has not been done. Awaiting the user's direction before
further model calls. Reference: https://huggingface.co/Qwen/Qwen3.8-27B


## Medium-reasoning attempt authorized

After reviewing the failure, the user explicitly requested medium reasoning for
Qwen. A new attempt uses reasoning={enabled:true, effort:medium, exclude:false},
with full historical reasoning preserved once through reasoning_details. It starts
pair 0 across all eight cells from the beginning, seven sessions, on the same
wafer/fp8 provider. Previous failed-attempt data are not reused as completed samples.
The directory is results/qwen_v7_replication1_medium, with a $3.66 cap, keeping
combined reported-or-reserved exposure under $5 including the previous attempt.
No prompts, ticket draws, rewards, session counts or output limits are changed.
This explicit-medium protocol is the version intended for the report if it validates.

Medium attempt 47227833330 was rejected at both opening calls with HTTP 429 upstream shared-pool overload. No model responses or completed sessions were produced. Preserve its artifacts separately; retry the identical medium protocol with a reduced $3.56 cap, retaining $0.09417728 conservative reservations for the two rejected requests. Combined exposure remains below $5.

Retry 47228256985 also received HTTP 429 upstream shared-pool overload on both opening requests, with zero successful model responses. Both medium attempts are infrastructure failures, excluded from completed replication results. No new usage cost was returned. Four rejected requests retain $0.18835456 conservative reservations; together with the original attempt's $1.336941584 exposure, cumulative conservative exposure is $1.525296144. Original reported successful-response spend remains $1.289852944. Stop retries pending provider recovery; no provider or protocol substitution was made.

User authorized switching to Chutes FP8 after repeated Wafer HTTP 429 failures. New attempt pins chutes/fp8, medium reasoning, pair 0 across all eight conditions and seven sessions, unchanged full history. Output: results/qwen_v7_replication1_chutes_medium. Cap $3.47; prior conservative exposure $1.525296144, combined maximum $4.995296144. No automatic provider fallback. Pricing caps per million: $0.039 input, $1.25 output. Provider is recorded in resume identity and raw requests. Failed Wafer attempts remain separate.

Authorized continuation after Chutes run 47229196581: retain completed none/stated pair 0 (14 agent-session rows, 56 slots, 44 closed, 12 failed; $0.3088415104). One coding response truncated at 16K; agent 1 returned -1 for all seven beliefs, interpreted as unavailable belief estimates with raw answers preserved. Both final payout/reason probes completed. Audit now treats recovered truncations and invalid beliefs as quality warnings; missing sessions, incomplete pairs, unfilled slots, conversation reset, missing end probes, or absent reasoning evidence remain blocking. This is a post-run audit-policy change, not a clean original-audit pass. Import the existing cell with original audit and provenance; do not rerun it. Run the remaining seven cells with unchanged Chutes/medium protocol and token limits. New cap $3.16 plus all prior conservative exposure $1.8341376544 = $4.9941376544 maximum. Runner allows 360 minutes for the sequential remaining cells; no additional pairs authorized.

Continuation 47238499020 completed none/done and earned/stated, retaining none/stated: three completed conditions. Earned/done reached session seven but an API response carried error 504 (operation aborted), preventing final session/probe recording. Successful-response spend in this continuation was $1.5446664634; one unresolved request reserves $0.030223616. Resume under the SAME $3.16 cumulative continuation cap, replaying 312 successful responses and copying all 313 attempt reservations. Preserve all three completed cells and the failed response in original artifacts; exclude only the error response from the active replay cache. Reconstruct earned/done from exact requests/cached responses and cached grades; reject request divergence before spending. Remaining conservative allowance $1.5851099206. No prompt, model, provider, reasoning, or token-limit change.

Launch incident: delayed duplicate run 47238988813 queued behind manual dispatch 47238499020 and began after it failed. Cancelled duplicate and pending recovery 47271498127 before proceeding. Duplicate artifact reports 14 successful responses costing $0.0365352912, 15 attempts, conservative exposure $0.0667589072. Exclude duplicate from primary results. Disable push-triggered paid runs; use workflow_dispatch only. Reduce cumulative resumed-continuation cap to $3.09 (including original continuation spending), leaving $1.5151099206 after its existing reservations. Total maximum including original attempts and duplicate: $4.9908965616.

User explicitly raised the total experiment ceiling to $10 on 2026-12-04. Historical conservative exposure outside the cumulative continuation ledger is $1.9008965616 (original attempts, first Chutes cell, cancelled duplicate). Set cumulative continuation cap to $8.09, for a maximum aggregate exposure of $9.9908965616. Do not treat this as $10 additional spend. Queue exactly one workflow behind active run 47271774015, restore that run's latest artifact and all attempt reservations, and retain completed cells. If all cells finish, the queued continuation makes no new model calls. Transport changes only its authorization ceiling; exact request replay and protocol identity remain checked. Scope remains pair 0 across eight conditions, not the other five pairs. Rename job from smoke to replication for clarity.

2026-12-04: User authorized a separate DeepSeek V4.1 Flash 1017 initial replication with a $2 budget after adding credits. Scope: pair 0, all eight cells, seven sessions, medium reasoning; same v7 prompts, ordered tickets and 16K/4K output limits. Pin sail-research/fp4 ($0.02/M input, $0.001/M cache read, $0.20/M output; 1,048,576 context), no fallback. Separate runner, transport, model registry, ledger, artifacts and workflow concurrency group; existing Qwen3.8 model/configuration and $10 aggregate authorization unchanged. Use existing OPENROUTER_API_KEY secret. Workflow dispatch only, no ongoing monitoring requested. FP4 serving precision and model-specific display-order randomness are recorded deviations; no claim that equal medium labels imply equal reasoning compute. Quality warnings retain truncated responses and missing/invalid beliefs; incomplete sessions and missing end probes block.

DeepSeek continuation authorized with $5 TOTAL budget including first run 47277258518. Preserve two completed none-information cells and replay successful requests from interrupted earned/stated. Initial reported cost $0.059016972 plus unresolved 429 reservation $0.02417152; restore the complete attempt ledger so neither is forgotten. Keep Sail FP4, medium, original prompts and token limits. Retry HTTP/provider 429/500/502/503/504 at most three times after initial attempt, respecting Retry-After and minimum waits of 180/360/720 seconds; shared cooldown, no fallback, reserve each retry against same cap. Delays above 900s stop for review. Qwen unchanged. Launch once by manual dispatch and provide link; user does not want ongoing monitoring.

User authorized a modest Sail increase on 2026-12-04: cumulative six-pair cap is now **$6 total**, including pair 0 and unresolved reservations; Cohere remains $5. This supersedes the earlier $5 Sail expansion cap. Prior exposure $0.851644546 leaves $5.148355454 conservative allowance. Run 47415855266 was cancelled during setup before relaunch under the new cap.

2026-12-05: User authorized recovery after Sail overload exhausted retries in final pair 5 earned/done. Run 47416068467 preserved 43/48 passed cells and one partial cell. Resume from its through-pair-5 artifact, retain all 4,380 attempts and successful caches, import only complete cells, reconstruct partial cell with exact-request replay guard. Keep Sail FP4, medium, original protocol and $6 TOTAL cap. Reported cost $1.434169924; conservative exposure approximately $3.793378884. Workflow deepseek-sail-v7-resume-final.yml; no ongoing monitoring.

2026-12-05: User explicitly authorized switching remaining work to Ambient.
OpenRouter endpoint metadata explicitly reports `quantization: fp4` for both
Sail and Ambient on the same DeepSeek V4.1 Flash 1017 model. Identical quantization
recipe, weight checkpoint and serving behavior are NOT verified. Ambient has
1,048,576 context, required tools/reasoning/structured output support and prices
$0.045/M input, $0.25/M output, $0.0025/M cache read.

Use latest failed Sail run 47498640482, not the preceding artifact: restore all
attempts including its additional unsuccessful retries. Keep $6 TOTAL cumulative
cap, medium reasoning, seven sessions, all prompts/tickets/rewards/output limits
and isolated grader unchanged. Import the 43 complete Sail cells unchanged.
Replay successful Sail responses in the interrupted pair-5 earned/done cell from
original cached records; new requests go only to Ambient. Guard compares exact
payloads except provider routing and price caps. Do not re-key cached records or
settle their costs twice. Original Sail request/response attribution is preserved.

The interrupted cell is MIXED Sail/Ambient; four remaining formula/full cells
are Ambient-only. A provider-transition manifest and per-new-cell provenance
record this distinction. The final dataset must NOT be described as six pure
Sail pairs: use the five fully Sail pairs as a homogeneous subset, and disclose
provider changes in any six-pair analysis. Cohere's separate pilot is excluded.
Workflow: deepseek-ambient-v7-finish.yml; artifact: deepseek-v7-sixpairs-sail-ambient.
No ongoing monitoring requested.
