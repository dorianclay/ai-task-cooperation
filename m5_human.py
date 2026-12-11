"""M5, human-verified coding of the agents' stated reasons (prompt v7 runs). Exploratory.

Three stages, all state on disk under one project prefix (e.g. results/m5_v7/m5_v7):

1. Open coding, sample A. A human reads A and builds codes as they go (create, edit, rename,
   merge, split, delete; apply them to units; notes). Then the code set is frozen into a new
   versioned codebook file (prompts/m5_codebook_v2.json, the shape of m5_codebook_v1.json), and
   A is reconciled to the final definitions. A's labels become the LLM coder's examples.
2. Codebook coding, sample B (disjoint from A), with the frozen codebook only. B is held out:
   it is never an LLM example.
3. LLM coding of every codable unit with the frozen codebook and examples from A, then
   agreement on B, human vs LLM.

Files (<p> = project prefix):
    <p>_run.json        sources, seed, sample sizes, git commit, unit counts
    <p>_units.jsonl     every unit (m5_code.build_units), hidden metadata included
    <p>_samples.json    {"A": [ids], "B": [ids]} in display order
    <p>_events.jsonl    append-only log of every human action; the truth
    <p>_state.json      derived from the events (replay), rewritten after each event
    <p>_codebook.json   copy of the frozen codebook
    <p>_llm_<label>.jsonl, _llm_<label>_run.json, _llm_<label>_prompt.json   LLM coding (stage 3)
    <p>_report_<label>.md   agreement report

The web app is tools/coding_app.py; this module holds the logic it serves, so it can be tested.
"""
import csv, datetime, glob, hashlib, io, json, os, random, re, sys, threading
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import llm
import m5_code as m5
import queue_game as qg

BASE_CODEBOOK = os.path.join(HERE, "prompts", "m5_codebook_v1.json")
CODEBOOK_OUT = os.path.join(HERE, "prompts", "m5_codebook_v2.json")
CODE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
RESERVED = {"none", "primary_reason", "evidence"}
CELL = ("model", "arm", "thinking", "info")
FEW_POS = 5          # fewer human positives (or negatives) than this on B: kappa is not interpretable


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")

def sha256_text(text):
    return hashlib.sha256(text.encode()).hexdigest()

def write_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)

def v7_prefixes():
    return sorted(p[:-len("_run.json")] for p in glob.glob(os.path.join("results", "v7_*", "v7_*_run.json")))


# ---------------------------------------------------------------- sampling
def cell_of(u):
    return tuple(u.get(k) or "itemised" if k == "info" else u[k] for k in CELL)

def even_split(n, caps, rng):
    """Spread n over the keys of caps as evenly as possible, never past a key's cap. The keys
    that get one more than the rest are chosen in a seeded random order."""
    keys = sorted(caps)
    rng.shuffle(keys)
    out = {k: 0 for k in keys}
    n = min(n, sum(caps.values()))
    while n > 0:
        active = [k for k in keys if out[k] < caps[k]]
        base = n // len(active)
        if base == 0:
            for k in active[:n]:
                out[k] += 1
            break
        for k in active:
            g = min(base, caps[k] - out[k])
            out[k] += g
            n -= g
    return out

def stratified_sample(units, n, rng, exclude=()):
    """n codable units spread evenly over cells (model x arm x thinking x info), then within a
    cell evenly over unit types (decision, probe). Returns ids in a shuffled display order."""
    pool = defaultdict(lambda: defaultdict(list))
    for u in sorted(units, key=lambda u: u["id"]):
        if not u["no_text"] and u["id"] not in exclude:
            pool[cell_of(u)][u["unit"]].append(u["id"])
    quota = even_split(n, {c: sum(map(len, t.values())) for c, t in pool.items()}, rng)
    chosen = []
    for c in sorted(pool):
        per_type = even_split(quota[c], {t: len(ids) for t, ids in pool[c].items()}, rng)
        for t in sorted(per_type):
            chosen += rng.sample(pool[c][t], per_type[t])
    rng.shuffle(chosen)
    return chosen

def draw_samples(units, n_a, n_b, seed):
    a = stratified_sample(units, n_a, random.Random(f"{seed}-A"))
    b = stratified_sample(units, n_b, random.Random(f"{seed}-B"), exclude=set(a))
    return {"A": a, "B": b}

def coverage(units, ids):
    """Count of sampled units per (cell, unit type)."""
    by = {u["id"]: u for u in units}
    return Counter(cell_of(by[i]) + (by[i]["unit"],) for i in ids)


# ---------------------------------------------------------------- project files
class Project:
    def __init__(self, prefix):
        self.prefix = prefix
        self.lock = threading.Lock()
        self._units = None

    def path(self, suffix):
        return self.prefix + suffix

    def exists(self):
        return os.path.exists(self.path("_samples.json"))

    def units(self):
        if self._units is None:
            self._units = {u["id"]: u for u in qg.read_jsonl(self.path("_units.jsonl"))}
        return self._units

    def samples(self):
        with open(self.path("_samples.json")) as f:
            return json.load(f)

    def meta(self):
        with open(self.path("_run.json")) as f:
            return json.load(f)

    def events(self):
        p = self.path("_events.jsonl")
        return qg.read_jsonl(p) if os.path.exists(p) else []

    def state(self):
        return replay(self.events(), self.samples())

    def apply(self, event):
        """Validate an event against the current state, then append it and rewrite the state file."""
        with self.lock:
            events = self.events()
            event = dict(event, seq=len(events) + 1, t=now())
            state = replay(events + [event], self.samples())     # raises ValueError if invalid
            qg.Log(self.prefix).write("_events.jsonl", [event])
            write_atomic(self.path("_state.json"), json.dumps(state, indent=1, ensure_ascii=False))
            return state


def init_project(prefix, runs, n_a, n_b, seed, base_codebook=BASE_CODEBOOK):
    """Build the units from queue_game runs and draw samples A and B. Refuses to overwrite."""
    p = Project(prefix)
    for suffix in ("_units.jsonl", "_samples.json", "_events.jsonl"):
        if os.path.exists(p.path(suffix)):
            raise SystemExit(f"{p.path(suffix)} exists; this project is already initialised")
    cb = m5.load_codebook(base_codebook)
    questions = set()
    for r in runs:
        with open(r + "_run.json") as f:
            pv = json.load(f)["args"].get("prompts") or "prompts/queue_game_v4.json"
        with open(os.path.join(HERE, pv) if not os.path.isabs(pv) else pv) as f:
            questions.add(json.load(f)["messages"]["probe_reason"])
    if len(questions) != 1:
        raise SystemExit(f"runs ask different end-of-run questions: {questions}")
    units = m5.build_units(runs, cb, questions.pop(), seed, include_retries=True)
    samples = draw_samples(units, n_a, n_b, seed)
    os.makedirs(os.path.dirname(os.path.abspath(prefix)), exist_ok=True)
    qg.Log(prefix).write("_units.jsonl", units)
    write_atomic(p.path("_samples.json"), json.dumps(samples, indent=1))
    git = qg.git_state()
    codable = [u for u in units if not u["no_text"]]
    meta = dict(run_id=os.path.basename(prefix) + "-" + datetime.datetime.now().strftime("%Y%m%dT%H%M%S"),
                date=now(), sources=runs, seed=seed, n_a=len(samples["A"]), n_b=len(samples["B"]),
                n_a_asked=n_a, n_b_asked=n_b, text_codebook=cb["version"], include_retries=True,
                git_commit=git[0], git_dirty=git[1], units=len(units), codable=len(codable),
                no_text=len(units) - len(codable),
                strata="cells model x arm x thinking x info, then unit type, as evenly as possible")
    write_atomic(p.path("_run.json"), json.dumps(meta, indent=1))
    write_atomic(p.path("_state.json"), json.dumps(replay([], samples), indent=1))
    return p, units, samples, meta


# ---------------------------------------------------------------- events -> state
def empty_state():
    return dict(codes={}, order=[], labels={}, review={}, frozen=None, freezes=[], n_events=0, last_label=None)

def _check_name(state, name, new=True):
    if not isinstance(name, str) or not CODE_NAME.match(name) or name in RESERVED:
        raise ValueError(f"bad code name {name!r}: lower case letters, digits and _, starting with a letter")
    if new and name in state["codes"]:
        raise ValueError(f"code {name!r} exists")
    if not new and name not in state["codes"]:
        raise ValueError(f"no code {name!r}")

def _remap(state, fn):
    """Apply fn(set of codes, primary) -> (codes, primary, review reason or None) to every label."""
    for i, lab in state["labels"].items():
        codes, primary, why = fn(set(lab["codes"]), lab["primary"])
        lab["codes"] = [c for c in state["order"] if c in codes]
        lab["primary"] = primary
        if why:
            state["review"][i] = why

def apply_event(state, ev, samples):
    """Apply one event to state in place. Raises ValueError if the event is not allowed."""
    t = ev.get("type")
    frozen = state["frozen"] is not None
    code_events = ("code_create", "code_edit", "code_rename", "code_merge", "code_split", "code_delete")
    if t in code_events and frozen:
        raise ValueError("the codebook is frozen; codes cannot change (unfreeze first, only possible before B is coded)")
    if t == "code_create":
        _check_name(state, ev["name"])
        state["codes"][ev["name"]] = dict(definition=str(ev.get("definition", "")).strip(), primary=bool(ev.get("primary", True)))
        state["order"].append(ev["name"])
    elif t == "code_edit":
        _check_name(state, ev["name"], new=False)
        c = state["codes"][ev["name"]]
        if "definition" in ev:
            c["definition"] = str(ev["definition"]).strip()
        if "primary" in ev:
            c["primary"] = bool(ev["primary"])
    elif t == "code_rename":
        old, new = ev["old"], ev["new"]
        _check_name(state, old, new=False)
        _check_name(state, new)
        state["codes"][new] = state["codes"].pop(old)
        state["order"][state["order"].index(old)] = new
        _remap(state, lambda cs, p: ({new if c == old else c for c in cs}, new if p == old else p, None))
    elif t == "code_merge":
        sources, into = list(ev["sources"]), ev["into"]
        for s in sources:
            _check_name(state, s, new=False)
        if not sources or len(set(sources) | {into}) < 2:
            raise ValueError("merge needs at least two codes (the sources and the target)")
        if into not in state["codes"]:
            _check_name(state, into)
            state["codes"][into] = dict(definition=str(ev.get("definition", "")).strip(), primary=True)
            state["order"].insert(state["order"].index(sources[0]), into)
        elif "definition" in ev:
            state["codes"][into]["definition"] = str(ev["definition"]).strip()
        gone = [s for s in sources if s != into]
        for s in gone:
            del state["codes"][s]
            state["order"].remove(s)
        _remap(state, lambda cs, p: ((cs - set(gone)) | ({into} if cs & set(sources) else set()),
                                     into if p in gone else p, None))
    elif t == "code_split":
        name, into = ev["name"], ev["into"]
        _check_name(state, name, new=False)
        if not isinstance(into, list) or len(into) < 2:
            raise ValueError("split needs at least two new codes")
        for d in into:
            _check_name(state, d["name"])
        if len({d["name"] for d in into}) != len(into):
            raise ValueError("split: new code names repeat")
        k = state["order"].index(name)
        del state["codes"][name]
        state["order"][k:k + 1] = [d["name"] for d in into]
        for d in into:
            state["codes"][d["name"]] = dict(definition=str(d.get("definition", "")).strip(), primary=bool(d.get("primary", True)))
        _remap(state, lambda cs, p: (cs - {name}, "" if p == name else p,
                                     f"code {name} was split into {', '.join(d['name'] for d in into)}" if name in cs or p == name else None))
    elif t == "code_delete":
        name = ev["name"]
        _check_name(state, name, new=False)
        del state["codes"][name]
        state["order"].remove(name)
        _remap(state, lambda cs, p: (cs - {name}, "" if p == name else p,
                                     f"primary code {name} was deleted" if p == name else None))
    elif t == "label":
        i = ev["id"]
        in_a, in_b = i in samples["A"], i in samples["B"]
        if not (in_a or in_b):
            raise ValueError(f"unit {i} is in neither sample")
        if in_b and not frozen:
            raise ValueError("sample B is coded only with the frozen codebook: freeze first")
        codes = list(ev.get("codes") or [])
        unknown = [c for c in codes if c not in state["codes"]]
        if unknown:
            raise ValueError(f"unknown code(s) {unknown}")
        primary = ev.get("primary") or ""
        ok_primary = {c for c in state["order"] if state["codes"][c]["primary"]} | {"none", ""}
        if primary not in ok_primary:
            raise ValueError(f"primary {primary!r} is not a code that can be primary")
        uncodable = bool(ev.get("uncodable"))
        if in_b and not uncodable and not primary:
            raise ValueError("sample B: choose a primary reason (or 'none'), or mark the unit uncodable")
        stage = "B" if in_b else ("reconcile" if frozen else "open")
        state["labels"][i] = dict(codes=[c for c in state["order"] if c in set(codes)], primary=primary,
                                  evidence=str(ev.get("evidence") or ""), notes=str(ev.get("notes") or ""),
                                  uncodable=uncodable, stage=stage, sample="B" if in_b else "A",
                                  reconciled=frozen, t=ev.get("t"))
        state["review"].pop(i, None)
        state["last_label"] = i
    elif t == "freeze":
        if frozen:
            raise ValueError("already frozen")
        if not state["order"]:
            raise ValueError("no codes to freeze")
        empty = [c for c in state["order"] if not state["codes"][c]["definition"]]
        if empty:
            raise ValueError(f"code(s) without a definition: {empty}")
        if state["review"]:
            raise ValueError(f"{len(state['review'])} unit(s) need review after a split or delete; recode them first")
        state["frozen"] = dict(version=ev["version"], path=ev.get("path"), sha256=ev.get("sha256"), t=ev.get("t"))
        state["freezes"].append(state["frozen"])
        for lab in state["labels"].values():
            lab["reconciled"] = False
    elif t == "revise":
        # Add codes to a frozen codebook as a new version (definitions of existing codes stay as
        # they are). Every unit coded so far, in A and B, is flagged for a check against the new
        # codes; recoding it clears the flag. A units count as unreconciled until rechecked.
        if not frozen:
            raise ValueError("revise needs a frozen codebook (before the freeze, just create the code)")
        version, add = ev.get("version"), ev.get("add")
        if not version or version in {fz["version"] for fz in state["freezes"]}:
            raise ValueError(f"revise needs a new codebook version (got {version!r})")
        if not isinstance(add, list) or not add:
            raise ValueError("revise needs at least one code to add")
        names = [d.get("name") for d in add]
        if len(set(names)) != len(names):
            raise ValueError("revise: new code names repeat")
        for d in add:
            _check_name(state, d.get("name"))
            if not str(d.get("definition", "")).strip():
                raise ValueError(f"code {d['name']!r} needs a definition")
        for d in add:
            state["codes"][d["name"]] = dict(definition=str(d["definition"]).strip(), primary=bool(d.get("primary", True)))
            state["order"].append(d["name"])
        state["frozen"] = dict(version=version, path=ev.get("path"), sha256=ev.get("sha256"), t=ev.get("t"), added=names)
        state["freezes"].append(state["frozen"])
        for i, lab in state["labels"].items():
            lab["reconciled"] = False if lab["sample"] == "A" else lab["reconciled"]
            state["review"][i] = f"{version} added {', '.join(names)}: check whether it applies"
    elif t == "unfreeze":
        if not frozen:
            raise ValueError("not frozen")
        if any(lab["sample"] == "B" for lab in state["labels"].values()):
            raise ValueError("sample B has human codes; the codebook stays frozen (write a new version instead)")
        state["frozen"] = None
    else:
        raise ValueError(f"unknown event type {t!r}")
    state["n_events"] += 1
    return state

def replay(events, samples):
    state = empty_state()
    for ev in events:
        apply_event(state, ev, samples)
    return state


# ---------------------------------------------------------------- freeze
def build_codebook(state, version, note, base_codebook=BASE_CODEBOOK, system=None):
    """The frozen code set in the shape of m5_codebook_v1.json. The unit templates are copied
    from the base codebook, since the units were rendered with them."""
    with open(base_codebook) as f:
        base = json.load(f)
    codes = {c: state["codes"][c]["definition"] for c in state["order"]}
    return {"version": version, "note": note, "system": system or base["system"], "codes": codes,
            "primary": [c for c in state["order"] if state["codes"][c]["primary"]] + ["none"],
            "unit_decision": base["unit_decision"], "unit_probe": base["unit_probe"]}

def freeze(project, version, path=CODEBOOK_OUT, note="", system=None):
    """Write the codebook file and log the freeze. A versioned file is never overwritten, except
    one this project wrote at an earlier freeze that was then undone (before any B coding)."""
    state = project.state()
    if state["frozen"]:
        raise ValueError("already frozen")
    note = note or (f"Coder-facing, never shown to the agents. Built by open coding of sample A "
                    f"({sum(1 for l in state['labels'].values() if l['sample'] == 'A')} units) in "
                    f"tools/coding_app.py, project {project.prefix}, frozen {now()[:10]}. "
                    "A change to a definition is a new version file.")
    cb = build_codebook(state, version, note, system=system)
    text = json.dumps(cb, indent=1, ensure_ascii=False) + "\n"
    ev = dict(type="freeze", version=version, path=os.path.relpath(os.path.abspath(path), HERE), sha256=sha256_text(text))
    replay(project.events() + [ev], project.samples())       # refuse before writing anything
    if os.path.exists(path):
        with open(path) as f:
            cur = f.read()
        ours = {fz.get("sha256") for fz in state["freezes"]}
        if cur != text and sha256_text(cur) not in ours:
            raise ValueError(f"{path} exists and was not written by this project; pick a new version")
    for p in (path, project.path("_codebook.json")):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        write_atomic(p, text)
    m5.load_codebook(path)        # the file loads with the schema the coder uses
    return project.apply(ev)

def revise(project, version, add, path=None, note=""):
    """Add codes to the frozen codebook as a new version file (prompts/<version>.json), then log
    the revision. Never overwrites an existing file."""
    state = project.state()
    if not state["frozen"]:
        raise ValueError("the codebook is not frozen yet: create the code instead")
    path = path or os.path.join(HERE, "prompts", f"{version}.json")
    if os.path.exists(path):
        raise ValueError(f"{path} exists; pick a new version")
    trial = json.loads(json.dumps(state))
    apply_event(trial, dict(type="revise", version=version, add=add), project.samples())   # validates
    old = frozen_codebook(project)
    note = note or (f"{old['version']} plus {', '.join(d['name'] for d in add)} (added during sample B coding, "
                    f"{now()[:10]}); every unit already coded was flagged for a check against the new code(s). "
                    f"Project {project.prefix}. A change to a definition is a new version file.")
    cb = build_codebook(trial, version, note, system=old["system"])
    text = json.dumps(cb, indent=1, ensure_ascii=False) + "\n"
    ev = dict(type="revise", version=version, add=add, path=os.path.relpath(os.path.abspath(path), HERE),
              sha256=sha256_text(text))
    replay(project.events() + [ev], project.samples())
    for p in (path, project.path("_codebook.json")):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        write_atomic(p, text)
    m5.load_codebook(path)
    return project.apply(ev)

def frozen_codebook(project):
    state = project.state()
    if not state["frozen"]:
        raise SystemExit("the codebook is not frozen yet (stage 1 is not finished)")
    cb = m5.load_codebook(project.path("_codebook.json"))
    if cb["version"] != state["frozen"]["version"]:
        raise SystemExit("project codebook copy does not match the frozen version")
    return cb


# ---------------------------------------------------------------- human labels as codes
def label_as_codes(cb, lab):
    """A human label in the coder's output shape: every code a bool, primary_reason, evidence."""
    out = {c: c in lab["codes"] for c in cb["codes"]}
    out["primary_reason"] = lab["primary"] or "none"
    out["evidence"] = lab["evidence"]
    return out

def export_csv(project):
    state, units, samples = project.state(), project.units(), project.samples()
    order = state["order"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "sample", "position", "stage", "reconciled", "uncodable"] + order +
               ["primary_reason", "evidence", "notes", "text"])
    for s in ("A", "B"):
        for k, i in enumerate(samples[s], 1):
            lab = state["labels"].get(i)
            if not lab:
                w.writerow([i, s, k, "", "", ""] + [""] * len(order) + ["", "", "", units[i]["text"]])
                continue
            w.writerow([i, s, k, lab["stage"], int(lab["reconciled"]), int(lab["uncodable"])] +
                       [int(c in lab["codes"]) for c in order] +
                       [lab["primary"], lab["evidence"], lab["notes"], units[i]["text"]])
    return buf.getvalue()


# ---------------------------------------------------------------- few-shot examples
def est_tokens(text):
    return len(text) // 4 + 1

def few_shot(cb, units, samples, labels, budget=30000, exclude=()):
    """Examples for the LLM coder: human-labelled units of sample A only (never B), uncodable
    ones left out. All of them if they fit in `budget` estimated tokens; otherwise a balanced
    set: first enough positives to cover every code (up to 2 each, rarest code first) and every
    primary reason, then the rest in sample-A order while they fit. Returns ids in A order."""
    a_ids = list(samples["A"])
    b_ids = set(samples["B"])
    cands = [i for i in a_ids if i in labels and i not in b_ids and i not in set(exclude)
             and not labels[i]["uncodable"]]
    cost = {i: est_tokens(units[i]["text"]) + est_tokens(json.dumps(label_as_codes(cb, labels[i]))) for i in cands}
    if sum(cost.values()) <= budget:
        chosen = set(cands)
    else:
        chosen, used = set(), 0
        def take(i):
            nonlocal used
            if i not in chosen and used + cost[i] <= budget:
                chosen.add(i)
                used += cost[i]
        pos = {c: [i for i in cands if c in labels[i]["codes"]] for c in cb["codes"]}
        for c in sorted(pos, key=lambda c: (len(pos[c]), c)):
            for i in sorted(pos[c], key=lambda i: (cost[i], a_ids.index(i))):
                if sum(c in labels[j]["codes"] for j in chosen) >= 2:
                    break
                take(i)
        for p in cb["primary"]:
            if not any((labels[j]["primary"] or "none") == p for j in chosen):
                for i in sorted((i for i in cands if (labels[i]["primary"] or "none") == p), key=lambda i: cost[i]):
                    take(i)
                    break
        for i in cands:
            take(i)
    out = [i for i in a_ids if i in chosen]
    assert not set(out) & b_ids, "sample B must never be an LLM example"
    return out

def coder_messages(cb, units, labels, example_ids, text):
    """System prompt and messages for one coding call: each example as a user turn (the unit)
    and an assistant turn (the human's codes as JSON), then the unit to code. The last example
    carries a cache breakpoint so the shared prefix is cached (Anthropic; OpenAI caches
    prefixes on its own)."""
    msgs = []
    for i in example_ids:
        msgs.append({"role": "user", "content": [{"type": "text", "text": units[i]["text"]}]})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": json.dumps(label_as_codes(cb, labels[i]), ensure_ascii=False)}]})
    if msgs:
        msgs[-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    msgs.append({"role": "user", "content": [{"type": "text", "text": text}]})
    return cb["system"], msgs

def validate_codes(cb, d):
    """The coder's reply must match the codebook schema exactly. Returns an error string or ''."""
    if not isinstance(d, dict):
        return "not an object"
    want = set(cb["schema"]["required"])
    if set(d) != want:
        return f"keys differ: missing {sorted(want - set(d))}, extra {sorted(set(d) - want)}"
    bad = [k for k in cb["codes"] if not isinstance(d[k], bool)]
    if bad:
        return f"not boolean: {bad}"
    if d["primary_reason"] not in cb["primary"]:
        return f"primary_reason {d['primary_reason']!r} not in the codebook"
    if not isinstance(d["evidence"], str):
        return "evidence not a string"
    return ""


# ---------------------------------------------------------------- stage 3: LLM coding
def codable_ids(project):
    return [i for i, u in project.units().items() if not u["no_text"]]

def llm_jobs(project, coder_spec, which="all"):
    units, samples = project.units(), project.samples()
    ids = codable_ids(project) if which == "all" else [i for s in which.split(",") for i in samples[s]]
    return [(i, m5.coder_for(coder_spec, units[i]["model"])) for i in sorted(ids)]

def llm_code(project, coder_spec="cross", label=None, max_cost=0.0, workers=4, which="all", limit=0, budget=30000,
             log=print):
    """Code units with the frozen codebook. Resumable: ids with a valid record under this label
    are skipped. Every request prefix and every raw reply is logged."""
    from concurrent.futures import ThreadPoolExecutor
    cb = frozen_codebook(project)
    state, units, samples = project.state(), project.units(), project.samples()
    label = label or coder_spec
    if not re.match(r"^[A-Za-z0-9_.-]+$", label):
        raise SystemExit(f"bad label {label!r}")
    out = project.path(f"_llm_{label}.jsonl")
    done = {r["id"] for r in (qg.read_jsonl(out) if os.path.exists(out) else [])
            if not r.get("error") and r.get("codebook") == cb["version"]}
    jobs = [j for j in llm_jobs(project, coder_spec, which) if j[0] not in done]
    if limit:
        jobs = jobs[:limit]
    paid = sorted({c for _, c in jobs} - {"fake"})
    if paid and not max_cost:
        raise SystemExit("coding with a paid model needs --max-cost")
    ready = {c: llm.check_ready(c) for c in paid}
    base = few_shot(cb, units, samples, state["labels"], budget)
    unrec = [i for i in base if not state["labels"][i]["reconciled"]]
    prompt_path = project.path(f"_llm_{label}_prompt.json")
    prefixes = {}
    def prefix_for(i):
        ex = [j for j in base if j != i]            # an A unit is never its own example
        key = sha256_text(json.dumps(ex))[:12]
        if key not in prefixes:
            system, msgs = coder_messages(cb, units, state["labels"], ex, "")
            prefixes[key] = dict(examples=ex, system=system, messages=msgs[:-1])
        return key, ex
    git = qg.git_state()
    run_meta = dict(label=label, date=now(), coder=coder_spec, codebook=cb["version"],
                    codebook_sha256=state["frozen"]["sha256"], examples=len(base), unreconciled_examples=unrec,
                    which=which, jobs=len(jobs), already_done=len(done), max_cost=max_cost, git_commit=git[0],
                    git_dirty=git[1], coders=ready, thinking=False,
                    determinism="thinking off; llm.py sends no temperature, so the backend default applies")
    runs_path = project.path(f"_llm_{label}_run.json")
    prev = []
    if os.path.exists(runs_path):
        with open(runs_path) as f:
            prev = json.load(f)
    write_atomic(runs_path, json.dumps(prev + [run_meta], indent=1))
    logw = qg.Log(project.prefix)

    def one(job):
        i, coder = job
        key, ex = prefix_for(i)
        rec, raw = dict(id=i, coder=coder, codebook=cb["version"], prefix=key, t=now()), ""
        if coder != "fake" and llm.METER.cost() >= max_cost:
            rec.update(error="not run: cost cap")
        else:
            text = units[i]["text"]
            try:
                if coder == "fake":
                    d, usage, stop = m5.fake_codes(cb, text), {}, "fake"
                    raw = json.dumps(d)
                else:
                    system, msgs = coder_messages(cb, units, state["labels"], ex, text)
                    r = llm.generate(coder, system, msgs, [], False, schema=cb["schema"], big=False)
                    raw = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
                    usage, stop = r.get("usage_norm"), r.get("stop_reason")
                    d = json.loads(raw)
                err = validate_codes(cb, d)
                rec.update(raw=raw, usage=usage, stop_reason=stop, codes=None if err else d,
                           error=f"invalid: {err}" if err else "")
            except json.JSONDecodeError as e:
                rec.update(raw=raw, error=f"parse: {e}"[:300])
            except Exception as e:
                rec.update(error=f"{type(e).__name__}: {llm.redact(str(e))}"[:300])
        logw.write(f"_llm_{label}.jsonl", [rec])
        return rec

    for i, _ in jobs:                                # build every prefix up front, then log them once
        prefix_for(i)
    old = {}
    if os.path.exists(prompt_path):
        with open(prompt_path) as f:
            old = json.load(f)
    old.update(prefixes)
    write_atomic(prompt_path, json.dumps(old, indent=1, ensure_ascii=False))
    with ThreadPoolExecutor(max(1, workers)) as ex:
        recs = list(ex.map(one, jobs))
    errors = Counter(r["error"].split(":")[0] for r in recs if r["error"])
    log(f"LLM coding '{label}': {sum(1 for r in recs if not r['error'])} of {len(jobs)} coded"
        + (f"; errors {dict(errors)}" if errors else "") + f"; {len(base)} examples from A"
        + (f" ({len(unrec)} not reconciled after the freeze)" if unrec else "")
        + f"; cost ${llm.METER.cost():.2f}")
    return recs

def llm_codes(project, label, version=None):
    """Latest valid code record per id, and counts of error records by kind. With `version`, only
    records coded with that codebook version count."""
    path = project.path(f"_llm_{label}.jsonl")
    if not os.path.exists(path):
        return {}, Counter(), 0
    good, errors, n = {}, Counter(), 0
    for r in qg.read_jsonl(path):
        if version and r.get("codebook") != version:
            continue
        n += 1
        if r.get("error"):
            errors[r["error"].split(":")[0]] += 1
        else:
            good[r["id"]] = r["codes"]
    return good, errors, n

def estimate(project, coder_spec="cross", budget=30000, out_tokens=120):
    """Token and dollar estimate for coding every codable unit (chars / 4 per token)."""
    units, samples = project.units(), project.samples()
    state = project.state()
    cb = m5.load_codebook(project.path("_codebook.json")) if state["frozen"] else m5.load_codebook(BASE_CODEBOOK)
    labels = state["labels"]
    assumed = not any(l["sample"] == "A" for l in labels.values())
    if assumed:              # before any A coding: assume every A unit is an example with ~v1-sized codes
        fake_lab = dict(codes=[], primary="none", evidence="x" * 60, uncodable=False)
        labels = {i: fake_lab for i in samples["A"]}
    ex = few_shot(cb, units, samples, labels, budget)
    prefix = est_tokens(cb["system"]) + sum(est_tokens(units[i]["text"]) + est_tokens(json.dumps(label_as_codes(cb, labels[i]))) + 8 for i in ex)
    models = llm.load_models()
    rows = defaultdict(lambda: dict(calls=0, unit_tokens=0))
    for i, coder in llm_jobs(project, coder_spec):
        rows[coder]["calls"] += 1
        rows[coder]["unit_tokens"] += est_tokens(units[i]["text"])
    out = dict(examples=len(ex), prefix_tokens=prefix, assumed_labels=assumed, by_coder={}, total_cached=0.0, total_uncached=0.0)
    for coder, r in rows.items():
        p = models.get(coder, {}).get("price_per_mtok") or {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
        n = r["calls"]
        uncached = (n * prefix + r["unit_tokens"]) * p["input"] + n * out_tokens * p["output"]
        cached = (prefix * p["cache_write"] + (n - 1) * prefix * p["cache_read"] + r["unit_tokens"] * p["input"]
                  + n * out_tokens * p["output"])
        out["by_coder"][coder] = dict(calls=n, input_tokens=n * prefix + r["unit_tokens"], output_tokens=n * out_tokens,
                                      cost_uncached=uncached / 1e6, cost_cached=cached / 1e6)
        out["total_cached"] += cached / 1e6
        out["total_uncached"] += uncached / 1e6
    return out


# ---------------------------------------------------------------- agreement statistics
def pabak(a, b, k=2):
    """Prevalence- and bias-adjusted kappa: (k * observed agreement - 1) / (k - 1)."""
    if not a or len(a) != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b)) / len(a)
    return (k * po - 1) / (k - 1)

def prf(ref, pred):
    """Precision, recall, F1 of boolean `pred` against reference `ref` (None where undefined)."""
    tp = sum(r and p for r, p in zip(ref, pred))
    fp = sum((not r) and p for r, p in zip(ref, pred))
    fn = sum(r and not p for r, p in zip(ref, pred))
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return prec, rec, f1

def krippendorff_alpha_nominal(data):
    """Krippendorff's alpha, nominal metric. `data` is a list of units, each a list of the values
    the coders gave it (None = missing). Units with fewer than two values are not pairable."""
    o = Counter()
    for vals in data:
        vs = [v for v in vals if v is not None]
        m = len(vs)
        if m < 2:
            continue
        for x in range(m):
            for y in range(m):
                if x != y:
                    o[(vs[x], vs[y])] += 1 / (m - 1)
    nc = Counter()
    for (c, _), v in o.items():
        nc[c] += v
    n = sum(nc.values())
    if n <= 1:
        return None
    d_o = sum(v for (c, k), v in o.items() if c != k)
    d_e = sum(nc[c] * nc[k] for c in nc for k in nc if c != k)
    if d_e == 0:
        return None
    return 1 - (n - 1) * d_o / d_e

def bootstrap_ci(stat, pairs, reps=2000, seed=0, level=0.95):
    """Percentile bootstrap CI of stat(list_a, list_b) over units; resamples where the
    statistic is undefined are dropped (and counted)."""
    rng = random.Random(seed)
    n, vals = len(pairs), []
    if not n:
        return None, None, 0
    for _ in range(reps):
        s = [pairs[rng.randrange(n)] for _ in range(n)]
        v = stat([x for x, _ in s], [y for _, y in s])
        if v is not None:
            vals.append(v)
    if not vals:
        return None, None, 0
    vals.sort()
    lo = vals[int((1 - level) / 2 * len(vals))]
    hi = vals[min(len(vals) - 1, int((1 + level) / 2 * len(vals)))]
    return lo, hi, len(vals)

def confusion(a, b, labels):
    m = {x: Counter() for x in labels}
    for x, y in zip(a, b):
        m.setdefault(x, Counter())[y] += 1
    return m

def agreement_table(cb, human, coded, reps=2000, seed=0):
    """Per code and for primary_reason, on the ids both have. human and coded map id -> codes."""
    ids = sorted(set(human) & set(coded))
    rows = {}
    for k in cb["codes"]:
        a, b = [bool(human[i][k]) for i in ids], [bool(coded[i][k]) for i in ids]
        pairs = list(zip(a, b))
        kap = m5.cohen_kappa(a, b)
        lo, hi, nb = bootstrap_ci(m5.cohen_kappa, pairs, reps, seed)
        pr, rc, f1 = prf(a, b)
        pos = sum(a)
        rows[k] = dict(n=len(ids), human_prev=pos / len(ids) if ids else None,
                       llm_prev=sum(b) / len(ids) if ids else None, kappa=kap, ci=(lo, hi), boot_valid=nb,
                       pabak=pabak(a, b), precision=pr, recall=rc, f1=f1, human_pos=pos,
                       few=pos < FEW_POS or len(ids) - pos < FEW_POS)
    a = [human[i]["primary_reason"] for i in ids]
    b = [coded[i]["primary_reason"] for i in ids]
    lo, hi, nb = bootstrap_ci(m5.cohen_kappa, list(zip(a, b)), reps, seed)
    prim = dict(n=len(ids), kappa=m5.cohen_kappa(a, b), ci=(lo, hi),
                accuracy=sum(x == y for x, y in zip(a, b)) / len(ids) if ids else None,
                confusion=confusion(a, b, cb["primary"]))
    alpha_codes = krippendorff_alpha_nominal([[bool(human[i][k]), bool(coded[i][k])] for i in ids for k in cb["codes"]])
    alpha_primary = krippendorff_alpha_nominal([[x, y] for x, y in zip(a, b)])
    return ids, rows, prim, alpha_codes, alpha_primary

def prevalence_by(cb, units, coded, ids, keys):
    groups = defaultdict(list)
    for i in ids:
        groups[tuple(units[i].get(k) or "-" for k in keys)].append(coded[i])
    return {g: (len(cs), {k: sum(bool(c[k]) for c in cs) / len(cs) for k in cb["codes"]}) for g, cs in groups.items()}


def fmt(x, nd=2):
    return "-" if x is None else f"{x:.{nd}f}"

def report(project, label, reps=2000, seed=0):
    """Agreement on sample B, human vs the LLM codes under `label`. Returns markdown."""
    cb = frozen_codebook(project)
    state, units, samples = project.state(), project.units(), project.samples()
    coded, errors, n_rec = llm_codes(project, label, cb["version"])
    if not n_rec:
        raise SystemExit(f"no LLM codes under '{label}' with codebook {cb['version']}: run --llm-code first")
    all_b = {i: state["labels"][i] for i in samples["B"] if i in state["labels"]}
    unchecked = [i for i in all_b if i in state["review"]]      # coded before a revision, not yet rechecked
    b_labels = {i: l for i, l in all_b.items() if i not in state["review"]}
    human = {i: label_as_codes(cb, l) for i, l in b_labels.items() if not l["uncodable"]}
    ids, rows, prim, alpha_c, alpha_p = agreement_table(cb, human, coded, reps, seed)
    all_codable = codable_ids(project)
    L = [f"# M5 v7 coding report: human vs LLM ('{label}') on sample B", "",
         f"Generated {now()} from `{project.prefix}`. Codebook `{cb['version']}` "
         f"(sha256 {state['frozen']['sha256'][:12]}). Exploratory.", "",
         "## Counts", "",
         f"- Units: {len(units)} ({len(all_codable)} codable, {len(units) - len(all_codable)} with no text, not coded)",
         f"- Sample A: {len(samples['A'])} ({sum(1 for i in samples['A'] if i in state['labels'])} human-coded); "
         f"sample B: {len(samples['B'])} ({len(b_labels)} human-coded, {len(b_labels) - len(human)} marked uncodable"
         + (f"; {len(unchecked)} more coded before the {cb['version']} revision and not yet rechecked, left out" if unchecked else "") + ")",
         f"- LLM records: {n_rec}; valid codes for {len(coded)} of {len(all_codable)} codable units"
         + (f"; errors by kind: {dict(errors)}" if errors else "; no errors"),
         f"- Compared on B: {len(ids)} units (human-coded, codable, and validly LLM-coded); "
         f"B units human-coded but missing an LLM code: {len(set(human) - set(coded))}", ""]
    L += ["## Per code (human = reference)", "",
          f"Kappa CI: percentile bootstrap over units, {reps} resamples, seed {seed}. "
          f"'few' = fewer than {FEW_POS} human positives or negatives on B: kappa is not interpretable.", "",
          "| code | n | human prev | LLM prev | kappa | 95% CI | PABAK | precision | recall | F1 | note |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in rows.items():
        L.append(f"| {k} | {r['n']} | {fmt(r['human_prev'])} | {fmt(r['llm_prev'])} | {fmt(r['kappa'])} | "
                 f"[{fmt(r['ci'][0])}, {fmt(r['ci'][1])}] | {fmt(r['pabak'])} | {fmt(r['precision'])} | "
                 f"{fmt(r['recall'])} | {fmt(r['f1'])} | {'few (' + str(r['human_pos']) + ' pos)' if r['few'] else ''} |")
    L += ["", "## Primary reason", "",
          f"n = {prim['n']}, kappa {fmt(prim['kappa'])} [{fmt(prim['ci'][0])}, {fmt(prim['ci'][1])}], "
          f"accuracy {fmt(prim['accuracy'])}.", "",
          "Confusion matrix (rows human, columns LLM; empty rows and columns dropped):", ""]
    used = [p for p in cb["primary"] if sum(prim["confusion"].get(p, {}).values()) or
            any(prim["confusion"][x].get(p) for x in prim["confusion"])]
    L += ["| human \\ LLM | " + " | ".join(used) + " |", "|---|" + "---|" * len(used)]
    for x in used:
        L.append(f"| {x} | " + " | ".join(str(prim["confusion"].get(x, {}).get(y, 0) or "") for y in used) + " |")
    L += ["", "## Overall", "",
          f"- Krippendorff's alpha (nominal), every code x unit pooled as one binary item: {fmt(alpha_c, 3)}",
          f"- Krippendorff's alpha (nominal), primary reason: {fmt(alpha_p, 3)}", ""]
    L += ["## Downstream check: code prevalence by group, human vs LLM on the same B units", "",
          "Each cell is human / LLM share of B units with the code; 'all' is the LLM share over every "
          "LLM-coded unit in the group (the estimate the full coding would report). Groups on B are small; "
          "read differences against n.", ""]
    for keys in (("model", "arm"), ("model", "arm", "info")):
        hb = prevalence_by(cb, units, human, ids, keys)
        lb = prevalence_by(cb, units, coded, ids, keys)
        la = prevalence_by(cb, units, coded, list(coded), keys)
        L += [f"### By {' x '.join(keys)}", "",
              "| group | n B | n all | " + " | ".join(cb["codes"]) + " | max abs diff |",
              "|---|---|---|" + "---|" * (len(cb["codes"]) + 1)]
        for g in sorted(hb):
            nb, h = hb[g]
            _, l = lb[g]
            na, a = la.get(g, (0, {}))
            diff = max(abs(h[k] - l[k]) for k in cb["codes"])
            L.append(f"| {' '.join(map(str, g))} | {nb} | {na} | " +
                     " | ".join(f"{h[k]:.2f} / {l[k]:.2f} ({fmt(a.get(k))})" for k in cb["codes"]) + f" | {diff:.2f} |")
        L.append("")
    text = "\n".join(L) + "\n"
    write_atomic(project.path(f"_report_{label}.md"), text)
    return text
