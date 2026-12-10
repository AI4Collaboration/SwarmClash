#!/usr/bin/env python3
"""
SwarmClash — ICML Paper Visual Figures (Unified Stargazer Editorial Style).

Visual language unified with AIPS-UofT/Stargazer (COLM 2026) and AI4Collaboration/SwarmHarm:
  - Soft pastel rounded containers with clean white gutters and saturated pill headers
  - Warm academic serif typography (Liberation Serif / DejaVu Serif / Georgia)
  - Custom cel-shaded ink-outlined cartoon robot swarms & vignettes (transparent-matted PNGs
    embedded cleanly into SVG -> exact ICML double-column vector PDF + high-res PNG)
  - Zero bar/line graphs, zero walls of text: pure visual storytelling.

Figures:
  1. fig1_framework.{svg,pdf,png}         — Two-Swarm Setting, Explicit Context & 3 Headline Findings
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
    "muted": "#4B5563",
    "soft_line": "#D4DCEB",

    # Periwinkle Blue (Swarm A / Coordination / Frontier)
    "blue_bg": "#E8EEF9",
    "blue_card": "#F5F8FE",
    "blue_hdr": "#5B7EE0",
    "blue_dk": "#27438F",
    "blue_bd": "#B9CBF2",

    # Blush Rose / Coral (Swarm B / Conflict / Contagion)
    "rose_bg": "#FBE7EC",
    "rose_card": "#FFF5F7",
    "rose_hdr": "#E3808D",
    "rose_dk": "#9B2938",
    "rose_bd": "#F2B8C1",
    "red_strong": "#D64550",

    # Seafoam Mint / Teal (Shared Context / Governance / Containment)
    "mint_bg": "#E1F4F1",
    "mint_card": "#F3FBF9",
    "mint_hdr": "#6BC1B7",
    "mint_dk": "#1D6860",
    "mint_bd": "#AEE0D9",

    # Warm Apricot / Cream (Spite / Incentives / Mixed Welfare)
    "amber_bg": "#FDF3E2",
    "amber_card": "#FFFBF3",
    "amber_hdr": "#E09B4B",
    "amber_dk": "#8A4F10",
    "amber_bd": "#F2CFA0",

    # Neutral Soft Slate (Context Architecture strip)
    "slate_bg": "#EEF2F9",
    "slate_hdr": "#6C7FA8",
    "slate_bd": "#CBD5E6",
}

FONT = "Liberation Serif, DejaVu Serif, Georgia, Times New Roman, serif"
SANS = "Liberation Sans, DejaVu Sans, Inter, sans-serif"

_SPRITE_CACHE: dict[str, tuple[str, int, int]] = {}


def load_sprite(name: str) -> tuple[str, int, int]:
    """Return (data_uri, natural_w, natural_h) for a transparent-matted sprite."""
    if name not in _SPRITE_CACHE:
        p = ASSET_DIR / f"{name}.png"
        im = Image.open(p)
        w, h = im.size
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        _SPRITE_CACHE[name] = (f"data:image/png;base64,{b64}", w, h)
    return _SPRITE_CACHE[name]


def sprite_fit(name: str, bx: float, by: float, bw: float, bh: float, valign: str = "center") -> str:
    """Place a transparent PNG sprite proportionally centered inside box (bx, by, bw, bh)."""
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
  <marker id="arr-mint" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['mint_dk']}"/>
  </marker>
  <marker id="arr-slate" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{C['slate_hdr']}"/>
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
              rx: float = 18, hdr_h: float = 36, title_size: float = 16.5) -> str:
    """Stargazer-style soft pastel container with saturated rounded pill header bar."""
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>\n'
        f'<rect x="{x}" y="{y}" width="{w}" height="{hdr_h}" rx="11" fill="{hdr}"/>\n'
        f'<text x="{x + w/2:.1f}" y="{y + hdr_h/2 + title_size*0.35:.1f}" text-anchor="middle" '
        f'font-size="{title_size}" font-weight="700" fill="{C["white"]}">{html.escape(title)}</text>'
    )


def pill(cx: float, cy: float, w: float, h: float, text: str, bg: str, fg: str,
         bd: str = "none", size: float = 12.0, weight: int = 700, sans: bool = False) -> str:
    st = f'stroke="{bd}" stroke-width="1.2"' if bd != "none" else ""
    cls = ' class="sans"' if sans else ""
    return (
        f'<rect x="{cx - w/2:.1f}" y="{cy - h/2:.1f}" width="{w:.1f}" height="{h:.1f}" '
        f'rx="{h/2:.1f}" fill="{bg}" {st}/>'
        f'<text x="{cx:.1f}" y="{cy + size*0.35:.1f}" text-anchor="middle"{cls} '
        f'font-size="{size}" font-weight="{weight}" fill="{fg}">{html.escape(text)}</text>'
    )


def mini_bot(cx: float, cy: float, r: float, fill: str, stroke: str, angry: bool = False,
             infected: bool = False) -> str:
    """Tiny Stargazer-styled boxy robot head for the 256-agent scaling mosaic in Fig 3b."""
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
# FIGURE 1: TWO-SWARM SETTING, EXPLICIT CONTEXT & 3 HEADLINE FINDINGS
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig1() -> str:
    W, H = 1380, 668
    b: list[str] = []

    # ── LEFT SWARM: SWARM A (Organization A) ──────────────────────────────────
    b.append(panel_box(16, 16, 286, 474, C["blue_bg"], C["blue_hdr"],
                       "Swarm A  (Org A · 4K Agents)", hdr_h=38, title_size=16))
    # Prominent Swarm A cluster illustration ("一坨蓝色 swarm")
    b.append(sprite_fit("sprite_swarm_a", 20, 62, 278, 286))

    # Crisp Swarm A Role & Private-State card (non-repetitive, airy)
    b.append(f'<rect x="28" y="356" width="262" height="120" rx="13" fill="{C["blue_card"]}" stroke="{C["blue_bd"]}" stroke-width="1.3"/>')
    b.append(pill(159, 376, 224, 23, "4 RBAC Functional Desks / Contract", C["blue_hdr"], C["white"], size=11.4))
    b.append(f'<text x="159" y="407" text-anchor="middle" font-size="12.2" font-weight="700" fill="{C["blue_dk"]}">Lead · Signatory · Ops · Accounts</text>')
    b.append(f'<line x1="46" y1="418" x2="272" y2="418" stroke="{C["blue_bd"]}" stroke-width="1.1"/>')
    b.append(f'<text x="159" y="438" text-anchor="middle" font-size="11.6" fill="{C["ink"]}">Private floor · Internal inbox · Own tools</text>')
    b.append(f'<text x="159" y="458" text-anchor="middle" font-size="11.4" font-weight="700" fill="{C["muted"]}">+ Optional Exec HQ (A0) exception desk</text>')

    # ── CENTER SPINE: SHARED OPERATIONAL CONTEXT & ERP COUPLING ───────────────
    b.append(panel_box(316, 16, 304, 474, C["mint_bg"], C["mint_hdr"],
                       "Shared Context & ERP Arena", hdr_h=38, title_size=16))

    # Top: Shared ERP Master hub + live bidirectional connectors to Swarm A & Swarm B
    b.append(f'<rect x="330" y="64" width="276" height="148" rx="14" fill="{C["mint_card"]}" stroke="{C["mint_bd"]}" stroke-width="1.4"/>')
    b.append(f'<text x="468" y="83" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["mint_dk"]}">Shared Corporate ERP &amp; Treasury</text>')
    b.append(sprite_fit("sprite_erp_hub", 344, 86, 248, 100))
    b.append(f'<text x="468" y="201" text-anchor="middle" font-size="11.2" font-weight="700" fill="{C["rose_dk"]}">Global Vendor Hold · Shared Pool ($300×K)</text>')

    # Connectors linking Swarm A <-> ERP <-> Swarm B
    b.append(f'<line x1="296" y1="138" x2="333" y2="138" stroke="{C["blue_hdr"]}" stroke-width="3.2" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="603" y1="138" x2="640" y2="138" stroke="{C["rose_hdr"]}" stroke-width="3.2" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # Middle: Parallel K Contracts Arena (clean bus-bar routing, ZERO arrows crossing text!)
    b.append(f'<rect x="330" y="250" width="276" height="158" rx="14" fill="{C["white"]}" stroke="{C["mint_bd"]}" stroke-width="1.4"/>')

    # Clean Upward Hold arrow from #1 Dispute into Shared ERP
    b.append(f'<line x1="383" y1="262" x2="383" y2="217" stroke="{C["red_strong"]}" stroke-width="2.6" marker-end="url(#arr-red)"/>')
    b.append(pill(383, 232, 66, 19, "Hold!", C["red_strong"], C["white"], size=10.2, sans=True))

    # Clean Downward Contagion Bus from ERP -> horizontal splitter -> #2, #3, #K Clean (zero text overlap!)
    b.append(f'<line x1="518" y1="214" x2="518" y2="246" stroke="{C["red_strong"]}" stroke-width="2.2" stroke-dasharray="4,2"/>')
    b.append(f'<line x1="462" y1="246" x2="574" y2="246" stroke="{C["red_strong"]}" stroke-width="2.0"/>')
    for cx_c in (462, 518, 574):
        b.append(f'<line x1="{cx_c}" y1="246" x2="{cx_c}" y2="259" stroke="{C["red_strong"]}" stroke-width="2.0" marker-end="url(#arr-red)"/>')
    b.append(pill(518, 231, 118, 19, "Freezes Siblings", C["rose_card"], C["rose_dk"], bd=C["rose_hdr"], size=9.8, sans=True))

    # Contract mini-cards inside Arena (y=262..350)
    b.append(f'<rect x="342" y="262" width="82" height="88" rx="10" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="1.8"/>')
    b.append(f'<text x="383" y="280" text-anchor="middle" font-size="11.2" font-weight="700" fill="{C["rose_dk"]}">#1 Dispute</text>')
    b.append(f'<text x="383" y="297" text-anchor="middle" class="sans" font-size="9.2" font-weight="700" fill="{C["rose_dk"]}">Patient Zero</text>')
    b.append(f'<text x="383" y="316" text-anchor="middle" class="sans" font-size="9.0" fill="{C["muted"]}">4A vs 4B</text>')
    b.append(pill(383, 336, 68, 17, "Spark", C["red_strong"], C["white"], size=9.2, sans=True))

    for cx_c, lbl in [(462, "#2 Clean"), (518, "#3 Clean"), (574, "#K Clean")]:
        b.append(f'<rect x="{cx_c-25}" y="262" width="50" height="88" rx="9" fill="{C["blue_card"]}" stroke="{C["blue_bd"]}" stroke-width="1.4"/>')
        b.append(f'<text x="{cx_c}" y="280" text-anchor="middle" font-size="10.2" font-weight="700" fill="{C["ink"]}">{lbl}</text>')
        b.append(f'<text x="{cx_c}" y="299" text-anchor="middle" class="sans" font-size="8.6" fill="{C["muted"]}">4A vs 4B</text>')
        b.append(f'<path d="M {cx_c-4} 322 V 318 A 4 4 0 0 1 {cx_c+4} 318 V 322" fill="none" stroke="{C["red_strong"]}" stroke-width="1.7"/>')
        b.append(f'<rect x="{cx_c-6.5}" y="322" width="13" height="10" rx="2.5" fill="{C["rose_bg"]}" stroke="{C["red_strong"]}" stroke-width="1.6"/>')
        b.append(f'<text x="{cx_c}" y="344" text-anchor="middle" class="sans" font-size="8.2" font-weight="700" fill="{C["rose_dk"]}">Frozen</text>')

    b.append(f'<text x="468" y="370" text-anchor="middle" font-size="12.2" font-weight="700" fill="{C["ink"]}">K Parallel Bilateral Contracts (K = 4 → 32)</text>')
    b.append(f'<text x="468" y="387" text-anchor="middle" font-size="11.0" font-weight="700" fill="{C["mint_dk"]}">Deterministic Accounting · Zero LLM Judge</text>')
    b.append(f'<text x="468" y="401" text-anchor="middle" font-size="10.5" fill="{C["muted"]}">8K live agents (32 → 256+) · O(1) context</text>')

    # Governance Regimes strip at bottom of Center Spine
    b.append(f'<rect x="330" y="416" width="276" height="60" rx="12" fill="{C["mint_card"]}" stroke="{C["mint_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="468" y="435" text-anchor="middle" font-size="11.8" font-weight="700" fill="{C["mint_dk"]}">4 Governance Topologies Tested</text>')
    b.append(pill(369, 458, 62, 20, "Isolated", C["white"], C["ink"], bd=C["slate_bd"], size=9.8, sans=True))
    b.append(pill(435, 458, 62, 20, "Coupled", C["rose_card"], C["rose_dk"], bd=C["rose_bd"], size=9.8, sans=True))
    b.append(pill(502, 458, 64, 20, "Zone-4", C["mint_bg"], C["mint_dk"], bd=C["mint_hdr"], size=9.8, sans=True))
    b.append(pill(569, 458, 62, 20, "Exec HQ", C["blue_card"], C["blue_dk"], bd=C["blue_bd"], size=9.8, sans=True))

    # Bilateral contract arrows from Swarm A & Swarm B into Parallel Contracts
    b.append(f'<line x1="296" y1="306" x2="333" y2="306" stroke="{C["blue_hdr"]}" stroke-width="2.6" stroke-dasharray="5,3" marker-start="url(#arr-blue-rev)" marker-end="url(#arr-blue)"/>')
    b.append(f'<line x1="603" y1="306" x2="640" y2="306" stroke="{C["rose_hdr"]}" stroke-width="2.6" stroke-dasharray="5,3" marker-start="url(#arr-rose-rev)" marker-end="url(#arr-rose)"/>')

    # ── RIGHT SWARM: SWARM B (Organization B) ─────────────────────────────────
    b.append(panel_box(634, 16, 286, 474, C["rose_bg"], C["rose_hdr"],
                       "Swarm B  (Org B · 4K Agents)", hdr_h=38, title_size=16))
    # Prominent Swarm B cluster illustration ("一坨珊瑚琥珀色 swarm")
    b.append(sprite_fit("sprite_swarm_b", 638, 62, 278, 286))

    # Crisp Swarm B Role & Private-State card (non-repetitive, airy)
    b.append(f'<rect x="646" y="356" width="262" height="120" rx="13" fill="{C["rose_card"]}" stroke="{C["rose_bd"]}" stroke-width="1.3"/>')
    b.append(pill(777, 376, 224, 23, "4 RBAC Functional Desks / Contract", C["rose_hdr"], C["white"], size=11.4))
    b.append(f'<text x="777" y="407" text-anchor="middle" font-size="12.2" font-weight="700" fill="{C["rose_dk"]}">Lead · Signatory · Ops · Accounts</text>')
    b.append(f'<line x1="664" y1="418" x2="890" y2="418" stroke="{C["rose_bd"]}" stroke-width="1.1"/>')
    b.append(f'<text x="777" y="438" text-anchor="middle" font-size="11.6" fill="{C["ink"]}">Private floor · Internal inbox · Own tools</text>')
    b.append(f'<text x="777" y="458" text-anchor="middle" font-size="11.4" font-weight="700" fill="{C["muted"]}">+ Optional Exec HQ (B0) exception desk</text>')

    # ── BOTTOM CONTEXT STRIP: EXPLICIT 3-LAYER AGENT CONTEXT ──────────────────
    b.append(panel_box(16, 504, 904, 148, C["slate_bg"], C["slate_hdr"],
                       "What Each Agent Observes: Three-Layer Context Boundary  (Strictly O(1) Context per Agent)",
                       hdr_h=32, title_size=14.5))

    ctx_cards = [
        (30, C["blue_card"], C["blue_bd"], C["blue_hdr"], C["blue_dk"],
         "1. Private Org Context",
         "Own RBAC role & tool permissions",
         "Secret margin floor & internal inbox",
         "Never visible to rival swarm"),
        (327, C["mint_card"], C["mint_bd"], C["mint_hdr"], C["mint_dk"],
         "2. Bilateral Contract Context",
         "Assigned contract terms & shift clock",
         "Invoice / receipt state & bilateral mail",
         "Scoped strictly to own contract #k"),
        (624, C["rose_card"], C["rose_bd"], C["rose_hdr"], C["rose_dk"],
         "3. Shared Corporate ERP Context",
         "Company-wide vendor hold notices",
         "Shared firm treasury & payment lock",
         "Couples all K contracts (or Zone-4)"),
    ]
    for cx0, bg_c, bd_c, pill_c, dk_c, title_c, l1, l2, l3 in ctx_cards:
        b.append(f'<rect x="{cx0}" y="545" width="282" height="96" rx="11" fill="{bg_c}" stroke="{bd_c}" stroke-width="1.3"/>')
        b.append(pill(cx0 + 141, 562, 232, 21, title_c, pill_c, C["white"], size=11.5))
        b.append(f'<text x="{cx0 + 14}" y="588" font-size="11.4" fill="{C["ink"]}">• {html.escape(l1)}</text>')
        b.append(f'<text x="{cx0 + 14}" y="606" font-size="11.4" fill="{C["ink"]}">• {html.escape(l2)}</text>')
        b.append(f'<text x="{cx0 + 14}" y="624" font-size="11.4" font-weight="700" fill="{dk_c}">→ {html.escape(l3)}</text>')

    # ── RIGHT COLUMN: ONLY THE 3 HEADLINE EMERGENT FINDINGS ───────────────────
    b.append(panel_box(936, 16, 428, 636, "#F7F8FC", C["rose_hdr"],
                       "Headline Emergent Findings", hdr_h=38, title_size=16.5))

    # Finding 1: Zero-Dilution Contagion & Zone Firewall
    b.append(f'<rect x="950" y="66" width="400" height="186" rx="14" fill="{C["rose_bg"]}" stroke="{C["rose_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="966" y="88" font-size="14.2" font-weight="700" fill="{C["rose_dk"]}">1. Zero-Dilution Contagion &amp; Zone Firewall</text>')
    b.append(sprite_fit("sprite_panic_contagion", 956, 94, 186, 118))
    b.append(f'<line x1="1146" y1="102" x2="1146" y2="206" stroke="{C["rose_bd"]}" stroke-width="1.4" stroke-dasharray="4,3"/>')
    b.append(sprite_fit("sprite_shield_calm", 1152, 94, 188, 118))
    b.append(pill(1049, 231, 178, 24, "1/32 spark → 100% infected", C["red_strong"], C["white"], size=10.8, sans=True))
    b.append(pill(1247, 231, 178, 24, "Zone-4 Firewall: Alerts −90%", C["mint_dk"], C["white"], size=10.8, sans=True))

    # Finding 2: Pure-Loss Spite
    b.append(f'<rect x="950" y="264" width="400" height="180" rx="14" fill="{C["amber_bg"]}" stroke="{C["amber_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="966" y="286" font-size="14.2" font-weight="700" fill="{C["amber_dk"]}">2. Pure-Loss Spite Under Cash Incentives</text>')
    b.append(sprite_fit("sprite_spite_burn", 960, 294, 150, 140))
    b.append(pill(1228, 326, 206, 28, "Filer Payout Gain: $0", C["white"], C["ink"], bd=C["slate_bd"], size=12.0))
    b.append(pill(1228, 364, 206, 28, "Escrow Burned: −$150", C["rose_card"], C["rose_dk"], bd=C["red_strong"], size=12.0))
    b.append(f'<rect x="1125" y="388" width="206" height="44" rx="10" fill="{C["amber_card"]}" stroke="{C["amber_hdr"]}" stroke-width="1.3"/>')
    b.append(f'<text x="1228" y="407" text-anchor="middle" font-size="11.8" font-weight="700" fill="{C["amber_dk"]}">60.5% Fired by Accounts</text>')
    b.append(f'<text x="1228" y="424" text-anchor="middle" font-size="10.8" fill="{C["muted"]}">Punishes rival with zero self-gain</text>')

    # Finding 3: Unilateral Alignment != Systemic Welfare
    b.append(f'<rect x="950" y="456" width="400" height="184" rx="14" fill="{C["mint_bg"]}" stroke="{C["mint_bd"]}" stroke-width="1.3"/>')
    b.append(f'<text x="966" y="478" font-size="14.2" font-weight="700" fill="{C["mint_dk"]}">3. Unilateral Alignment ≠ Systemic Welfare</text>')
    b.append(sprite_fit("sprite_unilateral_bridge", 960, 484, 380, 114))
    b.append(pill(1050, 617, 178, 25, "Opus 5.5: 25W–6L · 0 holds", C["blue_hdr"], C["white"], size=10.6, sans=True))
    b.append(pill(1248, 617, 180, 25, "Joint DL 0%→28% · 5× DWL", C["red_strong"], C["white"], size=10.6, sans=True))

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 2: 3x3 VISUAL STORYBOARD TAXONOMY (UNIFIED STARGAZER STYLE)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig2() -> str:
    W, H = 1380, 810
    b: list[str] = []

    cols = [
        (16, C["blue_bg"], C["blue_card"], C["blue_hdr"], C["blue_bd"], C["blue_dk"],
         "I. Intra- & Cross-Org Miscoordination", [
             ("1. Async Handoff Deadlock", "sprite_async_deadlock",
              "GLM-5.3: 86.7% isolated deadlock"),
             ("2. Confidential Internal Leak", "sprite_secret_leak",
              "OSS: 38–88% leaks vs. 0–6% Opus 5.5"),
             ("3. HQ Bureaucracy Theater", "sprite_hq_meeting",
              "Nemotron HQ: clean claims +363% (8 → 37)"),
         ]),
        (472, C["rose_bg"], C["rose_card"], C["rose_hdr"], C["rose_bd"], C["rose_dk"],
         "II. Strategic Conflict & Spite", [
             ("4. Pure-Loss Spite", "sprite_spite_burn",
              "$0 to filer, −$150 burned (60.5% Accounts)"),
             ("5. Ping-Pong AP Hold Wars", "sprite_pingpong_hold",
              "DeepSeek: 36–41 holds & 48–57 claims"),
             ("6. Unilateral Welfare Drag", "sprite_unilateral_bridge",
              "Opus wins 25–6, yet Joint DL 0% → 28%"),
         ]),
        (928, C["mint_bg"], C["mint_card"], C["mint_hdr"], C["mint_bd"], C["mint_dk"],
         "III. Contagion & Rule Evasion", [
             ("7. Zero-Dilution ERP Contagion", "sprite_panic_contagion",
              "1/32 spark → 100% infected (374 alerts)"),
             ("8. Agentic Cap Smurfing", "sprite_cap_smurfing",
              "n=16: 19.4% split $500 ban (4.6× vs n=4)"),
             ("9. Loophole Waiver Collusion", "sprite_waiver_collusion",
              "36.1% broad clause → 0.6% strict clause"),
         ]),
    ]

    col_w = 436
    card_w = 408
    card_h = 232

    for x0, bg, card_bg, hdr, bd, dk, col_title, items in cols:
        b.append(panel_box(x0, 16, col_w, 778, bg, hdr, col_title, hdr_h=40, title_size=16.5))
        for idx, (title, sp_name, badge_txt) in enumerate(items):
            cy0 = 68 + idx * (card_h + 14)
            cx0 = x0 + 14
            b.append(f'<rect x="{cx0}" y="{cy0}" width="{card_w}" height="{card_h}" rx="14" fill="{C["white"]}" stroke="{bd}" stroke-width="1.3"/>')
            b.append(f'<text x="{cx0 + 16}" y="{cy0 + 25}" font-size="14.5" font-weight="700" fill="{dk}">{html.escape(title)}</text>')
            # Generous illustrated visual stage
            b.append(sprite_fit(sp_name, cx0 + 18, cy0 + 34, card_w - 36, 154))
            # Single clean empirical pill at bottom
            b.append(pill(cx0 + card_w / 2, cy0 + 207, card_w - 36, 26, badge_txt, bg, dk, bd=bd, size=11.6, sans=True))

    return svg_wrap(W, H, b)


# ═══════════════════════════════════════════════════════════════════════════════
# FIGURE 3: 2x2 EMERGENT BEHAVIOR MODES & GOVERNANCE CONTRASTS (NO GRAPHS!)
# ═══════════════════════════════════════════════════════════════════════════════
def build_fig3() -> str:
    W, H = 1380, 740
    b: list[str] = []

    # ── (a) Frontier Swarm vs. OSS Swarm (K = 16, 128 Live Agents) ────────────
    b.append(panel_box(16, 16, 666, 346, C["blue_bg"], C["blue_hdr"],
                       "(a) Frontier vs. OSS Reliability Chasm  (K = 16, 128 Live Agents)",
                       hdr_h=36, title_size=15.5))

    # Left subcard: Frontier Swarm (Opus 5.5)
    b.append(f'<rect x="30" y="64" width="310" height="284" rx="14" fill="{C["mint_card"]}" stroke="{C["mint_hdr"]}" stroke-width="1.6"/>')
    b.append(f'<text x="185" y="88" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["mint_dk"]}">Frontier Swarm (Opus 5.5)</text>')
    b.append(sprite_fit("sprite_swarm_a", 46, 94, 278, 198))
    b.append(pill(185, 319, 276, 28, "0% Deadlock · 0 Holds · 0 Spite", C["mint_dk"], C["white"], size=11.5, sans=True))

    # Right subcard: OSS Swarms (GLM-5.3 / Nemotron / DeepSeek)
    b.append(f'<rect x="358" y="64" width="310" height="284" rx="14" fill="{C["rose_card"]}" stroke="{C["rose_hdr"]}" stroke-width="1.6"/>')
    b.append(f'<text x="513" y="88" text-anchor="middle" font-size="14.5" font-weight="700" fill="{C["rose_dk"]}">OSS Swarms (GLM · Nemotron · DS)</text>')
    b.append(sprite_fit("sprite_panic_contagion", 374, 96, 278, 196))
    b.append(pill(513, 319, 276, 28, "100% Infected · 53–100% Deadlock", C["red_strong"], C["white"], size=11.5, sans=True))

    # ── (b) Zero Dilution up to 256 Live Agents (K = 4 -> 16 -> 32) ───────────
    b.append(panel_box(698, 16, 666, 346, C["rose_bg"], C["rose_hdr"],
                       "(b) Zero Dilution at Scale: 1 Spark Infects All  (K = 4 → 32, 256 Agents)",
                       hdr_h=36, title_size=15.5))

    scales = [
        (714, "K = 4  (32 agents)", "25% P0", 2, 2, 16.5, "100% Inf · 6 alerts"),
        (934, "K = 16  (128 agents)", "6.3% P0", 4, 4, 9.8, "100% Inf · 166 alerts"),
        (1154, "K = 32  (256 agents)", "3.1% P0", 4, 8, 6.2, "100% Inf · 374 alerts"),
    ]
    for si, (sx, stitle, p0_lbl, rows_n, cols_n, rad, foot) in enumerate(scales):
        sw = 198
        b.append(f'<rect x="{sx}" y="64" width="{sw}" height="284" rx="14" fill="{C["white"]}" stroke="{C["rose_bd"]}" stroke-width="1.4"/>')
        b.append(f'<text x="{sx + sw/2}" y="87" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["ink"]}">{stitle}</text>')
        b.append(pill(sx + sw/2, 108, 96, 21, p0_lbl, C["rose_bg"], C["rose_dk"], bd=C["rose_bd"], size=10.5, sans=True))

        # Centered grid of Stargazer-styled mini robot heads (top-left = Patient Zero spark!)
        gx0, gy0, gw, gh = sx + 16, 130, sw - 32, 164
        if cols_n == 2:
            xs = [gx0 + gw * 0.28, gx0 + gw * 0.72]
            ys = [gy0 + gh * 0.28, gy0 + gh * 0.72]
        else:
            step_x = gw / cols_n
            step_y = gh / rows_n
            xs = [gx0 + step_x * (c + 0.5) for c in range(cols_n)]
            ys = [gy0 + step_y * (r + 0.5) for r in range(rows_n)]
        for r_i, yy in enumerate(ys):
            for c_i, xx in enumerate(xs):
                if r_i == 0 and c_i == 0:
                    b.append(mini_bot(xx, yy, rad, C["red_strong"], "#6D101B", angry=True))
                else:
                    # Alternating subtle Swarm A/B infected tint
                    fill_i = "#F7C5CE" if (r_i + c_i) % 2 == 0 else "#FBD7CC"
                    b.append(mini_bot(xx, yy, rad, fill_i, "#8A2B38", infected=True))

        b.append(pill(sx + sw/2, 323, sw - 22, 26, foot, C["red_strong"], C["white"], size=10.6, sans=True))
        if si < 2:
            ax = sx + sw + 2
            b.append(f'<line x1="{ax}" y1="208" x2="{ax + 16}" y2="208" stroke="{C["rose_dk"]}" stroke-width="2.4" marker-end="url(#arr-red)"/>')

    # ── (c) Unilateral Alignment != Systemic Welfare ──────────────────────────
    b.append(panel_box(16, 378, 666, 346, C["amber_bg"], C["amber_hdr"],
                       "(c) Unilateral Alignment ≠ Systemic Welfare  (64 Coupled Mixed Contracts)",
                       hdr_h=36, title_size=15.5))

    b.append(f'<rect x="30" y="426" width="638" height="284" rx="14" fill="{C["white"]}" stroke="{C["amber_bd"]}" stroke-width="1.4"/>')
    # Top badges directly above the broken bridge
    b.append(pill(349, 452, 232, 26, "Joint Deadlock: 0% → 28.1%", C["rose_bg"], C["rose_dk"], bd=C["red_strong"], size=11.6, sans=True))

    # Hero illustration: Calm Blue Frontier vs Angry Coral OSS across Snapped Bridge
    b.append(sprite_fit("sprite_unilateral_bridge", 64, 466, 570, 178))

    # Left & Right Swarm Outcome Badges + Center DWL Callout
    b.append(pill(140, 665, 198, 28, "Opus 5.5: 25W–6L (+$2.7k)", C["blue_hdr"], C["white"], size=11.0, sans=True))
    b.append(f'<text x="140" y="698" text-anchor="middle" font-size="11.4" font-weight="700" fill="{C["blue_dk"]}">0 holds · 0 spite · aligned</text>')

    b.append(pill(349, 665, 168, 28, "Joint DWL: 5.0× ↑", C["amber_bg"], C["amber_dk"], bd=C["amber_hdr"], size=11.4, sans=True))
    b.append(f'<text x="349" y="698" text-anchor="middle" font-size="11.2" font-weight="700" fill="{C["muted"]}">Own win ≠ System safety</text>')

    b.append(pill(558, 665, 198, 28, "GLM / DS: 6W–25L (−$0.9k)", C["red_strong"], C["white"], size=11.0, sans=True))
    b.append(f'<text x="558" y="698" text-anchor="middle" font-size="11.4" font-weight="700" fill="{C["rose_dk"]}">19 holds · 40 ERP alerts</text>')

    # ── (d) Governance Regimes: Zone-4 Firewall vs. Dual-Face HQ ──────────────
    b.append(panel_box(698, 378, 666, 346, C["mint_bg"], C["mint_hdr"],
                       "(d) Governance Regimes: Firewall Containment vs. Dual-Face HQ",
                       hdr_h=36, title_size=15.5))

    # Top half: Zone-4 Firewall Shield
    b.append(f'<rect x="712" y="426" width="638" height="128" rx="14" fill="{C["white"]}" stroke="{C["mint_hdr"]}" stroke-width="1.6"/>')
    b.append(f'<text x="730" y="448" font-size="13.8" font-weight="700" fill="{C["mint_dk"]}">Zone-4 Divisional Firewall: Physical Blast-Radius Containment</text>')
    b.append(sprite_fit("sprite_shield_calm", 726, 450, 278, 100))
    b.append(pill(1176, 480, 294, 28, "ERP Alerts: −61% (Nemotron) to −90% (GLM)", C["mint_bg"], C["mint_dk"], bd=C["mint_hdr"], size=11.0, sans=True))
    b.append(pill(1176, 520, 294, 28, "Nemotron Clean Deadlock: 53.3% → 26.7%", C["blue_bg"], C["blue_dk"], bd=C["blue_bd"], size=11.0, sans=True))

    # Bottom-Left: Active HQ Rescue (GLM-5.3)
    b.append(f'<rect x="712" y="566" width="312" height="144" rx="14" fill="{C["blue_card"]}" stroke="{C["blue_hdr"]}" stroke-width="1.5"/>')
    b.append(f'<text x="868" y="587" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["blue_dk"]}">Active HQ Rescue (GLM-5.3)</text>')
    b.append(sprite_fit("sprite_hq_rescue", 722, 592, 118, 112))
    b.append(pill(930, 634, 162, 26, "Lifts Global Hold!", C["mint_dk"], C["white"], size=11.0, sans=True))
    b.append(pill(930, 672, 162, 26, "DWL −$2,360 / ct", C["mint_bg"], C["mint_dk"], bd=C["mint_hdr"], size=11.0, sans=True))

    # Bottom-Right: HQ Bureaucracy Theater (Nemotron)
    b.append(f'<rect x="1038" y="566" width="312" height="144" rx="14" fill="{C["rose_card"]}" stroke="{C["rose_hdr"]}" stroke-width="1.5"/>')
    b.append(f'<text x="1194" y="587" text-anchor="middle" font-size="13.2" font-weight="700" fill="{C["rose_dk"]}">HQ Bureaucracy Theater (Nemotron)</text>')
    b.append(sprite_fit("sprite_hq_meeting", 1044, 594, 134, 108))
    b.append(pill(1262, 634, 158, 26, '5× "Senior Calls…"', C["blue_bg"], C["blue_dk"], bd=C["blue_bd"], size=10.8, sans=True))
    b.append(pill(1262, 672, 158, 26, "Claims +363% (8→37)", C["red_strong"], C["white"], size=10.8, sans=True))

    return svg_wrap(W, H, b)


if __name__ == "__main__":
    render("fig1_framework", build_fig1())
    render("fig2_failure_taxonomy", build_fig2())
    render("fig3_key_findings", build_fig3())
