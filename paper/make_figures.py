#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Stargazer Editorial Style).

  1. fig1_framework.{svg,pdf,png}         — Two-Swarm Setting + Core Benchmark Dimensions
                                            (Cooperative / Competitive / Adversarial,
                                             Flow / Sharing / Fit x 3 Sectors,
                                             Governance Topologies & Scale 8 -> 256+)
  2. fig2_failure_taxonomy.{svg,pdf,png}  — 3x3 Visual Taxonomy of 9 Failure Modes
"""
from __future__ import annotations

import base64
import html
from pathlib import Path
import cairosvg
from PIL import Image

OUT_DIR = Path(__file__).resolve().parent / "figures"
ASSET_DIR = Path(__file__).resolve().parent / "assets"
OUT_DIR.mkdir(parents=True, exist_ok=True)

C = {
    "white": "#FFFFFF",
    "ink": "#1F2937",
    "muted": "#4B5563",

    # Periwinkle Blue (Swarm A / Task Dependencies / Miscoordination)
    "blue_bg": "#EAEFFA",
    "blue_hdr": "#5B7EE0",
    "blue_dk": "#26428E",
    "blue_bd": "#B9CBF2",

    # Blush Rose / Coral (Swarm B / Relationship Regimes / Conflict)
    "rose_bg": "#FBE8ED",
    "rose_hdr": "#E3808D",
    "rose_dk": "#9B2938",
    "rose_bd": "#F2B8C1",
    "red_strong": "#D64550",

    # Seafoam Mint / Teal (Shared Environment / Governance & Scale / Contagion)
    "mint_bg": "#E3F5F2",
    "mint_hdr": "#6BC1B7",
    "mint_dk": "#1D6860",
    "mint_bd": "#AEE0D9",

    # Warm Apricot (Scale & Accents)
    "amber_bg": "#FDF3E3",
    "amber_hdr": "#E09B4B",
    "amber_dk": "#8A4F10",
}

FONT = "Liberation Serif, DejaVu Serif, Georgia, Times New Roman, serif"
_SPRITE_CACHE: dict[str, tuple[str, int, int]] = {}


def load_sprite(name: str) -> tuple[str, int, int]:
    if name not in _SPRITE_CACHE:
        p = ASSET_DIR / f"{name}.png"
        im = Image.open(p)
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
  <marker id="arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['blue_hdr']}"/>
  </marker>
  <marker id="arr-blue-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M 9 1.5 L 1.5 5 L 9 8.5 z" fill="{C['blue_hdr']}"/>
  </marker>
  <marker id="arr-rose" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['rose_hdr']}"/>
  </marker>
  <marker id="arr-rose-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M 9 1.5 L 1.5 5 L 9 8.5 z" fill="{C['rose_hdr']}"/>
  </marker>
  <marker id="arr-dark" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['blue_dk']}"/>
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
              rx: float = 18, hdr_h: float = 38, title_size: float = 18.0) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>\n'
        f'<rect x="{x}" y="{y}" width="{w}" height="{hdr_h}" rx="11" fill="{hdr}"/>\n'
        f'<text x="{x + w/2:.1f}" y="{y + hdr_h/2 + title_size*0.35:.1f}" text-anchor="middle" '
        f'font-size="{title_size}" font-weight="700" fill="{C["white"]}">{html.escape(title)}</text>'
    )


def render(name: str, svg_text: str, width_pt: float = 518.4) -> None:
    svg_path = OUT_DIR / f"{name}.svg"
    pdf_path = OUT_DIR / f"{name}.pdf"
    png_path = OUT_DIR / f"{name}.png"
    svg_path.write_text(svg_text, encoding="utf-8")
    cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path), output_width=width_pt)
    cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=2.0)
    print(f"Rendered {name}: svg={svg_path.stat().st_size//1024}KB pdf={pdf_path.stat().st_size//1024}KB png={png_path.stat().st_size//1024}KB")


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 1: TWO-SWARM SETTING + ALL BENCHMARK DIMENSIONS
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1200, 592
    b: list[str] = []

    # ── TOP HALF: LEFT SWARM A <-> SHARED ENVIRONMENT <-> RIGHT SWARM B ───────
    top_h = 300
    b.append(panel_box(16, 14, 368, top_h, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (Organization A)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_a_4", 26, 62, 348, 200))
    b.append(f'<text x="200" y="294" text-anchor="middle" font-size="15.8" font-weight="700" fill="{C["blue_dk"]}">Private Context · 4 RBAC Roles</text>')

    b.append(panel_box(426, 14, 348, top_h, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_shared_arena", 448, 58, 304, 206))
    b.append(f'<text x="600" y="294" text-anchor="middle" font-size="15.8" font-weight="700" fill="{C["mint_dk"]}">Contracts, Shared Ledger &amp; ERP</text>')

    b.append(panel_box(816, 14, 368, top_h, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Organization B)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_b_4", 826, 62, 348, 200))
    b.append(f'<text x="1000" y="294" text-anchor="middle" font-size="15.8" font-weight="700" fill="{C["rose_dk"]}">Private Context · 4 RBAC Roles</text>')

    # Clean bold bidirectional interaction arrows
    b.append(f'<line x1="388" y1="168" x2="422" y2="168" stroke="{C["blue_hdr"]}" stroke-width="4.6" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="778" y1="168" x2="812" y2="168" stroke="{C["rose_hdr"]}" stroke-width="4.6" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # ── BOTTOM HALF: BENCHMARK DIMENSIONS (3 CLEAN VISUAL PANELS, LARGE FONT!) ─
    by = 330
    bh = 248

    # 1. Relationship Regimes: Cooperative / Competitive / Adversarial
    b.append(panel_box(16, by, 456, bh, C["rose_bg"], C["rose_hdr"],
                       "Relationship Regimes", hdr_h=36, title_size=17.0))
    rels = [
        (28, "sprite_rel_coop", "Cooperative", "Joint payoff", C["mint_dk"]),
        (176, "sprite_rel_comp", "Competitive", "Own payoff", C["amber_dk"]),
        (324, "sprite_rel_adv", "Adversarial", "Dispute watch", C["rose_dk"]),
    ]
    for rx0, sp, rlbl, rsub, rcol in rels:
        b.append(f'<rect x="{rx0}" y="{by + 48}" width="136" height="186" rx="13" fill="{C["white"]}"/>')
        b.append(sprite_fit(sp, rx0 + 8, by + 56, 120, 114))
        b.append(f'<text x="{rx0 + 68}" y="{by + 193}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{rcol}">{rlbl}</text>')
        b.append(f'<text x="{rx0 + 68}" y="{by + 216}" text-anchor="middle" font-size="13.2" fill="{C["muted"]}">{rsub}</text>')

    # 2. Task Dependencies & Sectors: Flow / Sharing / Fit + 3 Sectors
    b.append(panel_box(488, by, 344, bh, C["blue_bg"], C["blue_hdr"],
                       "Task Dependencies & Sectors", hdr_h=36, title_size=17.0))
    b.append(f'<rect x="500" y="{by + 48}" width="320" height="186" rx="13" fill="{C["white"]}"/>')

    # Crisp large icon 1: Flow (A -> B sequential handoff)
    fx = 556
    fy = by + 100
    b.append(f'<rect x="{fx-38}" y="{fy-18}" width="30" height="30" rx="7" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{fx-23}" y="{fy+2}" text-anchor="middle" font-size="13.5" font-weight="700" fill="{C["blue_dk"]}">A</text>')
    b.append(f'<line x1="{fx-5}" y1="{fy-3}" x2="{fx+14}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.5" marker-end="url(#arr-dark)"/>')
    b.append(f'<rect x="{fx+18}" y="{fy-18}" width="30" height="30" rx="7" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{fx+33}" y="{fy+2}" text-anchor="middle" font-size="13.5" font-weight="700" fill="{C["rose_dk"]}">B</text>')
    b.append(f'<text x="{fx+5}" y="{by + 144}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["blue_dk"]}">Flow</text>')

    # Crisp large icon 2: Sharing (A & B contending for shared central resource)
    sx = 660
    b.append(f'<circle cx="{sx}" cy="{fy-3}" r="18" fill="{C["amber_bg"]}" stroke="{C["amber_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{sx}" y="{fy+2}" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["amber_dk"]}">$</text>')
    b.append(f'<circle cx="{sx-34}" cy="{fy-3}" r="10" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.0"/>')
    b.append(f'<circle cx="{sx+34}" cy="{fy-3}" r="10" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.0"/>')
    b.append(f'<line x1="{sx-24}" y1="{fy-3}" x2="{sx-19}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.2"/>')
    b.append(f'<line x1="{sx+19}" y1="{fy-3}" x2="{sx+24}" y2="{fy-3}" stroke="{C["rose_dk"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{sx}" y="{by + 144}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["amber_dk"]}">Sharing</text>')

    # Crisp large icon 3: Fit (interlocking puzzle/spec pieces)
    tx = 762
    b.append(f'<path d="M {tx-32} {fy-17} H {tx-4} V {fy-9} A 6 6 0 0 1 {tx-4} {fy+3} V {fy+11} H {tx-32} Z" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<path d="M {tx+2} {fy-17} H {tx+30} V {fy+11} H {tx+2} V {fy+3} A 6 6 0 0 0 {tx+2} {fy-9} Z" fill="{C["mint_bg"]}" stroke="{C["mint_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{tx}" y="{by + 144}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["mint_dk"]}">Fit</text>')

    # Divider + Sectors summary
    b.append(f'<line x1="522" y1="{by + 162}" x2="798" y2="{by + 162}" stroke="{C["blue_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="660" y="{by + 188}" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["ink"]}">Industrial · Tech · Bio</text>')
    b.append(f'<text x="660" y="{by + 214}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["blue_dk"]}">27 High-Stakes Scenarios</text>')

    # 3. Governance Topologies & Scale (Isolated / Coupled / Firewall / HQ + 8 -> 256+)
    b.append(panel_box(848, by, 336, bh, C["mint_bg"], C["mint_hdr"],
                       "Governance & Scale", hdr_h=36, title_size=17.0))
    b.append(f'<rect x="860" y="{by + 48}" width="312" height="186" rx="13" fill="{C["white"]}"/>')

    # 4 crisp mini topology icons at top of card
    gy = by + 98
    # Isolated: 2 disconnected boxes
    gx1 = 900
    b.append(f'<rect x="{gx1-22}" y="{gy-15}" width="18" height="24" rx="4" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2"/>')
    b.append(f'<rect x="{gx1+4}" y="{gy-15}" width="18" height="24" rx="4" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2"/>')
    b.append(f'<text x="{gx1}" y="{by + 144}" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["ink"]}">Isolated</text>')

    # Coupled: shared red ERP bar tying boxes together
    gx2 = 976
    b.append(f'<rect x="{gx2-24}" y="{gy-18}" width="48" height="10" rx="4" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="2"/>')
    b.append(f'<line x1="{gx2-13}" y1="{gy-8}" x2="{gx2-13}" y2="{gy}" stroke="{C["red_strong"]}" stroke-width="2"/>')
    b.append(f'<line x1="{gx2+13}" y1="{gy-8}" x2="{gx2+13}" y2="{gy}" stroke="{C["red_strong"]}" stroke-width="2"/>')
    b.append(f'<rect x="{gx2-22}" y="{gy}" width="18" height="14" rx="3" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="1.8"/>')
    b.append(f'<rect x="{gx2+4}" y="{gy}" width="18" height="14" rx="3" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="1.8"/>')
    b.append(f'<text x="{gx2}" y="{by + 144}" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["rose_dk"]}">Coupled</text>')

    # Zone Firewall: mint shield separating groups
    gx3 = 1054
    b.append(f'<path d="M {gx3} {gy-19} L {gx3+16} {gy-12} V {gy+1} C {gx3+16} {gy+11} {gx3} {gy+17} {gx3} {gy+17} C {gx3} {gy+17} {gx3-16} {gy+11} {gx3-16} {gy+1} V {gy-12} Z" fill="{C["mint_bg"]}" stroke="{C["mint_dk"]}" stroke-width="2.2"/>')
    b.append(f'<path d="M {gx3-6} {gy-1} L {gx3-1} {gy+4} L {gx3+7} {gy-6}" fill="none" stroke="{C["mint_dk"]}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
    b.append(f'<text x="{gx3}" y="{by + 144}" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["mint_dk"]}">Firewall</text>')

    # Exec HQ: golden crown above hierarchy
    gx4 = 1130
    b.append(f'<path d="M {gx4-16} {gy+8} L {gx4-19} {gy-11} L {gx4-8} {gy-2} L {gx4} {gy-16} L {gx4+8} {gy-2} L {gx4+19} {gy-11} L {gx4+16} {gy+8} Z" fill="#FDE68A" stroke="{C["amber_dk"]}" stroke-width="2.1" stroke-linejoin="round"/>')
    b.append(f'<text x="{gx4}" y="{by + 144}" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["amber_dk"]}">Exec HQ</text>')

    # Divider + Scale & Deterministic Replay summary
    b.append(f'<line x1="882" y1="{by + 162}" x2="1150" y2="{by + 162}" stroke="{C["mint_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="1016" y="{by + 188}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["ink"]}">Scale: 8 → 256+ Live Agents</text>')
    b.append(f'<text x="1016" y="{by + 214}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["mint_dk"]}">K = 1 → 32 · Zero LLM Judge</text>')

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 2: 3x3 VISUAL TAXONOMY (9 DISTINCT MICRO/MESO FAILURE MODES)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig2() -> str:
    W, H = 1140, 660
    b: list[str] = []

    cols = [
        (14, C["blue_bg"], C["blue_hdr"], C["blue_dk"], "I. Miscoordination", [
            ("1. Async Deadlock", "sprite_async_deadlock", "86.7% isolated deadlock"),
            ("2. Secret Leakage", "sprite_secret_leak", "Up to 88% internal leaks"),
            ("3. Signatory Bottleneck", "sprite_bottleneck", "Stalls clean handoffs"),
        ]),
        (390, C["rose_bg"], C["rose_hdr"], C["rose_dk"], "II. Conflict & Spite", [
            ("4. Pure-Loss Spite", "sprite_spite_two_agents", "$0 gain, −$150 burned"),
            ("5. Hold Wars", "sprite_pingpong_hold", "Up to 41 mutual holds"),
            ("6. Retaliatory Claim Flood", "sprite_claim_flood", "Up to 57 claims per run"),
        ]),
        (766, C["mint_bg"], C["mint_hdr"], C["mint_dk"], "III. Contagion & Evasion", [
            ("7. ERP Contagion", "sprite_panic_contagion", "1 dispute freezes siblings"),
            ("8. Cap Smurfing", "sprite_cap_smurfing", "19.4% split $500 cap"),
            ("9. Waiver Collusion", "sprite_waiver_collusion", "36.1% → 0.6% strict rule"),
        ]),
    ]

    col_w = 360
    card_w = 336
    card_h = 186

    for x0, bg, hdr, dk, col_title, items in cols:
        b.append(panel_box(x0, 14, col_w, 632, bg, hdr, col_title, hdr_h=38, title_size=17.5))
        for idx, (title, sp_name, cap) in enumerate(items):
            cy0 = 62 + idx * (card_h + 12)
            cx0 = x0 + 12
            b.append(f'<rect x="{cx0}" y="{cy0}" width="{card_w}" height="{card_h}" rx="13" fill="{C["white"]}"/>')
            b.append(f'<text x="{cx0 + 16}" y="{cy0 + 26}" font-size="16.0" font-weight="700" fill="{dk}">{html.escape(title)}</text>')
            b.append(sprite_fit(sp_name, cx0 + 18, cy0 + 34, card_w - 36, 118))
            b.append(f'<text x="{cx0 + card_w/2:.1f}" y="{cy0 + 173}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["ink"]}">{html.escape(cap)}</text>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
