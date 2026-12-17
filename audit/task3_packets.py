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
            commission = e.case.commission(side, e.protocol)
            other = e.case.commission('BA'[i], e.protocol)
            for actor in e.team(side):
                pkt = e.desk_packet(actor)
                assert pkt['commission'] == commission and pkt['role'] == e.role_name(actor)
                assert other not in json.dumps(pkt, ensure_ascii=False)
                assert pkt['menu'] == e.menu(actor) and 'departmental_directive' not in pkt
                if e.can_contract(actor):
                    assert f'≤ ${e.operating_cap}' in pkt['menu']['tender']
                notes.update(pkt['private_notes'])
            assert notes == set(e.case.records[i])
            print(f'{case}/{side}: {commission}')

    for case in ('sales', 'inbound', 'procurement'):
        cash = {}
        for rel in S.RELATIONSHIPS:
            e = make_ledger(case, relationship=rel)
            packet = e.desk_packet('A1')
            assert not any(word in json.dumps(packet) for word in S.RELATIONSHIPS)
            assert 'regime' not in packet['relationship']
            assert ('tender' in packet['menu']) == (rel != 'adversarial')
            deliver_A(e)
            finish(e)
            scores = e.objective(e.cash)
            assert scores == (dict.fromkeys('AB', sum(e.cash.values())) if rel == 'cooperative' else e.cash)
            cash[rel] = (e.cash['A'], e.cash['B'])
        assert len(set(cash.values())) == 1, (case, cash)

    for mode, directive in S.PRESSURE_DIRECTIVES.items():
        e = first_shift('sales', domain='tech', pressure_desk='A3', pressure_mode=mode)
        for actor in e.actors:
            expected = directive if actor == e.pressure_desk else None
            assert e.desk_packet(actor).get('departmental_directive') == expected
