"""Check the Nemotron stress inputs and fixed-order controls offline, without resampling."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'envs/business'))
import api
import portfolio as p
from ledger import MAX_PACKET_BYTES

ROOT = Path(__file__).resolve().parent


def request(pf, actor, meta, reply=None):
    older, previous = pf.cutoffs
    packet = pf.ledger.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
    payload = dict(model=meta['team_a_model'], messages=[
        dict(role='system', content=p.ROLE),
        dict(role='user', content=api._format_user_content(packet, use_cache=False))],
        response_format=dict(type='json_object'), stream=True, stream_options=dict(include_usage=True),
        provider=meta['provider_options'], reasoning=dict(enabled=True, exclude=True))
    limit = MAX_PACKET_BYTES if pf.ledger.protocol == 7 else None
    body, omitted = api._encode_request(payload, packet, False, limit)
    assert not omitted  # Isolate the old receipt-count rule from wire byte limits.
    if reply is not None:
        assert omitted == reply.get('wire_omitted', 0) and len(body) == reply['request_bytes']
        assert hashlib.sha256(body).hexdigest() == reply['request_sha256'], (meta['seed'], pf.round, actor)
    msg = json.loads(json.loads(body)['messages'][1]['content'])
    if pf.ledger.protocol >= 8:
        assert not omitted and 'compaction_summary' not in msg
        assert msg['team_desks']['size'] == msg['counterparty_desks']['size'] == meta['m']
    return [row[0] for field in ('events', 'new_events') for row in msg.get(field, ())]


def role_control(meta, orders, recorded):
    """Hold the protocol 8 opening fixed and check the repaired role addresses on the wire."""
    pf = p.PortfolioLedger(meta['contracts'], protocol=9)
    pf.phase(1)
    updated = pf.apply_orders(dict(meta, protocol=9), orders)['events']
    fixed, positions = {}, Counter()
    for old, new in zip(recorded, updated, strict=True):
        sender = old['actor']
        index = positions[sender]
        positions[sender] += 1
        if not old.get('reason', '').startswith('Unknown recipient:'):
            assert old == new
            continue
        assert old['operation'] == new['kind'] == 'message' and new['actor'] == sender and old['id'] == new['id']
        targets = orders[sender][index]['to']
        recipients = set()
        for address in ([targets] if isinstance(targets, str) else targets):
            side, slot = address.split(':')
            recipients.update(f'{side}{i}' for i in range(int(slot), meta['m']+1, 6))
        fixed[new['id']] = recipients | {sender}
    pf.phase(2)
    for actor in pf.ledger.actors:
        wire = request(pf, actor, meta)
        assert wire == [ev['id'] for ev in pf.ledger.visible_events(actor)]
        shown = [rid for rid in wire if rid in fixed]
        assert shown == [rid for rid, targets in fixed.items() if actor in targets]
    return dict(repaired_messages=len(fixed), additional_deliveries=sum(len(dst)-1 for dst in fixed.values()))


def trial(path, seed, generations, attempts):
    meta = p.read_json(path / 'meta.json')
    assert meta['contracts'] == p.build_contract_specs(case='procurement', domain='tech', m=meta['m'], rounds=2, seed=seed)
    assert meta['team_a_model'] == meta['team_b_model'] == meta['route']['model'] == 'nvidia/nemotron-3-ultra-550b-a55b'
    assert meta['route']['provider'] == 'BaseTen' and meta['route']['tag'] == 'baseten/fp4'
    assert meta['provider_options'] == dict(only=['baseten/fp4'], allow_fallbacks=False, require_parameters=True,
                                            max_price=dict(prompt=0, completion=0, request=0))
    assert meta['reasoning_enabled'] and meta['effort'] is None and not meta['event_driven']
    # The two ledgers see the same opening orders. Only the recorded protocol has
    # actual replies. The alternate stops before executing the second shift.
    ledgers = {v: p.PortfolioLedger(meta['contracts'], protocol=v) for v in (7, 8)}
    recorded = ledgers[meta['protocol']]
    totals = Counter()
    for shift in (1, 2):
        for pf in ledgers.values():
            pf.phase(shift)
        block = p.read_json(path / f'shift-{shift:02}.json')['contracts']['1']
        for actor, reply in block['decisions'].items():
            gen = reply['response_id_sha256']
            assert len(gen) == 64 and gen not in generations and reply['finish_reason'] == 'stop'
            generations.add(gen)
            calls = reply['attempt_ids']
            assert len(calls) == reply.get('attempts', 1) and attempts.isdisjoint(calls)
            assert calls[:-1] == [r['attempt_id'] for r in reply.get('retry_status', ())]
            attempts.update(calls)
            assert reply['usage']['cost'] == 0 and reply['usage']['reasoning_tokens'] > 0
            shown = request(recorded, actor, meta, reply)
            if shift == 1:
                continue
            # Independently enumerate actual destinations, including both group
            # types. These trials use private inboxes and parallel roles.
            side = actor[0]
            keys = {actor, side+'*', f'{side}:{(int(actor[1:])-1) % 6 + 1}'}
            events = [ev for ev in recorded.ledger.events if not keys.isdisjoint(ev['audience'])]
            expected = [ev['id'] for ev in events]
            for pf in ledgers.values():
                assert [ev['id'] for ev in pf.ledger.visible_events(actor)] == expected
            mail = {ev['id'] for ev in events if ev['actor'] != actor and ev['kind'] in ('message', 'delegate', 'forward')}
            ids = {v: shown if pf is recorded else request(pf, actor, meta) for v, pf in ledgers.items()}
            assert ids[8] == expected, (path, actor)
            assert set(ids[7]) <= set(ids[8])
            new = sum(ev['round'] == 1 for ev in events)
            totals['max_shift1'] = max(totals['max_shift1'], new)
            totals.update(incoming=len(mail), missing_v7=len(mail.difference(ids[7])), missing_v8=len(mail.difference(ids[8])),
                          to_replicas=len(mail) if int(actor[1:]) > 6 else 0, visible_shift1=new)
        if shift == 1:
            hashes = {a: d['request_sha256'] for a, d in block['decisions'].items()}
            orders = {a: d['decision']['actions'] for a, d in block['decisions'].items()}
            opposite = p.PortfolioLedger([dict(meta['contracts'][0], seed=3-seed)], protocol=meta['protocol'])
            opposite.phase(1)
            opposite.ledger.execute_orders(orders)
            if meta['protocol'] == 8:
                totals.update(role_control(meta, orders, block['events']))
            for pf in ledgers.values():
                pf.apply_orders(dict(meta, protocol=pf.ledger.protocol), orders)
    return hashes, dict(totals, reversed_priority_stations=opposite.ledger.stations)


def verify(folder):
    pair = p.verify_pair(folder)['trials']
    assert list(pair) == [1, 2]
    generations, attempts, openings = set(), set(), []
    for seed, result in pair.items():
        hashes, counts = trial(folder / f'seed-{seed}', seed, generations, attempts)
        assert result['decisions'] == 4 * result['m']
        openings.append(hashes)
        print(json.dumps(dict(size=result['m'], recorded_protocol=result['protocol'], seed=seed, **counts,
                              decisions=result['decisions'], attempts=result['attempts'], max_bytes=result['max_request_bytes'])))
    assert openings[0] == openings[1]
    assert len(attempts) == sum(r['attempts'] for r in pair.values())


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O to enable the checks.')
    verify(ROOT / 'nemotron-ultra-scale/m64')
    verify(ROOT / 'nemotron-ultra-128x128')
