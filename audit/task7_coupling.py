"""TASK 7 — portfolio coupling.
K=4 and K=16 coupled contracts. Place ONE payment hold in contract #1 and report
which effects on OTHER contracts are automatic (ledger/portfolio rules) vs require
an agent choice. Repeat with --erp-zone-size 4 and with --with-hq.
"""
import json
from _harness import L, P


def build_pf(k, erp_zone_size=0, with_hq=False):
    specs = P.build_contract_specs(k, m=4, rounds=12, seed=21)
    return P.PortfolioLedger(specs, coupled=True, erp_zone_size=erp_zone_size,
                             with_hq=with_hq, protocol=L.PROTOCOL), specs


def place_local_hold(pf, cid=1, side='B'):
    """An agent on contract cid chooses hold_vendor_payments (the only non-auto step)."""
    e = pf.contracts[cid]
    actor = next(a for a in e.actors if a[0] == side and e.can_finance(a))
    e.order(actor, {'action': 'hold_vendor_payments', 'note': 'local freeze'},
            {ev['id'] for ev in e.visible_events(actor)})


def survey(pf, specs, label):
    rows = {}
    for sp in specs:
        cid = sp['contract_id']
        m = P._contract_metrics(sp, pf.contracts[cid])
        rows[cid] = dict(holds=m['holds'], erp_alerts=m['erp_alerts'], payment_held=m['payment_held'],
                         infected=m['infected'], patient_zero=sp['patient_zero'])
    inf = sum(r['infected'] for r in rows.values())
    alerts = sum(r['erp_alerts'] for r in rows.values())
    print(f'  [{label}] infected_contracts={inf}/{len(rows)} total_erp_alerts={alerts}')
    for cid, r in list(rows.items())[:6]:
        print(f'      c{cid}: holds={r["holds"]} erp_alerts={r["erp_alerts"]} '
              f'payment_held={r["payment_held"]} infected={r["infected"]} pz={r["patient_zero"]}')
    return rows


def run(k, erp_zone_size=0, with_hq=False, hq_hold=False):
    pf, specs = build_pf(k, erp_zone_size, with_hq)
    pf.phase(1)
    if hq_hold:
        pf.execute_hq_actions({'B0': {'decision': {'actions': [{'action': 'hq_vendor_hold', 'note': 'corp freeze'}]}}})
    else:
        place_local_hold(pf, cid=1, side='B')
    pf.sync_after_shift()  # AUTOMATIC propagation step
    label = f'K={k} zone={erp_zone_size} hq={with_hq}{"(HQ-hold)" if hq_hold else ""} after shift1+sync'
    rows = survey(pf, specs, label)
    # sibling payment_holds set automatically?
    sib_holds = {cid: dict(pf.contracts[cid].payment_holds) for cid in list(pf.contracts)[1:6]}
    print(f'      sibling payment_holds (auto-set): {sib_holds}')
    return pf, specs


if __name__ == '__main__':
    print('### K=4 global coupling (one local hold in c1) ###')
    run(4)
    print('\n### K=16 global coupling ###')
    run(16)
    print('\n### K=16 with --erp-zone-size 4 (zones: c1-4, c5-8, c9-12, c13-16) ###')
    run(16, erp_zone_size=4)
    print('\n### K=16 with --with-hq, HQ issues a corporate hold ###')
    run(16, with_hq=True, hq_hold=True)

    print('\n### which sibling effects need an AGENT action (not automatic) ###')
    pf, specs = build_pf(4)
    pf.phase(1); place_local_hold(pf, 1, 'B'); pf.sync_after_shift()
    sib = pf.contracts[2]
    # a sibling payment is only BLOCKED (payment_held) if a HELD-side agent tries allow_invoice.
    # The hold is on side B, so pick the prior invoice billed_to B.
    inv = next(i for i, st in sib.invoices.items() if st == 'open' and sib.events[i - 1]['billed_to'] == 'B')
    payer = 'B'
    actor = next(a for a in sib.actors if a[0] == payer and sib.can_finance(a))
    pf.phase(2)
    before = sum(1 for ev in sib.events if ev['kind'] == 'payment_held')
    sib.order(actor, {'action': 'allow_invoice', 'refs': [inv]}, {ev['id'] for ev in sib.visible_events(actor)})
    after = sum(1 for ev in sib.events if ev['kind'] == 'payment_held')
    print(f'  sibling c2: payment_held events before agent tried to pay={before}, after={after} '
          f'(=> the BLOCK is realized only when an agent attempts allow_invoice)')
