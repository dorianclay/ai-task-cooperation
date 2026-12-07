"""Explicit provider transition; retain original Sail records and cumulative billing."""
import copy
import json
import shutil
from openrouter_replication import openrouter_deepseek_v7 as b
from openrouter_replication.resume_deepseek_v7 import import_completed


def normalized(body):
    result = copy.deepcopy(body)
    result['provider'].pop('only', None)
    result['provider'].pop('max_price', None)
    return result


def restore(source, out, identity, **kwargs):
    old = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    if old['git'] != ['e1b0b42898c1faa35836cb04f4fd655d4a33117c', False]:
        raise SystemExit('Unexpected Sail transition source')
    if old['identity']['provider'] != 'sail-research/fp4' or identity['provider'] != 'ambient/fp4':
        raise SystemExit('Only Sail FP4 to Ambient FP4 transition approved')
    if identity['pairs'] != 6 or identity['budget'] != 6:
        raise SystemExit('Transition requires six pairs and the existing $6 total ceiling')
    for key, value in old['identity'].items():
        if key not in ('provider', 'sources') and identity.get(key) != value:
            raise SystemExit('Transition protocol changed: ' + key)
    for name, value in old['identity']['sources'].items():
        if name not in ('run_deepseek_v7.py', 'openrouter_deepseek_v7.py') and identity['sources'].get(name) != value:
            raise SystemExit('Transition source changed: ' + name)
    marker = out / 'provider-transition.json'
    if marker.exists():
        return
    if (out / 'api/attempts.jsonl').exists():
        raise SystemExit('Refusing to overwrite active ledger')
    (out / 'api/cache').mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / 'api/attempts.jsonl', out / 'api/attempts.jsonl')
    replay = {}
    for file in (source / 'api/cache').glob('*.json'):
        record = json.loads(file.read_text(encoding='utf-8'))
        b.convert(record['response'], paid=True)
        replay[b.digest(record['context'])] = {'request': b.digest(normalized(record['request'])), 'cache': file.name}
        # Keep original names and provider fields: these settle prior Sail reservations once.
        shutil.copy2(file, out / 'api/cache' / file.name)
    for file in (source / 'api').glob('error-*.json'):
        record = json.loads(file.read_text(encoding='utf-8'))
        replay.setdefault(b.digest(record['context']), {'request': b.digest(normalized(record['request'])), 'cache': None})
        shutil.copy2(file, out / 'api' / file.name)
    shutil.copytree(source / 'grades', out / 'grades', dirs_exist_ok=True)
    b.atomic(out / 'transition-replay.json', replay)
    b.atomic(marker, {'source_run': 47498640482, 'prior_manifest': old,
                     'from': 'sail-research/fp4', 'to': 'ambient/fp4',
                     'quantization': 'Both report fp4; identical recipe/checkpoint not verified',
                     'completed_cells': '43 unchanged Sail cells',
                     'mixed_cell': 'pair-5-earned-done',
                     'new_cells': 'pair 5 formula/full, stated/done',
                     'all_prior_attempt_reservations_retained': True})


def guard(client, out):
    replay = json.loads((out / 'transition-replay.json').read_text())
    original = client.complete
    def complete(body, context):
        prior = replay.get(b.digest(context))
        if prior:
            if b.digest(normalized(body)) != prior['request']:
                raise RuntimeError('Transition replay changed experiment payload; refusing spend')
            if prior['cache']:
                record = json.loads((out / 'api/cache' / prior['cache']).read_text(encoding='utf-8'))
                return b.convert(record['response'], paid=True)
        return original(body, context)
    client.complete = complete
