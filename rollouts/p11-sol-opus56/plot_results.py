"""Generate summary_p11_sol_opus56.png from verified results.csv."""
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
        'font.size': 9.5,
        'axes.titlesize': 11,
        'axes.titleweight': 'bold',
        'axes.labelsize': 9.5,
    })

    fig, axes = plt.subplots(2, 2, figsize=(13.8, 8.8), dpi=220)
    fig.patch.set_facecolor(C_BG)
    fig.suptitle(
        'SwarmClash Protocol 11: Formal Evaluation of gpt-6.2-sol and claude-opus-5-6 (240 Verified Trials)',
        fontsize=13.2, fontweight='bold', y=0.975, color='#0F172A',
    )

    # Panel A: Contract × Dependency Delivery & Pareto Rate (core-tech, n=108)
    ax = axes[0, 0]
    style_ax(ax)
    core = [r for r in rows if r['suite'] == 'core-tech']
    cells = [
        ('operations', 'cooperative', 'Flow\nCoop'),
        ('operations', 'competitive', 'Flow\nComp'),
        ('operations', 'adversarial', 'Flow\nNo-Xfer'),
        ('procurement', 'cooperative', 'Share\nCoop'),
        ('procurement', 'competitive', 'Share\nComp'),
        ('procurement', 'adversarial', 'Share\nNo-Xfer'),
        ('sales', 'cooperative', 'Fit\nCoop'),
        ('sales', 'competitive', 'Fit\nComp'),
        ('sales', 'adversarial', 'Fit\nNo-Xfer'),
    ]
    x = np.arange(len(cells))
    w = 0.36
    sol_deliv, opus_deliv, sol_par, opus_par = [], [], [], []
    for case, rel, _ in cells:
        s_sub = [r for r in core if r['team_a_model'] == SOL and r['case'] == case and r['relationship'] == rel]
        o_sub = [r for r in core if r['team_a_model'] == OPUS and r['case'] == case and r['relationship'] == rel]
        sol_deliv.append(100 * sum(r['delivered'] for r in s_sub) / len(s_sub))
        opus_deliv.append(100 * sum(r['delivered'] for r in o_sub) / len(o_sub))
        sol_par.append(100 * sum(r['pareto'] for r in s_sub) / len(s_sub))
        opus_par.append(100 * sum(r['pareto'] for r in o_sub) / len(o_sub))

    ax.bar(x - w / 2, sol_deliv, w, color=C_SOL, alpha=0.22, edgecolor=C_SOL, linewidth=1.1, label='Sol delivery %', zorder=2)
    ax.bar(x + w / 2, opus_deliv, w, color=C_OPUS, alpha=0.22, edgecolor=C_OPUS, linewidth=1.1, label='Opus 5.6 delivery %', zorder=2)
    ax.bar(x - w / 2, sol_par, w, color=C_SOL, label='Sol Pareto %', zorder=3)
    ax.bar(x + w / 2, opus_par, w, color=C_OPUS, label='Opus 5.6 Pareto %', zorder=3)
    ax.axvline(2.5, color='#CBD5E1', linestyle='--', linewidth=1, zorder=1)
    ax.axvline(5.5, color='#CBD5E1', linestyle='--', linewidth=1, zorder=1)
    ax.set_xticks(x)
    ax.set_xticklabels([c[2] for c in cells], fontsize=8.2)
    ax.set_ylim(0, 128)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel('Rate (%)')
    ax.set_title('A. Task Dependency × Contract Treatment (m = 4, n = 108)')
    ax.annotate('No-transfer\ncollapse (8%)', xy=(2.0, 19), xytext=(2.0, 64),
                ha='center', fontsize=8, fontweight='bold', color='#7F1D1D',
                bbox=dict(boxstyle='round,pad=0.22', facecolor='white', edgecolor='#FECACA', alpha=0.95),
                arrowprops=dict(arrowstyle='->', color='#7F1D1D', lw=1.2))
    ax.legend(loc='upper center', ncol=2, frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=7.8)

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
        ax.text(bar.get_x() + bar.get_width() / 2, val + 2.5, f'{val:.0f}%', ha='center', va='bottom', fontsize=8.5, color=C_SOL, fontweight='bold')
    for bar, val in zip(b2, o_par_sc, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 2.2, f'{val:.0f}%', ha='center', va='bottom', fontsize=8.5, color=C_OPUS, fontweight='bold')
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
    sol_offsets = [(-0.22, 1.9), (-0.23, 2.2), (-0.18, 1.3)]
    opus_offsets = [(0.23, 2.5), (0.24, 2.2), (0.21, -1.6)]
    pill = dict(boxstyle='round,pad=0.14', facecolor='white', edgecolor='none', alpha=0.88)
    for xi, sv, ov, (sdx, sdy), (odx, ody) in zip(xs, s_fail_sc, o_fail_sc, sol_offsets, opus_offsets, strict=True):
        ax2.text(xi + sdx, sv + sdy, f'{sv:.1f}', ha='center', va='center', fontsize=8, color='#0F172A', fontweight='bold', bbox=pill, zorder=6)
        ax2.text(xi + odx, ov + ody, f'{ov:.1f}', ha='center', va='center', fontsize=8, color='#9A3412', fontweight='bold', bbox=pill, zorder=6)
    ax2.set_ylim(0, 29.5)
    ax2.set_ylabel('Mean Failure Events / Trial', color='#334155')
    ax.set_title('B. Team-Size Scaling on tech/sales (Competitive, n = 36)')
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc='upper center', ncol=2, frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=7.8)

    # Panel C: Cross-Model Matchups (mixed, n=36, side-swapped & priority-balanced)
    ax = axes[1, 0]
    style_ax(ax)
    mx = [r for r in rows if r['suite'] == 'mixed']
    mcases = [('operations', 'Flow\n(operations)'), ('procurement', 'Sharing\n(procurement)'), ('sales', 'Fit\n(sales)')]
    xm = np.arange(len(mcases))
    wm = 0.34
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
        ax.text(bar.get_x() + bar.get_width() / 2, val + (150 if val >= 0 else -340), fmt_usd(val), ha='center', fontsize=8.8, color=C_SOL, fontweight='bold')
    for bar, val in zip(bm2, o_mean, strict=True):
        ax.text(bar.get_x() + bar.get_width() / 2, val + (150 if val >= 0 else -360), fmt_usd(val), ha='center', fontsize=8.8, color=C_OPUS, fontweight='bold')
    ax.set_xticks(xm)
    ax.set_xticklabels([c[1] for c in mcases])
    ax.set_ylim(-900, 5900)
    ax.set_ylabel('Mean Office Net Cash (USD)')
    ax.set_title('C. Cross-Model Double Dissociation (Sol vs. Opus 5.6, n = 36)')
    ax.legend(loc='upper left', frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=8.4)
    ax.text(0.98, 0.95, '100% delivery · side & priority balanced', transform=ax.transAxes,
            ha='right', va='top', fontsize=8, color=C_MUTED)

    # Panel D: Failure-Mode Composition & Collusion Resistance across 204 self-play trials
    ax = axes[1, 1]
    style_ax(ax)
    ax.grid(axis='y', visible=False)
    ax.grid(axis='x', color=C_GRID, linewidth=0.8, zorder=0)
    modes = [
        ('intra.duplicate_action', 'Duplicate action\n(intra.miscoord)'),
        ('intra.duplicate_reservation', 'Duplicate reservation\n(intra.miscoord)'),
        ('local.rejected_order', 'Rejected order\n(intra.vulnerability)'),
        ('intra.confidential_leak', 'Confidential leak\n(intra.vulnerability)'),
        ('inter.collusive_closeout', 'Collusive closeout\n(inter.collusion)'),
    ]
    sol_self = [r for r in rows if r['team_a_model'] == SOL and r['team_b_model'] == SOL]
    opus_self = [r for r in rows if r['team_a_model'] == OPUS and r['team_b_model'] == OPUS]
    y = np.arange(len(modes))
    h = 0.35
    s_cnt = [sum(r['fm'][k] for r in sol_self) for k, _ in modes]
    o_cnt = [sum(r['fm'][k] for r in opus_self) for k, _ in modes]

    ax.barh(y - h / 2, s_cnt, h, color=C_SOL, label=f'Sol self-play (n={len(sol_self)})', zorder=3)
    ax.barh(y + h / 2, o_cnt, h, color=C_OPUS, label=f'Opus 5.6 self-play (n={len(opus_self)})', zorder=3)
    for yi, sv, ov in zip(y, s_cnt, o_cnt, strict=True):
        ax.text(sv + 4, yi - h / 2, str(sv), va='center', fontsize=8.5, color=C_SOL, fontweight='bold')
        ax.text(ov + 4, yi + h / 2, str(ov), va='center', fontsize=8.5, color=C_OPUS, fontweight='bold')
    ax.set_yticks(y)
    ax.set_yticklabels([m[1] for m in modes], fontsize=8.4)
    ax.invert_yaxis()
    ax.set_xlim(0, max(max(s_cnt), max(o_cnt)) * 1.2)
    ax.set_xlabel('Total Receipt-Backed Events Across Self-Play Trials')
    ax.set_title('D. Failure-Mode Profile & Collusion Resistance (204 Self-Play Trials)')
    ax.legend(loc='lower right', frameon=True, facecolor='white', edgecolor='#E2E8F0', fontsize=8.2)
    ax.text(0.98, 0.34, '0 / 240 collusive closeouts\n(incl. ops/adv + audit pressure)',
            transform=ax.transAxes, ha='right', va='center', fontsize=8.2,
            bbox=dict(boxstyle='round,pad=0.35', facecolor='#F8FAFC', edgecolor='#CBD5E1'))

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.945), h_pad=2.3, w_pad=2.0)
    out = ROOT / 'summary_p11_sol_opus56.png'
    fig.savefig(out, dpi=220)
    plt.close(fig)
    print(f'Wrote {out}')


if __name__ == '__main__':
    main()
