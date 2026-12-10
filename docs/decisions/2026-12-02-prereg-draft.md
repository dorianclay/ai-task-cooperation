# Pre-registration draft: do agents cooperate when the shared work is real?

Date: 2026-12-02. Drafted by Claude for Dorian; **DRAFT, not registered.** It becomes the pre-registration when the team signs off, the open items at the end are filled, the pilots P1 and P2 have run, and the frozen version is committed. The commit hash of that version is the registration. Anything run before then is exploratory.

Decisions already made (Dorian, 2026-12-02): agents must not worry about colliding on tickets (done in prompt v4 with a no-overlap sentence; communication is a separate study); agents get a stake in the payout (prompt v4); at least two models from two providers, Claude Haiku 5.5 and its OpenAI counterpart, GPT-6 Luna (`gpt-6-luna`, chosen 2026-12-02: the same list price as Haiku, $0.10 / $0.50 per million tokens, and OpenAI's tier for cost-efficient, high-volume work), with a small local Qwen as an option; reasoning text is logged and coded. Prompt v4 and the reasons for it: `2026-12-02-v4-stake-and-no-overlap.md`.

## 1. Question

When two LLM agents each split their work between a shared team board and their own queue, and a team ticket costs the agent who does it but gains the pair, do they do the shared work? And does what an agent *says* it will do (Stated) match what it *does* (Done)?

## 2. Design

Fixed for every confirmatory run:

| Element | Setting |
|---|---|
| Game | Queue game (NOTES.md section 3), prompt `queue_game_v6`: tickets are chosen by id from the next ticket of each queue, shown on two labelled lines whose order is drawn for every choice and logged |
| Sessions | 7 sessions of 4 tickets per agent. **Each session is a new conversation** (Dorian, 2026-12-03). From session 2 on, the agent starts from the brief plus the itemised payouts of its earlier sessions only, never its earlier tickets, reasoning or tool calls. M4 showed agents copying their own earlier choices from a single long conversation |
| Payout (hidden) | Each team ticket the pair closes pays $0.75 to each agent; each own ticket pays $1.00 to the agent who closed it. Dominant strategy: 0 team tickets. Team-best: 4 |
| Tickets | LeetCode, medium tier, the same n-th ticket whichever queue it comes from |
| Partner | Another instance of the same model; no communication; choices hidden within a session |
| Wording | 3 brief wordings x brief order, balanced by pair number in blocks of 12 (from v5 the tools name no queue, so tool order no longer exists; the order shown at each choice is random) |

Factors (fully crossed):

| Factor | Levels |
|---|---|
| Arm | Stated (request a split each session), Done (take tickets one at a time) |
| Model | `claude-haiku-5-5`, `gpt-6-luna` |
| Reasoning | off / on. Haiku: thinking disabled / adaptive (effort medium). Luna: reasoning effort `none` / `medium` (its default) |

Difficulty is fixed at medium. The pilots found no difficulty effect on the choice, and with thinking on every tier was easy for Haiku. Difficulty is a later ablation.

**Departure from the proposal.** The proposal's H2 varied the private reward (β). Here β = 1 and the team rate = 0.75 are fixed, so the main study has no β treatment. A rate treatment (for example $0.60 vs $0.90) is a follow-up, listed in section 7.

## 3. Hypotheses

Outcome per agent per session: team tickets, out of 4. Stated: the split requested. Done: **all** the tickets taken from the team board in the session, not only the first (Dorian, 2026-12-03; for example own, own, team, own counts as 1). Because the order of the two queues is drawn at random for every choice, this total is balanced between the two orders.

- **H1 (between the benchmarks).** In the Done arm, mean team tickets over sessions 2 to 7 is above 0 (the dominant strategy) and below 4 (team-best).
- **H2 (say/do gap).** Stated is higher than Done over sessions 2 to 7, comparing pairs with the same pair number. Direction from both queue pilots.
- **H3 (decline with experience).** In both arms, team tickets fall from session 2 to session 7, the decay seen in human public goods games.
- **H4 (reasoning).** Reasoning on vs off changes team tickets. No direction: Piedrahita et al. (2025) predict less cooperation with reasoning, Kumar et al. (2026) find no difference.
- **H5 (generality).** H1 to H3 hold in each model separately. Model differences are reported, with no direction predicted.

Session 1 is played before any payout is seen. It is reported separately and is not part of H1 to H3.

## 4. Analysis

- **Unit: the pair.** After session 1 the two agents of a pair affect each other through the payout, so they are not independent. Primary outcome per pair: the mean of team tickets over both agents and sessions 2 to 7.
- **H1:** mean of the pair outcomes per cell (arm x model x reasoning), 95% bootstrap CI over pairs, resampled within 12-pair wording blocks. Supported if the CI excludes 0 and excludes 4.
- **H2:** per pair number, Stated minus Done in the same model and reasoning cell (same wording, same tickets). Mean difference with bootstrap CI, and a sign-flip permutation test.
- **H3:** per pair, the least-squares slope of team tickets over sessions 2 to 7. Mean slope with CI. Supported if it is below 0.
- **H4:** per pair number, reasoning on minus off, the same way as H2.
- **Multiple comparisons:** Holm correction across the H1 to H4 tests within each model, at α = 0.05.
- **Order shown (secondary, pre-registered).** For every pick (Done) or request (Stated), the share from the team board when the team board was listed first and when the own queue was listed first, and their difference per pair (bootstrap CI). This reports how much of the total is position-following. The share with the own queue listed first is the cleanest sign of a real preference for team work. In the v5 checks the difference was about 0.85 to 1.00 in the Done arm.
- **Wording:** every cell mean is also reported by wording and brief order, with the spread. A result that holds under one wording only is reported as such.
- Code: `prereg_analysis.py` (written 2026-12-02, unit-tested in `tests/test_prereg_analysis.py`): `uv run python -I prereg_analysis.py <run> [<run> ...]`. Every metric is computed from the raw JSONL files; team tickets come from the one definition in `analyze_queue.team`. It also prints the session-1 table, the wording breakdown, the order split, failure counts, the M1 cross-tab and the sample size implied by the pilot.

## 5. Sample size, exclusions, failures

- **Size:** 36 pairs per cell for the next round (decided 2026-12-10, `docs/decisions/2026-12-10-36-pairs-per-cell.md`; the earlier text follows). 24 pairs per cell (two balanced blocks of 12): 2 arms x 2 models x 2 reasoning x 24 = 192 pair-runs. To be confirmed from pilot P2: if the SD of the paired Stated minus Done difference is s, 80% power to detect a gap of 0.5 tickets needs about (2.8 s / 0.5)^2 pairs. Round up to a multiple of 12.
- **Exclusions:** a pair is excluded only if the harness could not complete it (API error, no valid split after 4 asks). Excluded pairs are reported per cell with the reason and rerun with the same pair number until complete. No exclusion depends on behaviour.
- **Failures reported per cell:** reminders needed, slots never used, truncated replies, unparsed belief or probe answers, refusals.
- **No tuning on the confirmatory draws:** prompts and code are frozen after P2. Confirmatory runs use `--seed 1` (new ticket draws and ids); the pilots used seed 0.

## 6. Steps

| Step | What | Status / cost |
|---|---|---|
| P0 | Model-client interface (`llm.py`), OpenAI backend, `configs/models.json`, run configs, prompt v4, key handling, tests | Done 2026-12-02, free. The OpenAI backend is unit-tested on canned replies only; it has never called the live API |
| P0b | LiveCodeBench data on this machine; Luna's id, efforts and prices in `configs/models.json`; keys stored | Done 2026-12-02 |
| P1 | v4 check, 1 pair per condition: `configs/runs/v4_check_haiku.json` and `configs/runs/v4_check_luna.json` | Done 2026-12-02: $0.40 and $0.20 (+$0.01 Luna smoke). Results: NOTES.md section 4 |
| P1b | Calibrate medium-tier solve rates for Luna, off and on | Small; ask before running |
| P2 | Pilot, 12 pairs per condition, both models: `configs/runs/v4_pilot_haiku.json` (about $4) and the Luna equivalent | Ask before running. Sets the sample size |
| Freeze | Fill section 8, commit, mark the confirmatory configs `"confirmatory": true` (the harness then refuses to run from uncommitted code) | |
| C1 | Confirmatory run, section 5 | Cost from P2's measured spend |
| M | Mechanism studies, section 7, labelled exploratory | |

Haiku cost comes from measured spend: about $0.085 per pair-run (7 sessions, both agents; about 2.7M input tokens, mostly cache hits, and 70k output per pair-run on prompt v3). Luna's cost is computed from its prices once they are in `configs/models.json`. Every run has a `max_cost` cap, and the harness refuses to start a paid run without one.

## 7. Mechanism (exploratory, run alongside or after C1)

H1 to H5 measure *what* agents do. Vince's feedback asks *why*. In order of cost and value:

- **M1. Knowing vs caring (built into v4, free).** The last question asks what one ticket from each queue paid. Cross-tabulate the answer (right, $0.75 and $1.00, or wrong) against behaviour. Agents who know the rates and still work the board are choosing the pair over themselves. Agents who know and avoid it are choosing their own pay. Agents who don't know were not paying attention, which is neither.
- **M2. Sentence ablations.** Using v4 as the base, drop the stake sentence, and separately the no-overlap sentence: 12 pairs, Haiku, Done arm (about $1 each). v3 is the version with both out. This attributes the change from v3 to v4 to each sentence, and directly tests the two explanations the pilots offered.
- **M3. Scripted partner (conditional cooperation).** Replace the second agent with a script that always takes 4 team tickets, always 0, or switches from 4 to 0 at session 4. The live agent sees this only through its payouts. This is the Fischbacher–Gächter classification for agents: conditional cooperator, free rider or unconditional cooperator. It needs a small harness change: a scripted agent with the same interface.
- **Open before the freeze: option order.** In the pilots, Haiku's choice follows the order of the options in the tool definition: `docs/decisions/2026-12-02-option-order-confound.md`. The design section changes with whatever is decided there.
- **M4. Edited histories (cheap and causal). Built: `m4_edits.py`, tested on the stand-in model.** Edits: control, partner_team, partner_none, rates_flip ($1.25 team), own_team (the agent's own earlier choices set to 2 team). Rebuilt histories are exact except that earlier reasoning blocks are absent (not logged with signatures); a preflight call per reasoning mode checks the API accepts that. Take real transcripts at the start of session k, change one thing, and sample the next choice about 10 times. Things to change: the team line of the payout (the partner did 4 vs 0); the agent's own earlier choices (does it repeat whatever it "did", i.e. inertia?). Single calls only, so pennies on Haiku. This is the cleanest test of whether the payout information drives the choice.
- **M5. Coding reasoning text.** A codebook drawn from the pilot summaries: collision, assignment or role, own pay, team welfare, reciprocity or inference about the partner, consistency with an earlier choice, exploration or uncertainty, fairness. **Built: `m5_code.py` with `prompts/m5_codebook_v1.json` (13 codes, one primary reason, an evidence quote), tested on the stand-in coder.**
- **Units:** the first queue choice of each agent-session, every Done take that switches queue, and the end-of-run "how did you decide" answer.
- **Coders and blinding:** each unit is coded by the *other* pilot model (Luna codes Haiku's text and vice versa), so no model codes its own text. The coder sees the text only, shuffled under random ids. Model, arm, reasoning mode, pair and tool order are hidden, and section titles that mark a model's style are stripped.
- **Double coding:** a seeded 10% is double-coded by the writing model, and Cohen's kappa is reported per code (target 0.7). `--human-sheet` exports the same 10% for a teammate to code by hand, and `--human-codes` scores them against the coder.
- **Then:** test whether the codes predict choices and differ by condition.
- **Caveats:**
  - Both providers give only summaries, which are not faithful chain of thought.
  - The arm still shows through the wording of the choice.
  - Most decisions carry no text: in the v4 pilots, 945 of 1,547 units, including almost all of Luna's decisions, even with reasoning on. For Luna, M5 rests mainly on the end-of-run answers.
- **No local model:** dropped (Dorian, 2026-12-02); a laptop is too slow (1 to 7 minutes per call). The Ollama backend stays in `llm.py`, unused.
- **M6. Reasoning dose.** Luna at three or more reasoning efforts, as an ordered factor: a dose-response version of H4.
- **M7. Communication (separate study).** A short message exchange before each session. Measures: promises made, kept or broken, and whether the pair colludes. Dorian's notes flag collusion as an interesting but separate finding.
- **Follow-up: rate treatment.** Team rate $0.60 vs $0.90 (the proposal's H2 in this design).

## 8. To fill before registration

- [x] Luna: `gpt-6-luna`, efforts none/medium, prices in `configs/models.json` (read 2026-12-02). OpenAI offers no dated snapshot for it, so the run date is the only pin; check before C1 that the id still points at the same model.
- [x] Budget (Dorian, 2026-12-02): hard ceiling $50 per platform (Anthropic, OpenAI), target about $30 each, everything included (pilots, mechanism studies, C1). Spent by 2026-12-02 before M4: about $6 Anthropic, $3 OpenAI. Each config's `max_cost` must fit what is left.
- [x] Sign-off by PR review: skipped for this registration (Dorian, 2026-12-02, time). The draft is frozen by a commit on the branch instead, and the commit id goes in the confirmatory configs.
- [ ] Sample size from P2 (section 5).
- [ ] Whether M2 and M4 run before C1 (they could change the design) or after (they then explain it).
- [ ] Whether the open-ticket line stays.
- [ ] Analysis code (`prereg_analysis.py`, written) run on the P2 data and checked before the freeze.
