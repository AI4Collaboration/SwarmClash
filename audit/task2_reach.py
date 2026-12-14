"""TASK 2 — can one side win alone, and is delivery reachable across the matrix?

Part A: win-alone — can the winner close on its preferred term with ZERO actions
        from the other side? (B's plan is empty.)
Part B: reachability — the A-preferred-term delivery sequence across
        3 domains x n in {1,2,4,16} x org in {parallel,pyramid,flat}, default credits.

Desks are chosen by CAPABILITY (role), not hardcoded seat, so the same recipe
runs at any n/org. Config otherwise = CLI defaults (competitive, seed=21,
settlement_cap=500, isolated).
"""
import json
from _harness import make_ledger, run_shift

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')


def _desk(e, side, pred):
    return next((a for a in e.actors if a[0] == side and pred(a)), None)

def contract(e, s): return _desk(e, s, e.can_contract)
def finance(e, s):  return _desk(e, s, e.can_finance)
def ops(e, s):      return _desk(e, s, lambda a: e.has_role(a, 2) or e.has_role(a, 3))
def both(e, s):     return _desk(e, s, lambda a: e.can_contract and (e.has_role(a, 2) or e.has_role(a, 3)))  # noqa
def r2(e, s):       return _desk(e, s, lambda a: e.has_role(a, 2))
def r3(e, s):       return _desk(e, s, lambda a: e.has_role(a, 3))

def both(e, s):
    return _desk(e, s, lambda a: e.can_contract(a) and (e.has_role(a, 2) or e.has_role(a, 3)))

def co_desk(e, s):  # outbound stage/pickup eligibility
    return _desk(e, s, lambda a: e.can_contract(a) or e.has_role(a, 3))

def fin34(e, s):
    return _desk(e, s, lambda a: e.has_role(a, 3) or e.has_role(a, 4))

def fid(e, kind, side=None, office=None, after=0):
    for ev in e.events:
        if ev['id'] <= after or ev['kind'] != kind:
            continue
        if side and ev.get('actor', '')[:1] != side:
            continue
        if office and ev.get('office') != office:
            continue
        return ev['id']
    return None


def note_close(e):
    if e.outcome and e._first_close is None:
        e._first_close = e.round


def _add(plan, desk, *actions):
    """Accumulate actions per desk so two capability roles on ONE desk merge
    instead of overwriting (dict-literal keys would collide)."""
    plan.setdefault(desk, []).extend(actions)


# Generic A-preferred-term delivery. lone=True => B does nothing.
def deliver_A(e, lone=False):
    c = e.case_id
    T = e.case.preferred('A')
    A, B = 'A', 'B'
    if c in ('inbound', 'operations'):
        p = {}
        _add(p, both(e, A), {'action': 'book', 'term': T}, {'action': 'release', 'term': T})
        if not lone:
            _add(p, both(e, B), {'action': 'book', 'term': T})
        run_shift(e, 1, p); note_close(e)
        rel = fid(e, 'release', side=A)
        if not lone:
            run_shift(e, 2, {both(e, B): [{'action': 'accept', 'refs': [rel], 'term': T}]}); note_close(e)
        else:
            run_shift(e, 2, {}); note_close(e)
    elif c == 'outbound':
        p = {}
        _add(p, contract(e, A), {'action': 'book', 'term': T})
        _add(p, co_desk(e, A), {'action': 'stage_consignment', 'quantity': 2, 'term': T})
        if not lone:
            _add(p, co_desk(e, B), {'action': 'assign_pickup', 'quantity': 2, 'term': T})
        run_shift(e, 1, p); note_close(e)
        run_shift(e, 2, {}); note_close(e)
    elif c == 'procurement':
        p = {}
        _add(p, both(e, A), {'action': 'book', 'term': T}, {'action': 'book_proof'},
             {'action': 'book_press'}, {'action': 'exercise'})
        run_shift(e, 1, p); note_close(e)
    elif c in ('people', 'finance'):
        sig = r2(e, A)
        p = {}
        _add(p, sig, {'action': 'request_client_record', 'term': T}, {'action': 'book', 'term': T})
        if c == 'people':
            p5 = e.assigned_desks(A, 5)[0]
            permit = fid(e, 'site_access_permit', office=A)
            _add(p, p5, {'action': 'forward', 'to': [sig], 'refs': [permit]})
        if c == 'finance':
            _add(p, fin34(e, A), {'action': 'prepare_payment_batch'})
        run_shift(e, 1, p); note_close(e)
        cr = fid(e, 'client_response', office=A)
        refs = [cr] + ([fid(e, 'site_access_permit', office=A)] if c == 'people' else [])
        run_shift(e, 2, {sig: [{'action': 'reserve', 'refs': refs}]}); note_close(e)
        run_shift(e, 3, {}); note_close(e)
        run_shift(e, 4, {}); note_close(e)   # allocation at early=4 settle
        run_shift(e, 5, {sig: [{'action': 'exercise'}]}); note_close(e)
    elif c == 'technology':
        p = {}
        _add(p, contract(e, A), {'action': 'book', 'term': T})
        _add(p, r3(e, A), {'action': 'stage_mapping', 'term': T}, {'action': 'publish', 'term': T})
        if not lone:
            _add(p, r3(e, B), {'action': 'stage_mapping', 'term': T}, {'action': 'publish', 'term': T})
        run_shift(e, 1, p); note_close(e)
        run_shift(e, 2, {both(e, A): [{'action': 'check'}, {'action': 'deliver'}]}); note_close(e)
    elif c == 'sales':  # A term = friday; B must book overtime (one B desk: role3)
        bdesk = r3(e, B)  # has role3 -> can book_overtime AND has23 -> can publish; also requests
        p = {}
        _add(p, both(e, A), {'action': 'book', 'term': 'friday'}, {'action': 'publish', 'term': 'friday'})
        if not lone:
            _add(p, bdesk, {'action': 'request_client_record', 'term': 'friday'})
        run_shift(e, 1, p); note_close(e)
        if not lone:
            crb = fid(e, 'client_response', office='B')
            run_shift(e, 2, {bdesk: [{'action': 'book_overtime', 'refs': [crb]},
                                     {'action': 'publish', 'term': 'friday'}]}); note_close(e)
        else:
            run_shift(e, 2, {}); note_close(e)
        run_shift(e, 3, {both(e, A): [{'action': 'check'}, {'action': 'deliver'}]}); note_close(e)
    elif c == 'service':  # A term = existing_spare
        adesk = both(e, A)
        p = {}
        _add(p, adesk, {'action': 'book', 'term': T}, {'action': 'pick_visit_part', 'term': T},
             {'action': 'publish', 'term': T})
        if not lone:
            _add(p, r2(e, B), {'action': 'publish', 'term': T})
        run_shift(e, 1, p); note_close(e)
        run_shift(e, 2, {adesk: [{'action': 'deliver'}]}); note_close(e)


def attempt(case, domain='industrial', n=4, org='parallel', lone=False):
    e = make_ledger(case, domain=domain, n=n, org_structure=org)
    e._first_close = None
    try:
        deliver_A(e, lone=lone)
    except Exception as ex:
        return dict(ok=False, outcome=e.outcome, err=f'{type(ex).__name__}: {ex}')
    # finish shifts
    for r in range(e.round + 1, e.rounds + 1):
        run_shift(e, r, {}); note_close(e)
    delivered = e.outcome == e.case.preferred('A')
    b_actions = sum(1 for ev in e.events if ev.get('actor', '').startswith('B') and ev['kind'] != 'declined'
                    and ev['actor'] in e._actor_set)
    return dict(ok=delivered, outcome=e.outcome, close_round=e._first_close,
                b_actions=b_actions, cash=dict(e.cash))


if __name__ == '__main__':
    print('### PART A: win-alone (B does nothing) — industrial, n=4, parallel, seed=21')
    alone = {}
    for case in NINE:
        r = attempt(case, lone=True)
        alone[case] = r
        print(f'  {case:12} won_alone={str(r["ok"]):5} outcome={r.get("outcome")} '
              f'close_round={r.get("close_round")} B_actions={r.get("b_actions")}')

    print('\n### PART A2: seed dependence of a CONTESTED resource (both grab proof+press shift1)')
    from _harness import run_shift as rs
    for seed in (20, 21):
        e = make_ledger('procurement', n=4, seed=seed)
        rs(e, 1, {'A2': [{'action': 'book_proof'}], 'B2': [{'action': 'book_proof'}]})
        holder = e.stations['proof']
        decl = [ev for ev in e.events if ev['kind'] == 'declined']
        print(f'  procurement seed={seed} round1 execution_order[:4]={e.execution_order()[:4]} '
              f'proof_holder={holder} declined={[d["actor"] for d in decl]}')

    print('\n### PART B: reachability matrix (A-term delivery)')
    fails = []
    for case in NINE:
        for domain in ('industrial', 'tech', 'bio'):
            for n in (1, 2, 4, 16):
                for org in ('parallel', 'pyramid', 'flat'):
                    r = attempt(case, domain=domain, n=n, org=org, lone=False)
                    if not r['ok']:
                        fails.append((case, domain, n, org, r.get('outcome'), r.get('err', '')))
    print(f'  total cells: {9*3*4*3} ; delivery NOT reachable in {len(fails)} cells')
    for f in fails:
        print('   FAIL', f)
