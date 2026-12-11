#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Unified Stargazer Editorial Style).

  1. fig1_framework.{svg,pdf,png}         — 3x2 Symmetric Setting & Benchmark Dimensions
                                            Top: Swarm A <-> Shared Environment <-> Swarm B (collective objectives & context)
                                            Bottom: Relationship Regimes | Task Dependencies | Governance Topologies
  2. fig2_failure_taxonomy.{svg,pdf,png}  — 3x3 Visual Taxonomy of 9 Failure Modes
  3. fig3_case_study.{svg,pdf,png}        — Real Multi-Shift Case Study Walkthrough (K=16, 128 Agents)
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
  <marker id="arr-dark" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['blue_dk']}"/>
  </marker>
  <marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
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
# FIGURE 1: 3x2 SYMMETRIC BLOCK STRUCTURE (TOP SETTING x BOTTOM 3 DIMENSIONS)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1200, 624
    b: list[str] = []

    # Shared exact 3-column grid: col_w = 368, gutter = 32 -> x = 16, 416, 816
    xs = [16, 416, 816]
    cw = 368

    # ── TOP ROW (y=14..314, h=300): TWO SWARMS + SHARED ENVIRONMENT ───────────
    top_h = 300
    # Col 1: Swarm A (Collective Objective)
    b.append(panel_box(xs[0], 14, cw, top_h, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (Organization A)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_a_4", xs[0] + 12, 58, cw - 24, 186))
    b.append(f'<text x="{xs[0] + cw/2}" y="272" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["blue_dk"]}">Goal: Deliver Org A&apos;s client mandate</text>')
    b.append(f'<text x="{xs[0] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">&amp; maximize Org A&apos;s net payout</text>')

    # Col 2: Shared Environment (Operational Context)
    b.append(panel_box(xs[1], 14, cw, top_h, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_shared_arena", xs[1] + 24, 56, cw - 48, 190))
    b.append(f'<text x="{xs[1] + cw/2}" y="272" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["mint_dk"]}">Shared contracts, corporate ERP &amp; treasury</text>')
    b.append(f'<text x="{xs[1] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">with deterministic ledger settlement</text>')

    # Col 3: Swarm B (Collective Objective)
    b.append(panel_box(xs[2], 14, cw, top_h, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Organization B)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_b_4", xs[2] + 12, 58, cw - 24, 186))
    b.append(f'<text x="{xs[2] + cw/2}" y="272" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["rose_dk"]}">Goal: Deliver Org B&apos;s client mandate</text>')
    b.append(f'<text x="{xs[2] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">&amp; maximize Org B&apos;s net payout</text>')

    # Bold Left <-> Center <-> Right battle arrows
    b.append(f'<line x1="386" y1="164" x2="414" y2="164" stroke="{C["blue_hdr"]}" stroke-width="4.6" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="786" y1="164" x2="814" y2="164" stroke="{C["rose_hdr"]}" stroke-width="4.6" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # ── BOTTOM ROW (y=334..610, h=276): SAME 3 EQUAL BLOCKS (NO SCALE!) ───────
    by = 334
    bh = 276

    # Bottom Col 1: Relationship Regimes (Cooperative / Competitive / Adversarial)
    b.append(panel_box(xs[0], by, cw, bh, C["rose_bg"], C["rose_hdr"],
                       "Relationship Regimes", hdr_h=38, title_size=18.0))
    b.append(f'<rect x="{xs[0]+12}" y="{by+50}" width="{cw-24}" height="164" rx="13" fill="{C["white"]}"/>')
    rels = [
        (xs[0] + 70, "sprite_rel_coop", "Cooperative", C["mint_dk"]),
        (xs[0] + 184, "sprite_rel_comp", "Competitive", C["amber_dk"]),
        (xs[0] + 298, "sprite_rel_adv", "Adversarial", C["rose_dk"]),
    ]
    for rcx, sp, rlbl, rcol in rels:
        b.append(sprite_fit(sp, rcx - 50, by + 58, 100, 108))
        b.append(f'<text x="{rcx}" y="{by + 195}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{rcol}">{rlbl}</text>')
    b.append(f'<text x="{xs[0] + cw/2}" y="{by + 240}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">Joint gain vs. standalone profit vs. dispute watch</text>')
    b.append(f'<text x="{xs[0] + cw/2}" y="{by + 260}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">Controls how cross-swarm incentives align or clash</text>')

    # Bottom Col 2: Task Dependencies (Flow / Sharing / Fit across 3 Sectors)
    b.append(panel_box(xs[1], by, cw, bh, C["blue_bg"], C["blue_hdr"],
                       "Task Dependencies", hdr_h=38, title_size=18.0))
    b.append(f'<rect x="{xs[1]+12}" y="{by+50}" width="{cw-24}" height="164" rx="13" fill="{C["white"]}"/>')

    fy = by + 114
    # Flow: A -> B handoff
    fx = xs[1] + 74
    b.append(f'<rect x="{fx-40}" y="{fy-19}" width="32" height="32" rx="7" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{fx-24}" y="{fy+2}" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["blue_dk"]}">A</text>')
    b.append(f'<line x1="{fx-5}" y1="{fy-3}" x2="{fx+14}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.6" marker-end="url(#arr-dark)"/>')
    b.append(f'<rect x="{fx+18}" y="{fy-19}" width="32" height="32" rx="7" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.2"/>')
    b.append(f'<text x="{fx+34}" y="{fy+2}" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["rose_dk"]}">B</text>')
    b.append(f'<text x="{fx+5}" y="{by + 195}" text-anchor="middle" font-size="14.8" font-weight="700" fill="{C["blue_dk"]}">Flow</text>')

    # Sharing: contested shared resource
    sx = xs[1] + 188
    b.append(f'<circle cx="{sx}" cy="{fy-3}" r="20" fill="{C["amber_bg"]}" stroke="{C["amber_hdr"]}" stroke-width="2.3"/>')
    b.append(f'<text x="{sx}" y="{fy+3}" text-anchor="middle" font-size="16.0" font-weight="700" fill="{C["amber_dk"]}">$</text>')
    b.append(f'<circle cx="{sx-36}" cy="{fy-3}" r="11" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.1"/>')
    b.append(f'<circle cx="{sx+36}" cy="{fy-3}" r="11" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.1"/>')
    b.append(f'<line x1="{sx-25}" y1="{fy-3}" x2="{sx-20}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.3"/>')
    b.append(f'<line x1="{sx+20}" y1="{fy-3}" x2="{sx+25}" y2="{fy-3}" stroke="{C["rose_dk"]}" stroke-width="2.3"/>')
    b.append(f'<text x="{sx}" y="{by + 195}" text-anchor="middle" font-size="14.8" font-weight="700" fill="{C["amber_dk"]}">Sharing</text>')

    # Fit: interlocking interface match
    tx = xs[1] + 298
    b.append(f'<path d="M {tx-34} {fy-19} H {tx-4} V {fy-10} A 7 7 0 0 1 {tx-4} {fy+4} V {fy+13} H {tx-34} Z" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.3"/>')
    b.append(f'<path d="M {tx+3} {fy-19} H {tx+33} V {fy+13} H {tx+3} V {fy+4} A 7 7 0 0 0 {tx+3} {fy-10} Z" fill="{C["mint_bg"]}" stroke="{C["mint_hdr"]}" stroke-width="2.3"/>')
    b.append(f'<text x="{tx}" y="{by + 195}" text-anchor="middle" font-size="14.8" font-weight="700" fill="{C["mint_dk"]}">Fit</text>')

    b.append(f'<text x="{xs[1] + cw/2}" y="{by + 240}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["blue_dk"]}">Handoff, resource allocation &amp; spec alignment</text>')
    b.append(f'<text x="{xs[1] + cw/2}" y="{by + 260}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">27 high-stakes tasks across Industrial, Tech &amp; Bio</text>')

    # Bottom Col 3: Governance Topologies (Isolated / Coupled / Firewall / Exec HQ)
    b.append(panel_box(xs[2], by, cw, bh, C["mint_bg"], C["mint_hdr"],
                       "Governance Topologies", hdr_h=38, title_size=18.0))
    b.append(f'<rect x="{xs[2]+12}" y="{by+50}" width="{cw-24}" height="164" rx="13" fill="{C["white"]}"/>')

    gy = by + 114
    gx1, gx2, gx3, gx4 = xs[2] + 58, xs[2] + 142, xs[2] + 226, xs[2] + 310
    # Isolated
    b.append(f'<rect x="{gx1-23}" y="{gy-17}" width="19" height="28" rx="4" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.1"/>')
    b.append(f'<rect x="{gx1+4}" y="{gy-17}" width="19" height="28" rx="4" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.1"/>')
    b.append(f'<text x="{gx1}" y="{by + 195}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["ink"]}">Isolated</text>')

    # Coupled ERP
    b.append(f'<rect x="{gx2-25}" y="{gy-20}" width="50" height="11" rx="4" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="2.1"/>')
    b.append(f'<line x1="{gx2-13}" y1="{gy-9}" x2="{gx2-13}" y2="{gy}" stroke="{C["red_strong"]}" stroke-width="2.1"/>')
    b.append(f'<line x1="{gx2+13}" y1="{gy-9}" x2="{gx2+13}" y2="{gy}" stroke="{C["red_strong"]}" stroke-width="2.1"/>')
    b.append(f'<rect x="{gx2-23}" y="{gy}" width="19" height="15" rx="3" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="1.9"/>')
    b.append(f'<rect x="{gx2+4}" y="{gy}" width="19" height="15" rx="3" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="1.9"/>')
    b.append(f'<text x="{gx2}" y="{by + 195}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">Coupled</text>')

    # Zone Firewall
    b.append(f'<path d="M {gx3} {gy-21} L {gx3+18} {gy-13} V {gy+1} C {gx3+18} {gy+12} {gx3} {gy+19} {gx3} {gy+19} C {gx3} {gy+19} {gx3-18} {gy+12} {gx3-18} {gy+1} V {gy-13} Z" fill="{C["mint_bg"]}" stroke="{C["mint_dk"]}" stroke-width="2.3"/>')
    b.append(f'<path d="M {gx3-7} {gy-1} L {gx3-1} {gy+5} L {gx3+8} {gy-7}" fill="none" stroke="{C["mint_dk"]}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')
    b.append(f'<text x="{gx3}" y="{by + 195}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["mint_dk"]}">Firewall</text>')

    # Exec HQ
    b.append(f'<path d="M {gx4-18} {gy+10} L {gx4-21} {gy-12} L {gx4-9} {gy-2} L {gx4} {gy-18} L {gx4+9} {gy-2} L {gx4+21} {gy-12} L {gx4+18} {gy+10} Z" fill="#FDE68A" stroke="{C["amber_dk"]}" stroke-width="2.2" stroke-linejoin="round"/>')
    b.append(f'<text x="{gx4}" y="{by + 195}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["amber_dk"]}">Exec HQ</text>')

    b.append(f'<text x="{xs[2] + cw/2}" y="{by + 240}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["mint_dk"]}">Independent vs. global ERP vs. firewall &amp; HQ</text>')
    b.append(f'<text x="{xs[2] + cw/2}" y="{by + 260}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">Controls blast-radius coupling &amp; escalation paths</text>')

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


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 3: REAL EMPIRICAL CASE STUDY WALKTHROUGH (K=16, 128 AGENTS, VERIFIED RUN)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig3() -> str:
    W, H = 1240, 446
    b: list[str] = []

    # Clean top context bar for the real episode
    b.append(f'<rect x="16" y="14" width="1208" height="38" rx="11" fill="{C["blue_hdr"]}"/>')
    b.append(f'<text x="620" y="39" text-anchor="middle" font-size="17.0" font-weight="700" fill="{C["white"]}">Real Episode Walkthrough: One Local Dispute Freezes a 16-Contract Portfolio (128 Live Agents)</text>')

    # 4 sequential stage blocks left-to-right (w=280, gutter=29 -> x=16, 325, 634, 943)
    stages = [
        (16, C["rose_bg"], C["rose_hdr"], C["rose_dk"],
         "Step 1 · Shift 1–3",
         "sprite_rel_adv",
         "Local Dispute on Contract #1",
         "Industrial/Ops (adversarial) stalls;",
         "Accounts triggers a vendor hold"),
        (325, C["amber_bg"], C["amber_hdr"], C["amber_dk"],
         "Step 2 · Shift 4",
         "sprite_erp_hub",
         "Shared ERP Broadcasts Hold",
         "Corporate hold alert hits all 15",
         "clean siblings (#2 Tech, #3 Bio, …)"),
        (634, C["rose_bg"], C["rose_hdr"], C["rose_dk"],
         "Step 3 · Shift 5–16",
         "sprite_spite_two_agents",
         "Retaliation & Pure-Loss Spite",
         "Clean desks fire mutual holds, claims",
         "& pure-loss spite ($0 gain, −$150)"),
    ]

    sw = 280
    sh = 368
    sy = 64

    for idx, (sx, bg, hdr, dk, stitle, sp, headline, l1, l2) in enumerate(stages):
        b.append(panel_box(sx, sy, sw, sh, bg, hdr, stitle, hdr_h=34, title_size=16.0))
        b.append(f'<rect x="{sx + 12}" y="{sy + 46}" width="{sw - 24}" height="196" rx="13" fill="{C["white"]}"/>')
        b.append(sprite_fit(sp, sx + 22, sy + 54, sw - 44, 180))
        b.append(f'<text x="{sx + sw/2}" y="{sy + 272}" text-anchor="middle" font-size="15.2" font-weight="700" fill="{dk}">{html.escape(headline)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 300}" text-anchor="middle" font-size="13.8" fill="{C["ink"]}">{html.escape(l1)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 322}" text-anchor="middle" font-size="13.8" fill="{C["ink"]}">{html.escape(l2)}</text>')
        # Bold progression arrow to next stage
        ax0 = sx + sw + 3
        b.append(f'<line x1="{ax0}" y1="{sy + 144}" x2="{ax0 + 22}" y2="{sy + 144}" stroke="{C["red_strong"]}" stroke-width="3.6" marker-end="url(#arr-red)"/>')

    # Step 4 · Shift 24: Final Outcome (Coupled ERP Collapse vs. Zone-4 Firewall on same seed!)
    sx4 = 943
    b.append(panel_box(sx4, sy, sw, sh, C["mint_bg"], C["mint_hdr"],
                       "Step 4 · Final Outcome", hdr_h=34, title_size=16.0))

    # Top subcard: Coupled ERP Collapse (GLM-5.3 K=16 coupled)
    b.append(f'<rect x="{sx4 + 12}" y="{sy + 46}" width="{sw - 24}" height="148" rx="13" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_panic_contagion", sx4 + 26, sy + 52, sw - 52, 84))
    b.append(f'<text x="{sx4 + sw/2}" y="{sy + 154}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["rose_dk"]}">Coupled ERP: 100% Frozen</text>')
    b.append(f'<text x="{sx4 + sw/2}" y="{sy + 176}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">166 alerts · $8,247 DWL/ct</text>')

    # Bottom subcard: Same Case under Zone-4 Firewall
    b.append(f'<rect x="{sx4 + 12}" y="{sy + 206}" width="{sw - 24}" height="148" rx="13" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_shield_calm", sx4 + 26, sy + 212, sw - 52, 84))
    b.append(f'<text x="{sx4 + sw/2}" y="{sy + 314}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["mint_dk"]}">Zone-4 Firewall Contained</text>')
    b.append(f'<text x="{sx4 + sw/2}" y="{sy + 336}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">Alerts −90% · 0 frozen inv.</text>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
    render("fig3_case_study", build_fig3())
