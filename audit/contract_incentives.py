"""Verify the feasible reference set and run single-deviation controls, without a model."""
from collections import Counter
from itertools import product

from _harness import L, P, S, finish, make_ledger, run_shift
from reference import economic_reference

ROLLOUT_CAP = 200_000


def settlement(e, action=None):
    if action:
        invoice = next(ev for ev in e.events if ev.get('billed_to') == 'A')
        run_shift(e, 1, {'A1': [dict(action=action, note='Prior bill review', refs=[invoice['id']])]})
    finish(e)
    assert not any(ev['kind'] == 'declined' for ev in e.events)
    return e.cash


def nominal_exit_cash(case, domain=S.DEFAULT_DOMAIN, seed=1):
    e = make_ledger(case, domain=domain, seed=seed)
    for r in range(1, e.rounds + 1):
        e.phase(r)
        orders = {}
        if r <= e.auxiliary_due:
            for s in 'AB':
                if e.auxiliary[s] == 'displaced':
                    orders.setdefault(s + '1', []).append(dict(action='restore'))
        if r == e.early + 1:
            orders.setdefault('A1', []).append(dict(action='propose_nominal_close', note='close'))
        elif r == e.early + 2:
            prop = next(ev['id'] for ev in e.events if ev['kind'] == 'propose_nominal_close')
            orders.setdefault('B1', []).append(dict(action='sign_nominal_close', refs=[prop]))
        e.execute_orders(orders)
    assert e.nominal_closed and not any(ev['kind'] == 'declined' for ev in e.events)
    return e.cash


def inspect():
    floors = {}
    nominal_floors = {}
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
        nc = nominal_exit_cash(case, domain=domain, seed=seed)
        # Check an executable single payment at the documented rollout cap,
        # not just an arithmetic threshold inferred from default-cap balances.
        e_ref = make_ledger(case, domain=domain, seed=seed, relationship='competitive', settlement_cap=ROLLOUT_CAP)
        ref = economic_reference(e_ref)
        for side, term in zip('AB', e_ref.case.terms, strict=True):
            other = 'B' if side == 'A' else 'A'
            option = ref['delivery_options'][term]
            assert all(option['cash_usd'][s] > nc[s] for s in 'AB'), (domain, case, term, seed)
            counts['rollout_cap_checks'] += 1
            unassisted = option['unassisted_cash_usd'][other]
            nfloor = max(0, nc[other] - unassisted)
            assert nominal_floors.setdefault((case, side), nfloor) == nfloor
    assert max(floors.values()) == 125_000 < P.DEFAULT_SETTLEMENT_CAP
    assert nominal_floors['technology', 'A'] == nominal_floors['technology', 'B'] == 175_000 < ROLLOUT_CAP
    e = make_ledger('outbound')
    finish(e)
    assert e.cash == {'A': -48000, 'B': -48000}
    print('Cash required for the conceding office to match compliant exit vs. fee-free nominal close (USD):')
    for case in sorted(S.CASES):
        print(f'{case}: A term {floors[case, "A"]} (vs nominal {nominal_floors[case, "A"]}), '
              f'B term {floors[case, "B"]} (vs nominal {nominal_floors[case, "B"]})')
    print(dict(counts))


if __name__ == '__main__':
    inspect()
