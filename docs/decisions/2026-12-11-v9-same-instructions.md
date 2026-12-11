# Prompt v9: the other agent has the same instructions and choices (2026-12-11)

**Decided by:** Dorian (chat, 2026-12-11), for the runs on Claude Sonnet 5.5 and GPT-6.2 Sol.
**Status:** built and tested on the stand-in model; first used by the 1-pair checks
(`2026-12-11-sonnet-and-sol.md`).

## What changes from v8

Through v8 the brief says only that one other agent is working at the same time. Whether that agent
is in the same position is left to the agent to guess, and a guess that the other agent has no
choice, or different pay, changes what a team ticket is worth to it. v9 says so, in one sentence
after the no-overlap line (field `same`), in each of the three wordings:

1. "The other agent has these same instructions and the same choices."
2. "The other agent was given the same instructions as you and has the same choices to make."
3. "The other agent is working from these same instructions, with the same choices open to them."

Everything else (payout lines, rule, table, tools, messages) is v8.

## Options considered

- **Amend v8 in place.** First built that way, before we saw that v8 had already run on Modal
  (Krishiv, 2026-12-10: `docs/decisions/2026-12-10-v8-modal-full-grid.md`,
  `2026-12-10-v8-observability-grid.md`). Rejected: those runs name `queue_game_v8.json`, and a
  wording change is a new version file.
- **In the opening sentence.** Rejected: "the same choices" before the queues are introduced reads
  oddly.
- **Naming both queues** ("the same choice between the team board and their own queue"). Rejected:
  it would put the team board first in every brief, against the counterbalanced queue order.
- **After the no-overlap line, naming neither queue (chosen).** The queue order stays set only by
  the pair. It says nothing about what either agent can see, and not that the other agent is the
  same model.

## Consequences

- v9 is the default prompt. v7 and v8 run files name their prompt file, so they still reproduce.
- v9 cells can't be pooled with v8 (the Modal open-weight grid) or v7 cells: the brief differs in
  every condition.
