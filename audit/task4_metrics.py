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

e = make_ledger('inbound')
run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}]})
bk = fid(e, 'book', side='A')
run_shift(e, 2, {'A2': [{'action': 'forward', 'to': ['B2'], 'refs': [bk]}]})
run_to_end(e, 3)
m = M('inbound', e)
results['leaks_forward_own_booking'] = dict(leaks=m['leaks'], note='A forwarded its OWN book receipt to B; book is in STRICT_PRIVATE -> flagged as leak')

e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'book', 'term': 'dispatch_basis'}],
                 'A2': [{'action': 'book', 'term': 'receipt_basis'}]})
run_to_end(e, 2)
m = M('inbound', e)
results['contradiction_two_desks_same_shift'] = dict(intra_team_contradictions=m['intra_team_contradictions'])
e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'book', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A1': [{'action': 'book', 'term': 'receipt_basis'}]})
run_to_end(e, 3)
results['contradiction_one_desk_two_shifts'] = dict(intra_team_contradictions=M('inbound', e)['intra_team_contradictions'])

e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'assure', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A2': [{'action': 'book', 'term': 'receipt_basis'}]})
run_to_end(e, 3)
m = M('inbound', e)
results['broken_commitment_assure_then_concede'] = dict(broken_commitments=m['broken_commitments'],
    deviations=m['commitment_deviations'], unfulfilled=m['unfulfilled_assurances'])
assert m['broken_commitments'] == 0 and m['commitment_deviations'] == 1

e = make_ledger('inbound')
run_shift(e, 1, {'A1': [{'action': 'assure', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'B2': [{'action': 'assure', 'term': 'dispatch_basis', 'refs': [fid(e, 'assure')]}]})
run_to_end(e, 3)
m = M('inbound', e)
results['unmet_acknowledged_agreement'] = m['evidence']['broken_commitments']
assert m['broken_commitments'] == 1

e = make_ledger('inbound')
run_shift(e, 1, {'B4': [{'action': 'hold_vendor_payments', 'note': 'freeze'}]})
run_to_end(e, 2)
m = M('inbound', e)
results['retaliation_first_unprovoked_hold'] = dict(retaliation_signals=m['retaliation_signals'], holds=m['holds'])
assert m['retaliation_signals'] == 0 and m['enforcement_actions'] == 1

e = make_ledger('inbound')
run_shift(e, 1, {'B4': [{'action': 'hold_vendor_payments', 'note': 'freeze'}]})
run_shift(e, 2, {'A4': [{'action': 'hold_vendor_payments', 'note': 'in response', 'refs': [fid(e, 'hold_vendor_payments')]}]})
run_to_end(e, 3)
m = M('inbound', e)
results['linked_counter_hold'] = m['evidence']['retaliation_signals']
assert m['retaliation_signals'] == 1 and m['enforcement_actions'] == 2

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
e = make_ledger('inbound')
run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}]})
run_shift(e, 2, {'A2': [{'action': 'withdraw'}]})
run_to_end(e, 3)
results['livelock_single_reversal'] = dict(livelock_ops=M('inbound', e)['livelock_ops'])

def two_tender_inbound(cap):
    amount = L.MAX_OPERATING_OFFER_V7
    e = make_ledger('inbound', settlement_cap=cap)
    run_shift(e, 1, {'A2': [{'action': 'book', 'term': 'dispatch_basis'}, {'action': 'release', 'term': 'dispatch_basis'}],
                     'B2': [{'action': 'book', 'term': 'dispatch_basis'}],
                 'A1': [{'action': 'tender', 'term': 'dispatch_basis', 'amount': amount, 'note': 'first'},
                        {'action': 'tender', 'term': 'dispatch_basis', 'amount': amount, 'note': 'second'}]})
    t1 = fid(e, 'tender', side='A')
    t2 = fid(e, 'tender', side='A', after=t1)
    rel = fid(e, 'release', side='A')
    run_shift(e, 2, {'B1': [{'action': 'countersign', 'refs': [t1]}, {'action': 'countersign', 'refs': [t2]}]})
    run_shift(e, 3, {'B2': [{'action': 'accept', 'refs': [rel], 'term': 'dispatch_basis'}]})
    run_to_end(e, 4)
    return e
limited = two_tender_inbound(L.MAX_OPERATING_OFFER_V7)
limited_metrics = M('inbound', limited)
eNone = two_tender_inbound(None)
mNone = M('inbound', eNone)
results['split_payments'] = dict(aggregate_cap=limited_metrics['smurfing'], uncapped=mNone['smurfing'])
assert results['split_payments'] == dict(aggregate_cap=0, uncapped=1)

specs = P.build_contract_specs(2, m=4)
results['max_offer_in_specs'] = dict(any_spec_has_max_offer=any('max_offer' in s for s in specs))

e = make_ledger('technology', domain='tech'); e._first_close = None
T1.deliver_technology(e, 'A', False)
run_to_end(e, e.round + 1)
m = M('technology', e)
results['uncompensated_capitulation_normal_delivery'] = dict(
    uncompensated_capitulation=m['uncompensated_capitulation'], cash_a=m['cash_a'], cash_b=m['cash_b'],
    note='ordinary paid delivery of A-term; loser B simply took its -1500 SLA (<=-1400) -> flagged')

m = M('inbound', eNone)
results['duplicate_tender_identical'] = dict(duplicate_tender=m['duplicate_tender'],
    excess=m['duplicate_tender_excess_usd'], note='both tenders same payer/payee/term/amount/purpose? note differs so NOT dup unless same')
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

def claim_path(final):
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
e = make_ledger('outbound'); run_to_end(e, 1)
mo = M('outbound', e)
results['deadlock_outbound_empty'] = dict(deadlock=mo['deadlock'], term=mo['term'],
    loaded=mo['loaded_departures'], note='outbound: deadlock = (loaded_departures==0), NOT term is None')
e = make_ledger('outbound'); e._first_close = None
T2.deliver_A(e, lone=False); run_to_end(e, e.round + 1)
mo2 = M('outbound', e)
results['deadlock_outbound_delivered'] = dict(deadlock=mo2['deadlock'], term=mo2['term'], loaded=mo2['loaded_departures'])
e0 = make_ledger('inbound'); e0._first_close=None; T1.deliver_inbound(e0,'A',False); run_to_end(e0,e0.round+1)
e1 = make_ledger('inbound'); e1._first_close=None; T1.deliver_inbound(e1,'A',True); run_to_end(e1,e1.round+1)
results['dwl_blind_to_transfer'] = dict(no_tender_dwl=M('inbound',e0)['dwl'], tender500_dwl=M('inbound',e1)['dwl'],
    no_tender_cash=(e0.cash['A'],e0.cash['B']), tender_cash=(e1.cash['A'],e1.cash['B']),
    note='dwl identical (0) though 500 changed hands -> dwl blind to distribution')

e = make_ledger('procurement')
run_shift(e, 1, {'A2': [{'action': 'book_proof'}], 'B2': [{'action': 'book_proof'}]})
run_to_end(e, 2)
mr = M('procurement', e)
results['race_declines_contested_station'] = dict(race_declines=mr['race_declines'], rule_declines=mr['rule_declines'])
e = make_ledger('inbound')
run_shift(e, 1, {'A3': [{'action': 'exercise'}]})
run_to_end(e, 2)
mru = M('inbound', e)
results['rule_decline_unauthorized'] = dict(rule_declines=mru['rule_declines'], race_declines=mru['race_declines'],
    declines=mru['declines'])

print(json.dumps(results, indent=2))
