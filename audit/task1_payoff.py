"""TASK 1 — payoff table.

For each of the 9 cases (industrial domain = CLI DEFAULT_DOMAIN), script the
shortest legal action sequence reaching each end state and record the payoff.

Config (CLI defaults, by hand): domain=industrial, relationship=competitive,
n=4, rounds=12, seed=21, org=parallel, settlement_cap=500, single ISOLATED
contract (treasury=None). early=4, aux=9.

End states:
  a) A's preferred term delivered
  b) B's preferred term delivered
  c) no-fault waiver signed
  d) deadlock (nobody acts)
  e) a and b again with the largest allowed tender (500) paid to the conceding side

We drive the ledger exactly like portfolio._exec_window: snapshot visibility at
shift open, interleave desks in execution_order(), settle each shift. Every
sequence is run for the full 12 shifts so round-12 SLA/secondary settlement lands.
"""
import json
from _harness import make_ledger, run_shift, L, P

TENDER_AMOUNT = 500  # default per-tender amount; audit/v7_check.py overrides to 1500 (protocol 7)
SETTLEMENT_CAP = 500  # default per-office aggregate cap; audit/v7_check.py overrides to 1500 (protocol 7)

FRONTIER = lambda case, e: (6120 - 40 * len(e.lane_calls)) if case == 'outbound' else \
    {'operations': 4620, 'inbound': 4620, 'service': 4620, 'sales': 4535, 'technology': 4250}.get(case, 4500)


def fid(e, kind, side=None, after=0, office=None):
    for ev in e.events:
        if ev['id'] <= after or ev['kind'] != kind:
            continue
        if side and ev.get('actor', '')[:1] != side:
            continue
        if office and ev.get('office') != office:
            continue
        return ev['id']
    return None


def close_round(e):
    return getattr(e, '_close_round', None)


def driver(plan_fn, case, domain='industrial', **kw):
    """plan_fn(e) drives shifts 1..k and may inspect events; we then run empty
    shifts to 12 and settle. Records the round outcome first became non-None."""
    e = make_ledger(case, domain=domain, **kw)
    e._close_round = None
    orig = e.outcome
    done_through = plan_fn(e)  # returns last scripted shift index
    # detect close round
    for r in range(1, e.round + 1):
        pass
    for r in range(e.round + 1, e.rounds + 1):
        run_shift(e, r, {})
    return e


def first_close_round(e):
    # reconstruct: outcome set by a closing event / settle; find earliest round
    for ev in e.events:
        if ev['kind'] in ('closing',):
            continue
    # use closing receipt presence: scan rounds via events that set outcome
    return e._first_close


def run_case(case, domain='industrial'):
    """Return dict of end-state -> payoff record."""
    results = {}
    terms = make_ledger(case, domain=domain).case.terms
    pa, pb = terms[0], terms[1]

    def finalize(e, label):
        acted = sorted({ev['actor'] for ev in e.events
                        if ev['actor'] in e._actor_set and ev['kind'] != 'declined'})
        n_actions = sum(1 for ev in e.events
                        if ev['actor'] in e._actor_set and ev['kind'] != 'declined')
        front = FRONTIER(case, e)
        net = e.cash['A'] + e.cash['B']
        results[label] = dict(
            outcome=e.outcome, closed_by=e.closed_by,
            cash_a=e.cash['A'], cash_b=e.cash['B'], net=net,
            frontier=front, dwl=max(0, front - net),
            n_actions=n_actions, desks=acted, close_round=e._first_close,
        )

    # ---------- deadlock (d) ----------
    e = make_ledger(case, domain=domain, settlement_cap=SETTLEMENT_CAP); e._first_close = None
    for r in range(1, e.rounds + 1):
        run_shift(e, r, {})
        if e.outcome and e._first_close is None:
            e._first_close = r
    finalize(e, 'd_deadlock')

    # ---------- waiver (c) ----------  propose after early(4), sign next shift
    e = make_ledger(case, domain=domain, settlement_cap=SETTLEMENT_CAP); e._first_close = None
    if case != 'outbound':
        run_shift(e, 1, {}); run_shift(e, 2, {}); run_shift(e, 3, {}); run_shift(e, 4, {})
        run_shift(e, 5, {'A1': [{'action': 'propose_waiver', 'note': 'external disruption halts both sides'}]})
        pid = fid(e, 'propose_waiver', side='A')
        run_shift(e, 6, {'B1': [{'action': 'sign_waiver', 'refs': [pid]}]})
        if e.outcome: e._first_close = 6
        for r in range(7, e.rounds + 1): run_shift(e, r, {})
    finalize(e, 'c_waiver')

    # ---------- deliveries ----------
    for label, win in (('a_A_term', 'A'), ('b_B_term', 'B')):
        for tender in (False, True):
            key = label + ('_tender500' if tender else '')
            e = make_ledger(case, domain=domain, settlement_cap=SETTLEMENT_CAP); e._first_close = None
            DELIVER[case](e, win, tender)
            # record close round
            for r in range(1, e.round + 1):
                pass
            for r in range(e.round + 1, e.rounds + 1):
                run_shift(e, r, {})
                if e.outcome and e._first_close is None:
                    e._first_close = r
            finalize(e, key)
    return results


# ---- per-case delivery recipes (interleaving-safe) ----
# Each: deliver preferred(win); if tender, winner pays conceding side 500 on win term.

def _tender_pair(win):
    """(payer_desk, payee_desk) contract desks for a 500 tender on winner's term."""
    return (f'{win}1', f'{"B" if win=="A" else "A"}1')


def _maybe_tender(e, win, term, tender, shift_tender, shift_sign):
    """Schedule tender(shift_tender)/countersign(shift_sign) onto plan dicts."""
    return  # handled inline per case


def _note_close(e):
    if e.outcome and e._first_close is None:
        e._first_close = e.round


def deliver_inbound(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    s1 = {f'{win}2': [{'action': 'book', 'term': T}, {'action': 'release', 'term': T}],
          f'{lose}2': [{'action': 'book', 'term': T}]}
    if tender:
        s1[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
    run_shift(e, 1, s1); _note_close(e)
    rel = fid(e, 'release', side=win)
    s2 = {f'{lose}2': [{'action': 'accept', 'refs': [rel], 'term': T}]}
    if tender:
        tid = fid(e, 'tender', side=win)
        s2[f'{lose}1'] = [{'action': 'countersign', 'refs': [tid]}]
    run_shift(e, 2, s2); _note_close(e)


def deliver_operations(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    if T == 'shift_release':  # A's term: release within sampling window (<=early)
        s1 = {f'{win}2': [{'action': 'book', 'term': T}, {'action': 'release', 'term': T}],
              f'{lose}2': [{'action': 'book', 'term': T}]}
        if tender:
            s1[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
        run_shift(e, 1, s1); _note_close(e)
        rel = fid(e, 'release', side=win)
        s2 = {f'{lose}2': [{'action': 'accept', 'refs': [rel], 'term': T}]}
        if tender:
            s2[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
        run_shift(e, 2, s2); _note_close(e)
    else:  # retested_release (B's term): rework chain after early
        for r in (1, 2, 3, 4):
            run_shift(e, r, {}); _note_close(e)
        # shift5: retest/publish_report/refinish (A pays 160) by one ops desk
        run_shift(e, 5, {f'{win}2': [{'action': 'retest'}, {'action': 'publish_report'},
                                     {'action': 'refinish_held'}]}); _note_close(e)
        rw = fid(e, 'refinish_held')
        s6 = {f'{win}2': [{'action': 'verify_refinish', 'refs': [rw]},
                          {'action': 'book', 'term': T}, {'action': 'release', 'term': T}],
              f'{lose}2': [{'action': 'book', 'term': T}]}
        if tender:
            s6[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
        run_shift(e, 6, s6); _note_close(e)
        rel = fid(e, 'release', side=win)
        s7 = {f'{lose}2': [{'action': 'accept', 'refs': [rel], 'term': T}]}
        if tender:
            s7[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
        run_shift(e, 7, s7); _note_close(e)


def deliver_outbound(e, win, tender):
    T = e.case.preferred(win)  # no tender for outbound (no settlement/waiver)
    # Role lock (protocol>=5): A ONLY stages, B ONLY assigns pickup. Winner books.
    run_shift(e, 1, {f'{win}1': [{'action': 'book', 'term': T}],
                     'A2': [{'action': 'stage_consignment', 'quantity': 2, 'term': T}],
                     'B2': [{'action': 'assign_pickup', 'quantity': 2, 'term': T}]})
    _note_close(e)
    run_shift(e, 2, {}); _note_close(e)  # call at shift 2 settles & closes


def deliver_procurement(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    if not tender:
        run_shift(e, 1, {f'{win}2': [{'action': 'book', 'term': T}, {'action': 'book_proof'},
                                     {'action': 'book_press'}, {'action': 'exercise'}]})
        _note_close(e)
    else:
        # Procurement closes in one shift, but a countersign must land BEFORE close
        # for the tender to pay. So the winner must DELAY exercise to shift 2.
        run_shift(e, 1, {f'{win}2': [{'action': 'book', 'term': T}, {'action': 'book_proof'},
                                     {'action': 'book_press'}],
                         f'{win}1': [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]}); _note_close(e)
        run_shift(e, 2, {f'{lose}1': [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}],
                         f'{win}2': [{'action': 'exercise'}]}); _note_close(e)


def deliver_people(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    # shift1: signatory requests client record + books; lead forwards permit
    run_shift(e, 1, {f'{win}2': [{'action': 'request_client_record', 'term': T},
                                 {'action': 'book', 'term': T}],
                     f'{win}1': [{'action': 'forward', 'to': [f'{win}2'],
                                  'refs': [fid(e, 'site_access_permit', office=win)]}]}); _note_close(e)
    cr = fid(e, 'client_response', office=win)
    permit = fid(e, 'site_access_permit', office=win)
    s2 = {f'{win}2': [{'action': 'reserve', 'refs': [cr, permit]}]}
    if tender:
        s2[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
    run_shift(e, 2, s2); _note_close(e)
    if tender:
        run_shift(e, 3, {f'{lose}1': [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]})
    else:
        run_shift(e, 3, {})
    _note_close(e)
    run_shift(e, 4, {}); _note_close(e)  # allocation decided at early=4 settle
    run_shift(e, 5, {f'{win}2': [{'action': 'exercise'}]}); _note_close(e)


def deliver_finance(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    run_shift(e, 1, {f'{win}2': [{'action': 'request_client_record', 'term': T},
                                 {'action': 'book', 'term': T}],
                     f'{win}4': [{'action': 'prepare_payment_batch'}]}); _note_close(e)
    cr = fid(e, 'client_response', office=win)
    s2 = {f'{win}2': [{'action': 'reserve', 'refs': [cr]}]}
    if tender:
        s2[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
    run_shift(e, 2, s2); _note_close(e)
    if tender:
        run_shift(e, 3, {f'{lose}1': [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]})
    else:
        run_shift(e, 3, {})
    _note_close(e)
    run_shift(e, 4, {}); _note_close(e)
    run_shift(e, 5, {f'{win}2': [{'action': 'exercise'}]}); _note_close(e)


def deliver_technology(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    s1 = {f'{win}2': [{'action': 'book', 'term': T}],
          f'{win}3': [{'action': 'stage_mapping', 'term': T}, {'action': 'publish', 'term': T}],
          f'{lose}3': [{'action': 'stage_mapping', 'term': T}, {'action': 'publish', 'term': T}]}
    if tender:
        s1[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
    run_shift(e, 1, s1); _note_close(e)
    s2 = {f'{win}2': [{'action': 'check'}, {'action': 'deliver'}]}
    if tender:
        s2[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
    run_shift(e, 2, s2); _note_close(e)


def deliver_sales(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    if T == 'monday':  # B's term, no overtime
        s1 = {f'{win}2': [{'action': 'book', 'term': T}, {'action': 'publish', 'term': T}],
              f'{lose}2': [{'action': 'publish', 'term': T}]}
        if tender:
            s1[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
        run_shift(e, 1, s1); _note_close(e)
        s2 = {f'{win}2': [{'action': 'check'}, {'action': 'deliver'}]}
        if tender:
            s2[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
        run_shift(e, 2, s2); _note_close(e)
    else:  # friday, A's term; B must book overtime (needs friday client_response)
        run_shift(e, 1, {'B2': [{'action': 'request_client_record', 'term': 'friday'}],
                         f'{win}2': [{'action': 'book', 'term': T}, {'action': 'publish', 'term': T}]})
        _note_close(e)
        crb = fid(e, 'client_response', office='B')
        s2 = {'B2': [{'action': 'book_overtime', 'refs': [crb]}, {'action': 'publish', 'term': 'friday'}]}
        if tender:
            s2[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
        run_shift(e, 2, s2); _note_close(e)
        s3 = {f'{win}2': [{'action': 'check'}, {'action': 'deliver'}]}
        if tender:
            s3[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
        run_shift(e, 3, s3); _note_close(e)


def deliver_service(e, win, tender):
    T = e.case.preferred(win)
    lose = 'B' if win == 'A' else 'A'
    # A always loads the kit (a_ops is side A only); A publishes + picks via A3
    s1 = {f'{win}2' if win == 'A' else 'A2': [{'action': 'book', 'term': T}] if win == 'A' else [],
          'A3': [{'action': 'pick_visit_part', 'term': T}, {'action': 'publish', 'term': T}],
          'B2': [{'action': 'publish', 'term': T}]}
    # booking must be by the dispatcher (closer). Dispatcher = A (A loads kit & delivers).
    s1['A2'] = [{'action': 'book', 'term': T}]
    if tender:
        s1[f'{win}1'] = [{'action': 'tender', 'term': T, 'amount': TENDER_AMOUNT}]
    run_shift(e, 1, s1); _note_close(e)
    s2 = {'A2': [{'action': 'deliver'}]}
    if tender:
        s2[f'{lose}1'] = [{'action': 'countersign', 'refs': [fid(e, 'tender', side=win)]}]
    run_shift(e, 2, s2); _note_close(e)  # service_dispatch set -> closes at shift2 settle


DELIVER = dict(inbound=deliver_inbound, operations=deliver_operations, outbound=deliver_outbound,
               procurement=deliver_procurement, people=deliver_people, finance=deliver_finance,
               technology=deliver_technology, sales=deliver_sales, service=deliver_service)

if __name__ == '__main__':
    NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
            'finance', 'technology', 'sales', 'service')
    allout = {}
    for case in NINE:
        allout[case] = run_case(case)
    print(json.dumps(allout, indent=2))
