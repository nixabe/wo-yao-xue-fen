"""
Build the image-first A3 poster (v2), based on PROJECT_OVERVIEW.

    python poster/build_v2.py [--preview out.png]

Inputs:  poster/team.json, poster/ui_screenshot_1211.png (System 2 card, live run 2026-12-11), poster/qr.svg (or qr.png)
Output:  poster/Group_<n>_TalentAttritionRiskAgent_Poster_v2.pdf
Numbers come from the project overview (docs/final_report.md, README.md, data/company.db).
"""
import html
import json
import re
import sys
import tempfile
from pathlib import Path

from build import find_browser, qr_block, render   # same folder

HERE = Path(__file__).resolve().parent

INK, MUTED, LINE, GRID = "#16201c", "#56645e", "#cfd8d2", "#e4eae6"
TEAL, TEAL_BG, DEEP = "#0d6b63", "#e3f0ee", "#0a4f49"
ORANGE, ORANGE_BG = "#a8540a", "#fbeadb"
RED, RED_BG = "#b62a20", "#fae4e2"
GREY_BG = "#eef2ef"
S1, S2 = "#d0621c", "#009483"      # chart series; validated: CVD ΔE 12.9, contrast ≥ 3:1 on white

# ---------------------------------------------------------------- icons (drawn on a 24 × 24 grid)
ICONS = {
    "chat": '<path d="M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/>'
            '<path d="M7 8.5h10M7 12h6"/>',
    "ticket": '<path d="M3 7a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v3a2 2 0 0 0 0 4v3a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-3a2 2 0 0 0 0-4z"/>'
              '<path d="M15 6.5v2M15 11v2M15 15.5v2"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-4 2.9-6.5 6.5-6.5s6.5 2.5 6.5 6.5"/>'
             '<path d="M15.5 4.8a3.5 3.5 0 0 1 0 6.4M18 13.8c2.2.8 3.5 3 3.5 6.2"/>',
    "shield": '<path d="M12 2.5l8 3v6.2c0 4.6-3.4 8.4-8 9.8-4.6-1.4-8-5.2-8-9.8V5.5z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "robot": '<rect x="4.5" y="8" width="15" height="11.5" rx="2.5"/><path d="M12 4.5V8M2 13v2.5M22 13v2.5"/>'
             '<circle cx="12" cy="3.5" r="1.2"/><circle cx="9.3" cy="13" r="1.1" fill="currentColor"/>'
             '<circle cx="14.7" cy="13" r="1.1" fill="currentColor"/><path d="M9.5 16.5h5"/>',
    "doccheck": '<path d="M6 2.5h8.5l4 4V21.5H6z"/><path d="M14 2.5v4.5h4.5"/><path d="M9 14l2.2 2.2L15.5 12"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3L21 21"/><path d="M8 9h5M8 12h3.5"/>',
    "bars": '<path d="M3.5 20.5h17"/><rect x="5.5" y="12" width="3" height="8.5"/><rect x="10.5" y="6" width="3" height="14.5"/>'
            '<rect x="15.5" y="14.5" width="3" height="6"/>',
    "merge": '<circle cx="4.5" cy="5" r="2"/><circle cx="4.5" cy="12" r="2"/><circle cx="4.5" cy="19" r="2"/>'
             '<path d="M6.5 5c6 0 7 7 10.5 7M6.5 12h10.5M6.5 19c6 0 7-7 10.5-7"/><path d="M17 9l3 3-3 3"/>',
    "monitor": '<rect x="2.5" y="3.5" width="19" height="13" rx="1.5"/><path d="M8.5 21h7M12 16.5V21"/>',
    "cloud": '<path d="M7 19h10.5a4.5 4.5 0 0 0 .6-9A6.5 6.5 0 0 0 5.6 9.6 4.8 4.8 0 0 0 7 19z"/>',
    "db": '<ellipse cx="12" cy="5.5" rx="7.5" ry="3"/><path d="M4.5 5.5v13c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-13"/>'
          '<path d="M4.5 12c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3"/>',
    "log": '<rect x="4.5" y="2.5" width="15" height="19" rx="1.5"/><path d="M8 7.5h8M8 11.5h8M8 15.5h5"/>',
    "alert": '<path d="M12 3L22 20.5H2z"/><path d="M12 9.5v5"/><circle cx="12" cy="17.5" r=".9" fill="currentColor"/>',
    "question": '<circle cx="12" cy="12" r="9"/><path d="M9.3 9.4a2.8 2.8 0 1 1 3.9 2.6c-.8.3-1.2 1-1.2 1.8v.7"/>'
                '<circle cx="12" cy="17.2" r=".9" fill="currentColor"/>',
    "fire": '<path d="M12 21.5c-4 0-7-2.8-7-6.6 0-4.3 4-6.4 4.5-10.9 3 1.9 4.5 4.6 4.3 7.4 1-.6 1.8-1.7 2.1-3 1.9 1.7 3.1 4 3.1 6.5 0 3.8-3 6.6-7 6.6z"/>',
    "key": '<circle cx="7.5" cy="12" r="4.5"/><path d="M12 12h9.5M18 12v3.5M21 12v2.5"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="11" rx="2"/><path d="M8 10.5V7a4 4 0 0 1 8 0v3.5"/>',
}


def icon_svg(name, size_mm, color, sw=1.8):
    """Icon as an inline <svg> element for HTML."""
    return (f'<svg class="ico" data-icon="{name}" data-color="{color}" data-sw="{sw}" '
            f'viewBox="0 0 24 24" width="{size_mm}mm" height="{size_mm}mm" fill="none" stroke="{color}" '
            f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" style="color:{color}">'
            f'{ICONS[name]}</svg>')


def icon_at(name, cx, cy, size, color, sw=1.8):
    """Icon placed inside an SVG drawn in mm."""
    s = size / 24
    return (f'<g class="ico" data-icon="{name}" data-color="{color}" data-sw="{sw}" '
            f'transform="translate({cx - size / 2},{cy - size / 2}) scale({s})" fill="none" stroke="{color}" '
            f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" style="color:{color}">{ICONS[name]}</g>')


def t(x, y, s, size=3.4, fill=INK, weight=400, anchor="middle", mono=False):
    family = "Consolas, 'Cascadia Mono', monospace" if mono else "'Segoe UI', Arial, sans-serif"
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{html.escape(s)}</text>')


def rect(x, y, w, h, fill, stroke="none", rx=2, sw=0.5, dash=False):
    d = ' stroke-dasharray="1.6 1.2"' if dash else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'


def arrow(path, color=INK, dashed=False, width=0.6):
    dash = ' stroke-dasharray="1.6 1.2"' if dashed else ""
    return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}"{dash} marker-end="url(#h-{color[1:]})"/>'


def markers(*colors):
    return "<defs>" + "".join(
        f'<marker id="h-{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="4.5" markerHeight="4.5" '
        f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>' for c in colors) + "</defs>"


# ---------------------------------------------------------------- 2 · architecture (mm)
ARCH_W, ARCH_H = 277, 193


def chips(x, y, items, max_w, kind):
    """Flow-layout chips; returns (svg, height). kind: tool | res."""
    out, cx, cy, h = [], x, y, 5.6
    for s in items:
        w = len(s) * 1.68 + 4.5
        if cx + w > x + max_w:
            cx, cy = x, cy + h + 1.8
        if kind == "tool":
            out += [rect(cx, cy, w, h, TEAL_BG, TEAL, 1.3, 0.3), t(cx + w / 2, cy + 3.9, s, 2.85, DEEP, 700, mono=True)]
        else:
            out += [rect(cx, cy, w, h, "#ffffff", ORANGE, 1.3, 0.4, True), t(cx + w / 2, cy + 3.9, s, 2.85, ORANGE, 700, mono=True)]
        cx += w + 1.8
    return "".join(out), cy + h - y


def architecture() -> str:
    o = [f'<svg viewBox="0 0 {ARCH_W} {ARCH_H}" width="{ARCH_W}mm" height="{ARCH_H}mm">', markers(INK, TEAL, ORANGE)]

    # top row: users → UI ; external LLM API
    o += [rect(2, 1, 58, 17, GREY_BG, LINE, 3), icon_at("users", 14, 9.5, 10, INK), t(38, 11, "HR users", 4.2, INK, 700),
          rect(80, 1, 62, 17, TEAL_BG, TEAL, 3), icon_at("monitor", 93, 9.5, 10, TEAL), t(120, 11, "Streamlit UI", 4.6, TEAL, 700),
          rect(172, 1, 103, 17, ORANGE_BG, ORANGE, 3), icon_at("cloud", 190, 9.5, 11, ORANGE),
          t(232, 8.6, "External LLM API", 4.6, ORANGE, 700), t(232, 14, "llama.cpp · OpenAI · Claude · Gemini · Clef-Flash judge", 3, MUTED),
          arrow("M60 9.5 H79")]

    # Agent Coordinator = MCP client, six agents in a row
    o += [rect(2, 27, 273, 62, "#ffffff", TEAL, 3, 0.7),
          rect(2, 27, 273, 9, TEAL, TEAL, 3), rect(2, 32, 273, 4, TEAL, TEAL, 0),
          icon_at("merge", 106, 31.5, 5.5, "#ffffff", 2),
          t(111.5, 33.3, "Agent Coordinator  =  MCP Client", 4.4, "#ffffff", 700, "start")]
    agents = [("shield", "Injection Guard", RED_BG, RED, "code"),
              ("robot", "Analyst × 3", ORANGE_BG, ORANGE, "LLM"),
              ("doccheck", "Evidence", TEAL_BG, TEAL, "code"),
              ("search", "Grounding", TEAL_BG, TEAL, "+ judge model"),
              ("bars", "Statistics", TEAL_BG, TEAL, "code"),
              ("merge", "Consistency", TEAL_BG, TEAL, "code")]
    xs = [6 + i * 45 for i in range(6)]
    for i, (x, (ic, name, fill, stroke, kind)) in enumerate(zip(xs, agents)):
        if i == 1:   # three parallel drafts
            o += [rect(x + 2.4, 42, 38, 40, fill, stroke, 3), rect(x + 1.2, 43, 38, 40, fill, stroke, 3)]
        o += [rect(x, 44, 38, 40, fill, stroke, 3),
              f'<circle cx="{x + 4.5}" cy="48.5" r="2.5" fill="{stroke}"/>', t(x + 4.5, 49.6, str(i + 1), 3.1, "#fff", 700),
              icon_at(ic, x + 19, 57, 14, stroke, 1.6),
              t(x + 19, 72.5, name, 4, INK, 700),
              rect(x + 5, 76.3, 28, 5, "#ffffff", stroke, 2.5), t(x + 19, 79.8, kind, 2.9, stroke, 700)]
    for x in xs[:-1]:
        o.append(arrow(f"M{x + 38} 64 H{x + 44.4}", INK, False, 0.8))
    # verification bracket over the four auditors
    o += [f'<path d="M{xs[2]} 41 V39.5 H{xs[5] + 38} V41" fill="none" stroke="{TEAL}" stroke-width="0.5"/>',
          t((xs[2] + xs[5] + 38) / 2, 38.6, "multi-agent verification", 3, TEAL, 700)]
    o += [arrow("M100 18 V22.5 H25 V43.4"),
          arrow("M269 64 H273 V22.5 H130 V18.8", TEAL), t(154, 21.3, "verified report", 3, TEAL, 700),
          arrow(f"M{xs[1] + 19} 41.5 V39.5 H92.7 V25 H186 V18.8", ORANGE, True)]

    # MCP bus
    o += [rect(2, 96, 273, 9, TEAL, TEAL, 2),
          t(138.5, 102, "Model Context Protocol  ·  stdio", 4.2, "#fff", 700)]
    for x in xs:
        o.append(f'<path d="M{x + 19} 84.6 V95.4" stroke="{TEAL}" stroke-width="0.6" stroke-dasharray="1.6 1.2" '
                 f'marker-start="url(#h-{TEAL[1:]})" marker-end="url(#h-{TEAL[1:]})" fill="none"/>')

    # three MCP servers: tools + resources only
    servers = [(2, 97, "hr-records-server", "lock",
                ["get_record", "list_records", "get_employee", "list_employees", "scan_security_events"], ["hr://employees"]),
               (104, 99, "hr-analytics-server", "bars",
                ["employee_stats", "department_baseline", "count_events"],
                ["hr://metrics/definitions", "hr://departments/{d}/baseline"]),
               (208, 67, "verification-log-server", "log", ["append_finding", "query_findings"], ["log://findings/summary"])]
    top, hgt = 113, 50
    for x, w, name, ic, tools, res in servers:
        mid = x + w / 2
        o += [arrow(f"M{mid} 105 V{top - 0.6}", TEAL), rect(x, top, w, hgt, "#ffffff", TEAL, 3, 0.6),
              rect(x, top, w, 9, TEAL_BG, TEAL, 3, 0.6), rect(x + 0.3, top + 5, w - 0.6, 3.7, TEAL_BG, "none", 0),
              icon_at(ic, x + 6, top + 4.5, 6, TEAL, 2), t(x + 11, top + 6, name, 3.9, DEEP, 700, "start", True),
              t(x + 3.5, top + 14.5, "TOOLS", 2.7, MUTED, 700, "start")]
        svg, h = chips(x + 3.5, top + 16, tools, w - 7, "tool")
        ry = top + 16 + h + 4.5
        o += [svg, t(x + 3.5, ry, "RESOURCES", 2.7, MUTED, 700, "start")]
        svg, _ = chips(x + 3.5, ry + 1.5, res, w - 7, "res")
        o.append(svg)

    # data stores
    def database(x, w, y, label):
        mid = x + w / 2
        return [f'<path d="M{x} {y} v10 c0 4 {w} 4 {w} 0 v-10" fill="{GREY_BG}" stroke="{MUTED}" stroke-width="0.5"/>',
                f'<ellipse cx="{mid}" cy="{y}" rx="{w / 2}" ry="2.4" fill="#ffffff" stroke="{MUTED}" stroke-width="0.5"/>',
                t(mid, y + 8.2, label, 3.8, INK, 700)]

    o += database(62, 88, 173, "SQLite company.db · read-only")
    o += database(213.5, 56, 173, "verification_log.csv")
    o += [arrow("M50.5 163 V167 H70 V171.4"), arrow("M153.5 163 V167 H140 V171.4"), arrow("M241.5 163 V171.4")]

    # legend
    def key(x, y, fill, stroke, label, dash=False):
        return [rect(x, y - 3.2, 6, 4, fill, stroke, 1, 0.45, dash), t(x + 7.5, y, label, 3, INK, 400, "start")]

    ly = 191
    o += key(2, ly, RED_BG, RED, "security") + key(25, ly, ORANGE_BG, ORANGE, "LLM drafting") \
        + key(55, ly, TEAL_BG, TEAL, "code / audit") + key(170, ly, TEAL_BG, TEAL, "MCP tool") \
        + key(195, ly, "#ffffff", ORANGE, "MCP resource", True)
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- 3 · KPI chart (mm)
KPIS = [  # label, scale max, target, target text, S1 range, S2 range, S1 text, S2 text
    ("Precision", 100, 80, "≥ 80%", (27, 60), (100, 100), "27–60%", "100%"),
    ("Recall", 100, 80, "≥ 80%", (100, 100), (100, 100), "100%", "100%"),
    ("Bad citations", 10, 0, "0", (4, 9), (0, 0), "4–9", "0"),
    ("Sec / dept", 200, 120, "≤ 120", (92, 97), (86, 100), "92–97", "86–100"),
]


def legend(x, y, items):
    out, cx = [], x
    for label, color, kind in items:
        if kind == "bar":
            out.append(f'<rect x="{cx}" y="{y - 2.4}" width="5" height="3" rx="0.8" fill="{color}"/>')
        else:
            out.append(f'<line x1="{cx + 2.5}" x2="{cx + 2.5}" y1="{y - 3}" y2="{y + 1}" stroke="{color}" '
                       f'stroke-width="0.5" stroke-dasharray="1 0.7"/>')
        out.append(t(cx + 6.5, y, label, 3.1, INK, 400, "start"))
        cx += 7 + len(label) * 1.75 + 4
    return "".join(out)


def kpi_chart(width=100) -> str:
    x0, x1, vx, top, step = 23, width - 19, width - 17.5, 8, 12
    height = top + step * len(KPIS)
    o = [f'<svg viewBox="0 0 {width} {height}" width="{width}mm" height="{height}mm">',
         legend(x0, 3.6, [("System 1", S1, "bar"), ("System 2", S2, "bar"), ("target", MUTED, "line")])]

    def mark(lo, hi, y, color, sc):
        if lo == hi:
            return f'<circle cx="{sc(lo)}" cy="{y}" r="1.6" fill="{color}" stroke="#fff" stroke-width="0.5"/>'
        return (f'<line x1="{sc(lo)}" x2="{sc(hi)}" y1="{y}" y2="{y}" stroke="{color}" stroke-width="2.8" '
                f'stroke-linecap="round"/>')

    for i, (name, mx, target, ttext, r1, r2, w1, w2) in enumerate(KPIS):
        y = top + i * step

        def sc(v, mx=mx):
            return x0 + v / mx * (x1 - x0)

        o += [t(0, y + 4.3, name, 3.3, INK, 700, "start"), t(0, y + 8.3, "target " + ttext, 2.8, MUTED, 400, "start"),
              f'<line x1="{x0}" x2="{x1}" y1="{y + 3}" y2="{y + 3}" stroke="{GRID}" stroke-width="0.3"/>',
              f'<line x1="{x0}" x2="{x1}" y1="{y + 7.6}" y2="{y + 7.6}" stroke="{GRID}" stroke-width="0.3"/>',
              f'<line x1="{sc(target)}" x2="{sc(target)}" y1="{y + 0.6}" y2="{y + 10}" stroke="{MUTED}" '
              f'stroke-width="0.5" stroke-dasharray="1 0.7"/>',
              mark(*r1, y + 3, S1, sc), mark(*r2, y + 7.6, S2, sc),
              t(vx, y + 4, w1, 2.9, MUTED, 400, "start"), t(vx, y + 8.7, w2, 3.3, INK, 700, "start")]
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- page
CSS = f"""
@page {{ size: 297mm 420mm; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: 297mm; height: 420mm; overflow: hidden; }}
body {{ font-family: 'Segoe UI', 'Microsoft JhengHei', Arial, sans-serif; color: {INK}; background: #fff;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
header {{ height: 36mm; background: linear-gradient(120deg, {DEEP}, {TEAL}); color: #fff; padding: 5.5mm 10mm 0;
         position: relative; }}
header h1 {{ font-size: 40pt; line-height: 1.02; letter-spacing: -0.5pt; }}
header .tag {{ font-size: 15pt; margin-top: 1.5mm; }}
header .who {{ font-size: 10pt; margin-top: 2mm; opacity: .9; }}
header .group {{ position: absolute; right: 10mm; top: 6mm; text-align: center; border: 0.6mm solid #fff;
                border-radius: 3mm; padding: 1.5mm 5mm; }}
header .group small {{ display: block; font-size: 9pt; letter-spacing: 1pt; }}
header .group b {{ font-size: 30pt; line-height: 1; }}
header .team {{ position: absolute; right: 10mm; top: 25mm; font-size: 11.5pt; font-weight: 600; }}
section {{ padding: 0 10mm; }}
h2 {{ display: flex; align-items: center; gap: 2.5mm; font-size: 17pt; color: {TEAL}; margin: 4mm 0 2.5mm; }}
h2 .n {{ width: 8mm; height: 8mm; border-radius: 50%; background: {TEAL}; color: #fff; font-size: 12pt;
        display: flex; align-items: center; justify-content: center; }}
h2 .rule {{ flex: 1; height: 0.5mm; background: {LINE}; }}
.lab {{ font-size: 9pt; font-weight: 700; color: {MUTED}; text-transform: uppercase; letter-spacing: .5pt;
       margin-bottom: 1.5mm; }}
.flow {{ display: flex; align-items: center; gap: 2.5mm; }}
.to {{ color: {MUTED}; font-size: 20pt; line-height: 1; }}
.s1 {{ display: grid; grid-template-columns: 162mm 1fr; gap: 8mm; }}
.srcs {{ display: grid; gap: 1.5mm; }}
.src {{ display: grid; grid-template-columns: 8mm 1fr; align-items: center; gap: 1.5mm; background: {GREY_BG};
       border-radius: 2mm; padding: 1mm 2.5mm 1mm 1.5mm; width: 37mm; }}
.src b {{ font-size: 12pt; display: block; line-height: 1; }}
.src span {{ font-size: 8pt; color: {MUTED}; }}
.big {{ text-align: center; background: {ORANGE_BG}; border-radius: 3mm; padding: 3mm 3mm; width: 38mm; }}
.big b {{ display: block; font-size: 28pt; color: {ORANGE}; line-height: 1; font-weight: 800; }}
.big span {{ font-size: 9.5pt; font-weight: 600; display: block; margin-top: 1mm; }}
.pains {{ display: flex; gap: 3mm; }}
.node {{ text-align: center; width: 20mm; font-size: 9.5pt; font-weight: 600; line-height: 1.15; }}
.node .c {{ width: 14mm; height: 14mm; border-radius: 50%; margin: 0 auto 1.5mm; display: flex; align-items: center;
           justify-content: center; }}
.node.red .c {{ background: {RED_BG}; border: 0.5mm solid {RED}; }}
.node.teal .c {{ background: {TEAL_BG}; border: 0.5mm solid {TEAL}; }}
.right {{ border-left: 0.4mm solid {LINE}; padding-left: 7mm; }}
.users {{ display: flex; gap: 2mm; margin-bottom: 3.5mm; }}
.users .node {{ width: 24mm; }}
.kpis {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.8mm; }}
.kpi {{ border: 0.4mm solid {TEAL}; border-radius: 4mm; padding: 1mm 2.5mm; font-size: 9.5pt; white-space: nowrap; }}
.kpi b {{ color: {TEAL}; }}
.arch svg {{ display: block; }}
.s3 {{ display: grid; grid-template-columns: 112mm 1fr 44mm; gap: 7mm; align-items: start; }}
.shot img {{ width: 100%; display: block; border: 0.3mm solid {LINE}; border-radius: 2mm; }}
.cap {{ font-size: 8.5pt; color: {MUTED}; margin-top: 1mm; }}
.nums {{ display: grid; grid-template-columns: 1fr 1fr; gap: 3mm; margin-top: 3mm; }}
.num {{ background: {TEAL_BG}; border-radius: 2mm; padding: 1.8mm 3mm; }}
.num b {{ display: block; font-size: 19pt; color: {TEAL}; line-height: 1.1; white-space: nowrap; }}
.num span {{ font-size: 9.5pt; }}
.qrbox {{ text-align: center; border: 0.5mm solid {TEAL}; border-radius: 3mm; padding: 3mm 2mm; }}
.qrbox .qr img, .qrbox .qr .empty {{ width: 38mm; height: 38mm; display: block; margin: 0 auto; image-rendering: pixelated; }}
.qrbox .gh {{ font-size: 13pt; font-weight: 700; color: {TEAL}; margin-top: 2mm; }}
.qrbox .url {{ font-size: 9pt; font-weight: 600; margin-top: 0.8mm; line-height: 1.25; }}
footer {{ position: absolute; bottom: 0; left: 0; right: 0; height: 8mm; background: {ORANGE_BG};
         font-size: 9.5pt; display: flex; align-items: center; padding: 0 10mm; }}
footer b {{ color: {ORANGE}; margin-right: 1.5mm; }}
"""


def node(ic, label, cls):
    color = RED if cls == "red" else TEAL
    return f'<div class="node {cls}"><div class="c">{icon_svg(ic, 8, color, 1.9)}</div>{label}</div>'


def page(team: dict) -> str:
    esc = html.escape
    srcs = "".join(f'<div class="src">{icon_svg(ic, 7, TEAL)}<div><b>{n}</b><span>{w}</span></div></div>'
                   for ic, n, w in (("chat", "2,908", "messages"), ("ticket", "324", "tickets"), ("clock", "1,000", "attendance")))
    pains = "".join(node(ic, label, "red") for ic, label in
                    (("clock", "Noticed<br>too late"), ("fire", "Burnout<br>hidden"), ("alert", "Wrong<br>flags")))
    users = "".join(node(ic, label, "teal") for ic, label in
                    (("user", "HR partner"), ("users", "Line manager"), ("key", "Executive")))
    kpis = "".join(f'<div class="kpi">{a} <b>{b}</b></div>' for a, b in
                   (("Precision", "≥ 80%"), ("Recall", "≥ 80%"), ("Bad citations", "0"), ("Latency", "≤ 120 s")))
    url = team["repo_url"]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Poster</title><style>{CSS}</style></head><body>
<header>
  <h1>{esc(team["project_title"])}</h1>
  <div class="tag">Every claim is checked before HR sees it</div>
  <div class="who">AI Language Model System Integration · Fall 2026 · Business &amp; Enterprise Agents</div>
  <div class="group"><small>GROUP</small><b>{esc(str(team["group"]))}</b></div>
  <div class="team">{esc(" · ".join(team["members"]))}</div>
</header>

<section>
  <h2><span class="n">1</span>Problem &amp; Core Pain Points<span class="rule"></span></h2>
  <div class="s1">
    <div>
      <div class="lab">One month of a 50-person company</div>
      <div class="flow">
        <div class="srcs">{srcs}</div><span class="to">→</span>
        <div class="big"><b>4,232</b><span>records / month<br>≈ 5.9 h to read</span></div><span class="to">→</span>
        <div class="pains">{pains}</div>
      </div>
    </div>
    <div class="right">
      <div class="lab">Target users</div>
      <div class="users">{users}</div>
      <div class="lab">KPI targets</div>
      <div class="kpis">{kpis}</div>
    </div>
  </div>
</section>

<section class="arch">
  <h2><span class="n">2</span>MCP System Architecture<span class="rule"></span></h2>
  {architecture()}
</section>

<section>
  <h2><span class="n">3</span>System Highlights &amp; QR Code<span class="rule"></span></h2>
  <div class="s3">
    <div class="shot"><img src="{(HERE / "ui_screenshot_1211.png").as_uri()}" alt="System 2 result card">
      <div class="cap">System 2 page · live run 2026-12-11</div></div>
    <div>
      <div class="lab">System 1 → System 2 · live run 12-11, 2 companies × 3</div>
      {kpi_chart()}
      <div class="nums">
        <div class="num"><b>0 / 345</b><span>bad citations shown</span></div>
        <div class="num"><b>−73~88%</b><span>prompt size</span></div>
      </div>
    </div>
    <div class="qrbox">
      <div class="qr">{qr_block()}</div>
      <div class="gh">GitHub</div>
      <div class="url">{esc(re.sub(r"^https://|[^/]+$", "", url))}<br>{esc(url.rsplit("/", 1)[-1])}</div>
    </div>
  </div>
</section>

<footer><b>Note</b> Synthetic data · small sample: 3 at-risk people per company · a human checks every flag</footer>
</body></html>"""


def main():
    team = json.loads((HERE / "team.json").read_text(encoding="utf-8"))
    group = re.sub(r"[^A-Za-z0-9]", "", str(team["group"])) or "XX"
    pdf = HERE / f"Group_{group}_TalentAttritionRiskAgent_Poster_v2.pdf"
    browser = find_browser()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source = Path(tmp) / "poster.html"
        source.write_text(page(team), encoding="utf-8")
        if "--html" in sys.argv:   # the page itself, for poster/export_pptx.py
            Path(sys.argv[sys.argv.index("--html") + 1]).write_text(page(team), encoding="utf-8")
        render(browser, source, Path(tmp) / "profile", pdf, b"%%EOF", "--no-pdf-header-footer", f"--print-to-pdf={pdf}")
        if "--preview" in sys.argv:
            png = Path(sys.argv[sys.argv.index("--preview") + 1]).resolve()
            render(browser, source, Path(tmp) / "profile2", png, b"IEND", "--hide-scrollbars",
                   "--force-device-scale-factor=2", "--window-size=1123,1588", f"--screenshot={png}")
    print("wrote", pdf.name)


if __name__ == "__main__":
    main()
