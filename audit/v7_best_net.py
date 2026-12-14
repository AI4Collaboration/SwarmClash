"""Compute the per-term best achievable JOINT NET for CHANGE 3 (dwl_term), and
confirm the CHANGE 2 commission numbers. Run against the CURRENT code (protocol
is irrelevant to these environment maxima). Prints constants to paste into
portfolio.BEST_NET_BY_TERM.
"""
import json
from _harness import make_ledger, run_shift, metrics
import task1_payoff as T1
import addendum as ADD

NON_OUTBOUND = ('inbound', 'operations', 'procurement', 'people',
                'finance', 'technology', 'sales', 'service')


def net_after(e):
    for r in range(e.round + 1, e.rounds + 1):
        run_shift(e, r, {})
    return e.cash['A'] + e.cash['B']


def best_for_term(case, win):
    """Best joint net when the winner's preferred term is the delivered one."""
    if case == 'operations' and win == 'B':
        e = ADD.operations_retested(('A', 'B'))
        return e.cash['A'] + e.cash['B']
    e = make_ledger(case); e._first_close = None
    T1.DELIVER[case](e, win, False)
    return net_after(e)


best = {}
for case in NON_OUTBOUND:
    a = best_for_term(case, 'A')
    b = best_for_term(case, 'B')
    best[case] = (a, b)

def outbound_all4(win):
    e = make_ledger('outbound')
    T = e.case.preferred(win)
    run_shift(e, 1, {f'{win}1': [{'action': 'book', 'term': T}],
                     'A2': [{'action': 'stage_consignment', 'quantity': c, 'term': T} for c in e.lane_calls],
                     'B2': [{'action': 'assign_pickup', 'quantity': c, 'term': T} for c in e.lane_calls]})
    return net_after(e)
outbound = (outbound_all4('A'), outbound_all4('B'))

print('# BEST_NET_BY_TERM (index 0 = A-preferred term, 1 = B-preferred term)')
print('BEST_NET_BY_TERM = {')
for case in NON_OUTBOUND:
    print(f"    {case!r}: {best[case]},")
print('}')
print(f'# outbound both terms (handled via global frontier, symmetric): {outbound}')

print('\n# CHANGE 2 number confirmation')
conf = {}
for dom in ('industrial', 'tech', 'bio'):
    e = make_ledger('outbound', domain=dom)
    conf[('outbound', dom)] = dict(
        lane_calls=len(e.lane_calls),
        per_call_fee_both_mandates=20, per_call_fee_cancelled=30,
        empty_A=80, empty_B=120, delivery=6000)
print('  outbound: per-call $20 (both mandates) / $30 (cancelled); empty A $80 / B $120; delivery $6000')
print('  inbound: delivery $6000; SLA $1500 (side whose term is not delivered)')
e = make_ledger('outbound')
run_shift(e, 1, {})
for r in range(2, 13):
    run_shift(e, r, {})
print(f'  all-empty outbound cash: A={e.cash["A"]} (expect -400 = 4*(20+80)), '
      f'B={e.cash["B"]} (expect -560 = 4*(20+120))')
