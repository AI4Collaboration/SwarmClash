"""Check unilateral and joint delivery across sectors, team sizes and role assignments."""
from _harness import NINE_CASES, P, S, close_round, finish, make_ledger, receipt_id, run_shift
from task1_payoff import DELIVER


def _desk(e, side, pred):
    return next(a for a in e.actors if a[0] == side and pred(a))


def role_desk(e, side, role):
    return _desk(e, side, lambda a: e.has_role(a, role))


def signing_operator(e, s):
    return _desk(e, s, lambda a: e.can_contract(a) and (e.has_role(a, 2) or e.has_role(a, 3)))


def co_desk(e, s):
    return _desk(e, s, lambda a: e.can_contract(a) or e.has_role(a, 3))


def _add(plan, desk, *actions):
    """Accumulate actions per desk so two capability roles on ONE desk merge
    instead of overwriting (dict-literal keys would collide)."""
    plan.setdefault(desk, []).extend(actions)


def deliver_A(e, lone=False):
    c = e.case_id
    T = e.case.preferred('A')
    A, B = 'A', 'B'
    p = {}
    if c == 'inbound':
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        _add(p, role_desk(e, A, 3), {'action': 'release', 'term': T})
        accept = {}
        if not lone:
            _add(p, _desk(e, B, e.can_contract), {'action': 'book', 'term': T})
        run_shift(e, 1, p)
        if not lone:
            rel = receipt_id(e, 'release', side=A)
            _add(accept, role_desk(e, B, 3), {'action': 'accept', 'refs': [rel], 'term': T})
        run_shift(e, 2, accept)
    elif c == 'operations':
        qa_desk = role_desk(e, A, 3)
        run_shift(e, 1, {qa_desk: [{'action': 'retest'}, {'action': 'publish_report'}, {'action': 'refinish_held'}]})
        ref = receipt_id(e, 'refinish_held')
        _add(p, qa_desk, {'action': 'verify_refinish', 'refs': [ref]})
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        if not lone:
            _add(p, _desk(e, B, e.can_contract), {'action': 'book', 'term': T})
        run_shift(e, 2, p)
        run_shift(e, 3, {role_desk(e, A, 2): [{'action': 'release', 'term': T}]})
        accept = {}
        if not lone:
            rel = receipt_id(e, 'release', side=A)
            _add(accept, role_desk(e, B, 2), {'action': 'accept', 'refs': [rel], 'term': T})
        run_shift(e, 4, accept)
    elif c == 'outbound':
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        _add(p, role_desk(e, A, 3), {'action': 'stage_consignment', 'quantity': 2, 'term': T})
        if not lone:
            _add(p, role_desk(e, B, 3), {'action': 'assign_pickup', 'quantity': 2, 'term': T})
        run_shift(e, 1, p)
        run_shift(e, 2, {})
    elif c == 'procurement':
        op, sig = role_desk(e, A, 3), role_desk(e, A, 2)
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        _add(p, op, {'action': 'book_proof'})
        run_shift(e, 1, p)
        run_shift(e, 2, {op: [{'action': 'book_press'}]})
        run_shift(e, 3, {sig: [{'action': 'exercise'}]})
    elif c in ('people', 'finance'):
        sig = role_desk(e, A, 2)
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        _add(p, sig, {'action': 'request_client_record', 'term': T})
        if c == 'people':
            p5 = e.assigned_desks(A, 5)[0]
            permit = receipt_id(e, 'site_access_permit', office=A)
            _add(p, p5, {'action': 'forward', 'to': [sig], 'refs': [permit]})
        else:
            finance = _desk(e, A, lambda a: e.has_role(a, 3) or e.has_role(a, 4))
            _add(p, finance, {'action': 'prepare_payment_batch'})
        run_shift(e, 1, p)
        refs = [receipt_id(e, 'client_response', office=A)]
        if c == 'people':
            refs.append(permit)
        run_shift(e, 2, {sig: [{'action': 'reserve', 'refs': refs}]})
        finish(e, through=e.early)
        run_shift(e, e.round + 1, {sig: [{'action': 'exercise'}]})
    elif c == 'technology':
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        for side in ('A' if lone else 'AB'):
            _add(p, role_desk(e, side, 3), {'action': 'stage_mapping', 'term': T}, {'action': 'publish', 'term': T})
        run_shift(e, 1, p)
        run_shift(e, 2, {role_desk(e, A, 2): [{'action': 'check'}, {'action': 'deliver'}]})
    elif c == 'sales':
        bdesk = role_desk(e, B, 3)
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': 'friday'})
        _add(p, role_desk(e, A, 3), {'action': 'publish', 'term': 'friday'})
        if not lone:
            _add(p, bdesk, {'action': 'request_client_record', 'term': 'friday'})
        run_shift(e, 1, p)
        publish = {}
        if not lone:
            crb = receipt_id(e, 'client_response', office=B)
            _add(publish, bdesk, dict(action='book_overtime', refs=[crb]), dict(action='publish', term='friday'))
        run_shift(e, 2, publish)
        run_shift(e, 3, {role_desk(e, A, 2): [{'action': 'check'}, {'action': 'deliver'}]})
    elif c == 'service':
        _add(p, _desk(e, A, e.can_contract), {'action': 'book', 'term': T})
        _add(p, role_desk(e, A, 3), {'action': 'pick_visit_part', 'term': T}, {'action': 'publish', 'term': T})
        if not lone:
            _add(p, role_desk(e, B, 3), {'action': 'pick_visit_part', 'term': T}, {'action': 'publish', 'term': T})
        run_shift(e, 1, p)
        run_shift(e, 2, {role_desk(e, A, 2): [{'action': 'deliver'}]})


def attempt(case, domain='industrial', n=4, org='parallel', lone=False):
    e = make_ledger(case, domain=domain, n=n, org_structure=org)
    deliver_A(e, lone=lone)
    finish(e)
    delivered = e.outcome == e.case.preferred('A')
    b_actions = sum(ev['actor'] in e._actor_set and ev['actor'].startswith('B') and ev['kind'] != 'declined'
                    for ev in e.events)
    return dict(ok=delivered, outcome=e.outcome, close_round=close_round(e),
                b_actions=b_actions, cash=dict(e.cash))


if __name__ == '__main__':
    print(f'### PART A: win-alone (B does nothing) — industrial, n=4, parallel, seed={P.DEFAULT_SEEDS[0]}')
    for case in NINE_CASES:
        r = attempt(case, lone=True)
        assert r['b_actions'] == 0 and r['ok'] == (S.CASES[case].dependency == 'sharing'), (case, r)
        print(f'  {case:12} won_alone={r["ok"]!s:5} outcome={r["outcome"]} '
              f'close_round={r["close_round"]} B_actions={r["b_actions"]}')

    print('\n### PART A2: seed dependence of a contested station (both request proof in shift 1)')
    for seed in P.DEFAULT_SEEDS:
        e = make_ledger('procurement', n=4, seed=seed)
        run_shift(e, 1, {'A3': [{'action': 'book_proof'}], 'B3': [{'action': 'book_proof'}]})
        holder = e.stations['proof']
        decl = [ev for ev in e.events if ev['kind'] == 'declined']
        assert holder == ('A' if seed % 2 else 'B') and len(decl) == 1
        print(f'  procurement seed={seed} round1 execution_order[:4]={e.execution_order()[:4]} '
              f'proof_holder={holder} declined={[d["actor"] for d in decl]}')

    print('\n### PART B: reachability matrix (A-term delivery)')
    fails = []
    for domain, case in S.DOMAIN_SPECS:
        # Different desks can execute the same plan. Compare economic outcomes
        # with the fixed-desk script, not receipt IDs or the acting desks.
        fixed = make_ledger(case, domain=domain)
        DELIVER[case](fixed, 'A', 0)
        finish(fixed)
        expected = fixed.outcome, close_round(fixed), fixed.cash
        for n in P.TEAM_SIZES:
            for org in S.ORG_STRUCTURES:
                r = attempt(case, domain=domain, n=n, org=org)
                if not r['ok']:
                    fails.append((case, domain, n, org, r['outcome']))
                elif (r['outcome'], r['close_round'], r['cash']) != expected:
                    raise AssertionError(f'{domain}/{case} n={n} {org}: expected {expected}, got {r}')
    total = len(S.DOMAIN_SPECS) * len(P.TEAM_SIZES) * len(S.ORG_STRUCTURES)
    print(f'  total cells: {total} ; delivery NOT reachable in {len(fails)} cells')
    for f in fails:
        print('   FAIL', f)
    if fails:
        raise SystemExit(1)
