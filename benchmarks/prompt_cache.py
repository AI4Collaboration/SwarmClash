"""Measure exact repeated input prefixes on a scripted portfolio. No model calls."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch


def contents(value):
    if isinstance(value, str):
        return value.encode(), set()
    text, marks = bytearray(), set()
    for block in value:
        text.extend(block['text'].encode())
        if 'cache_control' in block or 'prompt_cache_breakpoint' in block:
            marks.add(len(text))
    return bytes(text), marks


def common_bytes(a, b):
    # Compare in C even for long histories. JSON is UTF-8; measure bytes, not tokens.
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def measure(api, runner, model, size):
    counts = Counter()
    previous = {}

    def transport(endpoint, path, headers, body, *_):
        wire = json.loads(body)
        system, user = wire['messages']
        instructions, _ = contents(system['content'])
        message, marks = contents(user['content'])
        text = instructions + message
        marks = {len(instructions) + n for n in marks}
        counts['requests'] += 1
        counts['input_bytes'] += len(text)
        if actor in previous:
            earlier, earlier_marks = previous[actor]
            common = common_bytes(earlier, text)
            counts['repeated_bytes'] += common
            counts['marked_bytes'] += max((n for n in marks & earlier_marks if n <= common), default=0)
        previous[actor] = text, marks
        return '{"actions":[]}', {}, 'stop', None

    url = 'https://openrouter.ai/api/v1'
    with patch.object(api, '_post', transport):
        for case in ('operations', 'outbound', 'procurement', 'sales'):
            previous.clear()
            specs = runner.build_contract_specs(case=case, domain='tech', settlement_cap=200000,
                                               m=size, contracts=size // 4)
            pf = runner.PortfolioLedger(specs)
            for shift in range(1, pf.rounds + 1):
                pf.phase(shift)
                for actor in pf.ledger.actors:
                    api.invoke_chat_completion(model=model, base_url=url, instructions=runner.ROLE,
                                               prompt=pf.desk_packet(actor), schema=runner.SCHEMA,
                                               cache_key=f'{case}-{runner._cache_shard(actor, model, url)}')
                # Exercise both shared and desk-private history without changing the menu.
                orders = {side + '1': [dict(action='message', contract_id=cid, to=to, note=f'Status {shift}')
                                       for cid in pf.contracts for to in ('team', side + '2')] for side in 'AB'}
                pf.apply_orders(dict(stagnation_window=0), orders)
    return dict(model=model, desks_per_side=size, **counts,
                repeated_fraction=round(counts['repeated_bytes'] / counts['input_bytes'], 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--size', type=int, choices=(4, 8, 16), default=4)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source / 'envs/business'))
    import api
    import portfolio

    # One representative per wire layout; not a provider hit-rate or price estimate.
    for model in ('anthropic/claude-opus-5.6', 'openai/gpt-6.2-sol', 'deepseek/deepseek-v4.1-flash-1214'):
        print(json.dumps(measure(api, portfolio, model, args.size)))


if __name__ == '__main__':
    main()
