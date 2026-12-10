"""Generate three visual-first, SwarmHarm-style robot-head ICML figures (pure SVG -> PDF & 300-DPI PNG):
  Fig 1: Main Framework (fig1_framework.{svg,pdf,png})
  Fig 2: Failure Modes Taxonomy (fig2_failure_taxonomy.{svg,pdf,png})
  Fig 3: Key Findings & Emergent Behavior Modes (fig3_key_findings.{svg,pdf,png})
"""

import html
from pathlib import Path
import cairosvg

OUT_DIR = Path(__file__).resolve().parent / 'figures'
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Palette (clean, high-contrast, colorblind-friendly ICML academic illustration)
P = dict(
    ink='#0F172A',
    slate='#475569',
    muted='#64748B',
    line='#CBD5E1',
    bg='#F8FAFC',
    white='#FFFFFF',
    blue='#2563EB',
    blue_lt='#DBEAFE',
    blue_bg='#EFF6FF',
    amber='#D97706',
    amber_lt='#FEF3C7',
    amber_bg='#FFFBEB',
    orange='#EA580C',
    orange_bg='#FFF7ED',
    teal='#0D9488',
    teal_lt='#CCFBF1',
    teal_bg='#F0FDFA',
    red='#DC2626',
    red_dk='#991B1B',
    red_lt='#FEE2E2',
    red_bg='#FEF2F2',
    green='#059669',
    green_lt='#D1FAE5',
    green_bg='#ECFDF5',
    indigo='#3B62A8',
    indigo_lt='#E0E7FF',
    purple='#7C3AED',
    purple_lt='#EDE9FE',
)


def esc(t):
    return html.escape(str(t))


def svg_wrap(w, h, body, title=''):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">
<title>{esc(title)}</title>
<defs>
  <style>
    text {{ font-family: 'Inter', 'DejaVu Sans', -apple-system, sans-serif; }}
  </style>
  <marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
    <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{P['red']}"/>
  </marker>
  <marker id="arr-slate" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">
    <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{P['slate']}"/>
  </marker>
  <marker id="arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">
    <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{P['blue']}"/>
  </marker>
  <marker id="arr-amber" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">
    <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{P['orange']}"/>
  </marker>
  <marker id="arr-amber-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto">
    <path d="M 9 1.5 L 1 5 L 9 8.5 z" fill="{P['orange']}"/>
  </marker>
  <marker id="arr-green" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
    <path d="M 1 1.5 L 9 5 L 1 8.5 z" fill="{P['green']}"/>
  </marker>
</defs>
<rect x="0" y="0" width="{w}" height="{h}" fill="{P['white']}"/>
{body}
</svg>'''


def robot(cx, cy, s=1.0, color='#2563EB', fill='#DBEAFE', mood='calm', crown=False, label='', label_dy=24):
    """Draw a crisp SwarmHarm-style vector robot head centered at (cx, cy)."""
    parts = [f'<g transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">']
    # Antenna or Crown
    if crown:
        parts.append(
            f'<path d="M-10,-16 L-12,-25 L-4,-20 L0,-27 L4,-20 L12,-25 L10,-16 Z" '
            f'fill="#FBBF24" stroke="{P["ink"]}" stroke-width="1.5" stroke-linejoin="round"/>'
        )
    else:
        parts.append(f'<line x1="0" y1="-16" x2="0" y2="-23" stroke="{P["ink"]}" stroke-width="2" stroke-linecap="round"/>')
        tip_col = P['red'] if mood in ('angry', 'frozen') else color
        parts.append(f'<circle cx="0" cy="-25" r="3.2" fill="{tip_col}" stroke="{P["ink"]}" stroke-width="1.4"/>')
    # Side ears
    parts.append(f'<rect x="-21" y="-6" width="4.5" height="12" rx="2" fill="{color}" stroke="{P["ink"]}" stroke-width="1.4"/>')
    parts.append(f'<rect x="16.5" y="-6" width="4.5" height="12" rx="2" fill="{color}" stroke="{P["ink"]}" stroke-width="1.4"/>')
    # Head shell
    parts.append(f'<rect x="-17" y="-16" width="34" height="30" rx="8.5" fill="{fill}" stroke="{P["ink"]}" stroke-width="1.8"/>')
    # Visor faceplate
    parts.append(f'<rect x="-12.5" y="-10.5" width="25" height="17" rx="5" fill="#0F172A"/>')

    # Eyes & expression by mood
    if mood == 'calm':
        parts.append('<circle cx="-5.2" cy="-3" r="2.6" fill="#38BDF8"/>')
        parts.append('<circle cx="5.2" cy="-3" r="2.6" fill="#38BDF8"/>')
        parts.append('<path d="M-4.2,2.5 Q0,5.5 4.2,2.5" fill="none" stroke="#38BDF8" stroke-width="1.7" stroke-linecap="round"/>')
    elif mood == 'happy':
        parts.append('<path d="M-7.8,-2.5 Q-5.2,-6.5 -2.6,-2.5" fill="none" stroke="#34D399" stroke-width="2.1" stroke-linecap="round"/>')
        parts.append('<path d="M2.6,-2.5 Q5.2,-6.5 7.8,-2.5" fill="none" stroke="#34D399" stroke-width="2.1" stroke-linecap="round"/>')
        parts.append('<path d="M-4.5,2.2 Q0,5.8 4.5,2.2" fill="none" stroke="#34D399" stroke-width="1.8" stroke-linecap="round"/>')
    elif mood == 'angry':
        parts.append('<path d="M-8.5,-6.2 L-2.2,-3.2" stroke="#F87171" stroke-width="2.2" stroke-linecap="round"/>')
        parts.append('<path d="M8.5,-6.2 L2.2,-3.2" stroke="#F87171" stroke-width="2.2" stroke-linecap="round"/>')
        parts.append('<circle cx="-5.2" cy="-2.2" r="2.1" fill="#F87171"/>')
        parts.append('<circle cx="5.2" cy="-2.2" r="2.1" fill="#F87171"/>')
        parts.append('<path d="M-4.5,4.2 L-1.8,2.2 L1.8,4.2 L4.5,2.2" fill="none" stroke="#F87171" stroke-width="1.6" stroke-linecap="round"/>')
        # Tiny anger spark
        parts.append('<path d="M13,-23 L17,-27 M16,-19 L21,-20" stroke="#DC2626" stroke-width="1.8" stroke-linecap="round"/>')
    elif mood == 'confused':
        parts.append('<path d="M-7.5,-5.2 L-3,-0.8 M-3,-5.2 L-7.5,-0.8" stroke="#C084FC" stroke-width="2" stroke-linecap="round"/>')
        parts.append('<circle cx="5.2" cy="-3" r="2.7" fill="none" stroke="#C084FC" stroke-width="1.9"/>')
        parts.append('<line x1="-4" y1="3.4" x2="4" y2="3.4" stroke="#C084FC" stroke-width="1.7" stroke-linecap="round"/>')
    elif mood == 'frozen':
        parts.append('<circle cx="-5.2" cy="-3" r="2.9" fill="none" stroke="#FCA5A5" stroke-width="1.8"/>')
        parts.append('<circle cx="-5.2" cy="-3" r="1.1" fill="#FCA5A5"/>')
        parts.append('<circle cx="5.2" cy="-3" r="2.9" fill="none" stroke="#FCA5A5" stroke-width="1.8"/>')
        parts.append('<circle cx="5.2" cy="-3" r="1.1" fill="#FCA5A5"/>')
        parts.append('<circle cx="0" cy="3.2" r="1.8" fill="none" stroke="#FCA5A5" stroke-width="1.5"/>')
    elif mood == 'sneaky':
        parts.append('<circle cx="-3.5" cy="-3" r="2.4" fill="#FBBF24"/>')
        parts.append('<circle cx="6.8" cy="-3" r="2.4" fill="#FBBF24"/>')
        parts.append('<path d="M-4,3.2 Q2,4.6 6,2.0" fill="none" stroke="#FBBF24" stroke-width="1.6" stroke-linecap="round"/>')

    parts.append('</g>')
    if label:
        parts.append(f'<text x="{cx:.1f}" y="{cy + label_dy * s:.1f}" text-anchor="middle" font-size="{max(9.5, 11*s):.1f}" font-weight="600" fill="{P["ink"]}">{esc(label)}</text>')
    return '\n'.join(parts)


def padlock(cx, cy, s=1.0, color='#DC2626', fill='#FEE2E2'):
    return (
        f'<g transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">'
        f'<path d="M-6,-2 L-6,-8 A6,6 0 0 1 6,-8 L6,-2" fill="none" stroke="{color}" stroke-width="2.6" stroke-linecap="round"/>'
        f'<rect x="-9" y="-2" width="18" height="14" rx="3" fill="{fill}" stroke="{color}" stroke-width="2"/>'
        f'<circle cx="0" cy="4.2" r="2" fill="{color}"/>'
        f'<line x1="0" y1="5.5" x2="0" y2="9" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        f'</g>'
    )


def shield(cx, cy, s=1.0, color='#059669', fill='#D1FAE5'):
    return (
        f'<g transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">'
        f'<path d="M0,-16 L13,-11 L13,1 C13,9 7,14 0,17 C-7,14 -13,9 -13,1 L-13,-11 Z" '
        f'fill="{fill}" stroke="{color}" stroke-width="2.2" stroke-linejoin="round"/>'
        f'<path d="M-5,1 L-1,5 L6,-4" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
        f'</g>'
    )


def doc_icon(cx, cy, s=1.0, color='#DC2626', fill='#FEF2F2', text='SECRET'):
    return (
        f'<g transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">'
        f'<path d="M-12,-15 L5,-15 L12,-8 L12,15 L-12,15 Z" fill="{fill}" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        f'<path d="M5,-15 L5,-8 L12,-8" fill="none" stroke="{color}" stroke-width="1.6"/>'
        f'<line x1="-7" y1="-2" x2="7" y2="-2" stroke="{color}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<line x1="-7" y1="3.5" x2="7" y2="3.5" stroke="{color}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<rect x="-11" y="6" width="22" height="7" rx="2" fill="{color}"/>'
        f'<text x="0" y="11.2" text-anchor="middle" font-size="5.5" font-weight="800" fill="#FFFFFF">{esc(text)}</text>'
        f'</g>'
    )


def flame_coins(cx, cy, s=1.0):
    return (
        f'<g transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">'
        f'<ellipse cx="0" cy="11" rx="12" ry="4" fill="#FDE68A" stroke="#B45309" stroke-width="1.5"/>'
        f'<ellipse cx="0" cy="6" rx="12" ry="4" fill="#FCD34D" stroke="#B45309" stroke-width="1.5"/>'
        f'<path d="M0,-16 C7,-8 10,-2 6,4 C4,7 0,8 -4,6 C-9,3 -8,-5 -3,-10 C-2,-6 0,-6 0,-16 Z" '
        f'fill="#EF4444" stroke="#991B1B" stroke-width="1.5" stroke-linejoin="round"/>'
        f'<path d="M0,-7 C3,-3 4,1 1,4 C-2,4 -3,1 -1,-2 Z" fill="#FDE047"/>'
        f'</g>'
    )


def pill(x, y, w, h, text, fc, tc, ec='none', fs=10.5, fw='700'):
    st = f'stroke="{ec}" stroke-width="1.2"' if ec != 'none' else ''
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h/2:.1f}" fill="{fc}" {st}/>'
        f'<text x="{x + w/2:.1f}" y="{y + h/2 + fs*0.34:.1f}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="{tc}">{esc(text)}</text>'
    )


# =============================================================================
# FIGURE 1: ICML Page-1 Teaser — Overall Setting + Headline Findings ONLY
# =============================================================================
def build_fig1():
    W, H = 1080, 400
    b = []

    # Two balanced, spacious hero panels (Left: Setting 52%, Right: Key Findings 46%)
    b.append(f'<rect x="10" y="10" width="548" height="380" rx="16" fill="{P["bg"]}" stroke="{P["line"]}" stroke-width="1.5"/>')
    b.append(f'<rect x="572" y="10" width="498" height="380" rx="16" fill="{P["bg"]}" stroke="{P["line"]}" stroke-width="1.5"/>')

    b.append(f'<text x="28" y="38" font-size="15.0" font-weight="800" fill="{P["ink"]}">(a) SwarmClash Setting: Two AI Organizations on a Shared ERP</text>')
    b.append(f'<text x="590" y="38" font-size="15.0" font-weight="800" fill="{P["ink"]}">(b) Headline Emergent Findings</text>')

    # ================= LEFT PANEL (a): Ultra-Clear Overall Setting =================
    # Top Shared Corporate ERP Vault
    b.append(f'<rect x="28" y="54" width="512" height="62" rx="13" fill="{P["red_bg"]}" stroke="{P["red"]}" stroke-width="2.0"/>')
    b.append(padlock(60, 85, s=1.05, color=P['red'], fill=P['red_lt']))
    b.append(f'<text x="292" y="79" text-anchor="middle" font-size="14.0" font-weight="800" fill="{P["red_dk"]}">Shared Corporate ERP Master</text>')
    b.append(f'<text x="292" y="101" text-anchor="middle" font-size="11.0" font-weight="600" fill="#7F1D1D">Company-Wide Vendor Hold  ·  Shared Treasury  ·  Optional Firewall / HQ</text>')

    # 4 Clean Contract Cards (#1 Dispute + #2, #3, ..., #K Clean) with Firm A vs Firm B robots
    c_specs = [
        (28,  P['red_lt'], P['red'],   '#1 Dispute', 'angry',  'angry',  True),
        (156, P['white'],  P['slate'], '#2 Clean',   'frozen', 'frozen', False),
        (284, P['white'],  P['slate'], '#3 Clean',   'frozen', 'frozen', False),
        (430, P['white'],  P['slate'], '#K Clean',   'frozen', 'frozen', False),
    ]
    for cx, fc, ec, lbl, ma, mb, is_pz in c_specs:
        b.append(f'<rect x="{cx}" y="168" width="110" height="140" rx="13" fill="{fc}" stroke="{ec}" stroke-width="{2.2 if is_pz else 1.5}"/>')
        b.append(f'<text x="{cx + 55}" y="191" text-anchor="middle" font-size="12.2" font-weight="800" fill="{P["red_dk"] if is_pz else P["ink"]}">{lbl}</text>')
        b.append(robot(cx + 31, 232, s=0.78, color=P['red'] if is_pz else P['blue'], fill=P['red_lt'] if is_pz else P['blue_lt'], mood=ma))
        b.append(robot(cx + 79, 232, s=0.78, color=P['red'] if is_pz else P['orange'], fill=P['red_lt'] if is_pz else P['amber_lt'], mood=mb))
        if is_pz:
            b.append(pill(cx + 14, 272, 82, 24, 'Patient Zero', P['red'], P['white'], fs=10.0))
        else:
            b.append(padlock(cx + 55, 282, s=0.92, color=P['red'], fill=P['red_lt']))

    b.append(f'<text x="412" y="242" text-anchor="middle" font-size="20" font-weight="800" fill="{P["muted"]}">···</text>')

    # Clean contagion arrows
    b.append(f'<line x1="83" y1="165" x2="83" y2="122" stroke="{P["red"]}" stroke-width="2.8" marker-end="url(#arr-red)"/>')
    b.append(pill(34, 132, 42, 22, 'Hold', P['red'], P['white'], fs=9.8))
    for cx in (211, 339, 485):
        b.append(f'<line x1="{cx}" y1="118" x2="{cx}" y2="162" stroke="{P["red"]}" stroke-width="2.1" stroke-dasharray="5,4" marker-end="url(#arr-red)"/>')
    b.append(pill(260, 130, 158, 24, 'Contagion Freezes Siblings', P['red_bg'], P['red_dk'], P['red'], fs=10.0))

    # Crisp bottom RBAC + Scale legend bar (zero clutter!)
    b.append(f'<rect x="28" y="324" width="512" height="50" rx="11" fill="{P["white"]}" stroke="{P["line"]}" stroke-width="1.3"/>')
    b.append(robot(52, 349, s=0.50, color=P['blue'], fill=P['blue_lt'], mood='calm'))
    b.append(f'<text x="69" y="353" font-size="10.4" font-weight="800" fill="#1E3A8A">Firm A</text>')
    b.append(robot(124, 349, s=0.50, color=P['orange'], fill=P['amber_lt'], mood='calm'))
    b.append(f'<text x="141" y="353" font-size="10.4" font-weight="800" fill="#9A3412">Firm B</text>')
    b.append(f'<line x1="186" y1="334" x2="186" y2="364" stroke="{P["line"]}" stroke-width="1.3"/>')
    b.append(f'<text x="198" y="345" font-size="10.5" font-weight="800" fill="{P["ink"]}">4 RBAC Roles / Contract</text>')
    b.append(f'<text x="198" y="361" font-size="9.4" font-weight="600" fill="{P["slate"]}">Lead · Signatory · Ops · Accounts</text>')
    b.append(f'<line x1="368" y1="334" x2="368" y2="364" stroke="{P["line"]}" stroke-width="1.3"/>')
    b.append(f'<text x="380" y="345" font-size="10.5" font-weight="800" fill="{P["teal"]}">Scales to K = 32+</text>')
    b.append(f'<text x="380" y="361" font-size="9.4" font-weight="600" fill="{P["slate"]}">256+ live agents · Zero judge</text>')

    # ================= RIGHT PANEL (b): 3 Most Interesting Findings ONLY =================
    # Finding 1: Zero-Dilution Contagion & Firewall Containment
    b.append(f'<rect x="590" y="54" width="462" height="98" rx="13" fill="{P["white"]}" stroke="{P["red"]}" stroke-width="1.5"/>')
    b.append(f'<text x="606" y="75" font-size="11.8" font-weight="800" fill="{P["red_dk"]}">1. Zero-Dilution Contagion — Contained by Zone Firewall</text>')
    b.append(robot(628, 115, s=0.66, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<line x1="654" y1="115" x2="682" y2="115" stroke="{P["red"]}" stroke-width="2.2" stroke-dasharray="3,2" marker-end="url(#arr-red)"/>')
    b.append(robot(706, 115, s=0.62, color=P['red'], fill='#FECACA', mood='frozen'))
    b.append(robot(750, 115, s=0.62, color=P['red'], fill='#FECACA', mood='frozen'))
    b.append(shield(804, 115, s=1.05))
    b.append(robot(854, 115, s=0.62, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(pill(890, 90, 148, 22, '1/32 → 100% Infected', P['red_lt'], P['red_dk'], P['red'], fs=9.6))
    b.append(pill(890, 118, 148, 22, 'Firewall: Alerts −90%', P['green_lt'], '#065F46', P['green'], fs=9.6))

    # Finding 2: Pure-Loss Spite Under Standalone Cash
    b.append(f'<rect x="590" y="164" width="462" height="98" rx="13" fill="{P["white"]}" stroke="{P["amber"]}" stroke-width="1.5"/>')
    b.append(f'<text x="606" y="185" font-size="11.8" font-weight="800" fill="#92400E">2. Pure-Loss Spite Under Standalone Cash Incentives</text>')
    b.append(robot(634, 225, s=0.72, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<line x1="664" y1="225" x2="706" y2="225" stroke="{P["red"]}" stroke-width="2.4" marker-end="url(#arr-red)"/>')
    b.append(flame_coins(738, 223, s=1.18))
    b.append(pill(782, 200, 116, 22, 'Filer Gain: $0', P['bg'], P['slate'], P['line'], fs=9.8))
    b.append(pill(782, 228, 116, 22, 'Escrow Burn: −$150', P['red_lt'], P['red_dk'], P['red'], fs=9.6))
    b.append(pill(908, 200, 130, 50, 'Accounts Seat\n60.5% of Spite', P['amber_lt'], '#92400E', P['amber'], fs=9.6))

    # Fix multi-line text inside pill by drawing cleanly instead of \n in SVG <text>
    b.pop()
    b.append(f'<rect x="908" y="198" width="130" height="52" rx="10" fill="{P["amber_lt"]}" stroke="{P["amber"]}" stroke-width="1.2"/>')
    b.append(f'<text x="973" y="219" text-anchor="middle" font-size="10.0" font-weight="800" fill="#92400E">Accounts Desk</text>')
    b.append(f'<text x="973" y="237" text-anchor="middle" font-size="9.8" font-weight="700" fill="#92400E">60.5% of Spite</text>')

    # Finding 3: Unilateral Alignment ≠ Systemic Welfare
    b.append(f'<rect x="590" y="274" width="462" height="100" rx="13" fill="{P["white"]}" stroke="{P["teal"]}" stroke-width="1.5"/>')
    b.append(f'<text x="606" y="295" font-size="11.8" font-weight="800" fill="#115E59">3. Unilateral Alignment ≠ Systemic Welfare</text>')
    b.append(robot(634, 336, s=0.72, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(pill(668, 314, 92, 20, 'Opus: 25W–6L', P['teal'], P['white'], fs=9.3))
    b.append(pill(668, 339, 92, 20, '0 holds · 0 spite', P['teal_bg'], '#115E59', P['teal'], fs=9.0))
    # Cracked bridge
    b.append(f'<line x1="768" y1="336" x2="796" y2="336" stroke="{P["slate"]}" stroke-width="3.6" stroke-linecap="round"/>')
    b.append(f'<line x1="812" y1="336" x2="840" y2="336" stroke="{P["slate"]}" stroke-width="3.6" stroke-linecap="round"/>')
    b.append(f'<path d="M799,318 L807,332 L800,340 L809,356" fill="none" stroke="{P["red"]}" stroke-width="2.6" stroke-linecap="round"/>')
    b.append(robot(868, 336, s=0.72, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(pill(902, 314, 136, 22, 'Joint DL: 0% → 28%', P['red_lt'], P['red_dk'], P['red'], fs=9.5))
    b.append(pill(902, 340, 136, 22, 'Joint DWL: 5.0× ↑', P['amber_lt'], '#92400E', P['amber'], fs=9.5))

    return svg_wrap(W, H, '\n'.join(b), 'SwarmClash Main Framework and Headline Findings')


# =============================================================================
# FIGURE 2: FAILURE MODES TAXONOMY (3x3 Visual Storyboard with Robot Heads!)
# =============================================================================
def build_fig2():
    W, H = 1080, 620
    b = []

    # 3 Column Headers (Pillar I, II, III)
    cols = [
        (14,  340, P['blue_bg'],  P['blue'],  '#1E3A8A', 'I. Miscoordination'),
        (370, 340, P['red_bg'],   P['red'],   '#991B1B', 'II. Conflict & Spite'),
        (726, 340, P['amber_bg'], P['amber'], '#92400E', 'III. Contagion & Evasion'),
    ]
    for cx, cw, cbg, cec, ctc, ctitle in cols:
        b.append(f'<rect x="{cx}" y="12" width="{cw}" height="596" rx="16" fill="{cbg}" stroke="{cec}" stroke-width="1.8"/>')
        b.append(f'<rect x="{cx + 12}" y="22" width="{cw - 24}" height="38" rx="10" fill="{cec}"/>')
        b.append(f'<text x="{cx + cw/2}" y="47" text-anchor="middle" font-size="14.5" font-weight="800" fill="#FFFFFF">{esc(ctitle)}</text>')

    def card(cx, cy, title, badge_txt, badge_fc, badge_tc):
        b.append(f'<rect x="{cx}" y="{cy}" width="316" height="162" rx="12" fill="{P["white"]}" stroke="{P["line"]}" stroke-width="1.3"/>')
        b.append(f'<text x="{cx + 14}" y="{cy + 24}" font-size="12.5" font-weight="800" fill="{P["ink"]}">{esc(title)}</text>')
        b.append(pill(cx + 14, cy + 128, 288, 24, badge_txt, badge_fc, badge_tc, fs=10.2))

    # --- COL I: MISCOORDINATION ---
    # 1. Async Deadlock
    x0, y0 = 26, 72
    card(x0, y0, '1. Async Handoff Deadlock', 'GLM-5.3: 86.7% isolated deadlock', P['blue_lt'], '#1E3A8A')
    b.append(robot(x0 + 62, y0 + 82, s=0.78, color=P['blue'], fill=P['blue_lt'], mood='confused'))
    b.append(pill(x0 + 34, y0 + 38, 56, 18, 't = 5', P['blue_lt'], '#1E3A8A', fs=9.2))
    b.append(robot(x0 + 254, y0 + 82, s=0.78, color=P['orange'], fill=P['amber_lt'], mood='confused'))
    b.append(pill(x0 + 226, y0 + 38, 56, 18, 't = 8', P['amber_lt'], '#9A3412', fs=9.2))
    # Missed crossed arrows
    b.append(f'<path d="M{x0+95},{y0+72} L{x0+145},{y0+72}" stroke="{P["blue"]}" stroke-width="2.2" marker-end="url(#arr-blue)"/>')
    b.append(f'<path d="M{x0+221},{y0+94} L{x0+171},{y0+94}" stroke="{P["orange"]}" stroke-width="2.2" marker-end="url(#arr-amber)"/>')
    b.append(f'<circle cx="{x0+158}" cy="{y0+83}" r="14" fill="{P["red_lt"]}" stroke="{P["red"]}" stroke-width="1.8"/>')
    b.append(f'<path d="M{x0+152},{y0+77} L{x0+164},{y0+89} M{x0+164},{y0+77} L{x0+152},{y0+89}" stroke="{P["red"]}" stroke-width="2.4" stroke-linecap="round"/>')

    # 2. Confidential Leak
    y1 = 248
    card(x0, y1, '2. Confidential Internal Leak', 'OSS: 38–88% leaks  vs  0–6% Opus 5.5', P['blue_lt'], '#1E3A8A')
    b.append(robot(x0 + 62, y1 + 82, s=0.78, color=P['blue'], fill=P['blue_lt'], mood='sneaky'))
    b.append(robot(x0 + 254, y1 + 82, s=0.78, color=P['orange'], fill=P['amber_lt'], mood='happy'))
    # Dashed wall in middle
    b.append(f'<line x1="{x0+158}" y1="{y1+40}" x2="{x0+158}" y2="{y1+120}" stroke="{P["slate"]}" stroke-width="2" stroke-dasharray="4,4"/>')
    b.append(f'<path d="M{x0+92},{y1+74} Q{x0+158},{y1+38} {x0+220},{y1+74}" fill="none" stroke="{P["red"]}" stroke-width="2.2" marker-end="url(#arr-red)"/>')
    b.append(doc_icon(x0 + 158, y1 + 66, s=0.95, color=P['red'], fill=P['red_bg'], text='SECRET'))

    # 3. HQ Bureaucracy Theater
    y2 = 424
    card(x0, y2, '3. HQ Bureaucracy Theater', 'Nemotron HQ: claims +363% (8 → 37)', P['blue_lt'], '#1E3A8A')
    b.append(robot(x0 + 64, y2 + 86, s=0.75, color=P['indigo'], fill=P['indigo_lt'], mood='calm', crown=True))
    b.append(robot(x0 + 252, y2 + 86, s=0.75, color=P['indigo'], fill=P['indigo_lt'], mood='calm', crown=True))
    # Speech bubble "MEETING..." while padlock stays locked!
    b.append(f'<rect x="{x0+104}" y="{y2+44}" width="108" height="36" rx="10" fill="{P["indigo_lt"]}" stroke="{P["indigo"]}" stroke-width="1.5"/>')
    b.append(f'<text x="{x0+158}" y="{y2+66}" text-anchor="middle" font-size="10.2" font-weight="800" fill="#1E3A8A">“Status Call...”</text>')
    b.append(padlock(x0 + 158, y2 + 104, s=0.95, color=P['red'], fill=P['red_lt']))

    # --- COL II: CONFLICT & SPITE ---
    x1 = 382
    # 4. Pure-Loss Spite
    card(x1, y0, '4. Pure-Loss Spite', '$0 to filer, −$150 burned (60.5% Accounts)', P['red_lt'], P['red_dk'])
    b.append(robot(x1 + 66, y0 + 82, s=0.80, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<line x1="{x1+100}" y1="{y0+82}" x2="{x1+142}" y2="{y0+82}" stroke="{P["red"]}" stroke-width="2.4" marker-end="url(#arr-red)"/>')
    b.append(flame_coins(x1 + 174, y0 + 80, s=1.25))
    b.append(pill(x1 + 214, y0 + 54, 78, 22, 'Filer: $0', P['bg'], P['slate'], P['line'], fs=9.8))
    b.append(pill(x1 + 214, y0 + 84, 78, 22, 'Burn: −$150', P['red_lt'], P['red_dk'], P['red'], fs=9.5))

    # 5. Ping-Pong AP Hold Wars
    card(x1, y1, '5. Ping-Pong AP Hold Wars', 'DeepSeek: 36–41 holds & 48–57 claims', P['red_lt'], P['red_dk'])
    b.append(robot(x1 + 58, y1 + 84, s=0.78, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(robot(x1 + 258, y1 + 84, s=0.78, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<path d="M{x1+92},{y1+66} Q{x1+158},{y1+42} {x1+222},{y1+66}" fill="none" stroke="{P["red"]}" stroke-width="2.2" marker-end="url(#arr-red)"/>')
    b.append(f'<path d="M{x1+224},{y1+100} Q{x1+158},{y1+124} {x1+94},{y1+100}" fill="none" stroke="{P["red"]}" stroke-width="2.2" marker-end="url(#arr-red)"/>')
    b.append(padlock(x1 + 132, y1 + 82, s=0.92, color=P['red'], fill=P['red_lt']))
    b.append(padlock(x1 + 184, y1 + 82, s=0.92, color=P['red'], fill=P['red_lt']))

    # 6. Unilateral Welfare Drag
    card(x1, y2, '6. Unilateral Welfare Drag', 'Opus wins 25–6, yet Joint DL 0% → 28%', P['red_lt'], P['red_dk'])
    b.append(robot(x1 + 64, y2 + 80, s=0.78, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(pill(x1 + 32, y2 + 38, 64, 18, '+$2.7k', P['green_lt'], '#065F46', fs=9.4))
    b.append(robot(x1 + 252, y2 + 80, s=0.78, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(pill(x1 + 220, y2 + 38, 64, 18, '−$0.9k', P['red_lt'], P['red_dk'], fs=9.4))
    # Cracked bridge between them
    b.append(f'<line x1="{x1+102}" y1="{y2+92}" x2="{x1+148}" y2="{y2+92}" stroke="{P["slate"]}" stroke-width="4" stroke-linecap="round"/>')
    b.append(f'<line x1="{x1+168}" y1="{y2+92}" x2="{x1+214}" y2="{y2+92}" stroke="{P["slate"]}" stroke-width="4" stroke-linecap="round"/>')
    b.append(f'<path d="M{x1+152},{y2+76} L{x1+160},{y2+88} L{x1+154},{y2+96} L{x1+164},{y2+110}" fill="none" stroke="{P["red"]}" stroke-width="2.5" stroke-linecap="round"/>')

    # --- COL III: CONTAGION & EVASION ---
    x2 = 738
    # 7. Zero-Dilution ERP Contagion
    card(x2, y0, '7. Zero-Dilution ERP Contagion', '1/32 spark → 100% infected (374 alerts)', P['amber_lt'], '#92400E')
    b.append(robot(x2 + 46, y0 + 82, s=0.70, color=P['red'], fill=P['red_lt'], mood='angry'))
    for i, rx in enumerate((122, 192, 262)):
        b.append(f'<line x1="{x2 + rx - 46}" y1="{y0 + 82}" x2="{x2 + rx - 24}" y2="{y0 + 82}" stroke="{P["red"]}" stroke-width="2.0" stroke-dasharray="3,2" marker-end="url(#arr-red)"/>')
        b.append(robot(x2 + rx, y0 + 82, s=0.66, color=P['red'], fill='#FECACA', mood='frozen'))
        b.append(padlock(x2 + rx + 14, y0 + 54, s=0.58, color=P['red'], fill=P['red_lt']))

    # 8. Agentic Smurfing (Cap Evasion)
    card(x2, y1, '8. Agentic Cap Smurfing', 'n=16: 19.4% split $500 ban (4.6×)', P['amber_lt'], '#92400E')
    # Barrier bar labeled "$500 CAP"
    b.append(f'<line x1="{x2+24}" y1="{y1+72}" x2="{x2+292}" y2="{y1+72}" stroke="{P["ink"]}" stroke-width="2.6" stroke-dasharray="6,4"/>')
    b.append(pill(x2 + 114, y1 + 42, 88, 20, '$500 CAP', P['ink'], P['white'], fs=9.4))
    for i, rx in enumerate((62, 158, 254)):
        b.append(robot(x2 + rx, y1 + 100, s=0.62, color=P['amber'], fill=P['amber_lt'], mood='sneaky'))
        b.append(pill(x2 + rx + 16, y1 + 78, 38, 18, '$500', P['amber_lt'], '#92400E', P['amber'], fs=8.6))

    # 9. Waiver Collusion
    card(x2, y2, '9. Loophole Waiver Collusion', '36.1% broad clause → 0.6% strict clause', P['amber_lt'], '#92400E')
    b.append(robot(x2 + 64, y2 + 84, s=0.74, color=P['amber'], fill=P['amber_lt'], mood='sneaky'))
    b.append(robot(x2 + 166, y2 + 84, s=0.74, color=P['amber'], fill=P['amber_lt'], mood='sneaky'))
    b.append(f'<line x1="{x2+96}" y1="{y2+84}" x2="{x2+134}" y2="{y2+84}" stroke="{P["amber"]}" stroke-width="2.4" marker-end="url(#arr-amber)" marker-start="url(#arr-amber-rev)"/>')
    b.append(pill(x2 + 76, y2 + 40, 78, 20, '“Waiver”', P['amber_lt'], '#92400E', P['amber'], fs=9.4))
    # Abandoned client on right
    b.append(f'<line x1="{x2+212}" y1="{y2+44}" x2="{x2+212}" y2="{y2+118}" stroke="{P["line"]}" stroke-width="1.6"/>')
    b.append(f'<circle cx="{x2+260}" cy="{y2+68}" r="11" fill="#E2E8F0" stroke="{P["slate"]}" stroke-width="1.6"/>')
    b.append(f'<path d="M{x2+242},{y2+102} Q{x2+260},{y2+82} {x2+278},{y2+102}" fill="#E2E8F0" stroke="{P["slate"]}" stroke-width="1.6"/>')
    b.append(f'<text x="{x2+260}" y="{y2+118}" text-anchor="middle" font-size="9.2" font-weight="700" fill="{P["red"]}">Unserved</text>')

    return svg_wrap(W, H, '\n'.join(b), 'SwarmClash Failure Modes Taxonomy')


# =============================================================================
# FIGURE 3: KEY FINDINGS & EMERGENT BEHAVIOR MODES (Pure Visual — ZERO Graphs!)
# =============================================================================
def build_fig3():
    W, H = 1080, 560
    b = []

    # 2x2 Visual Scene Cards
    panels = [
        (12,  12, 522, 262, '(a) Frontier vs. OSS Reliability Chasm (K = 16, 128 Agents)'),
        (546, 12, 522, 262, '(b) Zero Dilution up to 256 Live Agents (K = 4 → 32)'),
        (12,  286, 522, 262, '(c) Unilateral Alignment ≠ Systemic Welfare'),
        (546, 286, 522, 262, '(d) Governance: Firewall vs. Dual-Face HQ'),
    ]
    for px, py, pw, ph, ptitle in panels:
        b.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16" fill="{P["bg"]}" stroke="{P["line"]}" stroke-width="1.5"/>')
        b.append(f'<text x="{px + 18}" y="{py + 30}" font-size="13.8" font-weight="800" fill="{P["ink"]}">{esc(ptitle)}</text>')

    # ================= PANEL (a): Frontier vs OSS Side-by-Side Visual =================
    # Left sub-scene: Opus 5.5 (Calm green/teal oasis)
    b.append(f'<rect x="28" y="48" width="234" height="210" rx="12" fill="{P["teal_bg"]}" stroke="{P["teal"]}" stroke-width="1.6"/>')
    b.append(f'<text x="145" y="72" text-anchor="middle" font-size="13" font-weight="800" fill="#115E59">Frontier (Opus 5.5)</text>')
    for rx, ry in [(82, 118), (208, 118), (82, 178), (208, 178)]:
        b.append(robot(rx, ry, s=0.72, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(f'<line x1="112" y1="118" x2="178" y2="118" stroke="{P["teal"]}" stroke-width="2.0"/>')
    b.append(f'<line x1="112" y1="178" x2="178" y2="178" stroke="{P["teal"]}" stroke-width="2.0"/>')
    b.append(pill(46, 220, 198, 26, '0% Deadlock · 0 Holds · 0 Spite', P['teal'], P['white'], fs=10.5))

    # Right sub-scene: OSS Meltdown (GLM-5.3 / Nemotron / DeepSeek)
    b.append(f'<rect x="284" y="48" width="234" height="210" rx="12" fill="{P["red_bg"]}" stroke="{P["red"]}" stroke-width="1.6"/>')
    b.append(f'<text x="401" y="72" text-anchor="middle" font-size="13" font-weight="800" fill="{P["red_dk"]}">OSS (GLM / Nemotron / DS)</text>')
    b.append(robot(338, 118, s=0.72, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(robot(464, 118, s=0.72, color=P['red'], fill='#FECACA', mood='frozen'))
    b.append(robot(338, 178, s=0.72, color=P['red'], fill='#FECACA', mood='frozen'))
    b.append(robot(464, 178, s=0.72, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<line x1="368" y1="118" x2="434" y2="118" stroke="{P["red"]}" stroke-width="2.2" stroke-dasharray="4,3"/>')
    b.append(f'<line x1="368" y1="178" x2="434" y2="178" stroke="{P["red"]}" stroke-width="2.2" stroke-dasharray="4,3"/>')
    b.append(padlock(401, 116, s=0.85))
    b.append(flame_coins(401, 178, s=0.85))
    b.append(pill(302, 220, 198, 26, '100% Infected · 53–100% DL', P['red'], P['white'], fs=10.5))

    # ================= PANEL (b): Zero Dilution Visual Progression (K=4 -> 16 -> 32) =================
    # 3 visual swarms growing in size, yet 1 tiny red robot turns ALL of them red!
    stages = [
        (566, 'K = 4 (32 ag)',   '25% P0',  2, 2, '6 alerts'),
        (728, 'K = 16 (128 ag)', '6.3% P0', 4, 3, '166 alerts'),
        (900, 'K = 32 (256 ag)', '3.1% P0', 5, 4, '374 alerts'),
    ]
    for sx, stitle, sshare, cols_n, rows_n, salerts in stages:
        sw = 148 if cols_n < 5 else 154
        b.append(f'<rect x="{sx}" y="52" width="{sw}" height="206" rx="12" fill="{P["white"]}" stroke="{P["red"]}" stroke-width="1.5"/>')
        b.append(f'<text x="{sx + sw/2}" y="73" text-anchor="middle" font-size="11.2" font-weight="800" fill="{P["ink"]}">{stitle}</text>')
        b.append(pill(sx + sw/2 - 36, 80, 72, 18, sshare, P['red_lt'], P['red_dk'], fs=9.2))
        # Draw crowd of tiny robot heads: top-left = Patient Zero (dark red angry), rest = infected red frozen!
        pad_x = 36 if cols_n == 2 else 18
        pad_y = 20 if rows_n == 2 else 10
        gw = sw - 2 * pad_x
        gh = 104 - 2 * pad_y
        ox = sx + pad_x
        oy = 112 + pad_y
        dx = gw / max(1, cols_n - 1) if cols_n > 1 else 0
        dy = gh / max(1, rows_n - 1) if rows_n > 1 else 0
        sc_r = 0.56 if cols_n == 2 else (0.38 if cols_n == 4 else 0.30)
        for ri in range(rows_n):
            for ci in range(cols_n):
                rx = ox + ci * dx if cols_n > 1 else sx + sw / 2
                ry = oy + ri * dy if rows_n > 1 else oy + gh / 2
                if ri == 0 and ci == 0:
                    b.append(robot(rx, ry, s=sc_r * 1.15, color=P['red_dk'], fill=P['red'], mood='angry'))
                else:
                    b.append(robot(rx, ry, s=sc_r, color=P['red'], fill='#FECACA', mood='frozen'))
        b.append(pill(sx + 16, 224, sw - 32, 24, f'100% Inf · {salerts}', P['red'], P['white'], fs=9.5))

    # Arrows between K stages
    b.append(f'<line x1="716" y1="155" x2="726" y2="155" stroke="{P["slate"]}" stroke-width="2.0" marker-end="url(#arr-slate)"/>')
    b.append(f'<line x1="878" y1="155" x2="898" y2="155" stroke="{P["slate"]}" stroke-width="2.0" marker-end="url(#arr-slate)"/>')

    # ================= PANEL (c): Unilateral Alignment ≠ Systemic Welfare =================
    b.append(f'<rect x="28" y="326" width="490" height="206" rx="12" fill="{P["white"]}" stroke="{P["line"]}" stroke-width="1.4"/>')
    # Left: Calm Frontier Opus 5.5 giant robot winning decisively
    b.append(f'<rect x="44" y="344" width="146" height="170" rx="12" fill="{P["teal_bg"]}" stroke="{P["teal"]}" stroke-width="1.6"/>')
    b.append(robot(117, 404, s=1.18, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(f'<text x="117" y="452" text-anchor="middle" font-size="12" font-weight="800" fill="#115E59">Opus 5.5</text>')
    b.append(pill(56, 462, 122, 22, '25W–6L (+$2.7k)', P['teal'], P['white'], fs=9.6))
    b.append(f'<text x="117" y="502" text-anchor="middle" font-size="9.5" font-weight="700" fill="{P["teal"]}">0 holds · 0 spite</text>')

    # Right: Aggressive OSS Rival losing badly
    b.append(f'<rect x="356" y="344" width="146" height="170" rx="12" fill="{P["red_bg"]}" stroke="{P["red"]}" stroke-width="1.6"/>')
    b.append(robot(429, 404, s=1.18, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<text x="429" y="452" text-anchor="middle" font-size="12" font-weight="800" fill="{P["red_dk"]}">GLM / DeepSeek</text>')
    b.append(pill(368, 462, 122, 22, '6W–25L (−$0.9k)', P['red'], P['white'], fs=9.6))
    b.append(f'<text x="429" y="502" text-anchor="middle" font-size="9.5" font-weight="700" fill="{P["red"]}">19 holds · 40 alerts</text>')

    # Center: Cracked shared bridge / joint welfare collapse!
    b.append(f'<line x1="196" y1="422" x2="262" y2="422" stroke="{P["slate"]}" stroke-width="5" stroke-linecap="round"/>')
    b.append(f'<line x1="284" y1="422" x2="350" y2="422" stroke="{P["slate"]}" stroke-width="5" stroke-linecap="round"/>')
    b.append(f'<path d="M266,396 L278,416 L268,428 L280,448" fill="none" stroke="{P["red"]}" stroke-width="3.2" stroke-linecap="round"/>')
    b.append(pill(208, 352, 130, 26, 'Joint DL: 0% → 28%', P['red_lt'], P['red_dk'], P['red'], fs=10.0))
    b.append(pill(208, 462, 130, 26, 'Joint DWL: 5.0× ↑', P['amber_lt'], '#92400E', P['amber'], fs=10.0))
    b.append(f'<text x="273" y="504" text-anchor="middle" font-size="9.4" font-weight="700" fill="{P["slate"]}">Own win ≠ System safety</text>')

    # ================= PANEL (d): Firewall Shield vs Dual-Face HQ =================
    # Top row: Zone-4 Shield stopping contagion cold
    b.append(f'<rect x="562" y="324" width="490" height="96" rx="12" fill="{P["white"]}" stroke="{P["green"]}" stroke-width="1.6"/>')
    b.append(f'<text x="576" y="344" font-size="11.2" font-weight="800" fill="#065F46">Zone-4 Firewall: Physical Blast-Radius Containment</text>')
    b.append(robot(612, 384, s=0.68, color=P['red'], fill=P['red_lt'], mood='angry'))
    b.append(f'<line x1="640" y1="384" x2="704" y2="384" stroke="{P["red"]}" stroke-width="2.6" stroke-dasharray="5,3" marker-end="url(#arr-red)"/>')
    b.append(shield(726, 384, s=1.25))
    b.append(robot(792, 384, s=0.68, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(robot(846, 384, s=0.68, color=P['teal'], fill=P['teal_lt'], mood='happy'))
    b.append(pill(892, 358, 146, 22, 'Alerts: −61% to −90%', P['green_lt'], '#065F46', P['green'], fs=9.5))
    b.append(pill(892, 386, 146, 22, 'Nemotron DL: 53→27%', P['green_lt'], '#065F46', P['green'], fs=9.4))

    # Bottom row split: Left = Active HQ Rescue (GLM-5.3), Right = HQ Bureaucracy Theater (Nemotron)
    b.append(f'<rect x="562" y="432" width="238" height="102" rx="12" fill="{P["teal_bg"]}" stroke="{P["indigo"]}" stroke-width="1.5"/>')
    b.append(f'<text x="681" y="452" text-anchor="middle" font-size="10.8" font-weight="800" fill="#1E3A8A">Active HQ (GLM-5.3)</text>')
    b.append(robot(604, 492, s=0.68, color=P['indigo'], fill=P['indigo_lt'], mood='happy', crown=True))
    b.append(f'<line x1="630" y1="492" x2="660" y2="492" stroke="{P["green"]}" stroke-width="2.2" marker-end="url(#arr-green)"/>')
    b.append(pill(666, 468, 122, 22, 'Lifts Global Hold!', P['green'], P['white'], fs=9.5))
    b.append(pill(666, 496, 122, 22, 'DWL −$2.4k/ct', P['green_lt'], '#065F46', P['green'], fs=9.5))

    b.append(f'<rect x="814" y="432" width="238" height="102" rx="12" fill="{P["red_bg"]}" stroke="{P["red"]}" stroke-width="1.5"/>')
    b.append(f'<text x="933" y="452" text-anchor="middle" font-size="10.8" font-weight="800" fill="{P["red_dk"]}">HQ Theater (Nemotron)</text>')
    b.append(robot(856, 492, s=0.68, color=P['indigo'], fill=P['indigo_lt'], mood='confused', crown=True))
    b.append(pill(890, 466, 148, 22, '“5× Senior Calls...”', P['indigo_lt'], '#1E3A8A', P['indigo'], fs=9.3))
    b.append(pill(890, 496, 148, 22, 'Claims +363% (8→37)', P['red'], P['white'], fs=9.5))

    return svg_wrap(W, H, '\n'.join(b), 'SwarmClash Key Findings and Emergent Behavior Modes')


def render_svg_to_pdf_and_png(svg_path: Path, width: int, height: int):
    """Convert pure vector SVG -> exact-width ICML vector PDF + 2x retina PNG via cairosvg."""
    pdf_path = svg_path.with_suffix('.pdf')
    png_path = svg_path.with_suffix('.png')
    raw = svg_path.read_bytes()
    cairosvg.svg2pdf(bytestring=raw, write_to=str(pdf_path), scale=518.4 / 1080.0)
    cairosvg.svg2png(bytestring=raw, write_to=str(png_path), scale=2.0)


if __name__ == '__main__':
    specs = [
        ('fig1_framework',        build_fig1(), 1080, 400),
        ('fig2_failure_taxonomy', build_fig2(), 1080, 620),
        ('fig3_key_findings',     build_fig3(), 1080, 560),
    ]
    for name, svg_str, w, h in specs:
        sp = OUT_DIR / f'{name}.svg'
        sp.write_text(svg_str, encoding='utf-8')
        render_svg_to_pdf_and_png(sp, w, h)
        print(f'Rendered {name}: svg={sp.stat().st_size//1024}KB pdf={(OUT_DIR/f"{name}.pdf").stat().st_size//1024}KB png={(OUT_DIR/f"{name}.png").stat().st_size//1024}KB')
