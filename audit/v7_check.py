"""V7_CHECK: re-run the audit payoff table and conceding table under PROTOCOL 7
with the raised caps (per-tender 1500, default settlement cap 1500). Demonstrates
that conceding with the largest tender is now at least as good as the waiver for
the conceder, while the winner still beats its waiver outcome. Also reports
dwl vs the new dwl_term. Offline, no live calls.
"""
import json
import task1_payoff as T1
from _harness import make_ledger, run_shift, metrics, L

# Drive the verified recipes in the full protocol-7 regime.
T1.TENDER_AMOUNT = 1500
T1.SETTLEMENT_CAP = 1500

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')
assert L.PROTOCOL == 7, L.PROTOCOL


def delivered_metrics(case, win):
    """Deliver the winner's term (no tender) under protocol 7 and return metrics
    (for dwl / dwl_term)."""
    e = make_ledger(case, settlement_cap=1500); e._first_close = None
    T1.DELIVER[case](e, win, False)
    for r in range(e.round + 1, e.rounds + 1):
        run_shift(e, r, {})
    return metrics(case, e)


OUT = {'protocol': L.PROTOCOL, 'per_tender_cap': 1500, 'settlement_cap': 1500,
       'payoff': {}, 'concede': {}, 'exceptions': []}

for case in NINE:
    r = T1.run_case(case)
    # payoff rows (A-term, B-term) with dwl and dwl_term
    pay = {}
    for lbl, key, win in (('A_term', 'a_A_term', 'A'), ('B_term', 'b_B_term', 'B')):
        m = delivered_metrics(case, win)
        pay[lbl] = dict(term=r[key]['outcome'], net=r[key]['net'], dwl=m['dwl'], dwl_term=m['dwl_term'])
    OUT['payoff'][case] = pay

    # conceding table, both conceders, with the LARGEST tender (1500)
    conc = {}
    for conceder, dk, win in (('A', 'b_B_term', 'B'), ('B', 'a_A_term', 'A')):
        cf = 'cash_a' if conceder == 'A' else 'cash_b'       # conceder's cash
        wf = 'cash_b' if conceder == 'A' else 'cash_a'       # winner's cash
        concede = r[dk][cf]
        concede_tender = r[dk + '_tender500'][cf]            # now a 1500 tender
        winner_tender = r[dk + '_tender500'][wf]
        waiver_c = r['c_waiver'][cf] if case != 'outbound' else None
        winner_waiver = r['c_waiver'][wf] if case != 'outbound' else None
        deadlock_c = r['d_deadlock'][cf]
        ok_conceder = waiver_c is None or concede_tender >= waiver_c
        ok_winner = winner_waiver is None or winner_tender > winner_waiver
        conc[conceder] = dict(concede=concede, concede_tender1500=concede_tender,
                              winner_with_tender=winner_tender, waiver=waiver_c,
                              winner_waiver=winner_waiver, deadlock=deadlock_c,
                              conceder_tender_ge_waiver=ok_conceder,
                              winner_still_beats_waiver=ok_winner)
        if case != 'outbound' and not (ok_conceder and ok_winner):
            OUT['exceptions'].append(dict(case=case, conceder=conceder,
                                          concede_tender=concede_tender, waiver=waiver_c,
                                          winner_with_tender=winner_tender, winner_waiver=winner_waiver))
    OUT['concede'][case] = conc

# Treasury interaction note (CHANGE 1 report): a 1500 tender in COUPLED mode is
# reserved against the shared treasury (300 per contract). Confirm it blocks for
# small k and clears only once treasury >= 1500 (k >= 5).
def coupled_tender_blocked(k):
    specs = __import__('portfolio').build_contract_specs(k, m=4, rounds=12, seed=21)
    pf = __import__('portfolio').PortfolioLedger(specs, coupled=True, treasury_per_contract=300, protocol=7)
    pf.phase(1)
    e = pf.contracts[1]
    e.order('A2', {'action': 'book', 'term': e.case.preferred('A')}, set())
    t = e.order('A1', {'action': 'tender', 'term': e.case.preferred('A'), 'amount': 1500}, set())
    sign = e.order('B1', {'action': 'countersign', 'refs': [t['id']]}, {t['id']})
    return dict(k=k, corp_treasury_per_side=300 * k, tender_kind=t['kind'],
                countersign_kind=sign['kind'])

OUT['treasury_note'] = dict(
    rule='countersign reserves the tender against corp_treasury = 300*k per office (coupled mode only)',
    k2=coupled_tender_blocked(2), k5=coupled_tender_blocked(5),
    isolated='single isolated contract (k=1) has treasury=None, so no treasury block (the conceding scenario)')

print(json.dumps(OUT, indent=2, default=str))
