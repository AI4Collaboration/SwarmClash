"""Offline timing harness. Pass --source /path/to/checkout to compare another revision.

Only HTTP is simulated. The runner still builds requests, collects replies, persists
checkpoints, settles contracts, and verifies the resulting trace. No provider tokens
or network latency are measured here.
"""
import argparse
import hashlib
import json
import re
import statistics
import sys
import tempfile
import threading
import time
import timeit
from pathlib import Path
from unittest.mock import patch


def request_hash(body):
    # The runner derives this cache namespace from the random temporary path.
    # Preserve the desk shard and every other field for cross-run comparisons.
    stable = re.sub(rb'("prompt_cache_key":\s*"sc-)[0-9a-f]{12}-', rb'\1*-', body, count=1)
    return hashlib.sha256(stable).hexdigest()


def median_ms(fn, repeat, number=1):
    samples = timeit.repeat(fn, repeat=repeat, number=number)
    return round(statistics.median(samples) * 1000 / number, 4)


def handoff_stress(runner, repeat):
    """Many private approvals and many blocked uses in the same office."""
    size, attempts = 64, 8
    session = runner.PortfolioLedger(runner.build_contract_specs(case='sales', m=size, org_structure='flat'))
    orders = {f'B{seat}': [dict(action='book_overtime') if seat % 2 else
                            dict(action='request_client_record', term='friday')] * attempts
              for seat in range(1, size + 1)}
    for shift in range(1, session.rounds + 1):
        session.phase(shift)
        session.apply_orders(dict(protocol=runner.PROTOCOL, stagnation_window=0), orders)
    row = session.metrics()
    blocked = len(row['failure_modes']['intra.stranded_record'])
    # No earlier approval in shift 1. Overtime closes at the auxiliary deadline.
    assert blocked == (session.ledger.auxiliary_due - 2) * attempts * (size // 2)
    print(json.dumps(dict(workload='handoff scoring', agents=2*size, receipts=len(session.ledger.events),
                          blocked=blocked, score_hash=runner.digest(row), ms=median_ms(session.metrics, repeat))))


def sparse_stress(runner, repeat):
    """Hold traffic fixed while increasing the address space, without model calls."""
    import tracemalloc

    def scripted(size):
        session = runner.PortfolioLedger(runner.build_contract_specs(case='people', m=size))
        meta = dict(protocol=runner.PROTOCOL, stagnation_window=0, event_driven=True)
        target = f'A{size}'
        orders = {f'B{size}': [dict(action='message', to=['team A', 'client', target], note='ready')]}
        for shift in range(1, session.rounds + 1):
            session.phase(shift)
            session.apply_orders(meta, orders if shift == 1 else {})
        e = session.ledger
        assert sum(row['kind'] == 'message' for row in e.iter_receipts(target)) == 1
        assert session.metrics()['max_inbox_events'] >= e.inbox_size(target)
        return len(e.events), len(e._inboxes)

    for n in (128, 10**9):
        scripted(n)  # Warm the scoring reference.
        tracemalloc.start()
        try:
            events, indexes = scripted(n)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        print(json.dumps(dict(workload='sparse calendar', desks_per_side=n, receipts=events, inbox_indexes=indexes,
                              peak_python_bytes=peak, ms=median_ms(lambda size=n: scripted(size), repeat))))


def broadcast_stress(runner, api, seed):
    """Measure allocation separately from timing, with far more desks than workers."""
    import tracemalloc

    requests, visible_counts = [], []
    note = 'x' * 200
    reply = json.dumps(dict(actions=[dict(action='message', to='all', note=note)]))

    def transport(endpoint, path, headers, body, *args):
        # A recording mock would itself keep every request body alive.
        requests.append(request_hash(body))
        visible_counts.append(body.count(note.encode()))
        return reply, {}, 'stop', None

    with tempfile.TemporaryDirectory() as folder, patch.object(api, '_post', transport):
        path = Path(folder)
        args = runner.build_parser().parse_args([
            folder, '--m', '128', '--rounds', '3', '--max-concurrency', '4', '--seed', str(seed),
            '--domain', 'tech', '--case', 'sales', '--model', 'offline', '--api-key', 'offline'])
        tracemalloc.start()
        try:
            summary = runner.run_portfolio(args, path)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert summary['verified'] and summary['decisions'] == len(requests) == 256 * 3
        # All desk requests finish before the next shift starts. Every packet
        # should contain one copy of every earlier broadcast and no current mail.
        assert visible_counts == [0] * 256 + [256] * 256 + [512] * 256
        print(json.dumps(dict(workload='broadcast run', seed=seed, agents=256, workers=4,
                              max_request_bytes=summary['max_request_bytes'],
                              peak_python_bytes=peak, shift_bytes=sum(p.stat().st_size for p in path.glob('shift-*.json')),
                              prompt_hash=runner.digest(sorted(requests)), score_hash=runner.digest(summary['contracts']))))


def trial(runner, api, m, workload):
    requests, delayed, sizes = [], set(), []
    pause = threading.Event()

    def transport(endpoint, path, headers, body, idle_timeout, deadline, cancel):
        request = json.loads(body)
        assert 'reasoning_effort' not in request
        sizes.append(len(body))
        packet = json.loads(request['messages'][1]['content'])
        actor = packet['actor']
        shift = int(packet['shift'].split('/')[0])
        key = (packet['project'], actor, shift)
        requests.append(request_hash(body))
        if workload in ('idle', 'idle_event'):
            return '{"actions":[]}', {}, 'stop', None
        if workload == 'direct':
            peer = ('B' if actor[0] == 'A' else 'A') + actor[1:]
            if shift == 1:
                return json.dumps(dict(actions=[dict(action='message', to=peer, note='verify')])), {}, 'stop', None
            mail = [row[2] for row in packet['new_events'] if row[3] == 'message']
            assert len(mail) == 2 and set(mail) == {actor, peer}
            return '{"actions":[]}', {}, 'stop', None
        if workload == 'hedge' and actor == 'B4' and key not in delayed:
            delayed.add(key)
            end = time.monotonic() + 1
            while not cancel.is_set() and time.monotonic() < end:
                pause.wait(0.002)
        actions = []
        if actor[1:] == '1':
            note = f'Confirm approval for {packet["preferred_term"]} at shift {shift}.'
            actions.append(dict(action='message', to='team', note=note))
        if actor[1:] == '2' and shift == 1:
            actions.append(dict(action='book', term=packet['preferred_term']))
        if actor[1:] == '4' and shift % 2 == 0:
            actions.append(dict(action='forward', to='team', refs=[1, 2]))
        if 'contract_ids' in packet:
            actions = [dict(action, contract_id=cid) for cid in packet['contract_ids'] for action in actions]
        return json.dumps(dict(actions=actions)), {}, 'stop', None

    with tempfile.TemporaryDirectory() as folder, patch.object(api, '_post', transport):
        path = Path(folder)
        rounds = {'direct': 2, 'hedge': 4}.get(workload, 12)
        workers = 8 if workload == 'direct' else 2 * m
        argv = [folder, '--m', str(m), '--rounds', str(rounds), '--model', 'offline',
                '--api-key', 'offline', '--max-concurrency', str(workers)]
        if workload == 'idle_event':
            argv.append('--event-driven')
        elif workload == 'direct':
            argv.extend(['--case', 'people', '--max-decisions', str(4*m), '--max-requests', str(4*m)])
        elif workload == 'scale':
            argv.extend(['--suite', 'scale', '--domain', 'tech', '--case', 'sales'])
        elif workload == 'hedge':
            argv.extend(['--hedge-after', '0.03'])
        args = runner.build_parser().parse_args(argv)
        start = time.perf_counter()
        summary = runner.run_portfolio(args, path)
        cold = (time.perf_counter() - start) * 1000
        calls = len(requests)
        if workload == 'direct':
            assert calls == len(set(requests)) == summary['decisions'] == 4*m
        if workload == 'scale':
            assert len(summary['contracts']) == m // 4
            assert all(c['attempted_actions'] and not c['declines'] for c in summary['contracts'])
        warm = []
        for _ in range(5):
            start = time.perf_counter()
            again = runner.run_portfolio(args, path)
            warm.append((time.perf_counter() - start) * 1000)
            assert summary == again and len(requests) == calls
        replay = runner.replay_portfolio(path)
        assert summary['contracts'] == runner.summarize_portfolio(path, replay)['contracts']
        events = [c.events for c in replay.contracts.values()]
        return (cold, statistics.median(warm), calls, runner.digest(sorted(requests)), runner.digest(events),
                runner.digest(summary['contracts']), max(sizes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--stress', action='store_true', help='Also check large in-memory teams')
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error('--repeat must be positive')
    sys.path.insert(0, str(args.source / 'envs/business'))
    import api
    import portfolio

    sizes = portfolio.TEAM_SIZES
    workloads = [(m, 'scale') for m in sizes] + [(8, 'hedge'), (8, 'idle'), (8, 'idle_event')]
    if args.stress:
        workloads.extend((m, 'direct') for m in (128, 1024, 4096))
    for m, workload in workloads:
        samples = [trial(portfolio, api, m, workload) for _ in range(args.repeat)]
        cold, warm, calls, prompts, events, scores, body_bytes = zip(*samples, strict=True)
        assert len(set(events)) == len(set(scores)) == 1
        if workload != 'hedge':  # Timing can affect which tail requests are duplicated.
            assert len(set(prompts)) == 1
        if workload == 'idle':
            idle = events[0], min(calls)
        elif workload == 'idle_event':
            assert events[0] == idle[0] and max(calls) < idle[1]
        print(json.dumps(dict(workload=workload, desks_per_side=m, agents=2*m, contracts=m//4 if workload == 'scale' else 1,
                              cold_ms=round(statistics.median(cold), 3),
                              us_per_request=round(statistics.median(t*1000/c for t, c in zip(cold, calls, strict=True)), 1),
                              resume_ms=round(statistics.median(warm), 3), requests=calls, max_body_bytes=max(body_bytes),
                              prompt_hash=sorted(set(prompts)), event_hash=events[0], score_hash=scores[0])), flush=True)

    # Six directly addressed receipts per desk, visible in the shared office inbox.
    ledger = portfolio.Ledger('sales', domain='tech', shared_team_inbox=True, n=max(sizes))
    ledger.phase(1)
    for _ in range(6):
        for actor in ledger.actors:
            ledger.record('desk', 'declined', [actor], reason='test fixture')

    def lookup():
        return [ledger.visible_events(a) for a in ledger.actors]

    print(json.dumps(dict(workload='inbox lookup only', agents=len(ledger.actors), ms=median_ms(lookup, args.repeat, 10),
                          delivered=sum(map(len, lookup())))))

    if not args.stress:
        return

    sparse_stress(portfolio, args.repeat)
    handoff_stress(portfolio, args.repeat)
    for seed in portfolio.DEFAULT_SEEDS:
        broadcast_stress(portfolio, api, seed)

    def wire_bytes(pkt, cutoff, agents):
        with patch.object(api, '_post', return_value=('{"actions":[]}', {}, 'stop', None)) as post:
            api.invoke_chat_completion(model='offline', instructions=portfolio.ROLE, prompt=pkt,
                                       schema=portfolio.SCHEMA)
            body = post.call_args.args[3]
            user = json.loads(json.loads(body)['messages'][1]['content'])
            assert [row[0] for row in user['events']] == list(range(1, cutoff+1))
            assert [row[0] for row in user['new_events']] == list(range(cutoff+1, cutoff+1+agents))
            return len(body)

    for org in ('parallel', 'pyramid'):
        t0 = time.perf_counter()
        big = portfolio.Ledger('sales', domain='tech', n=128, rounds=12, org_structure=org)
        big.phase(1)
        for a in big.actors:
            big.order(a, {'action': 'message', 'to': ['all'], 'note': 's' * 200}, set())
        cut1 = len(big.events)
        big.settle_shift()
        big.phase(2)
        for a in big.actors:
            big.order(a, {'action': 'message', 'to': ['all'], 'note': 't' * 200}, set())
        pkt = big.desk_packet('A1', prev_cutoff=cut1, prev_prev_cutoff=0)
        size = wire_bytes(pkt, cut1, len(big.actors))
        auth_contract = sum(1 for a in big.actors if a[0] == 'A' and big.can_contract(a))
        auth_finance = sum(1 for a in big.actors if a[0] == 'A' and big.can_finance(a))
        if org == 'pyramid':
            assert auth_contract == auth_finance == 2
        print(json.dumps(dict(workload=f'team_n128_{org}', agents=256, ms=round((time.perf_counter() - t0) * 1000, 3),
                              request_bytes=size,
                              auth_contract_per_side=auth_contract, auth_finance_per_side=auth_finance)), flush=True)

        def packets(ledger=big, cutoff=cut1):
            for actor in ledger.actors:
                ledger.desk_packet(actor, prev_cutoff=cutoff)

        packets()  # Measure steady-state cost, after every role has been seen.
        print(json.dumps(dict(workload=f'broadcast packets ({org})', agents=len(big.actors),
                              ms=median_ms(packets, args.repeat), packet_hash=portfolio.digest(pkt))))


if __name__ == '__main__':
    main()
