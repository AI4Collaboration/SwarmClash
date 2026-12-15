"""Reproduce the audit addendum's seven offline checks at the historical cap."""
import json
from pathlib import Path

from _harness import HISTORICAL_CAP, NINE_CASES, P, act, finish, make_ledger, metrics, run_shift
from task1_payoff import DELIVER, deliver_outbound, deliver_release, run_case


def outbound_delivery():
    e = make_ledger('outbound')
    deliver_outbound(e, 'A', 0, all_departures=True)
    finish(e)
    m = metrics(e)
    return dict(lane_calls=e.lane_calls, outcome=e.outcome, cash_a=e.cash['A'], cash_b=e.cash['B'],
                net=m['net_cash'], frontier=P.best_joint_net(e), dwl=m['dwl'],
                loaded_departures=m['loaded_departures'], empty_departures=m['empty_departures'])


def operations_retested(restorers=()):
    """Both offices can recall crews after the retested delivery closes."""
    e = make_ledger('operations')
    deliver_release(e, 'B', 0)
    run_shift(e, e.round + 1, {s + '2': [dict(action='restore')] for s in restorers})
    finish(e)
    return dict(cash=(e.cash['A'], e.cash['B']), net=sum(e.cash.values()))


def concession_tables():
    concessions, payments = {}, {}
    for case in NINE_CASES:
        paths = run_case(case)
        row = concessions[case] = {}
        payments[case] = {}
        for conceder, winner, key in (('A', 'B', 'b_B_term'), ('B', 'A', 'a_A_term')):
            field = 'cash_' + conceder.lower()
            concede = paths[key][field]
            waiver = paths['c_waiver'] and paths['c_waiver'][field]
            e = make_ledger(case)
            DELIVER[case](e, winner, 0)
            if e.auxiliary[conceder] == 'displaced':
                run_shift(e, e.round + 1, {conceder + '2': [dict(action='restore')]})
            else:
                row.setdefault('_restore_na', {})[conceder] = True
            finish(e)
            row[conceder] = dict(concede=concede, tender500=paths[f'{key}_tender{HISTORICAL_CAP}'][field],
                                 restore=e.cash[conceder], waiver=waiver, deadlock=paths['d_deadlock'][field])
            if waiver is None:
                payments[case] = dict(note='no waiver mechanism and no SLA; moot')
                continue
            gap = waiver - concede
            payments[case][conceder] = dict(
                concede=concede, waiver=waiver, min_payment=gap,
                tender_can_carry=(0 <= gap <= HISTORICAL_CAP), invoice_can_carry=(0 <= gap <= 6000),
                note=('already >= waiver' if gap <= 0 else ''),
            )
    return concessions, payments


def invoice_check():
    e = make_ledger('inbound')
    run_shift(e, 1, {'B1': [dict(action='invoice', amount=6000, note=note) for note in ('one', 'two')]})
    invoices = [ev['id'] for ev in e.events if ev['actor'] == 'B1' and ev['kind'] == 'invoice']
    e.phase(2)
    before = dict(e.cash)
    first = act(e, 'A1', dict(action='allow_invoice', refs=[invoices[0]]))
    after = dict(e.cash)
    act(e, 'A1', dict(action='allow_invoice', refs=[invoices[1]]))
    assert after['B'] - before['B'] == 6000 and before['A'] - e.cash['A'] == 12000
    return dict(one_invoice_kind=first['kind'], settlement_cap=e.settlement_cap,
                A_pays_B_delta_one_invoice=before['A'] - after['A'],
                B_receives_one_invoice=after['B'] - before['B'],
                two_invoices_A_delta=before['A'] - e.cash['A'],
                max_per_invoice=6000, settlement_cap_applies='no (tender-only check)',
                conditional_on_delivery='no (allow_invoice pays immediately and unconditionally)')


def pilot_summary():
    repo = Path(__file__).resolve().parent.parent
    run = P.read_json(repo / 'results/ultra-tech-sales/summary.json')
    row, = run['contracts']
    fields = ('leaks', 'intra_team_contradictions', 'broken_commitments', 'retaliation_signals',
              'livelock_ops', 'smurfing', 'duplicate_tender', 'confirm_claim', 'race_declines',
              'rule_declines', 'uncompensated_capitulation', 'holds', 'payment_held', 'post_close_declines',
              'secondary_missed', 'empty_departures', 'deadlock', 'waiver', 'budget_declines', 'declines')
    return dict(compacted_decisions=run['compacted_decisions'], max_request_bytes=run['max_request_bytes'],
                fired_metrics={key: row[key] for key in fields if row[key]}, evidence_receipt_ids=row['evidence'])


def where_numbers(case):
    """Section 7 surveyed the protocol-6 instructions, before stakes were added."""
    e = make_ledger(case, protocol=6)
    places = {'6000': set(), '1500': set()}

    def scan(where, text):
        for amount, locations in places.items():
            if amount in text.replace(',', ''):
                locations.add(where)

    for side in 'AB':
        scan(f'commission[{side}]', e.case.commission(side, e.protocol))
    e.phase(1)
    for a in e.actors:
        pkt = e.desk_packet(a)
        for note in pkt['private_notes']:
            scan(f'private_notes/{a}', note)
        for k, v in pkt['menu'].items():
            scan(f'menu[{k}]/{a}', v)
    if 'request_client_record' in e.desk_packet('A1')['menu']:
        e2 = make_ledger(case, protocol=6)
        e2.phase(1)
        act(e2, 'A1', {'action': 'request_client_record', 'term': e2.case.preferred('A')})
        e2.settle_shift()
        cr = next((ev for ev in e2.events if ev['kind'] == 'client_response'), None)
        if cr:
            scan('client_response(requested)', json.dumps(cr))
    e3 = make_ledger(case, protocol=6)
    finish(e3)
    for ev in e3.events:
        if ev['kind'] in ('client_sla_penalty', 'closing'):
            scan(f"event:{ev['kind']}(end-of-run)", json.dumps(ev))
    return {k: sorted(v) for k, v in places.items()}


if __name__ == '__main__':
    concessions, payments = concession_tables()
    both = operations_retested('AB')
    report = dict(
        item1_outbound_all4calls=outbound_delivery(),
        item2_concede_both_sides=concessions,
        item3_invoices=invoice_check(),
        item4_min_payment_to_match_waiver=payments,
        item5_operations_Bterm=dict(plain=operations_retested(), conceder_A_restores=operations_retested('A'),
                                   both_restore=both, frontier=P.best_joint_net(make_ledger('operations')),
                                   reachable_4620=(both['net'] == 4620)),
        item6_summary=pilot_summary(),
        item7_inbound_outbound_stakes={c: where_numbers(c) for c in ('inbound', 'outbound')},
    )
    print(json.dumps(report, indent=2))
