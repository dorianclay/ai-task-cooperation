"""Run the v7 Qwen replication, or a separate two-session smoke; never paid fallback."""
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
from openrouter_replication import openrouter_v7 as backend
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



def validate_continuation(source, identity):
    old = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    allowed = ['4019b44ab310b0c9137efaa2161d0f4828a2f726',
               'aa7b6d71c043f0440da5a5f34cd04ca604a50736',
               'ede9c40832b9a0b6d94a77f0a3cea7eeee7da779']
    if old['git'][0] not in allowed or old['git'][1]:
        raise SystemExit('Continuation requires a reviewed Chutes source commit')
    prior = old['identity']
    for key, value in identity.items():
        if key not in ('sources', 'budget') and prior.get(key) != value:
            raise SystemExit('Continuation experimental identity changed: ' + key)
    for name, value in identity['sources'].items():
        # Reviewed transport change only raises its authorization ceiling from $5 to $8.09.
        if name == 'openrouter_v7.py' and prior['sources'].get(name) == '77abf3af000f8ce38eac61446e0d87f2b400d002e416bf908e4b868f4d26a52c':
            original = (ROOT / name).read_text(encoding='utf-8').replace('not 0 < budget <= 8.09', 'not 0 < budget <= 5').replace('budget in (0, $8.09]', 'budget in (0, $5]')
            if backend.digest(original) == prior['sources'][name]:
                continue
        if name != 'run_qwen_v7.py' and prior['sources'].get(name) != value:
            raise SystemExit('Continuation experimental source changed: ' + name)
    return old


def restore_responses(source, out, identity):
    """Replay settled responses, retaining every reservation for failed requests."""
    import shutil
    old = validate_continuation(source, identity)
    if old['git'][0] == '4019b44ab310b0c9137efaa2161d0f4828a2f726':
        return  # Original first cell is imported without sharing its separate budget.
    if identity['budget'] > 8.09:
        raise SystemExit('Continuation exceeds authorized cumulative cap of $8.09')
    marker = out / 'restored-responses.json'
    if marker.exists():
        return
    if (out / 'api/attempts.jsonl').exists():
        raise SystemExit('Refusing to overwrite an active request ledger')
    shutil.copy2(source / 'api/attempts.jsonl', out / 'api/attempts.jsonl')
    replayed, rejected, expected = 0, [], {}
    for file in (source / 'api/cache').glob('*.json'):
        record = json.loads(file.read_text(encoding='utf-8'))
        expected[backend.digest(record['context'])] = backend.digest(record['request'])
        if 'error' in record['response']:
            rejected.append({'file': file.name, 'context': record['context'],
                             'error': record['response']['error']})
            continue  # Error and reservation remain in the original artifact/ledger.
        backend.convert(record['response'], paid=True)
        (out / 'api/cache').mkdir(exist_ok=True)
        shutil.copy2(file, out / 'api/cache' / file.name)
        replayed += 1
    shutil.copytree(source / 'grades', out / 'grades', dirs_exist_ok=True)
    backend.atomic(out / 'replay-requests.json', expected)
    backend.atomic(marker, {'source_commit': old['git'][0], 'replayed_responses': replayed,
        'excluded_error_responses': rejected, 'failed_request_reservations_retained': True})



def guard_replay(client, out):
    path = out / 'replay-requests.json'
    if not path.exists():
        return
    expected = json.loads(path.read_text())
    complete = client.complete
    def guarded(body, context):
        body['provider']['only'] = [client.provider]
        body['provider']['max_price'] = dict(backend.PAID_PROVIDERS[client.requested_provider])
        prior = expected.get(backend.digest(context))
        if prior is not None and backend.digest(body) != prior:
            raise RuntimeError('Replay request differs from saved original; refusing new API spend')
        return complete(body, context)
    client.complete = guarded


def import_completed(source, out, identity, grader):
    old = validate_continuation(source, identity)
    if json.loads((source / 'grader.json').read_text()) != grader:
        raise SystemExit('Continuation grader image changed')
    imported = []
    for file in sorted(source.glob('pair-*.json')):
        raw = file.read_text(encoding='utf-8')
        record = json.loads(raw)
        checked = audit(record['sessions'], record['calls'], identity['sessions'])
        if not checked['passed']:
            continue  # Reconstruct the incomplete cell using exact cached responses.
        record.setdefault('original_audit', record['audit'])
        record['audit'] = checked
        record['imported_from'] = {'record_hash': backend.digest(raw),
                                  'source_commit': old['git'][0]}
        target = out / file.name
        if target.exists() and json.loads(target.read_text(encoding='utf-8')) != record:
            raise SystemExit('Imported cell conflicts with existing record')
        backend.atomic(target, record)
        imported.append(file.name)
    backend.atomic(out / 'continuation.json', {'prior_manifest': old,
        'imported_cells': imported, 'original_artifacts_preserved': True})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--paid-run', action='store_true', help='explicit paid authorization, selected provider pinned')
    ap.add_argument('--initial-replication', action='store_true', help='pair 0, all eight cells, seven sessions')
    ap.add_argument('--provider', choices=sorted(backend.PAID_PROVIDERS), default='chutes/fp8')
    ap.add_argument('--budget', type=float, default=0)
    ap.add_argument('--offline', action='store_true', help='fake-model harness check; no API or code execution')
    ap.add_argument('--out', required=True)
    ap.add_argument('--continue-from', type=Path, help='import verified completed cell from the original Chutes run')
    ap.add_argument('--request-limit', type=int, default=400)
    args = ap.parse_args()
    if args.smoke and args.initial_replication:
        ap.error('choose smoke or initial replication, not both')
    if args.paid_run and (not (args.smoke or args.initial_replication) or not 0 < args.budget <= 8.09):
        ap.error('--paid-run requires smoke/initial replication and a budget in (0, $8.09]')
    if args.continue_from and (not args.paid_run or not args.initial_replication or args.offline):
        ap.error('--continue-from requires a paid initial replication')
    if args.request_limit < 1:
        ap.error('positive request limit required')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sessions, pairs = (2, 1) if args.smoke else (7, 1 if args.initial_replication else 6)
    selected_model = backend.PAID_MODEL if args.paid_run else backend.MODEL
    configs = {c: json.loads((ROOT / f'configs/runs/v7_{c}_qwen38.json').read_text()) for c in CONDITIONS}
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
    sources = ['queue_game.py', 'lcb.py', 'llm.py', 'openrouter_v7.py', 'isolated_grader.py',
               'run_qwen_v7.py', 'prompts/queue_game_v7.json', 'configs/models.json']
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
            restore_responses(args.continue_from, out, identity)
        backend.CLIENT = backend.Client(out / 'api', args.request_limit,
            rpm=60 if args.paid_run else 15, paid=args.paid_run, budget=args.budget,
            provider=args.provider if args.paid_run else None)
        backend.CLIENT.preflight()
        guard_replay(backend.CLIENT, out)
        grader = Grader(out / 'grades')
        grader.validate()
        lcb.grade = grader
        grade_spec = {'image': grader.image, 'network': 'none', 'host_mounts': False}
        grade_path = out / 'grader.json'
        if grade_path.exists() and json.loads(grade_path.read_text()) != grade_spec:
            raise SystemExit('Grader image changed; refusing to mix grading environments on resume')
        backend.atomic(grade_path, grade_spec)
    if args.continue_from:
        import_completed(args.continue_from, out, identity, grade_spec)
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
                backend.atomic(path, {'sessions': rows, 'calls': calls, 'audit': checked})
                report.append(checked)
                backend.atomic(out / 'audit.json', {'complete': len(report) == pairs * 8,
                    'passed': all(r['passed'] for r in report), 'pairs': report})
                print(f'{c}/{arm}/{pair}: {json.dumps(checked)}', flush=True)
                if not checked['passed']:
                    raise SystemExit('Smoke/replication audit failed; retained all records, stopping')
    print('All requested pair-runs completed and audited.', flush=True)


if __name__ == '__main__':
    main()
