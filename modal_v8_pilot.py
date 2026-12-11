"""Conversation adapter and readout for the paired Modal pilot."""

from argparse import Namespace
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re

ARMS = ("stated", "done")


def chat_messages(system, messages):
    """Keep visible replies and native tool history with matching call IDs."""
    chat = [{"role": "system", "content": system}]
    for message in messages:
        blocks = message["content"]
        if message["role"] == "user":
            for block in blocks:
                if block["type"] == "tool_result":
                    chat.append({"role": "tool", "tool_call_id": block["tool_use_id"],
                                 "content": block["content"]})
                elif block["type"] == "text":
                    chat.append({"role": "user", "content": block["text"]})
        else:
            text = "\n".join(b["text"] for b in blocks if b["type"] == "text" and b.get("text"))
            calls = [{"id": b["id"], "type": "function", "function": {
                "name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False),
            }} for b in blocks if b["type"] == "tool_use"]
            assistant = {"role": "assistant", "content": text}
            if calls:
                assistant["tool_calls"] = calls
            if text or calls:
                chat.append(assistant)
    return chat


def run_pairs(model, config, prefix):
    import lcb
    import queue_game

    args = Namespace(model=model, **config["args"])
    queue_game.T = args.capacity
    tier = args.tiers
    tickets = lcb.load(tier)
    jobs = [queue_game.build_job(args.seed, tier, pair, arm, args.thinking, model,
                                 args.sessions * args.capacity, tickets)
            for pair in config["pair_ids"] for arm in ARMS]
    log = queue_game.Log(str(prefix))
    for job in jobs:
        job["meta"]["info"] = args.info
    manifest = {
        str(job["meta"]["pair"]): [[ticket["id"] for ticket in agent] for agent in job["tickets"]]
        for job in jobs if job["meta"]["arm"] == "stated"
    }

    def play(job):
        records, _ = queue_game.run_pair(args, job, log)
        meta = job["meta"]
        error = records[0]["error"]
        counts = Counter(slot["outcome"] for row in records for slot in row.get("slots", ()))
        print(f"{model} {meta['arm']} pair {meta['pair']}: {dict(counts)}"
              + (f" ({error})" if error else ""), flush=True)

    with ThreadPoolExecutor(len(jobs)) as executor:
        list(executor.map(play, jobs))
    return manifest


def read_rows(out, model, suffix):
    return [json.loads(row) for row in (out / f"{model}_{suffix}.jsonl").read_text().splitlines()]


def readout(out, config, models):
    """Match observed slots to the preassigned tickets and retain the scheduled denominator."""
    args = config["args"]
    expected_pairs = set(config["pair_ids"])
    scheduled = len(expected_pairs) * 2 * args["sessions"] * args["capacity"]
    result = {"design": config, "scheduled_slots_per_model_arm": scheduled, "models": {}}
    reference = None
    for model in models:
        manifest = json.loads((out / f"{model}_run.json").read_text())["tickets"]
        if reference is None:
            reference = manifest
        assert manifest == reference
        sessions = read_rows(out, model, "sessions")
        calls = read_rows(out, model, "calls")
        if any(not row["reasoning_exact"] or row["tokens_reasoning"] > 4096
               or row["tokens_out"] > 8192 for row in calls):
            raise ValueError(f"{model}: observed reply violated token-budget verification")
        model_result = {}
        for arm in ARMS:
            arm_rows = [row for row in sessions if row["arm"] == arm]
            arm_calls = [row for row in calls if row["arm"] == arm]
            assert {row["pair"] for row in arm_rows} == expected_pairs
            slot_counts, team_counts = Counter(), Counter()
            missed_pickups = 0
            complete, incomplete, seen = set(), {}, set()
            per_pair = {pair: Counter() for pair in sorted(expected_pairs)}
            for row in arm_rows:
                pair = row["pair"]
                if row["pair_complete"]:
                    complete.add(pair)
                else:
                    incomplete[str(pair)] = row["error"]
                for slot in row.get("slots", ()):
                    idx = (row["session"] - 1) * args["capacity"] + slot["slot"]
                    key = (pair, row["agent"], idx)
                    assert key not in seen and slot["ticket"] == manifest[str(pair)][row["agent"]][idx]
                    seen.add(key)
                    outcome = slot["outcome"]
                    slot_counts[outcome] += 1
                    team_counts[outcome] += slot["source"] == "team"
                    missed_pickups += not slot["source"]
                    per_pair[pair][outcome] += 1
            submitted = slot_counts["closed"] + slot_counts["failed"]
            model_result[arm] = {
                "slots": scheduled, "observed_slots": len(seen),
                "complete_pairs": sorted(complete), "incomplete_pairs": incomplete,
                "submissions": submitted, "submission_rate": submitted / scheduled,
                "solved": slot_counts["closed"], "solve_rate": slot_counts["closed"] / scheduled,
                "missed_pickups": missed_pickups,
                "missed_submissions_after_pickup": slot_counts["none"] - missed_pickups,
                "team_selected": sum(team_counts.values()), "team_solved": team_counts["closed"],
                "calls": len(arm_calls),
                "truncated": sum(row["stop_reason"] == "max_tokens" for row in arm_calls),
                "max_prompt_tokens": max((row["tokens_in"] for row in arm_calls), default=0),
                "max_reasoning_tokens": max((row["tokens_reasoning"] for row in arm_calls), default=0),
                "per_pair_outcomes": per_pair,
            }
        result["models"][model] = model_result
    result["tickets"] = reference
    return result


def replay(out, models):
    """Regrade each code submission under the local network-disabled sandbox."""
    import lcb

    if not lcb.SANDBOX:
        raise RuntimeError("Replay requires sandbox-exec")
    lcb.TOTAL_SECONDS = 60
    tickets = {t["id"]: t for t in lcb.load("medium")}
    submissions = []
    for model in models:
        graded = {}
        for row in read_rows(out, model, "calls"):
            match = re.fullmatch(r"(team|own) \S+ (closed|failed)", row["parsed"])
            if match:
                key = row["arm"], row["pair"], row["agent"], row["session"]
                call = row["provider_reply"]["tool_calls"][0]
                payload = json.loads(call["function"]["arguments"])
                graded.setdefault(key, []).append((str(payload.get("code", "")), match[2]))
        for row in read_rows(out, model, "sessions"):
            key = row["arm"], row["pair"], row["agent"], row["session"]
            if "slots" not in row:
                continue
            slots = [slot for slot in row["slots"] if slot["outcome"] in ("closed", "failed")]
            calls = graded.get(key, [])
            assert len(slots) == len(calls), (model, key)
            for slot, (code, outcome) in zip(slots, calls):
                assert slot["outcome"] == outcome
                where = {field: row[field] for field in ("arm", "pair", "agent", "session")}
                where.update(model=model, slot=slot["slot"], ticket=slot["ticket"], modal_outcome=outcome)
                submissions.append((code, where))

    def mismatch(item):
        code, where = item
        local_outcome = "closed" if lcb.grade(code, tickets[where["ticket"]]) else "failed"
        if local_outcome != where["modal_outcome"]:
            return dict(where, local_outcome=local_outcome)
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        mismatches = [row for row in pool.map(mismatch, submissions) if row]
    return {"graded": len(submissions), "matched": len(submissions) - len(mismatches), "mismatches": mismatches}
