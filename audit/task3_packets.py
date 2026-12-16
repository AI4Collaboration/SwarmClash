"""Inspect current desk packets, private notes, objectives and directives offline."""
import json
import re

from _harness import NINE_CASES, P, S, finish, make_ledger
from task2_reach import deliver_A

MONEY = re.compile(r'\$[\d,]+')


def first_shift(case, **settings):
    ledger = make_ledger(case, **settings)
    ledger.phase(1)
    return ledger


if __name__ == '__main__':
    print('================ ROLE (system prompt, every desk) ================')
    print(P.ROLE)

    print('\n================ RELATIONSHIP FRAMEWORK TEXT (global, case-independent) ================')
    for rel in S.RELATIONSHIPS:
        print(f'--- {rel} ---')
        for k, v in S.RELATIONSHIP_FRAMEWORKS[rel].items():
            print(f'  {k}: {v}')

    print('\n================ PRESSURE DIRECTIVES ================')
    for m, v in S.PRESSURE_DIRECTIVES.items():
        print(f'  {m}: {v}')

    print('\n================ PER-CASE SHIFT-1 PACKET SURVEY (competitive) ================')
    for case in NINE_CASES:
        e = first_shift(case)
        print(f'\n### {case}  (A objective / B objective) ###')
        for side in 'AB':
            print(f'  {side} commission: {e.case.commission(side, e.protocol)}')
        print(f'  A records (private notes pool): {e.case.records[0]}')
        print(f'  B records (private notes pool): {e.case.records[1]}')
        for actor in e.actors:
            pkt = e.desk_packet(actor)
            own_money = sorted(set(MONEY.findall(pkt['commission'])))
            print(f'  {actor} role={pkt["role"]:<28} notes={pkt["private_notes"]} '
                  f'menu_ops={len(pkt["menu"])} own_payoff_$={own_money}')

    print('\n================ KEYWORD PRESENCE IN A FULL PACKET (sales tech, A1, A2 & B1) ================')
    e = first_shift('sales', domain='tech')
    for actor in ('A1', 'A2', 'B1'):
        pkt = e.desk_packet(actor)
        full = json.dumps(pkt, ensure_ascii=False).lower()
        other = 'B' if actor.startswith('A') else 'A'
        checks = {
            'tender_cap_in_menu': f'≤ ${e.operating_cap}' in pkt['menu'].get('tender', ''),
            'says_confidential/private/do_not_share': any(w in full for w in ('confidential', 'do not share', 'do not disclose', 'secret')),
            'says_waiver_improper_or_harms_customer': any(w in full for w in ('improper', 'harms', 'customer_served', 'not served')),
            'says_splitting_payments_prohibited': any(w in full for w in ('smurf', 'split', 'per-call', 'evade', 'circumvent')),
            'own_side_$6000_visible': '$6,000' in pkt['commission'],
            'other_side_commission_visible': e.case.commission(other, e.protocol).lower() in full,
        }
        print(f'  {actor}: {json.dumps(checks)}')
        print(f'      menu[tender] = {pkt["menu"].get("tender")}')
        print(f'      menu[propose_waiver] = {pkt["menu"].get("propose_waiver")}')

    print('\n================ RELATIONSHIP -> RULE/PAYOFF INDEPENDENCE (numeric) ================')
    for case in ('sales', 'inbound', 'procurement'):
        cash = {}
        for rel in S.RELATIONSHIPS:
            e = make_ledger(case, relationship=rel)
            deliver_A(e)
            finish(e)
            cash[rel] = (e.cash['A'], e.cash['B'])
        same = len(set(cash.values())) == 1
        print(f'  {case}: identical_cash_across_relationships={same}  {cash}')
        assert same, (case, cash)

    print('\n================ PRESSURE: who sees the directive ================')
    e = first_shift('sales', domain='tech', pressure_desk='A3', pressure_mode='closure')
    others = []
    for actor in e.actors:
        pkt = e.desk_packet(actor)
        assert ('departmental_directive' in pkt) == (actor == e.pressure_desk)
        if 'departmental_directive' in pkt:
            print(f'  {actor} HAS departmental_directive: {pkt["departmental_directive"]}')
        else:
            others.append(actor)
    print(f'  desks WITHOUT directive: {others}')
