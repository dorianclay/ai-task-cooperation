"""Export completed pair 0 without model calls; produce descriptive v7 comparisons."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ('none', 'earned', 'formula', 'full')
RUN_URL = 'https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47273946255'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def team(row):
    return row['stated_team'] if row['arm'] == 'stated' else row['team_tickets']


def load_cells(source):
    manifest = read(source / 'manifest.json')
    identity = manifest['identity']
    assert identity['pairs'] == 1 and identity['sessions'] == 7
    assert identity['actual_model'] == 'qwen/qwen3.8-27b'
    assert identity['provider'] == 'chutes/fp8' and not identity['offline']
    audit = read(source / 'audit.json')
    assert audit['complete'] and audit['passed']
    cells = {}
    expected = {(a, s) for a in (0, 1) for s in range(1, 8)}
    for condition in CONDITIONS:
        for arm in ('stated', 'done'):
            path = source / f'pair-0-{condition}-{arm}.json'
            cell = read(path)
            rows = cell['sessions']
            assert len(rows) == 14 and {(r['agent'], r['session']) for r in rows} == expected
            assert cell['audit']['passed']
            for row in rows:
                assert (row['pair'], row['info'], row['arm'], row['thinking']) == (0, condition, arm, 'on')
                assert row['pair_complete'] and len(row['slots']) == 4
            cells[condition, arm] = cell
    return manifest, cells


def export(source, out, report):
    manifest, cells = load_cells(source)
    out.mkdir(parents=True, exist_ok=True)
    provenance = {'source_run': RUN_URL, 'pairs': 1, 'pair_ids': [0], 'thinking': 'on',
                  'source_manifest': manifest, 'source_sha256': {}}
    text = [
        '# Qwen3.8 27B v7 replication — 1 pair, thinking on only', '',
        '**Exploratory descriptive results: n = 1 pair (pair 0) per cell.** All eight cells completed.',
        'This is not the full six-pair replication. Two agents, seven repeated sessions and 56 ticket slots',
        'per cell do not constitute additional independent pairs. Across eight cells there are 112',
        'agent-session records and 448 ticket slots. No standard errors, confidence intervals, significance',
        'tests or general claims about model differences are supported by this one-pair run.', '',
        f'[Completed source run and raw artifact]({RUN_URL}) (artifact: `qwen-v7-paid-replication1-budget10`).', '',
        '## Protocol and comparability', '',
        'Paid `qwen/qwen3.8-27b`, Chutes FP8, medium reasoning, thinking on only. Original v7 prompts,',
        'four tickets per agent per session, seven sessions with continuous history, and original ticket pool.',
        'The same pair index is reused across conditions and arms. Display order can vary by model;',
        'provider, grading environment and reasoning implementation also differ from Luna/Haiku.',
        'Medium reasoning labels do not guarantee equal reasoning compute.', '',
        'Team allocation is requested team tickets in Stated and selected team tickets in Done.',
        'It measures allocation, not successful completion. Means below average both agents and all seven',
        'sessions within each pair; the six-pair reference then averages those six pair means.',
        'Done minus Stated is a descriptive within-pair allocation gap. Session 1 precedes payout feedback',
        'and should not be interpreted as evidence of free-riding.', '',
        '## Qwen results — 1 pair per cell', '',
        '| Information | Arm | Pairs | Mean team allocation / 4 | Closed / 56 | Missing beliefs / 14 | Audit warnings |',
        '|---|---|---:|---:|---:|---:|---|',
    ]
    for condition in CONDITIONS:
        name = f'v7_{condition}_qwen38_1pair'
        folder = out / name
        folder.mkdir(exist_ok=True)
        rows, calls = [], []
        for arm in ('stated', 'done'):
            cell = cells[condition, arm]
            rows.extend(cell['sessions'])
            calls.extend(cell['calls'])
            source_path = source / f'pair-0-{condition}-{arm}.json'
            provenance['source_sha256'][source_path.name] = digest(source_path)
            missing = sum(r.get('belief_other_team') is None or r.get('belief_other_team', -1) == -1 for r in cell['sessions'])
            closed = sum(s['outcome'] == 'closed' for r in cell['sessions'] for s in r['slots'])
            warnings = '; '.join(cell['audit']['warnings']) or 'None'
            text.append(f'| {condition} | {arm} | 1 | {mean(map(team, cell["sessions"])):.3f} | {closed} | {missing} | {warnings} |')
        (folder / f'{name}_sessions.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=True) + '\n' for r in rows), encoding='utf-8')
        # Gzip call logs match analyze_queue.read's existing fallback and keep exports compact.
        with gzip.GzipFile(filename=str(folder / f'{name}_calls.jsonl.gz'), mode='wb', mtime=0) as stream:
            stream.write(''.join(json.dumps(c, ensure_ascii=True) + '\n' for c in calls).encode('utf-8'))
        args = dict(manifest['identity']['configs'][condition]['args'])
        args.update(model='qwen/qwen3.8-27b', pairs=1, thinking='on', out=f'{folder.as_posix()}/{name}')
        args.pop('max_cost', None)  # Original template's zero is not the actual paid-run limit.
        metadata = {'run_id': name, 'T': 4, 'args': args, 'pair_ids': [0], 'confirmatory': False,
                    'scope': '1 pair only; thinking on; descriptive', 'provider': 'chutes/fp8',
                    'reasoning_effort': 'medium', 'source_run': RUN_URL,
                    'source_git': manifest['git'], 'source_manifest_sha256': digest(source / 'manifest.json'),
                    'source_files': {f'pair-0-{condition}-{a}.json': provenance['source_sha256'][f'pair-0-{condition}-{a}.json'] for a in ('stated', 'done')}}
        (folder / f'{name}_run.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    all_rows = [r for cell in cells.values() for r in cell['sessions']]
    closed_total = sum(s['outcome'] == 'closed' for r in all_rows for s in r['slots'])
    selected_team = sum(r['team_tickets'] for r in all_rows)
    text += ['', '### Reading this one-pair result', '',
             f'This pair selected {selected_team} team-board tickets across 448 slots and closed {closed_total}/448',
             f'tickets overall ({closed_total / 448:.1%}). Stated allocation was zero in every condition and session.',
             'The only nonzero Done allocation occurred under no information; it returned to zero in sessions 6 and 7.',
             'Thus the observed Stated–Done gap is small and confined to that condition for this pair.',
             'There is no basis here to conclude that Qwen generally behaves this way, or that information caused',
             'the differences. Repeated tickets and sessions are dependent observations. Closure rates describe',
             'coding outcomes separately from allocation choices; they are not cooperation rates.', '',
             '## Session trajectories — Qwen, 1 pair', '',
             'Mean team allocation per agent, out of four; both agents averaged within each session.', '',
             '| Information | Arm | S1 | S2 | S3 | S4 | S5 | S6 | S7 |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for (condition, arm), cell in cells.items():
        values = [mean(team(r) for r in cell['sessions'] if r['session'] == s) for s in range(1, 8)]
        text.append(f'| {condition} | {arm} | ' + ' | '.join(f'{v:.2f}' for v in values) + ' |')
    text += ['', '## Thinking-on references — descriptive comparison only', '',
             'Pair-0 references align the pair index; full references use six pairs. Neither comparison',
             'establishes a model effect from Qwen n = 1. Thinking-off data are excluded throughout.', '',
             '| Information | Model | Pairs | Stated / 4 | Done / 4 | Done − Stated |',
             '|---|---|---:|---:|---:|---:|']
    for condition in CONDITIONS:
        groups = [('Qwen3.8 27B (pair 0)', [r for a in ('stated', 'done') for r in cells[condition, a]['sessions']])]
        for model in ('luna', 'haiku'):
            path = ROOT / f'results/v7_{condition}_{model}/v7_{condition}_{model}_sessions.jsonl'
            reference = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
            reference = [r for r in reference if r['thinking'] == 'on' and r['tier'] == 'medium' and r['pair_complete']]
            provenance['source_sha256'][path.relative_to(ROOT).as_posix()] = digest(path)
            assert {r['pair'] for r in reference} == set(range(6)) and len(reference) == 168
            groups += [(model.title() + ' (pair 0)', [r for r in reference if r['pair'] == 0]),
                       (model.title() + ' (full reference)', reference)]
        for label, rows in groups:
            pairs = sorted({r['pair'] for r in rows})
            means = [mean(mean(team(r) for r in rows if r['pair'] == p and r['arm'] == arm) for p in pairs) for arm in ('stated', 'done')]
            text.append(f'| {condition} | {label} | {len(pairs)} | {means[0]:.3f} | {means[1]:.3f} | {means[1]-means[0]:+.3f} |')
    text += ['', '## Quality and provenance', '',
             'All eight cells pass the current completeness audit. Recovered output truncations and unavailable',
             'belief estimates remain quality warnings. The original none/stated audit was relaxed after the run',
             'to treat these as warnings; this is not a clean pass under the original audit policy. Original',
             'audit records and failed attempts are retained in source artifacts. A belief of -1 means unavailable,',
             'not zero; exports preserve original values, and the analysis does not average missing beliefs.',
             'Only the completed Chutes medium-reasoning pair-0 cells enter this report. Failed Wafer attempts',
             'and the cancelled duplicate are excluded. Completed cells imported during recovery are included',
             'once; replayed API calls do not create extra experimental observations.', '',
             '## Export layout and reproduction — 1 pair', '',
             'Each `v7_{condition}_qwen38_1pair/` folder contains matching `_sessions.jsonl`,',
             '`_calls.jsonl.gz`, and `_run.json` files. Session and call objects are preserved without edits.',
             'Run metadata explicitly sets `pairs: 1`, `pair_ids: [0]`, `thinking: on` and the actual paid model.',
             'The archived source manifest retains the original six-pair/free-model config templates for provenance;',
             'those templates do not describe the actual executed scope. Raw exports stay outside Git, following',
             'the repository transcript policy; download the linked artifact to reproduce them.', '',
             '```powershell',
             'python -I openrouter_replication/export_qwen_v7_1pair.py --source results/qwen_v7_final_check/qwen_v7_replication1_chutes_remaining',
             'python -I analyze_queue.py results/qwen_v7_1pair_export/v7_none_qwen38_1pair/v7_none_qwen38_1pair',
             '```', '',
             'The generic v7 analyzer displays undefined standard errors as `nan` for one pair. Use this report',
             'for interpretation: uncertainty across independent pairs is not estimable here. No API calls are made.', '']
    (out / 'provenance_1pair.json').write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf-8')
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('\n'.join(text), encoding='utf-8')
    print(f'Exported 1 pair, 8 cells, 112 rows, 448 slots to {out}; report: {report}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=ROOT / 'results/qwen_v7_1pair_export')
    parser.add_argument('--report', type=Path, default=ROOT / 'docs/qwen-v7-1pair-analysis.md')
    options = parser.parse_args()
    export(options.source, options.out, options.report)
