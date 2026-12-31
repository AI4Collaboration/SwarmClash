"""Check addressing and actual serialized inboxes under sustained group and direct mail."""
import json

from _harness import P, S, make_ledger
from api import _format_user_content


def addressed(e, actor, event):
    """Derive the scripted audience independently of the receipt indexes."""
    if event['kind'] == 'delegate':
        sender = event['actor']
        if e.shared_team_inbox:
            return actor[0] == sender[0]
        return actor in (sender, f'{sender[0]}{e.n}')
    if event['kind'] in ('site_access_permit', 'secondary_crew_reassigned'):
        if actor[0] != event['office']:
            return False
        if e.shared_team_inbox:
            return True
        role = 5 if event['kind'] == 'site_access_permit' and e.n >= 5 else 1
        seat = int(actor[1:])
        return (seat if e.org_structure == 'pyramid' else (seat - 1) % 6 + 1) == role
    return True  # Public notices, payments and the all-desk broadcasts below.


def check(n, org, shared=False):
    e = make_ledger('people', domain='tech', n=n, org_structure=org, shared_team_inbox=shared)
    orders = {a: [dict(action='message', to='all', note='status update ' * 8),
                  dict(action='delegate', to=f'{a[0]}{n}', note='review')] for a in e.actors}
    previous = cutoff = packets = largest = 0
    for r in range(1, e.rounds + 1):
        e.phase(r)
        # Inspect what the runner actually sends, before this shift's orders settle.
        for actor in e.actors:
            pkt = e.desk_packet(actor, prev_cutoff=cutoff, prev_prev_cutoff=previous)
            text = _format_user_content(pkt, use_cache=False)
            msg = json.loads(text)
            assert msg['team_desks']['prefix'] == actor[0]
            assert msg['counterparty_desks']['prefix'] != actor[0]
            for d in (msg['team_desks'], msg['counterparty_desks']):
                roles = e.case.roles['AB'.index(d['prefix'])]
                assert d['size'] == n and d['roles'] == list(roles[:n])
            expected = [ev['id'] for ev in e.events if addressed(e, actor, ev)]
            for field, recent in (('events', False), ('new_events', True)):
                actual = [row[0] for row in msg.get(field, ())]
                assert actual == [rid for rid in expected if (rid > cutoff) == recent], (n, org, shared, r, actor, field)
            assert len(expected) == e.inbox_size(actor)
            largest = max(largest, len(text.encode()))
            packets += 1
        previous, cutoff = cutoff, len(e.events)
        events = e.execute_orders(orders)
        assert not any(ev['kind'] == 'declined' for ev in events)
    team = e.team('A')
    print(f'n={n:2} {org:<8} shared={shared} contract={sum(map(e.can_contract, team))} finance={sum(map(e.can_finance, team))} '
          f'note_groups={len({tuple(e._desk_notes(a, 0)) for a in team})} '
          f'checked_packets={packets} largest_user_bytes={largest} missing_or_extra=0')


if __name__ == '__main__':
    for org in S.ORG_STRUCTURES:
        for n in P.TEAM_SIZES:
            for shared in (False, True):
                check(n, org, shared)
