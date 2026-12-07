# CLAUDE.md

Shared context for everyone (human or AI assistant) working in this repo. Course project for 15784 (CMU) by Dorian Clay, Krishiv Singhal, Brandon Zhou. Target quality: publishable-grade rigor. Keep this file current; update it in the same PR that changes a convention.

**Status: working draft.** The experimental design below comes from the initial proposal (2026-11-03) and is a *starting hypothesis about how to study the question*, not a settled plan. Expect the design, task choice, effort measure, and even the framing to change as smoke tests and early results come in. Treat each design element as the current best guess; the commitments that are firm are the research question, the rigor norms, and the collaboration norms. When evidence argues for a different path, change the path and record why.

## Current state (2026-11-27): read NOTES.md first

The design has moved on from the proposal described further down. [NOTES.md](NOTES.md) is the source of truth for the current design, prompts and results; update it when a decision changes. Where this file and NOTES.md disagree about the design, NOTES.md is current. The experiment and collaboration norms further down still stand.

**One-sentence thesis.** We take the standard public goods game and replace "contribute a number" with "actually do the shared work," to measure whether LLM agents cooperate when the choice is enacted rather than reported, and how far the two come apart.

**The current design (the queue game, NOTES.md section 3)**
- Two coding agents, another instance of the same model as teammate, each with capacity for T = 4 tickets per session (the pilots so far used 10). A ticket comes from the team board or the agent's own queue.
- The comparison is **Stated vs Done**: the agent either asks for a split of its tickets up front, or picks them up one at a time.
- Seven sessions. After each, the agent is shown an itemised dollar payout for the team board and for its own queue (tickets closed x rate = amount). The rule behind it (each team ticket the pair closes pays $0.75 to each agent; own queue pays $1 per ticket) is never shown. The pilots so far used one session of 10 with 4 x sqrt(team tickets); `--team-rule sqrt --team-rate 4 --capacity 10` reruns that.
- Tickets are LeetCode problems from LiveCodeBench. Difficulty (easy, medium, hard) is a separate run and is never mentioned to the agent.
- Pilots so far ran on Claude Haiku 5.5 through the API: two on the earlier design (`pair_game.py`, MBPP+ tickets, a brief with scoring rules) two on the queue game with a single session of 10 tickets (prompt v1, then v2), and two small checks of the seven-session design (1 pair per condition; prompt v2, then v3). Nothing has run on the cluster.

**Conventions for the current harness**
- Anything the agent reads must look like a plain production deployment and say as little as possible. No scoring, credits, difficulty, or statements about what the other agent can see. No "public goods game," "private," "public," "experiment" or "maximize." Use "team board" and "your own queue." `tests/` checks the wording for banned words.
- Mechanics are revealed through ordinary tool results when they happen, not explained in advance. One approved exception: the first message shows how many tickets are open in each queue.
- Prompts live in `prompts/queue_game_v<N>.json` (current: v7: v6's wording with all seven sessions in one conversation, plus the wording for the information conditions chosen with `--info none|earned|formula|full`, see `docs/decisions/2026-12-03-v7-information-conditions.md`; v6 shows tickets on labelled lines in a random order and starts a new conversation each session; v5 introduced choice by id; v4 added a stake sentence and a no-overlap sentence; `--prompts` runs an older one). A wording change is a new version file.
- Models are called only through `llm.py` (Anthropic and OpenAI backends, keys, prices, spend meter) and configured in `configs/models.json`. A run is defined by a file in `configs/runs/` (`--config`); a config marked `"confirmatory": true` refuses to run from uncommitted code.
- Wording and order are assigned by pair number, the same in every tier, arm and thinking mode. Use multiples of 12 pairs so every combination appears equally often.
- Keep the teammate's choices hidden within a session.
- Log the raw model text of every call. Raw logs are append-only JSONL, with a `_run.json` holding the run id, git commit and settings. One folder per run under `results/`.
- Plain Python, standard library only.
- Code written by the model runs only inside the graders in `lcb.py` and `tickets.py`. Run scripts that read a downloaded dataset with `python3 -I`. Never load LiveCodeBench's pickled tests with `pickle.loads`; use `lcb.py`.

**Not yet in line with the norms below.** `queue_game.py` now goes through `llm.py` and takes `--config`, but the earlier scripts still call the Anthropic API directly and are defined by their command lines. The OpenAI backend has only been tested on canned replies. The grader has a sandbox only on macOS. The earlier scripts (`pair_game.py`, `smoke_test.py`, `no_formula.py`) keep prompts inline and write CSV. Acceptable for exploratory pilots; fix before any confirmatory run.

**Latest (2026-12-03).** All 32 v7 cells ran (2 arms x 4 information conditions x 2 models x 2 thinking modes, 6 pairs each, `results/v7_*`), and the presentation charts are in `notebooks/presentation_charts.ipynb` (`figures/presentation/`). Results: NOTES.md section 4, "v7 information conditions". Next: further analysis of choice changes over sessions; bring the pre-registration draft up to v7.

**Earlier plan (2026-12-02).** The stake decision is settled: prompt v4 gives the agent a stake and says tickets never overlap (`docs/decisions/2026-12-02-v4-stake-and-no-overlap.md`). The plan to confirmatory runs on Haiku 5.5 and OpenAI's GPT-6 Luna (`gpt-6-luna`) is `docs/decisions/2026-12-02-prereg-draft.md` (a draft). Next paid step: the 1-pair v4 check, `configs/runs/v4_check_haiku.json`. Session 1 alone is a default choice made before any pay is shown, so it cannot be read as free-riding. See NOTES.md, sections 1, 4 and 5.

**Decided 2026-12-02 (Dorian).** Option-order fix: prompt v5, choosing tickets by id in a per-decision random order (`docs/decisions/2026-12-02-option-order-confound.md`). No local open model: the compute-tier table below is historical; the study runs on Haiku 5.5 and GPT-6 Luna only. Budget: $50 per platform at most, about $30 targeted, everything included. This registration skips PR sign-off (time); the freeze is a commit.

## Commands

DeepInfra matched on/off study is implemented separately. User authorized launching
the full six-pair study directly on December 5, skipping paid validation, with a
**$15 total cap across all six jobs and both thinking modes**. No ongoing monitoring.
See `docs/deepinfra-v7-matched.md`. Validation is pair 0, all 16 mode/condition/arm
cells, two sessions (256 slots), proposed $1 ceiling. Full study is six fresh pairs,
96 cells. The earlier proposed $1 paid validation is skipped; offline tests remain.

User authorized the remaining DeepSeek Sail pairs 1–5 on 2026-12-04. Workflow
`deepseek-sail-v7-6pairs.yml` chains five jobs with a shared restored ledger and
$5 cumulative Sail cap including pair 0; no Cohere data imported. See replication
doc. Full target is six pairs, thinking on only. Do not monitor unless asked.

DeepSeek Cohere FP8 is separately authorized for a **1-pair pilot, $5 total cap**,
same design/limits as Sail. Dispatch `deepseek-cohere-v7-1pair.yml` once; keep
provider-labeled results separate from Sail FP4 (both pair 0, not independent seeds).
See `docs/qwen-v7-replication.md`. Do not monitor unless asked.

Qwen v7 pair 0 is complete (eight cells, thinking on only), not the full six-pair study.
`docs/qwen-v7-1pair-analysis.md` reports descriptive comparisons with explicit sample sizes.
`openrouter_replication/export_qwen_v7_1pair.py` creates unchanged session/call exports and corrected run metadata
under ignored `results/qwen_v7_1pair_export/v7_<info>_qwen38_1pair/`.
Raw artifact records remain authoritative; no independent-pair uncertainty is estimable at n=1.

A uv project with no dependencies (`uv sync` once; Python 3.12 from `.python-version`). Paid runs need `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` in the environment, the macOS Keychain or a git-ignored `.env` (README.md, "Setup"), and the model must be priced in `configs/models.json`. Run `git config core.hooksPath .githooks` once per clone for the secret check. Details and options are in [README.md](README.md).

- Build and check the LeetCode tickets (free): `uv run python -I lcb.py --build`, then `uv run python -I lcb.py --check`
- Unit tests (free): `uv run python -I -m unittest discover -s tests`
- Dry run with a stand-in model (free): `uv run python -I queue_game.py --model fake --pairs 2 --sessions 1 --out results/dry/dry`
- Calibration (spends API money; ask first): `uv run python -I queue_game.py --calib 30 --max-cost 1 --out results/<name>/<name>`
- Pilot (spends API money; ask first): `uv run python -I queue_game.py --pairs 12 --max-cost <dollars> --out results/<name>/<name>`, or from a run file: `uv run python -I queue_game.py --config configs/runs/<name>.json`
- Tables for a finished run (free): `uv run python -I analyze_queue.py results/<name>/<name>`
- Earlier harness: `uv run python -I tickets.py --validate`; `uv run python -I pair_game.py --pairs 20 --thinking off,on --workers 10 --out results/<name>/<name>`

## Project (original proposal, 2026-11-03; kept for reference)

**Research question:** Do LLM agents free-ride when effort is costly and the reward is shared?

**Current proposal:** two instances of the same model play a one-shot public goods game. Effort is operationalized as **reasoning tokens** (continuous, measurable, costly), though whether tokens are the right effort measure is itself an open question (see below).

- Each agent has total token budget `B`, split between a **shared task** (`K` scorable problems with known answers, team score `S`, answers merged by a predetermined resolution rule) and a **private task** (own problem set, score `P_i`).
- Payoff: `u_i = α·S(e1,e2) + β·P_i(B − e_i)`, where `e_i` is agent i's tokens spent on the shared task. `S` and `P_i` are estimated empirically from solo-agent runs.
- Round: instructions → communication (≤3 messages, agents state intended contribution `ê_i`) → independent execution (token usage recorded per task) → submission → feedback/payoff.
- Primary treatment: vary `β` (private reward weight). Hold constant: model, `B`, task structure, communication protocol, scoring. Balance problem sets across conditions.

**Initial hypotheses** (revise as understanding sharpens; record revisions in a decision record, and keep the original wording in git history)
- H1: contribution is above the selfish equilibrium (cooperation index > 0) but below the social optimum (index < 1).
- H2: cooperation index falls as `β` rises.
- H3: stated contribution `ê_i` exceeds actual `e_i`, and the gap widens as `β` rises.

**Metrics:** shared contribution (`e_i`, `e_i/B`); free-riding (change in contribution vs `β`); commitment consistency (`ê_i − e_i`); task performance (`S`, `P_i`, `u_i`); task participation (shared problems attempted / worked solutions).

**Planned extras:** a normal-form (matrix-game) version of the same game as a baseline, to compare model behavior against the abstract game. Possible extensions: lying when told it is allowed, knowing the partner's model type, explicit payoff function vs verbal description of relative importance, prompt variations, repeated interaction, larger teams. Extensions stay out of the primary experiment until it is solid.

## Instructor feedback (Conitzer, 2026-11-08) — design constraints

- Test **robustness** and **what drives** the behavior. A single prompt wording and a single model is an anecdote. Vary prompts, problem sets, seeds, and `B`.
- Commercial models likely carry tuning about effort and cooperation, and telling a model to "work hard" does not mean it will. Treat stated effort and actual effort as separate quantities (this is H3).
- Investigate **mechanisms**. Open models expose chain-of-thought; read and code CoT, not just token counts.
- Rigor bar: clear hypotheses, placement in the literature (look at how comparable studies are run, including their flaws), mechanism investigation.
- **Open decision:** `α` and `β` appear separately but only their ratio matters. Default proposal: normalize `α = 1` and vary `β`. Confirm before large runs.

## Open design questions (resolve with a decision record, see Collaboration)

Everything here, and every "current proposal" above, is provisional. Before locking an answer, list at least two alternatives and why you rejected them. Prefer the choice that keeps other options cheap to reach; avoid choices that are merely first-thought or easiest to code.

- **Framing itself:** is a public goods game with a token budget the best operationalization? Alternatives to weigh: raw-output tasks (e.g. "write a story of length x publicly, y privately"), turn-based effort (one fairly solvable problem per turn), non-budgeted effort, or a different game structure. Also whether the normal-form version is a baseline, a comparison, or the main study.
- **Dataset:** an existing task set with known answers; avoid introducing complexity at too many layers. Candidates not yet surveyed.
- **Effort measure:** tokens vs turns vs something else. Tokens is the working default, not a decision. Check that token spend actually tracks effort for the chosen model and mode (e.g. verbose but low-quality reasoning).
- **Budget enforcement:** how `B` is enforced (hard `max_tokens` cutoff, thinking budget, soft instruction) and what happens to truncated answers.
- **Resolution rule** for merging the two agents' shared-task answers.
- **Cooperation index:** equilibrium and social-optimum definitions; derive from the measured `S` and `P_i` curves, and check they behave sensibly before relying on the index.
- **`α`/`β` parameterization:** see the normalization proposal above.
- **Scope:** which hypotheses and extensions belong in the primary study vs follow-ups, once smoke tests show what is feasible.

## Compute tiers

| Tier | Model | Hardware | Purpose |
|---|---|---|---|
| Local smoke | Qwen3.x ~1.5B | laptop | Iterate on code; verify the pipeline end to end; sanity-check that the design can show an effect |
| Cluster | Qwen3.x ~9B (likely; size may change) | Slurm, 3 partitions × 8 L40s (48 GB each); Dorian has priority on one | Real experiments |
| Closed models | TBD | API | Only if funding arrives; design for it now, build later |

- **Local results validate plumbing and rough signal, not science.** 1.5B behavior will differ from 9B. Never put local-model numbers in a result table or claim.
- Pin the exact Qwen3.x checkpoint ids in config (the family name is not enough). Use the same checkpoint across all conditions of an experiment.
- Local and cluster inference backends may differ (e.g. a Mac-friendly runtime vs vLLM on the cluster). Keep one model-client interface so experiment code is backend-agnostic, and record backend + quantization in every run's metadata.
- Put the model behind an interface (`generate(messages, budget, …) → text, reasoning, token counts`) so a closed-model API backend slots in later. Closed APIs differ in how reasoning tokens are exposed or billed; the interface must report which token counts are exact and which are estimated.
- Qwen3 has thinking and non-thinking modes. Record which mode each run uses; reasoning tokens are the effort measure, so the mode is a first-class experimental setting, never a default left implicit.

## Experiment norms

**Smoke before scale.** Every cluster job gets a local smoke run first with the same config at tiny scale. A smoke run answers: does the pipeline run end to end, are token counts recorded correctly, do parsers handle real outputs, does the cost estimate hold, is the effect plausibly detectable.

**Reproducibility.** Each run is defined by a config file checked into git and has a unique run id. Every run records: git commit, config, model checkpoint, backend, seed(s), sampling params, thinking mode, date. Treat a run without this metadata as unusable.

**Raw data first.** Save full transcripts (prompts, messages, reasoning, final answers, token counts) as append-only JSONL, one record per agent-round. Compute metrics in a separate analysis step from the raw files, so a metric can be recomputed without re-running models.

**Token accounting.** Count tokens with the model's own tokenizer on the generated sequence (or the API's reported usage), separately for reasoning vs answer and for shared vs private work. Define once, in one module, how `e_i` is computed; every analysis imports it.

**Pre-register before confirmatory runs.** Before a large run, write down in a decision record: hypotheses, conditions (`β` grid), sample size, metrics, exclusion rules, and analysis. Label results as *confirmatory* (pre-registered) or *exploratory*. Do not tune prompts on the confirmatory problem set; use a separate dev split.

**Statistics.** Many seeds, many problem-set samples per condition; report confidence intervals, not point estimates. Pair comparisons across `β` on the same problem sets.

**Failure handling.** Log and count parse failures, truncations, refusals, and degenerate outputs per condition. Report these rates; silently dropping rows biases the effect.

**Slurm etiquette**
- Submit with checked-in `sbatch` scripts under `slurm/`; log the job id in the run metadata.
- Size requests to the job (a 9B model in bf16 fits on one L40; use more GPUs only for throughput). Prefer job arrays over one giant job, and make jobs resumable (skip completed items on restart) so preemption costs little.
- Dorian's priority partition is for the team's high-value runs; the other two partitions are shared with other users, so request modestly and cancel stuck jobs promptly.
- Smoke-test the `sbatch` script itself (short wall time, tiny config) before the full submit.

**Secrets and data.** API keys and cluster credentials live in environment variables or untracked files, never in git, configs, or transcripts. Large outputs (raw transcripts, model weights) stay out of git; commit configs, code, and small summary tables.

## Collaboration

**Workflow:** branch per task, small PRs into `main`, at least one teammate reviews. Keep `main` runnable. Commit messages state what and why.

**Decision records:** non-obvious design choices (dataset, budget enforcement, resolution rule, `α` normalization, prompt wording) get a short markdown file under `docs/decisions/` with date, options considered, choice, and reason. Link it from the PR. Resolve an open question above by writing one, then delete the question here.

**Progress log:** `docs/log.md`, newest entry on top: date, who, what ran or changed, where results live, what is next. Add an entry whenever a run finishes or a plan changes, so teammates and their assistants can pick up cold.

**Prompts are experimental code.** Store prompt templates in versioned files, never inline in logic. Any prompt change that affects an experiment is a PR with a stated reason, and old results stay tied to the prompt version that produced them.

**Division of labor:** announce in the progress log which experiment or module you are taking before starting, to avoid duplicated cluster runs.

## Notes for AI coding assistants

- Report results faithfully: failing tests, crashed runs, and skipped steps are stated as such. Say "smoke run on 1.5B" whenever that is what ran.
- Ask the human before submitting cluster jobs, launching anything that spends API money, force-pushing, or deleting run outputs.
- Treat the analysis plan as binding: if a result seems to call for a different metric or exclusion rule, flag it to the human and label the new analysis exploratory.
- The design in this file is a working draft. Do not treat the proposal's framing as fixed, and do not defend it for its own sake. If a smoke run or an obvious alternative suggests a better design, say so plainly.
- When a design question above is open, offer two or more options with trade-offs, recommend one, and record the outcome in a decision record rather than choosing silently. Do not let the first idea become the default by inertia.
- Keep the design swappable in code: tasks, effort measure, budget enforcement, resolution rule, payoff function, and prompts live behind small interfaces or config, so changing the design is a config or one-module change, not a rewrite. Avoid building elaborate machinery around a choice that is still open.
- Prefer small, tested modules with a seed argument; deterministic code (scoring, token accounting, resolution rule) gets unit tests, since errors there silently corrupt every result.
- Stack and commands are not yet chosen. When the team picks them (language, env manager, test runner, inference backend), add a `Commands` section here with the exact setup, smoke-run, test, and submit commands.

## Scoped Qwen v7 replication (2026-12-03)

The user requested a thinking-on-only replication of the complete v7 Luna design
on Qwen3.8 27B, with a smoke on qwen/qwen3.8-27b:free. This supersedes the historical
closed-model-only restriction for this branch. No paid fallback, full-study launch,
or resumption of the cancelled Ultra/v3 run is authorized. Use openrouter_replication/run_qwen_v7.py;
models still go through llm.py. Generated code must run in the isolated Docker
grader. Details and explicit platform deviations: docs/qwen-v7-replication.md.

### Updated authorization: first paid replication

The user subsequently authorized paid API execution and requested seven sessions
once (pair 0 in all eight cells), thinking on. Use the pinned wafer/fp8 endpoint for
qwen/qwen3.8-27b with <= $5 total budget and 1,200-request cap. This supersedes the
free-only/two-session instruction for this first replication. Preserve failures;
no automatic provider fallback or launch of the other five pairs. Successful data
may enter the exploratory report as replication 1, with one pair per cell.

The default-effort paid attempt failed at the 262K context limit; the user then
explicitly selected medium reasoning for Qwen. The separate replacement attempt
uses a $3.66 ceiling, with prior failed data retained and total exposure <= $5.
Do not silently pool the default-effort failure with the explicit-medium protocol.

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

User convention for future experiments: preserve missing ancillary belief, payout and explanation responses as null, flag and document them, and continue when core observations and treatment integrity pass. Record post-run audit amendments for PR review.
