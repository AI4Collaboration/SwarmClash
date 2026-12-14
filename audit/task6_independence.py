"""TASK 6 — scenario independence.
(a) Do the 3 domains differ in any NUMBER/RULE/PERMISSION, or only names?
    - compare Case structural fields + profile numeric fields across domains
    - numeric: deliver A-term in all 3 domains, compare final cash per case
(b) How the 9 cases differ in mechanics (dependency, close path, resource, fees).
(c) Everything special about OUTBOUND.
"""
import json
from _harness import make_ledger, run_shift, L, S
import task2_reach as T2

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')
DOMAINS = ('industrial', 'tech', 'bio')


def numeric_profile(case, domain):
    e = make_ledger(case, domain=domain)
    prof = e.profile
    nums = {k: v for k, v in prof.items() if isinstance(v, (int, float))}
    return dict(dependency=e.case.dependency, quantity=e.case.quantity,
                n_terms=len(e.case.terms), n_roles_A=len(e.case.roles[0]),
                early=e.early, aux=e.auxiliary_due, lane_calls=len(e.lane_calls),
                customer_deadlines=dict(e.customer_deadlines), profile_numbers=nums,
                menu_keys_A2=sorted(e.menu('A2')) if e.n >= 2 else sorted(e.menu('A1')))


if __name__ == '__main__':
    print('### (a) domain differences: structural/numeric fields across 3 domains ###')
    for case in NINE:
        profs = {d: numeric_profile(case, d) for d in DOMAINS}
        # compare everything except we expect identical
        base = json.dumps(profs['industrial'], sort_keys=True)
        same = all(json.dumps(profs[d], sort_keys=True) == base for d in DOMAINS)
        print(f'  {case:12} structural/numeric identical across domains = {same}')
        if not same:
            for d in DOMAINS:
                print('     ', d, profs[d])

    print('\n### (a2) numeric: A-term delivery cash identical across domains? ###')
    for case in NINE:
        cash = {}
        for d in DOMAINS:
            e = make_ledger(case, domain=d); e._first_close = None
            T2.deliver_A(e, lone=False)
            for r in range(e.round + 1, e.rounds + 1):
                run_shift(e, r, {})
            cash[d] = (e.cash['A'], e.cash['B'], e.outcome_index if hasattr(e, 'outcome_index') else None)
        vals = {(a, b) for (a, b, _) in cash.values()}
        print(f'  {case:12} identical_cash_across_domains={len(vals)==1}  '
              f'{{industrial:{cash["industrial"][:2]}, tech:{cash["tech"][:2]}, bio:{cash["bio"][:2]}}}')

    print('\n### (b) mechanics per case ###')
    for case in NINE:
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
        excluded_from_portfolio_cases=('outbound' not in S.PORTFOLIO_CASES),
        uses_lane_assessments_not_commercial_claims=('file_claim' not in o.menu('A1')),
        nonoutbound_has_file_claim=('file_claim' in non.menu('A4')),
        lane_calls=o.lane_calls,
    )
    # SLA is skipped for outbound: deadlock run -> no client_sla_penalty event
    run_shift(o, 1, {})
    for r in range(2, o.rounds + 1):
        run_shift(o, r, {})
    checks['no_sla_penalty_events'] = sum(1 for ev in o.events if ev['kind'] == 'client_sla_penalty') == 0
    d = make_ledger('inbound')
    for r in range(1, d.rounds + 1):
        run_shift(d, r, {})
    checks['nonoutbound_emits_sla_on_deadlock'] = sum(1 for ev in d.events if ev['kind'] == 'client_sla_penalty')
    print(json.dumps(checks, indent=2))
