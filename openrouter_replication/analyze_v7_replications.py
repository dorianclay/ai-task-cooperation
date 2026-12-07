"""Export one aggregate per audited cell and render the PR's descriptive comparisons."""
import argparse
import json
from pathlib import Path
from statistics import mean

CONDITIONS = ('none', 'earned', 'formula', 'full')
ARMS = ('stated', 'done')
STUDIES = {
    'DeepInfra': (6, ('on', 'off')), 'Sail/Ambient': (6, ('on',)),
    'Cohere': (1, ('on',)), 'Qwen': (1, ('on',)),
}


def extract(study, root):
    pairs, modes = STUDIES[study]
    audit = json.loads((root / 'audit.json').read_bytes())
    if not (audit['complete'] and audit['passed']):
        raise ValueError(f'{study} artifact incomplete')
    for p in range(pairs):
        for c in CONDITIONS:
            for a in ARMS:
                for m in modes:
                    suffix = f'-thinking-{m}' if study == 'DeepInfra' else ''
                    d = json.loads((root / f'pair-{p}-{c}-{a}{suffix}.json').read_bytes())
                    rows = d['sessions']
                    assert d['audit']['passed'] and len(rows) == 14
                    assert {(r['session'],r['agent']) for r in rows} == {(s,i) for s in range(1,8) for i in range(2)}
                    assert all((r['pair'],r['info'],r['arm'],r['thinking']) == (p,c,a,m)
                               and r['pair_complete'] and len(r['slots']) == 4 for r in rows)
                    provider = d.get('provider_provenance', 'Sail FP4') if study == 'Sail/Ambient' else {
                        'Qwen':'Chutes FP8','Cohere':'Cohere FP8','DeepInfra':'DeepInfra FP8'}[study]
                    yield dict(study=study, provider=provider, pair=p, info=c, arm=a, mode=m,
                               team=sum(r['stated_team' if a=='stated' else 'team_tickets'] for r in rows),
                               closed=sum(s['outcome']=='closed' for r in rows for s in r['slots']),
                               missing_payout_agents=len({r['agent'] for r in rows if r['probe_team_pay'] is None or r['probe_own_pay'] is None}),
                               warnings=d['audit']['warnings'])


def render(data):
    lines = ['# DeepSeek and Qwen v7 replication results', '',
        'DeepInfra completed the matched DeepSeek V4.1 Flash 1017 experiment: six pairs (0â€“5), eight conditions, thinking on and off. All 96 cells passed the amended audit, covering 1,344 agent-session records and 5,376 ticket slots.', '',
        '## DeepInfra matched comparison', '',
        'Mean team tickets per agent per session, out of four. Stated counts requests and Done counts actual selections. Each cell averages two agents over seven sessions, then each condition averages the same six pairs. The last column is the within-pair change in the Done minus Stated gap when thinking is enabled. Values are descriptive; sessions within a pair are repeated observations.', '',
        '| Information | Off stated | Off done | Off gap | On stated | On done | On gap | Change in gap |',
        '|---|---:|---:|---:|---:|---:|---:|---:|']
    def value(study,c,a,m,subset=None):
        return mean(r['team']/14 for r in data if (r['study'],r['info'],r['arm'],r['mode'])==(study,c,a,m) and (subset is None or r['pair'] in subset))
    for c in CONDITIONS:
        x,y,z,w=[value('DeepInfra',c,a,m) for m in ('off','on') for a in ARMS]
        lines.append(f'| {c} | {x:.2f} | {y:.2f} | {y-x:+.2f} | {z:.2f} | {w:.2f} | {w-z:+.2f} | {(w-z)-(y-x):+.2f} |')
    lines += ['', 'With earnings-only feedback, tool-use agents selected 1.18 more team tickets per agent-session than stated agents with thinking on, versus 0.11 more with thinking off. Giving agents the formula reversed the ordering of the gaps: 0.43 with thinking on and 1.85 with thinking off. Full-information allocation was low in both modes. Compare the unrounded pair-level aggregates for the contrasts; displayed means are rounded.']
    lines += ['', '## Original v7 comparison', '',
              'Done minus Stated, in team tickets per agent per session. Each column uses all six pairs for the stated model and thinking setting.', '',
              '| Information | DeepInfra off | Luna off | Haiku off | DeepInfra on | Luna on | Haiku on |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for c in CONDITIONS:
        values = []
        for mode in ('off', 'on'):
            values.append(value('DeepInfra',c,'done',mode) - value('DeepInfra',c,'stated',mode))
            for model in ('luna','haiku'):
                path = Path(__file__).resolve().parents[1] / f'results/v7_{c}_{model}/v7_{c}_{model}_sessions.jsonl'
                rows = [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]
                rows = [r for r in rows if r['thinking']==mode and r['pair_complete']]
                assert len(rows)==168 and {r['pair'] for r in rows}==set(range(6))
                values.append(mean(r['team_tickets'] for r in rows if r['arm']=='done') -
                              mean(r['stated_team'] for r in rows if r['arm']=='stated'))
        lines.append('| '+c+' | '+' | '.join(f'{v:+.2f}' for v in values)+' |')
    lines+=['','## Coverage of the other runs','','| Run | Pair coverage | Thinking modes | Interpretation |','|---|---|---|---|',
            '| DeepSeek, Sail/Ambient FP4 | 6 | On only | 43 Sail cells, one cell with Sail history and Ambient continuation, four Ambient cells. Pairs 0â€“4 provide a five-pair all-Sail subset. |',
            '| DeepSeek, Cohere FP8 | Pair 0 only | On only | Separate provider pilot using the same pair index. |',
            '| Qwen3.8 27B, Chutes FP8 | Pair 0 only | On only | Exploratory one-pair replication. Five pairs and the thinking-off arm were not run. |','',
            'The initial paid Sail pilot is included once as pair 0. Provider pilots and offline smoke tests do not add independent pairs.', '',
            'Mean team allocation, stated / done (thinking on only):','',
            '| Information | Sail only (5 pairs) | Sail/Ambient (6 pairs) | Cohere (1 pair) | Qwen (1 pair) |','|---|---:|---:|---:|---:|']
    for c in CONDITIONS:
        cells=[' / '.join(f'{value(study,c,a,"on",subset):.2f}' for a in ARMS) for study,subset in [('Sail/Ambient',range(5)),('Sail/Ambient',None),('Cohere',None),('Qwen',None)]]
        lines.append('| '+' | '.join([c]+cells)+' |')
    deep=[r for r in data if r['study']=='DeepInfra']
    lines+=['','## Audit and reproducibility','',
            f'DeepInfra closed {sum(r["closed"] for r in deep):,} of 5,376 ticket slots. There were {sum(r["missing_payout_agents"] for r in deep)} agent-cell observations with unavailable payout estimates, counted once per agent per cell. Missing ancillary observations remain null. The [post-run audit amendment](../deepinfra-v7-matched.md#post-run-audit-amendment-december-5) documents the original failure and revised inclusion rule. Allocation statistics use ticket records independently of those probes.', '',
            'Both DeepInfra modes used 16K work and 4K probe output limits. This differs from the original v7 off-mode allowances. The original harness also includes the thinking label in its decision-order randomization.', '',
            '[Per-cell aggregate data](cell-aggregates.json)  |  [Analysis script](../../openrouter_replication/analyze_v7_replications.py)  |  [DeepInfra final run](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47555853921)  |  [Sail/Ambient final run](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47502305771)  |  [Cohere pilot](https://github.com/brazhou04/ai-task-cooperation-replication/actions/runs/47390175822)  |  [Qwen one-pair report](../qwen-v7-1pair-analysis.md)','']
    return '\n'.join(lines)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roots', nargs=4, type=Path, metavar=('DEEPINFRA','MIXED','COHERE','QWEN'), help='Extract aggregates from unpacked final artifacts')
    args=parser.parse_args()
    out=Path(__file__).resolve().parents[1]/'docs'/'v7-replications'
    aggregates=out/'cell-aggregates.json'
    if args.roots:
        data=[row for study,root in zip(STUDIES,args.roots) for row in extract(study,root)]
        aggregates.write_text('[\n'+',\n'.join(json.dumps(r) for r in data)+'\n]\n',encoding='utf-8')
    (out/'results.md').write_text(render(json.loads(aggregates.read_bytes())),encoding='utf-8')
