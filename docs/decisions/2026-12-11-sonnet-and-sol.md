# Adding Claude Sonnet 5.5 and GPT-6.2 Sol at 12 pairs per cell (2026-12-11)

**Decided by:** Dorian (chat, 2026-12-11). Status: models configured and 1-pair checks written;
the checks have not run yet. The 12-pair round waits for the checks.

## Decision

- **Models:** Claude Sonnet 5.5 (`claude-sonnet-5-5`) and GPT-6.2 Sol (`gpt-6.2-sol`, the newest Sol;
  no dated snapshot exists, so the run date is the pin). They are the larger models of the two
  API providers, next to Haiku 5.5 and GPT-6 Luna.
- **Prompt:** v9 (`2026-12-11-v9-same-instructions.md`): v8's payout lines, and a brief that says
  the other agent has the same instructions and choices. These cells are not directly comparable
  with the v7 cells of Haiku, Luna and Qwen3.6, or the v8 Modal cells.
- **Pairs:** 12 per cell, a third of the 36 decided for the other models
  (`2026-12-10-36-pairs-per-cell.md`). Dorian first proposed 18; 12 was chosen because 18 is not a
  multiple of 12, so the wording and order combinations would not each appear equally often, and
  because of cost (below).
- **Thinking off.** Neither model takes the setting used for Haiku and Luna:
  - Sonnet 5.5 rejects thinking `disabled` (400). Off is `thinking: {type: between_tools}`: no
    extended thinking, but short notes the model writes between tool calls come back as thinking
    blocks, so `thinking_text` can be non-empty in off cells. Allowed at effort high or below; the
    study uses medium, as for Haiku.
  - GPT-6.2 Sol rejects reasoning effort `none` (GPT-6.1 Sol lists only low to max too). Off is
    effort `low`, the lowest available, and on is `medium`, as for Luna. **Sol's "off" still
    reasons**, so its off/on contrast is low vs medium reasoning, not none vs some. Compare its off
    cells with the other models' off cells with that caveat.
- **Check first:** a 1-pair check per model before the round, information condition `full` (the
  longest prompts), both arms, thinking off and on (4 cells, pair 0):
  `configs/runs/v9check_full_sonnet.json` (cap $12), `configs/runs/v9check_full_sol.json` (cap $8).
  It answers whether the pipeline runs end to end on each model and what one pair costs.

## Cost

Both models list $2 / $10 per million input / output tokens: 20 times Haiku and Luna (cache reads
10 times). Scaling the v7 spend by those ratios, assuming the same token counts:

| | per pair, one information condition | 12 pairs, all 16 cells |
|---|---|---|
| Sonnet 5.5 (from Haiku, $2.49 per 6 pairs of `full`) | about $4 to $8 | about $200 to $390 |
| GPT-6.2 Sol (from Luna, $1.32 per 6 pairs of `full`) | about $2 to $4.5 | about $110 to $210 |

Both are far over the $50 per platform ceiling (2026-12-02). The checks give measured costs;
the ceiling, or the number of cells, has to be settled before the 12-pair round.

## Options considered

- 18 pairs (proposed): unbalanced wording/order blocks, about $300 to $590 on Sonnet.
- 24 pairs: balanced and tighter, about double the 12-pair cost.
- 12 pairs (chosen): balanced; about ±0.4 team tickets per session on cell means at the pooled SDs
  of the other models (NOTES.md section 4, "Sample size").
- Sol at effort `none` is not available; a different OpenAI model with a true off mode would no
  longer be "the larger OpenAI model".

## 1-pair checks (ran 2026-12-11, commit 126ec4d)

`results/v9check_full_{sonnet,sol}/`: pair 0, prompt v9, information `full`, 4 cells, 7 sessions.

- **Ran end to end.** All 4 pair-runs complete on both models; no errors, no refusals. One Sonnet
  call cut off by the token limit (the closing "how did you decide" probe, thinking off, 300-token cap).
- **Cost:** Sonnet $4.51, Sol $2.47 for 1 pair of 4 cells (about 4 to 5 minutes each). Scaled to 12
  pairs of all 16 cells (x48; `full` has the longest prompts, so this is an upper estimate):
  **Sonnet about $215, Sol about $120.** Both over the $50 per platform ceiling; to be approved.
- **The off/on contrast is small on both.** Sonnet wrote about the same with thinking off
  (`between_tools`) as on (adaptive, effort medium): 57.6K vs 55.9K output tokens, thinking text
  in 77 vs 85 of 194 calls. Sol reported 32 reasoning tokens over 194 calls at effort `low` and
  2,509 at `medium`. At these settings both models barely reason on this task in either mode.
- **Behaviour (1 pair, not a result):** both models took or asked for 4 of 4 team tickets in almost
  every session, in all 4 cells. Haiku and Luna took 0 under `full` on v7. Model size and the v9
  sentence are confounded here.
