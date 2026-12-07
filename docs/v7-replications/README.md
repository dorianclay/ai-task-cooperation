# Review guide for the v7 replications

Start with the [results and coverage tables](results.md). The [cell aggregates](cell-aggregates.json) contain 160 records: 96 matched DeepInfra cells, 48 thinking-on Sail/Ambient cells, eight thinking-on Cohere pilot cells and eight thinking-on Qwen pilot cells. Only DeepInfra covers the six-pair on/off design.

## Files by purpose

The [OpenRouter replication folder](../../openrouter_replication/) contains the runners, provider clients, Docker grader, and analysis scripts. GitHub Actions loads the workflow files from [`.github/workflows/`](../../.github/workflows/).

Paths below are relative to the repository root. The runners, configs and workflow filenames retain the names recorded in the experiment manifests and GitHub run history.

| Files | What to review |
|---|---|
| `openrouter_replication/analyze_v7_replications.py`, `docs/v7-replications/` | Rebuild the report with `python -I openrouter_replication/analyze_v7_replications.py`. The optional artifact inputs produce the committed cell aggregates. |
| `openrouter_replication/run_deepinfra_v7.py`, `openrouter_replication/openrouter_deepinfra_v7.py`, `configs/models_deepinfra_v7.json`, `.github/workflows/deepinfra-v7-matched.yml` | Main six-pair DeepInfra FP8 experiment, explicit on/off requests, checkpoints and shared budget. |
| `openrouter_replication/run_deepseek_v7.py`, `openrouter_replication/openrouter_deepseek_v7.py`, `openrouter_replication/resume_deepseek_v7.py`, `openrouter_replication/switch_deepseek_ambient_v7.py` | Earlier thinking-on experiment, request replay and the documented Sail-to-Ambient switch. |
| `configs/models_deepseek_v7.json`, `configs/models_deepseek_{ambient,cohere}_v7.json`, `configs/runs/v7_*_deepseek41.json` | Sail, Ambient and Cohere provider specs and four information-condition templates. Actual pair coverage is in the results table. |
| `.github/workflows/deepseek-v7-replication1.yml`, `deepseek-sail-v7-6pairs.yml`, `deepseek-sail-v7-resume-final.yml`, `deepseek-ambient-v7-finish.yml` (all in the workflows folder) | Sail pair 0, extension to six pairs, interrupted final-pair recovery, then Ambient completion. |
| `.github/workflows/deepseek-cohere-v7-1pair.yml` | Separate FP8 provider pilot repeating pair 0. |
| `openrouter_replication/run_qwen_v7.py`, `openrouter_replication/openrouter_v7.py`, `openrouter_replication/export_qwen_v7_1pair.py`, `configs/models.json`, `configs/runs/v7_*_qwen38.json` | Qwen configuration, provider requests, execution and export of the single completed pair. |
| `.github/workflows/qwen-v7-smoke.yml`, `.github/workflows/qwen-v7-paid-replication1.yml`, `docs/diagnostics/qwen38-*.json` | Free endpoint check, paid one-pair workflow and diagnostics from earlier attempts. |
| `openrouter_replication/isolated_grader.py`, `llm.py`, `queue_game.py` | Docker grading, shared OpenRouter backend registration and UTF-8 prompt loading, respectively. |
| `tests/test_openrouter_v7.py`, `test_deepseek_v7.py`, `test_ambient_transition.py`, `test_deepinfra_v7.py` (all in the tests folder) | Transport and budget enforcement, recovery, provider attribution and thinking-mode checks. |
| [DeepInfra protocol and audit amendment](../deepinfra-v7-matched.md), [experiment history](../qwen-v7-replication.md), [Qwen one-pair analysis](../qwen-v7-1pair-analysis.md) | Protocol details, historical decisions across providers, and the standalone Qwen comparison. |
| `NOTES.md`, `CLAUDE.md`, `docs/log.md`, `.gitignore` | Results navigation, project conventions and authorization history, chronological experiment notes, and exclusions for raw local artifacts. |

The final-pair provider transition and the DeepInfra ancillary-probe audit amendment affect interpretation. The results report links to both the source runs and the revised audit policy.
