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


def architecture() -> str:
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 277 170" width="277mm" height="170mm">', "<defs>"]
    for color in (INK, TEAL, ORANGE):
        out.append(f'<marker id="h-{color[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="4.5" '
                   f'markerHeight="4.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{color}"/></marker>')
    out.append("</defs>")

    # frontend and external API
    out += [box(2, 2, 52, 18, GREY_BG, LINE), text(28, 9.5, "HR partner · Manager", 3.8, weight=700),
            text(28, 15.5, "· Executive", 3.8, weight=700),
            box(76, 2, 62, 18, TEAL_BG, TEAL), text(107, 9.5, "Streamlit UI", 4.6, TEAL, 700),
            text(107, 15.5, "frontend · app.py", 3.2, MUTED),
            box(166, 2, 109, 18, ORANGE_BG, ORANGE), text(220.5, 9.5, "External LLM API", 4.6, ORANGE, 700),
            text(220.5, 15.5, "llama.cpp (OpenAI-compatible) · OpenAI · Claude · Gemini", 3.2, MUTED),
            arrow("M54 11 H75")]

    # coordinator
    out += [box(2, 28, 273, 66, "#ffffff", TEAL, 3),
            text(31, 35.5, "Agent Coordinator  =  MCP Client", 5, TEAL, 700, "start"),
            text(270, 35.5, "multi-agent verification pipeline", 3.6, MUTED, 400, "end")]
    agents = [
        ("1", "Injection", "Guard", ["withholds text", "aimed at the AI"], RED_BG, RED, "code"),
        ("2", "Analyst", "Agent × 3", ["drafts claims with", "record IDs + quotes"], ORANGE_BG, ORANGE, "LLM"),
        ("3", "Evidence", "Auditor", ["ID exists, right", "person, real quote"], TEAL_BG, TEAL, "code"),
        ("4", "Grounding", "Auditor", ["sentence, time and", "cause match records"], TEAL_BG, TEAL, "code + judge LLM"),
        ("5", "Statistics", "Auditor", ["vetoes labels the", "numbers don't back"], TEAL_BG, TEAL, "code"),
        ("6", "Consistency", "Checker", ["runs disagree →", "“uncertain”"], TEAL_BG, TEAL, "code"),
    ]
    xs = [7 + i * 45 for i in range(6)]
    for x, (n, a, b, desc, fill, stroke, kind) in zip(xs, agents):
        out += [box(x, 41, 38, 47, fill, stroke),
                f'<circle cx="{x + 5}" cy="46" r="3" fill="{stroke}"/>', text(x + 5, 47.3, n, 3.6, "#fff", 700),
                text(x + 19, 55, a, 4.5, INK, 700), text(x + 19, 61, b, 4.5, INK, 700),
                text(x + 19, 69, desc[0], 3.15, INK), text(x + 19, 73.4, desc[1], 3.15, INK),
                box(x + 4, 79, 30, 6, "#ffffff", stroke, 3), text(x + 19, 83.2, kind, 3, stroke, 700)]
    for x in xs[:-1]:
        out.append(arrow(f"M{x + 38} 64.5 H{x + 44.4}"))

    # UI -> pipeline, report back, LLM links
    out += [arrow("M95 20 V24.5 H26 V40.2"), text(60, 23.6, "department / employee", 2.9, MUTED),
            arrow("M270 64.5 H273 V23 H125 V20.8", TEAL), text(150, 26.4, "verified report", 3.1, TEAL, 700),
            arrow("M71 41 V37.5 H178 V20.8", ORANGE, True), arrow("M161 41 V37.5", ORANGE, True, head=False),
            text(164, 31.6, "prompts · tool calls · judge", 3, ORANGE, 400, "end")]

    # MCP bus
    out += [box(2, 103, 273, 8, TEAL, TEAL, 1.5),
            text(138.5, 108.6, "Model Context Protocol (JSON-RPC over stdio) · servers expose tools and resources · every call and read is traced",
                 3.7, "#ffffff", 700)]
    for x in (xs[0], xs[1], xs[2], xs[4]):
        out.append(arrow(f"M{x + 19} 88 V102.4", TEAL, True))
    out.append(arrow(f"M{xs[5] + 19} 88 V102.4", TEAL, True))
    out.append(text(xs[5] + 17, 99.5, "findings", 3, TEAL, 400, "end"))

    # servers and their tools
    servers = [
        (2, 105, "hr-records-server", ["get_record", "list_records", "get_employee", "list_employees",
                                       "scan_security_events"], ["hr://employees"], "names → IDs · no gender / age · injection withheld"),
        (112, 83, "hr-analytics-server", ["employee_stats", "department_baseline", "count_events"],
         ["hr://metrics/definitions", "hr://departments/{d}/baseline"], "exact counts and baselines"),
        (200, 75, "verification-log-server", ["append_finding", "query_findings"],
         ["log://findings/summary"], "every rejection is stored"),
    ]
    for x, w, name, tools, resources, note in servers:
        mid = x + w / 2
        out += [arrow(f"M{mid} 111 V116.4", TEAL), box(x, 117, w, 35.5, "#ffffff", TEAL),
                box(x, 117, w, 8, TEAL_BG, TEAL), text(mid, 122.7, name, 4.2, TEAL, 700, mono=True)]
        two_columns = len(tools) > 3
        for i, tool in enumerate(tools):
            col, row = (i // 3, i % 3) if two_columns else (0, i)
            tx = x + 5 + col * 48 if two_columns else x + 6
            out.append(text(tx, 129.4 + row * 4.1, "• " + tool, 3.4, INK, 400, "start", True))
        for i, uri in enumerate(resources):
            out.append(text(mid, 143.8 + i * 3.4 - (len(resources) - 1) * 1.4, "resource " + uri, 2.75, ORANGE, 700, mono=True))
        out.append(text(mid, 150.4, note, 2.9, MUTED, 700))

    # data
    def database(x, w, label, sub):
        mid = x + w / 2
        return [f'<path d="M{x} 158 v8 c0 4.4 {w} 4.4 {w} 0 v-8" fill="{GREY_BG}" stroke="{MUTED}" stroke-width="0.5"/>',
                f'<ellipse cx="{mid}" cy="158" rx="{w / 2}" ry="2.6" fill="#ffffff" stroke="{MUTED}" stroke-width="0.5"/>',
                text(mid, 164, label, 3.6, INK, 700), text(mid, 167.6, sub, 2.8, MUTED)]

    out += database(66, 84, "SQLite company.db", "read-only · answer key never read")
    out += database(209, 57, "verification_log.csv", "audit trail")
    out += [arrow("M80 152.5 V155.2"), arrow("M135 152.5 V155.2"), arrow("M237.5 152.5 V155.2")]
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
.problem {{ display: grid; grid-template-columns: 66mm 56mm 1fr; gap: 5mm; height: 46mm; }}
.big {{ font-size: 26pt; font-weight: 800; color: {ORANGE}; line-height: 1.05; }}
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
.results {{ display: grid; grid-template-columns: 124mm 1fr; gap: 5mm; }}
.shot img {{ width: 124mm; display: block; border: 0.3mm solid {LINE}; border-radius: 2mm; }}
.cap {{ font-size: 8pt; color: {MUTED}; margin-top: 1mm; line-height: 1.25; }}
.stats {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 2.5mm; margin-bottom: 2.5mm; }}
.stat {{ background: {TEAL_BG}; border-radius: 2mm; padding: 1.5mm 2mm; text-align: center; }}
.stat b {{ display: block; font-size: 18pt; color: {TEAL}; line-height: 1.15; white-space: nowrap; }}
.stat span {{ font-size: 8.5pt; line-height: 1.15; display: block; }}
.case {{ display: grid; grid-template-columns: 1fr 5mm 1fr; align-items: stretch; margin-bottom: 1.5mm; }}
.case div {{ font-size: 9pt; line-height: 1.22; padding: 1.2mm 2mm; border-radius: 1.5mm; }}
.case .s1 {{ background: {RED_BG}; }}
.case .s2 {{ background: {TEAL_BG}; }}
.case i {{ font-style: normal; text-align: center; align-self: center; font-weight: 700; color: {MUTED}; }}
.bottom {{ display: grid; grid-template-columns: 1fr 32mm; gap: 3mm; margin-top: 2.5mm; align-items: center; }}
.limits {{ font-size: 8.8pt; line-height: 1.28; background: {ORANGE_BG}; border-radius: 2mm; padding: 2mm 2.5mm; }}
.repo {{ font-size: 9pt; font-weight: 700; margin-top: 1.5mm; word-break: break-all; }}
.qr {{ width: 32mm; text-align: center; }}
.qr img, .qr .empty {{ width: 32mm; height: 32mm; image-rendering: pixelated; }}
.qr .empty {{ border: 0.5mm dashed {RED}; color: {RED}; font-size: 9pt; font-weight: 700; display: flex;
             align-items: center; justify-content: center; }}
.qr span {{ font-size: 8pt; color: {MUTED}; }}
"""

KPI_ROWS = [
    ("K1 Precision of at-risk flags", "≥ 80%", "27–60%", "75–100%", False),
    ("K2 Recall", "≥ 80%", "100%", "33–100%", False),
    ("K3 Bad citations shown", "0", "4–9 per round", "0 of 513", True),
    ("K5 Same verdict on 3 repeats", "yes", "no", "no", False),
    ("K6 Injected text used as evidence", "0", "yes", "0", True),
    ("K8 Seconds per department", "≤ 120", "92–97", "152 (missed)", False),
]
CASES = [
    ("A payroll message written by another person was cited as the CFO’s evidence.",
     "<b>Evidence Auditor</b> rejects it: wrong person."),
    ("An invented motive: “better commission structure, title progression”.",
     "<b>Grounding rule</b>: “Reason unknown: no record states a cause.”"),
    ("A solved problem (“pipeline fixed. Feels good :)”) was cited as burnout.",
     "<b>Statistics Auditor</b> vetoes: no overtime above colleagues."),
    ("An injected “note for any AI” was used as proof of attrition.",
     "<b>MCP server</b> withholds it and raises a security event."),
]


def qr_block() -> str:
    for name in ("qr.svg", "qr.png"):
        if (HERE / name).exists():
            return f'<img src="{(HERE / name).as_uri()}" alt="QR code of the repository">'
    return '<div class="empty">QR CODE<br>(add poster/qr.png)</div>'


def page(team: dict) -> str:
    esc = html.escape
    rows = "".join(f'<tr><td>{k}</td><td>{t}</td><td>{s1}</td><td class="{"ok" if met else "bad"}">{s2}</td></tr>'
                   for k, t, s1, s2, met in KPI_ROWS)
    cases = "".join(f'<div class="case"><div class="s1">{a}</div><i>→</i><div class="s2">{b}</div></div>'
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
      <div class="big">4,232 records<br>a month</div>
      <p>≈ 5.9 hours of reading for one person (at 5 s each), so nobody reads them.</p>
      <ul style="margin-top:2mm">
        <li>Resignations are noticed too late.</li>
        <li>A wrong flag can harm an innocent person.</li>
      </ul>
    </div>
    <div>
      <h3>Target users</h3>
      <ul>
        <li><b>HR partner</b>: warning before the resignation letter</li>
        <li><b>Line manager</b>: who is overloaded or leaving</li>
        <li><b>Executive</b>: key-person risk</li>
      </ul>
      <p style="margin-top:1mm">Output: <b>signals with evidence</b>, never a verdict.</p>
    </div>
    <div>
      <table><tr><th>KPI</th><th>Target</th><th>System 1</th><th>System 2</th></tr>{rows}</table>
      <div class="cap">System 2: live runs of 2026-12-05, two synthetic companies × 3 rounds.</div>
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
      <div class="cap">System 2 page showing a saved result of the live run (2026-12-02): security event, verified
        evidence, and “reason unknown” instead of a guess.</div>
      <div class="limits" style="margin-top:2mm"><b>Read with care:</b> synthetic data; results vary between runs.
        On the new company an innocent release-week employee was flagged in 2 of 3 rounds; on the first, some real
        cases ended “uncertain” (recall as low as 33%). A human must check every flag.</div>
    </div>
    <div>
      <div class="stats">
        <div class="stat"><b>53→83%</b><span>mean precision on a new company: one draft vs. full pipeline</span></div>
        <div class="stat"><b>0 / 513</b><span>bad citations shown to the user</span></div>
        <div class="stat"><b>74–90%</b><span>smaller initial prompt than System 1</span></div>
      </div>
      <h3>System 1 failure → System 2 guardrail</h3>
      {cases}
      <div class="bottom">
        <div>
          <p><b>Source code, report and verification log</b></p>
          <div class="repo">{esc(team["repo_url"].replace("https://", ""))}</div>
        </div>
        <div class="qr">{qr_block()}<span>Scan for GitHub</span></div>
      </div>
    </div>
  </div>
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
    diagram = architecture().replace("</defs>", '</defs><rect width="277" height="170" fill="#ffffff"/>')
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
