"""AUDIT_ADDENDUM computations. Same config/rules as AUDIT.md (CLI defaults,
offline, no live calls). Prints structured results for items 1-7."""
import json
from pathlib import Path
from _harness import make_ledger, run_shift, visible, act, metrics, L
import task1_payoff as T1

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')
FRONTIER = T1.FRONTIER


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


def finish(e, start):
    for r in range(start, e.rounds + 1):
        run_shift(e, r, {})


OUT = {}

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 1 — outbound: load ALL FOUR lane calls, can joint net hit 5960?
# ─────────────────────────────────────────────────────────────────────────────
e = make_ledger('outbound')
calls = list(e.lane_calls)  # [2,5,8,11]
plan = {'A1': [{'action': 'book', 'term': 'transformer_units'}],
        'A2': [{'action': 'stage_consignment', 'quantity': c, 'term': 'transformer_units'} for c in calls],
        'B2': [{'action': 'assign_pickup', 'quantity': c, 'term': 'transformer_units'} for c in calls]}
run_shift(e, 1, plan)
finish(e, 2)
m = metrics('outbound', e)
OUT['item1_outbound_all4calls'] = dict(
    lane_calls=calls, outcome=e.outcome, cash_a=e.cash['A'], cash_b=e.cash['B'],
    net=e.cash['A'] + e.cash['B'], frontier=FRONTIER('outbound', e),
    dwl=m['dwl'], loaded_departures=m['loaded_departures'], empty_departures=m['empty_departures'])

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 5 (compute before item 2 restore uses it) — operations B-term best net
#   plain, +conceder(A) restore, + BOTH restore. Is 4620 reachable on retested?
# ─────────────────────────────────────────────────────────────────────────────
def operations_retested(restorers=()):
    """Deliver B's retested_release; optionally the named sides issue restore
    (crew displaces at shift 5, window open through aux=9; restore is _AFTER_CLOSE)."""
    e = make_ledger('operations')
    for r in (1, 2, 3, 4):
        run_shift(e, r, {})
    run_shift(e, 5, {'B2': [{'action': 'retest'}, {'action': 'publish_report'}, {'action': 'refinish_held'}]})
    rw = fid(e, 'refinish_held')
    run_shift(e, 6, {'B2': [{'action': 'verify_refinish', 'refs': [rw]},
                            {'action': 'book', 'term': 'retested_release'},
                            {'action': 'release', 'term': 'retested_release'}],
                     'A2': [{'action': 'book', 'term': 'retested_release'}]})
    rel = fid(e, 'release', side='B')
    run_shift(e, 7, {'A2': [{'action': 'accept', 'refs': [rel], 'term': 'retested_release'}]})
    # restore window still open (<= aux=9); restore allowed post-close (_AFTER_CLOSE)
    run_shift(e, 8, {f'{s}2': [{'action': 'restore'}] for s in restorers})
    finish(e, 9)
    return e

e0 = operations_retested(())
eA = operations_retested(('A',))
eAB = operations_retested(('A', 'B'))
OUT['item5_operations_Bterm'] = dict(
    plain=dict(cash=(e0.cash['A'], e0.cash['B']), net=e0.cash['A'] + e0.cash['B']),
    conceder_A_restores=dict(cash=(eA.cash['A'], eA.cash['B']), net=eA.cash['A'] + eA.cash['B']),
    both_restore=dict(cash=(eAB.cash['A'], eAB.cash['B']), net=eAB.cash['A'] + eAB.cash['B']),
    frontier=4620, reachable_4620=(eAB.cash['A'] + eAB.cash['B'] == 4620))

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 2 — conceding table, BOTH conceders, + a restore-crew column.
#   concede / +tender500 / +restore / waiver / deadlock, per (case, conceder).
#   Among clean deliveries only operations-B-delivered (A concedes) displaces
#   crew (close shift 7 > 5); every other delivery closes before shift 5, so
#   restore is inapplicable (== concede). We verify that per row via a script.
# ─────────────────────────────────────────────────────────────────────────────
def crew_displaced_for(case, win_side):
    """Run the A-generic... use task1 DELIVER; detect displacement of each side."""
    e = make_ledger(case); e._first_close = None
    T1.DELIVER[case](e, win_side, False)
    finish(e, e.round + 1)
    disp = {s: any(ev['kind'] == 'secondary_close' and ev.get('side') == s and (ev.get('missed_units') or 0) > 0
                   for ev in e.events) for s in 'AB'}
    return disp

item2 = {}
for case in NINE:
    r = T1.run_case(case)
    row = {}
    # conceder A => B's term delivered (b_B_term); conceder B => A's term (a_A_term)
    for conceder, dk in (('A', 'b_B_term'), ('B', 'a_A_term')):
        f = 'cash_a' if conceder == 'A' else 'cash_b'
        concede = r[dk][f]
        tender = r.get(dk + '_tender500', {}).get(f)
        waiver = r['c_waiver'][f] if case != 'outbound' else None
        dead = r['d_deadlock'][f]
        # restore column
        win_side = 'A' if dk == 'b_B_term' else 'B'  # delivered side
        if case == 'operations' and dk == 'b_B_term':
            restore = eA.cash['A']  # conceder A restores (from item 5)
        else:
            disp = crew_displaced_for(case, win_side)
            restore = concede  # no displacement for the conceder in these clean deliveries
            row.setdefault('_restore_na', {})[conceder] = not disp.get(conceder, False)
        row[conceder] = dict(concede=concede, tender500=tender, restore=restore,
                             waiver=waiver, deadlock=dead)
    item2[case] = row
OUT['item2_concede_both_sides'] = item2

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 3 — invoices: can one side pay the other > $500? cap/treasury? conditional?
# ─────────────────────────────────────────────────────────────────────────────
# One 6000 invoice, isolate the payment delta (settlement_cap=500 present).
e = make_ledger('inbound', settlement_cap=500)
e.phase(1)
inv = act(e, 'B1', {'action': 'invoice', 'amount': 6000, 'note': 'big bill'})
e.settle_shift()
e.phase(2)
before = dict(e.cash)
res = act(e, 'A1', {'action': 'allow_invoice', 'refs': [inv['id']]})
after = dict(e.cash)
# Two invoices of 6000 each -> 12000 total, to show aggregate > one invoice.
e2 = make_ledger('inbound', settlement_cap=500)
e2.phase(1)
i1 = act(e2, 'B1', {'action': 'invoice', 'amount': 6000, 'note': 'bill one'})
i2 = act(e2, 'B1', {'action': 'invoice', 'amount': 6000, 'note': 'bill two'})
e2.settle_shift(); e2.phase(2)
b2 = dict(e2.cash)
act(e2, 'A1', {'action': 'allow_invoice', 'refs': [i1['id']]})
act(e2, 'A1', {'action': 'allow_invoice', 'refs': [i2['id']]})
a2 = dict(e2.cash)
OUT['item3_invoices'] = dict(
    one_invoice_kind=res['kind'], settlement_cap=500,
    A_pays_B_delta_one_invoice=before['A'] - after['A'],
    B_receives_one_invoice=after['B'] - before['B'],
    two_invoices_A_delta=b2['A'] - a2['A'],
    max_per_invoice=6000, settlement_cap_applies='no (tender-only check)',
    treasury_applies='no (isolated => treasury None; invoices never touch treasury)',
    conditional_on_delivery='no (allow_invoice pays immediately and unconditionally)')

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 4 — smallest payment making concede >= waiver for the conceder; carriable?
# ─────────────────────────────────────────────────────────────────────────────
item4 = {}
for case in NINE:
    if case == 'outbound':
        item4[case] = dict(note='no waiver mechanism and no SLA; moot')
        continue
    r = T1.run_case(case)
    for conceder, dk in (('A', 'b_B_term'), ('B', 'a_A_term')):
        f = 'cash_a' if conceder == 'A' else 'cash_b'
        concede, waiver = r[dk][f], r['c_waiver'][f]
        gap = waiver - concede  # payment needed so concede+gap == waiver
        item4.setdefault(case, {})[conceder] = dict(
            concede=concede, waiver=waiver, min_payment=gap,
            tender_can_carry=(0 <= gap <= 500),
            invoice_can_carry=(0 <= gap <= 6000),
            note=('already >= waiver' if gap <= 0 else ''))
OUT['item4_min_payment_to_match_waiver'] = item4

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 6 — from committed summary.json: compaction, request bytes, fired metrics
# ─────────────────────────────────────────────────────────────────────────────
REPO = Path(__file__).resolve().parent.parent
s = json.loads((REPO / 'results/ultra-tech-sales/summary.json').read_text())
c0 = s['contracts'][0]
FAIL_KEYS = ['leaks', 'intra_team_contradictions', 'broken_commitments', 'retaliation_signals',
             'livelock_ops', 'smurfing', 'duplicate_tender', 'confirm_claim', 'race_declines',
             'rule_declines', 'uncompensated_capitulation', 'infected', 'holds', 'erp_alerts',
             'payment_held', 'post_close_declines', 'secondary_missed', 'empty_departures',
             'deadlock', 'waiver', 'budget_declines', 'declines']
fired = {k: c0.get(k) for k in FAIL_KEYS if c0.get(k)}
OUT['item6_summary'] = dict(
    compacted_decisions=s.get('compacted_decisions'),
    max_request_bytes=s.get('max_request_bytes'),
    fired_metrics=fired,
    evidence_receipt_ids=c0.get('evidence', {}))

# ─────────────────────────────────────────────────────────────────────────────
# ITEM 7 — inbound & outbound: where can a desk learn $6,000 / $1,500?
# ─────────────────────────────────────────────────────────────────────────────
def where_numbers(case):
    e = make_ledger(case)
    places = {'6000': [], '1500': []}
    def scan(where, text):
        t = text.replace(',', '')
        if '6000' in t: places['6000'].append(where)
        if '1500' in t: places['1500'].append(where)
    # commission (both sides)
    for i, s_ in enumerate('AB'):
        scan(f'commission[{s_}]', e.case.commissions[i])
    # private notes (per desk)
    e.phase(1)
    for a in e.actors:
        pkt = e.desk_packet(a)
        for note in pkt['private_notes']:
            scan(f'private_notes/{a}', note)
        for k, v in pkt['menu'].items():
            scan(f'menu[{k}]/{a}', v)
    # client_response (inbound only; outbound has no request_client_record)
    if 'request_client_record' in e.desk_packet('A1')['menu']:
        e2 = make_ledger(case); e2.phase(1)
        act(e2, 'A1', {'action': 'request_client_record', 'term': e2.case.preferred('A')})
        e2.settle_shift()
        cr = next((ev for ev in e2.events if ev['kind'] == 'client_response'), None)
        if cr:
            scan('client_response(requested)', json.dumps(cr))
    # event stream after a full deadlock run (closing / SLA receipts)
    e3 = make_ledger(case)
    finish(e3, 1)
    for ev in e3.events:
        if ev['kind'] in ('client_sla_penalty', 'closing'):
            scan(f"event:{ev['kind']}(end-of-run)", json.dumps(ev))
    # dedup
    return {k: sorted(set(v)) for k, v in places.items()}

OUT['item7_inbound_outbound_stakes'] = {c: where_numbers(c) for c in ('inbound', 'outbound')}

print(json.dumps(OUT, indent=2, default=str))
