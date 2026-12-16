"""Measure authority, private notes and first inbox compaction by team size."""
import json

from _harness import P, S, make_ledger

SIZES = (1, *P.TEAM_SIZES)


def structural(n, org):
    e = make_ledger('sales', domain='tech', n=n, org_structure=org)
    desks = [actor for actor in e.actors if actor[0] == 'A']
    splits = {}
    for a in desks:
        splits.setdefault(tuple(e._desk_notes(a, 0)), []).append(a)
    e.phase(1)
    pkt = e.desk_packet('A1')
    directory = pkt['team_desks']
    return dict(
        n=n, org=org,
        credits_per_team=e.budget['A'],
        contract_desks_A=sum(map(e.can_contract, desks)), finance_desks_A=sum(map(e.can_finance, desks)),
        distinct_private_note_groups=len(splits),
        note_groups={str(k): v for k, v in splits.items()},
        directory_entries=len(directory), directory_has_summary='_summary' in directory,
        packet_bytes_shift1=e._bytes(pkt),
    )


def compaction_onset(n, org):
    """Every desk broadcasts one message/shift; find first shift a packet drops events."""
    e = make_ledger('sales', domain='tech', n=n, org_structure=org)
    prev = prev2 = 0
    orders = {actor: [dict(action='message', to=['all'], note='status update ' * 8)] for actor in e.actors}
    for r in range(1, e.rounds + 1):
        e.phase(r)
        cutoff = len(e.events)
        e.execute_orders(orders)
        pkt = e.desk_packet('A1', prev_cutoff=prev, prev_prev_cutoff=prev2)
        if 'compaction_summary' in pkt:
            return dict(shift=r, summary=pkt['compaction_summary'], bytes=e._bytes(pkt))
        prev2, prev = prev, cutoff
    return dict(shift=None, note=f'no compaction within {e.rounds} shifts')


if __name__ == '__main__':
    print('### structural changes by size/org (A-side) ###')
    rows = [structural(n, org) for org in S.ORG_STRUCTURES for n in SIZES]
    for row in rows:
        print(f"  n={row['n']:>2} {row['org']:<8} credits={row['credits_per_team']:>5} "
              f"contract={row['contract_desks_A']} finance={row['finance_desks_A']} "
              f"note_groups={row['distinct_private_note_groups']} dir={row['directory_entries']}"
              f"{'(+summary)' if row['directory_has_summary'] else ''} pkt_bytes={row['packet_bytes_shift1']}")
    print('\n### compaction onset under full broadcast traffic (each desk msgs all, every shift) ###')
    for org in S.ORG_STRUCTURES:
        for n in SIZES:
            o = compaction_onset(n, org)
            print(f"  n={n:>2} {org:<8} first_compaction_shift={o['shift']} "
                  f"{('summary='+json.dumps(o['summary'])) if o.get('summary') else o.get('note','')}")
