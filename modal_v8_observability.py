"""Run all v8 information and reasoning cells with a matched archived baseline."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import modal

import modal_v8_calibrate as vllm
import modal_v8_grid as grid
from modal_v8_pilot import ARMS

CONFIG = "configs/runs/v8_modal_observability_grid.json"
PROMPT = vllm.PROMPTS
app = modal.App("cooperative-ai-v8-observability")
image = grid.image.add_local_python_source("modal_v8_grid", "analyze_modal_v8_observability")
MOUNTS = {str(grid.MOUNT): grid.volume}
CODE = (CONFIG, PROMPT, vllm.BUDGET_CONFIG, vllm.INKLING_BUDGET, "modal_v8_grid.py",
        "modal_v8_observability.py", "analyze_modal_v8_observability.py", "modal_v8_pilot.py",
        "modal_v8_calibrate.py", "modal_v8_smoke.py", "queue_game.py", "llm.py", "lcb.py")



def model_settings(calibration):
    for base in calibration["models"]:
        is_inkling = base["name"] == "inkling-2-mini"
        disabled = {"reasoning_effort": "none"} if is_inkling else {"enable_thinking": False}
        model = dict(base, modes={"on": base["request"], "off": {
            "chat_template_kwargs": disabled, "thinking_token_budget": 0,
        }})
        yield model


@app.function(image=image, gpu=vllm.GPU, cpu=8, memory=32768, timeout=1800,
              scaledown_window=5, max_containers=3)
def probe_model(model, sampling, tool_choice, context_length):
    os.chdir(vllm.CONTAINER_ROOT)
    sys.path.insert(0, str(vllm.CONTAINER_ROOT))
    import lcb
    import queue_game

    queue_game.load_prompts(PROMPT)
    queue_game.T = 2
    ticket = next(t for t in lcb.load("medium") if t["id"] == "lc/3771")
    tools = [t for t in queue_game.tools("done", True) if t["name"] == "submit_solution"]
    system = queue_game.brief(0, True)
    messages = [{"role": "user", "content": [{"type": "text", "text":
                 queue_game.ticket_block("own", "Q-1234", ticket)}]}]

    def run(mode):
        client = vllm.chat_client(dict(model, request=model["modes"][mode]), sampling, tool_choice)
        started = time.monotonic()
        try:
            result = client(model["name"], system, messages, tools, mode == "on")
        except Exception as exc:
            return {"error": repr(exc)}
        return {**result["usage_norm"], "seconds": round(time.monotonic() - started, 2),
                "has_reasoning": any(b["type"] == "thinking" for b in result["content"]),
                "visible_reply": any(b["type"] in ("text", "tool_use") for b in result["content"]),
                "stop_reason": result["stop_reason"]}

    with tempfile.TemporaryDirectory() as working:
        with vllm.model_server(model, Path(working), context_length, 4) as (version, command):
            startup = datetime.now().isoformat()
            with ThreadPoolExecutor(2) as pool:
                modes = dict(zip(("off", "on"), pool.map(run, ("off", "on"))))
            print(f"{model['name']} preflight: {json.dumps(modes)}", flush=True)
            return model["name"], {"observations": modes, "vllm": version, "command": command,
                                   "server_ready": startup}


@app.local_entrypoint()
def preflight(only: str = ""):
    config = json.loads((vllm.ROOT / CONFIG).read_text())
    calibration = json.loads((vllm.ROOT / config["calibration"]).read_text())
    timestamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    out = vllm.ROOT / "results" / f"v8_observability_preflight_{timestamp}"
    out.mkdir()
    outcomes = {}
    requested = set(only.split(",")) if only else {model["name"] for model in calibration["models"]}
    models = [m for m in model_settings(calibration) if m["name"] in requested]
    if len(models) != len(requested):
        raise ValueError(f"Unknown model selection {only!r}")
    for result in probe_model.map(models,
                                  kwargs=dict(sampling=calibration["sampling"], tool_choice=calibration["tool_choice"],
                                              context_length=config["context_length"]),
                                  order_outputs=False, return_exceptions=True):
        if isinstance(result, Exception):
            print(f"Preflight error: {result!r}", flush=True)
        else:
            name, data = result
            outcomes[name] = data
            (out / "preflight.json").write_text(json.dumps({"app_id": app.app_id, "models": outcomes}, indent=2) + "\n")
    print(f"Preflight records saved to {out}", flush=True)


def stage_baseline(manifest, config, calibration):
    reuse = config["reuse"]
    source = grid.MOUNT / reuse["run_id"]
    destination = grid.MOUNT / manifest["run_id"]
    grid.volume.reload()
    baseline = json.loads((source / "manifest.json").read_text())
    assert baseline["sha256"][PROMPT] == manifest["sha256"][PROMPT]
    assert baseline["sha256"][vllm.TICKETS] == manifest["sha256"][vllm.TICKETS]
    assert baseline["config"]["args"] == config["args"]
    assert baseline["config"]["context_length"] == config["context_length"]
    original = baseline["calibration"]
    assert original["sampling"] == calibration["sampling"]
    assert original["tool_choice"] == calibration["tool_choice"]
    assert original["models"] == [{k: v for k, v in m.items() if k != "modes"} for m in calibration["models"]]
    copied = []
    for model in calibration["models"]:
        for arm in ARMS:
            for pair in config["pair_ids"]:
                name = model["name"]
                origin = source / name / arm / str(pair)
                pointer = json.loads((origin / "final.json").read_text())
                assert not pointer["error"], origin
                target = destination / name / reuse["info"] / reuse["thinking"] / arm / str(pair)
                target.mkdir(parents=True, exist_ok=True)
                (target / pointer["file"]).write_bytes((origin / pointer["file"]).read_bytes())
                grid.save_json(target / "final.json", dict(pointer, inherited_from=reuse["run_id"]))
                copied.append({"model": name, "arm": arm, "pair": pair})
    grid.save_json(destination / "reused.json", copied)
    grid.volume.commit()
    print(f"Reused {len(copied)} archived pair-runs", flush=True)


@app.function(image=image, gpu=vllm.GPU, cpu=8, memory=32768, timeout=25200,
              max_containers=6, scaledown_window=5, volumes=MOUNTS)
def run_shard(run_id, model, config, calibration, pair_ids):
    grid.execute_shard(run_id, model, config, calibration, pair_ids)


@app.function(image=image, timeout=43200, scaledown_window=5, volumes=MOUNTS)
def coordinate(manifest, config, calibration):
    from analyze_modal_v8_observability import summarize

    stage_baseline(manifest, config, calibration)
    grid.coordinate_grid(manifest, config, calibration, run_shard)
    root = grid.MOUNT / manifest["run_id"]
    grid.volume.reload()
    report = summarize(root)
    grid.save_json(root / "comparison.json", report)
    grid.volume.commit()
    print(f"Published {len(report['cells'])} cells to {root / 'comparison.json'}", flush=True)


@app.local_entrypoint()
def launch(preflight_files: str):
    root = vllm.ROOT
    config = json.loads((root / CONFIG).read_text())
    calibration = json.loads((root / config["calibration"]).read_text())
    calibration["models"] = list(model_settings(calibration))
    probes = {}
    for filename in preflight_files.split(","):
        report = json.loads(Path(filename.strip()).read_text())
        for name, info in report["models"].items():
            probes[name] = dict(info, app_id=report["app_id"])
    for model in calibration["models"]:
        mode = probes.get(model["name"], {}).get("observations", {})
        off = mode.get("off", {})
        if off.get("reasoning") != 0 or off.get("has_reasoning") or not off.get("visible_reply"):
            raise RuntimeError(f"Thinking-off preflight has not passed for {model['name']}: {off}")
        on = mode.get("on", {})
        if not on.get("visible_reply") or not 0 < (on.get("reasoning") or 0) <= 4096:
            raise RuntimeError(f"Thinking-on preflight has not passed for {model['name']}: {on}")
    if subprocess.check_output(["git", "status", "--porcelain", "--", *CODE], cwd=root):
        raise RuntimeError("Commit the experiment code and settings before launch")
    stamp = datetime.now().astimezone()
    run_id = f"{config['name']}_{stamp:%Y%m%dT%H%M%S}"
    out = root / "results" / run_id
    out.mkdir()
    hashes = {source: hashlib.sha256((root / source).read_bytes()).hexdigest()
              for source in (*CODE, vllm.TICKETS)}
    manifest = {"run_id": run_id, "app_id": app.app_id, "started_at": stamp.isoformat(),
                "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                "config": config, "calibration": calibration, "volume": grid.VOLUME_NAME,
                "sha256": hashes, "preflight": probes}
    grid.save_json(out / "manifest.json", manifest)
    call = coordinate.spawn(manifest, config, calibration)
    grid.save_json(out / "launch.json", {"app_id": app.app_id, "call_id": call.object_id, "run_id": run_id})
    print(f"Started {run_id} with coordinator {call.object_id}", flush=True)
