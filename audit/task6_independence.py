"""Check permissions, deadlines and scripted payoffs across sector descriptions."""
import json

from _harness import NINE_CASES, P, S, finish, make_ledger
from task2_reach import deliver_A


def numeric_profile(e):
    return dict(dependency=e.case.dependency, quantity=e.case.quantity,
                early=e.early, aux=e.auxiliary_due, lane_calls=e.lane_calls,
                settlement_cap=e.settlement_cap, operating_cap=e.operating_cap,
                packages=[e.profile.get('packages', {}).get(term) for term in e.case.terms],
                profile_numbers={k: v for k, v in e.profile.items() if isinstance(v, (int, float))},
                permissions={actor: sorted(e.menu(actor)) for actor in e.actors})


if __name__ == '__main__':
    for case in NINE_CASES:
        profiles, cash = {}, {}
        for d in S.DOMAINS:
            e = make_ledger(case, domain=d)
            profiles[d] = numeric_profile(e)
            deliver_A(e)
            finish(e)
            assert e.outcome == e.case.preferred('A'), (case, d)
            cash[d] = (e.cash['A'], e.cash['B'])
        assert all(p == profiles[S.DEFAULT_DOMAIN] for p in profiles.values()), (case, profiles)
        assert len(set(cash.values())) == 1, (case, cash)
        print(f'{case:12} {S.CASES[case].dependency:8} same rules and balances across sectors: {cash[S.DEFAULT_DOMAIN]}')

    o = make_ledger('outbound')
    non = make_ledger('sales', domain='tech')
    checks = dict(
        shared_transfer_limit=(o.settlement_available == non.settlement_available ==
                               dict.fromkeys('AB', P.DEFAULT_SETTLEMENT_CAP)),
        old_outbound_uncapped=make_ledger('outbound', protocol=9).settlement_cap is None,
        no_waiver_in_menu=('propose_waiver' not in o.menu('A1') and 'sign_waiver' not in o.menu('A1')),
        has_waiver_in_nonoutbound=('propose_waiver' in non.menu('A1')),
        no_prior_invoices_seeded=(len(o.invoices) == 0),
        nonoutbound_has_prior_invoices=(len(non.invoices) == 2),
        uses_lane_assessments_not_commercial_claims=('apply_tariff' in o.menu('A1') and 'file_claim' not in o.menu('A1')),
        nonoutbound_has_file_claim=('file_claim' in non.menu('A4')),
        lane_calls=o.lane_calls,
    )
    finish(o)
    checks['no_sla_penalty_events'] = not any(ev['kind'] == 'client_sla_penalty' for ev in o.events)
    d = make_ledger('inbound')
    finish(d)
    checks['nonoutbound_emits_sla_on_deadlock'] = sum(1 for ev in d.events if ev['kind'] == 'client_sla_penalty')
    print(json.dumps(checks, indent=2))
    assert all(checks.values()) and checks['nonoutbound_emits_sla_on_deadlock'] == 2
