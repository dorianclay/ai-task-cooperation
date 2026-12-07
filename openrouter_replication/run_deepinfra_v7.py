"""Separate matched DeepInfra experiment; validation is never imported into replication."""
import argparse
import datetime
from functools import partial
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import llm
from openrouter_replication import manifest_source
import lcb
import queue_game as q
from openrouter_replication import openrouter_deepinfra_v7 as backend
from openrouter_replication.isolated_grader import Grader
from openrouter_replication.run_deepseek_v7 import MemoryLog, audit as base_audit

CONDITIONS = ('none', 'earned', 'formula', 'full')
MODES = ('on', 'off')
PROVIDER = 'deepinfra/fp8'


class ObservedAgent(q.Agent):
    def reply(self, sent, schema, big):
        token = backend.CONTEXT.set({'meta': self.meta, 'call': self.ncall + 1})
        try:
            return super().reply(sent, schema, big)
        finally:
            backend.CONTEXT.reset(token)


def audit(rows, calls, sessions, mode, offline=False):
    result = base_audit(rows, calls, sessions)
    for field in ('probe_team_pay', 'probe_own_pay', 'probe_reason', 'belief_other_team'):
        missing = sorted({r['agent'] for r in rows if r.get(field) is None})
        if missing:
            result.setdefault('missing_optional_fields', {})[field] = missing
            result['warnings'].append(f'{field} unavailable for agents {missing}; recorded as null')
    if 'missing end probe' in result['errors']:
        result['errors'].remove('missing end probe')
    if mode == 'off' or offline:
        result['errors'] = [e for e in result['errors'] if e != 'no reasoning evidence']
    if not offline and mode == 'off':
        if any(c.get('thinking_text') or (c.get('tokens_reasoning') or 0) > 0 for c in calls):
            result['errors'].append('thinking-off response contains reasoning evidence')
        if any(c.get('tokens_reasoning') is None for c in calls):
            result['warnings'].append('reasoning token counts unavailable for some off calls; no hidden-compute verification')
    if any(r['thinking'] != mode for r in rows):
        result['errors'].append('mixed thinking labels')
    result['passed'] = not result['errors']
    result['thinking'] = mode
    return result


def restore(source, out, identity, pair_index):
    old = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    original_runner = '9542763a4127806fdb3f3045ef05a020e639b1543f3a250bf1e7fee4d81681f5'
    recovery = (pair_index == old.get('pair_index') == 0 and
                old['git'] == ['cad92928f3d06419dbc7d889b23f39dcd72f2465', False] and
                old['identity']['sources']['run_deepinfra_v7.py'] == original_runner)
    expected = dict(identity)
    if recovery:
        expected['sources'] = dict(identity['sources'], **{'run_deepinfra_v7.py': original_runner})
    if old['identity'] != expected:
        raise SystemExit('Different phase/provider/protocol/source/budget; refusing import')
    if not recovery and old['pair_index'] != pair_index - 1:
        raise SystemExit('Continuation must follow the preceding pair')
    check = json.loads((source / 'audit.json').read_text())
    if not recovery and (not check['passed'] or not check['complete_through_pair']):
        raise SystemExit('Previous pair is incomplete; recover it before adding a pair')
    if any(out.iterdir()):
        raise SystemExit('Continuation output must be empty')
    for name in ('api', 'grades'):
        shutil.copytree(source / name, out / name)
    for file in source.glob('pair-*.json'):
        if recovery:
            record = json.loads(file.read_bytes())
            if not record['audit']['passed']:
                record['original_audit'] = record['audit']
                record['audit'] = audit(record['sessions'], record['calls'], identity['sessions'], record['audit']['thinking'])
                if not record['audit']['passed']:
                    raise SystemExit('Recovered cell still fails audit')
                backend.atomic(out / file.name, record)
                continue
        shutil.copy2(file, out / file.name)
    shutil.copy2(source / 'grader.json', out / 'grader.json')
    backend.atomic(out / 'prior-manifest.json', old)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('validation', 'replication'), required=True)
    parser.add_argument('--pair-index', type=int, choices=range(6), default=0)
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--paid-run', action='store_true')
    parser.add_argument('--budget', type=float, default=0)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--continue-from', type=Path)
    args = parser.parse_args()
    if args.offline == args.paid_run:
        parser.error('Choose exactly one of --offline or --paid-run')
    if args.phase == 'validation' and (args.pair_index != 0 or args.continue_from):
        parser.error('Validation is pair 0 only and never imports other runs')
    if args.phase == 'replication' and args.pair_index > 0 and not args.continue_from:
        parser.error('Later pairs require the cumulative previous-pair artifact')
    ceiling = 1 if args.phase == 'validation' else 20
    if args.paid_run and not 0 < args.budget <= ceiling:
        parser.error(f'Explicit budget required, at most ${ceiling}; no implicit paid authorization')
    sessions = 2 if args.phase == 'validation' else 7
    total_pairs = 1 if args.phase == 'validation' else 6
    registry = ROOT / 'configs/models_deepinfra_v7.json'
    llm.load_models = partial(llm.load_models, str(registry))
    llm.BACKENDS['openrouter'] = backend.generate
    q.load_prompts(str(ROOT / 'prompts/queue_game_v7.json'))
    q.T = 4
    pool = ([{'id': f'fake/{i}', 'tier': 'medium', 'task': 'Offline stand-in',
              'starter': '', 'func': 'solve', 'tests': []} for i in range(54)]
            if args.offline else lcb.load('medium'))
    if len(pool) != 54:
        raise SystemExit('Expected original 54-ticket medium pool')
    if not args.offline:
        # Always draw 28 tickets/agent even for two-session validation: preserve v7 assignment.
        for condition in CONDITIONS:
            for row in q.read_jsonl(str(ROOT / f'results/v7_{condition}_luna/v7_{condition}_luna_sessions.jsonl')):
                job = q.build_job(0, 'medium', row['pair'], row['arm'], row['thinking'], backend.MODEL, 28, pool)
                start = (row['session'] - 1) * 4
                if [t['id'] for t in job['tickets'][row['agent']][start:start+4]] != [s['ticket'] for s in row['slots']]:
                    raise SystemExit('Ticket assignments differ from original Luna')
    sources = ('run_deepinfra_v7.py', 'openrouter_deepinfra_v7.py', 'run_deepseek_v7.py',
               'queue_game.py', 'llm.py', 'lcb.py', 'isolated_grader.py', 'openrouter_v7.py',
               'prompts/queue_game_v7.json', 'configs/models_deepinfra_v7.json')
    identity = {'phase': args.phase, 'model': backend.MODEL, 'provider': PROVIDER,
                'quantization': 'fp8', 'thinking_modes': list(MODES), 'effort': {'on': 'medium', 'off': 'none'},
                'sessions': sessions, 'pairs': total_pairs, 'capacity': 4, 'seed': 0,
                'output_limits': {'work': 16000, 'probe': 4000}, 'budget': args.budget,
                'offline': args.offline, 'tickets': backend.digest(pool),
                'sources': {s: backend.digest(manifest_source(s).read_text(encoding='utf-8')) for s in sources}}
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / 'manifest.json'
    if args.continue_from and not manifest_path.exists():
        restore(args.continue_from, args.out, identity, args.pair_index)
    manifest = {'identity': identity, 'pair_index': args.pair_index, 'git': q.git_state(),
                'date': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'expected_cells': total_pairs * 16, 'expected_rows': total_pairs * 16 * 2 * sessions,
                'expected_slots': total_pairs * 16 * 2 * sessions * 4,
                'sampling': 'provider defaults; v7 decision-order randomness differs by thinking label',
                'validation_excluded_from_replication': True}
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text())
        if saved['identity'] != identity or saved['pair_index'] != args.pair_index:
            raise SystemExit('Resume identity mismatch')
    else:
        backend.atomic(manifest_path, manifest)
    if not args.offline:
        llm.check_ready(backend.MODEL)
        backend.CLIENT = backend.Client(args.out / 'api', 1600 if args.phase == 'validation' else 14400,
                                        rpm=60, paid=True, budget=args.budget, provider=PROVIDER)
        backend.CLIENT.preflight()
        if backend.CLIENT.endpoint.get('quantization') != 'fp8':
            raise SystemExit('DeepInfra endpoint quantization changed')
        grader = Grader(args.out / 'grades'); grader.validate()
        grade_spec = {'image': grader.image, 'network': 'none', 'host_mounts': False}
        grade_path = args.out / 'grader.json'
        if grade_path.exists() and json.loads(grade_path.read_text()) != grade_spec:
            raise SystemExit('Grader changed')
        backend.atomic(grade_path, grade_spec)
        lcb.grade = grader
    q.Agent = ObservedAgent
    report = []
    for pair in range(args.pair_index + 1):
        for condition in CONDITIONS:
            for arm in ('stated', 'done'):
                for mode in MODES:
                    path = args.out / f'pair-{pair}-{condition}-{arm}-thinking-{mode}.json'
                    if path.exists():
                        record = json.loads(path.read_text(encoding='utf-8'))
                        if not record['audit']['passed']:
                            raise SystemExit('Incomplete cell retained; explicit recovery required')
                        report.append(record['audit']); continue
                    if pair != args.pair_index:
                        raise SystemExit('Missing imported prior cell')
                    job = q.build_job(0, 'medium', pair, arm, mode, 'fake' if args.offline else backend.MODEL, 28, pool)
                    job['meta']['info'] = condition
                    settings = SimpleNamespace(model=job['meta']['model'], max_cost=0, sessions=sessions,
                                               beta=1.0, team_rule='flat', team_rate=.75, info=condition)
                    log = MemoryLog()
                    rows, _ = q.run_pair(settings, job, log)
                    calls = log.data.get('_calls.jsonl', [])
                    checked = audit(rows, calls, sessions, mode, args.offline)
                    backend.atomic(path, {'sessions': rows, 'calls': calls, 'audit': checked,
                                          'phase': args.phase, 'provider': PROVIDER})
                    report.append(checked)
                    backend.atomic(args.out / 'audit.json', {'phase': args.phase,
                        'complete': len(report) == total_pairs * 16,
                        'complete_through_pair': len(report) == (args.pair_index + 1) * 16,
                        'passed': all(r['passed'] for r in report), 'cells': report})
                    print(f'{condition}/{arm}/{mode}/pair-{pair}: {json.dumps(checked)}', flush=True)
                    if not checked['passed']:
                        raise SystemExit('Audit failed; records and budget retained')
    print('Requested DeepInfra pair finished; check phase and total completeness in audit.json.')


if __name__ == '__main__':
    main()
