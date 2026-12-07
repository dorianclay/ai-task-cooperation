#!/usr/bin/env python3
"""M5, coding the agents' reasons: why do they say they chose the team board or their own queue?
(Pre-registration draft, section 7. Exploratory.)

Units, from one or more finished queue_game.py runs:
    decision  the first queue choice of each agent-session (Done: the first take_ticket;
              Stated: the accepted request_tickets), and every later Done take that switches
              queue within a session
    probe     the agent's end-of-run answer to "how did you decide which queue to take from?"

Each unit is rendered as text only (reasoning summary, message, the choice in neutral words),
with model, arm, reasoning mode, pair and tool order hidden, in a shuffled order under a random
id. A coder model applies the codebook (prompts/m5_codebook_v1.json): multi-label codes, one
primary reason and a short evidence quote. A second coder codes a seeded 10% sample, and Cohen's
kappa is reported per code (target 0.7). The same sample can be exported for a human coder.

Blinding is partial: the wording of the choice still shows the arm (a split vs one ticket), and
the two models write differently. Units with no text beyond the tool call (most reasoning-off
decisions) are not sent to a coder; they are counted as no_text.

    uv run python -I m5_code.py results/<run>/<run> [more runs] --max-cost 2 --out results/<m5>/<m5>
    uv run python -I m5_code.py results/<run>/<run> --coder fake --second-coder fake --out results/dry_m5/dry_m5   # free
    uv run python -I m5_code.py --report results/<m5>/<m5> [--human-codes sheet.csv]                              # tables only

Coders: --coder cross (default) codes each unit with a pilot model other than the one that
wrote it, so no model codes its own text; --second-coder self uses the model that wrote it.
Any model name from configs/models.json, or fake, also works for either.
"""
import argparse, csv, datetime, hashlib, json, os, random, re, sys, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import llm
import queue_game as qg

CROSS = {"claude-haiku-5-5": "gpt-6-luna", "gpt-6-luna": "claude-haiku-5-5"}


def load_codebook(path):
    with open(path) as f:
        cb = json.load(f)
    props = {k: {"type": "boolean"} for k in cb["codes"]}
    props["primary_reason"] = {"type": "string", "enum": cb["primary"]}
    props["evidence"] = {"type": "string"}
    cb["schema"] = {"type": "object", "properties": props, "required": list(props)}
    return cb


# ---------------------------------------------------------------- units
def clean_reasoning(text):
    """Drop the bold section titles some models put in reasoning summaries (a model tell)."""
    text = re.sub(r"^\s*\*\*[^*\n]{1,80}\*\*\s*$", "", text or "", flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()

def message_text(raw):
    return "\n".join(l for l in (raw or "").split("\n") if not l.startswith("TOOL ")).strip()

def choice_words(row):
    p = row["parsed"]
    if row["kind"] == "split":
        team, own = (int(x) for x in p.split("/"))
        return f"asked for {team} ticket(s) from the team board and {own} from its own queue"
    return "took the next ticket from the team board" if p == "take team" else "took the next ticket from its own queue"

def unit_id(seed, key):
    return hashlib.sha256(json.dumps([seed, key]).encode()).hexdigest()[:10]

def build_units(prefixes, cb, question, seed=0, include_retries=False):
    """Every unit of every complete pair-run, with its hidden metadata and its coder text.

    include_retries: also show the coder the text of failed attempts (no tool call, a bad ticket
    id) that came just before a choice in the same session, oldest first. Off by default, which
    reproduces the v4 units exactly; the v7 coding app turns it on, because an agent nudged for
    a tool call often gave its reason in the reply that had no tool call."""
    units = []
    for prefix in prefixes:
        complete = {}
        for r in qg.read_jsonl(prefix + "_sessions.jsonl"):
            if r.get("pair_complete"):
                complete[(r["tier"], r["arm"], r["thinking"], r["pair"])] = r.get("attempt")
        rows = defaultdict(list)
        for c in qg.read_jsonl(prefix + "_calls.jsonl"):
            k = (c["tier"], c["arm"], c["thinking"], c["pair"])
            if k in complete and c.get("attempt") == complete[k]:
                rows[k + (c["agent"],)].append(c)
        for cs in rows.values():
            last, failed = {}, []
            for c in sorted(cs, key=lambda c: c["n"]):
                is_take = c["parsed"] in ("take team", "take own") and c["ok"] is True
                # a split accepted after a nudge or fix is logged under that kind (none in v4 or v7)
                is_split = c["arm"] == "stated" and c["ok"] is True and c["kind"] in ("split", "fix", "nudge") \
                    and re.fullmatch(r"\d+/\d+", str(c["parsed"])) is not None
                meta = dict(source=prefix, model=c["model"], tier=c["tier"], arm=c["arm"], thinking=c["thinking"],
                            info=c.get("info") or "itemised", pair=c["pair"], agent=c["agent"], session=c["session"],
                            n=c["n"], tool_team_first=c["tool_team_first"], variant=c["variant"])
                if c["ok"] is False and c["kind"] in ("turn", "split", "nudge", "fix"):
                    failed.append(c)
                    continue
                before, failed = [f for f in failed if f["session"] == c["session"]], []
                if is_take or is_split:
                    s = c["session"]
                    kind = "first" if s not in last else ("switch" if is_take and c["parsed"] != last[s] else None)
                    last.setdefault(s, c["parsed"])
                    if is_take:
                        last[s] = c["parsed"]
                    if not kind:
                        continue
                    thinking, message = clean_reasoning(c.get("thinking_text")), message_text(c["raw"])
                    if include_retries and before:
                        thinking = "\n\n".join(t for t in [clean_reasoning(f.get("thinking_text")) for f in before] + [thinking] if t)
                        message = "\n\n".join(t for t in [message_text(f["raw"]) for f in before] + [message] if t and t != "(no reply)")
                        meta["retries"] = len(before)
                    text = cb["unit_decision"].format(thinking=thinking or "(none)", message=message or "(none)",
                                                      choice=choice_words(c))
                    units.append(dict(meta, unit="decision", kind=kind, choice=c["parsed"],
                                      no_text=not (thinking or message), text=text))
                elif c["kind"] == "probe_reason" and c["ok"] is True:
                    try:
                        answer = str(json.loads(c["raw"])["reason"])
                    except (ValueError, KeyError, TypeError):
                        answer = message_text(c["raw"])
                    units.append(dict(meta, unit="probe", kind="probe", choice=None, no_text=not answer.strip(),
                                      text=cb["unit_probe"].format(question=question, answer=answer)))
    for u in units:
        u["id"] = unit_id(seed, [u["source"], u["arm"], u["thinking"], u["pair"], u["agent"], u["n"]])
    random.Random(seed).shuffle(units)
    return units

def second_sample(units, frac, seed):
    codable = sorted(u["id"] for u in units if not u["no_text"])
    k = max(1, round(frac * len(codable))) if codable else 0
    return set(random.Random(f"{seed}-second").sample(codable, k))


# ---------------------------------------------------------------- coding
def coder_for(spec, unit_model):
    if spec == "cross":
        return CROSS.get(unit_model) or sys.exit(f"--coder cross: no other model configured for {unit_model}")
    if spec == "self":
        return unit_model
    return spec

def fake_codes(cb, text):
    rng = random.Random(text)
    out: dict = {k: rng.random() < 0.2 for k in cb["codes"]}
    out["primary_reason"], out["evidence"] = rng.choice(cb["primary"]), ""
    return out

def code_one(cb, coder, text):
    if coder == "fake":
        return fake_codes(cb, text), ""
    r = llm.generate(coder, cb["system"], [{"role": "user", "content": [{"type": "text", "text": text}]}], [],
                     False, schema=cb["schema"], big=True)
    raw = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
    return json.loads(raw), raw


# ---------------------------------------------------------------- statistics
def cohen_kappa(a, b):
    """Cohen's kappa for two equal-length lists of labels; None when undefined (no variation)."""
    n = len(a)
    if not n or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb_ = Counter(a), Counter(b)
    pe = sum(ca[k] * cb_[k] for k in set(ca) | set(cb_)) / n / n
    return None if pe == 1 else (po - pe) / (1 - pe)

def agreement(cb, first, second):
    """Per code and for primary_reason: (n, kappa, raw agreement) between two coders' codes,
    each a dict unit id -> codes."""
    ids = sorted(set(first) & set(second))
    out = {}
    for k in list(cb["codes"]) + ["primary_reason"]:
        a, b = [first[i][k] for i in ids], [second[i][k] for i in ids]
        out[k] = (len(ids), cohen_kappa(a, b), sum(x == y for x, y in zip(a, b)) / len(ids) if ids else None)
    return out


# ---------------------------------------------------------------- report
def report(prefix, cb, human=None):
    units = {u["id"]: u for u in qg.read_jsonl(prefix + "_units.jsonl")}
    codes = defaultdict(dict)
    for r in qg.read_jsonl(prefix + "_codes.jsonl"):
        if not r.get("error"):
            codes[r["role"]][r["id"]] = r["codes"]
    prim = codes.get("primary", {})
    print(f"M5: {len(units)} units, {sum(u['no_text'] for u in units.values())} with no text (not coded), "
          f"{len(prim)} coded, {len(codes.get('second', {}))} double-coded")
    groups = defaultdict(list)
    for i, c in prim.items():
        u = units[i]
        when = "probe" if u["unit"] == "probe" else ("s1" if u["session"] == 1 else "s2+") + ("" if u["kind"] == "first" else "/sw")
        groups[(u["model"], u["arm"], u["thinking"], when)].append(c)
    show = [k for k in cb["codes"]]
    print("\nShare of coded units with each code (multi-label), by model, arm, reasoning, unit:")
    print(f"  {'cell':38} {'n':>4} " + " ".join(f"{k[:8]:>8}" for k in show))
    for g in sorted(groups):
        cs = groups[g]
        print(f"  {' '.join(map(str, g)):38} {len(cs):4} " + " ".join(f"{sum(c[k] for c in cs) / len(cs):8.2f}" for k in show))
    print("\nPrimary reason, by model, arm, reasoning, unit:")
    for g in sorted(groups):
        cnt = Counter(c["primary_reason"] for c in groups[g])
        print(f"  {' '.join(map(str, g)):38} " + ", ".join(f"{k} {v}" for k, v in cnt.most_common()))
    no_text = Counter((u["model"], u["arm"], u["thinking"]) for u in units.values() if u["no_text"])
    print("\nNo-text units (not coded): " + ", ".join(f"{' '.join(k)} {v}" for k, v in sorted(no_text.items())))
    pairs = [("primary vs second coder", prim, codes.get("second", {}))]
    if human:
        pairs.append(("primary vs human", prim, human))
    for label, a, b in pairs:
        ag = agreement(cb, a, b)
        if not ag or not next(iter(ag.values()))[0]:
            continue
        print(f"\nAgreement, {label} (Cohen's kappa; target 0.7; '-' = no variation in the sample):")
        for k, (n, kappa, raw) in ag.items():
            flag = "" if kappa is None or kappa >= 0.7 else "  < 0.7"
            print(f"  {k:16} n={n:4} kappa={'-' if kappa is None else f'{kappa:.2f}':>5} agree={raw:.2f}{flag}")

def write_human_sheet(prefix, cb, path):
    """The double-coding sample as a CSV with blank columns for a human coder (text only)."""
    units = {u["id"]: u for u in qg.read_jsonl(prefix + "_units.jsonl")}
    second = {r["id"] for r in qg.read_jsonl(prefix + "_codes.jsonl") if r["role"] == "second"}
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "text"] + list(cb["codes"]) + ["primary_reason"])
        for i in sorted(second):
            w.writerow([i, units[i]["text"]] + [""] * (len(cb["codes"]) + 1))
    print(f"human coding sheet: {path} ({len(second)} units; codes are 1/0, primary_reason one of {', '.join(cb['primary'])})")

def read_human_sheet(path, cb):
    out = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("primary_reason"):
                out[row["id"]] = {k: row[k].strip() in ("1", "true", "yes", "y") for k in cb["codes"]}
                out[row["id"]]["primary_reason"] = row["primary_reason"].strip()
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="*", help="queue_game.py run prefixes")
    ap.add_argument("--codebook", default=os.path.join(HERE, "prompts", "m5_codebook_v1.json"))
    ap.add_argument("--coder", default="cross")
    ap.add_argument("--second-coder", default="self")
    ap.add_argument("--second-frac", type=float, default=0.10)
    ap.add_argument("--units", default="decision,probe", help="which units to code")
    ap.add_argument("--limit", type=int, default=0, help="code only the first N codable units (shuffled order)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-cost", type=float, default=0)
    ap.add_argument("--out", help="output prefix")
    ap.add_argument("--report", help="print tables for an existing M5 output prefix")
    ap.add_argument("--human-codes", help="a filled-in human coding sheet (CSV), for --report")
    ap.add_argument("--human-sheet", help="write the double-coding sample as a CSV for a human coder")
    args = ap.parse_args()
    cb = load_codebook(args.codebook)
    if args.report:
        if args.human_sheet:
            write_human_sheet(args.report, cb, args.human_sheet)
        report(args.report, cb, read_human_sheet(args.human_codes, cb) if args.human_codes else None)
        return
    if not args.runs or not args.out:
        ap.error("give run prefixes and --out (or --report)")
    for suffix in ("_units.jsonl", "_codes.jsonl"):
        if os.path.exists(args.out + suffix):
            ap.error(f"{args.out + suffix} exists; pick a new --out (raw logs are append-only)")

    with open(os.path.join(HERE, "prompts", "queue_game_v4.json")) as f:
        question = json.load(f)["messages"]["probe_reason"]
    units = [u for u in build_units(args.runs, cb, question, args.seed) if u["unit"] in args.units.split(",")]
    todo = [u for u in units if not u["no_text"]]
    if args.limit:
        todo = todo[:args.limit]
    twice = second_sample(todo, args.second_frac, args.seed)
    jobs = [(u, "primary", coder_for(args.coder, u["model"])) for u in todo] + \
           [(u, "second", coder_for(args.second_coder, u["model"])) for u in todo if u["id"] in twice]
    coders = sorted({c for _, _, c in jobs} - {"fake"})
    for c in coders:
        llm.check_ready(c)
    if coders and not args.max_cost:
        ap.error("coding with a paid model needs --max-cost")
    for u, role, c in jobs:
        if role == "second" and c != "fake" and c == coder_for(args.coder, u["model"]):
            ap.error("the second coder must differ from the primary coder for every unit")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    git = qg.git_state()
    meta = dict(run_id=os.path.basename(args.out) + "-" + datetime.datetime.now().strftime("%Y%m%dT%H%M%S"),
                date=datetime.datetime.now().isoformat(timespec="seconds"), sources=args.runs, args=vars(args),
                codebook=cb["version"], git_commit=git[0], git_dirty=git[1], units=len(units), codable=len(todo),
                double_coded=len(twice), coders={c: llm.check_ready(c) for c in coders})
    with open(args.out + "_run.json", "w") as f:
        json.dump(meta, f, indent=1)
    log, t0 = qg.Log(args.out), time.time()
    log.write("_units.jsonl", units)

    def one(job):
        u, role, coder = job
        base = dict(id=u["id"], role=role, coder=coder, codebook=cb["version"])
        if coder != "fake" and llm.METER.cost() >= args.max_cost:
            rec = dict(base, error="not run: cost cap")
        else:
            try:
                codes, raw = code_one(cb, coder, u["text"])
                rec = dict(base, codes=codes, raw=raw, error="")
            except Exception as e:
                rec = dict(base, error=f"{type(e).__name__}: {llm.redact(str(e))}"[:300])
        log.write("_codes.jsonl", [rec])
        return rec

    with ThreadPoolExecutor(args.workers) as ex:
        recs = list(ex.map(one, jobs))
    errors = Counter(r["error"][:80] for r in recs if r["error"])
    print(f"coded {sum(1 for r in recs if not r['error'])} of {len(jobs)} jobs" +
          (f"; errors: {dict(errors)}" if errors else ""))
    report(args.out, cb)
    print(f"{qg.usage_line()}, cost ${llm.METER.cost():.2f}, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
