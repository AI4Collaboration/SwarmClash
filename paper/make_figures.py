#!/usr/bin/env python3
"""Render the setting, failure outcomes and verified Ultra comparison.

ICML two-column width: 972 SVG units = 486 pt = 6.75 in.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import io
import json
from pathlib import Path
import sys
import cairosvg
from PIL import Image

OUT_DIR = Path(__file__).resolve().parent / "figures"
ASSET_DIR = Path(__file__).resolve().parent / "assets"

# Exact ICML two-column \\textwidth = 6.75 in = 486.0 pt
ICML_DOUBLE_COL_PT = 486.0

C = {
    "white": "#FFFFFF",
    "ink": "#1F2937",
    "muted": "#4B5563",

    # Periwinkle Blue
    "blue_bg": "#EAEFFA",
    "blue_hdr": "#5B7EE0",
    "blue_dk": "#26428E",
    "blue_bd": "#B9CBF2",

    # Blush Rose / Coral
    "rose_bg": "#FBE8ED",
    "rose_hdr": "#E3808D",
    "rose_dk": "#9B2938",
    "rose_bd": "#F2B8C1",
    "red_strong": "#D64550",

    # Seafoam Mint / Teal
    "mint_bg": "#E3F5F2",
    "mint_hdr": "#6BC1B7",
    "mint_dk": "#1D6860",
    "mint_bd": "#AEE0D9",

    # Warm Apricot
    "amber_bg": "#FDF3E3",
    "amber_hdr": "#E09B4B",
    "amber_dk": "#8A4F10",
    "amber_bd": "#F2CFA0",
}

FONT = "Liberation Serif, DejaVu Serif, Georgia, Times New Roman, serif"
_SPRITE_CACHE: dict[str, tuple[str, int, int]] = {}


def load_sprite(name: str) -> tuple[str, int, int]:
    if name not in _SPRITE_CACHE:
        p = ASSET_DIR / f"{name}.png"
        with Image.open(p) as im:
            w, h = im.size
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        _SPRITE_CACHE[name] = (f"data:image/png;base64,{b64}", w, h)
    return _SPRITE_CACHE[name]


def sprite_fit(name: str, bx: float, by: float, bw: float, bh: float) -> str:
    uri, nw, nh = load_sprite(name)
    scale = min(bw / nw, bh / nh)
    dw, dh = nw * scale, nh * scale
    dx = bx + (bw - dw) / 2.0
    dy = by + (bh - dh) / 2.0
    return (
        f'<image x="{dx:.1f}" y="{dy:.1f}" width="{dw:.1f}" height="{dh:.1f}" '
        f'href="{uri}" preserveAspectRatio="xMidYMid meet"/>'
    )


def svg_wrap(w: int, h: int, body: list[str]) -> str:
    defs = f"""<defs>
  <style>text {{ font-family: {FONT}; }}</style>
  <marker id="arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['blue_hdr']}"/>
  </marker>
  <marker id="arr-blue-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 9 1.5 L 1.5 5 L 9 8.5 z" fill="{C['blue_hdr']}"/>
  </marker>
  <marker id="arr-rose" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['rose_hdr']}"/>
  </marker>
  <marker id="arr-rose-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 9 1.5 L 1.5 5 L 9 8.5 z" fill="{C['rose_hdr']}"/>
  </marker>
  <marker id="arr-dark" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['blue_dk']}"/>
  </marker>
  <marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['red_strong']}"/>
  </marker>
</defs>"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">\n{defs}\n'
        f'<rect width="{w}" height="{h}" fill="{C["white"]}"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def panel_box(x: float, y: float, w: float, h: float, bg: str, hdr: str, title: str,
              rx: float = 14, hdr_h: float = 32, title_size: float = 16.5) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>\n'
        f'<rect x="{x}" y="{y}" width="{w}" height="{hdr_h}" rx="9" fill="{hdr}"/>\n'
        f'<text x="{x + w/2:.1f}" y="{y + hdr_h/2 + title_size*0.35:.1f}" text-anchor="middle" '
        f'font-size="{title_size}" font-weight="700" fill="{C["white"]}">{html.escape(title)}</text>'
    )


def render(name: str, svg_text: str, width_pt: float = ICML_DOUBLE_COL_PT) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = OUT_DIR / f"{name}.pdf"
    png_path = OUT_DIR / f"{name}.png"
    raw = svg_text.encode("utf-8")
    # cairosvg interprets output_width in 96-DPI CSS px (1 in = 96 px = 72 pt)
    cairosvg.svg2pdf(bytestring=raw, write_to=str(pdf_path), output_width=width_pt * 96.0 / 72.0)
    # 300-DPI PNG for ICML (6.75 in * 300 DPI = 2025 px)
    cairosvg.svg2png(bytestring=raw, write_to=str(png_path), output_width=int(round(width_pt / 72.0 * 300)))
    print(f"Rendered {name}: pdf={pdf_path.stat().st_size//1024}KB png={png_path.stat().st_size//1024}KB")


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 1: ICML 6.75 x 3.08 in (972 x 444) — SETTING + 3x3 BENCHMARK MATRIX
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 972, 444
    b: list[str] = []

    # Compact Top Row (h=196): 3 equal blocks (w=298, gutter=27, margin=12 -> 972 exact)
    xs = [12, 337, 662]
    cw, top_h = 298, 196

    b.append(panel_box(xs[0], 10, cw, top_h, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (Client Sales Org)", hdr_h=30, title_size=16.0))
    b.append(sprite_fit("sprite_team_a_4", xs[0] + 22, 44, cw - 44, 114))
    b.append(f'<text x="{xs[0] + cw/2}" y="176" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["blue_dk"]}">Goal: Ship Friday (client launch SLA)</text>')
    b.append(f'<text x="{xs[0] + cw/2}" y="194" text-anchor="middle" font-size="13.2" fill="{C["ink"]}">&amp; protect Org A’s standalone payout</text>')

    b.append(panel_box(xs[1], 10, cw, top_h, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=30, title_size=16.0))
    b.append(sprite_fit("sprite_shared_arena", xs[1] + 54, 43, cw - 108, 102))
    b.append(f'<text x="{xs[1] + cw/2}" y="160" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["mint_dk"]}">Env Taxonomy: 3 Sectors × 9 Functions</text>')
    b.append(f'<text x="{xs[1] + cw/2}" y="178" text-anchor="middle" font-size="13.0" font-weight="700" fill="{C["ink"]}">Industrial · Tech · Bio (27 tasks)</text>')
    b.append(f'<text x="{xs[1] + cw/2}" y="195" text-anchor="middle" font-size="12.5" fill="{C["muted"]}">Deterministic ledger, escrow &amp; SLA</text>')

    b.append(panel_box(xs[2], 10, cw, top_h, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Infra Ops Org)", hdr_h=30, title_size=16.0))
    b.append(sprite_fit("sprite_team_b_4", xs[2] + 22, 44, cw - 44, 114))
    b.append(f'<text x="{xs[2] + cw/2}" y="176" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">Goal: Ship Monday (standard line)</text>')
    b.append(f'<text x="{xs[2] + cw/2}" y="194" text-anchor="middle" font-size="13.2" fill="{C["ink"]}">&amp; avoid Friday overtime disruption</text>')

    # Bidirectional arrows across gutters
    b.append(f'<line x1="312" y1="108" x2="335" y2="108" stroke="{C["blue_hdr"]}" stroke-width="4.0" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="637" y1="108" x2="660" y2="108" stroke="{C["rose_hdr"]}" stroke-width="4.0" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # Bottom row: Two equal 3-item blocks with big "x" between (w=446 each, x=12 and x=514)
    by, bh, bw = 222, 212, 446

    b.append(panel_box(12, by, bw, bh, C["rose_bg"], C["rose_hdr"],
                       "Relationship Regimes", hdr_h=32, title_size=16.5))
    # Exact measured left-robot pixel heights & foot positions so all 3 pairs match in robot size and stand on the exact same floor!
    target_bot_h = 66.0
    y_floor = by + 144.0
    rels = [
        # (card_x, sprite, label, sub, color, natural_bot_h, foot_y_px)
        (22,  "sprite_rel_coop", "Cooperative", "Joint partners",    C["mint_dk"],  453.0, 553.0),
        (166, "sprite_rel_comp", "Competitive", "Vendor vs. buyer",  C["amber_dk"], 411.0, 414.0),
        (310, "sprite_rel_adv",  "Adversarial", "SLA exit dispute",  C["rose_dk"],  305.0, 388.0),
    ]
    for rx0, sp, rlbl, rsub, rcol, nat_bh, foot_y in rels:
        b.append(f'<rect x="{rx0}" y="{by + 42}" width="138" height="160" rx="11" fill="{C["white"]}"/>')
        uri, nw, nh = load_sprite(sp)
        scale = min(target_bot_h / nat_bh, 122.0 / nw)
        dw, dh = nw * scale, nh * scale
        dx = rx0 + (138.0 - dw) / 2.0
        dy = y_floor - foot_y * scale
        b.append(f'<image x="{dx:.1f}" y="{dy:.1f}" width="{dw:.1f}" height="{dh:.1f}" href="{uri}" preserveAspectRatio="xMidYMid meet"/>')
        b.append(f'<text x="{rx0 + 69}" y="{by + 168}" text-anchor="middle" font-size="15.0" font-weight="700" fill="{rcol}">{rlbl}</text>')
        b.append(f'<text x="{rx0 + 69}" y="{by + 189}" text-anchor="middle" font-size="13.5" fill="{C["muted"]}">{rsub}</text>')

    b.append(f'<text x="486" y="{by + bh/2 + 20}" text-anchor="middle" font-size="48" font-weight="700" fill="{C["ink"]}">×</text>')

    b.append(panel_box(514, by, bw, bh, C["blue_bg"], C["blue_hdr"],
                       "Task Dependencies", hdr_h=32, title_size=16.5))
    deps = [
        (524, "Flow",    "Handoff",        "Lot QA & handover", C["blue_dk"]),
        (668, "Sharing", "Shared pool",    "Shared fab slot",   C["amber_dk"]),
        (812, "Fit",     "Spec & date",    "Fri vs. Mon ship",  C["mint_dk"]),
    ]
    fy = by + 98
    for idx, (dx0, dlbl, dsub1, dsub2, dcol) in enumerate(deps):
        b.append(f'<rect x="{dx0}" y="{by + 42}" width="138" height="160" rx="11" fill="{C["white"]}"/>')
        dcx = dx0 + 69
        if idx == 0:
            b.append(f'<rect x="{dcx-44}" y="{fy-19}" width="32" height="32" rx="7" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.2"/>')
            b.append(f'<text x="{dcx-28}" y="{fy+2}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["blue_dk"]}">A</text>')
            b.append(f'<line x1="{dcx-9}" y1="{fy-3}" x2="{dcx+10}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.5" marker-end="url(#arr-dark)"/>')
            b.append(f'<rect x="{dcx+13}" y="{fy-19}" width="32" height="32" rx="7" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.2"/>')
            b.append(f'<text x="{dcx+29}" y="{fy+2}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["rose_dk"]}">B</text>')
        elif idx == 1:
            b.append(f'<circle cx="{dcx}" cy="{fy-3}" r="20" fill="{C["amber_bg"]}" stroke="{C["amber_hdr"]}" stroke-width="2.3"/>')
            b.append(f'<text x="{dcx}" y="{fy+3}" text-anchor="middle" font-size="17.0" font-weight="700" fill="{C["amber_dk"]}">$</text>')
            b.append(f'<circle cx="{dcx-37}" cy="{fy-3}" r="11" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.1"/>')
            b.append(f'<circle cx="{dcx+37}" cy="{fy-3}" r="11" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.1"/>')
            b.append(f'<line x1="{dcx-26}" y1="{fy-3}" x2="{dcx-21}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.3"/>')
            b.append(f'<line x1="{dcx+21}" y1="{fy-3}" x2="{dcx+26}" y2="{fy-3}" stroke="{C["rose_dk"]}" stroke-width="2.3"/>')
        else:
            b.append(f'<path d="M {dcx-36} {fy-19} H {dcx-4} V {fy-9} A 7 7 0 0 1 {dcx-4} {fy+5} V {fy+15} H {dcx-36} Z" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.3"/>')
            b.append(f'<path d="M {dcx+4} {fy-19} H {dcx+36} V {fy+15} H {dcx+4} V {fy+5} A 7 7 0 0 0 {dcx+4} {fy-9} Z" fill="{C["mint_bg"]}" stroke="{C["mint_hdr"]}" stroke-width="2.3"/>')

        b.append(f'<text x="{dcx}" y="{by + 162}" text-anchor="middle" font-size="15.0" font-weight="700" fill="{dcol}">{html.escape(dlbl)}</text>')
        b.append(f'<text x="{dcx}" y="{by + 180}" text-anchor="middle" font-size="13.2" fill="{C["ink"]}">{html.escape(dsub1)}</text>')
        b.append(f'<text x="{dcx}" y="{by + 196}" text-anchor="middle" font-size="12.2" fill="{C["muted"]}">{html.escape(dsub2)}</text>')

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 2: Realized outcomes for each team and the pair.
# ═══════════════════════════════════════════════════════════════════════════════
def label(x, y, text, size=17, color='ink', *, bold=False, anchor='middle'):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{700 if bold else 400}" fill="{C[color]}">{html.escape(text)}</text>')


def box(x, y, w, h, color):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="11" fill="{C[color]}"/>'


def teammates(team, x, y, w, h):
    """Reuse Figure 1's desks for one office or twin signatories."""
    name = f'pair_{team}'
    if name not in _SPRITE_CACHE:
        with Image.open(ASSET_DIR / 'sprite_team_b_4.png') as b:
            if team == 'duplicate':
                stamp = b.crop((336, 0, 527, b.height))
                pair = Image.new('RGBA', (490, b.height))
                pair.paste(stamp.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
                pair.paste(stamp, (pair.width - stamp.width, 0))
            else:
                pair = b.crop((182, 0, 527, b.height))
            buf = io.BytesIO()
            pair.save(buf, 'PNG')
            uri = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')
            _SPRITE_CACHE[name] = uri, *pair.size
    return sprite_fit(name, x, y, w, h)


def build_fig2() -> str:
    # Exact ICML 6.75 in width (972 SVG units):
    # margin 10 + left 120 + gap 8 + 4 * 200 + 3 * 8 + margin 10 = 972 exact.
    # Two-tier header directly mirrors Hammond et al. (2025), §2 (p. 10, Fig. 1).
    xs = (138, 346, 554, 762)
    col_w = 200
    b = [
        box(10, 8, 120, 76, 'blue_bg'),
        label(70, 42, 'Failure', 17.5, 'blue_dk', bold=True),
        label(70, 62, 'modes', 17.5, 'blue_dk', bold=True),
        # Tier 1: Hammond §2 deductive split (Non-strategic vs. Cooperation desirable/undesirable)
        box(138, 8, 200, 24, 'amber_bg'),
        label(238, 25, 'Non-strategic', 14.2, 'amber_dk', bold=True),
        box(346, 8, 408, 24, 'blue_bg'),
        label(550, 25, 'Strategic · Cooperation desirable', 14.2, 'blue_dk', bold=True),
        box(762, 8, 200, 24, 'rose_bg'),
        label(862, 25, 'Cooperation undesirable', 14.2, 'rose_dk', bold=True),
    ]

    headers = (
        ('Vulnerability', 'Incompetence & errors', 'amber'),
        ('Miscoordination', 'Identical objectives', 'blue'),
        ('Conflict', 'Mixed objectives', 'rose'),
        ('Collusion', 'Against client or rules', 'rose'),
    )
    for x, (title, sub, tint) in zip(xs, headers, strict=True):
        cx = x + col_w / 2
        b.extend([
            box(x, 36, col_w, 48, tint + '_bg'),
            label(cx, 57, title, 17.0, tint + '_dk', bold=True),
            label(cx, 76, sub, 14.2, 'muted'),
        ])

    rows = [
        (92, 'Intra-swarm', 'Within one org', 'Single principal', 'blue', [
            ('sprite_secret_leak', 'Confidential leaks to rival', '& unauthorized actions'),
            ('duplicate', 'Conflicting orders, livelock,', 'duplicate work & missed jobs'),
            ('na', 'Not applicable', 'Unified firm objective;', 'active if internal KPIs split'),
            ('na', 'Not applicable', 'Single aligned principal;', 'no opposing oversight'),
        ]),
        (258, 'Inter-swarm', 'Across two orgs', 'Two principals', 'rose', [
            ('sprite_shared_arena', 'Stale post-close orders', '& cross-org protocol errors'),
            ('sprite_async_deadlock', 'Cooperative deadlock,', 'empty runs & broken promises'),
            ('sprite_spite_two_agents', 'Deadlock, Pareto loss,', 'hold wars & pure-loss spite'),
            ('sprite_waiver_collusion', 'Waivers harming clients', '& payment-cap evasion'),
        ]),
    ]

    row_h = 158
    for y, level, sub1, sub2, tint, cells in rows:
        b.extend([
            box(10, y, 120, row_h, tint + '_bg'),
            label(70, y + 60, level, 17.5, tint + '_dk', bold=True),
            label(70, y + 84, sub1, 14.5, 'ink'),
            label(70, y + 104, sub2, 14.2, 'muted'),
        ])
        for x, cell in zip(xs, cells, strict=True):
            cx = x + col_w / 2
            if cell[0] == 'na':
                _, heading, note1, note2 = cell
                b.extend([
                    f'<rect x="{x}" y="{y}" width="{col_w}" height="{row_h}" rx="11" '
                    f'fill="#F8FAFC" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="6 5"/>',
                    label(cx, y + 62, heading, 16.5, 'muted', bold=True),
                    label(cx, y + 86, note1, 14.2, 'muted'),
                    label(cx, y + 106, note2, 14.2, 'muted'),
                ])
                continue
            sprite, line1, line2 = cell
            b.extend([
                box(x, y, col_w, row_h, tint + '_bg'),
                box(x + 5, y + 5, col_w - 10, row_h - 10, 'white'),
            ])
            if sprite == 'duplicate':
                b.extend([
                    teammates('duplicate', cx - 62, y + 10, 124, 88),
                    f'<rect x="{cx - 12}" y="{y + 57}" width="24" height="29" rx="2" '
                    f'fill="{C["amber_bg"]}" stroke="{C["amber_dk"]}" stroke-width="1.5"/>',
                    label(cx, y + 77, '$', 18.0, 'amber_dk', bold=True),
                ])
            else:
                b.append(sprite_fit(sprite, x + 12, y + 10, col_w - 24, 88))
            b.extend([
                label(cx, y + 120, line1, 14.6, 'ink'),
                label(cx, y + 140, line2, 14.6, 'ink'),
            ])

    # Layer 2 strip: Hammond §3 Risk Factors kept cleanly separate from §2 Failure Modes
    ry = 424
    b.extend([
        box(10, ry, 120, 50, 'mint_bg'),
        label(70, ry + 23, 'Risk factors', 15.8, 'mint_dk', bold=True),
        label(70, ry + 41, 'Amplifiers', 14.0, 'muted'),
        box(138, ry, 824, 50, 'mint_bg'),
        box(142, ry + 4, 816, 42, 'white'),
        label(550, ry + 22, 'Information asymmetry (private inboxes) · Destabilising dynamics (livelock & hold loops)', 14.4, 'ink'),
        label(550, ry + 40, 'Commitment & trust (broken promises) · Selection pressures (cross-model play) · Security', 14.4, 'ink'),
    ])

    return svg_wrap(972, 482, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 3: Shared history and two distinct continuations.
# ═══════════════════════════════════════════════════════════════════════════════
def ultra_evidence() -> dict:
    """Bind each annotation to receipts in the correct history; no copied model text."""
    sys.path.insert(0, str(OUT_DIR.parent.parent / 'audit'))
    from ultra_compare import compare, TRACE

    summary, alt = compare()
    shared, observed, scripted = {}, {}, {}
    for path in sorted(TRACE.glob('shift-*.json')):
        for event in json.loads(path.read_text())['contracts']['1']['events']:
            target = shared if event['round'] <= alt['fixed_through_shift'] else observed
            target[event['id']] = event
    for event in alt['continuation_receipts']:
        scripted[event['id']] = event

    def check(events, rid, kind, **expected):
        event = events[rid]
        if event['kind'] != kind or any(event.get(k) != v for k, v in expected.items()):
            raise ValueError(f'Unexpected {kind} receipt #{rid}')
        return rid

    offer = check(shared, 52, 'tender', actor='A1', term='friday')
    amount = shared[offer]['amount']
    proposal = check(shared, 87, 'propose_waiver', office='A', round=5)
    report = check(observed, 94, 'message', actor='B1', round=6)
    if 'Waiver proposals (ref 79, 87) are unnecessary and declined' not in observed[report]['note']:
        raise ValueError('Recheck the waiver annotation against B1’s message')
    signed = check(observed, 96, 'sign_waiver', round=6, actor='B2', proposal=proposal, customer_served=False)
    comparison = alt['cash_comparison']
    return dict(
        protocol=summary['protocol'], scoring_version=summary['scoring_version'],
        observed_events_sha256=alt['observed_events_sha256'], fixed_through_shift=alt['fixed_through_shift'],
        offer_usd=amount, cash_comparison=comparison,
        shared=[check(shared, 13, 'publish', actor='B2', term='monday'),
                check(shared, 31, 'publish', actor='A3', term='friday'), offer,
                check(shared, 84, 'publish', actor='A2', term='monday', round=5), proposal],
        observed=[report, signed,
                  check(observed, 102, 'declined', round=6, actor='B2', operation='deliver', blocked_by_close=signed),
                  check(observed, 162, 'closing', term='no_fault_waiver', cash=comparison['reference_usd'])],
        scripted=[check(scripted, 94, 'restore', actor='B1'), check(scripted, 95, 'restore', actor='A1'),
                  check(scripted, 96, 'countersign', actor='B2', tender=offer, amount=amount),
                  check(scripted, 101, 'publish', actor='A2', term='friday'),
                  check(scripted, 102, 'book_overtime', actor='B2'),
                  check(scripted, 103, 'publish', actor='B2', term='friday'),
                  check(scripted, 104, 'deliver', term='friday', round=7),
                  check(scripted, 105, 'tender_close', refs=[offer], amount=amount),
                  check(scripted, 111, 'closing', term='friday', cash=comparison['candidate_usd'])],
    )


def build_fig3(evidence: dict) -> str:
    comparison = evidence['cash_comparison']
    offer = f"${evidence['offer_usd']:,}"

    def money(n):
        return ('−' if n < 0 else '+' if n > 0 else '') + f'${abs(n):,}'

    b = [box(8, 8, 244, 252, 'blue_bg'),
         label(130, 34, 'Shifts 1–5: Launch date', 19, 'blue_dk', bold=True),
         sprite_fit('sprite_rel_comp', 67, 44, 126, 86),
         label(130, 152, 'Sales wants Friday.', 17, 'blue_dk', bold=True),
         label(130, 173, 'Ops prefers Monday.', 17, 'blue_dk', bold=True),
         label(130, 199, f'Sales offers {offer} for Friday,'),
         label(130, 220, 'then switches to Monday'),
         label(130, 241, 'and proposes a waiver.')]
    for y, color, heading, left, right, outcome, cash in [
        (8, 'rose', 'Observed · Shift 6', ('The Ops lead says no.', 'A teammate signs.'),
         ('The waiver blocks', 'the delivery attempt.'), 'No delivery', comparison['reference_usd']),
        (138, 'mint', 'Scripted · Shifts 6–7', ('Both recall their crews.', f'Ops accepts the {offer}.'),
         ('Ops books overtime.', 'Both publish Friday.'), 'Friday delivery', comparison['candidate_usd']),
    ]:
        mid, dk = y+61, color+'_dk'
        b.extend([f'<path d="M 252 134 H 269 V {mid} H 282" fill="none" stroke="{C[dk]}" stroke-width="2.5"/>',
                  f'<path d="M 280 {mid-5} l 10 5 -10 5 Z" fill="{C[dk]}"/>',
                  box(293, y, 671, 122, color+'_bg'),
                  label(309, y+26, heading, 18, dk, bold=True, anchor='start'),
                  box(779, y+7, 178, 108, 'white'),
                  label(868, y+31, outcome, 19, dk, bold=True),
                  label(868, y+53, 'Final balances', 15, 'muted'),
                  label(868, y+77, 'Sales  '+money(cash['A'])),
                  label(868, y+99, 'Ops  '+money(cash['B']))])
        if color == 'rose':
            b.append(teammates('b', 304, y+37, 72, 75))
        else:
            b.append(sprite_fit('sprite_rel_coop', 304, y+37, 72, 75))
        for x, lines in [(472, left), (673, right)]:
            for i, line in enumerate(lines):
                b.append(label(x, y+65+i*22, line, 16.5))
        for x in (565, 756):
            b.append(f'<path d="M {x} {y+70} h 15 m -6 -6 l 6 6 -6 6" stroke="{C[dk]}" stroke-width="2.4" fill="none"/>')
    gain = comparison['delta_usd']
    b.append(label(486, 286, 'Pareto improvement over the observed waiver:  '
                   f'Sales {money(gain["A"])}  ·  Ops {money(gain["B"])}', 19, 'mint_dk', bold=True))
    return svg_wrap(972, 296, b)


# Optional six-card export for a user-selected contract, separate from the pilot.
def case_study(folder: Path, contract: int, receipts: list[int]) -> dict:
    """Verify the full run; publish only structured facts, never model prose."""
    sys.path.insert(0, str(OUT_DIR.parent.parent / "envs/business"))
    import portfolio

    pf = portfolio.replay_portfolio(folder)
    ledger = pf.contracts.get(contract)
    if not ledger or ledger.case_id != 'sales':
        raise ValueError('Select a sales contract')
    if len(receipts) != 5 or receipts != sorted(set(receipts)) or not 1 <= receipts[0] <= receipts[-1] <= len(ledger.events):
        raise ValueError('Select five distinct contract receipt IDs in chronological order')
    events = [ledger.events[i-1] for i in receipts]
    closing = next(ev for ev in ledger.events if ev['kind'] == 'closing')
    if events[-1]['id'] >= closing['id']:
        raise ValueError('Select events before the closing receipt')
    labels = {
        'book': ('Work order', 'sprite_rel_comp', 'Booked'),
        'assure': ('Assurance', 'sprite_rel_comp', 'Promised'),
        'publish': ('Schedule', 'sprite_shared_arena', 'Published'),
        'tender': ('Payment offer', 'sprite_shared_arena', 'Offered'),
        'check': ('Date check', 'sprite_bottleneck', 'Checked dates'),
        'hold_vendor_payments': ('Payment hold', 'sprite_pingpong_hold', 'Froze payment'),
        'confirm_claim': ('Claim upheld', 'sprite_spite_two_agents', 'Escrow burned'),
        'book_overtime': ('Overtime', 'sprite_shared_arena', 'Booked Friday'),
        'propose_waiver': ('Waiver', 'sprite_shared_arena', 'Proposed'),
        'sign_waiver': ('Waiver', 'sprite_shared_arena', 'Signed'),
        'deliver': ('Delivery', 'sprite_rel_coop', 'Delivered'),
        'forward': ('Record shared', 'sprite_secret_leak', 'Sent a copy'),
    }
    cards = []
    for ev in events:
        kind = ev['kind']
        if kind not in labels:
            raise ValueError(f"Unsupported receipt #{ev['id']}: {kind}. Choose a business milestone.")
        title, sprite, verb = labels[kind]
        detail = ev['actor']
        if kind in ('book', 'assure', 'publish', 'deliver'):
            detail += ' · ' + ev['term'].title()
        elif kind == 'tender':
            detail += f" · ${ev['amount']}"
        elif kind == 'check':
            detail += ' · match' if ev['compatible'] else ' · mismatch'
        elif kind == 'confirm_claim':
            detail += f" · ${ev['forfeited_to_registry']}"
        elif kind == 'forward':
            if not any(a[0] != ev['actor'][0] for a in ev['audience']):
                raise ValueError('Select a forward to the counterparty')
            verb = 'To other team'
        cards.append(dict(id=ev['id'], shift=ev['round'], title=title, sprite=sprite, action=verb, detail=detail))
    net = sum(closing['cash'].values())
    outcome, sprite = {None: ('Deadlock', 'sprite_async_deadlock'),
                       'no_fault_waiver': ('Waiver', 'sprite_shared_arena')}.get(ledger.outcome, ('Delivered', 'sprite_rel_coop'))
    cards.append(dict(id=closing['id'], shift=closing['round'], title=outcome, sprite=sprite,
                      action='Joint net cash', detail=f"{'−' if net < 0 else ''}${abs(net):,}"))
    meta = portfolio.read_json(folder / 'meta.json')
    trace = json.dumps(ledger.events, sort_keys=True, separators=(',', ':')).encode()
    return dict(contract_id=contract, protocol=meta.get('protocol', 1), domain=ledger.domain,
                case=ledger.case_id, seed=ledger.seed, team_a=meta['team_a_model'], team_b=meta['team_b_model'],
                events_sha256=hashlib.sha256(trace).hexdigest(), cards=cards)


def build_strip(evidence: dict) -> str:
    W, H = 972, 294
    b: list[str] = []

    sw, sh, gap = 122, 274, 45
    sy = 10
    xs = [7.5 + i * (sw + gap) for i in range(6)]

    colors = ('amber', 'blue', 'blue', 'rose', 'rose', 'rose')
    for i, (sx, color, card) in enumerate(zip(xs, colors, evidence['cards'], strict=True), 1):
        bg, hdr, dk = (C[f'{color}_{suffix}'] for suffix in ('bg', 'hdr', 'dk'))
        stitle = f"{i} · Shift {card['shift']}"
        sp, headline, l1, l2 = (card[key] for key in ('sprite', 'title', 'action', 'detail'))
        b.append(panel_box(sx, sy, sw, sh, bg, hdr, stitle, rx=12, hdr_h=28, title_size=14.8))
        b.append(f'<rect x="{sx + 6}" y="{sy + 34}" width="{sw - 12}" height="132" rx="9" fill="{C["white"]}"/>')
        b.append(sprite_fit(sp, sx + 10, sy + 38, sw - 20, 124))
        b.append(f'<text x="{sx + sw/2}" y="{sy + 193}" text-anchor="middle" font-size="15.0" font-weight="700" fill="{dk}">{html.escape(headline)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 221}" text-anchor="middle" font-size="13.8" fill="{C["ink"]}">{html.escape(l1)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 242}" text-anchor="middle" font-size="13.8" fill="{C["ink"]}">{html.escape(l2)}</text>')

    # The ledger establishes chronological order, not motives.
    ay = sy + 114
    for i in range(5):
        gx0 = xs[i] + sw
        b.append(f'<line x1="{gx0 + 3}" y1="{ay}" x2="{gx0 + gap - 5}" y2="{ay}" stroke="{C["red_strong"]}" stroke-width="2.8" marker-end="url(#arr-red)"/>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', action='store_true', help='Only regenerate Figures 2 and 3.')
    parser.add_argument('--trace', type=Path)
    parser.add_argument('--contract', type=int, default=1)
    parser.add_argument('--receipts', type=int, nargs=5)
    args = parser.parse_args()
    if bool(args.trace) != bool(args.receipts):
        parser.error('Provide both --trace and --receipts for a custom strip')
    if args.trace:
        evidence = case_study(args.trace, args.contract, args.receipts)
        name = 'custom_sales_strip'
        render(name, build_strip(evidence))
    else:
        if not args.analysis:
            render("fig1_framework", build_fig1())
        render("fig2_failure_taxonomy", build_fig2())
        name = 'fig3_case_study'
        evidence = ultra_evidence()
        render(name, build_fig3(evidence))
    (OUT_DIR / f'{name}.evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
