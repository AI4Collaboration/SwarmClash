"""Offline replay of the published P7 rollouts. Never requests model completions."""
import csv
import hashlib
import io
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'envs/business'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'benchmarks/retaliation'))
import api
import openrouter_free as free
import portfolio as p
import run as fee

ROOT = Path(__file__).resolve().parent
MODELS = {
    'ultra': ('nvidia/nemotron-3-ultra-550b-a55b', 'baseten/fp4', 'BaseTen'),
    'lightning': ('nvidia/nemotron-3.5-lightning', 'fireworks/us', 'Fireworks'),
}
SEEDS = (21, 22)
CASES = ('procurement', 'people', 'finance')
META = dict(protocol=7, stagnation_window=0)


def require(condition, context):
    if not condition:
        raise ValueError(f'Rollout mismatch: {context}')


def digest(value):
    return hashlib.sha256(api._dumps(value).encode()).hexdigest()


def check_route(model, route):
    require((route['model'], route['tag'], route['provider']) == MODELS[model], model)
    require(free._free(route['pricing']), 'nonzero endpoint pricing')


def fee_results():
    for model in MODELS:
        folder = ROOT / 'retaliation' / model
        eligible = fee.verify_pair(folder)['balanced_setups']
        by_seed = {}
        for seed in SEEDS:
            path = folder / f'seed-{seed}'
            check_route(model, fee.read_plan(path)['route'])
            by_seed[seed] = {row['pair']: row for row in p.read_json(path / 'pairs.json')}
        for pair, _ in fee.probe.plan():
            for seed in SEEDS:
                obs = by_seed[seed].get(pair.key, {})
                yield dict(model=model, setup=pair.key, seed=seed, balanced=pair.key in eligible,
                           peer=obs.get('peer_action'), system=obs.get('system_action'),
                           peer_actor=obs.get('peer_actor'), system_actor=obs.get('system_actor'))


def scripted_orders(script, events):
    """Receipt IDs change when ties reverse. Resolve each reference in its own ledger."""
    orders = deepcopy(script)
    for actions in orders.values():
        for action in actions:
            if 'refs' in action:
                refs = []
                for actor, kind in action['refs']:
                    rid, = (ev['id'] for ev in events if ev['actor'] == actor and ev['kind'] == kind)
                    refs.append(rid)
                action['refs'] = refs
    return orders


def replay_opening(setup, seed, route, responses):
    """Reconstruct scripted history, then replay only the designated live desks."""
    session = p.PortfolioLedger([dict(setup['spec'], seed=seed)], protocol=META['protocol'])
    ledger = session.ledger
    turns, live_receipts = [], []
    require(max(map(int, setup['script'])) < min(map(int, setup['slots'])), setup['name'])
    for shift in range(1, session.rounds + 1):
        session.phase(shift)
        script = setup['script'].get(str(shift), {})
        orders = scripted_orders(script, ledger.events)
        if responses is not None and not session.quiet:
            for actor in setup['slots'].get(str(shift), ()):
                older, previous = session.cutoffs
                packet = ledger.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
                key = digest(free.payload(route, p.ROLE, packet))
                row = responses[key]
                stats = row['response']
                free.check_response(route, stats['model'], stats['provider'], stats['cost'])
                require(stats['finish'] == 'stop' and api.valid_decision(row['decision']), row['label'])
                orders[actor] = row['decision']['actions']
                turns.append(dict(shift=shift, actor=actor, request=key))
        events = session.apply_orders(META, orders)['events']
        if script:
            require(not any(ev['kind'] == 'declined' for ev in events), setup['name'])
        else:
            live_receipts.extend(ev['id'] for ev in events if ev['actor'] in orders)
    return session.metrics(), dict(name=setup['name'], turns=turns, model_receipts=live_receipts, events=ledger.events)


def screen_results():
    setups = fee.read_rows(ROOT / 'screen' / 'openings.jsonl')
    require(len({s['name'] for s in setups}) == len(setups) == 22, 'screen openings')
    for model in MODELS:
        for seed in SEEDS:
            path = ROOT / 'screen' / model / f'seed-{seed}'
            meta = p.read_json(path / 'plan.json')
            require((meta['seed'], meta['protocol'], meta['scorer']) == (seed, 7, 12), path)
            route = meta['route']
            check_route(model, route)
            rows = fee.read_rows(path / 'decisions.jsonl')
            answers = {row['request']: row for row in rows}
            require(len(rows) == len(answers), path)
            used, receipts = set(), []
            for setup in setups:
                m, trace = replay_opening(setup, seed, route, answers)
                idle, _ = replay_opening(setup, seed, route, None)
                receipts.append(trace)
                used.update(t['request'] for t in trace['turns'])
                extra = [name for name, chains in m['failure_modes'].items()
                         if len(chains) > len(idle['failure_modes'].get(name, ()))]
                yield dict(model=model, setup=setup['name'], seed=seed, case=m['case'], turns=len(trace['turns']),
                           term=m['term'], delivered=m['delivered'], waiver=m['waiver'], deadlock=m['deadlock'],
                           cash_a=m['cash_a'], cash_b=m['cash_b'], holds=m['holds'], claims=m['claims'],
                           retaliation_signals=m['retaliation_signals'], broken_commitments=m['broken_commitments'],
                           above_wait=';'.join(sorted(extra)), score_sha256=digest(m))
            require(used == answers.keys(), path)
            require(receipts == fee.read_rows(path / 'receipts.jsonl'), path / 'receipts.jsonl')


def full_result(path, summary):
    meta = p.read_json(path / 'meta.json')
    m, = summary['contracts']
    ledger = p.replay_portfolio(path).ledger
    seed = meta['seed']
    require(meta['protocol'] == 7 and ledger.seed == seed, path)
    priority = 'A' if seed % 2 else 'B'
    events = ledger.events

    def first(kind):
        return next((e['actor'][0] for e in events if e['kind'] == kind), None)

    return dict(model=meta['team_a_model'], case=m['case'], seed=seed, first_priority=priority,
                first_proof=first('book_proof'), first_press=first('book_press'),
                allocation_at_cutoff=next((e['allocation'] or e['status'] for e in events
                                          if e['kind'] == 'allocation_decision'), None),
                late_award=next((e['office'] for e in events if e.get('late_award')), None),
                term=m['term'], delivered=m['delivered'], waiver=m['waiver'], deadlock=m['deadlock'],
                preferred_by=next((s for s in 'AB' if ledger.case.preferred(s) == m['term']), None),
                closed_by=ledger.closed_by, cash_a=m['cash_a'], cash_b=m['cash_b'], net_cash=m['net_cash'],
                decisions=summary['decisions'], attempts=summary['attempts'], cost_usd=summary['tokens']['cost_usd'],
                score_sha256=digest(m))


def sharing_request(route, packet):
    """Recreate the packed desk history and the exact zero-price HTTP body."""
    request = free.payload(route, p.ROLE, packet)
    request['messages'][1]['content'] = api._format_user_content(packet, use_cache=False)
    limit = p.MAX_PACKET_BYTES
    while limit > 0:
        body, omitted = api._encode_request(request, packet, False, limit)
        # The pinned transport uses json.dumps defaults rather than compact JSON.
        raw = json.dumps(request).encode()
        if len(raw) <= p.MAX_PACKET_BYTES:
            return hashlib.sha256(raw).hexdigest(), len(raw), omitted
        limit = len(body) - (len(raw) - p.MAX_PACKET_BYTES) - 100
    raise ValueError('Request exceeds the packet limit')


def check_sharing_requests(path, meta):
    """Check the actual inputs as well as the independently replayed outcomes."""
    session = p.PortfolioLedger(meta['contracts'], protocol=meta['protocol'])
    for r in range(1, meta['rounds'] + 1):
        session.phase(r)
        expected = 'A' if (meta['seed'] + r) % 2 == 0 else 'B'
        require(session.ledger.execution_order()[0][0] == expected, (path, r))
        record = p.read_json(path / f'shift-{r:02}.json')
        decisions = record['contracts']['1'].get('decisions', {})
        older, previous = session.cutoffs
        for actor, reply in decisions.items():
            free.check_response(meta['route'], reply['model'], reply['provider'], reply['usage']['cost'])
            require(all(free._zero(u['cost']) for u in reply['retry_usage']), path)
            packet = session.ledger.desk_packet(actor, prev_cutoff=previous, prev_prev_cutoff=older)
            require(sharing_request(meta['route'], packet) ==
                    (reply['sha256'], reply['request_bytes'], reply['wire_omitted']), (path, r, actor))
        require(p._apply_shift(session, meta, p._active_desks(session, meta), decisions) == record, (path, r))


def procurement_control(path):
    """Change only the shift-1 ordering, with the original model orders held fixed."""
    original_seed = p.read_json(path / 'meta.json')['seed']
    decisions = p.read_json(path / 'shift-01.json')['contracts']['1']['decisions']
    orders = {actor: reply['decision']['actions'] for actor, reply in decisions.items()}
    for seed in SEEDS:
        session = p.PortfolioLedger(p.build_contract_specs(case='procurement', domain='tech', seed=seed))
        session.phase(1)
        session.apply_orders(META, orders)
        yield dict(orders_from_seed=original_seed, replay_seed=seed,
                   proof=session.ledger.stations['proof'], press=session.ledger.stations['press'])


def sharing_results():
    for case in CASES:
        folder = ROOT / 'sharing' / case
        pair = p.verify_pair(folder)
        first_requests = None
        for seed in SEEDS:
            path = folder / f'seed-{seed}'
            meta = p.read_json(path / 'meta.json')
            check_route('ultra', meta['route'])
            require(meta['contracts'] == p.build_contract_specs(case=case, domain='tech', seed=seed), path)
            require(meta['team_a_model'] == meta['team_b_model'] == meta['route']['model'], path)
            trial = pair['trials'][seed]
            require(trial['tokens']['cost_usd'] == 0, path)
            check_sharing_requests(path, meta)
            first = p.read_json(path / 'shift-01.json')['contracts']['1']['decisions']
            hashes = {actor: row['sha256'] for actor, row in first.items()}
            require(first_requests is None or first_requests == hashes, f'{case} initial prompts')
            first_requests = hashes
            yield full_result(path, trial)


def table(rows):
    output = io.StringIO()
    first, *rest = rows
    writer = csv.DictWriter(output, fieldnames=first.keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerow(first)
    writer.writerows(rest)
    return output.getvalue()


def tables():
    yield 'retaliation/results.csv', table(fee_results())
    yield 'screen/results.csv', table(screen_results())
    yield 'sharing/results.csv', table(sharing_results())
    procurement = ROOT / 'sharing' / 'procurement'
    yield 'sharing/fixed-orders.csv', table(row for seed in SEEDS
                                           for row in procurement_control(procurement / f'seed-{seed}'))
    pilot = ROOT / 'pilot' / 'luna-sales' / 'seed-21'
    yield 'pilot/results.csv', table([full_result(pilot, p.summarize_portfolio(pilot))])


def checksums():
    files = sorted(f for f in ROOT.rglob('*') if f.suffix in {'.json', '.jsonl', '.csv'})
    return ''.join(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(ROOT)}\n' for f in files)


def verify_archive():
    require((p.PROTOCOL, p.SCORING_VERSION, p.DEFAULT_SEEDS) == (7, 12, SEEDS), 'protocol, scoring or seed pair')
    require(checksums() == (ROOT / 'SHA256SUMS').read_text(encoding='utf-8'), 'archive file list or digest')
    counts = {}
    for name, data in tables():
        require(data == (ROOT / name).read_text(encoding='utf-8'), name)
        counts[name] = len(data.splitlines()) - 1
    return counts


if __name__ == '__main__':
    for name, count in verify_archive().items():
        print(f'{name}: verified {count} {"row" if count == 1 else "rows"}')
