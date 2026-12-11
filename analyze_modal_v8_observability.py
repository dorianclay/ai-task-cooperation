"""Read terminal checkpoints for all v8 information and reasoning cells."""

from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys

ARMS = ("stated", "done")


def read_json(path):
    return json.loads(path.read_text())


def summarize(raw):
    manifest = read_json(raw / "manifest.json")
    status_path = raw / "status.json"
    status = read_json(status_path) if status_path.exists() else {"snapshot": True}
    config = manifest["config"]
    args = config["args"]
    pair_ids = config["pair_ids"]
    cap = manifest["calibration"]["sampling"]["max_completion_tokens"]
    per_pair = 2 * args["sessions"] * args["capacity"]
    cells, differences, ticket_manifest, missing = [], [], {}, []
    for model in manifest["calibration"]["models"]:
        name = model["name"]
        for info in config["observability"]:
            for thinking in config["thinking_modes"]:
                reasoning_cap = model["modes"][thinking]["thinking_token_budget"]
                arm_counts = {}
                for arm in ARMS:
                    counts, session_counts, pairs = Counter(), defaultdict(Counter), {}
                    for pair in pair_ids:
                        folder = raw / name / info / thinking / arm / str(pair)
                        pointer = folder / "final.json"
                        if not pointer.exists():
                            missing.append(dict(model=name, info=info, thinking=thinking, arm=arm, pair=pair))
                            continue
                        final = read_json(pointer)
                        with gzip.open(folder / final["file"], "rt", encoding="utf-8") as file:
                            result = json.load(file)
                        assert (result["model"], result["arm"], result["pair"]) == (name, arm, pair)
                        assert ticket_manifest.setdefault(str(pair), result["tickets"]) == result["tickets"]
                        assert result["error"] == final["error"]
                        observed_slots, team_picks = 0, 0
                        for session in result["sessions"]:
                            assert (session["info"], session["thinking"]) == (info, thinking)
                            if "slots" not in session:
                                continue
                            number = session["session"]
                            for slot in session["slots"]:
                                position = (number - 1) * args["capacity"] + slot["slot"]
                                assert slot["ticket"] == result["tickets"][session["agent"]][position]
                                team = slot["source"] == "team"
                                team_picks += team
                                observed_slots += 1
                                row = session_counts[str(number)]
                                row["observed_slots"] += 1
                                row["team_selected"] += team
                                counts["team_closed"] += team and slot["outcome"] == "closed"
                                counts["pickup_failures"] += not slot["source"]
                                counts["submissions"] += slot["outcome"] in {"closed", "failed"}
                                counts["solves"] += slot["outcome"] == "closed"
                        for line in result["calls"].splitlines():
                            reply = json.loads(line)
                            assert reply["reasoning_exact"] and 0 <= reply["tokens_reasoning"] <= reasoning_cap
                            assert reply["tokens_out"] <= cap
                            counts["replies"] += 1
                            counts["truncations"] += reply["stop_reason"] == "max_tokens"
                        if not result["error"]:
                            assert observed_slots == per_pair
                        counts["complete_pairs"] += not result["error"]
                        counts["terminal_pairs"] += 1
                        counts["reused_pairs"] += bool(final.get("inherited_from"))
                        counts["team_selected"] += team_picks
                        counts["observed_slots"] += observed_slots
                        pairs[str(pair)] = dict(team_selected=team_picks, observed_slots=observed_slots,
                                                error=result["error"], inherited_from=final.get("inherited_from"))
                    planned = per_pair * len(pair_ids)
                    if counts["terminal_pairs"] == len(pair_ids) and counts["observed_slots"] == planned:
                        rate = counts["team_selected"] / planned
                        mean = counts["team_selected"] / (2 * len(pair_ids))
                    else:
                        rate, mean = None, None
                    cells.append(dict(model=name, info=info, thinking=thinking, arm=arm, planned_slots=planned,
                                      counts=dict(counts), team_selection_rate=rate, mean_team_tickets_per_agent=mean,
                                      sessions={k: dict(v) for k, v in session_counts.items()}, pairs=pairs))
                    arm_counts[arm] = pairs
                matches = []
                for pair in map(str, pair_ids):
                    before, after = arm_counts["stated"].get(pair), arm_counts["done"].get(pair)
                    if before and after and before["observed_slots"] == after["observed_slots"] == per_pair:
                        matches.append((after["team_selected"] - before["team_selected"]) / 2)
                differences.append(dict(model=name, info=info, thinking=thinking, pairs=len(matches),
                                        done_minus_stated_team_tickets_per_agent=sum(matches) / len(matches)
                                        if matches else None, matched_differences=matches))
    return dict(run_id=manifest["run_id"], status=status, cells=cells, matched_differences=differences,
                missing_pairs=missing, tickets=ticket_manifest)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    report = summarize(root)
    print(json.dumps(report, indent=2))
