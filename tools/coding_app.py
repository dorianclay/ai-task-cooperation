#!/usr/bin/env python3
"""Local web app for human-verified coding of the agents' stated reasons (M5, prompt v7 runs).
Logic and file layout: m5_human.py. The page: tools/coding_app.html (self-contained, no CDN).

    # once: build the units from the 8 v7 runs and draw samples A and B (free)
    uv run python -I tools/coding_app.py --project results/m5_v7/m5_v7 --init [--n-a 40 --n-b 80 --seed 0]
    # stages 1 and 2 (open coding of A, freeze, reconcile A, code B): serve on 127.0.0.1 (free)
    uv run python -I tools/coding_app.py --project results/m5_v7/m5_v7
    # stage 3: estimate, then LLM coding (paid unless --coder fake), then the agreement report
    uv run python -I tools/coding_app.py --project results/m5_v7/m5_v7 --estimate
    uv run python -I tools/coding_app.py --project results/m5_v7/m5_v7 --llm-code --coder cross --max-cost 3
    uv run python -I tools/coding_app.py --project results/m5_v7/m5_v7 --report --label cross

The server binds 127.0.0.1 only and needs the per-launch token printed in the URL for every
write. It can run the LLM coder only with --coder fake; paid coding is the CLI above.
"""
import argparse, http.server, json, os, secrets, sys, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import m5_human as mh

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coding_app.html")


def view(project):
    """What the page needs: codes, labels, samples with text. No hidden metadata."""
    state, units, samples = project.state(), project.units(), project.samples()
    frozen = state["frozen"] is not None
    show = {"A": samples["A"], "B": samples["B"] if frozen else []}
    counts = {c: {"A": 0, "B": 0} for c in state["order"]}
    for lab in state["labels"].values():
        for c in lab["codes"]:
            counts[c][lab["sample"]] += 1
    return dict(
        codes=[dict(name=c, number=k + 1, count=counts[c], **state["codes"][c]) for k, c in enumerate(state["order"])],
        frozen=state["frozen"], freezes=state["freezes"], labels=state["labels"], review=state["review"],
        units={s: [dict(id=i, text=units[i]["text"]) for i in ids] for s, ids in show.items()},
        sizes={s: len(ids) for s, ids in samples.items()}, n_events=state["n_events"], last_label=state["last_label"],
        stage="open" if not frozen else ("B" if any(l["sample"] == "B" for l in state["labels"].values()) else "reconcile"))


def make_handler(project, token, codebook_out):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/":
                with open(PAGE, "rb") as f:
                    return self.send(200, f.read(), "text/html")
            if path == "/api/state":
                return self.send(200, view(project))
            if path == "/api/export.csv":
                text = mh.export_csv(project)
                mh.write_atomic(project.path("_human.csv"), text)
                return self.send(200, text, "text/csv")
            return self.send(404, {"error": "not found"})

        def do_POST(self):
            if self.headers.get("X-Token") != token:
                return self.send(403, {"error": "bad or missing X-Token"})
            path = urllib.parse.urlparse(self.path).path
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if path == "/api/event":
                    if body.get("type") in ("freeze", "revise"):
                        raise ValueError("use /api/freeze or /api/revise")
                    project.apply(body)
                    return self.send(200, view(project))
                if path == "/api/freeze":
                    mh.freeze(project, body.get("version") or "m5_codebook_v2", codebook_out,
                              body.get("note") or "", body.get("system") or None)
                    return self.send(200, view(project))
                if path == "/api/revise":
                    mh.revise(project, body.get("version") or "", body.get("add") or [])
                    return self.send(200, view(project))
                if path == "/api/llm_code":
                    if body.get("coder", "fake") != "fake":
                        raise ValueError("the app runs only the fake coder; paid coding is the --llm-code CLI")
                    lines = []
                    mh.llm_code(project, "fake", body.get("label") or "fake", which=body.get("which") or "all", log=lines.append)
                    return self.send(200, {"log": lines})
                if path == "/api/report":
                    return self.send(200, {"markdown": mh.report(project, body.get("label") or "fake",
                                                                 int(body.get("reps") or 2000))})
                return self.send(404, {"error": "not found"})
            except (ValueError, KeyError, TypeError) as e:
                return self.send(400, {"error": str(e)})
            except SystemExit as e:
                return self.send(400, {"error": str(e)})
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", required=True, help="project prefix, e.g. results/m5_v7/m5_v7")
    ap.add_argument("--init", action="store_true", help="build units and draw samples A and B")
    ap.add_argument("--runs", nargs="*", help="queue_game run prefixes for --init (default: the 8 results/v7_* runs)")
    ap.add_argument("--n-a", type=int, default=40)
    ap.add_argument("--n-b", type=int, default=80)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--codebook-out", default=mh.CODEBOOK_OUT, help="where freezing writes the codebook")
    ap.add_argument("--export-csv", action="store_true")
    ap.add_argument("--estimate", action="store_true", help="tokens and cost of LLM-coding every codable unit")
    ap.add_argument("--llm-code", action="store_true", help="stage 3: code units with the frozen codebook")
    ap.add_argument("--coder", default="cross", help="cross (default), a model in configs/models.json, or fake")
    ap.add_argument("--label", help="name of this LLM coding (default: the coder spec)")
    ap.add_argument("--which", default="all", help="all codable units (default), or A, B, A,B")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-cost", type=float, default=0)
    ap.add_argument("--report", action="store_true", help="agreement on sample B, human vs --label")
    ap.add_argument("--reps", type=int, default=2000, help="bootstrap resamples")
    args = ap.parse_args()
    project = mh.Project(args.project)

    if args.init:
        runs = args.runs or mh.v7_prefixes()
        if not runs:
            ap.error("no runs found")
        _, units, samples, meta = mh.init_project(args.project, runs, args.n_a, args.n_b, args.seed)
        print(f"{meta['units']} units from {len(runs)} runs: {meta['codable']} codable, {meta['no_text']} with no text")
        print(f"sample A {meta['n_a']}, sample B {meta['n_b']} (seed {args.seed}); disjoint: "
              f"{not set(samples['A']) & set(samples['B'])}")
        for s in ("A", "B"):
            cov = mh.coverage(units, samples[s])
            cells = {k[:4] for k in cov}
            all_cells = {mh.cell_of(u) for u in units if not u["no_text"]}
            print(f"  {s}: {len(cells)} of {len(all_cells)} cells; decision {sum(v for k, v in cov.items() if k[4] == 'decision')}, "
                  f"probe {sum(v for k, v in cov.items() if k[4] == 'probe')}")
        return
    if not project.exists():
        ap.error(f"{args.project}: not initialised (run with --init first)")
    if args.export_csv:
        text = mh.export_csv(project)
        mh.write_atomic(project.path("_human.csv"), text)
        print(project.path("_human.csv"))
        return
    if args.estimate:
        e = mh.estimate(project, args.coder)
        print(json.dumps(e, indent=1))
        return
    if args.llm_code:
        mh.llm_code(project, args.coder, args.label, args.max_cost, args.workers, args.which, args.limit)
        return
    if args.report:
        print(mh.report(project, args.label or args.coder, args.reps))
        print(f"written to {project.path('_report_' + (args.label or args.coder) + '.md')}")
        return

    token = secrets.token_urlsafe(16)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(project, token, args.codebook_out))
    print(f"coding app for {args.project}: http://127.0.0.1:{srv.server_address[1]}/#t={token}", flush=True)
    print(f"freezing writes {args.codebook_out}. Ctrl-C to stop (nothing is lost: every action is in "
          f"{project.path('_events.jsonl')}).", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
