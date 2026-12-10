"""Run the v8 smoke config with `modal run --profile doriancl --env main modal_v8_smoke.py`."""

import datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.request import urlopen

import modal


ROOT = Path(__file__).resolve().parent
CONTAINER_ROOT = Path("/experiment")
CONFIG = "configs/runs/v8_modal_smoke_qwen3.json"
MODEL = "qwen3:4b-q4_K_M"
OLLAMA_VERSION = "0.13.5"
TICKETS = "data/livecodebench/leetcode_tickets.jsonl.gz"
SOURCE_FILES = (
    "queue_game.py", "llm.py", "lcb.py", "configs/models.json",
    "prompts/queue_game_v8.json", CONFIG, TICKETS,
)

app = modal.App("cooperative-ai-v8-smoke")
grader_image = modal.Image.debian_slim(python_version="3.12")
image = (
    modal.Image.from_registry(f"ollama/ollama:{OLLAMA_VERSION}", add_python="3.12")
    .env({"OLLAMA_MODELS": "/opt/ollama-models", "OLLAMA_MAX_LOADED_MODELS": "1",
          "OLLAMA_NUM_PARALLEL": "2", "OLLAMA_FLASH_ATTENTION": "1"})
    .run_commands(
        "ollama serve >/tmp/ollama-build.log 2>&1 & "
        "for attempt in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done; "
        f"ollama pull {MODEL}"
    )
    .entrypoint(["/usr/bin/env"])
)
for source in SOURCE_FILES:
    image = image.add_local_file(ROOT / source, str(CONTAINER_ROOT / source))


def grade_in_sandbox(code, ticket):
    import lcb

    # Each submission gets only its own input and a disposable, network-disabled sandbox.
    marker = secrets.token_hex(16)
    payload = json.dumps(dict(code=str(code), func=ticket["func"], tests=ticket["tests"],
                              token=marker, per_test=lcb.PER_TEST_SECONDS))
    sandbox = modal.Sandbox.create(image=grader_image, block_network=True,
                                   cpu=0.5, memory=512, timeout=90)
    try:
        proc = sandbox.exec("python", "-I", "-c", lcb._RUNNER, timeout=60)
        data = payload.encode()
        for start in range(0, len(data), 256 * 1024):
            proc.stdin.write(data[start:start + 256 * 1024])
            proc.stdin.drain()
        proc.stdin.write_eof()
        proc.stdin.drain()
        output = proc.stdout.read()
        return proc.wait() == 0 and output.endswith("\n" + marker)
    finally:
        sandbox.terminate()


@app.function(image=image, gpu="L4", cpu=2, memory=6144, timeout=900, startup_timeout=300)
def run_smoke(commit, dirty):
    os.chdir(CONTAINER_ROOT)
    sys.path.insert(0, str(CONTAINER_ROOT))
    os.environ["OLLAMA_HOST"] = "127.0.0.1:11434"
    os.environ["OLLAMA_HOST_URL"] = "http://127.0.0.1:11434"
    import lcb
    import queue_game

    server = subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError("Ollama exited during startup")
            try:
                with urlopen("http://127.0.0.1:11434/api/version", timeout=2) as response:
                    version = json.load(response)["version"]
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Ollama did not become ready")

        print(f"Starting queue game with {MODEL} on an L4, Ollama {version}", flush=True)
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / "v8_modal_smoke_qwen3"
            with (patch.object(lcb, "grade", grade_in_sandbox),
                  patch.object(queue_game, "git_state", return_value=(commit, dirty)),
                  patch.object(sys, "argv", ["queue_game.py", "--config", CONFIG, "--out", str(prefix)])):
                queue_game.main()

            metadata = prefix.with_name(prefix.name + "_run.json")
            run = json.loads(metadata.read_text())
            run["sandbox"] = "one network-disabled Modal Sandbox per submission"
            with Path(TICKETS).open("rb") as tickets:
                dataset_sha256 = hashlib.file_digest(tickets, "sha256").hexdigest()
            run["modal"] = {"input_id": modal.current_input_id(), "gpu": "L4", "ollama_version": version,
                            "dataset_sha256": dataset_sha256}
            metadata.write_text(json.dumps(run, indent=1) + "\n")
            return {file.name: file.read_bytes() for file in Path(directory).iterdir()}
    finally:
        server.terminate()
        server.wait(timeout=10)


def verify_smoke(out):
    """A completed pair must exercise both session feedback and actual submissions."""
    prefix = out / "v8_modal_smoke_qwen3"
    sessions = [json.loads(row) for row in prefix.with_name(prefix.name + "_sessions.jsonl").read_text().splitlines()]
    calls = [json.loads(row) for row in prefix.with_name(prefix.name + "_calls.jsonl").read_text().splitlines()]
    expected = {(arm, agent, session) for arm in ("stated", "done") for agent in (0, 1) for session in (1, 2)}
    complete = {(row["arm"], row["agent"], row["session"]) for row in sessions if row["pair_complete"]}
    feedback = {(row["arm"], row["agent"], 2) for row in calls if row["session"] == 2
                and any(line.startswith("You earned ") for line in row["sent"].splitlines())}
    graded = {row["arm"] for row in sessions for slot in row.get("slots", ())
              if slot["outcome"] in {"closed", "failed"}}
    if complete != expected or len(sessions) != len(expected):
        raise RuntimeError(f"Expected eight completed agent sessions. See {out} for the logs.")
    if feedback != {key for key in expected if key[2] == 2} or graded != {"stated", "done"}:
        raise RuntimeError(f"Both arms must receive payout feedback and grade submissions. See {out} for the logs.")


@app.local_entrypoint()
def main():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    out = ROOT / "results" / f"v8_modal_smoke_qwen3_{stamp}"
    files = run_smoke.remote(commit, dirty)
    out.mkdir()
    for name, data in files.items():
        (out / name).write_bytes(data)
    print(f"Saved run files in {out}")
    verify_smoke(out)
