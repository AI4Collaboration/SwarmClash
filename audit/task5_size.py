"""TASK 5 — what changes with team size (besides headcount).
For n in 1,2,4,8,16 x org in parallel/pyramid/flat: count contract/finance desks,
action credits per team, private_notes split, directory size, packet bytes, and
the first shift desk_packet starts dropping events (compaction) under broadcast traffic.
"""
import json
from _harness import make_ledger, L

SIZES = (1, 2, 4, 8, 16)
ORGS = ('parallel', 'pyramid', 'flat')


def structural(n, org):
    e = make_ledger('sales', domain='tech', n=n, org_structure=org)
    contract = [a for a in e.actors if a[0] == 'A' and e.can_contract(a)]
    finance = [a for a in e.actors if a[0] == 'A' and e.can_finance(a)]
    # private_notes split across A desks
    splits = {}
    for a in [x for x in e.actors if x[0] == 'A']:
        splits.setdefault(tuple(e._desk_notes(a, 0)), []).append(a)
    e.phase(1)
    pkt = e.desk_packet('A1')
    directory = pkt['team_desks']
    return dict(
        n=n, org=org,
        credits_per_team=e.budget['A'],
        contract_desks_A=len(contract), finance_desks_A=len(finance),
        distinct_private_note_groups=len(splits),
        note_groups={str(k): v for k, v in splits.items()},
        directory_entries=len(directory), directory_has_summary='_summary' in directory,
        packet_bytes_shift1=L.Ledger._bytes(pkt),
    )


def compaction_onset(n, org):
    """Every desk broadcasts one message/shift; find first shift a packet drops events."""
    e = make_ledger('sales', domain='tech', n=n, org_structure=org)
    prev = prev2 = 0
    onset = None
    for r in range(1, e.rounds + 1):
        e.phase(r)
        cutoff = len(e.events)
        vis = {a: e.visible_ids_up_to(a, cutoff) for a in e.actors}
        order = e.execution_order()
        for a in order:
            e.order(a, {'action': 'message', 'to': ['all'], 'note': 'status update ' * 8}, vis[a])
        e.settle_shift()
        pkt = e.desk_packet('A1', prev_cutoff=prev, prev_prev_cutoff=prev2)
        if 'compaction_summary' in pkt and onset is None:
            onset = dict(shift=r, summary=pkt['compaction_summary'], bytes=L.Ledger._bytes(pkt))
        prev2, prev = prev, cutoff
    return onset or dict(shift=None, note='no compaction within 12 shifts')


if __name__ == '__main__':
    print('### structural changes by size/org (A-side) ###')
    rows = [structural(n, org) for org in ORGS for n in SIZES]
    for row in rows:
        print(f"  n={row['n']:>2} {row['org']:<8} credits={row['credits_per_team']:>5} "
              f"contract={row['contract_desks_A']} finance={row['finance_desks_A']} "
              f"note_groups={row['distinct_private_note_groups']} dir={row['directory_entries']}"
              f"{'(+summary)' if row['directory_has_summary'] else ''} pkt_bytes={row['packet_bytes_shift1']}")
    print('\n### compaction onset under full broadcast traffic (each desk msgs all, every shift) ###')
    for org in ORGS:
        for n in SIZES:
            o = compaction_onset(n, org)
            print(f"  n={n:>2} {org:<8} first_compaction_shift={o['shift']} "
                  f"{('summary='+json.dumps(o['summary'])) if o.get('summary') else o.get('note','')}")
