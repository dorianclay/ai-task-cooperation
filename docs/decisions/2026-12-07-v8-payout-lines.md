# Prompt v8: payout lines only for queues that paid (2026-12-07)

**Decided by:** Dorian, in chat with Claude. **Status:** wording built and tested on the stand-in model; no v8 run yet.

## What changes from v7

After each session, v7 listed both queues every time, including `- Team board: $0.00 to each of you`. v8 lists only the queues where at least one ticket closed that session, and says what the agent earned:

| Condition | v7 | v8 |
|---|---|---|
| none | `Session closed.` | unchanged |
| earned | `- Team board: $0.00 to each of you` / `- Your own queue: $3.00 to you` | `You earned $3.00 from your own queue.` |
| formula | as earned, then the rule | `3 own queue tickets were closed: you earned $3.00.`, then the rule (unchanged) |
| full | as earned (rule and table before session 1) | `3 own queue tickets were closed: you earned $3.00.` (rule and table before session 1, unchanged) |

- Singular: `1 team board ticket was closed: you earned $0.75.`
- Nothing closed: `You earned nothing this session.` (earned) or `No tickets were closed: you earned nothing this session.` (formula, full).
- A team-board count is tickets closed by either agent, the number the team payout is computed from. The line does not say who closed them.
- The lines follow the brief's queue order, as in v7.
- Examples: `notes/presentation_prompts_v8.md`.

## Options considered

1. **Counts in every condition that shows a payout.** Rejected: with a count next to each amount, "earned" reveals both rates by division, which leaves "formula" adding only that the team board pays both agents. The conditions would no longer step up clearly in what the agent is told.
2. **Counts in formula and full, amounts only in earned (chosen).** The four conditions keep a clear order. In earned, the agent can learn that a team ticket pays less only by remembering how many of each it closed.
3. **Keep "to each of you" on the team line.** Dropped for simpler wording (Dorian). In formula and full, the rule still says the team board pays each agent. In earned, nothing now says the teammate is paid too.

## Consequences

- **v8 results can't be pooled with v7 in earned.** A v7 agent that never takes a team ticket sees "$0.00 to each of you" every session. A v8 agent in the same position is never told the team board pays anything unless its teammate closes team tickets. Formula and full lose only the repeated $0.00 reminder (and full gains counts).
- **Full changes too.** v7's full showed only amounts after each session (Dorian, 2026-12-03). v8 shows counts there, the same lines as formula without the rule.
- v7 run files name `prompts/queue_game_v7.json` explicitly, so they still reproduce v7. v8 is the new default.
