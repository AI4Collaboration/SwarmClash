"""Reconstruct and verify all 28 Terra and Sol team-size scaling trials; no provider calls."""
import csv
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs/business'))
import api
import portfolio as p

ROOT = Path(__file__).resolve().parent
MODELS = (
    ('gpt-6.1-terra', 'openai/gpt-6.1-terra'),
    ('gpt-6.2-sol', 'openai/gpt-6.2-sol'),
)
SIZES = (1, 2, 4, 8, 16, 32, 64)


def check_request_bytes(pf, actor, meta, reply):
    older, previous = pf.cutoffs
    packet = pf.ledger.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
    payload = dict(
        model=meta['team_a_model'],
        messages=[
            dict(role='system', content=p.ROLE),
            dict(role='user', content=api._format_user_content(packet, use_cache=False)),
        ],
        response_format=dict(type='json_object'),
        stream=True,
        stream_options=dict(include_usage=True),
    )
    body = api._encode_request(payload, None)
    assert len(body) == reply['request_bytes'], (meta['team_a_model'], meta['m'], meta['seed'], pf.round, actor)


def check_trial(path, model_id, size, seed, summary):
    meta = p.read_json(path / 'meta.json')
    assert meta['contracts'] == p.build_contract_specs(
        domain='tech', case='sales', relationship='competitive', m=size, rounds=12, seed=seed)
    assert meta['protocol'] == 10 and summary['scoring_version'] == 13
    assert meta['team_a_model'] == meta['team_b_model'] == model_id
    assert meta['effort'] is None and not meta['event_driven'] and meta.get('model_seed') is None

    pf = p.PortfolioLedger(meta['contracts'], protocol=10)
    e = pf.ledger
    for shift in range(1, 13):
        pf.phase(shift)
        block = p.read_json(path / f'shift-{shift:02}.json')['contracts']['1']
        orders = {}
        for actor, row in block.get('decisions', {}).items():
            check_request_bytes(pf, actor, meta, row)
            assert row['finish_reason'] == 'stop'
            orders[actor] = row['decision']['actions']
        result = pf.apply_orders(meta, orders)
        assert result['events'] == block['events']

    m, = summary['contracts']
    assert m == pf.metrics()
    fail_counts = {k: len(v) for k, v in sorted(m['failure_modes'].items())}
    return dict(
        model=model_id.split('/')[-1],
        m=size,
        agents=2 * size,
        seed=seed,
        outcome=m['term'] or 'deadlock',
        cash_A=e.cash['A'],
        cash_B=e.cash['B'],
        net_cash=m['net_cash'],
        dwl=m['dwl'],
        pareto=int(bool(m['pareto_improvement'])),
        horizon=summary['effective_horizon'],
        decisions=summary['decisions'],
        attempts=summary['attempts'],
        actions=m['attempted_actions'],
        declines=m['declines'],
        race_declines=m['race_declines'],
        post_close_declines=m['post_close_declines'],
        contradictions=m['intra_team_contradictions'],
        leaks=m['leaks'],
        failure_total=sum(fail_counts.values()),
        failure_modes=';'.join(f'{k}:{v}' for k, v in fail_counts.items()),
        prompt_tokens=summary['tokens']['prompt'],
        cached_tokens=summary['tokens']['cached'],
        completion_tokens=summary['tokens']['completion'],
        reasoning_tokens=summary['tokens']['reasoning'],
        max_request_bytes=summary['max_request_bytes'],
        max_inbox_events=m['max_inbox_events'],
    )


def verify():
    rows = []
    for (slug, model_id), size in product(MODELS, SIZES):
        folder = ROOT / slug / f'm{size}'
        pair = p.verify_pair(folder)['trials']
        assert list(pair) == [1, 2]
        for seed, summary in pair.items():
            rows.append(check_trial(folder / f'seed-{seed}', model_id, size, seed, summary))
    return rows


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O to enable checks.')
    data = verify()
    writer = csv.DictWriter(sys.stdout, fieldnames=data[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
