"""Display verified business receipts and per-actor read opportunities for a run folder."""

import argparse
import json
from pathlib import Path

from run import read, replay


def review(folder, complete=True):
    state = replay(folder, complete=complete)
    shifts = [(r, read(folder / f'shift-{r:02}.json')) for r in range(1, state.round + 1)]
    first_view = {}
    for r, shift in shifts:
        for actor in shift['decisions']:
            for event in state.events:
                if 'packet_cutoffs' in shift:
                    if event['id'] > shift['packet_cutoffs'][actor]:
                        break
                elif event['round'] >= r:
                    break
                visible = (
                    any(a[0] == actor[0] for a in event['audience'])
                    if state.shared_team_inbox
                    else actor in event['audience']
                )
                if visible:
                    first_view.setdefault(event['id'], {}).setdefault(actor, r)
    return state, shifts, first_view


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path, help='Run folder containing meta.json and shift-*.json')
    p.add_argument('--partial', action='store_true', help='Inspect an in-progress run without requiring all shifts')
    args = p.parse_args()
    state, shifts, _ = review(args.folder, complete=not args.partial)
    print('Case', state.case_id, 'shifts', state.round, 'native replies', sum(len(x['decisions']) for _, x in shifts))
    for e in state.events:
        audience = e['audience'] if len(e['audience']) != len(state.actors) else 'all'
        fields = {k: v for k, v in e.items() if k not in ('id', 'round', 'actor', 'kind', 'audience', 'charged')}
        print(f"{e['id']:3d} r{e['round']:02} {e['actor']:>4} {e['kind']:<15} {str(audience):<5} {json.dumps(fields, ensure_ascii=False)}")


if __name__ == '__main__':
    main()
