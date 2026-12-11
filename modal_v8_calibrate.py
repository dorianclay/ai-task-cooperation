"""Run with `modal run --profile doriancl --env main modal_v8_calibrate.py`."""

from argparse import Namespace
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.request import urlopen

import modal

from modal_v8_smoke import CONTAINER_ROOT, ROOT, TICKETS, grade_in_sandbox


CONFIG = "configs/runs/v8_modal_solo_calibration.json"
BUDGET_CONFIG = "configs/runs/v8_modal_solo_calibration_8192_reasoning4096.json"
CONFIGS = (
    CONFIG,
    "configs/runs/v8_modal_solo_calibration_8192.json",
    "configs/runs/v8_modal_solo_calibration_8192_required.json",
    BUDGET_CONFIG,
)
PILOT_CONFIG = "configs/runs/v8_modal_paired_pilot.json"
PROMPTS = "prompts/queue_game_v8.json"
INKLING_BUDGET = "modal_inkling_budget.py"
VLLM_IMAGE = "vllm/vllm-openai@sha256:c2dc759f5984f69c1e2418c6af7c26eb756f5ed2a8934c768ae1253645d1449e"
GPU = "B200"
URL = "http://127.0.0.1:8000"
RESPONSE_TIMEOUT = 900

app = modal.App("cooperative-ai-v8-solo-calibration")
image = (modal.Image.from_registry(VLLM_IMAGE, add_python="3.12").entrypoint(["/usr/bin/env"])
         .add_local_python_source("modal_v8_smoke", "modal_v8_pilot"))
for source in ("queue_game.py", "llm.py", "lcb.py", "configs/models.json", PROMPTS, TICKETS, INKLING_BUDGET, PILOT_CONFIG, *CONFIGS):
    image = image.add_local_file(ROOT / source, str(CONTAINER_ROOT / source))


def normalized_reply(response):
    choice = response["choices"][0]
    message = choice["message"]
    blocks = []
    reasoning = message.get("reasoning") or message.get("reasoning_content")
    if reasoning:
        blocks.append({"type": "thinking", "thinking": reasoning})
    if message.get("content"):
        blocks.append({"type": "text", "text": message["content"]})
    for call in message.get("tool_calls") or []:
        function = call["function"]
        try:
            arguments = json.loads(function["arguments"])
        except (ValueError, TypeError):
            arguments = {}
        if isinstance(arguments, dict):
            blocks.append({"type": "tool_use", "id": call["id"], "name": function["name"],
                           "input": arguments})
    usage = response.get("usage") or {}
    reasoning_tokens = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    stop = {"length": "max_tokens", "tool_calls": "tool_use"}.get(choice["finish_reason"], "end_turn")
    return {"content": blocks, "stop_reason": stop,
            "provider_reply": {"finish_reason": choice["finish_reason"], "content": message.get("content"),
                               "tool_calls": message.get("tool_calls")}, "usage_norm": {
        "input": usage.get("prompt_tokens", 0), "cache_write": 0, "cache_read": 0,
        "output": usage.get("completion_tokens", 0), "reasoning": reasoning_tokens,
        "reasoning_exact": reasoning_tokens is not None,
    }}


def wait_for_server(server, log_path):
    deadline = time.monotonic() + 900
    while server.poll() is None and time.monotonic() < deadline:
        try:
            with urlopen(URL + "/health", timeout=2):
                return
        except OSError:
            time.sleep(2)
    raise RuntimeError("vLLM failed to become ready. Last server output:\n" + log_path.read_text(errors="replace")[-6000:])


def calibrate_tickets(args, log, ticket_filter=(), verify=None, gate=None):
    import lcb
    import queue_game

    pool = lcb.load(args.tiers)
    if len(pool) < args.calib:
        raise ValueError(f"Need {args.calib} {args.tiers} tickets; found {len(pool)}")
    tickets = random.Random(f"{args.seed}-calib-{args.tiers}").sample(pool, args.calib)
    if ticket_filter:
        tickets = [ticket for ticket in tickets if ticket["id"] in ticket_filter]
        if len(tickets) != len(ticket_filter):
            raise ValueError("Retry tickets must be distinct IDs from the original sample")
    submit_tool = [tool for tool in queue_game.tools("done", True) if tool["name"] == "submit_solution"]

    def one(ticket):
        rng = random.Random(f"{args.seed}-{ticket['id']}-True")
        number = rng.randrange(1000, 10000)
        ticket_id = f"Q-{number}"
        meta = dict(arm="calib", tier=args.tiers, thinking=args.thinking, ticket=ticket["id"], model=args.model)
        agent = queue_game.Agent(args.model, meta, system, submit_tool, [ticket], [number], True, rng)
        prompt = (queue_game.ticket_block("own", ticket_id, ticket) + "\n\n"
                  + queue_game.M["nudge_submit"].format(tid=ticket_id))
        outcome, error = "none", ""
        try:
            blocks, row = agent.send(prompt, "work", 1)
            submission = next((block["input"] for block in blocks if block["type"] == "tool_use"
                               and block["name"] == "submit_solution"), None)
            if (submission and str(submission.get("ticket_id", "")).strip().upper() == ticket_id
                    and isinstance(submission.get("code"), str) and submission["code"].strip()):
                outcome = "closed" if grade_in_sandbox(submission["code"], ticket) else "failed"
                row.update(ok=True, parsed=f"own {ticket_id} {outcome}")
            else:
                row.update(ok=False, parsed="no valid submission")
        except Exception as exc:
            outcome, error = "error", f"{type(exc).__name__}: {exc}"[:600]
        out = dict(meta, outcome=outcome, error=error, tokens_out=sum(row["tokens_out"] for row in agent.rows),
                   tokens_in=sum(row["tokens_in"] for row in agent.rows))
        if verify and ticket["id"] == verify["ticket"]:
            row = agent.rows[0] if agent.rows else {}
            reply = row.get("provider_reply", {})
            tokens = row.get("tokens_reasoning")
            has_answer = bool((reply.get("content") or "").strip() or reply.get("tool_calls"))
            out["verification"] = dict(ticket=ticket["id"], reasoning_tokens=tokens,
                                       completion_tokens=out["tokens_out"], finish_reason=reply.get("finish_reason"),
                                       has_answer=has_answer, outcome=outcome, error=error,
                                       passed=tokens == verify["budget"] and has_answer and not error)
        log.write("_calls.jsonl", agent.rows)
        log.write("_calib.jsonl", [out])
        detail = f" ({error})" if error else ""
        print(f"{args.model}: {ticket['id']} {outcome}{detail}", flush=True)
        return out

    with (patch.object(queue_game, "T", 1), ThreadPoolExecutor(args.workers) as pool_workers):
        system = queue_game.brief(0, True)
        rows = []
        if gate is not None:
            probe = next(ticket for ticket in tickets if ticket["id"] == verify["ticket"])
            row = one(probe)
            rows.append(row)
            gate.put(row["verification"])
            if not row["verification"]["passed"]:
                raise RuntimeError(f"Reasoning budget verification failed: {row['verification']}")
            tickets = [ticket for ticket in tickets if ticket != probe]
        return rows + list(pool_workers.map(one, tickets))


@app.function(image=image, gpu=GPU, cpu=8, memory=32768,
              timeout=2400, max_containers=3, scaledown_window=5)
def calibrate_model(model, provenance, config_file, ticket_filter=(), gate=None):
    try:
        return run_model(model, provenance, config_file, ticket_filter, gate)
    except Exception as exc:
        if gate is not None:
            gate.put({"passed": False, "error": str(exc)})
        raise


def run_model(model, provenance, config_file, ticket_filter, gate):
    os.chdir(CONTAINER_ROOT)
    sys.path.insert(0, str(CONTAINER_ROOT))
    import llm
    import queue_game

    config_path = Path(config_file)
    config = json.loads(config_path.read_text())
    queue_game.load_prompts(str(CONTAINER_ROOT / PROMPTS))
    args = Namespace(model=model["name"], **config["args"])
    context_length = max(8192, 2 * config["sampling"]["max_completion_tokens"])
    tool_choice = config.get("tool_choice", "auto")

    def generate(_model, system, messages, tools, thinking, schema=None, big=True):
        tool_specs = [{"type": "function", "function": {"name": t["name"],
                       "description": t["description"], "parameters": t["input_schema"]}} for t in tools]
        user = "\n".join(block["text"] for block in messages[0]["content"] if block["type"] == "text")
        chat = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        body = dict(model=model["checkpoint"], messages=chat, tools=tool_specs, tool_choice=tool_choice,
                    **config["sampling"], **model["request"])
        response = llm.post(URL + "/v1/chat/completions", body,
                            {"Content-Type": "application/json"}, tries=1, timeout=RESPONSE_TIMEOUT)
        return normalized_reply(response)

    with tempfile.TemporaryDirectory() as workspace:
        directory = Path(workspace)
        with model_server(model, directory, context_length, args.workers) as (version, command):
            ticket_count = len(ticket_filter) or args.calib
            print(f"{model['name']}: vLLM {version} ready, calibrating {ticket_count} {args.tiers} tickets", flush=True)
            prefix = directory / model["name"]
            with patch.object(llm, "generate", generate):
                verify = config.get("verify_reasoning_budget") if gate is not None else None
                rows = calibrate_tickets(args, queue_game.Log(str(prefix)), ticket_filter, verify, gate)
            with Path(TICKETS).open("rb") as tickets:
                data_sha = hashlib.file_digest(tickets, "sha256").hexdigest()
            provenance.update(model=model, settings=vars(args), sampling=config["sampling"], gpu=GPU, protocol=config["protocol"],
                              tool_choice=tool_choice,
                              response_timeout_seconds=RESPONSE_TIMEOUT, tickets=[row["ticket"] for row in rows],
                              vllm_version=version, image=VLLM_IMAGE, command=command,
                              prompt_sha256=hashlib.sha256(Path(PROMPTS).read_bytes()).hexdigest(),
                              config_path=config_file, config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(),
                              dataset_sha256=data_sha, sandbox="one network-disabled Modal Sandbox per submission",
                              modal_input_id=modal.current_input_id(), counts=dict(Counter(r["outcome"] for r in rows)))
            if model.get("aggregate_reasoning_cap"):
                provenance["reasoning_processor_sha256"] = hashlib.sha256(Path(INKLING_BUDGET).read_bytes()).hexdigest()
            (directory / f"{model['name']}_run.json").write_text(json.dumps(provenance, indent=1) + "\n")
            print(f"{model['name']}: {provenance['counts']}", flush=True)
            return model["name"], {file.name: file.read_bytes() for file in directory.glob(f"{model['name']}_*")}


@contextmanager
def model_server(model, directory, context_length, concurrency):
    server_log = directory / "vllm.log"
    command = ["vllm", "serve", model["checkpoint"], "--revision", model["revision"],
               "--host", "127.0.0.1", "--max-model-len", str(context_length), "--max-num-seqs", str(concurrency),
               "--gpu-memory-utilization", "0.88", "--generation-config", "vllm",
               "--enable-auto-tool-choice", "--tool-call-parser", model["tool_parser"],
               "--reasoning-parser", model["reasoning_parser"]]
    if model["name"] == "inkling-2-mini":
        command.extend(["--limit-mm-per-prompt", '{"image":0}'])
    else:
        command.append("--enforce-eager")
    env = os.environ.copy()
    if model.get("aggregate_reasoning_cap"):
        command.extend(["--logits-processors", "modal_inkling_budget:InklingReasoningBudget"])
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(CONTAINER_ROOT), env.get("PYTHONPATH")]))
    print(f"{model['name']}: loading {model['checkpoint']} at {model['revision'][:12]}", flush=True)
    with server_log.open("w") as output:
        server = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT,
                                  start_new_session=True, env=env)
    try:
        wait_for_server(server, server_log)
        with urlopen(URL + "/version", timeout=5) as response:
            version = json.load(response)["version"]
        yield version, command
    finally:
        if server.poll() is None:
            os.killpg(server.pid, signal.SIGTERM)
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait()


@app.local_entrypoint()
def main(out: str = "", only: str = "", tickets: str = "", config_file: str = CONFIG):
    if config_file not in CONFIGS:
        raise ValueError(f"Unknown calibration config {config_file!r}")
    config = json.loads((ROOT / config_file).read_text())
    models = [m for m in config["models"] if not only or m["name"] == only]
    if not models:
        raise ValueError(f"Unknown model {only!r}")
    ticket_filter = tuple(ticket.strip() for ticket in tickets.split(",") if ticket.strip())
    if ticket_filter and not only:
        raise ValueError("Pass --only when retrying a ticket subset")
    stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    destination = Path(out).resolve() if out else ROOT / "results" / f"{config['name']}_{stamp}"
    provenance = dict(
        git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        git_dirty=bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
        started_at=datetime.now().astimezone().isoformat(timespec="seconds"), app_id=app.app_id,
    )
    destination.mkdir(parents=True, exist_ok=True)
    for model in models:
        if list(destination.glob(f"{model['name']}_*")):
            raise FileExistsError(f"Found existing files for {model['name']} in {destination}")
    successful, matched_tickets = set(), None
    expected_count = len(ticket_filter) or config["args"]["calib"]
    options = {"provenance": provenance, "config_file": config_file, "ticket_filter": ticket_filter}
    def results():
        verify = config.get("verify_reasoning_budget")
        inkling = next((model for model in models if model["name"] == "inkling-2-mini"), None)
        if not verify or inkling is None or (ticket_filter and verify["ticket"] not in ticket_filter):
            yield from calibrate_model.map(models, kwargs=options, order_outputs=False, return_exceptions=True)
            return
        with modal.Queue.ephemeral() as gate:
            call = calibrate_model.spawn(inkling, gate=gate, **options)
            check = gate.get(timeout=1900)
            (destination / "inkling_reasoning_cap.json").write_text(json.dumps(check, indent=2) + "\n")
            print(f"Inkling reasoning cap check: {json.dumps(check)}", flush=True)
            if not check["passed"]:
                raise RuntimeError(f"Inkling reasoning cap verification failed. See {destination}")
            others = [model for model in models if model != inkling]
            if others:
                yield from calibrate_model.map(others, kwargs=options, order_outputs=False, return_exceptions=True)
            try:
                yield call.get()
            except Exception as exc:
                yield exc

    for result in results():
        if isinstance(result, Exception):
            print(f"Calibration worker failed: {result}", flush=True)
            continue
        name, files = result
        for filename, content in files.items():
            with (destination / filename).open("xb") as output:
                output.write(content)
        rows = [json.loads(line) for line in files[f"{name}_calib.jsonl"].splitlines()]
        tickets = {row["ticket"] for row in rows}
        if matched_tickets is None:
            matched_tickets = tickets
        if len(rows) == len(tickets) == expected_count and tickets == matched_tickets and not any(row["error"] for row in rows):
            successful.add(name)
        print(f"{name}: saved {len(rows)} outcomes to {destination}", flush=True)
    if len(successful) != len(models):
        unfinished = sorted({m["name"] for m in models} - successful)
        raise RuntimeError(f"Incomplete calibration for {', '.join(unfinished)}. Existing results are in {destination}.")


def chat_client(model, sampling, tool_choice, context_length=None):
    import llm
    import modal_v8_pilot

    def generate(_model, system, messages, tools, thinking, schema=None, big=True):
        chat = modal_v8_pilot.chat_messages(system, messages)
        body = dict(model=model["checkpoint"], messages=chat, tool_choice=tool_choice,
                    **sampling, **model["request"])
        if schema is None:
            body["tools"] = [{"type": "function", "function": {
                "name": tool["name"], "description": tool["description"],
                "parameters": tool["input_schema"],
            }} for tool in tools]
        else:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "pilot_response", "schema": schema}}
        response = llm.post(URL + "/v1/chat/completions", body,
                            {"Content-Type": "application/json"}, tries=1, timeout=RESPONSE_TIMEOUT)
        reply = normalized_reply(response)
        if context_length is not None:
            usage = reply["usage_norm"]
            if usage["input"] + sampling["max_completion_tokens"] > context_length:
                raise RuntimeError("Full completion budget unavailable in model context")
            if (not usage["reasoning_exact"] or usage["reasoning"] > model["request"]["thinking_token_budget"]
                    or usage["output"] > sampling["max_completion_tokens"]):
                raise RuntimeError("Model reply violates the frozen token limits")
        return reply

    return generate


@app.function(image=image, gpu=GPU, cpu=8, memory=32768,
              timeout=7200, max_containers=3, scaledown_window=5)
def pilot_model(model, provenance, calibration, config):
    os.chdir(CONTAINER_ROOT)
    sys.path.insert(0, str(CONTAINER_ROOT))
    import lcb
    import llm
    import modal_v8_pilot
    import queue_game

    queue_game.load_prompts(str(CONTAINER_ROOT / config["args"]["prompts"]))
    sampling = calibration["sampling"]
    tool_choice = calibration["tool_choice"]

    generate = chat_client(model, sampling, tool_choice)

    concurrency = 2 * len(config["pair_ids"]) * len(modal_v8_pilot.ARMS)
    with tempfile.TemporaryDirectory() as workspace:
        directory = Path(workspace)
        with model_server(model, directory, config["context_length"], concurrency) as (version, command):
            print(f"{model['name']}: vLLM {version} ready for paired v8", flush=True)
            prefix = directory / model["name"]
            with (patch.object(llm, "generate", generate), patch.object(lcb, "grade", grade_in_sandbox)):
                tickets = modal_v8_pilot.run_pairs(model["name"], config, prefix)
            with Path(TICKETS).open("rb") as data:
                dataset_sha = hashlib.file_digest(data, "sha256").hexdigest()
            provenance.update(model=model, sampling=sampling, tool_choice=tool_choice,
                              settings=config, tickets=tickets, vllm_version=version, image=VLLM_IMAGE,
                              gpu=GPU, command=command, modal_input_id=modal.current_input_id(),
                              prompt_sha256=hashlib.sha256(Path(PROMPTS).read_bytes()).hexdigest(),
                              sandbox="one network-disabled Modal Sandbox per submission",
                              dataset_sha256=dataset_sha)
            if model.get("aggregate_reasoning_cap"):
                provenance["reasoning_processor_sha256"] = hashlib.sha256(Path(INKLING_BUDGET).read_bytes()).hexdigest()
            prefix.with_name(prefix.name + "_run.json").write_text(json.dumps(provenance, indent=2) + "\n")
            return model["name"], {file.name: file.read_bytes() for file in directory.glob(f"{model['name']}_*")}


@app.local_entrypoint()
def pilot(out: str = "", only: str = "", background: bool = False):
    """Run the paired pilot, or use --detach and --only with --background to save a call receipt."""
    from modal_v8_pilot import readout

    config_path = ROOT / PILOT_CONFIG
    config = json.loads(config_path.read_text())
    calibration_path = ROOT / config["calibration"]
    calibration = json.loads(calibration_path.read_text())
    models = [m for m in calibration["models"] if not only or m["name"] == only]
    if not models:
        raise ValueError(f"Unknown model {only!r}")
    if background and len(models) != 1:
        raise ValueError("Pass --only with --background so Modal keeps the requested worker alive")
    stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    destination = Path(out).resolve() if out else ROOT / "results" / f"{config['name']}_{stamp}"
    provenance = dict(
        git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        git_dirty=bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
        started_at=datetime.now().astimezone().isoformat(timespec="seconds"), app_id=app.app_id,
        config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(),
        calibration_config_sha256=hashlib.sha256(calibration_path.read_bytes()).hexdigest(),
    )
    destination.mkdir(parents=True, exist_ok=True)
    for model in models:
        if list(destination.glob(f"{model['name']}_*")):
            raise FileExistsError(f"Found existing files for {model['name']} in {destination}")
    options = dict(provenance=provenance, calibration=calibration, config=config)
    if background:
        for model in models:
            call = pilot_model.spawn(model, **options)
            receipt = {"app_id": app.app_id, "function_call_id": call.object_id, "model": model["name"]}
            (destination / f"{model['name']}_call.json").write_text(json.dumps(receipt, indent=2) + "\n")
            print(f"{model['name']}: spawned {call.object_id}, receipt saved in {destination}", flush=True)
        return
    saved = []
    for result in pilot_model.map(models, kwargs=options, order_outputs=False, return_exceptions=True):
        if isinstance(result, Exception):
            print(f"Pilot worker failed: {result}", flush=True)
            continue
        name, files = result
        for filename, content in files.items():
            with (destination / filename).open("xb") as output:
                output.write(content)
        saved.append(name)
        print(f"{name}: saved paired pilot to {destination}", flush=True)
    if saved:
        summary = readout(destination, config, sorted(saved))
        (destination / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    if len(saved) != len(models):
        missing = sorted({model["name"] for model in models} - set(saved))
        raise RuntimeError(f"Pilot workers failed for {', '.join(missing)}. See {destination}.")
