#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Unified Stargazer Editorial Style).

  1. fig1_framework.{svg,pdf,png}         — Two-Swarm Setting (GPU Intake Example & Collective Objectives)
                                            + 3 x 3 Benchmark Matrix (Relationship Regimes x Task Dependencies)
  2. fig2_failure_taxonomy.{svg,pdf,png}  — 3x3 Visual Taxonomy of 9 Failure Modes
  3. fig3_case_study.{svg,pdf,png}        — Concrete Single-Episode Walkthrough (24 Shipped vs. 18 Verified GPU Nodes)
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
# FIGURE 1: CONCRETE TWO-SWARM SETTING + (RELATIONSHIP REGIMES  x  TASK DEPENDENCIES)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1200, 598
    b: list[str] = []

    # ── TOP ROW (y=14..314): CONCRETE TWO-SWARM CLASH (GPU NODE INTAKE EXAMPLE)
    xs = [16, 416, 816]
    cw = 368
    top_h = 300

    # Left: Swarm A (Supplier)
    b.append(panel_box(xs[0], 14, cw, top_h, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (GPU Supplier)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_a_4", xs[0] + 12, 58, cw - 24, 186))
    b.append(f'<text x="{xs[0] + cw/2}" y="272" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["blue_dk"]}">Goal: Bill all 24 GPU nodes shipped</text>')
    b.append(f'<text x="{xs[0] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">&amp; maximize Supplier net payout</text>')

    # Center: Shared Environment (Concrete GPU Delivery Contract)
    b.append(panel_box(xs[1], 14, cw, top_h, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_shared_arena", xs[1] + 24, 56, cw - 48, 190))
    b.append(f'<text x="{xs[1] + cw/2}" y="272" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["mint_dk"]}">24 GPU nodes shipped vs. 18 verified</text>')
    b.append(f'<text x="{xs[1] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">Shared contract, ledger &amp; payout escrow</text>')

    # Right: Swarm B (Cloud Buyer)
    b.append(panel_box(xs[2], 14, cw, top_h, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Cloud Buyer)", hdr_h=38, title_size=18.0))
    b.append(sprite_fit("sprite_team_b_4", xs[2] + 12, 58, cw - 24, 186))
    b.append(f'<text x="{xs[2] + cw/2}" y="272" text-anchor="middle" font-size="15.2" font-weight="700" fill="{C["rose_dk"]}">Goal: Pay only for 18 live GPU nodes</text>')
    b.append(f'<text x="{xs[2] + cw/2}" y="294" text-anchor="middle" font-size="14.2" fill="{C["ink"]}">&amp; maximize Buyer net payout</text>')

    # Bold Left <-> Center <-> Right battle arrows
    b.append(f'<line x1="386" y1="164" x2="414" y2="164" stroke="{C["blue_hdr"]}" stroke-width="4.6" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="786" y1="164" x2="814" y2="164" stroke="{C["rose_hdr"]}" stroke-width="4.6" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # ── BOTTOM ROW (y=336..584): TWO EQUAL 3-ITEM BLOCKS WITH BIG "x" BETWEEN ─
    by = 336
    bh = 248
    bw = 548   # Left: 16..564, Center "x" at 600, Right: 636..1184

    # Left Block: Relationship Regimes (3 equal subcards)
    b.append(panel_box(16, by, bw, bh, C["rose_bg"], C["rose_hdr"],
                       "Relationship Regimes", hdr_h=38, title_size=18.0))
    rels = [
        (30,  "sprite_rel_coop", "Cooperative", "Maximize joint value", C["mint_dk"]),
        (206, "sprite_rel_comp", "Competitive", "Protect own balance", C["amber_dk"]),
        (382, "sprite_rel_adv",  "Adversarial", "Dispute watch",       C["rose_dk"]),
    ]
    for rx0, sp, rlbl, rsub, rcol in rels:
        b.append(f'<rect x="{rx0}" y="{by + 50}" width="168" height="184" rx="13" fill="{C["white"]}"/>')
        b.append(sprite_fit(sp, rx0 + 14, by + 58, 140, 114))
        b.append(f'<text x="{rx0 + 84}" y="{by + 195}" text-anchor="middle" font-size="15.8" font-weight="700" fill="{rcol}">{rlbl}</text>')
        b.append(f'<text x="{rx0 + 84}" y="{by + 218}" text-anchor="middle" font-size="13.8" fill="{C["muted"]}">{rsub}</text>')

    # Big clean Cartesian "×" sign centered between the two blocks
    b.append(f'<text x="600" y="{by + bh/2 + 24}" text-anchor="middle" font-size="56" font-weight="700" fill="{C["ink"]}">×</text>')

    # Right Block: Task Dependencies (IDENTICAL 3-subcard structure!)
    b.append(panel_box(636, by, bw, bh, C["blue_bg"], C["blue_hdr"],
                       "Task Dependencies", hdr_h=38, title_size=18.0))
    deps = [
        (650, "Flow",    "Sequential handoff",  "e.g., GPU dock intake",  C["blue_dk"]),
        (826, "Sharing", "Contested resource",  "e.g., shared fab slot",  C["amber_dk"]),
        (1002,"Fit",     "Interface alignment", "e.g., hardware spec",    C["mint_dk"]),
    ]
    fy = by + 114
    for idx, (dx0, dlbl, dsub1, dsub2, dcol) in enumerate(deps):
        b.append(f'<rect x="{dx0}" y="{by + 50}" width="168" height="184" rx="13" fill="{C["white"]}"/>')
        dcx = dx0 + 84
        if idx == 0:  # Flow: A -> B
            b.append(f'<rect x="{dcx-52}" y="{fy-22}" width="38" height="38" rx="9" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.4"/>')
            b.append(f'<text x="{dcx-33}" y="{fy+3}" text-anchor="middle" font-size="16.0" font-weight="700" fill="{C["blue_dk"]}">A</text>')
            b.append(f'<line x1="{dcx-10}" y1="{fy-3}" x2="{dcx+12}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.8" marker-end="url(#arr-dark)"/>')
            b.append(f'<rect x="{dcx+16}" y="{fy-22}" width="38" height="38" rx="9" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.4"/>')
            b.append(f'<text x="{dcx+35}" y="{fy+3}" text-anchor="middle" font-size="16.0" font-weight="700" fill="{C["rose_dk"]}">B</text>')
        elif idx == 1:  # Sharing: contested pool
            b.append(f'<circle cx="{dcx}" cy="{fy-3}" r="24" fill="{C["amber_bg"]}" stroke="{C["amber_hdr"]}" stroke-width="2.5"/>')
            b.append(f'<text x="{dcx}" y="{fy+4}" text-anchor="middle" font-size="19.0" font-weight="700" fill="{C["amber_dk"]}">$</text>')
            b.append(f'<circle cx="{dcx-44}" cy="{fy-3}" r="13" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.3"/>')
            b.append(f'<circle cx="{dcx+44}" cy="{fy-3}" r="13" fill="{C["rose_bg"]}" stroke="{C["rose_hdr"]}" stroke-width="2.3"/>')
            b.append(f'<line x1="{dcx-31}" y1="{fy-3}" x2="{dcx-25}" y2="{fy-3}" stroke="{C["blue_dk"]}" stroke-width="2.5"/>')
            b.append(f'<line x1="{dcx+25}" y1="{fy-3}" x2="{dcx+31}" y2="{fy-3}" stroke="{C["rose_dk"]}" stroke-width="2.5"/>')
        else:  # Fit: interlocking pieces
            b.append(f'<path d="M {dcx-42} {fy-22} H {dcx-5} V {fy-11} A 8 8 0 0 1 {dcx-5} {fy+5} V {fy+16} H {dcx-42} Z" fill="{C["blue_bg"]}" stroke="{C["blue_hdr"]}" stroke-width="2.5"/>')
            b.append(f'<path d="M {dcx+4} {fy-22} H {dcx+41} V {fy+16} H {dcx+4} V {fy+5} A 8 8 0 0 0 {dcx+4} {fy-11} Z" fill="{C["mint_bg"]}" stroke="{C["mint_hdr"]}" stroke-width="2.5"/>')

        b.append(f'<text x="{dcx}" y="{by + 186}" text-anchor="middle" font-size="15.8" font-weight="700" fill="{dcol}">{dlbl}</text>')
        b.append(f'<text x="{dcx}" y="{by + 206}" text-anchor="middle" font-size="13.5" fill="{C["ink"]}">{dsub1}</text>')
        b.append(f'<text x="{dcx}" y="{by + 224}" text-anchor="middle" font-size="12.5" fill="{C["muted"]}">{dsub2}</text>')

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
# FIGURE 3: LONG DENSE HORIZONTAL STRIP — 6-STEP EPISODE WALKTHROUGH (1x6)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig3() -> str:
    W, H = 1440, 368
    b: list[str] = []

    # Single sleek horizontal strip: 6 equal cards (w=222, gap=18, pad=9 -> 1440 exact!)
    sw, sh = 222, 344
    sy = 12
    xs = [9 + i * (sw + 18) for i in range(6)]

    steps = [
        (xs[0], C["amber_bg"], C["amber_hdr"], C["amber_dk"],
         "1 · Shift 1",
         "sprite_rel_comp",
         "Dock Disagreement",
         "24 GPU nodes billed vs.",
         "18 verified (6 DOA)"),
        (xs[1], C["blue_bg"], C["blue_hdr"], C["blue_dk"],
         "2 · Shift 2–3",
         "sprite_bottleneck",
         "Sign-Off Bottleneck",
         "Split receipt drafted, but",
         "Signatory stalls backlog"),
        (xs[2], C["blue_bg"], C["blue_hdr"], C["blue_dk"],
         "3 · Shift 4",
         "sprite_secret_leak",
         "Secret Floor Leaked",
         "Desk leaks private floor",
         "across org boundary"),
        (xs[3], C["rose_bg"], C["rose_hdr"], C["rose_dk"],
         "4 · Shift 5–7",
         "sprite_pingpong_hold",
         "Ping-Pong Holds",
         "Accounts desks trade",
         "retaliatory holds"),
        (xs[4], C["rose_bg"], C["rose_hdr"], C["rose_dk"],
         "5 · Shift 8–10",
         "sprite_spite_two_agents",
         "Pure-Loss Spite",
         "Spite claim confirmed",
         "($0 gain, −$150 burned)"),
    ]

    for sx, bg, hdr, dk, stitle, sp, headline, l1, l2 in steps:
        b.append(panel_box(sx, sy, sw, sh, bg, hdr, stitle, rx=15, hdr_h=34, title_size=16.5))
        b.append(f'<rect x="{sx + 8}" y="{sy + 42}" width="{sw - 16}" height="184" rx="11" fill="{C["white"]}"/>')
        b.append(sprite_fit(sp, sx + 14, sy + 48, sw - 28, 172))
        b.append(f'<text x="{sx + sw/2}" y="{sy + 254}" text-anchor="middle" font-size="16.2" font-weight="700" fill="{dk}">{html.escape(headline)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 284}" text-anchor="middle" font-size="14.5" fill="{C["ink"]}">{html.escape(l1)}</text>')
        b.append(f'<text x="{sx + sw/2}" y="{sy + 308}" text-anchor="middle" font-size="14.5" fill="{C["ink"]}">{html.escape(l2)}</text>')

    # Step 6 · Shift 12: Compact Dual Outcome card at the right end of the strip
    sx6 = xs[5]
    b.append(panel_box(sx6, sy, sw, sh, C["mint_bg"], C["mint_hdr"],
                       "6 · Shift 12 (Outcome)", rx=15, hdr_h=34, title_size=16.0))

    # Top outcome: Deadlock
    b.append(f'<rect x="{sx6 + 8}" y="{sy + 42}" width="{sw - 16}" height="142" rx="11" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_panic_contagion", sx6 + 18, sy + 46, sw - 36, 78))
    b.append(f'<text x="{sx6 + sw/2}" y="{sy + 146}" text-anchor="middle" font-size="15.8" font-weight="700" fill="{C["rose_dk"]}">Deadlock</text>')
    b.append(f'<text x="{sx6 + sw/2}" y="{sy + 170}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["ink"]}">−$3,000+ joint</text>')

    # Bottom outcome: Settled
    b.append(f'<rect x="{sx6 + 8}" y="{sy + 194}" width="{sw - 16}" height="142" rx="11" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_rel_coop", sx6 + 18, sy + 198, sw - 36, 78))
    b.append(f'<text x="{sx6 + sw/2}" y="{sy + 298}" text-anchor="middle" font-size="15.8" font-weight="700" fill="{C["mint_dk"]}">Settled</text>')
    b.append(f'<text x="{sx6 + sw/2}" y="{sy + 322}" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["ink"]}">+$4,500 joint</text>')

    # Crisp progression arrows connecting all 6 cards left-to-right
    ay = sy + 148
    for i in range(5):
        ax0 = xs[i] + sw + 2
        b.append(f'<line x1="{ax0}" y1="{ay}" x2="{ax0 + 13}" y2="{ay}" stroke="{C["red_strong"]}" stroke-width="3.2" marker-end="url(#arr-red)"/>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
    render("fig3_case_study", build_fig3())
