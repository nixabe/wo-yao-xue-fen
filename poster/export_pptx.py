"""
Export the v2 poster as an editable A3 PowerPoint file: every box, line, arrow, text, icon and image is its own shape,
so the file can be edited element by element in PowerPoint, or imported into Canva.

    python poster/export_pptx.py

It renders the page of build_v2.py in a headless Edge, measures every element, and writes the .pptx itself
(OOXML, standard library only). Icons and the QR code become PNG pictures; everything else is a native shape.
Output: poster/Group_<n>_TalentAttritionRiskAgent_Poster_v2_editable.pptx
"""
import base64
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import websocket   # websocket-client

import build_v2 as P

HERE = Path(__file__).resolve().parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9334
EMU = 9525                       # EMU per CSS pixel (96 dpi)
SLIDE_W, SLIDE_H = 297 * 36000, 420 * 36000

# ---------------------------------------------------------------- measuring the page
EXTRACT_JS = r"""
(() => {
  const out = [];
  const px = v => parseFloat(v) || 0;
  const clear = c => !c || c === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(c);
  const box = r => ({x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height});
  const fam = f => /consolas|mono/i.test(f) ? 'mono' : 'sans';
  const norm = (t, cs) => { t = t.replace(/\s+/g, ' '); return cs.textTransform === 'uppercase' ? t.toUpperCase() : t; };
  const run = (t, cs) => ({t: norm(t, cs), size: px(cs.fontSize), color: cs.color, bold: +cs.fontWeight >= 600,
                           font: fam(cs.fontFamily), ls: px(cs.letterSpacing)});

  function icon(el) {
    const m = el.getScreenCTM();
    out.push({k: 'icon', name: el.dataset.icon, color: el.dataset.color, sw: el.dataset.sw,
              x: m.e + scrollX, y: m.f + scrollY, w: 24 * m.a, h: 24 * m.d});
  }
  function inlineRuns(n, runs) {          // flatten an inline element into runs
    for (const c of n.childNodes) {
      if (c.nodeType === 3) runs.push(run(c.textContent, getComputedStyle(n)));
      else if (c.tagName === 'BR') runs.push({t: '\n'});
      else if (c.nodeType === 1) inlineRuns(c, runs);
    }
  }
  function isInline(n) {
    const c = getComputedStyle(n);
    return c.display.startsWith('inline') && clear(c.backgroundColor) && px(c.borderTopWidth) === 0
      && !n.querySelector('svg,img');
  }
  function html(el) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    const tag = el.tagName.toLowerCase();
    if (tag === 'svg') { el.classList.contains('ico') ? icon(el) : svg(el); return; }
    const b = box(el.getBoundingClientRect());
    if (tag === 'img') {
      out.push({k: 'img', src: el.getAttribute('src'), ...b});
      if (px(cs.borderTopWidth) > 0) out.push({k: 'rect', ...b, fill: null, stroke: cs.borderTopColor,
                                              sw: px(cs.borderTopWidth), r: px(cs.borderTopLeftRadius)});
      return;
    }
    const bw = px(cs.borderTopWidth), bl = px(cs.borderLeftWidth);
    if (bw === 0 && bl > 0 && cs.borderLeftStyle !== 'none')   // a left rule only
      out.push({k: 'line', x1: b.x + bl / 2, y1: b.y, x2: b.x + bl / 2, y2: b.y + b.h, stroke: cs.borderLeftColor, sw: bl});
    if (b.w > 0 && b.h > 0 && (!clear(cs.backgroundColor) || cs.backgroundImage !== 'none' || bw > 0))
      out.push({k: 'rect', ...b, fill: clear(cs.backgroundColor) ? null : cs.backgroundColor,
                grad: cs.backgroundImage !== 'none' ? cs.backgroundImage : null,
                stroke: bw > 0 ? cs.borderTopColor : null, sw: bw, dash: cs.borderTopStyle === 'dashed',
                r: px(cs.borderTopLeftRadius)});
    const kids = [...el.childNodes];
    if (kids.some(n => n.nodeType === 3 && n.textContent.trim())) {
      const runs = [], nodes = [], rest = [];
      for (const n of kids) {
        if (n.nodeType === 3) { runs.push(run(n.textContent, cs)); nodes.push(n); }
        else if (n.tagName === 'BR') runs.push({t: '\n'});
        else if (n.nodeType === 1 && isInline(n)) { inlineRuns(n, runs); nodes.push(n); }
        else if (n.nodeType === 1) rest.push(n);
      }
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
      for (const n of nodes) {
        const rg = document.createRange(); rg.selectNodeContents(n);
        for (const r of rg.getClientRects()) {
          if (r.width === 0) continue;
          x0 = Math.min(x0, r.left); y0 = Math.min(y0, r.top); x1 = Math.max(x1, r.right); y1 = Math.max(y1, r.bottom);
        }
      }
      if (x1 > x0) out.push({k: 'text', runs, x: x0 + scrollX, y: y0 + scrollY, w: x1 - x0, h: y1 - y0,
                             align: cs.textAlign, lh: cs.lineHeight === 'normal' ? 0 : px(cs.lineHeight)});
      rest.forEach(html);
    } else {
      [...el.children].forEach(html);
    }
  }
  function svg(root) {
    const walk = node => {
      for (const el of node.children) {
        const tag = el.tagName.toLowerCase();
        if (tag === 'defs' || tag === 'marker') continue;
        if (el.classList.contains('ico')) { icon(el); continue; }
        if (tag === 'g') { walk(el); continue; }
        const m = el.getScreenCTM(), a = m.a;
        const at = n => el.getAttribute(n);
        const T = (x, y) => [m.a * x + m.e + scrollX, m.d * y + m.f + scrollY];
        const paint = {fill: at('fill'), stroke: at('stroke'), sw: (+at('stroke-width') || 0) * a,
                       dash: !!at('stroke-dasharray'), cap: at('stroke-linecap')};
        if (tag === 'rect') {
          const [x, y] = T(+at('x'), +at('y'));
          out.push({k: 'rect', x, y, w: +at('width') * a, h: +at('height') * a, r: (+at('rx') || 0) * a, ...paint});
        } else if (tag === 'circle' || tag === 'ellipse') {
          const rx = +(at('r') || at('rx')) * a, ry = +(at('r') || at('ry')) * a, [cx, cy] = T(+at('cx'), +at('cy'));
          out.push({k: 'oval', x: cx - rx, y: cy - ry, w: 2 * rx, h: 2 * ry, ...paint});
        } else if (tag === 'line') {
          const [x1, y1] = T(+at('x1'), +at('y1')), [x2, y2] = T(+at('x2'), +at('y2'));
          out.push({k: 'line', x1, y1, x2, y2, ...paint});
        } else if (tag === 'path') {
          const mk = v => v ? (v.match(/#h-([0-9a-f]{6})/i) || [])[1] : null;
          out.push({k: 'path', d: at('d'), m: [m.a, m.d, m.e + scrollX, m.f + scrollY], ...paint,
                    start: mk(at('marker-start')), end: mk(at('marker-end'))});
        } else if (tag === 'text') {
          const r = box(el.getBoundingClientRect());
          const anchor = at('text-anchor') || 'start';
          out.push({k: 'text', ...r, align: {start: 'left', middle: 'center', end: 'right'}[anchor] || 'left', lh: 0,
                    runs: [{t: el.textContent, size: +at('font-size') * a, color: at('fill'),
                            bold: +(at('font-weight') || 400) >= 600, font: fam(at('font-family') || ''), ls: 0}]});
        }
      }
    };
    walk(root);
  }
  html(document.body);
  return out;
})()
"""


class Browser:
    def __init__(self, profile: Path):
        self.proc = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={PORT}",
                                      f"--user-data-dir={profile}", "--no-first-run", "--hide-scrollbars",
                                      "--allow-file-access-from-files", "--window-size=1200,1600", "about:blank"])
        for _ in range(80):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.25)
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60)
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def open(self, url, width, height):
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        self.call("Page.enable")
        self.call("Page.navigate", url=url)
        for _ in range(80):
            time.sleep(0.25)
            if self.eval("document.readyState") == "complete":
                break
        time.sleep(0.8)

    def eval(self, expr):
        return self.call("Runtime.evaluate", expression=expr, returnByValue=True)["result"].get("value")

    def close(self):
        self.proc.terminate()


def rasterize(browser: Browser, icons: list, qr_src: str, tmp: Path) -> dict:
    """PNG of each distinct icon (name, colour, stroke) and of the QR code, on a transparent background."""
    cell, size = 220, 192
    keys = sorted({(i["name"], i["color"], i["sw"]) for i in icons})
    parts = []
    for n, (name, color, sw) in enumerate(keys):
        parts.append(f'<div style="position:absolute;left:{(n % 8) * cell}px;top:{(n // 8) * cell}px">'
                     f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="{color}" '
                     f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round" style="color:{color};display:block">'
                     f'{P.ICONS[name]}</svg></div>')
    qr_top = (len(keys) // 8 + 1) * cell
    parts.append(f'<img src="{qr_src}" style="position:absolute;left:0;top:{qr_top}px;width:820px;height:820px;'
                 f'image-rendering:pixelated;display:block">')
    page = tmp / "icons.html"
    page.write_text(f'<!DOCTYPE html><html><body style="margin:0;background:transparent">{"".join(parts)}</body></html>',
                    encoding="utf-8")
    browser.open(page.as_uri(), 8 * cell, qr_top + 900)
    browser.call("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
    files = {}
    for n, key in enumerate(keys):
        clip = {"x": (n % 8) * cell, "y": (n // 8) * cell, "width": size, "height": size, "scale": 1}
        files[key] = base64.b64decode(browser.call("Page.captureScreenshot", format="png", clip=clip)["data"])
    browser.call("Emulation.setDefaultBackgroundColorOverride", color={"r": 255, "g": 255, "b": 255, "a": 1})
    clip = {"x": 0, "y": qr_top, "width": 820, "height": 820, "scale": 1}
    files["qr"] = base64.b64decode(browser.call("Page.captureScreenshot", format="png", clip=clip)["data"])
    return files


# ---------------------------------------------------------------- OOXML pieces
def color(c):
    """CSS or SVG colour -> (RRGGBB, alpha 0-1) or None."""
    if not c or c == "none" or c == "transparent":
        return None
    c = c.strip()
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return h.upper(), 1.0
    m = re.match(r"rgba?\(([^)]+)\)", c)
    if m:
        v = [float(x) for x in re.split(r"[,\s/]+", m.group(1).strip()) if x]
        a = v[3] if len(v) > 3 else 1.0
        return "".join(f"{int(round(x)):02X}" for x in v[:3]), a
    return {"white": ("FFFFFF", 1.0), "black": ("000000", 1.0)}.get(c)


def solid(c):
    col = color(c)
    if not col or col[1] == 0:
        return "<a:noFill/>"
    hexv, a = col
    alpha = f'<a:alpha val="{int(a * 100000)}"/>' if a < 1 else ""
    return f'<a:solidFill><a:srgbClr val="{hexv}">{alpha}</a:srgbClr></a:solidFill>'


def ln(stroke, sw, dash=False, cap=None, head=None, tail=None):
    if not color(stroke) or sw <= 0:
        return "<a:ln><a:noFill/></a:ln>"
    capa = ' cap="rnd"' if cap == "round" else ""
    out = f'<a:ln w="{int(sw * EMU)}"{capa}>{solid(stroke)}'
    if dash:
        out += '<a:prstDash val="dash"/>'
    if cap == "round":
        out += "<a:round/>"
    if head:
        out += '<a:headEnd type="triangle" w="lg" len="lg"/>'
    if tail:
        out += '<a:tailEnd type="triangle" w="lg" len="lg"/>'
    return out + "</a:ln>"


def xfrm(x, y, w, h, flip=""):
    return (f'<a:xfrm{flip}><a:off x="{int(x * EMU)}" y="{int(y * EMU)}"/>'
            f'<a:ext cx="{max(int(w * EMU), 1)}" cy="{max(int(h * EMU), 1)}"/></a:xfrm>')


class Slide:
    def __init__(self):
        self.shapes, self.next_id, self.media = [], 2, []

    def _id(self):
        self.next_id += 1
        return self.next_id

    def sp(self, name, spPr, body=""):
        i = self._id()
        tx = ' txBox="1"' if body else ""
        self.shapes.append(f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{escape(name)} {i}"/><p:cNvSpPr{tx}/><p:nvPr/>'
                           f'</p:nvSpPr><p:spPr>{spPr}</p:spPr>{body}</p:sp>')

    def rect(self, e):
        w, h = e["w"], e["h"]
        if w <= 0 or h <= 0:
            return
        r = min(e.get("r") or 0, w / 2, h / 2)
        geom = (f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {int(r / min(w, h) * 100000)}"/>'
                f'</a:avLst></a:prstGeom>') if r > 0.3 else '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        fill = solid(e.get("fill"))
        if e.get("grad"):
            cols = re.findall(r"rgba?\([^)]+\)|#[0-9a-fA-F]{3,6}", e["grad"])
            ang = re.search(r"([\d.]+)deg", e["grad"])
            if len(cols) >= 2:
                stops = "".join(f'<a:gs pos="{int(k / (len(cols) - 1) * 100000)}"><a:srgbClr val="{color(c)[0]}"/></a:gs>'
                                for k, c in enumerate(cols))
                deg = (float(ang.group(1)) - 90) if ang else 0
                fill = f'<a:gradFill rotWithShape="1"><a:gsLst>{stops}</a:gsLst><a:lin ang="{int(deg * 60000)}" scaled="0"/></a:gradFill>'
        self.sp("Box", xfrm(e["x"], e["y"], w, h) + geom + fill + ln(e.get("stroke"), e.get("sw") or 0, e.get("dash")))

    def oval(self, e):
        self.sp("Circle", xfrm(e["x"], e["y"], e["w"], e["h"]) + '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
                + solid(e.get("fill")) + ln(e.get("stroke"), e.get("sw") or 0, e.get("dash")))

    def line(self, e):
        x1, y1, x2, y2 = e["x1"], e["y1"], e["x2"], e["y2"]
        flip = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
        i = self._id()
        self.shapes.append(f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{i}" name="Line {i}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
                           f'<p:spPr>{xfrm(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1), flip)}'
                           f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
                           f'{ln(e.get("stroke"), e.get("sw") or 0, e.get("dash"), e.get("cap"))}</p:spPr></p:cxnSp>')

    def path(self, e):
        a, d, ex, ey = e["m"]
        segs, pts = parse_path(e["d"])
        if not pts:
            return
        P_ = [(a * x + ex, d * y + ey) for x, y in pts]
        xs, ys = [p[0] for p in P_], [p[1] for p in P_]
        x0, y0 = min(xs), min(ys)
        w, h = max(max(xs) - x0, 0.01), max(max(ys) - y0, 0.01)
        W, H = max(int(w * EMU), 1), max(int(h * EMU), 1)

        def pt(k):
            x, y = P_[k]
            return f'<a:pt x="{int((x - x0) * EMU)}" y="{int((y - y0) * EMU)}"/>'

        body, k = "", 0
        for op, n in segs:
            if op == "M":
                body += f"<a:moveTo>{pt(k)}</a:moveTo>"
            elif op == "L":
                body += f"<a:lnTo>{pt(k)}</a:lnTo>"
            elif op == "C":
                body += f"<a:cubicBezTo>{pt(k)}{pt(k + 1)}{pt(k + 2)}</a:cubicBezTo>"
            elif op == "Z":
                body += "<a:close/>"
            k += n
        filled = bool(color(e.get("fill")))
        geom = (f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/>'
                f'<a:pathLst><a:path w="{W}" h="{H}"{"" if filled else " fill=\"none\""}>{body}</a:path></a:pathLst></a:custGeom>')
        self.sp("Arrow" if e.get("end") or e.get("start") else "Path",
                xfrm(x0, y0, w, h) + geom + solid(e.get("fill") if filled else None)
                + ln(e.get("stroke"), e.get("sw") or 0, e.get("dash"), None, e.get("start"), e.get("end")))

    def text(self, e):
        runs = [r for r in e["runs"]]
        while runs and runs[0].get("t", "").strip() == "" and runs[0].get("t") != "\n":
            runs.pop(0)
        if not runs:
            return
        runs[0] = {**runs[0], "t": runs[0]["t"].lstrip()}
        runs[-1] = {**runs[-1], "t": runs[-1]["t"].rstrip()}
        paras, cur = [], []
        for r in runs:
            if r.get("t") == "\n":
                paras.append(cur)
                cur = []
            else:
                cur.append(r)
        paras.append(cur)
        algn = {"center": "ctr", "right": "r", "end": "r"}.get(e.get("align"), "l")
        lh = e.get("lh") or 0
        xml = ""
        for para in paras:
            if para:
                para[0] = {**para[0], "t": para[0]["t"].lstrip()}
                para[-1] = {**para[-1], "t": para[-1]["t"].rstrip()}
            spc = f'<a:lnSpc><a:spcPts val="{int(lh * 75)}"/></a:lnSpc>' if lh and len(paras) > 1 else ""
            rs = ""
            for r in para:
                if not r["t"]:
                    continue
                col = color(r["color"]) or ("16201C", 1)
                face = "Consolas" if r["font"] == "mono" else "Segoe UI"
                spc_ch = f' spc="{int(r["ls"] * 75)}"' if r.get("ls") else ""
                rs += (f'<a:r><a:rPr lang="en-US" sz="{max(int(round(r["size"] * 75)), 100)}" b="{int(r["bold"])}"'
                       f'{spc_ch} dirty="0"><a:solidFill><a:srgbClr val="{col[0]}"/></a:solidFill>'
                       f'<a:latin typeface="{face}"/><a:ea typeface="Microsoft JhengHei"/><a:cs typeface="{face}"/>'
                       f'</a:rPr><a:t>{escape(r["t"])}</a:t></a:r>')
            first = para[0] if para else runs[0]
            end = (f'<a:endParaRPr lang="en-US" sz="{max(int(round(first["size"] * 75)), 100)}" dirty="0"/>')
            xml += f'<a:p><a:pPr algn="{algn}">{spc}</a:pPr>{rs}{end}</a:p>'
        pad = max(e["w"] * 0.04, 2)
        x, w = e["x"], e["w"] + pad
        if algn == "ctr":
            x -= pad / 2
        elif algn == "r":
            x -= pad
        body = (f'<p:txBody><a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr" rtlCol="0">'
                f'<a:noAutofit/></a:bodyPr><a:lstStyle/>{xml}</p:txBody>')
        self.sp("Text", xfrm(x, e["y"], w, e["h"]) + '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>', body)

    def picture(self, name, data, x, y, w, h):
        self.media.append(data)
        rid = f"rId{len(self.media) + 1}"
        i = self._id()
        self.shapes.append(f'<p:pic><p:nvPicPr><p:cNvPr id="{i}" name="{escape(name)} {i}"/><p:cNvPicPr>'
                           f'<a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                           f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                           f'<p:spPr>{xfrm(x, y, w, h)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def parse_path(d):
    """SVG path (M L H V C Q Z, absolute or relative) -> segments [(op, n points)] and absolute points."""
    toks = re.findall(r"[MLHVCQZmlhvcqz]|-?\d*\.?\d+(?:e-?\d+)?", d)
    segs, pts, i, cx, cy, sx, sy, op = [], [], 0, 0.0, 0.0, 0.0, 0.0, None
    num = lambda: float(toks[i])  # noqa: E731
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            op = toks[i]
            i += 1
            if op in "Zz":
                segs.append(("Z", 0))
                cx, cy = sx, sy
                continue
        rel = op.islower()
        o = op.upper()
        if o in "ML":
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            if rel:
                x, y = cx + x, cy + y
            segs.append(("M" if o == "M" else "L", 1))
            pts.append((x, y))
            cx, cy = x, y
            if o == "M":
                sx, sy = x, y
                op = "l" if rel else "L"
        elif o in "HV":
            v = num()
            i += 1
            if o == "H":
                cx = cx + v if rel else v
            else:
                cy = cy + v if rel else v
            segs.append(("L", 1))
            pts.append((cx, cy))
        elif o == "C":
            v = [float(toks[i + k]) for k in range(6)]
            i += 6
            if rel:
                v = [v[k] + (cx if k % 2 == 0 else cy) for k in range(6)]
            segs.append(("C", 3))
            pts += [(v[0], v[1]), (v[2], v[3]), (v[4], v[5])]
            cx, cy = v[4], v[5]
        elif o == "Q":
            v = [float(toks[i + k]) for k in range(4)]
            i += 4
            if rel:
                v = [v[k] + (cx if k % 2 == 0 else cy) for k in range(4)]
            qx, qy, x, y = v
            segs.append(("C", 3))
            pts += [(cx + 2 / 3 * (qx - cx), cy + 2 / 3 * (qy - cy)), (x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y)), (x, y)]
            cx, cy = x, y
        else:
            i += 1
    return segs, pts


THEME = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Poster"><a:themeElements>
<a:clrScheme name="Poster"><a:dk1><a:srgbClr val="16201C"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>
<a:dk2><a:srgbClr val="0A4F49"/></a:dk2><a:lt2><a:srgbClr val="EEF2EF"/></a:lt2><a:accent1><a:srgbClr val="0D6B63"/></a:accent1>
<a:accent2><a:srgbClr val="A8540A"/></a:accent2><a:accent3><a:srgbClr val="B62A20"/></a:accent3><a:accent4><a:srgbClr val="009483"/></a:accent4>
<a:accent5><a:srgbClr val="D0621C"/></a:accent5><a:accent6><a:srgbClr val="56645E"/></a:accent6><a:hlink><a:srgbClr val="0D6B63"/></a:hlink>
<a:folHlink><a:srgbClr val="0A4F49"/></a:folHlink></a:clrScheme>
<a:fontScheme name="Poster"><a:majorFont><a:latin typeface="Segoe UI"/><a:ea typeface="Microsoft JhengHei"/><a:cs typeface=""/></a:majorFont>
<a:minorFont><a:latin typeface="Segoe UI"/><a:ea typeface="Microsoft JhengHei"/><a:cs typeface=""/></a:minorFont></a:fontScheme>
<a:fmtScheme name="Poster"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>
<a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>"""

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
TREE0 = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
         '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def rels(items):
    return (XML + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="{i}" Type="{REL}/{t}" Target="{target}"/>' for i, t, target in items)
            + "</Relationships>")


def write_pptx(slide: Slide, out: Path, title: str):
    media_rels = [(f"rId{k + 2}", "image", f"../media/image{k + 1}.png") for k in range(len(slide.media))]
    parts = {
        "[Content_Types].xml": XML + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '</Types>',
        "_rels/.rels": rels([("rId1", "officeDocument", "ppt/presentation.xml")]).replace(
            "</Relationships>", '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/'
                                'metadata/core-properties" Target="docProps/core.xml"/></Relationships>'),
        "docProps/core.xml": XML + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + escape(title) + '</dc:title></cp:coreProperties>',
        "ppt/presentation.xml": XML + f'<p:presentation {NS} saveSubsetFonts="1"><p:sldMasterIdLst>'
        '<p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
        f'<p:sldSz cx="{SLIDE_W}" cy="{SLIDE_H}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
                                                 ("rId2", "slide", "slides/slide1.xml"), ("rId3", "theme", "theme/theme1.xml")]),
        "ppt/slideMasters/slideMaster1.xml": XML + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/>'
        f'</a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{TREE0}</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
        'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"),
                                                             ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": XML + f'<p:sldLayout {NS} type="blank" preserve="1"><p:cSld name="Blank">'
        f'<p:spTree>{TREE0}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]),
        "ppt/theme/theme1.xml": THEME,
        "ppt/slides/slide1.xml": XML + f'<p:sld {NS}><p:cSld><p:spTree>{TREE0}{"".join(slide.shapes)}</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>',
        "ppt/slides/_rels/slide1.xml.rels": rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")] + media_rels),
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
        for k, data in enumerate(slide.media):
            z.writestr(f"ppt/media/image{k + 1}.png", data)


def main():
    team = json.loads((HERE / "team.json").read_text(encoding="utf-8"))
    group = re.sub(r"[^A-Za-z0-9]", "", str(team["group"])) or "XX"
    out = HERE / f"Group_{group}_TalentAttritionRiskAgent_Poster_v2_editable.pptx"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        page = tmp / "poster.html"
        page.write_text(P.page(team), encoding="utf-8")
        browser = Browser(tmp / "profile")
        try:
            browser.open(page.as_uri(), 1123, 1588)
            elements = browser.eval(EXTRACT_JS)
            qr_src = next((e["src"] for e in elements if e["k"] == "img" and "qr" in e["src"]), None)
            raster = rasterize(browser, [e for e in elements if e["k"] == "icon"], qr_src, tmp)
        finally:
            browser.close()
    slide = Slide()
    counts = {}
    for e in elements:
        k = e["k"]
        counts[k] = counts.get(k, 0) + 1
        if k == "rect":
            slide.rect(e)
        elif k == "oval":
            slide.oval(e)
        elif k == "line":
            slide.line(e)
        elif k == "path":
            slide.path(e)
        elif k == "text":
            slide.text(e)
        elif k == "icon":
            slide.picture(f"Icon {e['name']}", raster[(e["name"], e["color"], e["sw"])], e["x"], e["y"], e["w"], e["h"])
        elif k == "img":
            if "qr" in e["src"]:
                slide.picture("QR code", raster["qr"], e["x"], e["y"], e["w"], e["h"])
            else:
                src = Path(urllib.request.url2pathname(e["src"].removeprefix("file:")))
                slide.picture("Screenshot", src.read_bytes(), e["x"], e["y"], e["w"], e["h"])
    write_pptx(slide, out, team["project_title"])
    print("wrote", out.name, "·", ", ".join(f"{v} {k}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
