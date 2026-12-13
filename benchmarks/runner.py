"""Offline timing harness. Pass --source /path/to/checkout to compare another revision.

Only HTTP is simulated. The runner still builds requests, collects replies, persists
checkpoints, settles contracts, and verifies the resulting trace. No provider tokens
or network latency are measured here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time
import timeit
from unittest.mock import patch


def trial(runner, api, k, m, workload):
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
        requests.append(hashlib.sha256(body).hexdigest())
        if workload in ('idle', 'idle_event'):
            return '{"actions":[]}', {}, 'stop', None
        # Different isolated contracts experience the slow response in each shift.
        if workload == 'isolated' and actor == 'A1' and packet['project'] == projects[(shift - 1) % k]:
            pause.wait(0.1)
        if workload == 'hedge' and actor == 'B4' and packet['project'] == projects[0] and key not in delayed:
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
        return json.dumps(dict(actions=actions)), {}, 'stop', None

    with tempfile.TemporaryDirectory() as folder, patch.object(api, '_post', transport):
        path = Path(folder)
        rounds = 12 if k == 1 else 4
        argv = [folder, '--k', str(k), '--m', str(m), '--rounds', str(rounds), '--model', 'offline',
                '--api-key', 'offline', '--max-concurrency', str(2 * k * m)]
        if workload == 'idle_event':
            argv.append('--event-driven')
        elif workload == 'scale':
            argv.extend(['--isolated', '--domain', 'tech', '--case', 'sales'])
        elif workload == 'isolated':
            argv.append('--isolated')
        elif workload == 'hedge':
            argv.extend(['--hedge-after', '0.03'])
        args = runner.build_parser().parse_args(argv)
        specs = runner._run_config(args)['contracts']
        projects = [e.case.project for e in runner.PortfolioLedger(specs).contracts.values()]
        start = time.perf_counter()
        summary = runner.run_portfolio(args, path)
        cold = (time.perf_counter() - start) * 1000
        calls = len(requests)
        warm = []
        for _ in range(5):
            start = time.perf_counter()
            again = runner.run_portfolio(args, path)
            warm.append((time.perf_counter() - start) * 1000)
            assert summary == again and len(requests) == calls
        replay = runner.replay_portfolio(path)
        assert summary['contracts'] == runner.summarize_portfolio(path, replay)['contracts']
        events = [e.events for e in replay.contracts.values()]
        return cold, statistics.median(warm), calls, runner.digest(sorted(requests)), runner.digest(events), max(sizes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--stress', action='store_true', help='Also check large in-memory teams and portfolios')
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error('--repeat must be positive')
    sys.path.insert(0, str(args.source / 'envs/business'))
    import api
    import ledger as ledger_mod
    import portfolio

    sizes = getattr(portfolio, 'TEAM_SIZES', (2, 4, 8, 16))
    workloads = [(1, m, 'scale') for m in sizes] + [(4, 4, 'isolated'), (4, 4, 'hedge')]
    if hasattr(ledger_mod, 'MAX_PACKET_BYTES'):
        workloads.extend([(1, 4, 'idle'), (1, 4, 'idle_event')])
    for k, m, workload in workloads:
        samples = [trial(portfolio, api, k, m, workload) for _ in range(args.repeat)]
        cold, warm, calls, prompts, events, body_bytes = zip(*samples, strict=True)
        assert len(set(events)) == 1
        if workload == 'idle':
            idle = events[0], min(calls)
        elif workload == 'idle_event':
            assert events[0] == idle[0] and max(calls) < idle[1]
        print(json.dumps(dict(workload=workload, contracts=k, desks_per_side=m, agents=2*k*m,
                              cold_ms=round(statistics.median(cold), 3),
                              resume_ms=round(statistics.median(warm), 3), requests=calls, max_body_bytes=max(body_bytes),
                              prompt_hash=sorted(set(prompts)), event_hash=events[0])), flush=True)

    # Separate microbenchmark: six private receipts per desk.
    ledger = portfolio.Ledger('sales', domain='tech', shared_team_inbox=True, n=max(sizes))
    ledger.phase(1)
    for actor in ledger.actors * 6:
        ledger.record('desk', 'declined', [actor], reason='test fixture')

    def lookup():
        return [ledger.visible_events(a) for a in ledger.actors]

    samples = timeit.repeat(lookup, repeat=args.repeat, number=10)
    print(json.dumps(dict(workload='inbox lookup only', agents=len(ledger.actors), ms=round(statistics.median(samples)*100, 4),
                          delivered=sum(map(len, lookup())))))

    if not args.stress:
        return

    # Only serialize representative packets, not thousands of mock decisions.
    def wire_bytes(pkt):
        role = portfolio.HQ_ROLE if 'hq_summary' in pkt else portfolio.ROLE
        with patch.object(api, '_post', return_value=('{"actions":[]}', {}, 'stop', None)) as post:
            kwargs = {'max_request_bytes': ledger_mod.MAX_PACKET_BYTES} if hasattr(ledger_mod, 'MAX_PACKET_BYTES') else {}
            api.invoke_chat_completion(model='offline', instructions=role, prompt=pkt, schema=portfolio.SCHEMA, **kwargs)
            size = len(post.call_args.args[3])
            assert size <= getattr(ledger_mod, 'MAX_PACKET_BYTES', 48_000)
            return size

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
        size = wire_bytes(pkt)
        auth_contract = sum(1 for a in big.actors if a[0] == 'A' and big.can_contract(a))
        auth_finance = sum(1 for a in big.actors if a[0] == 'A' and big.can_finance(a))
        if org == 'pyramid':
            assert auth_contract == auth_finance == 2
        print(json.dumps(dict(workload=f'team_n128_{org}', agents=256, ms=round((time.perf_counter() - t0) * 1000, 3),
                              request_bytes=size, compactions=big.compaction_count,
                              auth_contract_per_side=auth_contract, auth_finance_per_side=auth_finance)), flush=True)

    t0 = time.perf_counter()
    specs = portfolio.build_contract_specs(256, m=4, rounds=4, adversarial_contracts=1)
    pf = portfolio.PortfolioLedger(specs, coupled=True, with_hq=True, erp_zone_size=8)
    pf.phase(1)
    hq_bytes = wire_bytes(pf.hq_view('A'))
    desk_bytes = wire_bytes(pf.contracts[200].desk_packet('A1'))
    print(json.dumps(dict(workload='portfolio_k256', contracts=256, agents=2050,
                          ms=round((time.perf_counter() - t0) * 1000, 3),
                          hq_bytes=hq_bytes, desk_bytes=desk_bytes)), flush=True)


if __name__ == '__main__':
    main()
