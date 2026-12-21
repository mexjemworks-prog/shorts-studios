"""Engineering-explainer look (like 3D 'why is it built this way?' Shorts): a clean title card, thin diagrams drawn on
top of the picture (dashed lines, labels with pointer lines, arrows, a measurement box, comparison bars, numbered steps)
and calm sentence-case captions with one yellow keyword. Pillow only.

Each scene's script carries a "diagram": {"kind": ..., ...}
  title   {"title": "Why forts on hills?", "sub": "Illustration"}
  label   {"labels": ["Gravity", "Inward"]}                     small tags with pointer lines
  line    {"label": "Straight line"}                            dashed yellow path drawn across the picture
  arrow   {"label": "Water flows down"}                         big curved arrow
  measure {"cells": ["120 km/h", "0.57 s", "19 m"]}             box of numbers at the top
  compare {"items": [["Hill fort", 0.9], ["Plain fort", 0.3]]}  two bars
  steps   {"items": ["Dig", "Line with stone", "Fill"]}         numbered steps
  none
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
HERE = Path(__file__).parent
YEL, WHITE, INK, PANEL = (255, 204, 51), (255, 255, 255), (16, 22, 30), (18, 26, 36)
KINDS = ["title", "label", "line", "arrow", "measure", "compare", "steps", "none"]
_f = {}


def font(size, bold=True):
    key = (size, bold)
    if key not in _f:
        name = "Poppins-Bold.ttf" if bold else "Poppins-Medium.ttf"
        for p in (HERE / "fonts" / name, Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
            if p.exists():
                _f[key] = ImageFont.truetype(str(p), size)
                break
    return _f[key]


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def fade(lt, a, b=None):
    v = ease((lt - a) / 0.35)
    if b is not None:
        v *= max(0.0, min(1.0, (b - lt) / 0.3))
    return v


def shadow_text(d, xy, text, f, fill, anchor="mm"):
    x, y = xy
    for dx, dy in ((0, 3), (2, 3), (-2, 3)):
        d.text((x + dx, y + dy), text, font=f, fill=(0, 0, 0, 110), anchor=anchor)
    d.text((x, y), text, font=f, fill=fill, anchor=anchor)


def with_alpha(layer, a):
    if a >= 0.99:
        return layer
    al = layer.getchannel("A").point(lambda v: int(v * a))
    layer = layer.copy()
    layer.putalpha(al)
    return layer


def tag(text, color=PANEL, fg=WHITE, size=34):
    f = font(size, False)
    d0 = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    w = int(d0.textlength(text, font=f)) + 36
    im = Image.new("RGBA", (w, size + 26), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, im.height - 1], 8, fill=color + (225,), outline=(255, 255, 255, 60), width=2)
    d.text((18, im.height // 2), text, font=f, fill=fg, anchor="lm")
    return im


def dashed(d, pts, color, width=8, dash=26, gap=16, upto=1.0):
    """Dashed polyline, drawn up to a fraction of its length."""
    segs = list(zip(pts, pts[1:]))
    total = sum(math.dist(a, b) for a, b in segs)
    limit, run, on = total * upto, 0.0, True
    for a, b in segs:
        L = math.dist(a, b)
        pos = 0.0
        while pos < L and run + pos < limit:
            step = min(dash if on else gap, L - pos, limit - run - pos)
            if on:
                t0, t1 = pos / L, (pos + step) / L
                d.line([(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                        (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)], fill=color, width=width)
            pos += step
            on = not on
        run += L
    return run


class ExplainHUD:
    def __init__(self, plan, durs):
        self.plan = plan
        self.durs = durs

    def apply(self, fr, i, lt):
        p = self.plan[i] if i < len(self.plan) else {}
        k = p.get("kind", "none")
        d = self.durs[i]
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(lay)
        getattr(self, "_" + k, self._none)(lay, dr, p, lt, d, i)
        fr.alpha_composite(lay)
        return fr

    def _none(self, *a):
        return

    def _title(self, lay, dr, p, lt, d, i):
        a = fade(lt, 0.15, d - 0.2)
        t = (p.get("title") or "").strip()
        if not t:
            return
        f = font(84)
        words, lines, cur = t.split(), [], ""
        for w in words:
            s = (cur + " " + w).strip()
            if dr.textlength(s, font=f) > W - 160 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = s
        lines.append(cur)
        y = 300
        for ln in lines[:3]:
            shadow_text(dr, (W / 2, y - 20 * (1 - a)), ln, f, WHITE + (int(255 * a),))
            y += 96
        if p.get("sub"):
            shadow_text(dr, (W / 2, y), p["sub"], font(34, False), (225, 225, 225, int(230 * a)))

    def _label(self, lay, dr, p, lt, d, i):
        labels = (p.get("labels") or [p.get("label", "")])[:2]
        spots = [((300, 700), (520, 860)), ((780, 760), (600, 930))]   # (tag, point) pairs on either side
        for j, text in enumerate(l for l in labels if l):
            a = fade(lt, 0.4 + j * 0.5)
            if a <= 0:
                continue
            (tx, ty), (px, py) = spots[j]
            dr.line([(tx, ty), (tx + (px - tx) * a, ty + (py - ty) * a)], fill=YEL + (int(255 * a),), width=5)
            dr.ellipse([px - 11, py - 11, px + 11, py + 11], fill=YEL + (int(255 * a),)) if a > 0.95 else None
            tg = with_alpha(tag(str(text)[:24]), a)
            lay.alpha_composite(tg, (int(max(20, min(W - tg.width - 20, tx - tg.width / 2))), int(ty - tg.height / 2)))

    def _line(self, lay, dr, p, lt, d, i):
        u = ease((lt - 0.3) / max(0.8, d * 0.6))
        pts = [(W / 2, 1120), (W / 2, 460)] if i % 2 == 0 else [(260, 1100), (540, 760), (820, 470)]
        dashed(dr, pts, YEL + (255,), 9, upto=u)
        for q in (pts[0],) + ((pts[-1],) if u > 0.98 else ()):
            dr.ellipse([q[0] - 13, q[1] - 13, q[0] + 13, q[1] + 13], fill=YEL + (255,))
        if p.get("label") and u > 0.6:
            tg = with_alpha(tag(str(p["label"])[:24], YEL, INK), fade(lt, 0.3 + max(0.8, d * 0.6) * 0.6))
            lay.alpha_composite(tg, (int(min(W - tg.width - 30, pts[-1][0] + 30)), int(pts[-1][1] - tg.height / 2)))

    def _arrow(self, lay, dr, p, lt, d, i):
        u = ease((lt - 0.3) / 1.0)
        cx, cy, r = W / 2, 820, 300
        a0, a1 = 200, 200 + 130 * u
        pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in
               [a0 + (a1 - a0) * k / 30 for k in range(31)]]
        if len(pts) > 1 and u > 0.02:
            dr.line(pts, fill=WHITE + (240,), width=10, joint="curve")
            (x1, y1), (x0, y0) = pts[-1], pts[-3]
            ang = math.atan2(y1 - y0, x1 - x0)
            head = [(x1 + 34 * math.cos(ang), y1 + 34 * math.sin(ang)),
                    (x1 + 22 * math.cos(ang + 2.4), y1 + 22 * math.sin(ang + 2.4)),
                    (x1 + 22 * math.cos(ang - 2.4), y1 + 22 * math.sin(ang - 2.4))]
            dr.polygon(head, fill=WHITE + (240,))
        if p.get("label"):
            tg = with_alpha(tag(str(p["label"])[:26]), fade(lt, 1.0))
            lay.alpha_composite(tg, (int((W - tg.width) / 2), int(cy - r - 90)))

    def _measure(self, lay, dr, p, lt, d, i):
        cells = [str(c)[:12] for c in (p.get("cells") or [])][:3]
        if not cells:
            return
        f = font(36, False)
        ws = [int(dr.textlength(c, font=f)) + 44 for c in cells]
        x, y, h = 60, 260, 74
        a = fade(lt, 0.3)
        dr.rounded_rectangle([x, y, x + sum(ws), y + h], 14, fill=PANEL + (int(215 * a),))
        for j, (c, w) in enumerate(zip(cells, ws)):
            col = YEL if j == len(cells) - 1 else WHITE
            dr.text((x + w / 2, y + h / 2), c, font=f, fill=col + (int(255 * fade(lt, 0.4 + j * 0.35)),), anchor="mm")
            if j:
                dr.line([(x, y + 16), (x, y + h - 16)], fill=(255, 255, 255, int(90 * a)), width=2)
            x += w

    def _compare(self, lay, dr, p, lt, d, i):
        items = []
        for it in (p.get("items") or [])[:2]:
            try:
                items.append((str(it[0])[:16], max(0.05, min(1.0, float(it[1])))))
            except Exception:
                pass
        for j, (lab, v) in enumerate(items):
            y = 720 + j * 130
            u = ease((lt - 0.4 - j * 0.3) / 0.9)
            dr.rounded_rectangle([140, y, 940, y + 56], 12, fill=PANEL + (190,))
            dr.rounded_rectangle([140, y, 140 + 800 * v * u, y + 56], 12, fill=(YEL if j == 0 else (120, 200, 255)) + (255,))
            shadow_text(dr, (140, y - 30), lab, font(34, False), WHITE + (255,), "lm")

    def _steps(self, lay, dr, p, lt, d, i):
        items = [str(s)[:22] for s in (p.get("items") or [])][:3]
        gap = max(0.5, (d - 1.0) / max(1, len(items)))
        for j, s in enumerate(items):
            a = fade(lt, 0.3 + j * gap)
            if a <= 0:
                continue
            y = 640 + j * 120
            dr.ellipse([140, y, 210, y + 70], fill=YEL + (int(255 * a),))
            dr.text((175, y + 35), str(j + 1), font=font(40), fill=INK + (int(255 * a),), anchor="mm")
            tg = with_alpha(tag(s, size=38), a)
            lay.alpha_composite(tg, (240, int(y + 35 - tg.height / 2)))


def captions(words, active):
    """Calm sentence-case captions; the scene's KEYWORD (written in CAPS by the script) is shown in yellow."""
    f = font(60)
    d0 = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    shown = []
    for w in words:
        key = len(w) > 1 and w.isupper()
        shown.append((w.capitalize() if key and not shown else (w.lower() if key else w), key))
    if shown:
        t, k = shown[0]
        shown[0] = (t[:1].upper() + t[1:], k)
    sp = d0.textlength(" ", font=f)
    lines, cur = [], []
    for item in shown:
        trial = cur + [item]
        if sum(d0.textlength(x, font=f) for x, _ in trial) + sp * (len(trial) - 1) <= W - 190:
            cur = trial
        else:
            lines.append(cur)
            cur = [item]
    lines.append(cur)
    lh = 80
    im = Image.new("RGBA", (W, lh * len(lines) + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for li, ln in enumerate(lines):
        tw = sum(d.textlength(x, font=f) for x, _ in ln) + sp * (len(ln) - 1)
        x = (W - tw) / 2
        for w, key in ln:
            shadow_text(d, (x, li * lh + 12), w, f, (YEL if key else WHITE) + (255,), "la")
            x += d.textlength(w, font=f) + sp
    return im


STYLE = ("clean stylized 3D render, Blender style, soft bright daylight, simple realistic materials, crisp detail, "
         "architectural visualization, calm colours, no text, no letters, no watermark")
