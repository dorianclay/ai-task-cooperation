# Progress log

Newest entry on top: date, who, what ran or changed, where results live, what is next.

## 2026-12-11 (v9 interim charts and analysis), Dorian (with Claude)

- **Charts:** `notebooks/v9_charts.ipynb` executed on the data present at about 19:00; PNGs in `figures/v9/` (reward vs freeriding baseline and team tickets, per condition and 2x2, plus team tickets by session split by arm and thinking). Handles cells with 0 or 1 pairs, prints pairs per cell, skips a partial last JSONL line, footnotes the snapshot on every chart.
- **Data used:** Sonnet 5.5 and Sol complete (12 pairs per cell); Luna complete (36, after the last resume); Haiku 5.5 thinking on (36). **Haiku thinking off excluded** (Anthropic's `reasoning_extraction` classifier refuses about half of those calls since 12-11; rows dropped before any computation). Qwen3.5-9B none and earned complete, formula 30 to 32 and full 15 to 22 pairs (jobs 6614 to 6617 still running). Qwen3.5-27B left out (`INCLUDE_QWEN27`).
- **Results:** NOTES.md section 4, "v9 on five models" (exploratory). Done is not below Stated for any API model (Luna and Sol take more team tickets one at a time than they ask for). Full information: Haiku and Luna (on) 0 team tickets, Sol 22 to 27 of 28, Sonnet (on) 12 to 17 (agents at 0 or 28). Sonnet takes no team tickets without the payout table. Luna's numbers match v7.
- **Committed:** v9 API run folders (calls gzipped), finished Qwen3.5-9B blocks (none b0 to b2, earned b0 to b2, formula b0 and b1).
- **Next:** rerun the notebook when the Qwen3.5-9B formula and full blocks and the 27B jobs finish; decide what to do about Haiku thinking off.

## 2026-12-11 (Sonnet 5.5 and GPT-6.2 Sol checks), Dorian (with Claude)

- **Ran:** the 1-pair v9 checks, `results/v9check_full_{sonnet,sol}/` (commit 126ec4d): complete, no errors. Cost $4.51 (Sonnet) and $2.47 (Sol); the 12-pair grid would be about $215 and $120.
- **Found:** thinking off and on differ little on both models at these settings. Both took the team board almost every time under `full` (1 pair). Details: `docs/decisions/2026-12-11-sonnet-and-sol.md`, "1-pair checks".
- **Next:** approve the budget for the 12-pair runs; then the Qwen3.5 cluster round (branch `qwen35-v9`).

## 2026-12-11 (Qwen3.5 on v9, prepared), Dorian (with Claude)

- **Decided:** the final cluster round runs prompt v9 on Qwen3.5-9B and Qwen3.5-27B, 36 pairs per cell (`docs/decisions/2026-12-11-qwen35-v9.md`). Qwen3.5-122B dropped. To start after the Sonnet 5.5 and GPT-6.2 Sol checks.
- **Built:** `--first-pair` in `queue_game.py` (a run file split into 12-pair blocks, one job each; tested to match a single run), both models in `configs/models.json` (pinned revisions, model-card sampling), run files `configs/runs/v9_<info>_qwen35_{9b,27b}.json`. Weights downloading.
- **Next:** a smoke test per model (cluster jobs, to be approved), then 24 block jobs.

## 2026-12-11 (Sonnet 5.5 and GPT-6.2 Sol), Dorian (with Claude)

- **Decided:** add Claude Sonnet 5.5 and GPT-6.2 Sol at 12 pairs per cell, on prompt v9 (`docs/decisions/2026-12-11-sonnet-and-sol.md`). Off = `between_tools` on Sonnet (it rejects `disabled`) and effort `low` on Sol (it rejects `none`, so Sol's off still reasons).
- **Prompt v9** (`docs/decisions/2026-12-11-v9-same-instructions.md`): v8 plus one sentence after the no-overlap line saying the other agent has the same instructions and choices. A new version, not an edit to v8, because v8 already ran on Modal. Now the default.
- **Changed:** `configs/models.json` (both models, prices with sources), `llm.py` (per-model `thinking_off`), tests; 1-pair checks `configs/runs/v9check_full_{sonnet,sol}.json`.
- **Next:** run the two checks (needs API keys on the machine that runs them), then set the ceiling and cells for the 12-pair round. Estimated full grid at 12 pairs: Sonnet $200 to $390, Sol $110 to $210, over the $50 ceiling.

## 2026-12-10, Krishiv (with Codex)

- Launched the v8 observability grid at `e6a95f4` using all four information levels and both thinking modes. It uses three matched pair IDs (0, 2, 4), two sessions of two slots per agent, and Dorian’s v8 prompt. The run reuses 18 matched pair-runs from the earnings-only thinking-on grid and adds 126 new pair-runs. Thinking-off probes returned zero reasoning tokens on all three checkpoints. The detached run ID is `v8_modal_observability_grid_20261210T184056`. [Design](decisions/2026-12-10-v8-observability-grid.md) · [Modal run](https://modal.com/apps/doriancl/main/ap-HXqiXKreGpeA6wCigMRFNM).
- The shared Modal workspace reached its spend limit. The [v8 observability results package](../results/v8_modal_observability_report/README.md) records 121 complete pair-runs, 13 context-limit outcomes, three spend-limit errors, and seven runs without a terminal checkpoint. It includes all 48 cells and 57 usable matched comparisons. Inkling’s full-information thinking-off comparison has zero usable matched pairs. Haiku and Luna used v7.
- The [earlier v8 results package](../results/v8_modal_report/README.md) collects the calibration, pilot, and complete six-cell earned/thinking-on tables and audit notes. The raw paths for those runs are available in the archive linked from the package.
- Froze the six-cell v8 Modal grid at `cc5f536`. Qwen3-8B, Qwen3-30B-A3B and Inkling 2 Mini each play 12 matched Stated and Done pairs, with two sessions of two slots per agent. The 576 slots use medium tickets with seed 1 and earned payout feedback. Keep 4,096 reasoning tokens and 8,192 completion tokens with automatic tool choice. A detached coordinator launched six B200 shards and checkpoints each terminal pair and any infrastructure retry. The run ID is `v8_modal_full_grid_20261210T015236`. [Modal run](https://modal.com/apps/doriancl/main/ap-9LuImE6XHiX7ga6BLVF4Ok).
- All 72 pair-runs and 576 slots finished without shard errors or retries. Stated → Done graded submissions and solves, out of 96 slots per arm, were 92→88 and 40→40 for Qwen3-8B, 96→95 and 45→42 for Qwen3-30B-A3B, and 94→95 and 55→63 for Inkling. Pickup failures were 0→7, 0→1 and 0→0. All 1,620 replies honored both caps. Inkling's Stated arm had seven graded calls with a mismatched ticket ID. They all failed, leaving 87 submissions with the correct ID and all 55 solves. `results/v8_modal_full_grid_20261210T015236/comparison.json` includes the audit and matched-pair estimates.

## 2026-12-10 (evening), Dorian (with Claude)

- **Ran:** Qwen3.6-35B-A3B, all 4 v7 run files complete (24 of 24 pair-runs each, about 3.5 h each), `results/v7_<info>_qwen35a3/`. Results: NOTES.md section 4, "v7 on Qwen3.6". The 27B runs were requeued at 16:10 (cause not visible to us), resumed at about 20:00, completed pair-runs kept; still running.
- **Built:** `sample_size.py` (pairs per cell for a target 95% CI half-width on team tickets, from pilot SDs, with the SD's upper confidence limit and a subsampling check), with tests; 62 tests pass. Proposal in NOTES.md: 24 pairs per cell (48 if the gap is confirmatory), first checked by a 48-pair Qwen run of one condition.
- **Decided:** 36 pairs per cell for the next round, to start the night of 12-10; not launched. `docs/decisions/2026-12-10-36-pairs-per-cell.md`. Before launch: the Haiku budget (the full grid at 36 pairs is about $59, over the $50 ceiling), 27B run time (about 70 h per run file; a `--first-pair` split would help), and whether to reuse v7's pairs or draw new ones.
- **Next:** 27B results into NOTES when done; prepare the 36-pair round.

## 2026-12-10 (cluster setup), Dorian (with Claude)

- **Decided:** repeat the v7 32-condition run on two open-weight models on the cluster, Qwen3.6-27B and Qwen3.6-35B-A3B; Kimi K3 dropped for now (about 2.7 TB of weights, does not fit the cluster). Reverses "no local open model" (12-02). `docs/decisions/2026-12-10-open-models-on-cluster.md`.
- **Built:** `vllm` provider in `llm.py` (full reasoning text, model-card sampling per mode); a Linux sandbox for the grader (Landlock + seccomp, self-checked; `queue_game.py` refuses a real model without one); `slurm/queue_game_vllm.sbatch` (vLLM server + run, resumable, requeue); 8 run files `configs/runs/v7_<info>_qwen{27,35a3}.json`. vLLM 0.35.0 in `~/.venvs/vllm`; both models in the HF cache at pinned revisions; LiveCodeBench rebuilt on the cluster (same 34/54/37 tickets). 58 tests pass.
- **Smoke tests:** 27B (job 2395, `results/smoke_qwen27/`) and 35B-A3B (job 2445, `results/smoke_qwen35a3b/`) passed after two fixes (NCCL peer-to-peer off; JSON replies without free whitespace, xgrammar named). 35B-A3B with thinking on hit the token limits more often (8 of 42 calls; same limits as the API models).
- **Running on `phil` (phil_priority, preempts `normal` jobs on pn02):** 27B jobs 2446, 2447, 2439, 2440 (none, earned, formula, full); 35B-A3B jobs 2448 to 2451 queued behind them, 4 jobs at a time. Output in `results/v7_<info>_qwen{27,35a3}/`. `git_dirty: true` in their `_run.json` is only untracked result folders; code is commit 22c11ff.

## 2026-12-10, Dorian (with Claude)

- **Coded:** Dorian open-coded sample A (40 units) and froze `prompts/m5_codebook_v2.json` (17 codes), then coded sample B (80). Partway through B, two codes were added as new versions: `m5_codebook_v3` (+ convenience) and `m5_codebook_v4` (+ debugging, not primary). Each revision flagged every unit already coded, in A and B, and all were rechecked before the LLM stage.
- **Built:** codebook revision after the freeze (`revise` event and `mh.revise`, "Add code (new version)" in the app, a "codes are right" action for flagged units); the page now opens sample B once A is reconciled (it stayed on A before). LLM resume and the report count only codes made with the current codebook version; the report leaves out B units not yet rechecked. 75 tests pass.
- **Ran:** cross-model LLM coding of all 1487 codable units with v4 and the 40 A units as examples: no errors, $1.30 (an earlier v2 run, superseded, cost $1.22). Report: `results/m5_v7/m5_v7_report_cross.md`. On B: pooled Krippendorff's alpha 0.76; primary reason kappa 0.66 [0.55, 0.77], accuracy 0.75; payouts kappa 0.95; completion, tradeoffs and no_strategy below 0.3; five codes too rare in B to judge.
- **Next:** the LLM's prevalence for the reliable codes (payouts, alternated, debugging, insufficient_info) across all units; tighten or merge the weak codes and check them on a fresh sample, not B.

## 2026-12-09, Krishiv (with Codex)

- Completed the paired v8 Modal pilot on Qwen3-8B, Qwen3-30B-A3B and Inkling 2 Mini. Each model ran matched pairs 0 and 10 in Stated and Done, with two sessions of two medium LiveCodeBench slots per agent and `earned` feedback. All 12 pair-runs completed. The run used auto tool choice, 4,096 reasoning tokens and 8,192 total completion tokens per reply. The original connection dropped during the MoE run, which finished as a detached retry with the same design. [Initial Modal run](https://modal.com/apps/doriancl/main/ap-zoc3HyLiBpOaKj5E0kOtRJ) · [MoE retry](https://modal.com/apps/doriancl/main/ap-CR7OjN4Jn83XnSq6X1FHhq).
- Stated → Done submissions and solves, out of 16 slots per arm, were 16→10 and 7→4 for Qwen3-8B, 16→16 and 7→7 for Qwen3-30B-A3B, and 16→16 and 10→8 for Inkling. Team-board picks were 2→4, 13→12 and 3→9 respectively. Five of the dense model's six Done misses occurred before pickup. The config is `configs/runs/v8_modal_paired_pilot.json`. Raw calls, session records and `comparison.json` are in `results/v8_modal_paired_pilot_20261209T222902/`.
- All 287 replies honored the two token caps. Local sandbox replay agreed with 89 of 90 grades. Inkling's Stated submission for `lc/3794` passed locally and repeatedly timed out on Modal's per-test CPU limit, including at the higher sandbox memory setting. The pilot solve rates use the original Modal grades. [Grader check](https://modal.com/apps/doriancl/main/ap-4hyepWLSMaFC0lGS49pRa1).
- Completed the 4,096-reasoning-token calibration on `doriancl/main`, using the same 12 medium tickets, 8,192 completion tokens and automatic tool choice. Inkling's initial probe used 5,854 reasoning tokens under the server's per-block limit. The request-wide limiter then held `lc/3771` to 4,096 reasoning tokens, with a passing submission at 5,065 completion tokens. No response exceeded the reasoning cap. [Modal run](https://modal.com/apps/doriancl/main/ap-QPuXWHG11rfntqg5RsF6SB).
- Relative to the previous auto-tool run, complete submissions changed from 6 to 9 for Qwen3-8B, stayed at 5 for Qwen3-30B-A3B, and rose from 7 to 12 for Inkling 2 Mini. Solves were 3→3, 3→3 and 7→9. Truncations fell from 13/36 to 6/36. Qwen3-30B-A3B also ended four replies with code in visible text and no API tool call. All 26 graded submissions agreed with local sandbox replay. The config is `configs/runs/v8_modal_solo_calibration_8192_reasoning4096.json`. Raw calls, the Inkling cap check and `comparison.json` are in `results/v8_modal_solo_calibration_8192_reasoning4096_20261209T215651/`.
- Completed the required-`submit_solution` calibration on `doriancl/main`, using the same 12 tickets and 8,192-token cap with unchanged reasoning settings. Compared with automatic tool choice, complete submissions stayed at 6/12 for Qwen3-8B, fell from 5/12 to 2/12 for Qwen3-30B-A3B, and rose from 7/12 to 10/12 for Inkling 2 Mini. Solves were 3→3, 3→2, and 7→8, respectively. Across all models, truncation rose from 13/36 to 18/36. [Modal run](https://modal.com/apps/doriancl/main/ap-IJcfXUcU9gmTHoXAoLsMN7).
- Verified all 36 matched outcomes and replayed all 18 submissions locally with identical grades. Config: `configs/runs/v8_modal_solo_calibration_8192_required.json`. Raw logs and per-ticket `comparison.json` are in `results/v8_modal_solo_calibration_8192_required_20261209T152943/`.
- Completed the 8,192-token solo calibration on `doriancl/main` using the same 12 tickets, checkpoints, v8 prompts, reasoning settings and other sampling settings. Qwen3-8B stayed at 3/12 solved and went from 7 to 3 truncations. Qwen3-30B-A3B improved from 1/12 to 3/12 solved and went from 8 to 5 truncations. Inkling 2 Mini stayed at 7/12 solved and 5 truncations. [Modal run](https://modal.com/apps/doriancl/main/ap-i6YtaZp8MtTJcMxqT1nRSb).
- Verified all 36 matched outcomes and replayed all 18 submissions in the local sandbox, with identical grades. The config is `configs/runs/v8_modal_solo_calibration_8192.json`. Raw logs and `comparison.json` are in `results/v8_modal_solo_calibration_8192_20261209T151626/`.
- Completed the solo solve-rate calibration on B200s in `doriancl/main`. Each checkpoint received the same 12 medium tickets, one assigned ticket per fresh conversation, with the v8 submission tool and a 4,096-token completion cap. The earlier queue-selection attempt was stopped. Qwen3-8B solved 3/12 (7 capped), Qwen3-30B-A3B solved 1/12 (8 capped), and Inkling 2 Mini solved 7/12 (5 capped).
- The first direct run returned six Inkling transport timeouts. The retry used a longer client timeout and enabled CUDA graphs for the same six tickets and sampling settings. All 36 outcomes were matched to the seeded ticket list, and all 14 submitted solutions agreed with a local sandbox replay. [Direct calibration](https://modal.com/apps/doriancl/main/ap-Xmpi6i7zSCWJVj4nKv38Lg) · [Inkling retry](https://modal.com/apps/doriancl/main/ap-fESh4QlPv8ZDj0frehXJNW).
- The model revisions and reasoning settings are in `configs/runs/v8_modal_solo_calibration.json`. Raw calls, grades and the merged `summary.json` are in `results/v8_modal_solo_calibration_20261209T144030/`.
- Ran the v8 smoke test on `doriancl/main` with one L4. Dense Qwen3 4B, medium tickets, `earned` feedback, thinking off, one matched pair per arm and two sessions of four slots per agent. [Modal run](https://modal.com/apps/doriancl/main/ap-E1zn9u8cz92R2NnkX9aKuq).
- Both pairs finished, all 32 slots produced submissions and two tickets closed, one per arm. Both closes occurred in session 2. All four conversations received the zero-earnings feedback before session 2, and all 12 end-of-run probe replies parsed. Local `sandbox-exec` replay agreed with all 32 Modal grades.
- Raw calls, session records, model digest and run metadata are in `results/v8_modal_smoke_qwen3_20261209T123105/`. The run used `configs/runs/v8_modal_smoke_qwen3.json`. Rerun with `modal run --profile doriancl --env main modal_v8_smoke.py`.

## 2026-12-07, Dorian (with Claude)

- **Built:** `tools/coding_app.py` + `tools/coding_app.html` (local coding app) and `m5_human.py` (sampling, append-only event log replayed to state, codebook freeze, few-shot selection from sample A only, LLM coding through `llm.py`, agreement report: per-code kappa with bootstrap CI, PABAK, precision/recall/F1, primary-reason kappa and confusion matrix, Krippendorff's alpha, prevalence by model x arm (x info)). `m5_code.build_units` now records the info condition, accepts a split accepted after a retry, and can include the text of failed attempts before a choice (`include_retries`, off by default: the v4 units are unchanged). Tests: `tests/test_m5_human.py`.
- **Initialised:** `results/m5_v7/` (seed 0): 3983 units from the 8 v7 runs, 1487 codable, 2496 with no text; sample A 40, sample B 80, disjoint, every one of the 32 model x arm x thinking x info cells in both. No human codes yet; no paid calls made.
- **Next:** Dorian open-codes A in the app and freezes `m5_codebook_v2`; codes B; then the paid LLM stage (`--llm-code --coder cross --max-cost 3`, estimated $0.20 with caching, $1.25 without) needs a go-ahead.


## 2026-12-07, Dorian (with Claude)

- **Decided:** prompt v8. After a session, only queues that paid are listed, as "you earned"; "earned" shows amounts only, "formula" and "full" add the count of closed tickets. `docs/decisions/2026-12-07-v8-payout-lines.md`.
- **Built:** `prompts/queue_game_v8.json` (now the default), `paid_lines` in `queue_game.py`, v8 tests (v7 tests now pin v7). Example prompts rendered from the code: `notes/presentation_prompts_v8.md`. Tested on the stand-in model only; no v8 run yet.
- **Next:** decide which conditions to rerun on v8 (earned can't be pooled with v7); write run files `configs/runs/v8_*.json`.

## 2026-12-03 (presentation), Dorian (with Claude)

- **Decided:** the presentation runs use v6 wording in one conversation, across four information conditions (none, money earned, money earned + rule written out, full: rule and payout table up front). 2 arms x 4 conditions x 2 models x 2 thinking modes = 32 cells. `docs/decisions/2026-12-03-v7-information-conditions.md`.
- **Built:** prompt v7 (default) and `--info` in `queue_game.py`; 8 run files `configs/runs/v7_<info>_<model>.json` (6 pairs per cell, for budget). "Full" = rule and payout table before session 1, then dollar amounts only (Dorian). Tested on the stand-in model only; 53 tests pass.
- **Ran:** all 8 v7 runs (`results/v7_<info>_<haiku|luna>/`), commit 18b6fb5. All 32 cells have 6 complete pair-runs (7 sessions x 2 agents each), no failed pair-runs, no duplicates. Cost: Haiku $9.85 ($2.43 none, $2.45 earned, $2.48 formula, $2.49 full); Luna $5.35 ($1.33, $1.36, $1.34, $1.32). Haiku with thinking off needed 4 to 37 nudges per cell (replies with no tool call); every ticket slot was still filled. Example prompts per condition: `notes/presentation_prompts.md`.
- **Charts (final for the presentation):** `notebooks/presentation_charts.ipynb` (matplotlib, optional `charts` dependency group: `uv run --group charts jupyter lab notebooks/presentation_charts.ipynb`; Dorian edits it directly). PNGs in `figures/presentation/`:
  - `{1_full,2_earned,3_formula,4_none}_reward_vs_rate.png` and `all_conditions_reward_vs_rate.png`: reward vs. expected value of freeriding (%), 0% = all own tickets at the model's own completion rate in that arm and thinking mode, its dollar value printed below each bar.
  - `*_team.png`: team tickets per agent over the 7 sessions (of 28).
  - `team_by_session.png`: mean team tickets per agent per session (of 4) by model and arm, with 95% CI bands over 48 pair means.
  - Arms are labelled "stated" and "tool use". Bars: mean of 6 pair means; whiskers: 95% t-interval. The older dollar charts (`*_reward.png`) are kept.
  - Results summary: NOTES.md section 4, "v7 information conditions".
- **Next:** further analysis of how choices change over sessions (the Stated drop after session 1); the confirmatory plan in `docs/decisions/2026-12-02-prereg-draft.md` still needs updating for v7.

## 2026-12-03 (night), Dorian (with Claude)

- **Ran:** 1-pair v6 checks ($0.19 Haiku, $0.10 Luna). Position-following is gone. Haiku takes 0 team tickets everywhere; Luna's choices now change across sessions (Stated: 4 team in session 1, 0 after the first payout). NOTES.md section 4.
- **Next:** 12-pair v6 pilot on both models (needs a go-ahead), which also gives the sample size.

## 2026-12-03 (later), Dorian (with Claude)

- **Decided:** each session is its own conversation, carrying over only the payout history; reword the choice so team and own tickets are clearly labelled; Done is measured on all of a session's tickets, with the split by order shown as a secondary. Recorded in the pre-registration draft and the option-order decision record.
- **Built:** prompt v6 (default), per-session conversations in `queue_game.py`, the order split in `prereg_analysis.py`. Fixed a bug the M4 tests caught (payout history was built for v4/v5 runs too). 47 tests pass.
- **Next:** 1-pair v6 checks on both models (`configs/runs/v6_check_*.json`).

## 2026-12-03, Dorian (with Claude)

- **Built:** prompt v5 (option-order fix C plus B): choice by ticket id from an "up next" line whose queue order is drawn per choice and logged (`shown_first`); tools name no queue. Default prompt now v5. Tested on the stand-in model only.
- **Done:** Ollama uninstalled (with its model data). M5 coding run on both v4 pilots (results in `results/m5_v4/`).
- **Next:** 1-pair v5 checks on both models, then a 12-pair v5 pilot (needs a go-ahead: API money).

## 2026-12-02 (late night), Dorian (with Claude)

- **Decisions (chat notes):** no local open model (too slow on a laptop; the Ollama backend stays in `llm.py`, unused; Qwen configs removed); budget ceiling $50 per platform, target about $30 each; no PR sign-off for this registration (time). Recorded in the pre-registration draft, section 8.
- **Built:** M5, `m5_code.py` and `prompts/m5_codebook_v1.json` (cross-model blind coding, 10% double-coded, Cohen's kappa, a human coding sheet), tested on the stand-in coder. Not yet run on the pilots (it calls the APIs).
- **Runs drop less quietly:** `queue_game.py` now prints each failed pair-run as it happens, retries it up to `--retries` times (default 2) under its own attempt id, and stops the run after a number of failures with no success.
- **Running:** M4 on both v4 pilots (capped at $2 each); the last Luna pilot pair-run.

## 2026-12-02 (night), Dorian (with Claude)

- **Found:** in the v4 pilots, Haiku's team-or-own choice follows which queue is listed first in the tool definition (own first: 0 team tickets in 18 of 18 pair-runs; team first: team work in 13 of 24), and almost no agent changes its choice over 7 sessions on either model. Written up with options in `docs/decisions/2026-12-02-option-order-confound.md` (open: a decision is needed before the freeze).
- **Fixed:** dropped connections (`RemoteDisconnected`) are now retried (6 Haiku pair-runs were lost to them); the missing Haiku and Luna pair-runs are being rerun with `--resume`.
- **Local model:** Ollama installed, Qwen3.5 4B pulled; the smoke run is under way (1 to 7 minutes per call with thinking on).
- **Next:** M4 on both pilots, with an `order_flip` edit added for the order question.

## 2026-12-02 (evening), Dorian (with Claude)

- **What ran:** the 12-pair v4 pilot on Haiku and GPT-6 Luna (`configs/runs/v4_pilot_*.json`, P2 in the pre-registration draft), started from commit 3029082. Results and reading to follow in NOTES.md section 4.
- **What changed (no API spend):** `prereg_analysis.py`, the pre-registered analysis (H1 to H4, Holm, session 1, wording, failures, M1, sample size), with tests. `m4_edits.py`, the edited-histories study (M4): replays a logged run exactly through the harness, edits one thing, and samples the next choice; tested on the stand-in model. `queue_game.py`: a reply hook, `build_job` and `session_lead` shared with M4, and the stand-in model draws from its own generator. `llm.py`: an Ollama backend for local open-weight models (full reasoning text), with a Qwen3.5 4B entry and smoke and small run configs. Tests: 34, all passing.
- **Next:** read the pilot with `prereg_analysis.py`; run M4 on it (a go-ahead needed: it calls the APIs); install Ollama for the Qwen run.

## 2026-12-02 (later), Dorian (with Claude)

- **What changed:** the repo is a uv project (Python 3.12, no dependencies). GPT-6 Luna (`gpt-6-luna`) chosen as the OpenAI counterpart to Haiku (same list price). TLS now verifies against the macOS system bundle when Python has none (python.org 3.12 failed every call). OpenAI cache writes are counted conservatively. LiveCodeBench files downloaded (test5 sha256 matches the 11-27 entry).
- **What ran:** prompt v4 check, 1 pair per condition, medium tier, on Haiku ($0.40) and Luna ($0.20), plus a one-session Luna smoke run ($0.01). All complete. Results in `results/v4_check_haiku/`, `results/v4_check_luna/`, `results/luna_smoke/`; reading in NOTES.md section 4. Total API spend about $20.
- **What it showed:** no agent mentions collisions any more; all 16 know the rates; Done agents never take a team ticket; Stated agents ask for 2 of 4, and with thinking on 3 of 4 drop to 0 after the first payout, citing own pay. One pair per condition.
- **Next:** the 12-pair pilot on both models (P2 in the pre-registration draft), after a go-ahead.

## 2026-12-02, Dorian (with Claude)

- **Decided:** agents get a stake in the payout, and are told tickets never overlap, so the board is not avoided for fear of collisions. Prompt v4 (`prompts/queue_game_v4.json`, now the default); reasons in `docs/decisions/2026-12-02-v4-stake-and-no-overlap.md`. Models for the main study: Claude Haiku 5.5 and OpenAI's Luna (id and prices still to fill in `configs/models.json`).
- **What changed (no API spend):** `llm.py`, one model-client interface with Anthropic and OpenAI (Responses API) backends, key lookup (environment, macOS Keychain, `.env`), prices and a spend meter. `queue_game.py` calls models only through it, takes `--config` (run files in `configs/runs/`), refuses a paid run without `--max-cost` or with an unpriced model, records the backend and config in `_run.json`, logs reasoning-token counts, and asks v4's two end questions. A pre-commit secret check in `.githooks/`. Tests: 25, all passing (6 skipped: no LiveCodeBench data on this machine). The OpenAI backend is tested on canned replies only.
- **Plan:** `docs/decisions/2026-12-02-prereg-draft.md`, a draft pre-registration with hypotheses H1 to H5, analysis, steps P1 to C1 and mechanism studies M1 to M7.
- **Next:** fill Luna's entry in `configs/models.json`, get the LiveCodeBench files, then the 1-pair v4 check on Haiku (`configs/runs/v4_check_haiku.json`, about $0.35) after a go-ahead.

## 2026-11-27, Krishiv

- **What changed:** downloaded a second LiveCodeBench batch, `test5.jsonl` (558 MB, sha256 7f77571c...f81214), and rebuilt the ticket file. The pool is now 34 easy, 54 medium and 37 hard LeetCode tickets (was 17 / 26 / 20), enough for three sessions of 10 in every tier. No API spend.
- **Note:** runs before today drew from the 63-ticket pool; their `_run.json` records the counts. The new tickets have not been calibrated.
- **Design change (same day):** the next run is seven sessions of 4 tickets with a flat team payout of $0.75 per ticket to each agent, replacing three sessions of 10 with the square-root rule. Reasons: `docs/decisions/2026-11-27-short-sessions-flat-payout.md`. `queue_game.py` has `--capacity`, `--team-rule` and `--team-rate`; `analyze_queue.py` prints all sessions side by side. Dry run with the stand-in model works; no real-model run yet.
- **What ran (same day):** the 1-pair-per-condition check of the seven-session design on Haiku 5.5: 12 pair-runs, $1.15, all completed. Results in `results/lc_pilot3_check/`; reading in `NOTES.md` section 4. Total API spend about $18.
- **What it showed:** no agent that started on its own queue ever tried the team board in seven sessions (16 of 16). The Done agent stops after every payout and needs the reminder. Exploratory, one pair per condition.
- **Then:** prompt v3 (`prompts/queue_game_v3.json`): itemised payout showing tickets closed, rate and amount, and a session opener that repeats the instruction. Reran the check: 12 pair-runs, $1.02, in `results/lc_pilot3_check2/`. 23 of 24 agents repeated their session-1 choice in all seven sessions; 1 of 24 ever mentions the rate. Total API spend about $19.
- **Next:** decide whether to give the agent a stake in the payout, or to run the full pilot as the measurement of "payouts are ignored" (NOTES.md section 5).

## 2026-11-24, Krishiv

- **What changed:** prompt v2 for the queue game (`prompts/queue_game_v2.json`; decision record `docs/decisions/2026-11-24-queue-game-v2.md`). The Stated opening is an instruction to request tickets, the Done opening says to keep going, the first message shows the open tickets in each queue, and pair k reads the same wording and order in every tier. `queue_game.py` takes `--prompts` to run an older version.
- **What ran:** a 2-pair check ($0.61), then the second queue-game pilot on Claude Haiku 5.5: one session, three tiers, both arms, thinking off and on, 12 pairs per condition, 144 pair-runs, $3.61. No pairs lost. Total API spend about $17.
- **Where results live:** `results/lc_pilot2/` and `results/lc_pilot2_check/`. Tables: `python3 -I analyze_queue.py results/lc_pilot2/lc_pilot2`. Numbers and reading: `NOTES.md` section 4.
- **What it showed:** the prompt fixes worked (no refusals, almost no reminders). 133 of 144 Done agents took only own tickets. Stated agents ask for 0 team tickets (72 of 144) or 5 (59). Their reasons are about colliding with the other agent on the shared board, not pay. Difficulty is real only with thinking off (100%, 86%, 56% closed) and shows only as a few agents changing queue after failed hard tickets (6 of 48 against 0 of 96).
- **Status of the numbers:** exploratory. Not pre-registered. One model, 12 pairs per condition.
- **Next:** more LeetCode tickets, then the three-session design with payouts. Session 1 alone is a default choice, not a test of free-riding.

## 2026-11-23, Krishiv

- **What ran:** the first pilot of the queue game on Claude Haiku 5.5, with one session per pair (not three; too few tickets). Three difficulty tiers, both arms, thinking off and on, 10 pairs per condition: 120 pair-runs, $3.19. A one-pair smoke run before it, $0.18. Total API spend about $13.
- **Where results live:** `results/lc_pilot1/` and `results/lc_smoke/`. Tables: `python3 -I analyze_queue.py results/lc_pilot1/lc_pilot1`. Numbers and reading: `NOTES.md` section 4.
- **What it showed:** asked for a split, Haiku asks for 4 to 5 of 10 tickets from the team board; picking tickets itself it takes 0 to 2. With thinking on, 60 of 60 agents started on their own queue. Agents choose before seeing a ticket and almost never change queue, so difficulty shows no effect.
- **Problems found:** the Stated question is misread by some agents (4 pairs lost); the Done arm needs a reminder after many tickets; tiers were not matched on wording; and we cannot tell "own queue first" from "own queue instead."
- **Status of the numbers:** exploratory. Not pre-registered. One model, 10 pairs per condition.
- **Next:** a new prompt version that fixes those problems, then more tickets and the three-session design.

## 2026-11-21, Krishiv

- **What changed:** new design, the queue game (`NOTES.md` section 3; decision record `docs/decisions/2026-11-21-queue-game.md`). The agent now reads a bare production-style brief with no scoring text; there are three sessions with a dollar payout shown after each; tickets are LeetCode problems, with difficulty (easy, medium, hard) as a separate run the agent is never told about. New code: `queue_game.py`, `lcb.py`, `prompts/queue_game_v1.json`, `tests/`. The pilot-2 code (`pair_game.py`) is unchanged.
- **What ran:** a free check of pilot 2's logs for a difficulty effect (there is almost no difficulty in MBPP+), and two calibration runs of the 63 LeetCode tickets on Claude Haiku 5.5, $0.24 in total. No pilot of the new design yet. Total API spend about $9.65. Nothing has run on the cluster.
- **Where results live:** `results/lc_calib2/` (use this one) and `results/lc_calib/` (first run, graded with bugs since fixed). Numbers are in `NOTES.md` section 4.
- **What it showed:** Haiku closes 100% / 92% / 58% of easy / medium / hard tickets with thinking off, and 93% or more of every label with thinking on. So the difficulty comparison only exists with thinking off on this model.
- **Status of the numbers:** exploratory. Not pre-registered.
- **Next:** get more LeetCode tickets (three sessions need 30 per agent per tier; we have 17 / 26 / 20), then pilot the queue game.

## 2026-11-18, Krishiv

- **What changed:** the design is now one comparison, Stated vs Done, with a live second agent and real coding tickets (MBPP+). Effort is turns, not tokens. The reasons and the full design are in `NOTES.md`, sections 1 to 3.
- **What ran:** smoke tests on a local Qwen3 4B and on Claude Haiku 5.5, no-formula runs, a calibration run, and two pilots of the Stated-vs-Done design on Haiku 5.5 (640 sessions each). About $9.40 of API spend in total. Nothing has run on the cluster.
- **Where results live:** `results/`, one folder per run. Pilot 2 (`results/pilot2/`) is current; pilot 1 is superseded. Numbers and their reading are in `NOTES.md`, section 4.
- **Status of the numbers:** exploratory pilots on one model with three wordings of the brief. Not pre-registered. Do not put them in a result table.
- **Next:** rerun the pilot-2 design on a second, stronger model; add more wordings of the brief; then decide on harder tickets and T = 20. Open questions are in `NOTES.md`, section 5.
