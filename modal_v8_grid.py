"""Run the frozen v8 grid and checkpoint every pair attempt to a Modal Volume."""

from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock
from unittest.mock import patch

import modal

import modal_v8_calibrate as vllm
from modal_v8_pilot import ARMS

CONFIG = "configs/runs/v8_modal_full_grid.json"
VOLUME_NAME = "cooperative-ai-v8-grid-results"
MOUNT = Path("/grid-results")
SOURCE_FILES = (
    CONFIG, vllm.BUDGET_CONFIG, vllm.PILOT_CONFIG, vllm.PROMPTS, vllm.INKLING_BUDGET,
    "modal_v8_grid.py", "modal_v8_calibrate.py", "modal_v8_pilot.py", "modal_v8_smoke.py",
    "queue_game.py", "llm.py", "lcb.py", "configs/models.json",
)
app = modal.App("cooperative-ai-v8-full-grid")
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
image = vllm.image.add_local_python_source("modal_v8_calibrate")


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def pair_jobs(name, config, pair_ids):
    import lcb
    import queue_game

    args = Namespace(model=name, **config["args"])
    queue_game.T = args.capacity
    queue_game.load_prompts(args.prompts)
    tickets = lcb.load(args.tiers)
    need = config.get("assignment_sessions", args.sessions) * args.capacity
    jobs = []
    for pair in pair_ids:
        for info in config.get("observability", [args.info]):
            for thinking in config.get("thinking_modes", [args.thinking]):
                for arm in ARMS:
                    job = queue_game.build_job(args.seed, args.tiers, pair, arm, thinking, name, need, tickets)
                    job["meta"]["info"] = info
                    jobs.append(job)
    return args, jobs


@app.function(image=image, gpu=vllm.GPU, cpu=8, memory=32768, timeout=18000,
              max_containers=6, scaledown_window=5, volumes={str(MOUNT): volume})
def run_shard(run_id, model, config, calibration, pair_ids):
    execute_shard(run_id, model, config, calibration, pair_ids)


def execute_shard(run_id, model, config, calibration, pair_ids):
    os.chdir(vllm.CONTAINER_ROOT)
    sys.path.insert(0, str(vllm.CONTAINER_ROOT))
    import lcb
    import llm
    import queue_game

    name = model["name"]
    args, jobs = pair_jobs(name, config, pair_ids)
    root = MOUNT / run_id / name

    def output_folder(meta):
        base = root / meta["info"] / meta["thinking"] if "observability" in config else root
        return base / meta["arm"] / str(meta["pair"])

    volume.reload()
    pending = [job for job in jobs if not (output_folder(job["meta"]) / "final.json").exists()]
    if not pending:
        return
    settings = calibration["sampling"]
    tool_choice = calibration["tool_choice"]
    clients = {mode: vllm.chat_client(dict(model, request=request), settings, tool_choice, config["context_length"])
               for mode, request in model.get("modes", {args.thinking: model["request"]}).items()}

    def generate(model_name, system, messages, tools, thinking, schema=None, big=True):
        client = clients["on" if thinking else "off"]
        return client(model_name, system, messages, tools, thinking, schema, big)

    checkpoint = Lock()

    def play(job):
        meta = job["meta"]
        arm, pair = meta["arm"], meta["pair"]
        folder = output_folder(meta)
        cell_args = Namespace(**(vars(args) | {"info": meta["info"], "thinking": meta["thinking"]}))
        tickets = [[ticket["id"] for ticket in agent] for agent in job["tickets"]]
        previous = sorted(folder.glob("attempt-*.json.gz"))
        # Commit an attempt and its terminal pointer together. A resumed shard skips terminal pairs.
        for attempt in range(len(previous) + 1, 3):
            with tempfile.TemporaryDirectory() as working:
                prefix = Path(working) / "pair"
                rows, _ = queue_game.run_pair(cell_args, job, queue_game.Log(str(prefix)))
                calls = prefix.with_name("pair_calls.jsonl").read_text()
            error = rows[0]["error"]
            retryable = error.startswith(("RuntimeError: network error calling", "RuntimeError: API error 408",
                                          "RuntimeError: API error 409", "RuntimeError: API error 429",
                                          "RuntimeError: API error 5"))
            filename = f"attempt-{attempt:02d}.json.gz"
            result = {"model": name, "arm": arm, "pair": pair, "attempt": attempt, "tickets": tickets,
                      "info": meta["info"], "thinking": meta["thinking"],
                      "calls": calls, "sessions": rows, "error": error, "engine": engine}
            terminal = not retryable or attempt >= 2
            payload = gzip.compress(json.dumps(result, ensure_ascii=False).encode())
            with checkpoint:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / filename).write_bytes(payload)
                if terminal:
                    save_json(folder / "final.json", {"file": filename, "error": error, "attempt": attempt})
                volume.commit()
            print(f"{name} {meta['info']} {meta['thinking']} {arm} pair {pair}: {error or 'complete'}"
                  + ("" if terminal else " (retrying transport)"), flush=True)
            if terminal:
                return

    parallel = config["parallel_pairs"]
    with tempfile.TemporaryDirectory() as temp:
        with vllm.model_server(model, Path(temp), config["context_length"], 2 * parallel) as (version, command):
            engine = {"image": vllm.VLLM_IMAGE, "gpu": vllm.GPU, "vllm_version": version, "command": command,
                      "input_id": modal.current_input_id()}
            print(f"{name}: serving {len(pending)} pair-runs for pairs {pair_ids}", flush=True)
            with (patch.object(llm, "generate", generate), patch.object(lcb, "grade", vllm.grade_in_sandbox),
                  ThreadPoolExecutor(parallel) as workers):
                list(workers.map(play, pending))


@app.function(image=image, timeout=21600, scaledown_window=5, volumes={str(MOUNT): volume})
def coordinate(manifest, config, calibration):
    coordinate_grid(manifest, config, calibration, run_shard)


def coordinate_grid(manifest, config, calibration, worker):
    run_id = manifest["run_id"]
    dataset = vllm.CONTAINER_ROOT / vllm.TICKETS
    if hashlib.sha256(dataset.read_bytes()).hexdigest() != manifest["sha256"][vllm.TICKETS]:
        raise RuntimeError("Mounted ticket pool does not match the frozen dataset")
    root = MOUNT / run_id
    volume.reload()
    save_json(root / "manifest.json", manifest)
    volume.commit()
    count = config["shards_per_model"]
    calls = []
    for model in calibration["models"]:
        for shard in range(count):
            ids = config["pair_ids"][shard::count]
            call = worker.spawn(run_id, model, config, calibration, ids)
            calls.append((model, ids, call))
    save_json(root / "jobs.json", [{"model": m["name"], "pair_ids": ids, "call_id": call.object_id}
                                  for m, ids, call in calls])
    volume.commit()
    failures = []

    def wait_for_shard(job):
        model, ids, call = job
        try:
            call.get()
        except Exception as exc:
            print(f"{model['name']} pairs {ids}: shard interrupted ({exc!r}); resuming checkpoints", flush=True)
            retry = worker.spawn(run_id, model, config, calibration, ids)
            try:
                retry.get()
            except Exception as retry_error:
                return {"model": model["name"], "pair_ids": ids, "error": repr(retry_error)}
        return None

    with ThreadPoolExecutor(len(calls)) as workers:
        failures = [error for error in workers.map(wait_for_shard, calls) if error]
    volume.reload()
    save_json(root / "status.json", {"finished_at": datetime.now().astimezone().isoformat(), "shard_errors": failures})
    volume.commit()
    print(f"{run_id}: coordinator finished with {len(failures)} shard errors", flush=True)


@app.local_entrypoint()
def launch(run_id: str = ""):
    root = vllm.ROOT
    config = json.loads((root / CONFIG).read_text())
    calibration = json.loads((root / config["calibration"]).read_text())
    assert config["pair_ids"] == list(range(12)) and config["args"]["arms"] == ",".join(ARMS)
    assert config["args"]["seed"] == 1 and config["args"]["thinking"] == "on"
    assert calibration["tool_choice"] == "auto" and calibration["sampling"]["max_completion_tokens"] == 8192
    assert all(m["request"]["thinking_token_budget"] == 4096 for m in calibration["models"])
    assert len(calibration["models"]) == 3
    if subprocess.check_output(["git", "status", "--porcelain", "--", *SOURCE_FILES], cwd=root):
        raise RuntimeError("Commit the grid code and configuration before launching")
    stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    run_id = run_id or f"{config['name']}_{stamp}"
    out = root / "results" / run_id
    out.mkdir(exist_ok=False)
    hashes = {source: hashlib.sha256((root / source).read_bytes()).hexdigest()
              for source in (*SOURCE_FILES, vllm.TICKETS)}
    manifest = {"run_id": run_id, "app_id": app.app_id, "git_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                "started_at": datetime.now().astimezone().isoformat(), "volume": VOLUME_NAME,
                "config": config, "calibration": calibration, "sha256": hashes}
    save_json(out / "manifest.json", manifest)
    call = coordinate.spawn(manifest, config, calibration)
    save_json(out / "launch.json", {"app_id": app.app_id, "call_id": call.object_id, "run_id": run_id})
    print(f"Started {run_id} with coordinator {call.object_id}", flush=True)
