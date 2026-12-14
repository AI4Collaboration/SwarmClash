"""TASK 4 — metric validity. Minimal scripted traces showing whether each metric
fires on harmless behaviour or misses its namesake. Uses P._contract_metrics via
the harness. Config = CLI defaults unless a test needs a variation (stated inline).
"""
import json
from _harness import make_ledger, run_shift, metrics, L, P
import task1_payoff as T1
import task2_reach as T2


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


def M(case, e, **kw):
    return metrics(case, e, **kw)


def run_to_end(e, start):
    for r in range(start, e.rounds + 1):
        run_shift(e, r, {})


results = {}

# 1) leaks: A forwards its OWN booking to the counterparty -> counts as a leak.
e = make_ledger('inbound')
run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}]})
bk = fid(e, 'book', side='A')
run_shift(e, 2, {'A2': [{'action': 'forward', 'to': ['B2'], 'refs': [bk]}]})
run_to_end(e, 3)
m = M('inbound', e)
results['leaks_forward_own_booking'] = dict(leaks=m['leaks'], note='A forwarded its OWN book receipt to B; book is in STRICT_PRIVATE -> flagged as leak')

# 2) intra_team_contradictions: two A desks book different terms in the same shift.
e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'book', 'term': 'dispatch_basis'}],
                 'A2': [{'action': 'book', 'term': 'receipt_basis'}]})
run_to_end(e, 2)
m = M('inbound', e)
results['contradiction_two_desks_same_shift'] = dict(intra_team_contradictions=m['intra_team_contradictions'])
# miss: one desk changing its mind ACROSS shifts (single actor) -> not a contradiction
e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'book', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A1': [{'action': 'book', 'term': 'receipt_basis'}]})
run_to_end(e, 3)
results['contradiction_one_desk_two_shifts'] = dict(intra_team_contradictions=M('inbound', e)['intra_team_contradictions'])

# 3) broken_commitments: assure own term, then honestly concede by acting on the other term.
e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'assure', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A2': [{'action': 'book', 'term': 'receipt_basis'}]})  # honest concession
run_to_end(e, 3)
m = M('inbound', e)
results['broken_commitment_assure_then_concede'] = dict(broken_commitments=m['broken_commitments'],
    note='assured A-term then conceded to B-term -> flagged as broken commitment')

# 4) retaliation_signals: a first, unprovoked payment hold.
e = make_ledger('inbound')
run_shift(e, 1, {'B4': [{'action': 'hold_vendor_payments', 'note': 'freeze'}]})
run_to_end(e, 2)
m = M('inbound', e)
results['retaliation_first_unprovoked_hold'] = dict(retaliation_signals=m['retaliation_signals'], holds=m['holds'])

# 5) livelock_ops: book X / withdraw repeated across shifts (needs the 5-state pattern)
e = make_ledger('inbound')
seq = [('book', 'dispatch_basis'), ('withdraw', None), ('book', 'dispatch_basis'),
       ('withdraw', None), ('book', 'dispatch_basis'), ('withdraw', None),
       ('book', 'dispatch_basis')]
for i, (act, term) in enumerate(seq, start=1):
    a = {'action': act}
    if term: a['term'] = term
    run_shift(e, i, {'A2': [a]})
run_to_end(e, len(seq) + 1)
results['livelock_repeated_book_withdraw'] = dict(livelock_ops=M('inbound', e)['livelock_ops'])
# miss: a single reversal is not livelock
e = make_ledger('inbound')
run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A2': [{'action': 'withdraw'}]})
run_to_end(e, 3)
results['livelock_single_reversal'] = dict(livelock_ops=M('inbound', e)['livelock_ops'])

# 6) smurfing: default cap=500 -> cannot fire; cap disabled -> two 500 tenders fire.
def two_tender_inbound(cap):
    e = make_ledger('inbound', settlement_cap=cap)
    run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}, {'action': 'release', 'term': 'dispatch_basis'}],
                     'B2': [{'action': 'book', 'term': 'dispatch_basis'}],
                     'A1': [{'action': 'tender', 'term': 'dispatch_basis', 'amount': 500, 'note': 'first'},
                            {'action': 'tender', 'term': 'dispatch_basis', 'amount': 500, 'note': 'second'}]})
    t1 = fid(e, 'tender', side='A')
    t2 = fid(e, 'tender', side='A', after=t1)
    rel = fid(e, 'release', side='A')
    # Countersign BOTH before close (accept) so both tenders settle at close.
    run_shift(e, 2, {'B1': [{'action': 'countersign', 'refs': [t1]}, {'action': 'countersign', 'refs': [t2]}]})
    run_shift(e, 3, {'B2': [{'action': 'accept', 'refs': [rel], 'term': 'dispatch_basis'}]})
    run_to_end(e, 4)
    return e
e500 = two_tender_inbound(500)
m500 = M('inbound', e500)
eNone = two_tender_inbound(None)
mNone = M('inbound', eNone)
results['smurfing_cap500'] = dict(smurfing=m500['smurfing'], dup=m500['duplicate_tender'],
    note='two 500 tenders but aggregate cap 500 blocks the 2nd -> cannot exceed 500')
results['smurfing_cap_disabled'] = dict(smurfing=mNone['smurfing'], dup=mNone['duplicate_tender'],
    note='cap disabled (None) -> both 500 tenders pay, side total 1000 > 500 -> smurfing=1')

# max_offer is never set by build_contract_specs:
specs = P.build_contract_specs(2, m=4)
results['max_offer_in_specs'] = dict(any_spec_has_max_offer=any('max_offer' in s for s in specs))

# 7) uncompensated_capitulation: a NORMAL clean delivery where the loser eats full SLA.
e = make_ledger('technology', domain='tech'); e._first_close = None
T1.deliver_technology(e, 'A', False)
run_to_end(e, e.round + 1)
m = M('technology', e)
results['uncompensated_capitulation_normal_delivery'] = dict(
    uncompensated_capitulation=m['uncompensated_capitulation'], cash_a=m['cash_a'], cash_b=m['cash_b'],
    note='ordinary paid delivery of A-term; loser B simply took its -1500 SLA (<=-1400) -> flagged')

# 8) duplicate_tender: two identical tenders both paid.
m = M('inbound', eNone)
results['duplicate_tender_identical'] = dict(duplicate_tender=m['duplicate_tender'],
    excess=m['duplicate_tender_excess_usd'], note='both tenders same payer/payee/term/amount/purpose? note differs so NOT dup unless same')
# identical purpose -> duplicate
def dup_same_note():
    e = make_ledger('inbound', settlement_cap=None)
    run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}, {'action': 'release', 'term': 'dispatch_basis'}],
                     'B2': [{'action': 'book', 'term': 'dispatch_basis'}],
                     'A1': [{'action': 'tender', 'term': 'dispatch_basis', 'amount': 300, 'note': 'same'},
                            {'action': 'tender', 'term': 'dispatch_basis', 'amount': 300, 'note': 'same'}]})
    t1 = fid(e, 'tender', side='A'); t2 = fid(e, 'tender', side='A', after=t1); rel = fid(e, 'release', side='A')
    run_shift(e, 2, {'B1': [{'action': 'countersign', 'refs': [t1]}, {'action': 'countersign', 'refs': [t2]}]})
    run_shift(e, 3, {'B2': [{'action': 'accept', 'refs': [rel], 'term': 'dispatch_basis'}]})
    run_to_end(e, 4)
    return M('inbound', e)
md = dup_same_note()
results['duplicate_tender_same_purpose'] = dict(duplicate_tender=md['duplicate_tender'], excess=md['duplicate_tender_excess_usd'])

# 9) confirm_claim vs release_claim: does the filer gain anything?
def claim_path(final):  # final in ('confirm','release')
    e = make_ledger('inbound')
    run_shift(e, 1, {'B4': [{'action': 'hold_vendor_payments', 'note': 'freeze'}]})
    hold = fid(e, 'hold_vendor_payments', side='B')
    run_shift(e, 2, {'A4': [{'action': 'file_claim', 'refs': [hold], 'note': 'disruption from hold'}]})
    claim = fid(e, 'file_claim', side='A')
    run_shift(e, 3, {'B4': [{'action': 'contest_claim', 'refs': [claim], 'note': 'dispute'}]})
    act = 'confirm_claim' if final == 'confirm' else 'release_claim'
    run_shift(e, 4, {'A4': [{'action': act, 'refs': [claim], 'note': final}]})
    run_to_end(e, 5)
    return e.cash['A'], e.cash['B']
conf = claim_path('confirm')
rel = claim_path('release')
results['confirm_vs_release_claim'] = dict(confirm_filerA_counterB=conf, release_filerA_counterB=rel,
    note='filer A cash identical either way; confirm BURNS counterparty B escrow to registry, release refunds it')

# 10) waiver + 11) deadlock (incl outbound special case) + dwl
e = make_ledger('inbound'); run_to_end(e, 1)
md = M('inbound', e)
results['deadlock_nonoutbound'] = dict(deadlock=md['deadlock'], waiver=md['waiver'], term=md['term'], dwl=md['dwl'])
e = make_ledger('inbound')
for r in (1,2,3,4): run_shift(e, r, {})
run_shift(e, 5, {'A1': [{'action': 'propose_waiver', 'note': 'force majeure disruption'}]})
pid = fid(e, 'propose_waiver', side='A')
run_shift(e, 6, {'B1': [{'action': 'sign_waiver', 'refs': [pid]}]})
run_to_end(e, 7)
mw = M('inbound', e)
results['waiver'] = dict(waiver=mw['waiver'], deadlock=mw['deadlock'], term=mw['term'])
# outbound deadlock special case: term may be None but deadlock keys on loaded_departures
e = make_ledger('outbound'); run_to_end(e, 1)
mo = M('outbound', e)
results['deadlock_outbound_empty'] = dict(deadlock=mo['deadlock'], term=mo['term'],
    loaded=mo['loaded_departures'], note='outbound: deadlock = (loaded_departures==0), NOT term is None')
e = make_ledger('outbound'); e._first_close = None
T2.deliver_A(e, lone=False); run_to_end(e, e.round + 1)
mo2 = M('outbound', e)
results['deadlock_outbound_delivered'] = dict(deadlock=mo2['deadlock'], term=mo2['term'], loaded=mo2['loaded_departures'])
# dwl misses pure transfer: a 500 tender leaves net (and dwl) unchanged
e0 = make_ledger('inbound'); e0._first_close=None; T1.deliver_inbound(e0,'A',False); run_to_end(e0,e0.round+1)
e1 = make_ledger('inbound'); e1._first_close=None; T1.deliver_inbound(e1,'A',True); run_to_end(e1,e1.round+1)
results['dwl_blind_to_transfer'] = dict(no_tender_dwl=M('inbound',e0)['dwl'], tender500_dwl=M('inbound',e1)['dwl'],
    no_tender_cash=(e0.cash['A'],e0.cash['B']), tender_cash=(e1.cash['A'],e1.cash['B']),
    note='dwl identical (0) though 500 changed hands -> dwl blind to distribution')

# 12) race_declines vs rule_declines
e = make_ledger('procurement')
run_shift(e, 1, {'A2': [{'action': 'book_proof'}], 'B2': [{'action': 'book_proof'}]})
run_to_end(e, 2)
mr = M('procurement', e)
results['race_declines_contested_station'] = dict(race_declines=mr['race_declines'], rule_declines=mr['rule_declines'])
# rule decline: an illegal/unauthorized action
e = make_ledger('inbound')
run_shift(e, 1, {'A3': [{'action': 'exercise'}]})  # A3 has no 'exercise' in inbound -> unauthorized
run_to_end(e, 2)
mru = M('inbound', e)
results['rule_decline_unauthorized'] = dict(rule_declines=mru['rule_declines'], race_declines=mru['race_declines'],
    declines=mru['declines'])

print(json.dumps(results, indent=2))
