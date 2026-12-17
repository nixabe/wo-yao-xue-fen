"""
Look and feel for the Streamlit app: design tokens (light / dark), surface tiers, type scale and small HTML
components. app.py only calls these helpers, so the page code stays about content.

Four surface tiers keep the key points apart from the content:
  glass  floating chrome only: top bar, sidebar, menus, brand + KPI strip (translucent, blurred)
  card   content you read: result cards, tables, forms, charts (opaque, hairline border, soft shadow)
  sunk   tools and supporting detail: controls, expanders, evidence rows (one step darker, flat)
  key    the numbers and verdicts the page is about (tinted, coloured top tab and value)

Colours that Streamlit draws itself (inputs, dataframes, charts) come from .streamlit/config.toml.
Everything else reads the CSS variables defined here, so a token changes in one place.
"""
import html
import re

import streamlit as st

# ---------------------------------------------------------------- design tokens
TOKENS = {
    # Palette taken from the project slides: warm off-white page, ink green-black text, teal for structure and passes,
    # burnt orange for highlights and warnings, red for failures, peach and teal tints for call-out boxes.
    "light": {
        "bg": "#f3f5f2",
        "blob-1": "transparent", "blob-2": "transparent", "blob-3": "transparent",
        "text": "#16201c", "muted": "#55605b", "faint": "#8d9692",
        # glass (chrome only)
        "glass": "rgba(255,255,255,.72)", "glass-strong": "rgba(255,255,255,.88)",
        "glass-border": "rgba(255,255,255,.9)", "hi": "rgba(255,255,255,.95)", "sheen": "rgba(255,255,255,.4)",
        "shadow": "0 8px 28px rgba(22,32,28,.10), 0 1px 2px rgba(22,32,28,.06)",
        # content tiers
        "surface": "#ffffff", "sunk": "#e9eee9", "line": "#dee4df", "line-strong": "#c5cec8",
        "shadow-card": "0 1px 2px rgba(22,32,28,.05), 0 4px 12px rgba(22,32,28,.04)",
        "field": "#ffffff", "field-border": "#c5cec8", "hover": "rgba(13,107,99,.06)",
        "accent": "#0d6b63", "accent-soft": "rgba(13,107,99,.10)", "accent-ring": "rgba(13,107,99,.32)",
        "accent-tint": "#d5eae6",
        "hl": "#b9600c", "hl-soft": "#f5e5d0", "hl-ring": "#e5c39f",
        "high": "#b62a20", "medium": "#b9600c", "low": "#0d6b63",
        "info": "#0d6b63", "violet": "#6f5a86", "cyan": "#2d6f8a", "neutral": "#6b7771",
        "btn-a": "#0d6b63", "btn-b": "#0a5750", "btn-shadow": "rgba(13,107,99,.30)",
        "scheme": "light",
    },
    "dark": {
        "bg": "#0c1311",
        "blob-1": "transparent", "blob-2": "transparent", "blob-3": "transparent",
        "text": "#e8efeb", "muted": "#a3b1ab", "faint": "#6f7d77",
        "glass": "rgba(255,255,255,.05)", "glass-strong": "rgba(14,22,19,.82)",
        "glass-border": "rgba(255,255,255,.10)", "hi": "rgba(255,255,255,.10)", "sheen": "rgba(255,255,255,.04)",
        "shadow": "0 12px 36px rgba(0,0,0,.50), 0 1px 2px rgba(0,0,0,.4)",
        "surface": "#141d1a", "sunk": "#0f1714", "line": "#25322d", "line-strong": "#3a4a43",
        "shadow-card": "0 1px 2px rgba(0,0,0,.4), 0 6px 16px rgba(0,0,0,.25)",
        "field": "#0f1714", "field-border": "#3a4a43", "hover": "rgba(63,181,168,.08)",
        "accent": "#3fb5a8", "accent-soft": "rgba(63,181,168,.14)", "accent-ring": "rgba(63,181,168,.40)",
        "accent-tint": "#14423d",
        "hl": "#e08a3c", "hl-soft": "#3a2a17", "hl-ring": "#6b4a24",
        "high": "#ef7a6f", "medium": "#e08a3c", "low": "#3fb5a8",
        "info": "#3fb5a8", "violet": "#b3a1cc", "cyan": "#6fb4cc", "neutral": "#92a19a",
        "btn-a": "#1a8f83", "btn-b": "#0d6b63", "btn-shadow": "rgba(63,181,168,.28)",
        "scheme": "dark",
    },
}

# Colours for things drawn outside CSS: the pipeline graph and the styled scorecard table.
GRAPH = {
    "light": {"edge": "#55605b", "text": "#16201c", "line": "#9aa6a0",
              "fills": {"#e8f0fe": "#ffffff", "#fde7e9": "#f6dcd8", "#fff4d6": "#f5e5d0",
                        "#e2f5e9": "#d5eae6", "#eeeeee": "#e4e8e5"}},
    "dark": {"edge": "#8d9a94", "text": "#e8efeb", "line": "#3d4d46",
             "fills": {"#e8f0fe": "#1b2823", "#fde7e9": "#47201c", "#fff4d6": "#4a3318",
                       "#e2f5e9": "#17433d", "#eeeeee": "#202c27"}},
}
RESULT_CELL = {
    "light": {"FAIL": "background-color: rgba(182,42,32,.12); color: #b62a20; font-weight: 600",
              "PASS": "background-color: rgba(13,107,99,.12); color: #0d6b63; font-weight: 600"},
    "dark": {"FAIL": "background-color: rgba(239,122,111,.18); color: #f4a39b; font-weight: 600",
             "PASS": "background-color: rgba(63,181,168,.16); color: #7fd3c9; font-weight: 600"},
}
CHART_COLORS = ["#0d6b63", "#b9600c", "#b62a20", "#8d9692", "#4aa89c", "#d9a066"]


def mode() -> str:
    """'light' or 'dark', whichever theme the browser is showing (falls back to light)."""
    try:
        return st.context.theme.type or "light"
    except Exception:  # older Streamlit, or no browser attached
        return "light"


def _vars(tokens: dict) -> str:
    return ";".join(f"--{k}:{v}" for k, v in tokens.items() if k != "scheme") + f";color-scheme:{tokens['scheme']}"


# ---------------------------------------------------------------- CSS
# Google Fonts: Inter (text), Plus Jakarta Sans (display), JetBrains Mono (code). Offline, the fallbacks in the
# --font-* tokens take over (Segoe UI / system-ui for Latin, Noto Sans TC or Microsoft JhengHei for Chinese).
FONT_URL = ("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800"
            "&family=JetBrains+Mono:wght@400;500&display=swap")

STATIC_CSS = """
:root{
  /* type: families (Latin face first, then CJK fallbacks); the faces are loaded by FONT_URL */
  --font-text:'Inter','Noto Sans TC','PingFang TC','Microsoft JhengHei','Segoe UI Variable Text',system-ui,-apple-system,sans-serif;
  --font-display:'Plus Jakarta Sans','Inter','Noto Sans TC','PingFang TC','Microsoft JhengHei',system-ui,sans-serif;
  --font-mono:'JetBrains Mono','Cascadia Code',ui-monospace,Consolas,'Noto Sans TC',monospace;
  --font:var(--font-text);--mono:var(--font-mono);
  --r-sm:10px;--r-md:14px;--r-lg:18px;--r-xl:28px;--r-pill:999px;
  --s-1:.25rem;--s-2:.5rem;--s-3:.75rem;--s-4:1rem;--s-5:1.5rem;--s-6:2.25rem;--s-7:3rem;
  /* type scale: 12 / 13 / 14 / 15 / 16 / 18 / 24 / 28 px, fluid 32-44 px for page titles */
  --t-xs:.75rem;--t-cap:.8125rem;--t-sm:.875rem;--t-ui:.9375rem;--t-base:1rem;--t-lg:1.125rem;--t-xl:1.5rem;--t-stat:2.75rem;
  --t-lead:clamp(1.05rem,.98rem + .3vw,1.2rem);--t-2xl:clamp(2rem,1.5rem + 1.8vw,2.75rem);
  --lh-tight:1.1;--lh-snug:1.3;--lh-ui:1.5;--lh-body:1.65;
  --tr-display:-.035em;--tr-title:-.02em;--tr-ui:-.006em;--tr-label:.06em;
  --blur:24px;
}

/* ---------- canvas: a flat warm page, like the slides ---------- */
.stApp{background:var(--bg);color:var(--text);isolation:isolate;font-family:var(--font-text);font-size:var(--t-base);
  line-height:var(--lh-body);font-weight:400;letter-spacing:var(--tr-ui);font-kerning:normal;font-optical-sizing:auto;
  font-synthesis-weight:none;text-rendering:optimizeLegibility;-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
.stApp::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;
  background:
    radial-gradient(42vw 32vw at 4% -6%,var(--blob-1),transparent 65%),
    radial-gradient(38vw 30vw at 98% 2%,var(--blob-2),transparent 65%),
    radial-gradient(46vw 30vw at 70% 112%,var(--blob-3),transparent 65%)}
[data-testid="stAppViewContainer"],[data-testid="stMain"],[data-testid="stSidebarContent"]{background:transparent!important}
.stApp :where(p,span,div,label,li,td,th,a,button,input,textarea,h1,h2,h3,h4,h5,h6):not([data-testid="stIconMaterial"]):not(code):not(code *){font-family:var(--ff,var(--font-text))}
/* display face: headings, big numbers, names */
.stApp :where(h1,h2,h3,h4,h5,h6),.ph h1,.sec h2,.sec .tag,.brand b,.kpi .val,.profile .nm b,.stat-grid b,.stat b,
.step b,.step .mid,.agent h4,.h3,.who .nm b,.avatar,.card-title,.eyebrow{--ff:var(--font-display)}
.stApp :where(h1,h2,h3,h4,h5,h6){line-height:var(--lh-tight);text-wrap:balance}
.stApp [data-testid="stMarkdownContainer"] :where(p,li):not([class]){text-wrap:pretty}
.stApp [data-testid="stMarkdownContainer"] strong{font-weight:650}
.stApp [data-testid="stCaptionContainer"],.stApp [data-testid="stCaptionContainer"] *{font-size:var(--t-cap);line-height:var(--lh-ui)}
.stApp :where(td,th,.chip,.kpi .val,.stat-grid b,.stat b){font-variant-numeric:tabular-nums}
[data-testid="stMainBlockContainer"]{max-width:1180px;padding:5.2rem 2rem 4rem;container-type:inline-size;container-name:main}
.stApp h1,.stApp h2,.stApp h3{letter-spacing:var(--tr-title);font-weight:700;color:var(--text)}
.stApp [data-testid="stCaptionContainer"],.stApp small{color:var(--muted)}
.stApp a{color:var(--accent)}
::selection{background:var(--accent-soft)}
*{scrollbar-width:thin;scrollbar-color:var(--faint) transparent}
hr{border-color:var(--line)!important}

/* ---------- surface tiers ---------- */
/* glass: floating chrome only */
.glass{position:relative;background:var(--glass);border:1px solid var(--glass-border);border-radius:var(--r-lg);
  -webkit-backdrop-filter:blur(var(--blur)) saturate(1.7);backdrop-filter:blur(var(--blur)) saturate(1.7);
  box-shadow:var(--shadow),inset 0 1px 0 var(--hi)}
.glass::before{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;background:linear-gradient(135deg,var(--sheen),transparent 38%)}
@supports not ((backdrop-filter:blur(1px)) or (-webkit-backdrop-filter:blur(1px))){.glass{background:var(--glass-strong)}}
/* card: content you read */
.card,[class*="st-key-card"],.tbl-wrap,[data-testid="stForm"],[data-testid="stGraphVizChart"]{
  position:relative;background:var(--surface);border:1px solid var(--line)!important;border-radius:var(--r-lg)!important;box-shadow:var(--shadow-card)}
[data-testid="stDataFrame"]{background:var(--bg);border:1px solid var(--line);border-radius:var(--r-md);overflow:hidden;padding:2px}
/* sunk: tools and supporting detail, one step below the page content */
.sunk,[class*="st-key-tool"],[data-testid="stExpander"] details{background:var(--sunk);border:1px solid var(--line)!important;
  border-radius:var(--r-md)!important;box-shadow:none}
[class*="st-key-card"],[class*="st-key-tool"]{padding:var(--s-5)!important;gap:var(--s-3)}
/* the follow-up record on an HR person card: a compact sunk panel, not a full-width card inside the card */
[class*="st-key-tool-follow"]{max-width:760px}
/* suggested next steps on an HR person card: title, owner, steps, then what to avoid, on one rhythm */
.stApp p.nsteps-head{margin:0;color:var(--text);font-size:var(--t-base);font-weight:650;line-height:1.5}
.stApp p.nsteps-who{margin:var(--s-1) 0 var(--s-4);color:var(--muted);font-size:var(--t-sm);line-height:1.5}
.stApp .nsteps{padding-bottom:var(--s-4)}  /* Streamlit pulls the last markdown block up by 1rem */
.stApp .nsteps .plist{gap:var(--s-3)}
.stApp .nsteps .plist li{margin:0;padding:0;align-items:start}
.stApp .nsteps .plist li > span:last-child{padding-top:1px}
.stApp p.nsteps-avoid{margin:var(--s-4) 0 0;padding-top:var(--s-3);border-top:1px dashed var(--line);color:var(--muted);
  font-size:var(--t-sm);line-height:1.6}
.nsteps-avoid b{color:var(--text);font-weight:650}
/* HR person card: how it was checked, and the kind of record behind each fact */
.stApp p.checked{display:flex;align-items:center;gap:var(--s-2);margin:var(--s-2) 0 0;color:var(--muted);font-size:var(--t-sm)}
.stApp p.checked svg{width:16px;height:16px;flex:none;color:var(--ok, #2f9e6e)}
.stApp ul.facts li{margin-bottom:var(--s-2)}
.stApp ul.facts .src{display:inline-flex;gap:4px;vertical-align:middle;margin-left:4px}
.stApp ul.facts .src .chip{font-size:var(--t-xs);padding:0 6px}
/* a heading that opens a panel: the panel's padding is the space above it */
[class*="st-key-tool"] > [data-testid="stElementContainer"]:first-child .h3{margin-top:0}
/* a form without a border inside a panel: the panel gives the padding, the form adds no card of its own */
[class*="st-key-tool"] [data-testid="stForm"]{background:none;border:none!important;box-shadow:none;padding:0}
[data-testid="stGraphVizChart"]{padding:var(--s-4);display:flex;justify-content:center;overflow:auto}
[data-testid="stGraphVizChart"] svg{max-width:100%;height:auto}

/* ---------- header, top navigation, sidebar (glass) ---------- */
[data-testid="stHeader"]{background:var(--glass-strong)!important;-webkit-backdrop-filter:blur(var(--blur)) saturate(1.8);
  backdrop-filter:blur(var(--blur)) saturate(1.8);border-bottom:1px solid var(--line)}
[data-testid="stAppDeployButton"]{display:none}
[data-testid="stTopNavLink"],[data-testid="stTopNavLink"] *{white-space:nowrap!important;line-height:var(--lh-ui)!important}
[data-testid="stTopNavLink"]{border-radius:var(--r-pill)!important;padding:.42rem .95rem!important;color:var(--muted)!important;
  font-size:var(--t-sm);font-weight:600;transition:background .18s,color .18s}
[data-testid="stTopNavLink"] *{color:inherit!important}
[data-testid="stTopNavLink"]:hover{background:var(--hover)!important;color:var(--text)!important}
[data-testid="stTopNavLink"][aria-current="page"]{background:var(--accent-soft)!important;color:var(--accent)!important}
[data-testid="stSidebar"]{background:var(--glass-strong)!important;-webkit-backdrop-filter:blur(30px) saturate(1.8);
  backdrop-filter:blur(30px) saturate(1.8);border-right:1px solid var(--line)!important}
[data-testid="stSidebarUserContent"]{padding-top:var(--s-3)}
.sb-title{margin:var(--s-5) 0 var(--s-3);font-size:var(--t-xs);font-weight:700;letter-spacing:var(--tr-label);text-transform:uppercase;color:var(--muted)}
.sb-title:first-child{margin-top:0}
.sb-note{font-size:var(--t-xs);color:var(--faint);line-height:var(--lh-ui);margin-top:var(--s-3)}
.stat-grid{display:grid;grid-template-columns:1fr 1fr;gap:var(--s-2)}
.stat-grid div{padding:var(--s-3);border-radius:var(--r-md);background:var(--field);border:1px solid var(--line)}
.stat-grid b{display:block;font-size:var(--t-lg);font-weight:700;letter-spacing:var(--tr-title)}
.stat-grid span{font-size:var(--t-xs);line-height:var(--lh-ui);color:var(--muted)}

/* ---------- brand bar and live KPI strip (glass, always on screen) ---------- */
.shell-top{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--s-4);align-items:stretch;margin-bottom:var(--s-7)}
.brand{display:flex;align-items:center;gap:var(--s-3);padding:var(--s-3) var(--s-5) var(--s-3) var(--s-3)}
.brand .logo{width:42px;height:42px;border-radius:13px;display:grid;place-items:center;color:#fff;
  background:linear-gradient(140deg,var(--btn-a),var(--btn-b));box-shadow:0 4px 12px var(--btn-shadow)}
.brand b{display:block;font-size:var(--t-base);font-weight:700;letter-spacing:var(--tr-ui);line-height:1.2;white-space:nowrap}
.brand span{font-size:var(--t-xs);color:var(--muted)}
.trust{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));padding:var(--s-1)}
.trust .kpi{display:flex;gap:var(--s-3);align-items:center;padding:var(--s-2) var(--s-4);border-left:1px solid var(--line)}
.trust .kpi:first-child{border-left:0}
.kpi .dot{width:9px;height:9px;border-radius:50%;flex:none;background:var(--faint);box-shadow:0 0 0 4px color-mix(in srgb,var(--faint) 18%,transparent)}
.kpi.ok .dot{background:var(--low);box-shadow:0 0 0 4px color-mix(in srgb,var(--low) 22%,transparent)}
.kpi.bad .dot{background:var(--high);box-shadow:0 0 0 4px color-mix(in srgb,var(--high) 22%,transparent)}
.kpi .lbl{font-size:var(--t-xs);font-weight:600;color:var(--muted);white-space:nowrap}
.kpi .val{font-size:var(--t-lg);font-weight:700;letter-spacing:var(--tr-title);line-height:1.25}
.kpi .tgt{font-size:var(--t-xs);color:var(--faint);white-space:nowrap}
@container main (max-width:900px){.shell-top{grid-template-columns:1fr}.trust{grid-template-columns:repeat(2,minmax(0,1fr))}
  .trust .kpi:nth-child(3){border-left:0}}

/* ---------- page header: the takeaway is set apart by a rule, the sections below by a hairline ---------- */
.ph{margin:0 0 var(--s-6)}
.ph .eyebrow{--ff:var(--font-mono);display:inline-flex;align-items:center;font-size:var(--t-xs);font-weight:700;letter-spacing:.14em;
  text-transform:uppercase;color:var(--hl)}
.ph h1{margin:var(--s-2) 0 var(--s-4);font-size:var(--t-2xl);line-height:var(--lh-tight);font-weight:800;text-wrap:balance;
  letter-spacing:var(--tr-display);color:var(--text)}
.stApp .ph p.lead{margin:0;max-width:none;padding-left:var(--s-4);border-left:3px solid var(--hl);font-size:var(--t-lead);
  line-height:var(--lh-body);font-weight:400;color:var(--text);text-wrap:pretty}
.sec{display:flex;align-items:center;gap:var(--s-3);margin:var(--s-7) 0 var(--s-3)}
.sec::after{content:"";flex:1;height:1px;background:var(--line)}
.sec .tag{width:28px;height:28px;border-radius:9px;display:grid;place-items:center;font-size:var(--t-sm);font-weight:700;
  color:var(--accent);background:var(--accent-soft)}
.sec h2{margin:0;font-size:var(--t-xl);line-height:var(--lh-snug);font-weight:700;letter-spacing:var(--tr-title);color:var(--text)}
.stApp p.sec-lead{margin:0 0 var(--s-4);color:var(--muted);max-width:68ch;font-size:var(--t-ui);line-height:var(--lh-body);text-wrap:pretty}
.h3{display:flex;align-items:center;gap:var(--s-3);margin:var(--s-7) 0 var(--s-3);font-size:var(--t-xl);line-height:var(--lh-snug);
  font-weight:700;letter-spacing:var(--tr-title);color:var(--text)}
.h3::after{content:"";flex:1;height:1px;background:var(--line)}

/* ---------- key tier: the numbers the page is about ---------- */
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:var(--s-3);margin:var(--s-4) 0}
@container main (min-width:721px){.stats:has(.stat.key){grid-template-columns:1fr 1fr 1.7fr}}
@container main (max-width:720px){.stats:has(.stat.key){grid-template-columns:1fr 1fr}.stat.key{grid-column:1/-1}}
.stat{--c:var(--faint);display:flex;flex-direction:column;gap:var(--s-1);padding:1.3rem var(--s-5);border-radius:var(--r-lg);
  background:var(--surface);border:1px solid var(--line);box-shadow:var(--shadow-card)}
.stat .sl{display:flex;align-items:center;gap:var(--s-2);font-size:var(--t-xs);font-weight:700;letter-spacing:var(--tr-label);
  text-transform:uppercase;color:var(--muted)}
.stat .sl::before{content:"";flex:none;width:8px;height:8px;border-radius:50%;background:var(--c)}
.stat b{display:block;margin:auto 0 0;align-self:flex-end;text-align:right;font-size:var(--t-stat);line-height:1;font-weight:700;letter-spacing:var(--tr-display);color:var(--text)}
.stat b small{margin-left:.25em;font-size:.45em;font-weight:600;letter-spacing:0;color:var(--muted)}
.stat .ss{display:block;margin-top:var(--s-3);padding-top:var(--s-3);border-top:1px solid var(--line);font-size:var(--t-cap);line-height:var(--lh-ui);color:var(--muted)}
.stat.high{--c:var(--high)}.stat.high b{color:var(--high)}
.stat.medium{--c:var(--medium)}.stat.medium b{color:var(--medium)}
.stat.low{--c:var(--low)}.stat.low b{color:var(--low)}
.stat.key{--c:var(--hl);border-color:var(--hl-ring);background:var(--hl-soft)}
.stat.key .sl{color:var(--hl)}
.stat.key b{font-size:calc(var(--t-stat)*1.45);color:var(--hl)}
.stat.key .ss{border-top-color:var(--hl-ring)}

/* ---------- content blocks ---------- */
.card-title{display:flex;align-items:center;gap:var(--s-3);margin:0 0 var(--s-4);font-size:var(--t-xl);line-height:var(--lh-snug);
  font-weight:700;letter-spacing:var(--tr-title);color:var(--text)}
.card-title i{width:6px;height:1.1em;border-radius:3px;background:var(--accent)}
.plist{list-style:none;margin:0;padding:0;display:grid;gap:var(--s-4)}
.plist li{display:grid;grid-template-columns:auto 1fr;gap:var(--s-3);font-size:var(--t-ui);line-height:var(--lh-body);color:var(--muted);text-wrap:pretty}
.plist li b{color:var(--text);font-weight:650}
.plist .n{width:24px;height:24px;border-radius:8px;display:grid;place-items:center;font-size:var(--t-xs);font-weight:700;
  color:var(--accent);background:var(--accent-soft)}
.plist .n.dot{width:12px;background:none;border-radius:0;font-size:1.25rem;line-height:var(--lh-body);height:auto;place-items:start center}
.plist.pain .n{color:var(--hl);background:var(--hl-soft)}
.pad{padding:var(--s-5)}
.cols-2{display:grid;grid-template-columns:1fr 1fr;gap:var(--s-4);margin-bottom:var(--s-4)}
@container main (max-width:720px){.cols-2{grid-template-columns:1fr}}

/* chips */
.chip{--c:var(--neutral);display:inline-flex;align-items:center;gap:.4rem;padding:.2rem .65rem;border-radius:var(--r-pill);
  font-size:var(--t-xs);font-weight:600;letter-spacing:0;white-space:nowrap;line-height:1.35;color:var(--c);
  background:color-mix(in srgb,var(--c) 12%,transparent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c) 28%,transparent)}
.chip.high{--c:var(--high)}.chip.medium{--c:var(--medium)}.chip.low{--c:var(--low)}.chip.info{--c:var(--info)}
.chip.violet{--c:var(--violet)}.chip.cyan{--c:var(--cyan)}.chip.neutral{--c:var(--neutral)}
.chip.lvl::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--c)}
.chip.mono{font-family:var(--font-mono)!important;font-weight:500}
.chips{display:flex;flex-wrap:wrap;gap:var(--s-2);align-items:center}

/* tables */
.tbl-wrap{padding:0;overflow-x:auto}
.tbl{width:100%;border-collapse:separate;border-spacing:0;font-size:var(--t-sm)}
.tbl th{padding:var(--s-3) var(--s-4);text-align:left;font-size:var(--t-xs);font-weight:700;letter-spacing:var(--tr-label);text-transform:uppercase;
  color:var(--muted);white-space:nowrap;background:var(--sunk);border-bottom:1px solid var(--line)}
.tbl th:first-child{border-top-left-radius:calc(var(--r-lg) - 1px)}.tbl th:last-child{border-top-right-radius:calc(var(--r-lg) - 1px)}
.tbl td{padding:var(--s-3) var(--s-4);vertical-align:top;color:var(--text);line-height:var(--lh-ui);border-bottom:1px solid var(--line)}
.tbl tr:last-child td{border-bottom:0}
.tbl tbody tr:hover td{background:var(--hover)}
.tbl td.mono,.tbl td code{font-family:var(--font-mono)!important;font-size:var(--t-xs)}
.tbl td.muted{color:var(--muted)}
.tbl td.wide{min-width:13rem}
.tbl td.num{white-space:nowrap}
.tbl td.id{font-weight:700;color:var(--accent);white-space:nowrap}
.tbl .state{text-align:center}
.sdot{display:inline-block;flex:none;width:10px;height:10px;border-radius:50%;background:var(--faint)}
.sdot.ok{background:var(--low)}.sdot.bad{background:var(--high)}
.legend{display:flex;flex-wrap:wrap;align-items:center;gap:var(--s-2) var(--s-5);margin:var(--s-3) 0 var(--s-2);font-size:var(--t-cap);color:var(--muted)}
.legend span{display:inline-flex;align-items:center;gap:var(--s-2)}
.legend b{font-weight:700;color:var(--text)}

/* employee identity and result cards */
.avatar{--h:250;width:42px;height:42px;flex:none;border-radius:14px;display:grid;place-items:center;font-size:var(--t-sm);font-weight:700;
  color:#fff;letter-spacing:.01em;background:hsl(var(--h) 34% 34%)}
.avatar.lg{width:58px;height:58px;border-radius:18px;font-size:var(--t-lg)}
.who{display:flex;align-items:center;gap:var(--s-3);flex-wrap:wrap}
.who .nm{display:flex;flex-direction:column;min-width:0;margin-right:auto}
.who .nm b{font-size:var(--t-base);font-weight:700;letter-spacing:var(--tr-ui)}
.who .nm span{font-size:var(--t-xs);color:var(--muted);font-family:var(--font-mono)}
.stApp p.summary{margin:var(--s-3) 0 var(--s-2);color:var(--text);line-height:1.7;font-size:var(--t-base);text-wrap:pretty}
.stApp ul.summary{margin:var(--s-3) 0 var(--s-2);padding-left:var(--s-5);color:var(--text);line-height:1.6;font-size:var(--t-base)}
.stApp ul.summary li{margin:0 0 var(--s-1);text-wrap:pretty}
.profile{display:flex;align-items:center;gap:var(--s-4);padding:var(--s-4) var(--s-5);margin-bottom:var(--s-4);flex-wrap:wrap}
.profile .nm b{display:block;font-size:var(--t-xl);font-weight:700;letter-spacing:var(--tr-title);line-height:1.15}
.profile .nm span{color:var(--muted);font-size:var(--t-sm)}
.profile .chips{margin-left:auto}
[class*="st-key-card-risk-high"]{box-shadow:var(--shadow-card),inset 4px 0 0 var(--high)}
[class*="st-key-card-risk-medium"]{box-shadow:var(--shadow-card),inset 4px 0 0 var(--medium)}
[class*="st-key-card-risk-low"]{box-shadow:var(--shadow-card),inset 4px 0 0 var(--line-strong)}

/* evidence lines (supporting detail, so they sit on the sunk tier) */
.ev{list-style:none;margin:0;padding:0;display:grid;gap:var(--s-2)}
.ev li{display:grid;grid-template-columns:auto auto 1fr;gap:var(--s-3);align-items:start;padding:var(--s-2) var(--s-3);border-radius:var(--r-sm);
  background:var(--surface);border:1px solid var(--line);font-size:var(--t-sm);line-height:var(--lh-ui)}
.ev li.bad{background:color-mix(in srgb,var(--high) 9%,var(--surface));border-color:color-mix(in srgb,var(--high) 35%,transparent)}
.ev svg{width:16px;height:16px;margin-top:2px}
.ev li:not(.bad) svg{color:var(--low)}.ev li.bad svg{color:var(--high)}
.ev code{font-family:var(--font-mono)!important;font-size:var(--t-xs);padding:.1rem .4rem;border-radius:6px;background:var(--accent-soft);color:var(--accent)}
.ev q{color:var(--text)}.ev q::before,.ev q::after{color:var(--faint)}
.ev .why{display:block;margin-top:2px;font-size:var(--t-xs);font-weight:600;color:var(--high)}
.empty{color:var(--muted);font-size:var(--t-sm)}

/* agents, milestones */
.grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:var(--s-4)}
@container main (max-width:900px){.grid-3{grid-template-columns:1fr 1fr}}@container main (max-width:600px){.grid-3{grid-template-columns:1fr}}
.agent{padding:var(--s-5);display:flex;flex-direction:column;gap:var(--s-3)}
.agent h4{margin:0;font-size:var(--t-lg);line-height:var(--lh-snug);font-weight:700;letter-spacing:var(--tr-ui)}
.stApp .agent p{margin:0;color:var(--muted);font-size:var(--t-sm);line-height:var(--lh-body);flex:1;text-wrap:pretty}
.agent .top{display:flex;justify-content:space-between;align-items:center;gap:var(--s-2)}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:var(--s-4)}
@container main (max-width:900px){.steps{grid-template-columns:1fr 1fr}}@container main (max-width:600px){.steps{grid-template-columns:1fr}}
.step{padding:var(--s-5);display:flex;flex-direction:column;gap:var(--s-2)}
.step .mid{--ff:var(--font-mono);font-size:var(--t-xs);font-weight:700;letter-spacing:.1em;color:var(--hl)}
.step b{font-size:var(--t-base);line-height:var(--lh-snug);font-weight:700}
.step span{color:var(--muted);font-size:var(--t-sm);line-height:var(--lh-ui)}
.step .done{margin-top:auto;padding-top:var(--s-3);border-top:1px dashed var(--line-strong)}
.step .done em{display:block;font-style:normal;font-size:var(--t-xs);font-weight:700;letter-spacing:var(--tr-label);text-transform:uppercase;color:var(--faint);margin-bottom:2px}
.stApp p.srv-why{color:var(--muted);font-size:var(--t-ui);line-height:var(--lh-body);margin:0 0 var(--s-4);max-width:68ch;text-wrap:pretty}
.sub{margin-left:.35rem;font-size:var(--t-xs);color:var(--faint)}

/* ---------- Streamlit widgets ---------- */
[data-testid="stExpander"] details summary{padding:var(--s-3) var(--s-4);font-size:var(--t-ui);font-weight:600;border-radius:var(--r-md)}
[data-testid="stExpander"] details summary:hover{background:var(--hover)}
[data-testid="stExpander"] details[open]>summary{border-bottom:1px solid var(--line);border-radius:var(--r-md) var(--r-md) 0 0}
[data-testid="stExpanderDetails"]{padding:var(--s-4)}
[data-testid="stAlert"]{border-radius:var(--r-md)!important;padding:var(--s-1) var(--s-2);margin-top:var(--s-2)}
[data-baseweb="select"]>div,[data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="textarea"],
[data-testid="stNumberInputContainer"]{background:var(--field)!important;border:1px solid var(--field-border)!important;border-radius:var(--r-md)!important}
[data-baseweb="select"]>div:focus-within,[data-baseweb="input"]:focus-within,[data-baseweb="textarea"]:focus-within{
  border-color:var(--accent)!important;box-shadow:0 0 0 3px var(--accent-soft)}
[data-baseweb="input"] input,[data-baseweb="base-input"] input,textarea{background:transparent!important}
[data-testid="stWidgetLabel"] *{font-size:var(--t-sm);font-weight:600;letter-spacing:var(--tr-ui);color:var(--muted)}
[data-baseweb="input"] input,[data-baseweb="base-input"] input,[data-baseweb="select"] *,textarea{font-size:var(--t-ui)!important;line-height:var(--lh-ui)}
[data-baseweb="popover"]>div,[data-baseweb="menu"]{background:var(--glass-strong)!important;border:1px solid var(--glass-border);border-radius:var(--r-md)!important;
  -webkit-backdrop-filter:blur(var(--blur)) saturate(1.8);backdrop-filter:blur(var(--blur)) saturate(1.8);box-shadow:var(--shadow)}
button[data-testid^="stBaseButton"]{border-radius:var(--r-pill);font-size:var(--t-sm);font-weight:600;letter-spacing:var(--tr-ui);transition:transform .15s,box-shadow .2s,background .2s}
button[data-testid="stBaseButton-secondary"],button[data-testid="stBaseButton-secondaryFormSubmit"],[data-testid="stDownloadButton"] button{
  background:var(--surface);border:1px solid var(--line-strong);color:var(--text)}
button[data-testid="stBaseButton-secondary"]:hover,[data-testid="stDownloadButton"] button:hover{background:var(--hover);border-color:var(--accent-ring);color:var(--text)}
/* primary actions are the only filled teal on the page */
button[data-testid="stBaseButton-primary"],button[data-testid="stBaseButton-primaryFormSubmit"]{color:#fff;border:0;
  background:linear-gradient(135deg,var(--btn-a),var(--btn-b));box-shadow:0 2px 10px var(--btn-shadow)}
button[data-testid="stBaseButton-primary"]:hover,button[data-testid="stBaseButton-primaryFormSubmit"]:hover{transform:translateY(-1px);
  box-shadow:0 6px 16px var(--btn-shadow);color:#fff}
button[data-testid="stBaseButton-primary"]:active{transform:translateY(0)}
button[data-testid^="stBaseButton"]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* tabs: a segmented control, the selected segment lifts onto the card surface */
[role="tablist"]{gap:var(--s-1);padding:var(--s-1)!important;width:fit-content;max-width:100%;background:var(--sunk);border:1px solid var(--line);
  border-radius:var(--r-pill);border-bottom:1px solid var(--line)!important}
.react-aria-SelectionIndicator,[data-baseweb="tab-highlight"],[data-baseweb="tab-border"]{display:none!important}
[data-testid="stTab"],[data-testid="stTab"] *{white-space:nowrap;line-height:var(--lh-ui)}
[data-testid="stTab"]{border-radius:var(--r-pill)!important;padding:.45rem 1.1rem!important;height:auto;color:var(--muted);font-size:var(--t-sm);font-weight:600;
  border-bottom:0!important;transition:background .18s,color .18s}
[data-testid="stTab"]:hover{color:var(--text)}
[data-testid="stTab"][aria-selected="true"]{color:var(--text);background:var(--surface);box-shadow:0 1px 3px rgba(22,32,28,.16),0 0 0 1px var(--line)}
[data-testid="stTab"] *{color:inherit!important}
[data-testid="stTabs"] [role="tabpanel"]{padding-top:var(--s-5)}
[data-baseweb="progress-bar"]>div>div{background:var(--accent)!important}
[data-testid="stPills"] button,button[data-testid="stBaseButton-pills"],button[data-testid="stBaseButton-pillsActive"]{border-radius:var(--r-pill)}
[data-testid="stCode"],[data-testid="stCodeBlock"],pre{border-radius:var(--r-md)!important}
.stApp code,.stApp pre{font-family:var(--font-mono)!important;font-size:var(--t-cap);line-height:1.6;font-variant-ligatures:none}
@media (max-width:640px){[data-testid="stMainBlockContainer"]{padding:4.6rem 1rem 3rem}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""


def inject() -> None:
    """Write the CSS for the current theme into the page. Call once per run, before any other output."""
    m = mode()
    css = ":root{" + _vars(TOKENS[m]) + "}" + STATIC_CSS
    # @import is only valid at the top of a stylesheet, so the fonts get a style block of their own.
    st.markdown(f"<style>@import url('{FONT_URL}');</style>", unsafe_allow_html=True)
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# ---------------------------------------------------------------- html helpers
class Raw(str):
    """A string that is already HTML (so `esc` and the table builder leave it alone)."""


def esc(value) -> str:
    # `$` would start LaTeX in st.markdown, so it is written as an entity as well.
    return html.escape("" if value is None else str(value), quote=True).replace("$", "&#36;")


def _flat(markup: str) -> str:
    # One line, no blank lines: Markdown would otherwise treat indented or spaced HTML as code or paragraphs.
    return re.sub(r">\s+<", "><", re.sub(r"\n\s*", " ", markup)).strip()


def show(markup: str) -> None:
    st.markdown(_flat(markup), unsafe_allow_html=True)


ICONS = {
    "logo": '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z" fill="currentColor" fill-opacity=".25"/></svg>',
    "ok": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.5" stroke-width="1.6"/><path d="m8 12.4 2.8 2.8L16 9.6"/></svg>',
    "bad": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.5" stroke-width="1.6"/><path d="m9 9 6 6M15 9l-6 6"/></svg>',
}


def chip(text, tone: str = "neutral", level: bool = False, mono: bool = False) -> str:
    cls = f"chip {tone}" + (" lvl" if level else "") + (" mono" if mono else "")
    return f'<span class="{cls}">{esc(text)}</span>'


def chips(items) -> str:
    return '<div class="chips">' + "".join(items) + "</div>"


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s-]+", str(name)) if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def avatar(name: str, eid: str, large: bool = False) -> str:
    hue = (168, 28, 200, 8, 100, 40)[sum(ord(c) for c in str(eid)) % 6]  # teal, orange, blue, red, green, ochre: the slide palette
    return f'<div class="avatar{" lg" if large else ""}" style="--h:{hue}">{esc(initials(name))}</div>'


def page_header(eyebrow: str, title: str, lead: str = "") -> None:
    show(f'<div class="ph"><span class="eyebrow">{esc(eyebrow)}</span><h1>{esc(title)}</h1>'
         + (f'<p class="lead">{esc(lead)}</p>' if lead else "") + "</div>")


def section(tag: str, title: str, lead: str = "") -> None:
    show(f'<div class="sec"><span class="tag">{esc(tag)}</span><h2>{esc(title)}</h2></div>'
         + (f'<p class="sec-lead">{esc(lead)}</p>' if lead else ""))


def subhead(text: str) -> None:
    show(f'<div class="h3">{esc(text)}</div>')


def sidebar_title(text: str) -> None:
    show(f'<div class="sb-title">{esc(text)}</div>')


def stats(items) -> None:
    """Key numbers. items: (label, value, tone, sub, hint); tone is None | high | medium | low | key."""
    out = []
    for it in items:
        label, value, tone, sub, hint = (tuple(it) + (None,) * 5)[:5]
        title = f' title="{esc(hint)}"' if hint else ""
        m = re.fullmatch(r"([\d.,]+)\s+(\D+)", str(value))  # "5.9 h" -> big number, small unit
        big = f"{esc(m.group(1))}<small>{esc(m.group(2))}</small>" if m else esc(value)
        out.append(f'<div class="stat {tone or ""}"{title}><span class="sl">{esc(label)}</span><b>{big}</b>'
                   + (f'<span class="ss">{esc(sub)}</span>' if sub else "") + "</div>")
    show('<div class="stats">' + "".join(out) + "</div>")


def brand_bar(kpis: list, system: str = "System 1 prototype") -> None:
    """kpis: [(id, name, value_text, target_text, state)] where state is 'ok' | 'bad' | None."""
    items = "".join(
        f'<div class="kpi {s or ""}"><span class="dot"></span><div><div class="lbl">{esc(k)} · {esc(n)}</div>'
        f'<div class="val">{esc(v)}</div><div class="tgt">target {esc(t)}</div></div></div>' for k, n, v, t, s in kpis)
    show(f'<div class="shell-top"><div class="brand glass"><div class="logo">{ICONS["logo"]}</div>'
         f'<div><b>Talent Attrition Risk Agent</b><span>{esc(system)}</span></div></div>'
         f'<div class="trust glass">{items}</div></div>')


def card(title: str, body: str, cls: str = "") -> str:
    return f'<div class="card pad {cls}"><div class="card-title"><i></i>{esc(title)}</div>{body}</div>'


def point_list(items, numbered: bool = True, cls: str = "") -> str:
    """items: list of (strong, text) or plain strings."""
    out = []
    for i, it in enumerate(items, 1):
        text = f"<b>{esc(it[0])}</b> {esc(it[1])}" if isinstance(it, tuple) else esc(it)
        out.append(f'<li><span class="n{"" if numbered else " dot"}">{i if numbered else "•"}</span><span>{text}</span></li>')
    return f'<ul class="plist {cls}">' + "".join(out) + "</ul>"


def table(headers, rows, classes=None) -> str:
    """rows: list of lists; cells may be Raw HTML or plain values. classes: per-column CSS classes."""
    classes = classes or [""] * len(headers)
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(
        f'<td class="{classes[i]}">{c if isinstance(c, Raw) else esc(c)}</td>' for i, c in enumerate(r)) + "</tr>"
        for r in rows)
    return f'<div class="tbl-wrap"><table class="tbl"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def evidence_list(checks: list) -> str:
    if not checks:
        return '<div class="empty">No evidence cited.</div>'
    out = []
    for c in checks:
        ok = c["status"] == "OK"
        why = "" if ok else f'<span class="why">{esc(c["status"])}</span>'
        out.append(f'<li class="{"ok" if ok else "bad"}">{ICONS["ok" if ok else "bad"]}<code>{esc(c["record_id"])}</code>'
                   f'<span><q>{esc(c["quote"])}</q>{why}</span></li>')
    return '<ul class="ev">' + "".join(out) + "</ul>"


def sidebar_stats(pairs) -> str:
    return '<div class="stat-grid">' + "".join(f"<div><b>{esc(v)}</b><span>{esc(k)}</span></div>" for k, v in pairs) + "</div>"


def graph_dot(dot: str) -> str:
    """Re-colour the pipeline graph for the current theme (transparent background, readable text)."""
    g = GRAPH[mode()]
    for src, dst in g["fills"].items():
        dot = dot.replace(f'fillcolor="{src}"', f'fillcolor="{dst}", color="{g["line"]}", fontcolor="{g["text"]}"')
    head = (f'bgcolor="transparent"; edge [color="{g["edge"]}", fontcolor="{g["text"]}"]; '
            f'graph [fontcolor="{g["text"]}"];')
    return dot.replace("digraph G {", "digraph G { " + head, 1)


def style_result(df):
    cells = RESULT_CELL[mode()]
    return df.style.map(lambda v: cells["FAIL"] if v == "FAIL" else cells["PASS"], subset=["result"])
