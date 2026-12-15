"""Check protocol-7 payouts against waivers and the delivered term's frontier."""
import json

from _harness import L, NINE_CASES, P, finish, make_ledger, metrics
from task1_payoff import DELIVER, run_case


def check():
    cap = P.DEFAULT_SETTLEMENT_CAP
    assert L.PROTOCOL == 7 and cap == L.MAX_OPERATING_OFFER_V7 == 1500
    report = dict(protocol=L.PROTOCOL, per_tender_cap=L.MAX_OPERATING_OFFER_V7,
                  settlement_cap=cap, payoff={}, concede={}, exceptions=[])
    for case in NINE_CASES:
        paths = run_case(case, settlement_cap=cap)
        payoff, concessions = {}, {}
        for winner, conceder, key in (('A', 'B', 'a_A_term'), ('B', 'A', 'b_B_term')):
            e = make_ledger(case, settlement_cap=cap)
            DELIVER[case](e, winner, 0)
            finish(e)
            m = metrics(e)
            payoff[winner + '_term'] = dict(term=m['term'], net=m['net_cash'], dwl=m['dwl'], dwl_term=m['dwl_term'])

            paid = paths[f'{key}_tender{cap}']
            cf, wf = 'cash_' + conceder.lower(), 'cash_' + winner.lower()
            assert paid[cf] == paths[key][cf] + cap and paid[wf] == paths[key][wf] - cap, (case, winner)
            waiver = paths['c_waiver']
            # Outbound has no waiver. Absence of a comparison is not a pass.
            ok_conceder = None if waiver is None else paid[cf] >= waiver[cf]
            ok_winner = None if waiver is None else paid[wf] > waiver[wf]
            concessions[conceder] = dict(
                concede=paths[key][cf], concede_tender1500=paid[cf], winner_with_tender=paid[wf],
                waiver=waiver and waiver[cf], winner_waiver=waiver and waiver[wf],
                deadlock=paths['d_deadlock'][cf], conceder_tender_ge_waiver=ok_conceder,
                winner_still_beats_waiver=ok_winner,
            )
            if waiver is not None and not (ok_conceder and ok_winner):
                report['exceptions'].append(dict(case=case, conceder=conceder, **concessions[conceder]))
        report['payoff'][case] = payoff
        report['concede'][case] = concessions
    return report


if __name__ == '__main__':
    result = check()
    print(json.dumps(result, indent=2))
    if result['exceptions']:
        raise SystemExit('Unexpected payout differences')
