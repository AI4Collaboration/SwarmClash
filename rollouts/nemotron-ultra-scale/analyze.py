"""Replay the six size pairs offline and write per-trial measurements to stdout."""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'envs/business'))
import api
import portfolio as p
from ledger import CHATTER_KINDS, MAX_SHIFT_EVENTS

ROOT = Path(__file__).resolve().parent
SIZES = (2, 4, 8, 16, 32, 64)
PROTOCOL = 7  # Reconstruct the inputs actually sampled, not the current observation policy.
MODEL = 'nvidia/nemotron-3-ultra-550b-a55b'
MAIL = ('message', 'delegate', 'forward')


def folder(size):
    return ROOT.parent / 'nemotron-ultra-16x16' if size == 16 else ROOT / f'm{size}'


def check(condition, context):
    if not condition:
        raise ValueError(f'Invalid scale record: {context}')


def packet_ids(packet, reply, meta):
    """Rebuild the exact HTTP body; measure visibility after both types of trimming."""
    payload = dict(model=MODEL, messages=[
        dict(role='system', content=p.ROLE),
        dict(role='user', content=api._format_user_content(packet, use_cache=False))],
        response_format=dict(type='json_object'), stream=True, stream_options=dict(include_usage=True),
        provider=meta['provider_options'], reasoning=dict(enabled=True, exclude=True))
    body, omitted = api._encode_request(payload, packet, False, meta['max_request_bytes'])
    check(len(body) == reply['request_bytes'] and omitted == reply.get('wire_omitted', 0)
          and hashlib.sha256(body).hexdigest() == reply['request_sha256'], packet['actor'])
    message = json.loads(payload['messages'][1]['content'])
    return {row[0] for row in message['new_events']}


def opening(spec, orders, priority, keep, extra=None):
    """Mute high seat numbers in both offices without reassigning roles or changing the roster."""
    pf = p.PortfolioLedger([dict(spec, seed=priority)], protocol=PROTOCOL)
    pf.phase(1)
    e = pf.ledger
    e.execute_orders({a: actions for a, actions in orders.items() if e.seat(a) <= keep or a == extra})
    return status(e)


def status(e):
    return ''.join(e.stations[key] or '-' for key in ('proof', 'press')) + '/' + (e.closed_by or '-')


def prefixes(spec, orders):
    """(A first, B first) at each prefix. Never reuse later replies on changed receipts."""
    return {k: tuple(opening(spec, orders, priority, k) for priority in (1, 2))
            for k in range(1, spec['n'] + 1)}


def controls(spec, orders):
    size, seed = spec['n'], spec['seed']
    states = prefixes(spec, orders)
    last_difference = max((k for k, pair in states.items() if pair != states[size]), default=0)
    actual, alternate = seed - 1, 2 - seed
    half = states[size // 2]
    # Add just one muted desk's orders back to the first half, with the original priority.
    swings = [a for a in orders if int(a[1:]) > size // 2
              and opening(spec, orders, seed, size // 2, a)[-1] != half[actual][-1]]
    pivotal = [a for a in orders
               if opening(spec, {k: v for k, v in orders.items() if k != a}, seed, size)[-1] != states[size][actual][-1]]
    return dict(opening=states[size][actual], reversed_priority=states[size][alternate],
                first_half=half[actual], first_half_reversed=half[alternate],
                single_swings=';'.join(swings), pivotal=';'.join(pivotal), stable_prefix=last_difference + 1)


def deliveries(events, orders, ledger):
    """One edge per actual addressee. Exclude sender copies and whole-office broadcasts."""
    teams = {side: ledger.team(side) for side in 'AB'}
    positions = Counter()
    for ev in events:
        actor = ev['actor']
        if actor not in orders:
            continue
        order = orders[actor][positions[actor]]
        positions[actor] += 1
        check(order['action'] == ev.get('operation', ev['kind']), (actor, ev['id']))
        if ev['kind'] not in MAIL:
            continue
        recipients = ledger.recipients(order['to'], actor[0])
        for target in recipients - {actor}:
            if not teams[target[0]] <= recipients:
                yield actor, target


def station_repeats(events):
    """Successful repeat bookings do not acquire a second station."""
    owners = {}
    repeats = set()
    for ev in events:
        if ev['kind'] in ('book_proof', 'book_press'):
            station, actor = ev['station'], ev['actor']
            if owners.setdefault(station, actor) != actor:
                repeats.add(ev['id'])
        elif ev['kind'] in ('release_proof', 'release_press'):
            owners.pop(ev['station'], None)
    return repeats


def inbox(e, actor, shown, repeats):
    """Compare delivered mail to actual inputs and to a count-only display control."""
    records = [ev for ev in e.visible_events(actor) if ev['round'] == 1]
    incoming = {ev['id'] for ev in records if ev['actor'] != actor and ev['kind'] in MAIL}
    missing = [ev['id'] for ev in records if ev['id'] not in shown]
    # Check that the count limit alone explains the actual omissions. The ledger
    # keeps business receipts first and trims the oldest chatter before newer mail.
    chatter = [ev['id'] for ev in records if ev['kind'] in CHATTER_KINDS]
    excess = max(0, len(records) - MAX_SHIFT_EVENTS)
    check(len(missing) == excess and missing == chatter[:excess] and len(records) == len(shown) + excess, actor)
    freed = sum(ev['id'] in repeats for ev in records)

    def lost_at(limit):
        return len(incoming.intersection(chatter[:max(0, len(records) - limit)]))

    lost = len(incoming - shown)
    lead = e.seat(actor) == 1
    return dict(clipped_desks=int(bool(missing)), omitted_receipts=len(missing), incoming=len(incoming),
                omitted_incoming=lost, lead_incoming=len(incoming) if lead else 0, lead_omitted=lost if lead else 0,
                omitted_if_grouped=lost_at(MAX_SHIFT_EVENTS + freed),
                omitted_at_80=lost_at(80), omitted_at_96=lost_at(96), omitted_at_128=lost_at(128))


def terminal_state(e):
    if e.outcome:
        return f'{e.closed_by} delivered in {e.events[e.close_receipt - 1]["round"]}'
    proof, press = e.stations['proof'], e.stations['press']
    if not proof or not press:
        return 'unreserved station'
    if proof != press:
        return 'split stations'
    if e.booking[proof] != e.case.preferred(proof):
        return 'both stations, no matching order'
    return 'ready, not exercised'


def trial(size, seed, summary, response_ids):
    path = folder(size) / f'seed-{seed}'
    meta = p.read_json(path / 'meta.json')
    spec, = meta['contracts']
    check([spec] == p.build_contract_specs(case='procurement', domain='tech', rounds=2, seed=seed, m=size)
          and meta['team_a_model'] == meta['team_b_model'] == meta['route']['model'] == MODEL
          and meta['route']['provider'] == 'BaseTen' and meta['route']['tag'] == 'baseten/fp4'
          and meta['provider_options'] == dict(only=['baseten/fp4'], allow_fallbacks=False, require_parameters=True,
                                               max_price=dict(prompt=0, completion=0, request=0))
          and meta['reasoning_enabled'] and meta['effort'] is None and not meta['event_driven']
          and summary['decisions'] == 4 * size and summary['protocol'] == PROTOCOL and summary['scoring_version'] == 12, path)
    pf = p.PortfolioLedger([spec], protocol=meta['protocol'])
    e = pf.ledger
    visibility, prior_senders, hashes = Counter(), {}, {}
    repeats = set()
    for r in (1, 2):
        pf.phase(r)
        block = p.read_json(path / f'shift-{r:02}.json')['contracts']['1']
        decisions = block['decisions']
        orders = {a: d['decision']['actions'] for a, d in decisions.items()}
        older, previous = pf.cutoffs
        for actor, reply in decisions.items():
            identity = reply['response_id_sha256']
            check(len(identity) == 64 and identity not in response_ids and reply['finish_reason'] == 'stop'
                  and reply['usage']['cost'] == 0 and reply['usage']['reasoning_tokens'] > 0, (path, actor, r))
            response_ids.add(identity)
            packet = e.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
            shown = packet_ids(packet, reply, meta)
            if r == 1:
                hashes[actor] = reply['request_sha256']
            else:
                prior_senders[actor] = {e.events[i-1]['actor'] for i in shown if e.events[i-1]['kind'] in MAIL}
                visibility.update(inbox(e, actor, shown, repeats))
        events = pf.apply_orders(meta, orders)['events']
        check(events == block['events'], (path, r))
        mail = list(deliveries(events, orders, e))
        if r == 1:
            fixed = controls(spec, orders)
            check(fixed['opening'] == status(e), path)
            repeats = station_repeats(events)
            bookings = sum(ev['kind'] in ('book_proof', 'book_press') for ev in events)
            first_mail = mail
        else:
            second_mail = mail

    internal = [(a, b) for a, b in first_mail if a[0] == b[0]]
    second_to_replicas = [(a, b) for a, b in second_mail if e.seat(b) > 6]
    m, = summary['contracts']
    modes = {k for field in ('failure_modes', 'benefit_modes') for k in m[field] if k.startswith(('intra.', 'inter.'))}
    tokens = summary['tokens']
    return hashes, modes, dict(
        size=size, seed=seed, **fixed, final=terminal_state(e), actions=m['attempted_actions'], declined=m['declines'],
        bookings=bookings, repeat_bookings=len(repeats), first_internal=len(internal),
        internal_to_replicas=sum(e.seat(b) > 6 for _, b in internal), first_mail=len(first_mail),
        first_from_replicas=sum(e.seat(a) > 6 for a, _ in first_mail),
        first_to_replicas=sum(e.seat(b) > 6 for _, b in first_mail), second_mail=len(second_mail),
        second_to_replicas=len(second_to_replicas),
        to_prior_senders=sum(b in prior_senders[a] for a, b in second_to_replicas),
        **visibility, mixed_terms=m['intra_team_contradictions'],
        proposed_usd=sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender'),
        settled_usd=sum(ev['amount'] for ev in e.events if ev['kind'] == 'tender_close'),
        modes=';'.join(sorted(modes)), decisions=summary['decisions'],
        attempts=summary['attempts'], prompt=tokens['prompt'], completion=tokens['completion'],
        reasoning=tokens['reasoning'], cost_usd=tokens['cost_usd'])


def results():
    seen, repeated, response_ids = set(), set(), set()
    for size in SIZES:
        trials = p.verify_pair(folder(size))['trials']
        check(list(trials) == [1, 2], size)
        first, second = [trial(size, seed, report, response_ids) for seed, report in trials.items()]
        check(first[0] == second[0], f'opening prompts at {size}')
        both = first[1] & second[1]
        for _, modes, row in (first, second):
            yield dict(**row, new_vs_smaller=';'.join(sorted(modes - seen)),
                       first_in_both=';'.join(sorted(both - repeated)))
        seen.update(first[1], second[1])
        repeated.update(both)


if __name__ == '__main__':
    rows = list(results())
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
