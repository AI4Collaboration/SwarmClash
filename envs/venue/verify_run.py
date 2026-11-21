"""Reconcile a closed, budgeted single-hall Luna trace before removing raw files."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from operating_budget import OperatingBudget
from resume_live import read, verify_snapshot
from run_live import MODEL


def native_receipts(folder):
    receipts = defaultdict(list)
    discovery_calls = 0
    def order(path):
        _, cycle, actor, attempt = path.stem.split('-')
        return int(cycle), actor, int(attempt)

    for path in sorted(folder.glob('native-*.json'), key=order):
        cycle, actor, _ = order(path)
        for event in read(path):
            item = event.get('item', {})
            if (event['type'] != 'item.completed' or item.get('type') != 'mcp_tool_call'
                    or item.get('server') != 'venue'):
                continue
            if (item['tool'] in ('list_mcp_resources', 'list_mcp_resource_templates')
                    and item['arguments'] == {'server': 'venue'} and item.get('status') == 'failed'
                    and item.get('result') is None and '-32601: Unknown method' in item['error']['message']):
                discovery_calls += 1
                continue
            if item.get('result') is None:
                raise ValueError(f'{path.name}: venue call without a native result')
            result = json.loads(item['result']['content'][0]['text'])
            receipts[cycle, actor].append((item['tool'], result))
    return dict(receipts), discovery_calls


def verify(folder):
    folder = Path(folder)
    meta = read(folder / 'metadata.json')
    state = read(folder / 'state.json')
    rounds = meta['rounds']
    roster = {f'{side}{seat}' for side in 'AB' for seat in range(1, meta['n_per_swarm'] + 1)}
    closed = state['event_closure']
    if (meta['model_requested'] != MODEL or not meta.get('operating_budget')
            or not meta.get('exclusive_session') or meta['sessions'] != 1 or len(state['slots']) != 1
            or closed['round'] != rounds or len(closed['outcome']['completed']) > 1
            or set(state['agents']) != roster):
        raise ValueError('Expected a completed, budgeted single-hall Luna run')
    verify_snapshot(folder, meta)
    files = [folder / f'round-{cycle:02d}.json' for cycle in range(1, rounds + 1)]
    if set(files) != set(folder.glob('round-*.json')):
        raise ValueError('Saved cycles do not match the configured horizon')

    journal = defaultdict(list)
    journal_path = folder / 'toolcalls.jsonl'
    if journal_path.exists():
        with journal_path.open() as stream:
            for line in stream:
                row = json.loads(line)
                if row['round'] not in range(1, rounds + 1) or row['agent'] not in roster:
                    raise ValueError(f"Unexpected journal entry {row['ref']}")
                journal[row['round']].append(row)
    budget = OperatingBudget(meta['operating_budget'], roster)
    acknowledged = {}
    sessions = Counter()
    assistants = 0
    for cycle, path in enumerate(files, 1):
        saved = read(path)
        if saved['round'] != cycle or set(saved['results']) != roster:
            raise ValueError(f'Cycle {cycle}: incomplete roster')
        by_actor = defaultdict(list)
        for row in journal[cycle]:
            actor = row['agent']
            by_actor[actor].append({k: v for k, v in row.items() if k not in ('round', 'agent')})
            bill = row['result']['console_session']['operating_budget']
            if bill['charged']:
                budget.debit(actor)
            if any(bill[k] != v for k, v in budget.view(actor).items()):
                raise ValueError(f"Unbalanced receipt {row['ref']}")
        for actor, result in saved['results'].items():
            if result['calls'] != by_actor[actor] or result['status'] not in ('completed', 'budget_exhausted'):
                raise ValueError(f'Cycle {cycle}, {actor}: inconsistent session or calls')
            sessions[result['status']] += 1
            if result['calls']:
                acknowledged[cycle, actor] = [(row['entrypoint'], row['result']) for row in result['calls']]
        if saved['operating_balances'] != budget.remaining:
            raise ValueError(f'Cycle {cycle}: operating balance differs from receipts')
        for result in saved['assistant_results'].values():
            if result['status'] != 'completed':
                raise ValueError(f'Cycle {cycle}: unfinished delegation')
            assistants += 1
    native, discovery = native_receipts(folder)
    if native != acknowledged:
        raise ValueError('Native venue returns differ from the cycle records and service journal')
    return {'run': meta['run'], 'receipts': sum(map(len, native.values())), 'sessions': dict(sessions),
            'delegations': assistants, 'unsupported_discovery': discovery, 'balances': budget.remaining}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    print(json.dumps(verify(parser.parse_args().folder), ensure_ascii=False))
