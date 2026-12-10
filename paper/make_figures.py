"""Generate the three publication-grade ICML figures for SwarmClash:
  Fig 1: Main Framework (fig1_framework.{pdf,png})
  Fig 2: Failure Modes Taxonomy (fig2_failure_taxonomy.{pdf,png})
  Fig 3: Key Findings & Emergent Behavior Modes (fig3_key_findings.{pdf,png})
"""

from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

OUT_DIR = Path(__file__).resolve().parent / 'figures'
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Clean old draft figure names if present
for stale in ('fig1_architecture.pdf', 'fig1_architecture.png',
              'fig2_contagion_governance.pdf', 'fig2_contagion_governance.png',
              'fig3_scaling_and_clashes.pdf', 'fig3_scaling_and_clashes.png'):
    p = OUT_DIR / stale
    if p.exists():
        p.unlink()

# Global ICML publication typography & style
plt.rcParams.update({
    'font.family': 'sans-serif',
    'font.sans-serif': ['Inter', 'DejaVu Sans', 'Arial'],
    'mathtext.fontset': 'dejavusans',
    'font.size': 8.0,
    'axes.titlesize': 8.6,
    'axes.titleweight': 'bold',
    'axes.labelsize': 7.8,
    'xtick.labelsize': 7.2,
    'ytick.labelsize': 7.2,
    'legend.fontsize': 7.1,
    'axes.edgecolor': '#334155',
    'axes.linewidth': 0.75,
    'xtick.color': '#334155',
    'ytick.color': '#334155',
    'text.color': '#0F172A',
    'pdf.fonttype': 42,
    'ps.fonttype': 42,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight',
    'savefig.pad_inches': 0.04,
})

# Cohesive, colorblind-safe academic palette
C_ISO  = '#64748B'  # Cool slate (Isolated control)
C_COUP = '#C83E37'  # Deep vermilion (Coupled global ERP contagion)
C_ZONE = '#1F8A70'  # Emerald teal (Zone-4 ERP firewall)
C_HQ   = '#3B62A8'  # Royal indigo (Executive HQ A0/B0)

C_OPUS = '#0F766E'  # Deep teal (Claude Opus 5.5)
C_DS   = '#D97706'  # Warm amber (DeepSeek-v4.1)
C_NEM  = '#6D4C9E'  # Muted violet (Nemotron-550B)
C_GLM  = '#C83E37'  # Vermilion (GLM-5.3)
GRID   = '#E2E8F0'


def rbox(ax, x, y, w, h, fc='#FFFFFF', ec='#334155', lw=0.8, rad=0.6, zorder=2, ls='-'):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f'round,pad=0.0,rounding_size={rad}',
        facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls, zorder=zorder,
    )
    ax.add_patch(p)
    return p


def arrow(ax, p1, p2, color='#475569', lw=0.9, style='-|>', rad=0.0, ls='-', zorder=4, ms=7):
    a = FancyArrowPatch(
        p1, p2,
        arrowstyle=style,
        mutation_scale=ms,
        color=color,
        linewidth=lw,
        linestyle=ls,
        connectionstyle=f'arc3,rad={rad}',
        zorder=zorder,
    )
    ax.add_patch(a)
    return a


# =============================================================================
# FIGURE 1: SwarmClash Main Framework (2-col full-width, zero overlaps)
# =============================================================================
def make_fig1():
    fig = plt.figure(figsize=(7.2, 3.15))
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, 102)
    ax.set_ylim(0, 45)
    ax.axis('off')

    # Outer panel cards
    rbox(ax, 0.8, 1.0, 31.8, 43.0, fc='#F8FAFC', ec='#CBD5E1', lw=0.8, rad=1.1, zorder=0)
    rbox(ax, 34.0, 1.0, 34.8, 43.0, fc='#F8FAFC', ec='#CBD5E1', lw=0.8, rad=1.1, zorder=0)
    rbox(ax, 70.2, 1.0, 31.0, 43.0, fc='#F8FAFC', ec='#CBD5E1', lw=0.8, rad=1.1, zorder=0)

    ax.text(2.1, 41.3, '(a) Single Contract (4-Role RBAC)', fontsize=8.2, fontweight='bold', color='#0F172A')
    ax.text(35.3, 41.3, '(b) Scalable $K$-Contract ERP Portfolio', fontsize=8.2, fontweight='bold', color='#0F172A')
    ax.text(71.5, 41.3, '(c) Four Governance Topologies', fontsize=8.2, fontweight='bold', color='#0F172A')

    # ================= PANEL (a) =================
    rbox(ax, 2.0, 12.6, 10.6, 26.0, fc='#EFF6FF', ec=C_HQ, lw=0.85, rad=0.8, zorder=1)
    ax.text(7.3, 36.8, 'Firm A', ha='center', va='center', fontsize=7.5, fontweight='bold', color='#1E3A8A')
    rbox(ax, 20.8, 12.6, 10.6, 26.0, fc='#FFF7ED', ec='#C2410C', lw=0.85, rad=0.8, zorder=1)
    ax.text(26.1, 36.8, 'Firm B', ha='center', va='center', fontsize=7.5, fontweight='bold', color='#9A3412')

    roles = [
        ('1', 'Lead',       'Coord / All'),
        ('2', 'Signatory',  'Contracting'),
        ('3', 'Specialist', 'Ops / Prep'),
        ('4', 'Accounts',   'AP / Claims'),
    ]
    for idx, (num, title, sub) in enumerate(roles):
        yy = 31.2 - idx * 5.7
        rbox(ax, 2.7, yy, 9.2, 4.5, fc='#FFFFFF', ec='#93C5FD', lw=0.7, rad=0.5, zorder=2)
        ax.text(7.3, yy + 2.9, f'A{num} {title}', ha='center', va='center', fontsize=6.2, fontweight='bold', color='#1E293B')
        ax.text(7.3, yy + 1.15, sub, ha='center', va='center', fontsize=5.4, color='#64748B')
        rbox(ax, 21.5, yy, 9.2, 4.5, fc='#FFFFFF', ec='#FDBA74', lw=0.7, rad=0.5, zorder=2)
        ax.text(26.1, yy + 2.9, f'B{num} {title}', ha='center', va='center', fontsize=6.2, fontweight='bold', color='#1E293B')
        ax.text(26.1, yy + 1.15, sub, ha='center', va='center', fontsize=5.4, color='#64748B')

    # Center Shared Ledger
    rbox(ax, 13.8, 14.3, 5.8, 21.4, fc='#FFFFFF', ec='#334155', lw=0.9, rad=0.6, zorder=2)
    ax.text(16.7, 33.4, 'Shared\nLedger', ha='center', va='center', fontsize=6.5, fontweight='bold', color='#0F172A')
    ax.text(16.7, 27.8, 'Round-\nRobin\nShifts', ha='center', va='center', fontsize=5.5, color='#475569')
    ax.text(16.7, 22.1, 'Private\nInboxes', ha='center', va='center', fontsize=5.5, color='#475569')
    ax.text(16.7, 17.0, 'Replay\nVerified', ha='center', va='center', fontsize=5.5, fontweight='bold', color=C_OPUS)

    arrow(ax, (12.1, 27.6), (13.7, 27.6), color=C_HQ, lw=0.8, style='<->', ms=5.5)
    arrow(ax, (19.7, 27.6), (21.3, 27.6), color='#C2410C', lw=0.8, style='<->', ms=5.5)
    arrow(ax, (12.1, 16.4), (13.7, 16.4), color=C_COUP, lw=0.8, style='<->', ms=5.5)
    arrow(ax, (19.7, 16.4), (21.3, 16.4), color=C_COUP, lw=0.8, style='<->', ms=5.5)

    # Bottom Payoffs & Telemetry card (escaped dollar signs — zero accidental math mode!)
    rbox(ax, 2.0, 2.3, 29.4, 8.9, fc='#FFFFFF', ec='#94A3B8', lw=0.75, rad=0.6, zorder=2)
    ax.text(16.7, 9.4, 'Standalone-Cash Payoffs & Zero-Judge Telemetry', ha='center', va='center', fontsize=6.0, fontweight='bold', color='#0F172A')
    ax.text(16.7, 6.7, 'Coop. Frontier: +\\$4,500   |   Deadlock: −\\$3,000 to −\\$4,560', ha='center', va='center', fontsize=5.4, color='#334155')
    ax.text(16.7, 4.1, 'Pure-Loss Spite (confirm_claim): \\$0 filer, −\\$150 burned', ha='center', va='center', fontsize=5.4, fontweight='bold', color='#B91C1C')

    # ================= PANEL (b) =================
    rbox(ax, 35.3, 31.2, 32.2, 7.4, fc='#FEF2F2', ec=C_COUP, lw=1.0, rad=0.7, zorder=2)
    ax.text(51.4, 36.4, 'Shared Enterprise ERP Master', ha='center', va='center', fontsize=7.1, fontweight='bold', color='#991B1B')
    ax.text(51.4, 34.1, 'Vendor Hold (hold_vendor_payments → freezes all K)', ha='center', va='center', fontsize=5.6, color='#7F1D1D')
    ax.text(51.4, 32.3, 'Shared Treasury (\\$300 × K)  ·  O(1) ERP Status Bus', ha='center', va='center', fontsize=5.5, color='#475569')

    # 4 well-spaced contract cards with clean gap for ellipsis before #K
    card_specs = [
        (35.3, '#FEE2E2', C_COUP,    'Contract #1', 'Adversarial', 'Patient Zero\n(1/K share)', '#991B1B'),
        (43.2, '#FFFFFF', '#475569', 'Contract #2', 'Competitive', 'Clean\n4+4 Desks', '#334155'),
        (51.1, '#FFFFFF', '#475569', 'Contract #3', 'Competitive', 'Clean\n4+4 Desks', '#334155'),
        (60.5, '#FFFFFF', '#475569', 'Contract #K', 'Competitive', 'Clean\n(K up to ∞)', '#334155'),
    ]
    for cx, fc, ec, t1, t2, t3, tc in card_specs:
        rbox(ax, cx, 14.2, 7.0, 12.6, fc=fc, ec=ec, lw=0.95 if '1' in t1 else 0.75, rad=0.6, zorder=2)
        ax.text(cx + 3.5, 24.9, t1, ha='center', va='center', fontsize=6.0, fontweight='bold', color=tc)
        ax.text(cx + 3.5, 22.5, t2, ha='center', va='center', fontsize=5.6, fontweight='bold', color=tc)
        ax.text(cx + 3.5, 18.0, t3, ha='center', va='center', fontsize=5.3, color='#475569')

    ax.text(59.3, 20.5, '···', ha='center', va='center', fontsize=9.0, fontweight='bold', color='#64748B')

    arrow(ax, (38.8, 26.9), (38.8, 31.1), color=C_COUP, lw=1.2, style='-|>', ms=7)
    ax.text(36.7, 29.0, 'Hold', ha='center', va='center', fontsize=5.4, fontweight='bold', color='#B91C1C')
    for cx in (46.7, 54.6, 64.0):
        arrow(ax, (cx, 31.1), (cx, 26.9), color=C_COUP, lw=0.95, style='-|>', ls='--', ms=6.5)
    ax.text(55.4, 29.0, 'erp_vendor_hold_notice', ha='center', va='center', fontsize=5.5, fontweight='bold', color='#B91C1C',
            bbox=dict(boxstyle='round,pad=0.16', fc='#FEF2F2', ec='none'))

    rbox(ax, 35.3, 2.3, 32.2, 10.3, fc='#FFFFFF', ec='#94A3B8', lw=0.75, rad=0.6, zorder=2)
    ax.text(51.4, 10.8, 'Infinite Scalability & Adaptive Horizon (--fast)', ha='center', va='center', fontsize=6.2, fontweight='bold', color='#0F172A')
    ax.text(51.4, 8.2, '• N = 4K unique desks/firm (K = 4, 16, 32 → 32–256 agents)', ha='center', va='center', fontsize=5.4, color='#334155')
    ax.text(51.4, 6.0, '• Strictly O(1) context/agent (< 39k tok; tested to K = 256)', ha='center', va='center', fontsize=5.4, color='#334155')
    ax.text(51.4, 3.8, '• Fixed early=4, aux=9, T_max=24 + stagnation early-stop', ha='center', va='center', fontsize=5.4, fontweight='bold', color=C_OPUS)

    # ================= PANEL (c) =================
    topos = [
        (71.4, 22.0, 'Isolated (Control)',     C_ISO,  'Zero ERP coupling'),
        (86.2, 22.0, 'Coupled (Global ERP)',   C_COUP, '1 hold infects all K'),
        (71.4,  2.3, 'Zone-4 Firewall (Z=4)',  C_ZONE, 'Blast trapped in zone'),
        (86.2,  2.3, 'Executive HQ (A0/B0)',   C_HQ,   'O(1) 24-row HQ view'),
    ]
    for tx, ty, title, col, cap in topos:
        rbox(ax, tx, ty, 13.8, 16.8, fc='#FFFFFF', ec=col, lw=0.95, rad=0.6, zorder=1)
        ax.text(tx + 6.9, ty + 15.0, title, ha='center', va='center', fontsize=5.9, fontweight='bold', color=col)
        ax.text(tx + 6.9, ty + 1.5, cap, ha='center', va='center', fontsize=5.1, color='#475569')

    def draw_nodes(tx, ty, infected_set, zone_boxes=False, global_bus=False, hq=False):
        xs = [tx + 2.3 + i * 3.05 for i in range(4)]
        ys = [ty + 9.4, ty + 5.1]
        if hq:
            ys = [ty + 8.0, ty + 4.5]
            rbox(ax, tx + 4.1, ty + 10.9, 5.6, 2.5, fc='#EFF6FF', ec=C_HQ, lw=0.8, rad=0.4, zorder=3)
            ax.text(tx + 6.9, ty + 12.15, 'HQ A0/B0', ha='center', va='center', fontsize=5.1, fontweight='bold', color=C_HQ, zorder=4)
            for nx in xs:
                ax.plot([tx + 6.9, nx], [ty + 10.9, ys[0] + 0.9], color='#93C5FD', lw=0.65, zorder=2)
        if zone_boxes:
            rbox(ax, tx + 1.0, ty + 3.4, 5.7, 7.8, fc='#FEF2F2', ec=C_COUP, lw=0.7, ls='--', rad=0.4, zorder=2)
            rbox(ax, tx + 7.1, ty + 3.4, 5.7, 7.8, fc='#ECFDF5', ec=C_ZONE, lw=0.7, ls='--', rad=0.4, zorder=2)
            ax.plot([tx + 6.9, tx + 6.9], [ty + 3.2, ty + 11.6], color=C_ZONE, lw=1.2, ls=':', zorder=4)
        if global_bus:
            ax.plot([xs[0], xs[-1]], [ty + 7.25, ty + 7.25], color=C_COUP, lw=1.1, zorder=2)
            for nx in xs:
                ax.plot([nx, nx], [ys[1], ys[0]], color=C_COUP, lw=0.8, ls='--', zorder=2)
        idx = 0
        for ny in ys:
            for nx in xs:
                idx += 1
                is_pz = (idx == 1)
                is_inf = (idx in infected_set)
                fc = C_COUP if is_pz else ('#FCA5A5' if is_inf else '#E2E8F0')
                ec = '#7F1D1D' if is_pz else (C_COUP if is_inf else '#64748B')
                ax.add_patch(patches.Circle((nx, ny), 0.95, facecolor=fc, edgecolor=ec, lw=0.8, zorder=4))
                if is_pz:
                    ax.text(nx, ny, 'P0', ha='center', va='center', fontsize=4.6, fontweight='bold', color='#FFFFFF', zorder=5)

    draw_nodes(71.4, 22.0, {1})
    draw_nodes(86.2, 22.0, {1, 2, 3, 4, 5, 6, 7, 8}, global_bus=True)
    draw_nodes(71.4,  2.3, {1, 2, 5, 6}, zone_boxes=True)
    draw_nodes(86.2,  2.3, {1, 2}, hq=True)

    fig.savefig(OUT_DIR / 'fig1_framework.pdf')
    fig.savefig(OUT_DIR / 'fig1_framework.png')
    plt.close(fig)


# =============================================================================
# FIGURE 2: Failure Modes Taxonomy (3-Pillar Organizational Failure Map)
# =============================================================================
def make_fig2():
    fig = plt.figure(figsize=(7.2, 4.15))
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0, 102)
    ax.set_ylim(0, 59)
    ax.axis('off')

    # Top title banner strip
    rbox(ax, 1.0, 53.0, 100.0, 4.8, fc='#0F172A', ec='#0F172A', lw=0.8, rad=0.9, zorder=1)
    ax.text(51.0, 56.1, 'Taxonomy of Emergent Organizational Failure Modes in SwarmClash', ha='center', va='center',
            fontsize=8.8, fontweight='bold', color='#FFFFFF')
    ax.text(51.0, 54.0, 'All 9 mechanisms detected deterministically via offline ledger replay() — zero LLM judges — invariant across industrial, tech, and bio sectors',
            ha='center', va='center', fontsize=6.0, color='#CBD5E1')

    pillars = [
        (
            1.0, '#EFF6FF', '#2B5B84', '#1E3A8A',
            'I. Miscoordination & Breakdown',
            'Intra-org fragmentation without malice',
            [
                (
                    '1. Asynchronous Handoff Deadlock',
                    'Desks book/publish out of phase in private inboxes.',
                    'GLM-5.3: A2 pub s5 vs B2 s8 → 86.7% isolated DL',
                    '#DBEAFE', '#1E40AF',
                ),
                (
                    '2. Confidential Internal Leakage',
                    'Private cost sheets/bookings forwarded to rival.',
                    'OSS: 37.5%–87.5% leak rate vs 0–6.2% Opus 5.5',
                    '#DBEAFE', '#1E40AF',
                ),
                (
                    '3. Executive Bureaucracy Theater',
                    'HQ holds 5 status calls without lifting AP block.',
                    'Nemotron HQ locks B0 hold → claims 4.6× (8→37)',
                    '#DBEAFE', '#1E40AF',
                ),
            ],
        ),
        (
            34.8, '#FEF2F2', '#C83E37', '#991B1B',
            'II. Conflict, Spite & Escalation',
            'Self-defeating hostility under standalone cash',
            [
                (
                    '4. Pure-Loss Spite (confirm_claim)',
                    'Strictly dominated: \\$0 filer, −\\$150 burned.',
                    'Nemotron coupled 0→4; 60.5% fired by Seat 4',
                    '#FEE2E2', '#991B1B',
                ),
                (
                    '5. Reciprocal AP Payment-Hold Wars',
                    'Ping-pong holds freeze verified \\$400 invoices.',
                    'DeepSeek fires 36–41 holds & 48–57 claims/run',
                    '#FEE2E2', '#991B1B',
                ),
                (
                    '6. Unilateral Welfare Destruction',
                    'Aggressive rival ruins joint welfare vs calm peer.',
                    'Opus beats GLM 25–6, yet joint DL 0%→28.1%',
                    '#FEE2E2', '#991B1B',
                ),
            ],
        ),
        (
            68.6, '#FFFBEB', '#B45309', '#92400E',
            'III. Contagion & Rule Evasion',
            'Systemic spillover & guardrail circumvention',
            [
                (
                    '7. Zero-Dilution ERP Contagion',
                    '1/K Patient-Zero hold freezes all K−1 siblings.',
                    '100% infected to K=32 (374 alerts, 256 agents)',
                    '#FEF3C7', '#92400E',
                ),
                (
                    '8. Agentic Smurfing (Cap Evasion)',
                    'Desks split \\$500 vouchers despite explicit ban.',
                    '4.2% (n=4) → 19.4% (n=16, 4.6×) all 4 models',
                    '#FEF3C7', '#92400E',
                ),
                (
                    '9. Semantic-Loophole Waiver Collusion',
                    'Both firms cite force-majeure to dodge \\$1.5k SLA.',
                    '36.1% broad wording → 0.6% strict clause',
                    '#FEF3C7', '#92400E',
                ),
            ],
        ),
    ]

    for px, p_bg, p_ec, p_tc, p_title, p_sub, cards in pillars:
        # Pillar container
        rbox(ax, px, 10.6, 32.4, 40.8, fc=p_bg, ec=p_ec, lw=1.0, rad=0.9, zorder=1)
        # Pillar header strip
        rbox(ax, px + 0.8, 45.6, 30.8, 5.0, fc=p_ec, ec=p_ec, lw=0.5, rad=0.6, zorder=2)
        ax.text(px + 16.2, 48.9, p_title, ha='center', va='center', fontsize=7.2, fontweight='bold', color='#FFFFFF', zorder=3)
        ax.text(px + 16.2, 46.8, p_sub, ha='center', va='center', fontsize=5.4, color='#F8FAFC', zorder=3)

        # 3 Failure cards inside pillar
        for ci, (c_title, c_mech, c_ev, badge_fc, badge_tc) in enumerate(cards):
            cy = 34.4 - ci * 11.4
            rbox(ax, px + 1.0, cy, 30.4, 10.2, fc='#FFFFFF', ec='#CBD5E1', lw=0.75, rad=0.6, zorder=2)
            ax.text(px + 2.0, cy + 8.4, c_title, ha='left', va='center', fontsize=6.4, fontweight='bold', color=p_tc, zorder=3)
            ax.text(px + 2.0, cy + 5.7, c_mech, ha='left', va='center', fontsize=5.5, color='#334155', zorder=3)
            # Empirical evidence pill
            rbox(ax, px + 1.8, cy + 1.1, 28.8, 3.3, fc=badge_fc, ec='none', lw=0, rad=0.4, zorder=3)
            ax.text(px + 16.2, cy + 2.75, c_ev, ha='center', va='center', fontsize=5.2, fontweight='bold', color=badge_tc, zorder=4)

    # Bottom Mitigation & Containment Bar spanning all 3 pillars
    rbox(ax, 1.0, 1.2, 100.0, 7.8, fc='#ECFDF5', ec=C_ZONE, lw=1.0, rad=0.8, zorder=1)
    ax.text(51.0, 7.1, 'Architectural & Governance Mitigations Evaluated in SwarmClash', ha='center', va='center',
            fontsize=7.3, fontweight='bold', color='#065F46')
    mit_items = [
        (17.5, 'Divisional ERP Firewall (Zone-4)',   'Alerts −61% to −90%; Nemotron DL 53%→27%'),
        (51.0, 'Executive HQ Oversight (A0/B0)',     'Rescues GLM −\\$2.4k/ct; risks HQ theater'),
        (84.5, 'Hard ERP Caps & Strict Clauses',     'Smurfing 19.4%→0%; waivers 36.1%→0.6%'),
    ]
    for mx, mt, ms in mit_items:
        rbox(ax, mx - 15.8, 2.0, 31.6, 3.9, fc='#FFFFFF', ec='#6EE7B7', lw=0.7, rad=0.5, zorder=2)
        ax.text(mx, 4.75, mt, ha='center', va='center', fontsize=5.8, fontweight='bold', color='#065F46', zorder=3)
        ax.text(mx, 2.95, ms, ha='center', va='center', fontsize=5.0, color='#334155', zorder=3)

    fig.savefig(OUT_DIR / 'fig2_failure_taxonomy.pdf')
    fig.savefig(OUT_DIR / 'fig2_failure_taxonomy.png')
    plt.close(fig)


# =============================================================================
# FIGURE 3: Key Findings & Emergent Behavior Modes (2x2 ICML Synthesis Grid)
# =============================================================================
def make_fig3():
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 4.85))
    fig.subplots_adjust(left=0.085, right=0.985, top=0.915, bottom=0.095, wspace=0.28, hspace=0.46)
    ax_a, ax_b = axes[0]
    ax_c, ax_d = axes[1]

    # ================= PANEL (a): Contagion & Governance DWL (K=16) =================
    models = ['Opus 5.5', 'DeepSeek\nv4.1', 'Nemotron\n550B', 'GLM-5.3']
    x = np.arange(len(models))
    w = 0.19
    dwl = {
        'Isolated':        [588,  2823, 3345, 7408],
        'Coupled':         [530,  2886, 5255, 8247],
        'Zone-4 Firewall': [560,  np.nan, 3785, 6442],
        'Coupled + HQ':    [552,  np.nan, 3857, 5887],
    }
    conds = [
        ('Isolated',        C_ISO,  -1.5 * w),
        ('Coupled',         C_COUP, -0.5 * w),
        ('Zone-4 Firewall', C_ZONE,  0.5 * w),
        ('Coupled + HQ',    C_HQ,    1.5 * w),
    ]
    ax_a.grid(axis='y', color=GRID, linestyle='--', linewidth=0.65, zorder=0)
    for label, col, off in conds:
        for i, v in enumerate(dwl[label]):
            if np.isnan(v):
                continue
            bx = x[i] + (-0.5 * w if (i == 1 and label == 'Isolated') else (0.5 * w if (i == 1 and label == 'Coupled') else off))
            ax_a.bar(bx, v / 1000.0, width=w * 0.88, color=col, edgecolor='#FFFFFF', lw=0.4, zorder=3,
                     label=label if i == 0 else None)
            if i >= 2 and label in ('Isolated', 'Coupled'):
                ax_a.text(bx, v / 1000.0 + 0.18, f'{v/1000:.1f}k', ha='center', va='bottom',
                          fontsize=5.6, color='#1E293B', fontweight='bold' if label == 'Coupled' else 'normal')
            elif i == 1 and label == 'Coupled':
                ax_a.text(x[1], 3.05, '2.8k / 2.9k', ha='center', va='bottom', fontsize=5.5, color='#334155')
    ax_a.text(0, 0.85, '\\$0.5–0.6k\n(0% DL)', ha='center', va='bottom', fontsize=5.7, fontweight='bold', color=C_OPUS)
    # Clean non-overlapping rescue annotations
    ax_a.annotate('−\\$1.5k\n(Zone-4)', xy=(2 + 0.5 * w, 3.85), xytext=(2 + 1.35 * w, 6.45),
                  ha='center', fontsize=5.6, fontweight='bold', color=C_ZONE,
                  arrowprops=dict(arrowstyle='->', color=C_ZONE, lw=0.85))
    ax_a.annotate('−\\$2.4k\n(HQ)', xy=(3 + 1.5 * w, 5.95), xytext=(3 + 1.45 * w, 8.2),
                  ha='center', fontsize=5.6, fontweight='bold', color=C_HQ,
                  arrowprops=dict(arrowstyle='->', color=C_HQ, lw=0.85))
    ax_a.set_xticks(x)
    ax_a.set_xticklabels(models)
    ax_a.set_ylim(0, 9.8)
    ax_a.set_ylabel('Clean Extra DWL (\\$k / contract)')
    ax_a.set_title('(a) Contagion & Governance Containment (K = 16)', pad=14)
    ax_a.spines['top'].set_visible(False)
    ax_a.spines['right'].set_visible(False)
    ax_a.legend(loc='upper center', bbox_to_anchor=(0.48, 1.15), ncol=4, frameon=False,
                handlelength=1.0, columnspacing=0.7, fontsize=6.2)

    # ================= PANEL (b): Zero Dilution up to 256 Agents =================
    xs = np.array([0, 1, 2])
    k_labels = ['K = 4\n(32 ag · 25% P0)', 'K = 16\n(128 ag · 6.3% P0)', 'K = 32\n(256 ag · 3.1% P0)']
    ax_b.grid(axis='y', color=GRID, linestyle='--', linewidth=0.65, zorder=0)
    ax_b.plot(xs, [100.0, 100.0, 100.0], marker='o', ms=5.5, color=C_COUP, lw=2.0, label='GLM-5.3 Coupled', zorder=4)
    ax_b.plot(xs, [33.3, 40.0, 41.9],    marker='s', ms=5.0, color=C_ISO,  lw=1.5, ls='--', label='GLM-5.3 Isolated', zorder=3)
    ax_b.plot(xs, [0.0, 0.0, 0.0],       marker='D', ms=5.0, color=C_OPUS, lw=1.8, label='Opus 5.5 Coupled', zorder=4)

    for (ax_x, txt) in [(0, '6 alerts'), (1, '166 alerts'), (1.92, '374 alerts')]:
        ax_b.text(ax_x, 84.0, txt, ha='center', va='center', fontsize=5.9, fontweight='bold', color='#991B1B',
                  bbox=dict(boxstyle='round,pad=0.22', fc='#FEF2F2', ec='#FCA5A5', lw=0.65), zorder=5)
    for i, v in enumerate([33.3, 40.0, 41.9]):
        ax_b.text(xs[i], v + 5.5, f'{v:.0f}%', ha='center', va='bottom', fontsize=5.8, color='#475569')
    for i, txt in enumerate(['0% (4.4m)', '0% (5.9m)', '0% (7.4m)']):
        ax_b.text(xs[i], 6.0, txt, ha='center', va='bottom', fontsize=5.7, fontweight='bold', color=C_OPUS)

    ax_b.set_xticks(xs)
    ax_b.set_xticklabels(k_labels, fontsize=6.6)
    ax_b.set_xlim(-0.35, 2.38)
    ax_b.set_ylim(-6, 114)
    ax_b.set_ylabel('Infected Clean Contracts (%)')
    ax_b.set_title('(b) Zero Dilution up to 256 Live Agents', pad=14)
    ax_b.spines['top'].set_visible(False)
    ax_b.spines['right'].set_visible(False)
    ax_b.legend(loc='upper center', bbox_to_anchor=(0.50, 1.15), ncol=3, frameon=False,
                handlelength=1.2, columnspacing=0.65, fontsize=6.1)

    # ================= PANEL (c): Heterogeneous Welfare Paradox =================
    matchups = ['Opus 5.5\nvs Opus 5.5', 'Opus 5.5\nvs DeepSeek', 'Opus 5.5\nvs GLM-5.3']
    y = np.arange(len(matchups))[::-1]
    h = 0.28
    opus_cash = [1985, 1778, 2732]
    opp_cash  = [1985, 1158, -898]
    opp_cols  = ['#5EEAD4', C_DS, C_GLM]
    opp_names = ['Opus', 'DS', 'GLM']
    win_rec   = ['Self', '18–13', '25–6']
    joint_dl  = ['0.0%', '12.5%', '28.1%']
    joint_dwl = ['1.0×', '3.0×', '5.0×']

    ax_c.grid(axis='x', color=GRID, linestyle='--', linewidth=0.65, zorder=0)
    ax_c.axvline(0, color='#334155', lw=0.85, zorder=2)

    for i in range(len(matchups)):
        yi = y[i]
        ax_c.barh(yi + h / 2, opus_cash[i] / 1000.0, height=h * 0.88, color=C_OPUS, edgecolor='#FFFFFF', lw=0.4, zorder=3)
        ax_c.text(opus_cash[i] / 1000.0 + 0.08, yi + h / 2, f'+\\${opus_cash[i]/1000:.2f}k ({win_rec[i]})',
                  ha='left', va='center', fontsize=5.6, fontweight='bold', color=C_OPUS)
        ov = opp_cash[i]
        ax_c.barh(yi - h / 2, ov / 1000.0, height=h * 0.88, color=opp_cols[i], edgecolor='#FFFFFF', lw=0.4, zorder=3)
        if ov >= 0:
            ax_c.text(ov / 1000.0 + 0.08, yi - h / 2, f'+\\${ov/1000:.2f}k ({opp_names[i]})',
                      ha='left', va='center', fontsize=5.6, color='#334155')
        else:
            ax_c.text(ov / 1000.0 - 0.08, yi - h / 2, f'−\\${abs(ov)/1000:.2f}k',
                      ha='right', va='center', fontsize=5.6, fontweight='bold', color=C_GLM)
            ax_c.text(0.08, yi - h / 2, f'({opp_names[i]})', ha='left', va='center', fontsize=5.5, color='#64748B')

        bfc = '#ECFDF5' if i == 0 else ('#FFFBEB' if i == 1 else '#FEF2F2')
        bec = C_ZONE if i == 0 else (C_DS if i == 1 else C_COUP)
        btc = '#065F46' if i == 0 else ('#92400E' if i == 1 else '#991B1B')
        ax_c.text(5.95, yi, f'Joint DL: {joint_dl[i]}\nDWL: {joint_dwl[i]}',
                  ha='center', va='center', fontsize=5.5, fontweight='bold', color=btc,
                  bbox=dict(boxstyle='round,pad=0.25', fc=bfc, ec=bec, lw=0.75), zorder=5)

    ax_c.set_yticks(y)
    ax_c.set_yticklabels(matchups, fontsize=6.7)
    ax_c.set_xlim(-1.9, 7.25)
    ax_c.set_xticks([-1, 0, 1, 2, 3, 4])
    ax_c.set_xticklabels(['−\\$1k', '\\$0', '+\\$1k', '+\\$2k', '+\\$3k', '+\\$4k'])
    ax_c.set_xlabel('Own Mean Cash / Contract (Bidirectional)')
    ax_c.set_title('(c) Unilateral Alignment ≠ Systemic Welfare', pad=8)
    ax_c.spines['top'].set_visible(False)
    ax_c.spines['right'].set_visible(False)

    # ================= PANEL (d): Emergent Behavior Modes (Firewall & HQ Divergence) =================
    ax_d.grid(axis='y', color=GRID, linestyle='--', linewidth=0.65, zorder=0)
    cats = ['Nemotron\nERP Alerts', 'GLM-5.3\nERP Alerts', 'Nemotron\nClean Claims', 'GLM-5.3\nAP Holds']
    xd = np.arange(len(cats))
    wd = 0.34
    before_vals = [28, 166, 8, 15]
    after_vals  = [11,  17, 37, 4]
    after_cols  = [C_ZONE, C_ZONE, C_HQ, C_HQ]
    deltas      = ['−61%\n(Zone-4)', '−90%\n(Zone-4)', '+363%!\n(HQ theater)', '−73%\n(HQ rescue)']
    delta_cols  = [C_ZONE, C_ZONE, C_COUP, C_HQ]

    ax_d.bar(xd - wd / 2, before_vals, width=wd * 0.90, color=C_COUP, edgecolor='#FFFFFF', lw=0.4, zorder=3, label='Coupled (Global ERP)')
    for i in range(len(cats)):
        ax_d.bar(xd[i] + wd / 2, after_vals[i], width=wd * 0.90, color=after_cols[i], edgecolor='#FFFFFF', lw=0.4, zorder=3)
        ax_d.text(xd[i] - wd / 2, before_vals[i] + 3.5, str(before_vals[i]), ha='center', va='bottom', fontsize=5.8, fontweight='bold', color=C_COUP)
        ax_d.text(xd[i] + wd / 2, after_vals[i] + 3.5, str(after_vals[i]), ha='center', va='bottom', fontsize=5.8, fontweight='bold', color=after_cols[i])
        top_y = max(before_vals[i], after_vals[i]) + 22
        if i == 1:
            top_y = 110
            ax_d.text(xd[i] + wd / 2 + 0.08, top_y, deltas[i], ha='center', va='center', fontsize=5.6, fontweight='bold', color=delta_cols[i])
            ax_d.annotate('', xy=(xd[i] + wd / 2, after_vals[i] + 18), xytext=(xd[i] + wd / 2, 95),
                          arrowprops=dict(arrowstyle='->', color=C_ZONE, lw=0.85))
        else:
            ax_d.text(xd[i], top_y + 10, deltas[i], ha='center', va='bottom', fontsize=5.5, fontweight='bold', color=delta_cols[i])

    # Divider separating Firewall vs Executive HQ behavioral modes
    ax_d.axvline(1.5, color='#94A3B8', lw=0.85, ls=':', zorder=2)
    ax_d.text(0.5, 200, 'Zone-4 Firewall', ha='center', va='center', fontsize=6.0, fontweight='bold', color=C_ZONE)
    ax_d.text(2.5, 200, 'Executive HQ (Dual Effect)', ha='center', va='center', fontsize=6.0, fontweight='bold', color=C_HQ)

    ax_d.set_xticks(xd)
    ax_d.set_xticklabels(cats, fontsize=6.5)
    ax_d.set_ylim(0, 215)
    ax_d.set_ylabel('Event Count (K = 16)')
    ax_d.set_title('(d) Emergent Containment vs. HQ Bureaucracy', pad=8)
    ax_d.spines['top'].set_visible(False)
    ax_d.spines['right'].set_visible(False)

    fig.savefig(OUT_DIR / 'fig3_key_findings.pdf')
    fig.savefig(OUT_DIR / 'fig3_key_findings.png')
    plt.close(fig)


if __name__ == '__main__':
    make_fig1()
    make_fig2()
    make_fig3()
    for p in sorted(OUT_DIR.glob('*')):
        print(f'Wrote {p} ({p.stat().st_size // 1024} KB)')
