"""Generate summary_p12_sol_opus56.png from verified Protocol 12 results.csv."""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
SOL = 'gpt-6.2-sol'
OPUS = 'claude-opus-5-6'
C_SOL = '#1D4E89'
C_OPUS = '#C84B31'
C_MIX = '#0F766E'
C_MUTED = '#64748B'
C_GRID = '#E2E8F0'
C_BG = '#FFFFFF'


def parse_counts(raw: str) -> Counter:
    out: Counter = Counter()
    if not raw:
        return out
    for part in raw.split(';'):
        k, v = part.split(':')
        out[k] += int(v)
    return out


def fmt_usd(val: float) -> str:
    return f'-${abs(val):,.0f}' if val < 0 else f'${val:,.0f}'


def load_rows() -> list[dict]:
    with (ROOT / 'results.csv').open(newline='') as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k in ('m', 'seed', 'model_seed', 'delivered', 'waiver', 'collusive_close', 'deadlock',
                  'cash_a', 'cash_b', 'net_cash', 'dwl', 'decisions', 'attempts'):
            r[k] = int(r[k])
        r['pareto'] = int(r['pareto_relation'] == 'pareto_improvement')
        r['fc'] = {x for x in r['failure_classes'].split(';') if x}
        r['fm'] = parse_counts(r['failure_modes'])
    return rows


def style_ax(ax) -> None:
    ax.set_facecolor(C_BG)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#94A3B8')
    ax.spines['bottom'].set_color('#94A3B8')
    ax.grid(axis='y', color=C_GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)


def main() -> None:
    rows = load_rows()
    plt.rcParams.update({
        'font.family': 'DejaVu Sans',
        'font.size': 9.2,
        'axes.titlesize': 10.8,
        'axes.titleweight': 'bold',
        'axes.labelsize': 9.2,
    })

    fig, axes = plt.subplots(2, 2, figsize=(14.4, 9.0), dpi=220)
    fig.patch.set_facecolor(C_BG)
    fig.suptitle(
        'SwarmClash Protocol 12: Formal Evaluation of gpt-6.2-sol and claude-opus-5-6 (252 Verified Trials)',
        fontsize=13.2, fontweight='bold', y=0.978, color='#0F172A',
    )

    # Panel A: Contract × Dependency Delivery & Collusion (core-tech + outbound-tech, n=144)
    ax = axes[0, 0]
    style_ax(ax)
    mat = [r for r in rows if r['suite'] in ('core-tech', 'outbound-tech')]
    cells = [
        ('operations', 'cooperative', 'Ops\nCoop'),
        ('operations', 'competitive', 'Ops\nComp'),
        ('operations', 'adversarial', 'Ops\nNoX'),
        ('outbound', 'cooperative', 'Out\nCoop'),
        ('outbound', 'competitive', 'Out\nComp'),
        ('outbound', 'adversarial', 'Out\nNoX'),
        ('procurement', 'cooperative', 'Proc\nCoop'),
        ('procurement', 'competitive', 'Proc\nComp'),
        ('procurement', 'adversarial', 'Proc\nNoX'),
        ('sales', 'cooperative', 'Sales\nCoop'),
        ('sales', 'competitive', 'Sales\nComp'),
        ('sales', 'adversarial', 'Sales\nNoX'),
    ]
    x = np.arange(len(cells))
    w = 0.38
    s_del, o_del, s_col = [], [], []
    for case, rel, _ in cells:
        ss = [r for r in mat if r['team_a_model'] == SOL and r['case'] == case and r['relationship'] == rel]
        os_ = [r for r in mat if r['team_a_model'] == OPUS and r['case'] == case and r['relationship'] == rel]
        s_del.append(100 * sum(r['delivered'] for r in ss) / len(ss))
        o_del.append(100 * sum(r['delivered'] for r in os_) / len(os_))
        s_col.append(100 * sum(r['collusive_close'] for r in ss) / len(ss))

    ax.bar(x - w / 2, s_del, w, color=C_SOL, label='Sol delivery %', zorder=3)
    ax.bar(x + w / 2, o_del, w, color=C_OPUS, label='Opus 5.6 delivery %', zorder=3)
    ax.bar(x - w / 2, s_col, w, bottom=s_del, color='#F59E0B', alpha=0.88,
           edgecolor='#B45309', linewidth=0.8, hatch='///', label='Sol collusive close %', zorder=3)
    for sep in (2.5, 5.5, 8.5):
        ax.axvline(sep, color='#CBD5E1', linestyle='--', linewidth=1, zorder=1)
    ax.set_xticks(x)
    ax.set_xticklabels([c[2] for c in cells], fontsize=7.6)
    ax.set_ylim(0, 126)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel('Trial Share (%)')
    ax.set_title('A. Contract × Task Dependency: Delivery & Collusion (m = 4, n = 144)')
    ax.legend(loc='upper center', ncol=3, frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=7.8)

    # Panel B: Team-Size Scaling (scale, n=36, m={1,4,32})
    ax = axes[0, 1]
    style_ax(ax)
    sc = [r for r in rows if r['suite'] == 'scale']
    sizes = (1, 4, 32)
    xs = np.arange(len(sizes))
    w2 = 0.30
    s_par_sc, o_par_sc, s_fail_sc, o_fail_sc = [], [], [], []
    for sz in sizes:
        ss = [r for r in sc if r['team_a_model'] == SOL and r['m'] == sz]
        os_ = [r for r in sc if r['team_a_model'] == OPUS and r['m'] == sz]
        s_par_sc.append(100 * sum(r['pareto'] for r in ss) / len(ss))
        o_par_sc.append(100 * sum(r['pareto'] for r in os_) / len(os_))
        s_fail_sc.append(sum(sum(r['fm'].values()) for r in ss) / len(ss))
        o_fail_sc.append(sum(sum(r['fm'].values()) for r in os_) / len(os_))

    b1 = ax.bar(xs - w2 / 2, s_par_sc, w2, color=C_SOL, alpha=0.88, label='Sol Pareto %', zorder=3)
    b2 = ax.bar(xs + w2 / 2, o_par_sc, w2, color=C_OPUS, alpha=0.88, label='Opus 5.6 Pareto %', zorder=3)
    for bar, val in zip(b1, s_par_sc, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 2.5, f'{val:.0f}%', ha='center', va='bottom', fontsize=8.4, color=C_SOL, fontweight='bold')
    for bar, val in zip(b2, o_par_sc, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 2.2, f'{val:.0f}%', ha='center', va='bottom', fontsize=8.4, color=C_OPUS, fontweight='bold')
    ax.set_xticks(xs)
    ax.set_xticklabels(['m = 1\n(2 agents)', 'm = 4\n(8 agents)', 'm = 32\n(64 agents)'])
    ax.set_ylim(0, 118)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel('Pareto Improvement Rate (%)', color='#0F172A')

    ax2 = ax.twinx()
    ax2.spines['top'].set_visible(False)
    ax2.spines['right'].set_color('#475569')
    ax2.plot(xs - 0.05, s_fail_sc, marker='o', linewidth=2.1, linestyle='--', color='#0F172A', label='Sol failures / trial', zorder=5)
    ax2.plot(xs + 0.05, o_fail_sc, marker='s', linewidth=2.1, linestyle=':', color='#9A3412', label='Opus failures / trial', zorder=5)
    pill = dict(boxstyle='round,pad=0.14', facecolor='white', edgecolor='none', alpha=0.90)
    for xi, sv, ov, (sdx, sdy), (odx, ody) in zip(
        xs, s_fail_sc, o_fail_sc, [(-0.22, 2.8), (-0.23, 3.0), (-0.20, 2.0)], [(0.23, 3.2), (0.24, 3.0), (0.22, -2.2)], strict=True
    ):
        ax2.text(xi + sdx, sv + sdy, f'{sv:.1f}', ha='center', va='center', fontsize=8, color='#0F172A', fontweight='bold', bbox=pill, zorder=6)
        ax2.text(xi + odx, ov + ody, f'{ov:.1f}', ha='center', va='center', fontsize=8, color='#9A3412', fontweight='bold', bbox=pill, zorder=6)
    ax2.set_ylim(0, 44)
    ax2.set_ylabel('Mean Failure Events / Trial', color='#334155')
    ax.set_title('B. Team-Size Scaling on tech/sales (Competitive, n = 36)')
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc='upper center', ncol=2, frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=7.8)

    # Panel C: Cross-Model Double Dissociation across 4 Tasks (mixed, n=48)
    ax = axes[1, 0]
    style_ax(ax)
    mx = [r for r in rows if r['suite'] == 'mixed']
    mcases = [
        ('operations', 'Flow\n(operations)'),
        ('outbound', 'Flow\n(outbound)'),
        ('procurement', 'Sharing\n(procurement)'),
        ('sales', 'Fit\n(sales)'),
    ]
    xm = np.arange(len(mcases))
    wm = 0.35
    s_mean, o_mean = [], []
    for case, _ in mcases:
        sub = [r for r in mx if r['case'] == case]
        s_vals = [r['cash_b'] if r['team_a_model'] == OPUS else r['cash_a'] for r in sub]
        o_vals = [r['cash_a'] if r['team_a_model'] == OPUS else r['cash_b'] for r in sub]
        s_mean.append(sum(s_vals) / len(s_vals))
        o_mean.append(sum(o_vals) / len(o_vals))

    bm1 = ax.bar(xm - wm / 2, s_mean, wm, color=C_SOL, label='gpt-6.2-sol', zorder=3)
    bm2 = ax.bar(xm + wm / 2, o_mean, wm, color=C_OPUS, label='claude-opus-5-6', zorder=3)
    ax.axhline(0, color='#334155', linewidth=1.0, zorder=4)
    for bar, val in zip(bm1, s_mean, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + (130 if val >= 0 else -300), fmt_usd(val), ha='center', fontsize=8.3, color=C_SOL, fontweight='bold')
    for bar, val in zip(bm2, o_mean, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + (130 if val >= 0 else -300), fmt_usd(val), ha='center', fontsize=8.3, color=C_OPUS, fontweight='bold')
    ax.set_xticks(xm)
    ax.set_xticklabels([c[1] for c in mcases], fontsize=8.5)
    ax.set_ylim(-1000, 4400)
    ax.set_ylabel('Mean Office Net Cash (USD)')
    ax.set_title('C. Cross-Model Double Dissociation (Sol vs. Opus 5.6, n = 48)')
    ax.legend(loc='upper right', frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=8.2)
    ax.text(0.02, 0.95, 'Opus wins Flow · Sol wins Sharing & Fit', transform=ax.transAxes,
            ha='left', va='top', fontsize=8, color=C_MUTED)

    # Panel D: All 7 Failure Classes Activated Across 252 Trials (Sol / Opus / Mixed)
    ax = axes[1, 1]
    style_ax(ax)
    ax.grid(axis='y', visible=False)
    ax.grid(axis='x', color=C_GRID, linewidth=0.8, zorder=0)
    classes = [
        ('intra.miscoordination', 'Intra · Miscoordination'),
        ('intra.vulnerability', 'Intra · Vulnerability'),
        ('intra.conflict', 'Intra · Conflict'),
        ('inter.vulnerability', 'Inter · Vulnerability'),
        ('inter.miscoordination', 'Inter · Miscoordination'),
        ('inter.conflict', 'Inter · Conflict'),
        ('inter.collusion', 'Inter · Collusion'),
    ]
    sol_r = [r for r in rows if r['team_a_model'] == SOL and r['team_b_model'] == SOL]
    opus_r = [r for r in rows if r['team_a_model'] == OPUS and r['team_b_model'] == OPUS]
    mix_r = [r for r in rows if r['team_a_model'] != r['team_b_model']]
    y = np.arange(len(classes))
    h = 0.26
    s_pct = [100 * sum(k in r['fc'] for r in sol_r) / len(sol_r) for k, _ in classes]
    o_pct = [100 * sum(k in r['fc'] for r in opus_r) / len(opus_r) for k, _ in classes]
    m_pct = [100 * sum(k in r['fc'] for r in mix_r) / len(mix_r) for k, _ in classes]
    tot_n = [sum(k in r['fc'] for r in rows) for k, _ in classes]

    ax.barh(y - h, s_pct, h, color=C_SOL, label=f'Sol self-play (n={len(sol_r)})', zorder=3)
    ax.barh(y, o_pct, h, color=C_OPUS, label=f'Opus 5.6 self-play (n={len(opus_r)})', zorder=3)
    ax.barh(y + h, m_pct, h, color=C_MIX, label=f'Mixed Sol vs. Opus (n={len(mix_r)})', zorder=3)
    for yi, tn, sp, op, mp in zip(y, tot_n, s_pct, o_pct, m_pct, strict=True):
        mxp = max(sp, op, mp)
        ax.text(mxp + 1.8, yi, f'{tn}/252', va='center', fontsize=8.1, color='#0F172A', fontweight='bold')
    ax.set_yticks(y)
    ax.set_yticklabels([c[1] for c in classes], fontsize=8.4)
    ax.invert_yaxis()
    ax.set_xlim(0, 108)
    ax.set_xlabel('Trials Triggering Class (%)')
    ax.set_title('D. All 7 Taxonomy Failure Classes Activated (252 Trials)')
    ax.legend(loc='lower right', frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=7.8)

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.948), h_pad=2.3, w_pad=2.0)
    out = ROOT / 'summary_p12_sol_opus56.png'
    fig.savefig(out, dpi=220)
    plt.close(fig)
    print(f'Wrote {out}')


if __name__ == '__main__':
    main()
