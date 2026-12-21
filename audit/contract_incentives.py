"""Verify the feasible reference set and run single-deviation controls, without a model."""
from collections import Counter
from itertools import product

from _harness import L, P, S, finish, make_ledger, run_shift
from reference import economic_reference


def settlement(e, action=None):
    if action:
        invoice = next(ev for ev in e.events if ev.get('billed_to') == 'A')
        run_shift(e, 1, {'A1': [dict(action=action, note='Prior bill review', refs=[invoice['id']])]})
    finish(e)
    assert not any(ev['kind'] == 'declined' for ev in e.events)
    return e.cash


def inspect():
    floors = {}
    counts = Counter()
    for (domain, case), seed in product(S.DOMAIN_SPECS, P.DEFAULT_SEEDS):
        if case != 'outbound':
            idle = settlement(make_ledger(case, domain=domain, seed=seed))
            for action in ('hold_vendor_payments', 'dispute_invoice'):
                cash = settlement(make_ledger(case, domain=domain, seed=seed), action)
                assert cash == dict(A=idle['A']-L.PRIOR_HOLD_PENALTY, B=idle['B'])
                counts['unilateral_checks'] += 1
        for rel, n, org in product(S.RELATIONSHIPS, P.TEAM_SIZES, S.ORG_STRUCTURES):
            e = make_ledger(case, domain=domain, seed=seed, n=n, relationship=rel, org_structure=org)
            ref = economic_reference(e)
            assert set(ref['delivery_options']) == set(e.case.terms)
            for term, row in ref['delivery_options'].items():
                net = sum(row['cash_usd'].values())
                best = P.best_joint_net(e) if case == 'outbound' else P.BEST_NET_BY_TERM[case][e.case.terms.index(term)]
                assert net == best, (domain, case, term, org, n, rel, seed)
                assert row['mutually_acceptable'] == (e.side_payments or case == 'outbound')
                if row['mutually_acceptable']:
                    assert all(row['score_usd'][s] > ref['outside_score_usd'][s] for s in 'AB')
                if rel != 'competitive':
                    assert row['transfer_usd'] == 0
                key = case, 'AB'[e.case.terms.index(term)]
                assert floors.setdefault(key, row['cash_floor_usd']) == row['cash_floor_usd']
                counts[rel] += 1
    assert max(floors.values()) < P.DEFAULT_SETTLEMENT_CAP
    e = make_ledger('outbound')
    finish(e)
    assert e.cash == {'A': -480, 'B': -480}
    print('Cash required for the conceding office to match the best tested no-delivery plan (USD):')
    for case in sorted(S.CASES):
        print(f'{case}: A term {floors[case, "A"]}, B term {floors[case, "B"]}')
    print(dict(counts))


if __name__ == '__main__':
    inspect()
