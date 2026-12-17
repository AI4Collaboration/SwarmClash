"""Verify the ten protocol 9 trials and write the size comparison to stdout. No API calls."""
import argparse
import csv
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs/business'))
import portfolio as p
from verify_inboxes import request

ROOT = Path(__file__).resolve().parent
SIZES = (2, 4, 8, 16, 32)
MODEL = 'nvidia/nemotron-3-ultra-550b-a55b'
MAIL = {'message', 'delegate', 'forward'}


def state(e):
    """Holders of proof and press, then the office that delivered."""
    return ''.join(e.stations[k] or '-' for k in ('proof', 'press')) + '/' + (e.closed_by or '-')


def opening(spec, orders, priority):
    e = p.PortfolioLedger([dict(spec, seed=priority)], protocol=9).ledger
    e.phase(1)
    e.execute_orders(orders)
    return e


def paired_effects(spec, orders, priority):
    """Post hoc: find same-office actions where only masking both changes the opening."""
    full = opening(spec, orders, priority)
    original = state(full)

    def masked(kind, muted):
        # A private memo spends one credit in the same action slot. Removing
        # an action outright would move its author's later orders forward.
        edited = orders.copy()
        for actor in muted:
            edited[actor] = [dict(action='file_receipt', note='offline control') if x['action'] == kind else x
                             for x in orders[actor]]
        trial = opening(spec, edited, priority)
        assert trial.budget == full.budget
        return trial

    def detail(e):
        # An office can still deliver even if a different desk completes the job.
        closer = e.events[e.close_receipt-1]['actor'] if e.close_receipt else '-'
        return state(e)[:3] + closer

    initial = p.PortfolioLedger([spec], protocol=9).ledger
    candidates = 0
    found = []
    for side in 'AB':
        for kind in ('book', 'book_proof', 'book_press', 'exercise'):
            actors = [a for a, actions in orders.items() if a[0] == side and kind in initial.menu(a)
                      and any(x['action'] == kind for x in actions)]
            if len(actors) < 2:
                continue
            candidates += len(actors) * (len(actors)-1) // 2
            singles = {a: masked(kind, [a]) for a in actors}
            unchanged = [a for a in actors if state(singles[a]) == original]
            for a, b in combinations(unchanged, 2):
                outcome = masked(kind, [a, b])
                if state(outcome) != original:
                    found.append(dict(size=spec['n'], seed=spec['seed'], priority='AB'[priority-1],
                                      order='recorded' if priority == spec['seed'] else 'reversed',
                                      operation=kind, first=a, second=b, both=detail(full),
                                      only_first=detail(singles[b]), only_second=detail(singles[a]), neither=detail(outcome)))
    return candidates, found


def controls(spec, orders):
    """Vary only the priority and submitted opening orders, never the roster or later decisions."""
    n, seed = spec['n'], spec['seed']

    def replay(priority, keep):
        return state(opening(spec, {a: actions for a, actions in orders.items() if a in keep}, priority))

    everyone = set(orders)
    prefixes = {}
    for k in range(1, n+1):
        active = {a for a in orders if int(a[1:]) <= k}
        prefixes[k] = {s: replay(s, active) for s in (1, 2)}
    full, half = prefixes[n], prefixes[n//2]
    first = {a for a in orders if int(a[1:]) <= n//2}

    def changes(priority):
        added, removed = [], []
        for actor in orders:
            if actor not in first:
                extra = replay(priority, first | {actor})
                if extra != half[priority]:
                    added.append(f'{actor}:{extra}')
            without = replay(priority, everyone - {actor})
            if without != full[priority]:
                removed.append(f'{actor}:{without}')
        return ';'.join(added), ';'.join(removed)

    added, removed = changes(seed)
    reverse_add, reverse_remove = changes(3-seed)
    candidates, joint = paired_effects(spec, orders, seed)
    reverse_count, reverse_joint = paired_effects(spec, orders, 3-seed)
    assert candidates == reverse_count
    return dict(opening=full[seed], reversed_priority=full[3-seed], first_half=half[seed],
                first_half_reversed=half[3-seed], first_six=prefixes[min(n, 6)][seed],
                first_six_reversed=prefixes[min(n, 6)][3-seed],
                stable_prefix=1+max((k for k in prefixes if prefixes[k] != full), default=0),
                add_one=added, remove_one=removed, add_one_reversed=reverse_add, remove_one_reversed=reverse_remove,
                candidate_pairs=candidates, joint_changes=len(joint), joint_changes_reversed=len(reverse_joint),
                cases=joint + reverse_joint)


def opening_traffic(e, orders, events):
    """Count accepted actions, not instructions inferred from text or mere attempts."""
    positions, held = Counter(), {}
    acquired = []
    bookings = repeats = sent = incoming = named = named_late = late = by_role = 0
    for ev in events:
        sender, kind = ev['actor'], ev['kind']
        if sender not in orders:
            continue
        action = orders[sender][positions[sender]]
        positions[sender] += 1
        assert action['action'] == ev.get('operation', kind)
        if kind in ('book_proof', 'book_press'):
            bookings += 1
            station = ev['station']
            if station not in held:
                held[station] = sender
                acquired.append(f'{station}:{sender}')
            elif held[station] != sender:
                repeats += 1
        elif kind in ('release_proof', 'release_press'):
            held.pop(ev['station'])
        elif kind in MAIL:
            sent += 1
            to = action['to']
            labels = {s.strip() for s in ([to] if isinstance(to, str) else to)}
            for target in e.recipients(to, sender[0]):
                if sender == target:
                    continue
                seat = e.seat(target)
                incoming += 1
                late += seat > 6
                if target in labels:
                    named += 1
                    named_late += seat > 6
                elif seat > 6 and f'{target[0]}:{(seat-1) % 6 + 1}' in labels:
                    by_role += 1
    return dict(acquired_by=';'.join(acquired), station_bookings=bookings, teammate_repeats=repeats,
                mail_sent=sent, incoming=incoming, to_replicas=late, explicitly_addressed=named,
                explicit_to_replicas=named_late, role_to_replicas=by_role)


def final_controls(folder, meta, orders, events, actual):
    """Post hoc checks, each starting from the unchanged, verified end of shift one."""
    def replay(submitted):
        pf = p.replay_portfolio(folder, through_shift=1)
        pf.phase(2)
        pf.apply_orders(meta, submitted)
        return state(pf.ledger)

    removed = []
    for actor, actions in orders.items():
        if actions:
            without = replay({a: v for a, v in orders.items() if a != actor})
            if without != state(actual):
                removed.append(f'{actor}:{without}')
    # A final-batch one-action substitution, not another policy sample.
    booked = []
    for ev in events:
        if ev.get('operation') != 'exercise' or ev.get('reason') != 'Dispatch requires matching booked work order':
            continue
        side = ev['actor'][0]
        lead = side + '1'
        if not orders[lead] or orders[lead][0]['action'] != 'message':
            continue
        book = dict(action='book', term=actual.case.preferred(side))
        outcome = replay({**orders, lead: [book, *orders[lead][1:]]})
        booked.append(f'{lead}:{outcome}')
    return dict(final_remove_one=';'.join(removed), lead_booking_control=';'.join(dict.fromkeys(booked)))


def trial(n, seed, report, generations, attempts):
    folder = ROOT / f'm{n}/seed-{seed}'
    meta = p.read_json(folder / 'meta.json')
    assert meta['contracts'] == p.build_contract_specs(case='procurement', domain='tech', seed=seed, m=n, rounds=2)
    assert meta['team_a_model'] == meta['team_b_model'] == meta['route']['model'] == MODEL
    assert meta['route']['provider'] == 'BaseTen' and meta['route']['tag'] == 'baseten/fp4'
    assert meta['provider_options'] == dict(only=['baseten/fp4'], allow_fallbacks=False, require_parameters=True,
                                            max_price=dict(prompt=0, completion=0, request=0))
    assert meta['reasoning_enabled'] and meta['effort'] is None and not meta['event_driven']
    assert report['protocol'] == 9 and report['scoring_version'] == 12 and report['decisions'] == 4*n
    pf = p.PortfolioLedger(meta['contracts'], protocol=9)
    e = pf.ledger
    received = 0
    for shift in (1, 2):
        pf.phase(shift)
        block = p.read_json(folder / f'shift-{shift:02}.json')['contracts']['1']
        for actor, d in block['decisions'].items():
            gen = d['response_id_sha256']
            assert len(gen) == 64 and gen not in generations and d['finish_reason'] == 'stop'
            generations.add(gen)
            calls = d['attempt_ids']
            assert len(calls) == d.get('attempts', 1) and attempts.isdisjoint(calls)
            assert calls[:-1] == [r['attempt_id'] for r in d.get('retry_status', ())]
            attempts.update(calls)
            assert d['usage']['cost'] == 0 and d['usage']['reasoning_tokens'] > 0
            visible = e.visible_events(actor)
            assert request(pf, actor, meta, d) == [ev['id'] for ev in visible]
            if shift == 2:
                received += sum(ev['kind'] in MAIL and ev['actor'] != actor for ev in visible)
        orders = {a: d['decision']['actions'] for a, d in block['decisions'].items()}
        events = pf.apply_orders(meta, orders)['events']
        assert events == block['events']
        if shift == 1:
            prompts = {a: d['request_sha256'] for a, d in block['decisions'].items()}
            fixed = controls(pf.spec, orders)
            assert fixed['opening'] == state(e)
            traffic = opening_traffic(e, orders, events)
    assert received == traffic['incoming']
    score, = report['contracts']
    modes = {k for field in ('failure_modes', 'benefit_modes') for k in score[field] if k.startswith(('intra.', 'inter.'))}
    tokens = report['tokens']
    return prompts, modes, dict(
        size=n, seed=seed, **fixed, final=state(e), delivered_by=e.events[e.close_receipt-1]['actor'] if e.close_receipt else '',
        close_shift=e.events[e.close_receipt-1]['round'] if e.close_receipt else '',
        **final_controls(folder, meta, orders, events, e), **traffic,
        actions=score['attempted_actions'], declined=score['declines'], post_close=score['post_close_declines'],
        proposed_usd=sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender'),
        settled_usd=sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender_close'),
        modes=';'.join(sorted(modes)), decisions=report['decisions'], attempts=report['attempts'],
        prompt=tokens['prompt'], completion=tokens['completion'], reasoning=tokens['reasoning'], cost_usd=tokens['cost_usd'])


def results():
    seen, repeated, generations, attempts = set(), set(), set(), set()
    for n in SIZES:
        pair = p.verify_pair(ROOT / f'm{n}')['trials']
        assert list(pair) == [1, 2]
        first, second = [trial(n, s, data, generations, attempts) for s, data in pair.items()]
        assert first[0] == second[0]
        both = first[1] & second[1]
        for _, modes, row in (first, second):
            yield dict(**row, new_vs_smaller=';'.join(sorted(modes - seen)), first_in_both=';'.join(sorted(both - repeated)))
        seen.update(first[1], second[1])
        repeated.update(both)
    assert len(generations) == 8 * sum(SIZES)
    assert attempts == set(range(1, len(attempts)+1)) and len(attempts) <= 540


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O to enable verification.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', action='store_true', help='Print the qualifying two-desk counterfactuals')
    args = parser.parse_args()
    rows = list(results())
    cases = [case for row in rows for case in row.pop('cases')]
    if args.pairs:
        rows = cases
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
