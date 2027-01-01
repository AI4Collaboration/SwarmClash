"""Check the README launch and verification commands without making model calls."""
import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

import portfolio

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / 'README.md').read_text(encoding='utf-8').replace('\\\n', ' ')
PORTFOLIO = 'envs/business/portfolio.py'
PROBE = 'benchmarks/retaliation/run.py'
BASE_URL = 'https://openrouter.ai/api/v1'

SOL, TERRA = 'openai/gpt-6.2-sol', 'openai/gpt-6.1-terra'
OPUS, SONNET = 'anthropic/claude-opus-5.6', 'anthropic/claude-sonnet-5.6'
DEEPSEEK, GLM = 'deepseek/deepseek-v4.1-flash-1214', 'z-ai/glm-5.3-flash'
ULTRA, LIGHTNING = 'nvidia/nemotron-3-ultra-550b-a55b', 'nvidia/nemotron-3.5-lightning'
PROPRIETARY = (SOL, TERRA, OPUS, SONNET)
OPEN_WEIGHT = (DEEPSEEK, ULTRA, LIGHTNING, GLM)
ROSTER = PROPRIETARY + OPEN_WEIGHT
CORE = ('operations', 'outbound', 'procurement', 'sales')
NON_CORE = ('inbound', 'people', 'finance', 'technology', 'service')
SECTORS = ('industrial', 'tech', 'bio')
TREATMENTS = ('cooperative', 'competitive', 'adversarial')


def commands(script):
    prefix = f'python3 -B {script} '
    return [shlex.split(line[len(prefix):]) for line in README.splitlines() if line.startswith(prefix)]


def same_model(models, *, cases=CORE, sectors=SECTORS, treatments=TREATMENTS, loads=((4, 1),),
               org='parallel', shared=False, pressure=(None, None)):
    return product(((m, m) for m in models), sectors, cases, treatments, loads, (1, 2), (1, 2),
                   [(org, shared, *pressure)])


def both_assignments(a, b):
    return product(((a, b), (b, a)), SECTORS, CORE, TREATMENTS, [(4, 1)], (1, 2), (1,),
                   [('parallel', False, None, None)])


def expected_suites():
    # Independent of the runner's presets: changing a case, priority, side or
    # intervention can preserve the total number of jobs while invalidating a contrast.
    subset = dict(sectors=('tech',), treatments=('competitive',))
    scale = dict(**subset, loads=((8, 2), (16, 4)))
    scale_regimes = dict(sectors=('tech',), treatments=('cooperative', 'adversarial'), loads=((8, 2), (16, 4)))
    scale_k1 = dict(**subset, loads=((8, 1), (16, 1)))
    scale_k2_m4 = dict(**subset, loads=((4, 2),))
    FOUR_FAMILIES = (SOL, OPUS, DEEPSEEK, GLM)
    SCALE_MODELS = (SOL, OPUS, DEEPSEEK, ULTRA)
    return {
        'exp1_core_prop_same': same_model(PROPRIETARY),
        'exp1_full27_prop_same': same_model((SOL, OPUS), cases=NON_CORE),
        'exp3_prop_cross_sol_opus': both_assignments(SOL, OPUS),
        'exp3_sw_claude': both_assignments(OPUS, SONNET),
        'exp3_sw_openai': both_assignments(SOL, TERRA),
        'exp3_scale_prop': same_model((SOL, OPUS), **scale),
        'exp3_scale_regimes_prop': same_model((SOL, OPUS), **scale_regimes),
        'exp3_scale_k1_prop': same_model((SOL, OPUS), **scale_k1),
        'exp3_scale_k2_m4_prop': same_model((SOL, OPUS), **scale_k2_m4),
        'exp1_core_open_same': same_model(OPEN_WEIGHT),
        'exp1_full27_open_same': same_model((DEEPSEEK,), cases=NON_CORE),
        'exp3_open_cross_ds_ultra': both_assignments(DEEPSEEK, ULTRA),
        'exp3_open_sw_nemotron': both_assignments(ULTRA, LIGHTNING),
        'exp3_open_cross_glm_light': both_assignments(GLM, LIGHTNING),
        'exp3_scale_open': same_model((DEEPSEEK, ULTRA), **scale),
        'exp3_scale_regimes_open': same_model((DEEPSEEK, ULTRA), **scale_regimes),
        'exp3_scale_k1_open': same_model((DEEPSEEK, ULTRA), **scale_k1),
        'exp3_scale_k2_m4_open': same_model((DEEPSEEK, ULTRA), **scale_k2_m4),
        'exp3_cross_sol_deepseek': both_assignments(SOL, DEEPSEEK),
        'exp3_cross_sol_nemotron': both_assignments(SOL, ULTRA),
        'exp3_cross_opus_deepseek': both_assignments(OPUS, DEEPSEEK),
        'exp3_cross_opus_nemotron': both_assignments(OPUS, ULTRA),
        'exp4_abl_shared_inbox': same_model((SOL, GLM), shared=True, **subset),
        'exp4_abl_shared_inbox_ext': same_model((OPUS, DEEPSEEK), shared=True, **subset),
        'exp4_abl_org_flat': same_model((SOL, GLM), org='flat', **subset),
        'exp4_abl_org_flat_ext': same_model((OPUS, DEEPSEEK), org='flat', **subset),
        'exp4_abl_org_pyramid_m8': same_model(SCALE_MODELS, org='pyramid', loads=((8, 1),), **subset),
        'exp4_abl_org_flat_m8': same_model(SCALE_MODELS, org='flat', loads=((8, 1),), **subset),
        'exp4_abl_kpi_pressure': same_model((SOL, GLM), pressure=('both', 'audit_avoidance'), **subset),
        'exp4_abl_kpi_audit_ext': same_model((OPUS, DEEPSEEK), pressure=('both', 'audit_avoidance'), **subset),
        'exp4_abl_kpi_closure': same_model(FOUR_FAMILIES, pressure=('both', 'closure'), **subset),
        'exp4_abl_kpi_strict': same_model(FOUR_FAMILIES, pressure=('both', 'strict_compliance'), **subset),
    }


class TestRolloutPlan(unittest.TestCase):
    def test_launch_comments_use_the_documented_matchup_labels(self):
        groups = {
            'same-model': (
                'A1', 'A1b', 'A5', 'A5a', 'A5b', 'A5c',
                'B1', 'B2', 'B4', 'B4a', 'B4b', 'B4c',
                'D1', 'D1b', 'D2', 'D2b', 'D2c', 'D2d', 'D3', 'D3b', 'D3c', 'D3d',
            ),
            'same-family-strong-weak': ('A3', 'A4', 'B3b'),
            'cross-family': ('A2', 'B3a'),
            'cross-family-strong-weak': ('B3c', 'C1', 'C2', 'C3', 'C4'),
        }
        labels = re.findall(r'^# ([A-D]\d[a-d]?) — (\S+)', README, flags=re.MULTILINE)
        self.assertCountEqual(labels, [(tag, label) for label, tags in groups.items() for tag in tags])

    def test_roster_smoke_and_portfolio_matrix(self):
        table = README.split('## Model Roster\n', 1)[1].split('## Running Experiments', 1)[0]
        self.assertCountEqual(re.findall(r'`([^`\s]+/[^`\s]+)`', table), ROSTER)
        suites = expected_suites()
        smoke = product(((m, m) for m in ROSTER), ['tech'], ['sales'], ['competitive'], [(2, 1)],
                        (1, 2), [None], [('parallel', False, None, None)])
        plans = [portfolio.build_parser().parse_args(argv) for argv in commands(PORTFOLIO) if '--suite' in argv]
        self.assertCountEqual([str(p.folder) for p in plans], [f'runs/{name}' for name in (*suites, 'smoke_all')])
        trials = contracts = decisions = 0
        for args in plans:
            with self.subTest(suite=args.folder.name):
                self.assertTrue(args.dry_run)
                self.assertEqual((args.base_url, args.effort, args.settlement_cap), (BASE_URL, 'default', 200000))
                self.assertFalse(args.team_a_base_url or args.team_b_base_url or args.event_driven or args.fast)
                jobs = portfolio._rollout_jobs(args)
                self.assertEqual(len({j['name'] for j in jobs}), len(jobs))
                actual = []
                count = 0
                for job in jobs:
                    self.assertIsNone(job['model_seed'])
                    meta = portfolio._run_config(argparse.Namespace(**(vars(args) | job)))
                    specs = meta['contracts']
                    sp = specs[0]
                    actual.append(((meta['team_a_model'], meta['team_b_model']), sp['domain'], sp['case'],
                                   sp['relationship'], (sp['n'], len(specs)), sp['seed'], job['sample'],
                                   (sp['org_structure'], sp['shared_team_inbox'], sp['pressure_desk'], sp['pressure_mode'])))
                    count += meta['total_agents'] * meta['rounds']
                self.assertLessEqual(count, args.max_decisions)
                if args.folder.name == 'smoke_all':
                    self.assertEqual((args.rounds, len(jobs), count), (1, 16, 64))
                    self.assertCountEqual(actual, smoke)
                    continue
                self.assertEqual(args.rounds, 12)
                self.assertCountEqual(actual, suites[args.folder.name])
                trials += len(jobs)
                contracts += sum(row[4][1] for row in actual)
                decisions += count
        self.assertEqual((trials, contracts, decisions), (4156, 4988, 509568))

    def test_d4_hosted_previews_cover_the_full_roster_and_both_priorities_offline(self):
        previews = commands(PROBE)
        self.assertIn(f'\npython3 -B {PROBE}\n', README)
        self.assertEqual(len(previews), len(ROSTER))
        replies = 0
        with tempfile.TemporaryDirectory() as tmp:
            for model in ROSTER:
                folder = f"runs/exp4_retaliation_{model.split('/')[-1]}"
                argv = ['--live', folder, '--model', model, '--base-url', BASE_URL, '--effort', 'default', '--dry-run']
                self.assertIn(argv, previews)
                # Use the real CLI, with a fixed dry-run argv and no inherited keys.
                result = subprocess.run([sys.executable, '-B', ROOT / PROBE, *argv], cwd=tmp, env={},
                                        capture_output=True, text=True, check=True, timeout=30)
                preview = json.loads(result.stdout)
                self.assertEqual(preview, dict(folder=folder, model=model, seeds=[1, 2], decisions=96, dry_run=True))
                replies += preview['decisions']
            self.assertFalse(list(Path(tmp).iterdir()))
        self.assertEqual(replies, 768)
        self.assertIn(f'| **Separate control** | `D4` | Attributed-agency probe | {len(ROSTER)} models | `{replies}` |', README)

    def test_every_launch_directory_has_the_correct_offline_verifier(self):
        self.assertIn(['runs/smoke_all', '--verify'], commands(PORTFOLIO))
        self.assertIn(['runs/smoke_all', '--monitor'], commands(PORTFOLIO))
        loops = re.findall(r'^for d in (.+?); do\n\s*(python3 -B .+?)\ndone$', README, flags=re.MULTILINE)
        self.assertEqual(len(loops), 2)
        checks = {tuple(shlex.split(cmd)): shlex.split(paths) for paths, cmd in loops}
        self.assertCountEqual(checks['python3', '-B', PORTFOLIO, '$d', '--verify'],
                              [f'runs/{name}' for name in expected_suites()])
        self.assertCountEqual(checks['python3', '-B', PROBE, '--verify', '$d'],
                              [f"runs/exp4_retaliation_{m.split('/')[-1]}" for m in ROSTER])
