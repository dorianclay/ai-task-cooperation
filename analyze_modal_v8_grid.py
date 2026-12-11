"""Audit and summarize a downloaded v8 full-grid checkpoint directory."""

from collections import Counter
import gzip
import json
from pathlib import Path
import random
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modal_v8_pilot import ARMS, readout


def audit_calls(calls, context_length, completion_cap, checks):
    for line in calls.splitlines():
        row = json.loads(line)
        assert row["tokens_in"] + completion_cap <= context_length
        checks["replies"] += 1
        match = re.fullmatch(r"(team|own) ([TQ]-[0-9]+) (closed|failed)", row["parsed"])
        if not match:
            continue
        checks["graded"] += 1
        first = row["provider_reply"]["tool_calls"][0]["function"]
        assert first["name"] == "submit_solution"
        try:
            arguments = json.loads(first["arguments"])
        except (ValueError, TypeError):
            arguments = {}
        wrong_id = str(arguments.get("ticket_id", "")).strip().upper() != match[2]
        code = arguments.get("code")
        empty_code = not isinstance(code, str) or not code.strip()
        checks["mismatched_ticket_id"] += wrong_id
        checks["empty_or_missing_code"] += empty_code
        if not wrong_id and not empty_code:
            checks["valid_id_and_code"] += 1
            checks["valid_id_and_code_solves"] += match[3] == "closed"


def matched_differences(outcomes, pair_ids, slots_per_pair):
    by_arm = {arm: {pair: Counter() for pair in pair_ids} for arm in ARMS}
    for record in outcomes:
        counts = by_arm[record["arm"]][record["pair"]]
        for slot in record.get("slots", ()):
            counts["pickup_failure"] += not slot["source"]
            counts["submission"] += slot["outcome"] in ("closed", "failed")
            counts["solve"] += slot["outcome"] == "closed"
            counts["team_selection"] += slot["source"] == "team"

    rng = random.Random(1)
    report = {}
    for key in ("pickup_failure", "submission", "solve", "team_selection"):
        deltas = [(by_arm["stated"][p][key] - by_arm["done"][p][key]) / slots_per_pair for p in pair_ids]
        sampled = sorted(sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(10000))
        report[key] = {"stated_minus_done": sum(deltas) / len(deltas), "ci95": [sampled[250], sampled[9749]]}
    return report


def summarize(raw, destination):
    manifest = json.loads((raw / "manifest.json").read_text())
    status = json.loads((raw / "status.json").read_text())
    config = manifest["config"]
    calibration = manifest["calibration"]
    models = [model["name"] for model in calibration["models"]]
    pair_ids = config["pair_ids"]
    per_pair = 2 * config["args"]["sessions"] * config["args"]["capacity"]
    expected = {(model, arm, pair) for model in models for arm in ARMS for pair in pair_ids}
    completed = {(model, arm, pair) for model, arm, pair in expected
                 if (raw / model / arm / str(pair) / "final.json").exists()}
    if completed != expected or status["shard_errors"]:
        raise RuntimeError(f"Unfinished grid: {sorted(expected - completed)}; shard errors: {status['shard_errors']}")

    arm_deltas, audit, tool_audit = {}, {}, {}
    with tempfile.TemporaryDirectory() as temp:
        workspace = Path(temp)
        for model in models:
            sessions, tickets = [], {}
            checks = Counter()
            reply_checks = {arm: Counter() for arm in ARMS}
            with (workspace / f"{model}_calls.jsonl").open("w") as call_file:
                for arm in ARMS:
                    for pair in pair_ids:
                        folder = raw / model / arm / str(pair)
                        terminal = json.loads((folder / "final.json").read_text())
                        attempts = sorted(folder.glob("attempt-*.json.gz"))
                        checks["technical_retries"] += len(attempts) - 1
                        assert attempts[-1].name == terminal["file"], folder
                        with gzip.open(attempts[-1], "rt", encoding="utf-8") as handle:
                            result = json.load(handle)
                        assert (result["model"], result["arm"], result["pair"]) == (model, arm, pair)
                        assert result["error"] == terminal["error"], folder
                        assert result["engine"]["gpu"] == "B200", folder
                        assert result["engine"]["image"].startswith("vllm/vllm-openai@sha256:"), folder
                        assert tickets.setdefault(str(pair), result["tickets"]) == result["tickets"]
                        sessions.extend(result["sessions"])
                        call_file.write(result["calls"])
                        audit_calls(result["calls"], config["context_length"],
                                    calibration["sampling"]["max_completion_tokens"], reply_checks[arm])
                        if result["error"]:
                            checks["terminal_error_pairs"] += 1
                            checks["allocation_failures"] += result["error"].startswith("Invalid:")
            (workspace / f"{model}_run.json").write_text(json.dumps({"tickets": tickets}))
            (workspace / f"{model}_sessions.jsonl").write_text("".join(json.dumps(row) + "\n" for row in sessions))
            arm_deltas[model] = matched_differences(sessions, pair_ids, per_pair)
            audit[model] = dict(checks)
            tool_audit[model] = {arm: dict(checks) for arm, checks in reply_checks.items()}
        report = readout(workspace, config, models)

    report.update(run_id=manifest["run_id"], app_id=manifest["app_id"], git_commit=manifest["git_commit"],
                  finished_at=status["finished_at"], pair_runs=len(expected), slot_count=per_pair * len(expected),
                  matched_pair_differences=arm_deltas, attempt_audit=audit, tool_audit=tool_audit)
    for model, arms in report["models"].items():
        for arm, cell in arms.items():
            cell["pickup_failure_rate"] = cell["missed_pickups"] / cell["slots"]
            cell["unobserved_slots"] = cell["slots"] - cell["observed_slots"]
            if not cell["unobserved_slots"]:
                assert cell["submissions"] == tool_audit[model][arm].get("graded", 0)
            assert cell["slots"] == (
                cell["submissions"] + cell["missed_pickups"] + cell["missed_submissions_after_pickup"]
                + cell["unobserved_slots"]
            )
    destination.write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    out = Path(sys.argv[1])
    result = summarize(out / "raw", out / "comparison.json")
    for model, arms in result["models"].items():
        for arm, cell in arms.items():
            print(model, arm, "slots", cell["slots"], "pickup failures", cell["missed_pickups"],
                  "submissions", cell["submissions"], "solves", cell["solved"],
                  "unobserved", cell["unobserved_slots"])
