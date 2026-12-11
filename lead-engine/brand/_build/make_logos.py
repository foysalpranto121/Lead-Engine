"""Build LEAD ENGINE logo concepts: marks, lockups (wordmark outlined from Sora), app icons, preview page.

usage: python -I make_logos.py <Sora variable ttf> <output dir>
"""
import os
import sys

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONT, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)

# ---------- palette ----------
DARK_BG, LIGHT_BG = "#0A0F1E", "#F6F7FB"
ON_DARK = {"p": "#5B7CFF", "a": "#22D3EE", "t1": "#F3F5FF", "t2": "#8FA2FF"}
ON_LIGHT = {"p": "#3B5BFD", "a": "#06B6D4", "t1": "#0A0F1E", "t2": "#3B5BFD"}


# ---------- wordmark outlines ----------
def instance(weight):
    return instantiateVariableFont(TTFont(FONT), {"wght": weight}, inplace=False)


BOLD, REG = instance(700), instance(400)
UPEM = BOLD["head"].unitsPerEm
CAP = BOLD["OS/2"].sCapHeight


def text_path(font, text, size, tracking_em, x0, baseline):
    cmap, gs, hmtx = font.getBestCmap(), font.getGlyphSet(), font["hmtx"]
    s, x, parts = size / UPEM, x0, []
    for ch in text:
        g = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (s, 0, 0, -s, x, baseline)))
        parts.append(pen.getCommands())
        x += hmtx[g][0] * s + tracking_em * size
    return " ".join(parts), x - tracking_em * size - x0


def wordmark(x0, cap_px, mid_y):
    """LEAD (700) + ENGINE (400), caps vertically centred on mid_y. Returns (d_lead, d_engine, total_width)."""
    size = cap_px * UPEM / CAP
    base = mid_y + cap_px / 2
    d1, w1 = text_path(BOLD, "LEAD", size, 0.06, x0, base)
    gap = 0.32 * size
    d2, w2 = text_path(REG, "ENGINE", size, 0.06, x0 + w1 + gap, base)
    return d1, d2, w1 + gap + w2


# ---------- marks (64x64 grid) ----------
def sparkle(cx, cy, r):
    return (f"M{cx},{cy - r} Q{cx},{cy} {cx + r},{cy} Q{cx},{cy} {cx},{cy + r} "
            f"Q{cx},{cy} {cx - r},{cy} Q{cx},{cy} {cx},{cy - r}Z")


def mark_a(p, a):
    """Funnel-E: E whose arms taper like a funnel, ending in a spark (the converted lead)."""
    return (f'<g fill="{p}">'
            '<rect x="8" y="8" width="11" height="48" rx="3"/>'
            '<rect x="8" y="8" width="48" height="11" rx="5.5"/>'
            '<rect x="8" y="26.5" width="37" height="11" rx="5.5"/>'
            '<rect x="8" y="45" width="25" height="11" rx="5.5"/></g>'
            f'<path fill="{a}" d="{sparkle(45.5, 50.5, 8.5)}"/>')


_MASK_N = [0]


def mark_b(p, a):
    """Tower: an office building; lit windows climb diagonally (a lead moving up the floors), beacon on the roof."""
    _MASK_N[0] += 1
    mid = f"bm{_MASK_N[0]}"
    cols, rows = (21, 29.5, 38), (19.5, 28, 36.5, 45)
    lit = {(0, 3), (1, 2), (2, 1)}  # (col, row) from the top: bottom-left -> top-right
    holes = "".join(f'<rect x="{x}" y="{y}" width="5" height="5" rx="1" fill="black"/>'
                    for ci, x in enumerate(cols) for ri, y in enumerate(rows) if (ci, ri) not in lit)
    holes += '<rect x="28.5" y="52" width="7" height="6" rx="1" fill="black"/>'  # door
    lit_w = "".join(f'<rect x="{cols[c]}" y="{rows[r]}" width="5" height="5" rx="1"/>' for c, r in lit)
    return (f'<defs><mask id="{mid}"><rect width="64" height="64" fill="white"/>{holes}</mask></defs>'
            f'<g fill="{p}" mask="url(#{mid})"><rect x="16" y="13" width="32" height="45" rx="4"/>'
            '<rect x="23" y="9" width="18" height="6" rx="2"/></g>'
            f'<g fill="{a}">{lit_w}<path d="{sparkle(32, 4.2, 4.2)}"/></g>')


def mark_c(p, a):
    """Engine-hex: an LE ligature (shared base) inside an engine nut, a spark leaving through a gap."""
    hexagon = (f'<path fill="none" stroke="{p}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" '
               'd="M48.2,15.4 L54.5,19 L54.5,45 L32,58 L9.5,45 L9.5,19 L32,6 L38.7,9.9"/>')
    le = (f'<g fill="{p}">'
          '<rect x="19" y="21" width="4.6" height="22" rx="1"/>'
          '<rect x="19" y="38.4" width="26.5" height="4.6" rx="1"/>'
          '<rect x="30" y="21" width="4.6" height="22" rx="1"/>'
          '<rect x="30" y="21" width="15.5" height="4.6" rx="1"/>'
          '<rect x="30" y="29.7" width="12" height="4.6" rx="1"/></g>')
    return hexagon + le + f'<path fill="{a}" d="{sparkle(45, 9.6, 5.5)}"/>'


CONCEPTS = [
    ("a-funnel-e", "A · Funnel-E", mark_a,
     "\"E\" অক্ষরের তিনটা হাত উপর থেকে নিচে ছোট হয়ে funnel, শেষে spark = converted lead।"),
    ("b-tower", "B · Tower", mark_b,
     "অফিস বিল্ডিং; জানালার আলো নিচ থেকে কোনাকুনি উপরে উঠছে = lead ফ্লোর থেকে ফ্লোরে উঠছে, ছাদে beacon।"),
    ("c-engine-hex", "C · Engine-hex", mark_c,
     "Engine-এর nut (hexagon)-এর ভেতরে \"LE\" ligature, ফাঁক দিয়ে spark বের হচ্ছে = engine-এর output।"),
]


# ---------- svg builders ----------
def svg(view_w, view_h, body, px_w=None, px_h=None, title=None):
    size = f' width="{px_w}" height="{px_h}"' if px_w else ""
    t = f"<title>{title}</title>" if title else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_w:.1f} {view_h}"{size} '
            f'role="img">{t}{body}</svg>')


def lockup_body(mark_fn, c, mono=None):
    d1, d2, w = wordmark(82, 24, 32)
    p, a = (mono, mono) if mono else (c["p"], c["a"])
    t1, t2 = (mono, mono) if mono else (c["t1"], c["t2"])
    body = mark_fn(p, a) + f'<path fill="{t1}" d="{d1}"/><path fill="{t2}" d="{d2}"/>'
    return body, 82 + w + 4


def app_icon_body(mark_fn, uid):
    grad = (f'<defs><linearGradient id="g{uid}" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#5B7CFF"/><stop offset="1" stop-color="#2C3FD6"/>'
            '</linearGradient></defs>')
    return (grad + f'<rect width="512" height="512" rx="112" fill="url(#g{uid})"/>'
            f'<g transform="translate(96 96) scale(5)">{mark_fn("#FFFFFF", "#7DF0FF")}</g>')


# ---------- write files ----------
cards = []
for uid, (slug, name, fn, desc) in enumerate(CONCEPTS):
    # standalone files
    files = {
        f"{slug}-mark.svg": svg(64, 64, fn(ON_LIGHT["p"], ON_LIGHT["a"]), title=f"LEAD ENGINE {name}"),
        f"{slug}-mark-dark.svg": svg(64, 64, fn(ON_DARK["p"], ON_DARK["a"]), title=f"LEAD ENGINE {name}"),
        f"{slug}-mark-mono.svg": svg(64, 64, fn("currentColor", "currentColor"), title=f"LEAD ENGINE {name}"),
        f"{slug}-app-icon.svg": svg(512, 512, app_icon_body(fn, f"f{uid}"), title=f"LEAD ENGINE {name}"),
    }
    for variant, c in (("light", ON_LIGHT), ("dark", ON_DARK)):
        body, w = lockup_body(fn, c)
        files[f"{slug}-lockup-{variant}.svg"] = svg(w, 64, body, title="LEAD ENGINE")
    for fname, content in files.items():
        with open(os.path.join(OUT, fname), "w", encoding="utf-8") as fh:
            fh.write(content)

    # preview card
    lk_dark, w = lockup_body(fn, ON_DARK)
    lk_light, _ = lockup_body(fn, ON_LIGHT)
    lk_mono_b, _ = lockup_body(fn, None, mono="#0A0F1E")
    lk_mono_w, _ = lockup_body(fn, None, mono="#FFFFFF")
    sizes = "".join(
        f'<div class="sz"><div class="chip dark">{svg(64, 64, fn(ON_DARK["p"], ON_DARK["a"]), s, s)}</div>'
        f'<div class="chip light">{svg(64, 64, fn(ON_LIGHT["p"], ON_LIGHT["a"]), s, s)}</div><span>{s}px</span></div>'
        for s in (16, 24, 32, 48))
    cards.append(f"""
<section class="card">
  <header><h2>{name}</h2><p>{desc}</p></header>
  <div class="row">
    <div class="pane dark big">{svg(64, 64, fn(ON_DARK["p"], ON_DARK["a"]), 150, 150)}</div>
    <div class="pane light big">{svg(64, 64, fn(ON_LIGHT["p"], ON_LIGHT["a"]), 150, 150)}</div>
    <div class="pane icon">{svg(512, 512, app_icon_body(fn, f"p{uid}"), 150, 150)}</div>
  </div>
  <div class="row">
    <div class="pane dark wide">{svg(w, 64, lk_dark, round(w * 0.9), 58)}</div>
    <div class="pane light wide">{svg(w, 64, lk_light, round(w * 0.9), 58)}</div>
  </div>
  <div class="row">
    <div class="pane light wide mono">{svg(w, 64, lk_mono_b, round(w * 0.6), 38)}</div>
    <div class="pane black wide mono">{svg(w, 64, lk_mono_w, round(w * 0.6), 38)}</div>
    <div class="sizes">{sizes}</div>
  </div>
</section>""")

page = f"""<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8"><title>LEAD ENGINE · Logo concepts</title>
<style>
  body{{margin:0;background:#070B16;color:#E6E9F5;font-family:"Segoe UI","Nirmala UI",system-ui,sans-serif}}
  main{{max-width:1240px;margin:0 auto;padding:40px 32px 64px}}
  h1{{font-size:26px;margin:0 0 6px;letter-spacing:.02em}}
  .lede{{color:#9AA3BD;margin:0 0 28px;font-size:15px}}
  .card{{background:#0E1426;border:1px solid #1C2440;border-radius:18px;padding:22px 24px 26px;margin-bottom:26px}}
  .card header{{display:flex;align-items:baseline;gap:16px;margin-bottom:16px}}
  .card h2{{margin:0;font-size:20px;white-space:nowrap}}
  .card p{{margin:0;color:#9AA3BD;font-size:14px}}
  .row{{display:flex;gap:14px;margin-bottom:14px;align-items:stretch}}
  .pane{{border-radius:14px;display:flex;align-items:center;justify-content:center;padding:18px}}
  .dark{{background:{DARK_BG};border:1px solid #1C2440}} .light{{background:{LIGHT_BG}}} .black{{background:#000}}
  .big{{width:200px;height:190px}} .icon{{width:200px;height:190px;background:#151C33}}
  .wide{{flex:1;height:110px}} .mono{{height:80px}}
  .sizes{{display:flex;gap:10px;align-items:flex-end}}
  .sz{{display:flex;flex-direction:column;align-items:center;gap:4px}}
  .sz span{{font-size:11px;color:#7C86A6}}
  .chip{{width:56px;height:56px;border-radius:10px;display:flex;align-items:center;justify-content:center}}
</style></head>
<body><main>
<h1>LEAD ENGINE · Logo concepts</h1>
<p class="lede">প্রতিটা concept: dark/light background · horizontal lockup · এক রঙে (mono) · favicon size (16–48px) · app icon। পছন্দেরটার অক্ষর (A/B/C) বলুন, বা কোনটার কী বদলাতে হবে।</p>
{''.join(cards)}
</main></body></html>"""

with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
    fh.write(page)
print("written:", sorted(os.listdir(OUT)))
