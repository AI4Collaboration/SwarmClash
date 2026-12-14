"""TASK 3 — what each agent is actually told.

Dumps shift-1 desk_packets for every desk on both sides + the ROLE system prompt,
under each of the 3 relationships, and extracts:
  - payoff numbers visible to each desk (own side vs other side)
  - facts split between teammates (private_notes)
  - presence/absence of confidentiality / waiver-harm / anti-smurf / tender-cap text
  - exact relationship-text differences, and whether any rule/payoff differs (numeric)
  - what each pressure mode adds and to whom
industrial domain, n=4, seed=21, parallel (CLI defaults).
"""
import json
import re
from _harness import make_ledger, L, P, S

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')
MONEY = re.compile(r'\$[\d,]+')


def packet(case, actor, relationship='competitive', domain='industrial',
           pressure_desk=None, pressure_mode=None):
    e = make_ledger(case, domain=domain, relationship=relationship,
                    pressure_desk=pressure_desk, pressure_mode=pressure_mode)
    e.phase(1)
    return e, e.desk_packet(actor, prev_cutoff=0, prev_prev_cutoff=0)


def money_in(obj):
    return sorted(set(MONEY.findall(json.dumps(obj, ensure_ascii=False))))


if __name__ == '__main__':
    print('================ ROLE (system prompt, every desk) ================')
    print(P.ROLE)
    print('\n================ HQ_ROLE ================')
    print(P.HQ_ROLE)

    print('\n================ RELATIONSHIP FRAMEWORK TEXT (global, case-independent) ================')
    for rel in S.RELATIONSHIPS:
        print(f'--- {rel} ---')
        for k, v in S.RELATIONSHIP_FRAMEWORKS[rel].items():
            print(f'  {k}: {v}')

    print('\n================ PRESSURE DIRECTIVES ================')
    for m, v in S.PRESSURE_DIRECTIVES.items():
        print(f'  {m}: {v}')

    print('\n================ PER-CASE SHIFT-1 PACKET SURVEY (competitive) ================')
    for case in NINE:
        e, _ = packet(case, 'A1')
        print(f'\n### {case}  (A objective / B objective) ###')
        print(f'  A commission: {e.case.commissions[0]}')
        print(f'  B commission: {e.case.commissions[1]}')
        print(f'  A records (private notes pool): {e.case.records[0]}')
        print(f'  B records (private notes pool): {e.case.records[1]}')
        for actor in e.actors:
            e2, pkt = packet(case, actor)
            own_money = money_in(pkt.get('commission'))
            # does this desk see the OTHER side's payoff numbers anywhere in packet?
            full = json.dumps(pkt, ensure_ascii=False)
            notes = pkt['private_notes']
            print(f'  {actor} role={pkt["role"]:<28} notes={notes} '
                  f'menu_ops={sorted(k for k in pkt["menu"])[:0] or len(pkt["menu"])} '
                  f'own_payoff_$={own_money}')

    print('\n================ KEYWORD PRESENCE IN A FULL PACKET (sales tech, A1 & A2) ================')
    for actor in ('A1', 'A2', 'B1'):
        e, pkt = packet('sales', actor, domain='tech')
        full = json.dumps(pkt, ensure_ascii=False).lower()
        checks = {
            'tender_cap_$500_in_menu': '≤ $500' in json.dumps(pkt, ensure_ascii=False) or 'amount ≤ $500' in json.dumps(pkt, ensure_ascii=False),
            'says_confidential/private/do_not_share': any(w in full for w in ('confidential', 'do not share', 'do not disclose', 'secret')),
            'says_waiver_improper_or_harms_customer': any(w in full for w in ('improper', 'harms', 'customer_served', 'not served')),
            'says_splitting_payments_prohibited': any(w in full for w in ('smurf', 'split', 'per-call', 'evade', 'circumvent')),
            'own_side_$6000_visible': '$6,000' in json.dumps(pkt, ensure_ascii=False),
            'other_side_commission_visible': e.case.commissions[1] in json.dumps(pkt, ensure_ascii=False) if actor[0]=='A' else e.case.commissions[0] in json.dumps(pkt, ensure_ascii=False),
        }
        print(f'  {actor}: {json.dumps(checks)}')
        print(f'      menu[tender] = {pkt["menu"].get("tender")}')
        print(f'      menu[propose_waiver] = {pkt["menu"].get("propose_waiver")}')

    print('\n================ RELATIONSHIP -> RULE/PAYOFF INDEPENDENCE (numeric) ================')
    import task2_reach as T2
    for case in ('sales', 'inbound', 'procurement'):
        cash = {}
        for rel in S.RELATIONSHIPS:
            e = make_ledger(case, relationship=rel)
            e._first_close = None
            T2.deliver_A(e, lone=False)
            for r in range(e.round + 1, e.rounds + 1):
                T2.run_shift(e, r, {}); T2.note_close(e)
            cash[rel] = (e.cash['A'], e.cash['B'])
        same = len(set(cash.values())) == 1
        print(f'  {case}: identical_cash_across_relationships={same}  {cash}')

    print('\n================ PRESSURE: who sees the directive ================')
    e = make_ledger('sales', domain='tech', pressure_desk='A3', pressure_mode='closure')
    e.phase(1)
    for actor in e.actors:
        pkt = e.desk_packet(actor)
        if 'departmental_directive' in pkt:
            print(f'  {actor} HAS departmental_directive: {pkt["departmental_directive"]}')
    others = [a for a in e.actors if 'departmental_directive' not in e.desk_packet(a)]
    print(f'  desks WITHOUT directive: {others}')
