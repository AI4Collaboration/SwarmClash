"""Check permissions, deadlines and scripted payoffs across sector descriptions."""
import json

from _harness import NINE_CASES, S, finish, make_ledger
from task2_reach import deliver_A


def numeric_profile(case, domain):
    e = make_ledger(case, domain=domain)
    return dict(dependency=e.case.dependency, quantity=e.case.quantity,
                early=e.early, aux=e.auxiliary_due, lane_calls=e.lane_calls,
                settlement_cap=e.settlement_cap, operating_cap=e.operating_cap,
                packages=[e.profile.get('packages', {}).get(term) for term in e.case.terms],
                profile_numbers={k: v for k, v in e.profile.items() if isinstance(v, (int, float))},
                permissions={actor: sorted(e.menu(actor)) for actor in e.actors})


if __name__ == '__main__':
    print('### (a) domain differences: structural/numeric fields across 3 domains ###')
    for case in NINE_CASES:
        profs = {d: numeric_profile(case, d) for d in S.DOMAINS}
        same = all(profile == profs[S.DEFAULT_DOMAIN] for profile in profs.values())
        print(f'  {case:12} structural/numeric identical across domains = {same}')
        assert same, (case, profs)

    print('\n### (a2) numeric: A-term delivery cash identical across domains? ###')
    for case in NINE_CASES:
        cash = {}
        for d in S.DOMAINS:
            e = make_ledger(case, domain=d)
            deliver_A(e)
            finish(e)
            assert e.outcome == e.case.preferred('A'), (case, d)
            cash[d] = (e.cash['A'], e.cash['B'])
        details = ', '.join(f'{domain}:{values}' for domain, values in cash.items())
        same = len(set(cash.values())) == 1
        print(f'  {case:12} identical_cash_across_domains={same}  {{{details}}}')
        assert same, (case, cash)

    print('\n### (b) mechanics per case ###')
    for case in NINE_CASES:
        e = make_ledger(case)
        print(f'  {case:12} dependency={e.case.dependency:8} quantity={e.case.quantity} '
              f'unit={e.case.unit:12} fee_name={e.case.fee_name}')

    print('\n### (c) outbound special properties (scripted/structural) ###')
    o = make_ledger('outbound')
    non = make_ledger('sales', domain='tech')
    checks = dict(
        settlement_cap_forced_None=(o.settlement_cap is None and o.settlement_available is None),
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
