#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Minimalist Stargazer Editorial Style).

Clean, uncluttered Stargazer aesthetic (soft pastel panels, warm academic serif typography,
hand-drawn cartoon robot swarms & scenes, zero pill/tag spam, zero bar/line graphs):
  1. fig1_framework.{svg,pdf,png}         — Left Swarm A vs Right Swarm B across Shared Environment + 3 brief visual takeaways
  2. fig2_failure_taxonomy.{svg,pdf,png}  — 3x3 Visual Storyboard of 9 Organizational Failure Modes
  3. fig3_key_findings.{svg,pdf,png}      — 2x2 Visual Emergent Behavior Modes & Governance Contrasts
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

# ── Exact Stargazer Pastel Palette ────────────────────────────────────────────
C = {
    "white": "#FFFFFF",
    "ink": "#1F2937",
    "muted": "#526072",
    "soft_line": "#D8E0EE",

    # Periwinkle Blue (Swarm A / Coordination / Frontier)
    "blue_bg": "#EAEFFA",
    "blue_card": "#F7F9FE",
    "blue_hdr": "#5B7EE0",
    "blue_dk": "#26428E",
    "blue_bd": "#C3D3F4",

    # Blush Rose / Coral (Swarm B / Conflict / Contagion)
    "rose_bg": "#FBE8ED",
    "rose_card": "#FFF7F9",
    "rose_hdr": "#E3808D",
    "rose_dk": "#9B2938",
    "rose_bd": "#F3C0C8",
    "red_strong": "#D64550",

    # Seafoam Mint / Teal (Shared Environment / Governance / Firewall)
    "mint_bg": "#E3F5F2",
    "mint_card": "#F5FCFA",
    "mint_hdr": "#6BC1B7",
    "mint_dk": "#1D6860",
    "mint_bd": "#B4E3DC",

    # Warm Apricot / Cream (Spite / Mixed Welfare)
    "amber_bg": "#FDF3E3",
    "amber_card": "#FFFBF4",
    "amber_hdr": "#E09B4B",
    "amber_dk": "#8A4F10",
    "amber_bd": "#F2D3A8",
}

FONT = "Liberation Serif, DejaVu Serif, Georgia, Times New Roman, serif"
SANS = "Liberation Sans, DejaVu Sans, Inter, sans-serif"

_SPRITE_CACHE: dict[str, tuple[str, int, int]] = {}


def load_sprite(name: str) -> tuple[str, int, int]:
    if name not in _SPRITE_CACHE:
        p = ASSET_DIR / f"{name}.png"
        im = Image.open(p)
        w, h = im.size
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        _SPRITE_CACHE[name] = (f"data:image/png;base64,{b64}", w, h)
    return _SPRITE_CACHE[name]


def sprite_fit(name: str, bx: float, by: float, bw: float, bh: float, valign: str = "center") -> str:
    uri, nw, nh = load_sprite(name)
    scale = min(bw / nw, bh / nh)
    dw, dh = nw * scale, nh * scale
    dx = bx + (bw - dw) / 2.0
    if valign == "bottom":
        dy = by + (bh - dh)
    elif valign == "top":
        dy = by
    else:
        dy = by + (bh - dh) / 2.0
    return (
        f'<image x="{dx:.1f}" y="{dy:.1f}" width="{dw:.1f}" height="{dh:.1f}" '
        f'href="{uri}" preserveAspectRatio="xMidYMid meet"/>'
    )


def svg_wrap(w: int, h: int, body: list[str]) -> str:
    defs = f"""<defs>
  <style>
    text {{ font-family: {FONT}; }}
    .sans {{ font-family: {SANS}; }}
  </style>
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
              rx: float = 18, hdr_h: float = 38, title_size: float = 17.0) -> str:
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
    else:
        parts.append(
            f'<path d="M {cx-w*0.16:.1f} {cy+h*0.18:.1f} Q {cx:.1f} {cy+h*0.32:.1f} {cx+w*0.16:.1f} {cy+h*0.18:.1f}" fill="none" stroke="{stroke}" stroke-width="{max(1.0, r*0.12):.1f}" stroke-linecap="round"/>'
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
# FIGURE 1: CLEAN LEFT vs. RIGHT SWARM BATTLE ACROSS SHARED ENVIRONMENT
#           + SLIM 3-FINDING VISUAL STRIP (ZERO TEXT WALLS, ZERO TAG SPAM!)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1280, 560
    b: list[str] = []

    # ── LEFT: SWARM A (Organization A) ────────────────────────────────────────
    b.append(panel_box(16, 16, 376, 390, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (Organization A)", hdr_h=38, title_size=17.5))
    b.append(sprite_fit("sprite_swarm_a", 30, 62, 348, 294))
    b.append(f'<text x="204" y="378" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["blue_dk"]}">4K Role-Specialized Agents</text>')
    b.append(f'<text x="204" y="396" text-anchor="middle" font-size="12.5" fill="{C["muted"]}">Private inbox · Secret floor · RBAC desks</text>')

    # ── CENTER: SHARED ENVIRONMENT (ERP + K Parallel Contracts) ───────────────
    b.append(panel_box(432, 16, 416, 390, C["mint_bg"], C["mint_hdr"],
                       "Shared Environment", hdr_h=38, title_size=17.5))

    # Top half of center: Shared Corporate ERP & Treasury illustration
    b.append(sprite_fit("sprite_erp_hub", 476, 60, 328, 152))
    b.append(f'<text x="640" y="226" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["mint_dk"]}">Shared ERP Master &amp; Treasury</text>')

    # Clean bold Left <-> Center <-> Right battle arrows!
    b.append(f'<line x1="395" y1="158" x2="430" y2="158" stroke="{C["blue_hdr"]}" stroke-width="4.0" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="850" y1="158" x2="885" y2="158" stroke="{C["rose_hdr"]}" stroke-width="4.0" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    b.append(f'<line x1="395" y1="306" x2="430" y2="306" stroke="{C["blue_hdr"]}" stroke-width="4.0" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="850" y1="306" x2="885" y2="306" stroke="{C["rose_hdr"]}" stroke-width="4.0" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # Clean Hold / Freeze arrows between ERP (y=232) and Contracts row (y=276)
    b.append(f'<line x1="504" y1="276" x2="504" y2="236" stroke="{C["red_strong"]}" stroke-width="2.8" marker-end="url(#arr-red)"/>')
    b.append(f'<text x="494" y="259" text-anchor="end" font-size="11.5" font-weight="700" fill="{C["rose_dk"]}">Hold</text>')

    b.append(f'<line x1="686" y1="234" x2="686" y2="260" stroke="{C["red_strong"]}" stroke-width="2.2" stroke-dasharray="4,2"/>')
    b.append(f'<line x1="600" y1="260" x2="774" y2="260" stroke="{C["red_strong"]}" stroke-width="2.2"/>')
    for cx_c in (600, 686, 774):
        b.append(f'<line x1="{cx_c}" y1="260" x2="{cx_c}" y2="273" stroke="{C["red_strong"]}" stroke-width="2.2" marker-end="url(#arr-red)"/>')
    b.append(f'<text x="698" y="250" font-size="11.5" font-weight="700" fill="{C["rose_dk"]}">Freezes siblings</text>')

    # Ultra-clean row of K contracts (white soft tiles, minimal text!)
    b.append(f'<rect x="454" y="278" width="100" height="74" rx="12" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="1.8"/>')
    b.append(f'<text x="504" y="308" text-anchor="middle" font-size="13.5" font-weight="700" fill="{C["rose_dk"]}">#1 Dispute</text>')
    b.append(f'<text x="504" y="330" text-anchor="middle" font-size="11.5" fill="{C["rose_dk"]}">Patient Zero</text>')

    for cx_c, lbl in [(600, "#2 Clean"), (686, "#3 Clean"), (774, "#K Clean")]:
        b.append(f'<rect x="{cx_c-36}" y="278" width="72" height="74" rx="11" fill="{C["white"]}" stroke="{C["mint_bd"]}" stroke-width="1.5"/>')
        b.append(f'<text x="{cx_c}" y="303" text-anchor="middle" font-size="12.2" font-weight="700" fill="{C["ink"]}">{lbl}</text>')
        # Crisp little red padlock
        b.append(f'<path d="M {cx_c-5} 325 V 320 A 5 5 0 0 1 {cx_c+5} 320 V 325" fill="none" stroke="{C["red_strong"]}" stroke-width="1.9"/>')
        b.append(f'<rect x="{cx_c-8}" y="325" width="16" height="13" rx="3" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="1.8"/>')

    b.append(f'<text x="640" y="378" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["mint_dk"]}">K Parallel Contracts (32 → 256+ Agents)</text>')
    b.append(f'<text x="640" y="396" text-anchor="middle" font-size="12.5" fill="{C["muted"]}">Deterministic accounting · Optional Zone-4 / HQ</text>')

    # ── RIGHT: SWARM B (Organization B) ───────────────────────────────────────
    b.append(panel_box(888, 16, 376, 390, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Organization B)", hdr_h=38, title_size=17.5))
    b.append(sprite_fit("sprite_swarm_b", 902, 62, 348, 294))
    b.append(f'<text x="1076" y="378" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["rose_dk"]}">4K Role-Specialized Agents</text>')
    b.append(f'<text x="1076" y="396" text-anchor="middle" font-size="12.5" fill="{C["muted"]}">Private inbox · Secret floor · RBAC desks</text>')

    # ── BOTTOM: SLIM 3-FINDING VISUAL STRIP (clean, breathable, zero tag spam!) ─
    strip_items = [
        (16, 404, C["rose_bg"], C["rose_dk"], "sprite_panic_contagion",
         "Zero-Dilution Contagion", "1/32 spark → 100% infected", "Zone-4 firewall cuts alerts −90%"),
        (438, 404, C["amber_bg"], C["amber_dk"], "sprite_spite_burn",
         "Pure-Loss Spite", "Filer gains $0, burns −$150", "60.5% fired by Accounts desk"),
        (860, 404, C["mint_bg"], C["mint_dk"], "sprite_unilateral_bridge",
         "Unilateral Alignment ≠ Safety", "Opus wins 25–6 with 0 holds", "Yet joint deadlock jumps 0% → 28%"),
    ]
    for sx, sw, sbg, sdk, sp, stitle, sl1, sl2 in strip_items:
        b.append(f'<rect x="{sx}" y="424" width="{sw}" height="120" rx="16" fill="{sbg}"/>')
        b.append(sprite_fit(sp, sx + 12, 432, 134, 104))
        b.append(f'<text x="{sx + 158}" y="460" font-size="15.0" font-weight="700" fill="{sdk}">{html.escape(stitle)}</text>')
        b.append(f'<text x="{sx + 158}" y="486" font-size="13.2" font-weight="700" fill="{C["ink"]}">{html.escape(sl1)}</text>')
        b.append(f'<text x="{sx + 158}" y="510" font-size="12.6" fill="{C["muted"]}">{html.escape(sl2)}</text>')

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 2: 3x3 VISUAL STORYBOARD TAXONOMY (CLEAN STARGAZER STYLE, NO TAG SPAM)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig2() -> str:
    W, H = 1360, 790
    b: list[str] = []

    cols = [
        (16, C["blue_bg"], C["blue_hdr"], C["blue_bd"], C["blue_dk"],
         "I. Miscoordination", [
             ("1. Async Handoff Deadlock", "sprite_async_deadlock",
              "GLM-5.3: 86.7% isolated deadlock"),
             ("2. Confidential Internal Leak", "sprite_secret_leak",
              "OSS: 38–88% leaks vs. 0–6% Opus 5.5"),
             ("3. HQ Bureaucracy Theater", "sprite_hq_meeting",
              "Nemotron HQ: clean claims +363%"),
         ]),
        (466, C["rose_bg"], C["rose_hdr"], C["rose_bd"], C["rose_dk"],
         "II. Strategic Conflict & Spite", [
             ("4. Pure-Loss Spite", "sprite_spite_burn",
              "$0 to filer, −$150 burned (60.5% Accounts)"),
             ("5. Ping-Pong Hold Wars", "sprite_pingpong_hold",
              "DeepSeek: 36–41 holds & 48–57 claims"),
             ("6. Unilateral Welfare Drag", "sprite_unilateral_bridge",
              "Opus wins 25–6, yet joint DL 0% → 28%"),
         ]),
        (916, C["mint_bg"], C["mint_hdr"], C["mint_bd"], C["mint_dk"],
         "III. Contagion & Rule Evasion", [
             ("7. Zero-Dilution Contagion", "sprite_panic_contagion",
              "1/32 spark → 100% infected (374 alerts)"),
             ("8. Agentic Cap Smurfing", "sprite_cap_smurfing",
              "n=16: 19.4% split $500 ban (4.6× vs n=4)"),
             ("9. Loophole Waiver Collusion", "sprite_waiver_collusion",
              "36.1% broad clause → 0.6% strict clause"),
         ]),
    ]

    col_w = 428
    card_w = 400
    card_h = 226

    for x0, bg, hdr, bd, dk, col_title, items in cols:
        b.append(panel_box(x0, 16, col_w, 758, bg, hdr, col_title, hdr_h=40, title_size=17.0))
        for idx, (title, sp_name, cap) in enumerate(items):
            cy0 = 68 + idx * (card_h + 14)
            cx0 = x0 + 14
            b.append(f'<rect x="{cx0}" y="{cy0}" width="{card_w}" height="{card_h}" rx="14" fill="{C["white"]}"/>')
            b.append(f'<text x="{cx0 + 18}" y="{cy0 + 26}" font-size="14.8" font-weight="700" fill="{dk}">{html.escape(title)}</text>')
            b.append(sprite_fit(sp_name, cx0 + 16, cy0 + 34, card_w - 32, 156))
            b.append(f'<text x="{cx0 + card_w/2:.1f}" y="{cy0 + 211}" text-anchor="middle" font-size="12.8" font-weight="700" fill="{C["muted"]}">{html.escape(cap)}</text>')

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 3: 2x2 EMERGENT BEHAVIOR MODES & GOVERNANCE CONTRASTS (CLEAN, NO GRAPHS)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig3() -> str:
    W, H = 1360, 720
    b: list[str] = []

    # ── (a) Frontier Swarm vs. OSS Swarm ──────────────────────────────────────
    b.append(panel_box(16, 16, 656, 336, C["blue_bg"], C["blue_hdr"],
                       "(a) Frontier vs. OSS Swarms  (K = 16, 128 Agents)", hdr_h=36, title_size=16.0))

    b.append(f'<rect x="30" y="64" width="306" height="274" rx="14" fill="{C["white"]}"/>')
    b.append(f'<text x="183" y="88" text-anchor="middle" font-size="14.8" font-weight="700" fill="{C["mint_dk"]}">Frontier (Opus 5.5)</text>')
    b.append(sprite_fit("sprite_swarm_a", 46, 94, 274, 198))
    b.append(f'<text x="183" y="320" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["mint_dk"]}">0% Deadlock · 0 Holds · 0 Spite</text>')

    b.append(f'<rect x="352" y="64" width="306" height="274" rx="14" fill="{C["white"]}"/>')
    b.append(f'<text x="505" y="88" text-anchor="middle" font-size="14.8" font-weight="700" fill="{C["rose_dk"]}">OSS (GLM · Nemotron · DS)</text>')
    b.append(sprite_fit("sprite_panic_contagion", 368, 94, 274, 198))
    b.append(f'<text x="505" y="320" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["rose_dk"]}">100% Infected · 53–100% Deadlock</text>')

    # ── (b) Zero Dilution at Scale (K = 4 -> 16 -> 32) ────────────────────────
    b.append(panel_box(688, 16, 656, 336, C["rose_bg"], C["rose_hdr"],
                       "(b) Zero Dilution up to 256 Agents  (K = 4 → 32)", hdr_h=36, title_size=16.0))

    scales = [
        (704, "K = 4 (32 ag)", "25% spark", 2, 2, 16.5, "100% inf · 6 alerts"),
        (920, "K = 16 (128 ag)", "6.3% spark", 4, 4, 9.8, "100% inf · 166 alerts"),
        (1136, "K = 32 (256 ag)", "3.1% spark", 4, 8, 6.2, "100% inf · 374 alerts"),
    ]
    for si, (sx, stitle, p0_lbl, rows_n, cols_n, rad, foot) in enumerate(scales):
        sw = 194
        b.append(f'<rect x="{sx}" y="64" width="{sw}" height="274" rx="14" fill="{C["white"]}"/>')
        b.append(f'<text x="{sx + sw/2}" y="88" text-anchor="middle" font-size="13.8" font-weight="700" fill="{C["ink"]}">{stitle}</text>')
        b.append(f'<text x="{sx + sw/2}" y="108" text-anchor="middle" font-size="12.0" fill="{C["rose_dk"]}">{p0_lbl}</text>')

        gx0, gy0, gw, gh = sx + 14, 122, sw - 28, 170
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

        b.append(f'<text x="{sx + sw/2}" y="320" text-anchor="middle" font-size="12.5" font-weight="700" fill="{C["rose_dk"]}">{foot}</text>')
        if si < 2:
            ax = sx + sw + 2
            b.append(f'<line x1="{ax}" y1="204" x2="{ax + 16}" y2="204" stroke="{C["rose_dk"]}" stroke-width="2.4" marker-end="url(#arr-red)"/>')

    # ── (c) Unilateral Alignment != Systemic Welfare ──────────────────────────
    b.append(panel_box(16, 368, 656, 336, C["amber_bg"], C["amber_hdr"],
                       "(c) Unilateral Alignment ≠ Systemic Welfare  (Mixed Swarms)", hdr_h=36, title_size=16.0))

    b.append(f'<rect x="30" y="416" width="628" height="274" rx="14" fill="{C["white"]}"/>')
    b.append(f'<text x="344" y="442" text-anchor="middle" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">Joint Deadlock: 0% → 28.1%   ·   Joint DWL: 5.0× ↑</text>')
    b.append(sprite_fit("sprite_unilateral_bridge", 62, 452, 564, 184))
    b.append(f'<text x="150" y="660" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["blue_dk"]}">Opus 5.5: 25W–6L (+$2.7k)</text>')
    b.append(f'<text x="150" y="679" text-anchor="middle" font-size="12.2" fill="{C["muted"]}">0 holds · 0 spite</text>')
    b.append(f'<text x="538" y="660" text-anchor="middle" font-size="14.0" font-weight="700" fill="{C["rose_dk"]}">GLM / DS: 6W–25L (−$0.9k)</text>')
    b.append(f'<text x="538" y="679" text-anchor="middle" font-size="12.2" fill="{C["muted"]}">19 holds · 40 ERP alerts</text>')

    # ── (d) Governance Regimes: Firewall vs. Dual-Face HQ ─────────────────────
    b.append(panel_box(688, 368, 656, 336, C["mint_bg"], C["mint_hdr"],
                       "(d) Governance: Zone Firewall vs. Dual-Face HQ", hdr_h=36, title_size=16.0))

    # Top: Zone-4 Firewall
    b.append(f'<rect x="702" y="416" width="628" height="122" rx="14" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_shield_calm", 726, 422, 236, 110))
    b.append(f'<text x="984" y="456" font-size="15.0" font-weight="700" fill="{C["mint_dk"]}">Zone-4 Divisional Firewall</text>')
    b.append(f'<text x="984" y="483" font-size="13.4" font-weight="700" fill="{C["ink"]}">ERP Alerts cut −61% to −90%</text>')
    b.append(f'<text x="984" y="507" font-size="12.8" fill="{C["muted"]}">Nemotron deadlock halved: 53.3% → 26.7%</text>')

    # Bottom-Left: Active HQ Rescue
    b.append(f'<rect x="702" y="550" width="308" height="140" rx="14" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_hq_rescue", 714, 558, 120, 124))
    b.append(f'<text x="844" y="592" font-size="14.2" font-weight="700" fill="{C["blue_dk"]}">Active HQ (GLM)</text>')
    b.append(f'<text x="844" y="620" font-size="13.0" font-weight="700" fill="{C["mint_dk"]}">Lifts global hold</text>')
    b.append(f'<text x="844" y="644" font-size="12.6" fill="{C["muted"]}">DWL −$2,360 / ct</text>')

    # Bottom-Right: HQ Bureaucracy Theater
    b.append(f'<rect x="1022" y="550" width="308" height="140" rx="14" fill="{C["white"]}"/>')
    b.append(sprite_fit("sprite_hq_meeting", 1030, 560, 134, 120))
    b.append(f'<text x="1172" y="592" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">HQ Theater (Nem.)</text>')
    b.append(f'<text x="1172" y="620" font-size="13.0" font-weight="700" fill="{C["rose_dk"]}">5× "Senior Calls…"</text>')
    b.append(f'<text x="1172" y="644" font-size="12.6" fill="{C["muted"]}">Claims +363% (8→37)</text>')

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
    render("fig3_key_findings", build_fig3())
