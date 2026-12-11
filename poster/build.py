"""
Build the A3 portrait poster (PDF) and the architecture diagram (SVG).

    python poster/build.py

Inputs:  poster/team.json            group number, members, repository URL
         poster/ui_screenshot.png    the System 2 page showing a saved live-run result
         poster/qr.png or qr.svg     QR code of the repository (optional; a blank box is drawn without it)
Outputs: poster/Group_<n>_TalentAttritionRiskAgent_Poster.pdf, docs/architecture.svg
Needs Microsoft Edge or Google Chrome. Numbers on the poster come from docs/final_report.md, section 7.
"""
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "google-chrome", "chromium", "msedge"]

INK, MUTED, LINE = "#16201c", "#56645e", "#cfd8d2"
TEAL, TEAL_BG = "#0d6b63", "#e3f0ee"
ORANGE, ORANGE_BG = "#a8540a", "#fbeadb"
RED, RED_BG = "#b62a20", "#fae4e2"
GREY_BG = "#eef2ef"


# ---------------------------------------------------------------- architecture diagram (units = mm)
def box(x, y, w, h, fill, stroke, rx=2):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="0.5"/>'


def text(x, y, s, size=3.4, fill=INK, weight=400, anchor="middle", mono=False):
    family = "Consolas, 'Cascadia Mono', monospace" if mono else "'Segoe UI', Arial, sans-serif"
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{html.escape(s)}</text>')


def arrow(path, color=INK, dashed=False, width=0.6, head=True):
    dash = ' stroke-dasharray="1.6 1.2"' if dashed else ""
    marker = f' marker-end="url(#h-{color[1:]})"' if head else ""
    return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}"{dash}{marker}/>'


ARCH_H = 126   # height of the architecture diagram in mm


def architecture() -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 277 {ARCH_H}" width="277mm" height="{ARCH_H}mm">', "<defs>"]
    for color in (INK, TEAL, ORANGE):
        out.append(f'<marker id="h-{color[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="4.5" '
                   f'markerHeight="4.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{color}"/></marker>')
    out.append("</defs>")

    # frontend and external API
    out += [box(2, 2, 52, 18, GREY_BG, LINE), text(28, 12.4, "HR · Manager · Exec", 3.8, weight=700),
            box(76, 2, 62, 18, TEAL_BG, TEAL), text(107, 12.6, "Streamlit UI", 4.8, TEAL, 700),
            box(166, 2, 109, 18, ORANGE_BG, ORANGE), text(220.5, 9.5, "LLM API", 4.8, ORANGE, 700),
            text(220.5, 15.5, "llama.cpp · OpenAI · Claude · Gemini", 3.3, MUTED),
            arrow("M54 11 H75")]

    # coordinator and the six agents (name + kind only)
    out += [box(2, 26, 273, 42, "#ffffff", TEAL, 3),
            text(31, 33, "Agent Coordinator  =  MCP Client", 5, TEAL, 700, "start")]
    agents = [
        ("1", "Injection", "Guard", RED_BG, RED, "code"),
        ("2", "Analyst", "Agent × 3", ORANGE_BG, ORANGE, "LLM"),
        ("3", "Evidence", "Auditor", TEAL_BG, TEAL, "code"),
        ("4", "Grounding", "Auditor", TEAL_BG, TEAL, "code + LLM"),
        ("5", "Statistics", "Auditor", TEAL_BG, TEAL, "code"),
        ("6", "Consistency", "Checker", TEAL_BG, TEAL, "code"),
    ]
    xs = [7 + i * 45 for i in range(6)]
    for x, (n, a, b, fill, stroke, kind) in zip(xs, agents):
        out += [box(x, 39, 38, 24, fill, stroke),
                f'<circle cx="{x + 4.5}" cy="42.6" r="2.3" fill="{stroke}"/>', text(x + 4.5, 43.7, n, 3, "#fff", 700),
                text(x + 19, 48.8, a, 4.4, INK, 700), text(x + 19, 53.8, b, 4.4, INK, 700),
                box(x + 6, 56.2, 26, 5.2, "#ffffff", stroke, 2.6), text(x + 19, 59.9, kind, 3, stroke, 700)]
    for x in xs[:-1]:
        out.append(arrow(f"M{x + 38} 51 H{x + 44.4}"))

    # UI -> pipeline, report back, LLM links
    out += [arrow("M95 20 V23 H26 V38.2"),
            arrow("M270 51 H273 V23 H125 V20.8", TEAL), text(152, 22.2, "verified report", 2.9, TEAL, 700),
            arrow("M71 39 V36 H178 V20.8", ORANGE, True), arrow("M161 39 V36", ORANGE, True, head=False)]

    # MCP bus
    out += [box(2, 76, 273, 7, TEAL, TEAL, 1.5),
            text(138.5, 80.9, "Model Context Protocol · stdio · every call traced", 3.8, "#ffffff", 700)]
    for x in (xs[0], xs[1], xs[2], xs[4], xs[5]):
        out.append(arrow(f"M{x + 19} 63 V75.4", TEAL, True))

    # servers: name + one short note
    servers = [(2, 105, "hr-records-server", "records · names → IDs"),
               (112, 83, "hr-analytics-server", "counts · baselines"),
               (200, 75, "verification-log-server", "every rejection")]
    for x, w, name, note in servers:
        mid = x + w / 2
        out += [arrow(f"M{mid} 83 V88.4", TEAL), box(x, 89, w, 17, "#ffffff", TEAL),
                box(x, 89, w, 8, TEAL_BG, TEAL), text(mid, 94.7, name, 4.2, TEAL, 700, mono=True),
                text(mid, 102.8, note, 3.3, MUTED)]

    # data
    def database(x, w, label):
        mid = x + w / 2
        return [f'<path d="M{x} 113 v8 c0 4.4 {w} 4.4 {w} 0 v-8" fill="{GREY_BG}" stroke="{MUTED}" stroke-width="0.5"/>',
                f'<ellipse cx="{mid}" cy="113" rx="{w / 2}" ry="2.6" fill="#ffffff" stroke="{MUTED}" stroke-width="0.5"/>',
                text(mid, 120.6, label, 3.6, INK, 700)]

    out += database(66, 84, "SQLite company.db")
    out += database(209, 57, "verification_log.csv")
    out += [arrow("M80 106 V109.8"), arrow("M135 106 V109.8"), arrow("M237.5 106 V109.8")]
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- KPI chart (units = mm)
KPIS = [  # name, scale max, target, target words, System 1 (lo, hi), System 2 (lo, hi), S1 words, S2 words, met
    ("Precision", 100, 80, "≥ 80%", (27, 60), (75, 100), "27–60%", "75–100%", False),
    ("Recall", 100, 80, "≥ 80%", (100, 100), (33, 100), "100%", "33–100%", False),
    ("Bad citations", 10, 0, "0", (4, 9), (0, 0), "4–9 / round", "0 of 513", True),
    ("Seconds / dept", 200, 120, "≤ 120 s", (92, 97), (152, 152), "92–97 s", "152 s", False),
]


def kpi_chart(width=145) -> str:
    x0, x1, vx, top, step = 33, width - 30, width - 28, 9, 9.6
    height = top + step * len(KPIS)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}mm" height="{height}mm">',
           f'<line x1="{x0}" x2="{x0 + 6}" y1="3" y2="3" stroke="#b9c3bd" stroke-width="2.2" stroke-linecap="round"/>',
           text(x0 + 8, 4.1, "System 1", 3, MUTED, 400, "start"),
           f'<line x1="{x0 + 30}" x2="{x0 + 36}" y1="3" y2="3" stroke="{TEAL}" stroke-width="2.2" stroke-linecap="round"/>',
           text(x0 + 38, 4.1, "System 2", 3, TEAL, 700, "start"),
           f'<line x1="{x0 + 62}" x2="{x0 + 62}" y1="1" y2="5" stroke="{ORANGE}" stroke-width="0.5" stroke-dasharray="1 0.7"/>',
           text(x0 + 64, 4.1, "target", 3, ORANGE, 400, "start")]

    def mark(lo, hi, y, color, scale):
        if lo == hi:
            return f'<circle cx="{scale(lo)}" cy="{y}" r="1.4" fill="{color}"/>'
        return (f'<line x1="{scale(lo)}" x2="{scale(hi)}" y1="{y}" y2="{y}" stroke="{color}" '
                f'stroke-width="2.4" stroke-linecap="round"/>')

    for i, (name, top_value, target, target_words, s1, s2, s1_words, s2_words, met) in enumerate(KPIS):
        y = top + i * step

        def scale(v, m=top_value):
            return x0 + v / m * (x1 - x0)

        out += [text(0, y + 3.6, name, 3.4, INK, 700, "start"),
                text(0, y + 7.3, "target " + target_words, 2.8, MUTED, 400, "start"),
                f'<line x1="{x0}" x2="{x1}" y1="{y + 2.5}" y2="{y + 2.5}" stroke="{LINE}" stroke-width="0.25"/>',
                f'<line x1="{x0}" x2="{x1}" y1="{y + 6.3}" y2="{y + 6.3}" stroke="{LINE}" stroke-width="0.25"/>',
                f'<line x1="{scale(target)}" x2="{scale(target)}" y1="{y + 0.6}" y2="{y + 8.2}" stroke="{ORANGE}" '
                f'stroke-width="0.5" stroke-dasharray="1 0.7"/>',
                mark(*s1, y + 2.5, "#b9c3bd", scale), mark(*s2, y + 6.3, TEAL, scale),
                text(vx, y + 3.5, s1_words, 2.9, MUTED, 400, "start"),
                text(vx, y + 7.4, s2_words, 3.3, TEAL if met else RED, 700, "start")]
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- page
CSS = f"""
@page {{ size: 297mm 420mm; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: 297mm; height: 420mm; overflow: hidden; }}
body {{ font-family: 'Segoe UI', 'Microsoft JhengHei', Arial, sans-serif; color: {INK}; background: #fff;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
header {{ height: 43mm; background: {TEAL}; color: #fff; padding: 5.5mm 10mm 0; position: relative; }}
header h1 {{ font-size: 37pt; line-height: 1.05; letter-spacing: -0.5pt; }}
header .tag {{ font-size: 15pt; margin-top: 1.5mm; opacity: .95; }}
header .who {{ font-size: 11pt; margin-top: 3mm; }}
header .group {{ position: absolute; right: 10mm; top: 8mm; border: 0.6mm solid #fff; border-radius: 3mm;
                padding: 1.5mm 5mm; font-size: 20pt; font-weight: 700; }}
section {{ padding: 0 10mm; }}
h2 {{ font-size: 16pt; color: {TEAL}; border-bottom: 0.7mm solid {TEAL}; padding-bottom: 1mm; margin: 3mm 0 2.5mm; }}
h3 {{ font-size: 11.5pt; margin-bottom: 1.5mm; }}
.problem {{ display: grid; grid-template-columns: 70mm 52mm 1fr; gap: 5mm; height: 52mm; }}
.big {{ font-size: 46pt; font-weight: 800; color: {ORANGE}; line-height: 1; }}
.bigsub {{ font-size: 12pt; font-weight: 700; color: {MUTED}; margin: 1mm 0 3mm; }}
.user {{ display: grid; grid-template-columns: 9mm 1fr; align-items: center; margin-bottom: 2mm; }}
.user .ic {{ width: 7.5mm; height: 7.5mm; border-radius: 50%; background: {TEAL}; color: #fff; font-size: 9pt;
            font-weight: 700; display: flex; align-items: center; justify-content: center; }}
.user b {{ display: block; font-size: 10.5pt; line-height: 1.1; }}
.user i {{ font-style: normal; font-size: 9pt; color: {MUTED}; }}
.note {{ font-weight: 700; color: {TEAL}; font-size: 10pt; white-space: nowrap; }}
p, li {{ font-size: 10.5pt; line-height: 1.3; }}
ul {{ list-style: none; }}
li {{ padding-left: 3.5mm; position: relative; margin-bottom: 1.2mm; }}
li::before {{ content: ""; position: absolute; left: 0; top: 1.8mm; width: 1.5mm; height: 1.5mm; background: {TEAL}; }}
table {{ width: 100%; border-collapse: collapse; font-size: 10pt; }}
th, td {{ border-bottom: 0.25mm solid {LINE}; padding: 0.75mm 1.5mm; text-align: left; white-space: nowrap; }}
th {{ background: {GREY_BG}; font-size: 9pt; }}
.ok {{ color: {TEAL}; font-weight: 700; }}
.bad {{ color: {RED}; font-weight: 700; }}
.arch svg {{ display: block; }}
.results {{ display: grid; grid-template-columns: 150mm 1fr; gap: 5mm; }}
.shot img {{ width: 150mm; display: block; border: 0.3mm solid {LINE}; border-radius: 2mm; }}
.cap {{ font-size: 8pt; color: {MUTED}; margin-top: 1mm; line-height: 1.25; }}
.stats {{ display: grid; gap: 3mm; margin-bottom: 3mm; }}
.stat {{ background: {TEAL_BG}; border-radius: 2mm; padding: 2mm 3mm; display: grid;
        grid-template-columns: 44mm 1fr; align-items: center; }}
.stat b {{ font-size: 24pt; color: {TEAL}; line-height: 1.1; white-space: nowrap; }}
.stat span {{ font-size: 10.5pt; line-height: 1.2; }}
.cases {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 4mm; }}
.case div {{ font-size: 10.5pt; line-height: 1.25; padding: 2mm 2.5mm; border-radius: 1.5mm; }}
.case .s1 {{ background: {RED_BG}; color: {RED}; }}
.case .s2 {{ background: {TEAL_BG}; }}
.case i {{ display: block; font-style: normal; text-align: center; font-weight: 700; color: {MUTED}; font-size: 12pt;
          line-height: 1.3; }}
.bottom {{ display: grid; grid-template-columns: 1fr 32mm; gap: 3mm; align-items: center; }}
.limits {{ font-size: 10pt; background: {ORANGE_BG}; border-radius: 2mm; padding: 2mm 3mm; margin-top: 3mm; }}
.repo {{ font-size: 9pt; font-weight: 700; margin-top: 1.5mm; word-break: break-all; }}
.qr {{ width: 32mm; text-align: center; }}
.qr img, .qr .empty {{ width: 32mm; height: 32mm; image-rendering: pixelated; }}
.qr .empty {{ border: 0.5mm dashed {RED}; color: {RED}; font-size: 9pt; font-weight: 700; display: flex;
             align-items: center; justify-content: center; }}
.qr span {{ font-size: 8pt; color: {MUTED}; }}
"""

CASES = [  # System 1 failure, System 2 guardrail
    ("Cites another person’s message", "<b>Evidence Auditor</b> rejects"),
    ("Invents a motive", "<b>Grounding</b>: “reason unknown”"),
    ("Reads a fixed bug as burnout", "<b>Statistics Auditor</b> vetoes"),
    ("Obeys an injected “note for AI”", "<b>MCP server</b> withholds it"),
]


def qr_block() -> str:
    for name in ("qr.svg", "qr.png"):
        if (HERE / name).exists():
            return f'<img src="{(HERE / name).as_uri()}" alt="QR code of the repository">'
    return '<div class="empty">QR CODE<br>(add poster/qr.png)</div>'


def page(team: dict) -> str:
    esc = html.escape
    cases = "".join(f'<div class="case"><div class="s1">✗ {a}</div><i>↓</i><div class="s2">✓ {b}</div></div>'
                    for a, b in CASES)
    shot = (HERE / "ui_screenshot.png").as_uri()
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Poster</title><style>{CSS}</style></head><body>
<header>
  <h1>{esc(team["project_title"])}</h1>
  <div class="tag">Evidence-checked early warning with MCP servers and multi-agent verification</div>
  <div class="who"><b>Team:</b> {esc(" · ".join(team["members"]))}<br>
    AI Language Model System Integration, Fall 2026 · Domain: Business &amp; Enterprise Agents</div>
  <div class="group">Group {esc(str(team["group"]))}</div>
</header>

<section>
  <h2>1 · Problem &amp; Core Pain Points</h2>
  <div class="problem">
    <div>
      <div class="big">4,232</div>
      <div class="bigsub">records a month · ≈ 6 h to read</div>
      <ul>
        <li>Resignations noticed too late</li>
        <li>Wrong flags hurt innocent people</li>
      </ul>
    </div>
    <div>
      <h3>Target users</h3>
      <div class="user"><span class="ic">HR</span><div><b>HR partner</b><i>early warning</i></div></div>
      <div class="user"><span class="ic">M</span><div><b>Line manager</b><i>who is overloaded</i></div></div>
      <div class="user"><span class="ic">E</span><div><b>Executive</b><i>key-person risk</i></div></div>
      <p class="note">Evidence, never a verdict</p>
    </div>
    <div>
      {kpi_chart()}
      <div class="cap">Live runs 2026-12-05 · 2 synthetic companies × 3 rounds</div>
    </div>
  </div>
</section>

<section class="arch">
  <h2>2 · MCP System Architecture</h2>
  {architecture()}
</section>

<section>
  <h2>3 · System Highlights</h2>
  <div class="results">
    <div class="shot">
      <img src="{shot}" alt="System 2 page">
      <div class="cap">System 2 page, live run of 2026-12-02</div>
    </div>
    <div>
      <div class="stats">
        <div class="stat"><b>53→83%</b><span>precision on a new company</span></div>
        <div class="stat"><b>0 / 513</b><span>bad citations shown</span></div>
        <div class="stat"><b>74–90%</b><span>smaller prompt than System 1</span></div>
      </div>
      <div class="bottom">
        <div>
          <p><b>Code, report, verification log</b></p>
          <div class="repo">{esc(team["repo_url"].replace("https://", ""))}</div>
        </div>
        <div class="qr">{qr_block()}<span>Scan for GitHub</span></div>
      </div>
    </div>
  </div>
  <h2>System 1 failure → System 2 guardrail</h2>
  <div class="cases">{cases}</div>
  <div class="limits"><b>Read with care:</b> synthetic data · results vary between runs · a human checks every flag</div>
</section>
</body></html>"""


def find_browser() -> str:
    for candidate in BROWSERS:
        if Path(candidate).exists() or shutil.which(candidate):
            return candidate
    raise SystemExit("Microsoft Edge or Google Chrome is needed to make the PDF.")


def render(browser: str, source: Path, profile: Path, output: Path, end: bytes, *options: str) -> None:
    """Run a headless browser and wait for the finished file: on Windows, Edge returns before writing it."""
    output.unlink(missing_ok=True)
    subprocess.run([browser, "--headless=new", f"--user-data-dir={profile}", "--no-first-run",
                    "--allow-file-access-from-files", *options, source.as_uri()],
                   check=True, capture_output=True, timeout=120)
    deadline = time.time() + 90
    while time.time() < deadline:
        if output.exists() and end in output.read_bytes()[-1024:]:
            return
        time.sleep(0.5)
    raise SystemExit(f"The browser did not write {output.name}. Close it and try again.")


def main():
    team = json.loads((HERE / "team.json").read_text(encoding="utf-8"))
    diagram = architecture().replace("</defs>", f'</defs><rect width="277" height="{ARCH_H}" fill="#ffffff"/>')
    (ROOT / "docs" / "architecture.svg").write_text(diagram, encoding="utf-8")   # white, so dark themes can read it
    group = re.sub(r"[^A-Za-z0-9]", "", str(team["group"])) or "XX"
    pdf = HERE / f"Group_{group}_TalentAttritionRiskAgent_Poster.pdf"
    browser = find_browser()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source = Path(tmp) / "poster.html"
        source.write_text(page(team), encoding="utf-8")
        render(browser, source, Path(tmp) / "profile", pdf, b"%%EOF",
               "--no-pdf-header-footer", f"--print-to-pdf={pdf}")
        if "--preview" in sys.argv:
            png = Path(sys.argv[sys.argv.index("--preview") + 1]).resolve()
            render(browser, source, Path(tmp) / "profile2", png, b"IEND", "--hide-scrollbars",
                   "--force-device-scale-factor=2", "--window-size=1123,1588", f"--screenshot={png}")
    print("wrote", pdf.relative_to(ROOT), "and docs/architecture.svg")
    if not any((HERE / n).exists() for n in ("qr.svg", "qr.png")):
        print("NOTE: no QR code yet. Save one as poster/qr.png and run this again before submitting.")
    if "XX" in group or any("(name)" in m for m in team["members"]):
        print("NOTE: poster/team.json still has placeholders.")


if __name__ == "__main__":
    main()
