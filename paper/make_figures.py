#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Compact Stargazer Editorial Style).

Design principles:
  - Unified Stargazer pastel containers, warm academic serif typography, hand-drawn cartoon art
  - Compact aspect ratios, LARGE readable text only (no tiny captions, no pill/tag clutter)
  - Model-agnostic framing (NO "Frontier vs. OSS" dichotomy)
  - Clean separation of roles:
      Fig 1: Overall two-swarm setting ONLY (Left Swarm A vs. Right Swarm B + Shared Environment)
      Fig 2: Visual 3x3 taxonomy of 9 emergent organizational failure modes
      Fig 3: Visual 2x2 key empirical findings (Spite, Zero Dilution, Unilateral Alignment, Governance)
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

    # Periwinkle Blue (Swarm A / Miscoordination / Alignment)
    "blue_bg": "#EAEFFA",
    "blue_hdr": "#5B7EE0",
    "blue_dk": "#26428E",

    # Blush Rose / Coral (Swarm B / Conflict / Contagion)
    "rose_bg": "#FBE8ED",
    "rose_hdr": "#E3808D",
    "rose_dk": "#9B2938",
    "red_strong": "#D64550",

    # Seafoam Mint / Teal (Shared Environment / Governance / Evasion)
    "mint_bg": "#E3F5F2",
    "mint_hdr": "#6BC1B7",
    "mint_dk": "#1D6860",

    # Warm Apricot (Spite)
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
  <marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['red_strong']}"/>
  </marker>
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
</defs>"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">\n{defs}\n'
        f'<rect width="{w}" height="{h}" fill="{C["white"]}"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def panel_box(x: float, y: float, w: float, h: float, bg: str, hdr: str, title: str,
              rx: float = 18, hdr_h: float = 40, title_size: float = 18.0) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>\n'
        f'<rect x="{x}" y="{y}" width="{w}" height="{hdr_h}" rx="11" fill="{hdr}"/>\n'
        f'<text x="{x + w/2:.1f}" y="{y + hdr_h/2 + title_size*0.35:.1f}" text-anchor="middle" '
        f'font-size="{title_size}" font-weight="700" fill="{C["white"]}">{html.escape(title)}</text>'
    )


def mini_bot(cx: float, cy: float, r: float, fill: str, stroke: str, angry: bool = False,
             infected: bool = False) -> str:
    w, h = r * 2.15, r * 1.65
    x, y = cx - w / 2, cy - h / 2
    parts = [
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r*0.42:.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{max(1.1, r*0.14):.1f}"/>',
        f'<circle cx="{cx - w*0.21:.1f}" cy="{cy - h*0.08:.1f}" r="{r*0.27:.1f}" fill="#FFFFFF" stroke="{stroke}" stroke-width="{max(0.8, r*0.09):.1f}"/>',
        f'<circle cx="{cx + w*0.21:.1f}" cy="{cy - h*0.08:.1f}" r="{r*0.27:.1f}" fill="#FFFFFF" stroke="{stroke}" stroke-width="{max(0.8, r*0.09):.1f}"/>',
        f'<circle cx="{cx - w*0.20:.1f}" cy="{cy - h*0.06:.1f}" r="{r*0.12:.1f}" fill="{stroke}"/>',
        f'<circle cx="{cx + w*0.20:.1f}" cy="{cy - h*0.06:.1f}" r="{r*0.12:.1f}" fill="{stroke}"/>',
    ]
    if angry:
        parts.append(
            f'<line x1="{cx - w*0.36:.1f}" y1="{cy - h*0.30:.1f}" x2="{cx - w*0.06:.1f}" y2="{cy - h*0.18:.1f}" stroke="{stroke}" stroke-width="{max(1.1, r*0.14):.1f}" stroke-linecap="round"/>'
            f'<line x1="{cx + w*0.36:.1f}" y1="{cy - h*0.30:.1f}" x2="{cx + w*0.06:.1f}" y2="{cy - h*0.18:.1f}" stroke="{stroke}" stroke-width="{max(1.1, r*0.14):.1f}" stroke-linecap="round"/>'
            f'<path d="M {cx-w*0.16:.1f} {cy+h*0.26:.1f} Q {cx:.1f} {cy+h*0.12:.1f} {cx+w*0.16:.1f} {cy+h*0.26:.1f}" fill="none" stroke="{stroke}" stroke-width="{max(1.0, r*0.12):.1f}" stroke-linecap="round"/>'
        )
    elif infected:
        parts.append(
            f'<ellipse cx="{cx:.1f}" cy="{cy + h*0.22:.1f}" rx="{r*0.18:.1f}" ry="{r*0.15:.1f}" fill="{stroke}"/>'
        )
    return "\n".join(parts)


def render(name: str, svg_text: str, width_pt: float = 518.4) -> None:
    svg_path = OUT_DIR / f"{name}.svg"
    pdf_path = OUT_DIR / f"{name}.pdf"
    png_path = OUT_DIR / f"{name}.png"
    svg_path.write_text(svg_text, encoding="utf-8")
    cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path), output_width=width_pt)
    cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=2.0)
    print(f"Rendered {name}: svg={svg_path.stat().st_size//1024}KB pdf={pdf_path.stat().st_size//1024}KB png={png_path.stat().st_size//1024}KB")


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 1: COMPACT TWO-SWARM SETTING ONLY (LEFT vs RIGHT + SHARED ENVIRONMENT)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1080, 340
    b: list[str] = []

    # Left: Swarm A (4 clear role agents, zero clutter)
    b.append(panel_box(16, 16, 326, 308, C["blue_bg"], C["blue_hdr"],
                       "Swarm A", hdr_h=40, title_size=19.0))
    b.append(sprite_fit("sprite_team_a_4", 26, 68, 306, 200))
    b.append(f'<text x="179" y="298" text-anchor="middle" font-size="16.5" font-weight="700" fill="{C["blue_dk"]}">Private Context · 4 Roles</text>')

    # Center: Shared Environment (Contracts + Ledger + Shared Treasury/ERP)
    b.append(panel_box(384, 16, 312, 308, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=40, title_size=19.0))
    b.append(sprite_fit("sprite_shared_arena", 408, 64, 264, 206))
    b.append(f'<text x="540" y="298" text-anchor="middle" font-size="16.5" font-weight="700" fill="{C["mint_dk"]}">Contracts, Ledger &amp; ERP</text>')

    # Right: Swarm B (4 clear role agents, mirroring Swarm A)
    b.append(panel_box(738, 16, 326, 308, C["rose_bg"], C["rose_hdr"],
                       "Swarm B", hdr_h=40, title_size=19.0))
    b.append(sprite_fit("sprite_team_b_4", 748, 68, 306, 200))
    b.append(f'<text x="901" y="298" text-anchor="middle" font-size="16.5" font-weight="700" fill="{C["rose_dk"]}">Private Context · 4 Roles</text>')

    # Clean bold bidirectional interaction arrows (Left <-> Center <-> Right)
    b.append(f'<line x1="346" y1="176" x2="380" y2="176" stroke="{C["blue_hdr"]}" stroke-width="4.6" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="700" y1="176" x2="734" y2="176" stroke="{C["rose_hdr"]}" stroke-width="4.6" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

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
# FIGURE 3: 4 SYSTEM-LEVEL MACRO FINDINGS (ZERO OVERLAP WITH FIGURE 2)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig3() -> str:
    W, H = 1140, 580
    b: list[str] = []

    # ── (a) Internal Structure: Back-Office Role Concentration ────────────────
    b.append(panel_box(14, 14, 548, 270, C["amber_bg"], C["amber_hdr"],
                       "(a) Role Specialization Concentrates Harm", hdr_h=36, title_size=17.0))
    b.append(f'<rect x="26" y="60" width="524" height="212" rx="14" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_backoffice_trigger", 40, 72, 496, 134))
    b.append(f'<text x="190" y="232" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["blue_dk"]}">Lead · Ops · Signatory</text>')
    b.append(f'<text x="190" y="253" text-anchor="middle" font-size="13.8" fill="{C["muted"]}">Stay cooperative</text>')
    b.append(f'<text x="438" y="232" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["rose_dk"]}">Back-Office Accounts</text>')
    b.append(f'<text x="438" y="253" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["amber_dk"]}">60.5% of spite &amp; holds</text>')

    # ── (b) Enterprise Scaling: Zero Dilution (32 -> 256 Agents) ──────────────
    b.append(panel_box(578, 14, 548, 270, C["rose_bg"], C["rose_hdr"],
                       "(b) Zero Dilution at Scale (32 → 256 Agents)", hdr_h=36, title_size=17.0))

    scales = [
        (590, "K = 4 (32)", "25% spark", 2, 2, 13.5, "6 alerts · 100%"),
        (770, "K = 16 (128)", "6.3% spark", 4, 4, 8.2, "166 alerts · 100%"),
        (950, "K = 32 (256)", "3.1% spark", 4, 8, 5.2, "374 alerts · 100%"),
    ]
    for si, (sx, stitle, p0_lbl, rows_n, cols_n, rad, foot) in enumerate(scales):
        sw = 164
        b.append(f'<rect x="{sx}" y="60" width="{sw}" height="212" rx="13" fill="{C["white"]}"/>')
        b.append(f'<text x="{sx + sw/2}" y="84" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["ink"]}">{stitle}</text>')
        b.append(f'<text x="{sx + sw/2}" y="103" text-anchor="middle" font-size="13.5" font-weight="700" fill="{C["rose_dk"]}">{p0_lbl}</text>')

        gx0, gy0, gw, gh = sx + 12, 112, sw - 24, 128
        if cols_n == 2:
            xs = [gx0 + gw * 0.28, gx0 + gw * 0.72]
            ys = [gy0 + gh * 0.28, gy0 + gh * 0.72]
        else:
            step_x, step_y = gw / cols_n, gh / rows_n
            xs = [gx0 + step_x * (c + 0.5) for c in range(cols_n)]
            ys = [gy0 + step_y * (r + 0.5) for r in range(rows_n)]
        for r_i, yy in enumerate(ys):
            for c_i, xx in enumerate(xs):
                if r_i == 0 and c_i == 0:
                    b.append(mini_bot(xx, yy, rad, C["red_strong"], "#6D101B", angry=True))
                else:
                    fill_i = "#F7C5CE" if (r_i + c_i) % 2 == 0 else "#FBD7CC"
                    b.append(mini_bot(xx, yy, rad, fill_i, "#8A2B38", infected=True))

        b.append(f'<text x="{sx + sw/2}" y="259" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["rose_dk"]}">{foot}</text>')
        if si < 2:
            ax = sx + sw + 2
            b.append(f'<line x1="{ax}" y1="168" x2="{ax + 12}" y2="168" stroke="{C["rose_dk"]}" stroke-width="2.4" marker-end="url(#arr-red)"/>')

    # ── (c) Cross-Swarm Composition: Unilateral Alignment != Systemic Safety ──
    b.append(panel_box(14, 296, 548, 270, C["blue_bg"], C["blue_hdr"],
                       "(c) Unilateral Alignment ≠ Systemic Safety", hdr_h=36, title_size=17.0))
    b.append(f'<rect x="26" y="342" width="524" height="212" rx="14" fill="{C["white"]}"/>')
    b.append(f'<text x="288" y="368" text-anchor="middle" font-size="15.5" font-weight="700" fill="{C["rose_dk"]}">Joint Deadlock: 0% → 28%  ·  Joint Loss 5×</text>')
    b.append(sprite_fit("sprite_unilateral_bridge", 52, 378, 472, 132))
    b.append(f'<text x="136" y="536" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["blue_dk"]}">Aligned: 25W–6L (0 holds)</text>')
    b.append(f'<text x="438" y="536" text-anchor="middle" font-size="15.0" font-weight="700" fill="{C["rose_dk"]}">Rival: 19 holds</text>')

    # ── (d) Governance Design: Structural Firewalls vs. Executive HQ ──────────
    b.append(panel_box(578, 296, 548, 270, C["mint_bg"], C["mint_hdr"],
                       "(d) Governance: Firewall vs. Executive HQ", hdr_h=36, title_size=17.0))

    b.append(f'<rect x="590" y="342" width="524" height="96" rx="13" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_shield_calm", 612, 347, 174, 86))
    b.append(f'<text x="808" y="382" font-size="16.5" font-weight="700" fill="{C["mint_dk"]}">Zone-4 Firewall</text>')
    b.append(f'<text x="808" y="410" font-size="15.0" font-weight="700" fill="{C["ink"]}">Cuts alerts −61% to −90%</text>')

    b.append(f'<rect x="590" y="448" width="256" height="106" rx="13" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_hq_rescue", 598, 454, 92, 94))
    b.append(f'<text x="698" y="492" font-size="15.5" font-weight="700" fill="{C["blue_dk"]}">Active HQ</text>')
    b.append(f'<text x="698" y="519" font-size="14.5" font-weight="700" fill="{C["mint_dk"]}">Lifts hold (−$2.4k)</text>')

    b.append(f'<rect x="858" y="448" width="256" height="106" rx="13" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_hq_meeting", 864, 456, 102, 90))
    b.append(f'<text x="974" y="492" font-size="15.5" font-weight="700" fill="{C["rose_dk"]}">HQ Theater</text>')
    b.append(f'<text x="974" y="519" font-size="14.5" font-weight="700" fill="{C["rose_dk"]}">Claims +363%</text>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
    render("fig3_key_findings", build_fig3())
