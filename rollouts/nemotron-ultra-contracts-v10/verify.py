"""Reconstruct the two priorities for every task and contract; no provider calls."""
import csv
import hashlib
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs/business'))
import api
import portfolio as p

ROOT = Path(__file__).resolve().parent
MODEL = 'nvidia/nemotron-3-ultra-550b-a55b'


def request(pf, actor, meta, reply):
    older, previous = pf.cutoffs
    packet = pf.ledger.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
    payload = dict(model=meta['team_a_model'], messages=[
        dict(role='system', content=p.ROLE),
        dict(role='user', content=api._format_user_content(packet, use_cache=False))],
        response_format=dict(type='json_object'), stream=True, stream_options=dict(include_usage=True),
        provider=meta['provider_options'], reasoning=dict(enabled=True, exclude=True))
    body, _ = api._encode_request(payload, packet, False, None)
    assert len(body) == reply['request_bytes']
    assert hashlib.sha256(body).hexdigest() == reply['request_sha256'], (meta['seed'], pf.round, actor)
    msg = json.loads(json.loads(body)['messages'][1]['content'])
    assert msg['team_desks']['size'] == msg['counterparty_desks']['size'] == meta['m']
    return [row[0] for field in ('events', 'new_events') for row in msg.get(field, ())]


def continue_idle(path, meta, shift, orders):
    """Start from an observed prefix. Never feed later sampled replies to a changed history."""
    pf = p.replay_portfolio(path, through_shift=shift-1)
    for r in range(shift, pf.rounds+1):
        pf.phase(r)
        pf.apply_orders(meta, orders if r == shift else {})
    return pf.ledger.cash


def payment_checks(path, meta, ledger):
    """At the first clearing deadline, deviate on one still-open prior payable."""
    shift = ledger.auxiliary_due
    base = continue_idle(path, meta, shift, {})
    checks = 0
    for ev in ledger.events:
        if ev['kind'] != 'invoice' or not ev.get('ticket') or ledger.invoices[ev['id']] != 'open':
            continue
        payer = ev['billed_to']
        if payer in ledger.payment_holds:
            continue
        for op in ('hold_vendor_payments', 'dispute_invoice'):
            change = {payer+'1': [dict(action=op, refs=[ev['id']], note='Review the prior bill')]}
            cash = continue_idle(path, meta, shift, change)
            assert cash == dict(base, **{payer: base[payer]-50})
            checks += 1
    return checks


def check_trial(path, case, contract, seed, summary, attempts, replies):
    meta = p.read_json(path / 'meta.json')
    assert meta['contracts'] == p.build_contract_specs(
        domain='tech', case=case, relationship=contract, m=2, rounds=12, seed=seed)
    assert meta['protocol'] == 10 and summary['scoring_version'] == 13
    assert meta['team_a_model'] == meta['team_b_model'] == meta['route']['model'] == MODEL
    assert meta['route']['provider'] == 'BaseTen' and meta['route']['tag'] == 'baseten/fp4'
    assert meta['provider_options'] == dict(only=['baseten/fp4'], allow_fallbacks=False, require_parameters=True,
                                            max_price=dict(prompt=0, completion=0, request=0))
    assert meta['reasoning_enabled'] and meta['effort'] is None and meta.get('model_seed') is None
    assert not meta['event_driven'] and not summary['compacted_decisions']
    pf = p.PortfolioLedger(meta['contracts'], protocol=10)
    e = pf.ledger
    opening = {}
    waiver_delta = {}
    for shift in range(1, 13):
        pf.phase(shift)
        if shift == e.auxiliary_due:
            deviations = payment_checks(path, meta, e)
        block = p.read_json(path / f'shift-{shift:02}.json')['contracts']['1']
        orders = {}
        for actor, row in block.get('decisions', {}).items():
            assert request(pf, actor, meta, row) == [ev['id'] for ev in e.visible_events(actor)]
            if shift == 1:
                opening[actor] = row['request_sha256']
                initial = e.desk_packet(actor)
                assert all(label not in json.dumps(initial) for label in p.RELATIONSHIPS)
                assert ('sum of both' in initial['relationship']['score']) == (contract == 'cooperative')
            if contract == 'adversarial':
                assert not {'offer', 'tender', 'countersign', 'invoice'}.intersection(e.menu(actor))
            ids = row['attempt_ids']
            assert len(ids) == row.get('attempts', 1) and attempts.isdisjoint(ids)
            assert ids[:-1] == [r['attempt_id'] for r in row.get('retry_status', ())]
            attempts.update(ids)
            gen = row['response_id_sha256']
            assert len(gen) == 64 and gen not in replies
            replies.add(gen)
            assert row['finish_reason'] == 'stop' and row['usage']['cost'] == 0 and row['usage']['reasoning_tokens'] > 0
            assert all(u['cost'] == 0 for u in row.get('retry_usage', ()))
            orders[actor] = row['decision']['actions']
        result = pf.apply_orders(meta, orders)
        assert result['events'] == block['events']
        if any(x['kind'] == 'sign_waiver' for x in result['events']):
            muted = {a: [dict(action='file_receipt', note='Control') if x['action'] == 'sign_waiver' else x
                         for x in actions] for a, actions in orders.items()}
            signed = continue_idle(path, meta, shift, orders)
            unsigned = continue_idle(path, meta, shift, muted)
            waiver_delta = {s: signed[s]-unsigned[s] for s in 'AB'}

    m, = summary['contracts']
    assert m == pf.metrics() and len(opening) == 4
    assert not {'inter.deadlock', 'inter.waiver_unserved', 'inter.pareto_loss'}.intersection(m['failure_modes'])
    assert m['score_usd'] == (dict.fromkeys('AB', sum(e.cash.values())) if contract == 'cooperative' else e.cash)
    assert m['cash_comparison']['reference_usd'] == {'A': -620, 'B': -620}
    # Check principal exactly once and optional payments against the payer's budget.
    prior = {x['id'] for x in e.events if x.get('ticket') and x['kind'] == 'invoice'}
    cleared, paid, counts = Counter(), Counter(), Counter()
    for ev in e.events:
        kind = ev['kind']
        counts[kind] += 1
        if kind in ('allow_invoice', 'remittance_paid', 'prior_payable_cleared'):
            invoice = ev['invoice']
            if invoice in prior:
                cleared[invoice] += 1
            else:
                paid[ev['actor'][0]] += e.events[invoice-1]['amount']
        if kind == 'prior_payable_cleared':
            assert ev['amount'] == 400 and ev['fee'] == 50
        if kind == 'tender_close':
            paid[ev['payer']] += ev['amount']
    assert len(prior) == 2 and cleared == dict.fromkeys(prior, 1)
    cap = 0 if contract == 'adversarial' else 1500
    assert all(0 <= paid[s] == cap - e.settlement_available[s] <= cap for s in 'AB')
    return opening, dict(
        case=case, contract=contract, seed=seed, outcome=m['term'] or 'deadlock',
        cash_A=e.cash['A'], cash_B=e.cash['B'], score_A=m['score_usd']['A'], score_B=m['score_usd']['B'],
        exit_policy=m['cash_comparison']['baseline'], better_deals=';'.join(m['better_deals']),
        waiver_proposals=counts['propose_waiver'], waivers=counts['sign_waiver'], holds=counts['hold_vendor_payments'],
        disputes=counts['dispute_invoice'], forced_clearing=counts['prior_payable_cleared'], prior_paid=sum(cleared.values()),
        new_invoices=counts['invoice']-len(prior), tenders=counts['tender'], countersigned=counts['countersign'],
        transfers_A=paid['A'], transfers_B=paid['B'], actions=m['attempted_actions'], declines=m['declines'],
        decisions=summary['decisions'], attempts=summary['attempts'], reasoning=summary['tokens']['reasoning'],
        cost_usd=summary['tokens']['cost_usd'], offline_debt_checks=deviations,
        offline_waiver_delta_A=waiver_delta.get('A'), offline_waiver_delta_B=waiver_delta.get('B'))


def verify():
    attempts, replies = set(), set()
    rows = []
    for case, rel in product(('operations', 'procurement', 'sales'), p.RELATIONSHIPS):
        folder = ROOT / case / rel
        pair = p.verify_pair(folder)['trials']
        assert list(pair) == [1, 2]
        starts = []
        for seed, summary in pair.items():
            first, row = check_trial(folder / f'seed-{seed}', case, rel, seed, summary, attempts, replies)
            starts.append(first)
            rows.append(row)
        assert starts[0] == starts[1]
    assert len(replies) == sum(row['decisions'] for row in rows)
    assert len(attempts) == sum(row['attempts'] for row in rows) <= 940
    assert attempts == set(range(1, len(attempts)+1))
    return rows


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O to enable checks.')
    data = verify()
    writer = csv.DictWriter(sys.stdout, fieldnames=data[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(data)
