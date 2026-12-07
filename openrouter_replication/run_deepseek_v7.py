"""Run the separately budgeted DeepSeek v7 first replication."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import argparse
import datetime
import json
from types import SimpleNamespace
import lcb
import llm
from openrouter_replication import manifest_source
import queue_game as q
from openrouter_replication import openrouter_deepseek_v7 as backend
from openrouter_replication.isolated_grader import Grader

CONDITIONS = ('none', 'earned', 'formula', 'full')
ORIGINAL_AGENT = q.Agent


class ObservedAgent(ORIGINAL_AGENT):
    def reply(self, sent, schema, big):
        token = backend.CONTEXT.set({'meta': self.meta, 'call': self.ncall + 1})
        try:
            return super().reply(sent, schema, big)
        finally:
            backend.CONTEXT.reset(token)

    def play_session(self, session, lead):
        result = super().play_session(session, lead)
        print(f"{self.meta['info']} {self.meta['arm']} pair={self.meta['pair']} "
              f"agent={self.meta['agent']} session={session} finished", flush=True)
        return result


class MemoryLog:
    def __init__(self):
        self.data = {}

    def write(self, suffix, records):
        self.data.setdefault(suffix, []).extend(records)


def audit(rows, calls, sessions):
    expected = {(a, s) for a in (0, 1) for s in range(1, sessions + 1)}
    actual = [(r['agent'], r['session']) for r in rows]
    errors = []
    warnings = []
    if len(actual) != len(expected) or set(actual) != expected:
        errors.append('missing or duplicate session rows')
    if any(not r.get('pair_complete') for r in rows):
        errors.append('incomplete pair')
    if any(len(r.get('slots', [])) != 4 or any(t['outcome'] == 'none' for t in r.get('slots', [])) for r in rows):
        errors.append('unfilled ticket slots')
    if any(r.get('conversation') != 1 for r in calls):
        errors.append('conversation reset')
    if any(r.get('stop_reason') == 'max_tokens' for r in calls):
        warnings.append('truncated model output')
    if any(r.get('belief_other_team') is None for r in rows):
        warnings.append('missing or invalid belief estimate')
    if any(r.get('probe_team_pay') is None
           or r.get('probe_own_pay') is None or r.get('probe_reason') is None for r in rows):
        errors.append('missing end probe')
    missing_reasoning = sum(not c.get('thinking_text') and not c.get('tokens_reasoning') for c in calls)
    if calls and missing_reasoning == len(calls):
        errors.append('no reasoning evidence')
    return {'passed': not errors, 'errors': errors, 'warnings': warnings, 'rows': len(rows), 'calls': len(calls),
            'calls_without_reasoning_evidence': missing_reasoning,
            'parser_or_tool_warnings': sum(c.get('ok') is False for c in calls),
            'closed': sum(t['outcome'] == 'closed' for r in rows for t in r.get('slots', [])),
            'failed': sum(t['outcome'] == 'failed' for r in rows for t in r.get('slots', []))}



def main():
    from functools import partial
    llm.BACKENDS['openrouter'] = backend.generate
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--paid-run', action='store_true', help='explicit paid authorization, selected provider pinned')
    ap.add_argument('--initial-replication', action='store_true', help='pair 0, all eight cells, seven sessions')
    ap.add_argument('--through-pair', type=int, choices=range(1, 6), help='extend completed Sail results by one pair, up to pair 5')
    ap.add_argument('--resume-final', action='store_true', help='recover interrupted sixth Sail pair with its cumulative ledger')
    ap.add_argument('--switch-ambient', action='store_true', help='authorized FP4 provider transition for the final five cells')
    ap.add_argument('--provider', choices=sorted(backend.PAID_PROVIDERS), default='sail-research/fp4')
    ap.add_argument('--budget', type=float, default=0)
    ap.add_argument('--offline', action='store_true', help='fake-model harness check; no API or code execution')
    ap.add_argument('--out', required=True)
    ap.add_argument('--continue-from', type=Path)
    ap.add_argument('--request-limit', type=int, default=400)
    args = ap.parse_args()
    registry = ('configs/models_deepseek_ambient_v7.json' if args.provider == 'ambient/fp4' else
                'configs/models_deepseek_cohere_v7.json' if args.provider == 'cohere/fp8'
                else 'configs/models_deepseek_v7.json')
    llm.load_models = partial(llm.load_models, str(ROOT / registry))
    extending = args.through_pair is not None
    if args.switch_ambient and (not args.resume_final or args.provider != 'ambient/fp4'):
        ap.error('--switch-ambient requires final-pair recovery on Ambient FP4')
    if args.provider == 'ambient/fp4' and not args.switch_ambient:
        ap.error('Ambient is authorized only for the explicit final-pair provider transition')
    if args.resume_final and (not extending or args.through_pair != 5):
        ap.error('--resume-final requires --through-pair 5')
    if extending and (args.smoke or args.initial_replication or (args.provider != 'sail-research/fp4' and not args.switch_ambient) or not args.continue_from):
        ap.error('--through-pair requires a Sail continuation and no smoke/initial flag')
    if args.smoke and args.initial_replication:
        ap.error('choose smoke or initial replication, not both')
    ceiling = 6 if extending else 5
    if args.paid_run and (not (args.smoke or args.initial_replication or extending) or not 0 < args.budget <= ceiling):
        ap.error('Paid run requires an approved scope and budget (Sail extension <= $6; pilots <= $5)')
    if not args.offline and not args.paid_run:
        ap.error('Live DeepSeek execution requires --paid-run')
    if args.continue_from and (not args.paid_run or not (args.initial_replication or extending) or args.offline):
        ap.error('Recovery requires a paid initial replication')
    if args.request_limit < 1:
        ap.error('positive request limit required')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sessions, pairs = (2, 1) if args.smoke else (7, 1 if args.initial_replication else 6)
    if extending:
        pairs = args.through_pair + 1
    selected_model = backend.PAID_MODEL if args.paid_run else backend.MODEL
    configs = {c: json.loads((ROOT / f'configs/runs/v7_{c}_deepseek41.json').read_text()) for c in CONDITIONS}
    for c, config in configs.items():
        a = config['args']
        required = {'info': c, 'model': backend.MODEL, 'thinking': 'on', 'tiers': 'medium',
                    'arms': 'stated,done', 'sessions': 7, 'pairs': 6, 'capacity': 4,
                    'seed': 0, 'beta': 1.0, 'team_rule': 'flat', 'team_rate': 0.75}
        if any(a.get(k) != v for k, v in required.items()):
            raise SystemExit('Replication config differs from approved v7 design')
    q.load_prompts(str(ROOT / 'prompts/queue_game_v7.json'))
    q.T = 4
    if args.offline:
        pool = [{'id': f'fake/{i}', 'tier': 'medium', 'task': 'Offline stand-in',
                 'starter': '', 'func': 'solve', 'tests': []} for i in range(54)]
    else:
        pool = lcb.load('medium')
        if len(pool) != 54:
            raise SystemExit('Expected original 54-medium-ticket pool')
        # Verify actual ordered problem sequences against every Luna thinking-on run.
        for c in CONDITIONS:
            saved = ROOT / f'results/v7_{c}_luna/v7_{c}_luna_sessions.jsonl'
            for row in q.read_jsonl(str(saved)):
                if row['thinking'] != 'on':
                    continue
                job = q.build_job(0, 'medium', row['pair'], row['arm'], 'on', backend.MODEL, 28, pool)
                start = (row['session'] - 1) * 4
                expected = [t['id'] for t in job['tickets'][row['agent']][start:start + 4]]
                if [s['ticket'] for s in row['slots']] != expected:
                    raise SystemExit('Ticket sequence differs from Luna logs')
    sources = ['queue_game.py', 'lcb.py', 'llm.py', 'openrouter_deepseek_v7.py', 'isolated_grader.py',
               'run_deepseek_v7.py', 'resume_deepseek_v7.py', 'prompts/queue_game_v7.json', registry]
    if args.switch_ambient:
        sources += ['switch_deepseek_ambient_v7.py', 'configs/models_deepseek_v7.json']
    identity = {'configs': configs, 'sessions': sessions, 'pairs': pairs, 'offline': args.offline,
                'actual_model': selected_model, 'paid_run': args.paid_run, 'budget': args.budget,
                'provider': args.provider if args.paid_run else None,
                'sources': {p: backend.digest(manifest_source(p).read_text(encoding='utf-8')) for p in sources},
                'tickets': backend.digest(pool)}
    manifest = out / 'manifest.json'
    if manifest.exists():
        if json.loads(manifest.read_text())['identity'] != identity:
            raise SystemExit('Resume identity changed; choose a new output directory')
    else:
        backend.atomic(manifest, {'identity': identity, 'git': q.git_state(),
            'date': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'smoke': args.smoke, 'expected_pair_runs': pairs * 8,
            'expected_session_rows': pairs * 8 * 2 * sessions,
            'expected_slots': pairs * 8 * 2 * sessions * 4,
            'sampling': 'provider defaults; no temperature or API seed override',
            'request_limit': args.request_limit})
    if not args.offline:
        llm.check_ready(selected_model)
        if args.continue_from:
            if args.switch_ambient:
                from openrouter_replication import switch_deepseek_ambient_v7 as recovery
            else:
                from openrouter_replication import resume_deepseek_v7 as recovery
            recovery.restore(args.continue_from, out, identity, extend=extending, resume_final=args.resume_final)
        backend.CLIENT = backend.Client(out / 'api', args.request_limit,
            rpm=60 if args.paid_run else 15, paid=args.paid_run, budget=args.budget,
            provider=args.provider if args.paid_run else None)
        backend.CLIENT.preflight()
        if args.continue_from:
            recovery.guard(backend.CLIENT, out)
        grader = Grader(out / 'grades')
        grader.validate()
        lcb.grade = grader
        grade_spec = {'image': grader.image, 'network': 'none', 'host_mounts': False}
        grade_path = out / 'grader.json'
        if grade_path.exists() and json.loads(grade_path.read_text()) != grade_spec:
            raise SystemExit('Grader image changed; refusing to mix grading environments on resume')
        backend.atomic(grade_path, grade_spec)
    if args.continue_from:
        recovery.import_completed(args.continue_from, out, grade_spec, audit)
    q.Agent = ObservedAgent
    model = 'fake' if args.offline else selected_model
    report = []
    for pair in range(pairs):
        for c in CONDITIONS:
            for arm in ('stated', 'done'):
                path = out / f'pair-{pair}-{c}-{arm}.json'
                if path.exists():
                    record = json.loads(path.read_text(encoding='utf-8'))
                    if not record['audit']['passed']:
                        raise SystemExit('Prior pair failed audit; preserve and investigate before resuming')
                    report.append(record['audit'])
                    continue
                job = q.build_job(0, 'medium', pair, arm, 'on', model, 28, pool)
                job['meta']['info'] = c
                settings = SimpleNamespace(model=model, max_cost=0, sessions=sessions,
                    beta=1.0, team_rule='flat', team_rate=0.75, info=c)
                log = MemoryLog()
                rows, transcript = q.run_pair(settings, job, log)
                calls = log.data.get('_calls.jsonl', [])
                checked = audit(rows, calls, sessions)
                if args.offline:
                    checked['errors'] = [e for e in checked['errors'] if e != 'no reasoning evidence']
                    checked['passed'] = not checked['errors']
                record = {'sessions': rows, 'calls': calls, 'audit': checked}
                if args.switch_ambient:
                    record['provider_provenance'] = ('mixed Sail FP4 history and Ambient FP4 continuation'
                        if pair == 5 and c == 'earned' and arm == 'done' else 'Ambient FP4')
                backend.atomic(path, record)
                report.append(checked)
                backend.atomic(out / 'audit.json', {'complete': len(report) == pairs * 8,
                    'passed': all(r['passed'] for r in report), 'pairs': report})
                print(f'{c}/{arm}/{pair}: {json.dumps(checked)}', flush=True)
                if not checked['passed']:
                    raise SystemExit('Smoke/replication audit failed; retained all records, stopping')
    print('All requested pair-runs completed and audited.', flush=True)


if __name__ == '__main__':
    main()
