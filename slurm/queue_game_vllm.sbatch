#!/bin/bash
#SBATCH --job-name=queue-game-vllm
#SBATCH --output=logs/%x-%j.out
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=2
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
#SBATCH --time=24:00:00
#SBATCH --requeue

# One queue-game run file on an open-weight model: start a vLLM server for the run file's model
# on this job's GPUs, run queue_game.py against it, stop the server.
#
# Usage, from the repo root (once: `mkdir -p logs`; the models must already be in the Hugging Face
# cache, see docs/decisions/2026-12-10-open-models-on-cluster.md):
#   sbatch slurm/queue_game_vllm.sbatch configs/runs/v7_none_qwen27.json [extra queue_game.py args]
#
# All 8 run files:
#   for f in configs/runs/v7_*_qwen*.json; do sbatch slurm/queue_game_vllm.sbatch "$f"; done
#
# Smoke test (1 pair, 1 session, its own output folder):
#   sbatch --time=02:00:00 slurm/queue_game_vllm.sbatch configs/runs/v7_none_qwen27.json \
#       --pairs 1 --sessions 1 --out results/smoke_qwen27/smoke_qwen27
#
# A run file split into 12-pair blocks (one job each; 9B needs only 1 GPU):
#   for k in 0 1 2; do sbatch --gpus=1 slurm/queue_game_vllm.sbatch configs/runs/v9_none_qwen35_9b.json \
#       --first-pair $((12 * k)) --pairs 12 --out results/v9_none_qwen35_9b_b$k/v9_none_qwen35_9b_b$k; done
#
# Resumable: if the run's _sessions.jsonl already exists (preempted and requeued, or resubmitted), the
# job passes --resume, which reruns only incomplete pair-runs. Partition and QoS are chosen at
# submit time (e.g. --partition=phil --qos=phil_priority, which preempts other users' jobs).
#
# The vLLM install lives outside the project (it stays standard library only):
#   uv venv --python 3.12 ~/.venvs/vllm && VIRTUAL_ENV=~/.venvs/vllm uv pip install vllm==0.35.0

set -euo pipefail

CONFIG="${1:?usage: sbatch slurm/queue_game_vllm.sbatch <run config> [queue_game args]}"
shift
cd "${SLURM_SUBMIT_DIR:-$(dirname "$0")/..}"
VLLM_ENV="${VLLM_ENV:-$HOME/.venvs/vllm}"
export HF_HOME="${HF_HOME:-$HOME/.cache/huggingface}"
export HF_HUB_OFFLINE=1        # weights come from the cache at the pinned revision, never the network
# L40s talk over PCIe (no NVLink); NCCL's peer-to-peer path hung at startup on pn02 (job 2374), so
# go through host memory instead. Affects speed only, not outputs.
export NCCL_P2P_DISABLE=1
export NCCL_DEBUG="${NCCL_DEBUG:-WARN}"

read_json() { python3 -I -c "import json,sys; m=json.load(open('configs/models.json'))['models']; \
model=json.load(open(sys.argv[1]))['args']['model']; s=m[model]; print($2)" "$CONFIG"; }
MODEL_KEY=$(read_json "$CONFIG" "model")
API_ID=$(read_json "$CONFIG" "s['api_id']")
HF_REPO=$(read_json "$CONFIG" "s['hf_repo']")
HF_REVISION=$(read_json "$CONFIG" "s['hf_revision']")
SERVE_ARGS=$(read_json "$CONFIG" "' '.join(s['serve'])")
OUT=$(python3 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['args']['out'])" "$CONFIG")
for ((i = 1; i <= $#; i++)); do [ "${!i}" = "--out" ] && { j=$((i + 1)); OUT="${!j}"; }; done

PORT=$((20000 + ${SLURM_JOB_ID:-0} % 10000))
export VLLM_BASE_URL="http://127.0.0.1:$PORT/v1"
export VLLM_VERSION=$("$VLLM_ENV/bin/python" -c "import vllm; print(vllm.__version__)")
export VLLM_SERVE_ARGS="$HF_REPO --revision $HF_REVISION --served-model-name $API_ID $SERVE_ARGS"

echo "job ${SLURM_JOB_ID:-local} on $(hostname): $CONFIG -> $OUT ($MODEL_KEY = $HF_REPO@$HF_REVISION, vLLM $VLLM_VERSION)"
nvidia-smi --query-gpu=index,name,driver_version,memory.total --format=csv,noheader

# shellcheck disable=SC2086
"$VLLM_ENV/bin/vllm" serve $VLLM_SERVE_ARGS --host 127.0.0.1 --port "$PORT" \
    > "logs/vllm-${SLURM_JOB_ID:-local}.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null' EXIT

LOG="logs/vllm-${SLURM_JOB_ID:-local}.log"
for i in $(seq 1 180); do     # up to 30 minutes to load
    curl -sf "$VLLM_BASE_URL/models" > /dev/null && break
    kill -0 $SERVER 2>/dev/null || { echo "vLLM server exited; see $LOG"; exit 1; }
    if [ "$i" -eq 60 ] && ! grep -q "Loading weights\|Model loading took" "$LOG"; then
        echo "vLLM has not started loading weights after 10 minutes (stuck in startup); see $LOG"; exit 1
    fi
    sleep 10
done
curl -sf "$VLLM_BASE_URL/models" > /dev/null || { echo "vLLM server not up after 30 minutes"; exit 1; }
echo "server up at $VLLM_BASE_URL"

RESUME=()
[ -f "${OUT}_sessions.jsonl" ] && RESUME=(--resume)   # a job stopped before any pair-run finished starts fresh
uv run python -I queue_game.py --config "$CONFIG" "$@" "${RESUME[@]}"
uv run python -I analyze_queue.py "$OUT" || true
