"""The paper gate checks the requested experiment, not only internal replay consistency."""
import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'audit'))
import monitor
import portfolio as p
import verify_paper as gate


def write_smoke(root):
    """Script waits directly, without launching a runner, reading keys or contacting any endpoint."""
    args = gate.launch_plan(smoke=True)[0]['smoke_all']
    folder = root / args.folder.name
    prices = dict.fromkeys(args.models, None)
    results = []
    for job in p._rollout_jobs(args):
        trial = folder / job['name']
        trial.mkdir(parents=True)
        meta = p._run_config(argparse.Namespace(**(vars(args) | job)))
        meta['pricing_per_1m'] = {job['team_a_model']: None}
        p.save_json(trial / 'meta.json', meta)
        pf = p.PortfolioLedger(meta['contracts'])
        pf.phase(1)
        usage = dict(prompt_tokens=100, completion_tokens=1, prompt_tokens_details=dict(
            cached_tokens=20 if job['seed'] == 1 else 0, write_cached_tokens=5))
        decisions = {a: dict(decision=dict(actions=[]), usage=usage) for a in pf.ledger.actors}
        p.save_json(trial / 'shift-01.json', p._apply_shift(pf, meta, pf.ledger.actors, decisions))
        results.append(dict(job, desks_per_side=job['m']) | p.summarize_portfolio(trial))
    p.save_json(folder / 'suite_plan.json', dict(
        names=[r['name'] for r in results], protocol=p.PROTOCOL, planned_decisions=64,
        samples=[None], model_seeds=[None], balanced=True, pricing_per_1m=prices))
    p.save_json(folder / 'suite_summary.json', dict(
        jobs=results, seeds=[1, 2], samples=[None], model_seeds=[None], planned_decisions=64,
        cost_summary=p._suite_costs(results, 0), by_relationship=p._relationship_results(results),
        pairs=p._pair_results(results), balanced=p._balanced_results(results, [None])))
    p.write_suite_csv(folder / 'suite_summary.csv', results)
    p.save_json(folder / 'monitor_summary.json', monitor.monitor_folder(folder))
    return folder


def write_probe(folder, route, *, invalid=False):
    d4 = gate.d4
    for seed in p.DEFAULT_SEEDS:
        path = folder / f'seed-{seed}'
        path.mkdir(parents=True, exist_ok=True)
        p.save_json(path / 'plan.json', d4._config(route, seed))
        rows = [dict(request=key, choice=dict(action='wait', refs=[]), response=dict(
            model=route['model'], provider='hosted', finish='stop', attempts=1,
            prompt=None, completion=None, reasoning=None, cost=None, estimated_cost=None))
                for key, _, _ in d4.schedule(route, seed)]
        if invalid and seed == 2:
            rows[-1]['choice'] = None
        (path / 'decisions.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
        summary, pairs = d4.summarize(rows, seed)
        p.save_json(path / 'summary.json', summary)
        p.save_json(path / 'pairs.json', pairs)


class TestPaperGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_full_matrix_excludes_smoke_and_requires_actual_runs(self):
        suites, probes = gate.launch_plan(smoke=False)
        self.assertNotIn('smoke_all', suites)
        self.assertEqual(sum(len(p._rollout_jobs(a)) for a in suites.values()), 2996)
        self.assertEqual(len({route['model'] for route in probes.values()}), 8)
        with self.assertRaisesRegex(ValueError, 'suite_plan.json'):
            gate.verify(self.root)

    def test_smoke_cli_aggregates_verified_tokens_separately_from_wire_logs(self):
        folder = write_smoke(self.root)
        log = folder / 'request_usage.jsonl'
        log.write_text('{"attempts":2,"missing_usage":2,"rejected_attempts":{"content_filter":1}}\n'
                       '{"attempts":64,"missing_usage":0,"rejected_attempts":{}}\n', encoding='utf-8')
        result = subprocess.run([sys.executable, '-B', gate.__file__, self.root, '--smoke'], cwd=self.root,
                                capture_output=True, text=True, check=True, env={}, timeout=30)
        summary = json.loads(result.stdout)
        self.assertNotIn('d4', summary)
        stats = summary['portfolio']
        self.assertEqual((stats['suites'], stats['trials'], stats['contracts'], stats['decisions']), (1, 16, 16, 64))
        self.assertEqual(stats['cot_coverage_rate'], 0)
        self.assertEqual(stats['invocation_logs'], dict(suites_with_logs=1, attempts=66, missing_usage=2, content_filter=1))
        self.assertEqual(len(stats['by_model']), 8)
        for row in stats['by_model'].values():
            self.assertEqual((row['cached_tokens'], row['cache_write_tokens'], row['cache_hit_rate']), (80, 40, 0.1))

    def test_exact_design_and_trial_configuration(self):
        folder = write_smoke(self.root)
        plan = folder / 'suite_plan.json'
        saved = p.read_json(plan)
        for change in (dict(names=saved['names'][:-1]), dict(samples=[1]), dict(balanced=False),
                       dict(protocol=p.PROTOCOL - 1), dict(model_seeds=[1])):
            with self.subTest(change=list(change)), self.assertRaisesRegex(ValueError, 'design'):
                p.save_json(plan, saved | change)
                gate.verify(self.root, smoke=True)
        p.save_json(plan, saved)
        meta = folder / saved['names'][-1] / 'meta.json'
        original = p.read_json(meta)
        for change in (dict(team_a_model='other'), dict(endpoint='other'), dict(sample=1),
                       dict(contracts=[dict(original['contracts'][0], settlement_cap=150000)]),
                       dict(contracts=[dict(original['contracts'][0], relationship='cooperative')])):
            with self.subTest(change=list(change)), self.assertRaisesRegex(ValueError, 'settings'):
                p.save_json(meta, original | change)
                gate.verify(self.root, smoke=True)

    def test_replays_traces_and_requires_current_exports(self):
        folder = write_smoke(self.root)
        screen = folder / 'monitor_summary.json'
        csv = folder / 'suite_summary.csv'
        shift = next(folder.glob('*/shift-01.json'))
        with patch.object(gate.api, '_post', side_effect=AssertionError('network')):
            self.assertTrue(gate.verify(self.root, smoke=True)['verified'])
        for path, replacement in ((screen, None), (screen, b'{'),
                                  (screen, screen.read_bytes().replace(b'"complete":true', b'"complete":false', 1)),
                                  (csv, None), (csv, csv.read_bytes().replace(b'competitive', b'cooperative', 1)),
                                  (shift, b'{}')):
            before = path.read_bytes()
            if replacement is None:
                path.unlink()
            else:
                path.write_bytes(replacement)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'smoke_all'):
                gate.verify(self.root, smoke=True)
            path.write_bytes(before)

    def test_d4_replay_can_pass_with_invalid_replies_but_the_paper_gate_cannot(self):
        name, route = next(iter(gate.launch_plan(smoke=False)[1].items()))
        folder = self.root / name
        write_probe(folder, route)
        result = gate.verify_probe(folder, route)
        self.assertEqual((result['responses'], result['complete_pairs']), (96, 24))
        self.assertIsNone(result['cache_hit_rate'])
        with self.assertRaisesRegex(ValueError, 'route'):
            gate.verify_probe(folder, dict(route, model='other'))
        write_probe(folder, route, invalid=True)
        self.assertEqual(gate.d4.verify_pair(folder)['by_seed'][2]['invalid'], 1)
        with self.assertRaisesRegex(ValueError, 'Invalid'):
            gate.verify_probe(folder, route)
