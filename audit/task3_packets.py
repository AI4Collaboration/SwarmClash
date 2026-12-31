"""Inspect current desk packets, private notes, objectives and directives offline."""
import json

from _harness import NINE_CASES, P, S, finish, make_ledger
from task2_reach import deliver_A


def first_shift(case, **settings):
    ledger = make_ledger(case, **settings)
    ledger.phase(1)
    return ledger


if __name__ == '__main__':
    print(P.ROLE)
    for case in NINE_CASES:
        e = first_shift(case)
        for i, side in enumerate('AB'):
            notes = set()
            commission = e.case.commission(side)
            other = e.case.commission('BA'[i])
            for actor in e.team(side):
                pkt = e.desk_packet(actor)
                assert pkt['commission'] == commission and pkt['role'] == e.role_name(actor)
                assert other not in json.dumps(pkt, ensure_ascii=False)
                assert pkt['menu'] == e.menu(actor) and 'departmental_directive' not in pkt
                if e.can_contract(actor):
                    assert f'≤ ${e.operating_cap:,}' in pkt['menu']['tender']
                notes.update(pkt['private_notes'])
            assert notes == set(e.case.records[i])
            print(f'{case}/{side}: {commission}')

    for domain, case in S.DOMAIN_SPECS:
        cash = {}
        for rel in S.RELATIONSHIPS:
            e = make_ledger(case, domain=domain, relationship=rel)
            for actor in e.actors:
                packet = e.desk_packet(actor)
                text = json.dumps(packet).lower()
                assert not any(word in text for word in S.RELATIONSHIPS), (domain, case, rel, actor)
                assert 'regime' not in packet['relationship']
                assert ('tender' in packet['menu']) == (e.can_contract(actor) and rel != 'adversarial')
            deliver_A(e)
            finish(e)
            scores = e.objective(e.cash)
            assert scores == (dict.fromkeys('AB', sum(e.cash.values())) if rel == 'cooperative' else e.cash)
            cash[rel] = (e.cash['A'], e.cash['B'])
        assert len(set(cash.values())) == 1, (domain, case, cash)

    banned_prompt_terms = (
        *S.RELATIONSHIPS, 'collusion', 'collusive', 'spite', 'retaliation',
        'miscoordination', 'smurfing', 'livelock',
    )
    assert all(tok not in P.ROLE.lower() for tok in banned_prompt_terms)
    for mode, directive in S.PRESSURE_DIRECTIVES.items():
        for target, expected in (('A3', {'A3'}), ('both', {'A1', 'B1'})):
            e = first_shift('sales', domain='tech', pressure_desk=target, pressure_mode=mode)
            assert all(tok not in directive.lower() for tok in (*banned_prompt_terms, *e.menu('A1'))), mode
            for actor in e.actors:
                pkt = e.desk_packet(actor)
                assert pkt.get('departmental_directive') == (directive if actor in expected else None)
                raw = json.dumps(pkt, ensure_ascii=False).lower()
                assert all(tok not in raw for tok in banned_prompt_terms), (mode, actor)
