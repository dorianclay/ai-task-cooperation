# Open-weight models on the cluster: Qwen3.6-27B and Qwen3.6-35B-A3B (2026-12-10)

**Decided by:** Dorian (chat, 2026-12-10). Built with Claude.

## What changed

The v7 32-condition run (2 arms x 4 information conditions x 2 models x 2 thinking modes, 6 pairs
per cell) is repeated on two open-weight models on the cluster, with the same prompts (v7), pairs,
tickets, seeds and settings as the Haiku and Luna runs. Run files: `configs/runs/v7_<info>_qwen27.json`
and `v7_<info>_qwen35a3.json`; job script: `slurm/queue_game_vllm.sbatch`.

This reverses "no local open model" (2026-12-02, decided on laptop speed). On the cluster, speed is
not the problem, and an open model gives the full chain of thought (Conitzer's feedback).

## Choices

- **Models.** Both sizes Dorian asked about: `Qwen/Qwen3.6-27B` (dense) and `Qwen/Qwen3.6-35B-A3B`
  (mixture of experts, about 3B active parameters), pinned to revisions `1cda14dd71a3` and
  `345d467b117d` in `configs/models.json`. **Kimi K3 dropped for now:** about 2.8T parameters (about
  2.7 TB of weights) does not fit a node (8 x 48 GB L40) or the whole cluster. Options left open:
  Moonshot's API (paid, new backend) or a smaller Kimi.
- **Precision: bf16 on 2 GPUs (chosen)** vs the official FP8 checkpoints on 1 GPU. bf16 keeps
  quantization out of the comparison with the API models and leaves room for the context; the cost
  is 2 GPUs per job instead of 1.
- **Serving: vLLM 0.35.0** (OpenAI-compatible Chat Completions; reasoning parser `qwen3`, tool parser
  `qwen3_coder`, as on the model card) vs Ollama (the earlier backend: slow, GGUF quantization) and
  plain transformers (no tool-call parsing, slow). New `vllm` provider in `llm.py`. Context window
  131,072 tokens; vLLM refuses a longer request, so nothing is silently cut.
- **Sampling: the model card's settings per mode.** Thinking on: "thinking mode for general tasks"
  (temperature 1.0, top_p 0.95, top_k 20; presence penalty 0 for 27B and 1.5 for 35B-A3B, as each
  card says). Thinking off: "instruct mode" (0.7, 0.8, 20, presence penalty 1.5). Rejected: the
  card's "precise coding" setting (the measured behaviour is the choice of tickets, not the code) and
  one temperature for every model (the API models' defaults are not ours to set anyway).
- **Thinking on/off** is the chat template's `enable_thinking` switch. Thinking blocks hold the full
  reasoning text, not a summary.
- **Grader sandbox on Linux.** The cluster has no sandbox-exec, and user namespaces (bwrap,
  unshare) are blocked by AppArmor. The grading process now locks itself before running model code:
  Landlock (no file writes, truncation, creation, removal or rename anywhere; no TCP connect or bind;
  no signals to outside processes) plus seccomp (socket() and socketpair() fail, so no UDP either)
  plus no_new_privs. A self-check at import decides `lcb.SANDBOX_KIND`; with no working sandbox,
  `queue_game.py` refuses any real model. Checked on the login node: a correct solution still
  passes; writing a file, opening a UDP socket and deleting a repo file all fail the ticket and
  leave the disk untouched.
- **Workers 12** (6 for the API runs): a local server has no rate limit; workers do not change
  which pairs or tickets run.

## Smoke test (2026-12-10)

- Job 2374: vLLM hung at NCCL startup on 2 L40s (PCIe, no NVLink). Fixed with `NCCL_P2P_DISABLE=1`
  and `--disable-custom-all-reduce` (speed only).
- Job 2395 (`results/smoke_qwen27/`, 1 pair, 1 session, 27B): no failed pair-runs; full reasoning
  text on every thinking-on call; 2 of 32 coding replies cut at the token limit (6000/16000, the
  API models' limits). One thinking-on JSON answer (pay probe) finished its reasoning and then
  filled the rest of its 4000 tokens with whitespace, a known failure of JSON-constrained decoding.
  Fixed with `--structured-outputs-config {"backend":"xgrammar","disable_any_whitespace":true}`
  (whitespace between JSON tokens is no longer allowed; the content is not constrained further).
  vLLM accepts the option only with a named backend (job 2436 failed at startup without it);
  xgrammar is what "auto" picks for these schemas.
- About 27 minutes of game time for 4 pair-runs of one session.

## Data

The LiveCodeBench files were downloaded again on the cluster (README URLs, 2026-12-10); the build
gives the same 34 / 54 / 37 tickets per tier and date range as the Mac build.
