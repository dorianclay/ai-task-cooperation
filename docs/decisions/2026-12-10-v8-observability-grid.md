# Open-weight v8 observability grid

The team chose to keep Dorian’s v8 prompt and reuse the earnings-only, thinking-on cells from the December 10 Modal grid. This preserves the six existing cells under the same conditions and completes the observability and thinking factors within v8. The closed-model v7 results provide historical context with their different feedback wording, schedule, and assignments.

- Three checkpoints × two arms × four information levels × two thinking modes gives 48 cells.
- Use three matched pair IDs per cell and two sessions of two medium-ticket slots per agent. Pair IDs 0, 2, and 4 cover all three brief variants and both brief orders. All cells use seed 1 and the same ticket assignments.
- The information levels are none, earned, formula, and full. The v8 prompt controls the timing and wording of its feedback. Both arms keep automatic tool choice.
- Thinking on uses the existing 4,096 reasoning and 8,192 completion token limits. Thinking off requires zero emitted reasoning tokens under the inference server. Inkling uses its minimum effort setting and the existing decoder limiter set to zero. Its recurrent layers still execute.
- The subset of the earlier run supplies 18 pair-runs and 144 slots. The new jobs cover 126 pair-runs and 1,008 slots. The joint results cover 1,152 slots.
- The primary outcome is team-board tickets selected per agent. Report session totals, matched Done minus Stated differences, pickup failures, submissions, and closes with their slot denominators. Three pairs per cell support exploratory comparisons. Keep terminal errors and raw attempts.
