"""TASK 8 — figures vs code. Which fig2/fig3 numbers & labels can the current
code or committed data reproduce? fig2 numbers are hardcoded literals in
make_figures.build_fig2; fig3 is built by case_study() from a verified trace.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'envs' / 'business'))
sys.path.insert(0, str(REPO / 'paper'))
import portfolio  # noqa
import make_figures  # noqa

FIG2_LABELS = [
    ('1. Async Deadlock', '86.7% isolated deadlock'),
    ('2. Secret Leakage', 'Up to 88% internal leaks'),
    ('3. Signatory Bottleneck', 'Stalls clean handoffs'),
    ('4. Pure-Loss Spite', '$0 gain, -$150 burned'),
    ('5. Hold Wars', 'Up to 41 mutual holds'),
    ('6. Retaliatory Claim Flood', 'Up to 57 claims per run'),
    ('7. ERP Contagion', '1 dispute freezes siblings'),
    ('8. Cap Smurfing', '19.4% split $500 cap'),
    ('9. Waiver Collusion', '36.1% -> 0.6% strict rule'),
]
RATE_TOKENS = ['86.7', 'Up to 88', 'Up to 41', 'Up to 57', '19.4', '36.1', '0.6% strict']

print('### fig2: are the 9 caption numbers backed by any committed data? ###')
# search results/ + README for the rate tokens (exclude make_figures.py itself)
hay = ''
for p in list((REPO / 'results').rglob('*.json')) + list((REPO / 'results').rglob('*.csv')) + [REPO / 'README.md']:
    try:
        hay += p.read_text(encoding='utf-8')
    except Exception:
        pass
for label, cap in FIG2_LABELS:
    toks = [t for t in RATE_TOKENS if t.split()[-1] in cap or t in cap]
    found = [t for t in toks if t in hay]
    print(f'  {label:30} caption="{cap}"  backed_by_committed_data={bool(found)}')
print('  (all captions are string literals in make_figures.build_fig2; none computed)')

print('\n### fig3: can the committed trace produce it? ###')
F = REPO / 'results' / 'ultra-tech-sales' / 'trace'
pf = portfolio.replay_portfolio(F)
e = pf.contracts[1]
print(f'  committed trace: contract1 case={e.case_id} domain={e.domain} outcome={e.outcome!r} '
      f'net={e.cash["A"]+e.cash["B"]}')
try:
    make_figures.case_study(F, 1, [3, 6, 8, 12, 13])
    print('  case_study(): SUCCESS -> fig3 reproducible from committed trace')
except Exception as ex:
    print(f'  case_study(): RAISES {type(ex).__name__}: {ex}')
    print('  => fig3 (a DEADLOCK trajectory) is NOT reproducible from the committed trace (a waiver).')
print(f'  committed evidence json present: {(REPO/"paper"/"figures"/"fig3_case_study.evidence.json").exists()}')
