"""Reviewed recovery of the first Sail run, preserving charges and exact requests."""
import json
import shutil
from pathlib import Path
from openrouter_replication import openrouter_deepseek_v7 as b


def restore(source, out, identity, extend=False, resume_final=False):
    old = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    if resume_final:
        if old['git'] != ['76c01de841caa9751da90c1f0dab6677768fa6cd', False]:
            raise SystemExit('Unexpected final-pair recovery source')
        if identity['pairs'] != 6 or old['identity']['pairs'] != 6 or identity['provider'] != 'sail-research/fp4':
            raise SystemExit('Final-pair recovery requires six-pair Sail scope')
    elif extend:
        import queue_game as q
        accepted = [['c1d08d37eec1797c84c31609efea948382f5008b', False], list(q.git_state())]
        if old['git'] not in accepted or old['git'][1]:
            raise SystemExit('Unexpected extension source commit')
        if identity['provider'] != 'sail-research/fp4' or not 2 <= identity['pairs'] <= 6 or old['identity']['pairs'] != identity['pairs'] - 1:
            raise SystemExit('Extension must add exactly one Sail pair')
        audit = json.loads((source / 'audit.json').read_text())
        if not audit['complete'] or not audit['passed'] or len(audit['pairs']) != old['identity']['pairs'] * 8:
            raise SystemExit('Extension requires complete prior pairs')
        expected = {f'pair-{p}-{c}-{a}.json' for p in range(old['identity']['pairs'])
                    for c in ('none', 'earned', 'formula', 'full') for a in ('stated', 'done')}
        if {p.name for p in source.glob('pair-*.json')} != expected:
            raise SystemExit('Extension source cell set incomplete')
    elif old['git'] != ['09679c0386ca0ffc3de2c92652ec0cc75323653a', False]:
        raise SystemExit('Unexpected recovery source commit')
    for key, value in identity.items():
        if key not in (('budget', 'sources', 'pairs') if extend else ('budget', 'sources')) and old['identity'].get(key) != value:
            raise SystemExit('Recovery protocol changed: ' + key)
    for name, value in old['identity']['sources'].items():
        reviewed = (('run_deepseek_v7.py', 'resume_deepseek_v7.py') if resume_final else
                    ('run_deepseek_v7.py', 'openrouter_deepseek_v7.py', 'resume_deepseek_v7.py') if extend else
                    ('run_deepseek_v7.py', 'openrouter_deepseek_v7.py'))
        if name not in reviewed and identity['sources'].get(name) != value:
            raise SystemExit('Recovery source changed: ' + name)
    marker = out / 'recovery.json'
    if marker.exists():
        return
    if (out / 'api/attempts.jsonl').exists():
        raise SystemExit('Refusing to overwrite an active spending ledger')
    (out / 'api').mkdir(exist_ok=True)
    shutil.copy2(source / 'api/attempts.jsonl', out / 'api/attempts.jsonl')
    expected = {}
    for file in (source / 'api/cache').glob('*.json'):
        r = json.loads(file.read_text(encoding='utf-8'))
        expected[b.digest(r['context'])] = b.digest(r['request'])
        b.convert(r['response'], paid=True)
        (out / 'api/cache').mkdir(exist_ok=True)
        shutil.copy2(file, out / 'api/cache' / file.name)
    for file in (source / 'api').glob('error-*.json'):
        r = json.loads(file.read_text(encoding='utf-8'))
        expected[b.digest(r['context'])] = b.digest(r['request'])
    shutil.copytree(source / 'grades', out / 'grades', dirs_exist_ok=True)
    b.atomic(out / 'replay-requests.json', expected)
    b.atomic(marker, {'source_directory': str(source), 'prior_manifest': old,
                      'extension': extend,
                      'resume_final': resume_final,
                      'all_attempt_reservations_retained': True})


def guard(client, out):
    expected = json.loads((out / 'replay-requests.json').read_text())
    original = client.complete
    def complete(body, context):
        body['provider']['only'] = [client.provider]
        body['provider']['max_price'] = dict(b.PAID_PROVIDERS[client.requested_provider])
        prior = expected.get(b.digest(context))
        if prior is not None and prior != b.digest(body):
            raise RuntimeError('Replay differs from original request; refusing new spend')
        return original(body, context)
    client.complete = complete


def import_completed(source, out, grader, audit):
    if json.loads((source / 'grader.json').read_text()) != grader:
        raise SystemExit('Recovery grader changed')
    for file in source.glob('pair-*.json'):
        record = json.loads(file.read_text(encoding='utf-8'))
        checked = audit(record['sessions'], record['calls'], 7)
        if not checked['passed']:
            continue
        target = out / file.name
        if target.exists() and json.loads(target.read_text(encoding='utf-8')) != record:
            raise SystemExit('Recovery conflicts with existing completed cell')
        b.atomic(target, record)
