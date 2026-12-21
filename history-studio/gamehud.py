"""Game-style overlays for the history Shorts: HUD, health bars, banners, little torch armies,
glitch cuts and 8-bit sound effects. Pillow + numpy only (runs on the Windows PC as-is).

plan = one dict per scene, for example
  {"kind": "hero", "name": "RANI ABBAKKA", "sub": "QUEEN OF ULLAL - 1500s",
   "bars": [["COURAGE", 1.0], ["STRATEGY", 0.9], ["ARMY", 0.3]]}
kinds: hero, betrayal, stealth, battle, victory, defeat, journey, info, outro
"""
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
HERE = Path(__file__).parent
GOLD, RED, GREEN, CYAN = (255, 200, 40), (235, 45, 55), (70, 225, 120), (70, 215, 255)
WHITE, INK, PURPLE = (255, 255, 255), (14, 10, 28), (150, 60, 255)
KINDS = ["hero", "betrayal", "stealth", "battle", "victory", "defeat", "journey", "info", "outro"]

_fonts, _cache = {}, {}


def font(name, size):
    key = (name, size)
    if key not in _fonts:
        file = {"anton": "Anton-Regular.ttf", "archivo": "ArchivoBlack-Regular.ttf"}[name]
        for p in (HERE / "fonts" / file, Path("C:/Windows/Fonts/arialbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
            if p.exists():
                _fonts[key] = ImageFont.truetype(str(p), size)
                break
    return _fonts[key]


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def back(x):
    """Pop-in with a little overshoot."""
    x = clamp(x)
    c = 2.2
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def text_img(text, size, fill=WHITE, face="archivo", stroke=7, stroke_fill=INK):
    key = ("t", text, size, fill, face, stroke, stroke_fill)
    if key not in _cache:
        f = font(face, size)
        box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), text, font=f, stroke_width=stroke)
        im = Image.new("RGBA", (box[2] - box[0] + 12, box[3] - box[1] + 18), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((6 - box[0] + 5, 6 - box[1] + 7), text, font=f, fill=(0, 0, 0, 150), stroke_width=stroke, stroke_fill=(0, 0, 0, 150))
        d.text((6 - box[0], 6 - box[1]), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
        _cache[key] = im
    return _cache[key]


def put(fr, im, cx, cy, scale=1.0, alpha=1.0):
    if scale <= 0.02 or alpha <= 0.01:
        return
    if abs(scale - 1) > 0.01:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        a = im.getchannel("A").point(lambda v: int(v * alpha))
        im = im.copy()
        im.putalpha(a)
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    if x >= W or y >= H or x + im.width <= 0 or y + im.height <= 0:
        return
    if x < 0 or y < 0 or x + im.width > W or y + im.height > H:   # clip to the frame
        l, t = max(0, -x), max(0, -y)
        im = im.crop((l, t, min(im.width, W - x), min(im.height, H - y)))
        x, y = max(0, x), max(0, y)
    fr.alpha_composite(im, (x, y))


def ribbon(text, color, size=96):
    """Big slanted game banner."""
    key = ("r", text, color, size)
    if key not in _cache:
        t = text_img(text, size, WHITE, "anton", 8)
        w, h = min(W - 40, t.width + 120), t.height + 40
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        sk = 34
        d.polygon([(sk, 0), (w, 0), (w - sk, h), (0, h)], fill=INK + (235,))
        d.polygon([(sk + 8, 8), (w - 8, 8), (w - sk - 8, h - 8), (8, h - 8)], fill=color + (255,))
        d.polygon([(sk + 8, 8), (w - 8, 8), (w - 8 - sk * 0.45, h * 0.42), (8 + sk * 0.55, h * 0.42)], fill=(255, 255, 255, 60))
        if t.width > w - 60:
            t = t.resize((w - 60, int(t.height * (w - 60) / t.width)), Image.LANCZOS)
        im.alpha_composite(t, ((w - t.width) // 2, (h - t.height) // 2))
        _cache[key] = im
    return _cache[key]


def chip(text, color, size=34, fg=INK):
    key = ("c", text, color, size, fg)
    if key not in _cache:
        t = text_img(text, size, fg, "archivo", 0)
        im = Image.new("RGBA", (t.width + 44, t.height + 18), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 16, fill=color + (240,), outline=INK + (255,), width=4)
        im.alpha_composite(t, (22, 9))
        _cache[key] = im
    return _cache[key]


def bar(label, frac, color, w=600, h=46, segs=12, flash=0.0):
    """Segmented game health bar with its label on the left."""
    lab = text_img(label, 32, WHITE, "archivo", 5)
    im = Image.new("RGBA", (lab.width + 16 + w + 8, max(h + 8, lab.height)), (0, 0, 0, 0))
    im.alpha_composite(lab, (0, (im.height - lab.height) // 2))
    d = ImageDraw.Draw(im)
    x0, y0 = lab.width + 16, (im.height - h) // 2
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 10, fill=(20, 16, 40, 230), outline=WHITE + (255,), width=4)
    sw = (w - 12) / segs
    lit = frac * segs
    for k in range(segs):
        f = clamp(lit - k)
        if f <= 0:
            continue
        c = tuple(int(v + (255 - v) * flash) for v in color)
        xa = x0 + 6 + k * sw + 2
        d.rectangle([xa, y0 + 7, xa + (sw - 4) * f, y0 + h - 7], fill=c + (255,))
        d.rectangle([xa, y0 + 7, xa + (sw - 4) * f, y0 + 7 + (h - 14) * 0.35], fill=(255, 255, 255, 90))
    return im


def panel(w, h, border=GOLD):
    key = ("p", w, h, border)
    if key not in _cache:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, w - 1, h - 1], 26, fill=(12, 8, 30, 205), outline=border + (255,), width=6)
        d.rounded_rectangle([12, 12, w - 13, h - 13], 18, outline=border + (90,), width=2)
        _cache[key] = im
    return _cache[key]


def soldier_frames(color=(25, 15, 20), n=8, height=150):
    """Little running silhouettes holding torches (drawn big, shrunk for smooth edges)."""
    key = ("s", color, n, height)
    if key not in _cache:
        S = 4
        out = []
        for k in range(n):
            ph = 2 * math.pi * k / n
            im = Image.new("RGBA", (70 * S, 110 * S), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            c = color + (255,)
            bob = abs(math.sin(ph)) * 3
            hx, hy = 38, 14 - bob
            d.ellipse([(hx - 8) * S, (hy - 8) * S, (hx + 8) * S, (hy + 8) * S], fill=c)
            d.polygon([(hx - 9) * S, (hy - 9) * S, (hx + 9) * S, (hy - 9) * S, hx * S, (hy - 19) * S], fill=c)  # helmet
            hip = (34, 60 - bob)
            d.line([(hx * S, (hy + 6) * S), (hip[0] * S, hip[1] * S)], fill=c, width=11 * S)
            for sgn in (1, -1):
                a = math.sin(ph) * 0.75 * sgn
                kx, ky = hip[0] + math.sin(a) * 22, hip[1] + math.cos(a) * 22
                fx, fy = kx + math.sin(a - 0.5 * sgn * abs(a)) * 22, ky + 22
                d.line([(hip[0] * S, hip[1] * S), (kx * S, ky * S), (fx * S, min(fy, 106) * S)], fill=c, width=8 * S, joint="curve")
            sh = (hx - 2, hy + 18)
            d.line([(sh[0] * S, sh[1] * S), ((sh[0] + 16) * S, (sh[1] - 12) * S), ((sh[0] + 20) * S, (sh[1] - 26) * S)], fill=c, width=7 * S)
            d.line([((sh[0] + 20) * S, (sh[1] - 16) * S), ((sh[0] + 22) * S, (sh[1] - 34) * S)], fill=(90, 60, 30, 255), width=5 * S)
            d.line([(sh[0] * S, sh[1] * S), ((sh[0] - 14) * S, (sh[1] + 14 - 10 * math.sin(ph)) * S)], fill=c, width=7 * S)
            im = im.resize((int(70 * height / 110), height), Image.LANCZOS)
            out.append(im)
        _cache[key] = out
    return _cache[key]


def flame(t, seed):
    r = random.Random(int(t * 24) * 31 + seed)
    s = r.uniform(0.75, 1.25)
    im = Image.new("RGBA", (40, 56), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([20 - 13 * s, 56 - 44 * s, 20 + 13 * s, 54], fill=(255, 120, 20, 200))
    d.ellipse([20 - 7 * s, 56 - 30 * s, 20 + 7 * s, 52], fill=(255, 230, 90, 255))
    return im


def glow(radius=60, color=(255, 150, 40)):
    key = ("g", radius, color)
    if key not in _cache:
        y, x = np.mgrid[-radius:radius, -radius:radius]
        a = np.clip(1 - np.sqrt(x * x + y * y) / radius, 0, 1) ** 2 * 120
        arr = np.zeros((2 * radius, 2 * radius, 4), np.uint8)
        arr[..., :3] = color
        arr[..., 3] = a.astype(np.uint8)
        _cache[key] = Image.fromarray(arr, "RGBA")
    return _cache[key]


def vignette(color, strength):
    key = ("v", color)
    if key not in _cache:
        y, x = np.mgrid[0:H // 4, 0:W // 4]
        dx, dy = (x - W / 8) / (W / 8), (y - H / 8) / (H / 8)
        a = np.clip((np.sqrt(dx * dx + dy * dy) - 0.7) / 0.6, 0, 1) ** 1.5 * 255
        arr = np.zeros((H // 4, W // 4, 4), np.uint8)
        arr[..., :3] = color
        arr[..., 3] = a.astype(np.uint8)
        _cache[key] = Image.fromarray(arr, "RGBA").resize((W, H), Image.BILINEAR)
    v = _cache[key]
    return v if strength >= 0.99 else Image.fromarray((np.asarray(v) * np.array([1, 1, 1, strength])).astype(np.uint8), "RGBA")


class GameHUD:
    """Draws the game layer on a scene frame. Keep the middle band (y 560-1180) for the game layer;
    captions sit below it, the series chip and hook above it."""

    def __init__(self, plan, durs, hero="HERO"):
        self.plan = [dict(p) for p in plan]
        self.durs = list(durs)
        self.starts = [sum(durs[:i]) for i in range(len(durs))]
        self.total = sum(durs)
        self.hero = hero.upper()
        self.n = len(durs)
        self.sparks = [(random.uniform(-1, 1), random.uniform(-1.6, -0.4), random.choice([GOLD, WHITE, CYAN, RED]))
                       for _ in range(70)]

    # ---- sound cues (time, name) for sfx_track()
    def sfx_events(self):
        ev = []
        for i, p in enumerate(self.plan):
            s, d, k = self.starts[i], self.durs[i], p.get("kind")
            if i:
                ev.append((s, "swish"))
            if k == "hero":
                ev += [(s + 0.25, "unlock"), (s + 1.7, "blip")]
            elif k == "betrayal":
                ev += [(s + 0.3, "alarm"), (s + 0.95, "hit")]
            elif k == "stealth":
                ev += [(s + 0.2, "blip"), (s + d - 1.6, "checkpoint")]
            elif k == "battle":
                ev += [(s + 0.05, "powerup")] + [(s + 0.6 + j * 0.42, "drum") for j in range(int((d - 0.8) / 0.42))]
            elif k == "victory":
                ev += [(s + 0.5, "hit"), (s + 0.9, "hit"), (s + 1.3, "hit"), (s + 1.5, "victory")]
            elif k == "defeat":
                ev += [(s + 0.4, "gameover"), (s + d * 0.55, "unlock")]
            elif k in ("journey", "info"):
                ev += [(s + 0.25, "blip"), (s + d - 1.0, "checkpoint")]
            elif k == "outro":
                ev += [(s + 0.1, "levelup")]
        return ev

    def score(self, t):
        sc = int(t * 137)
        for i, p in enumerate(self.plan):
            if p.get("kind") == "victory" and t > self.starts[i] + 1.5:
                sc += 5000
        return sc

    # ---- effects on the picture itself (before captions)
    def apply(self, fr, i, lt):
        p = self.plan[i] if i < len(self.plan) else {}
        k, d = p.get("kind", "info"), self.durs[i]
        t = self.starts[i] + lt
        if k == "defeat":   # world turns grey
            arr = np.asarray(fr).astype(np.float32)
            g = arr[..., :3].mean(axis=2, keepdims=True)
            m = clamp(lt / 0.8) * 0.85
            arr[..., :3] = arr[..., :3] * (1 - m) + g * m
            fr = Image.fromarray(arr.astype(np.uint8), "RGBA")
        if k == "betrayal":
            fr.alpha_composite(vignette(RED, 0.30 + 0.25 * math.sin(lt * 7) ** 2))
        elif k == "stealth":
            fr.alpha_composite(vignette((10, 30, 60), 0.9))
        getattr(self, "_" + k, self._info)(fr, p, lt, d)
        self._top(fr, i, t)
        return fr

    def glitch(self, fr, i, lt):
        """RGB-split jolt on every cut."""
        if i == 0 or lt > 0.13:
            return fr
        arr = np.asarray(fr).copy()
        s = int(18 * (1 - lt / 0.13)) + 2
        arr[..., 0] = np.roll(arr[..., 0], s, axis=1)
        arr[..., 2] = np.roll(arr[..., 2], -s, axis=1)
        r = random.Random(int(lt * 100) + i)
        for _ in range(5):
            y = r.randrange(0, H - 80)
            h = r.randrange(20, 80)
            arr[y:y + h] = np.roll(arr[y:y + h], r.randrange(-60, 60), axis=1)
        return Image.fromarray(arr, "RGBA")

    # ---- always-on HUD: off (kept clean - the captions already carry the story)
    def _top(self, fr, i, t):
        return

    # ---- scene kinds: ONE banner per scene that leaves after ~2.3 s, plus at most one small meter
    SHOW = 2.3

    def _out(self, lt, a, b):
        """Visible from a to b with a short fade-out."""
        return clamp((b - lt) / 0.3) if lt >= a else 0.0

    def _hero(self, fr, p, lt, d):
        if lt < 1.8:
            put(fr, ribbon("NEW HERO UNLOCKED!", PURPLE, 76), W / 2, 700, back((lt - 0.2) / 0.35), clamp((1.8 - lt) / 0.3))
        elif lt < 5.2:
            al = self._out(lt, 1.8, 5.2)
            bars = (p.get("bars") or [["COURAGE", 1.0], ["ARMY", 0.35]])[:2]
            x = W / 2 - (1 - ease((lt - 1.8) / 0.4)) * W
            put(fr, panel(760, 250), x, 790, 1.0, al)
            put(fr, text_img(p.get("name", self.hero), 70, GOLD, "anton", 6), x, 715, 1.0, al)
            for j, (lab, val) in enumerate(bars):
                f = val * ease((lt - 2.1 - j * 0.2) / 0.7)
                col = GREEN if val > 0.66 else (GOLD if val > 0.4 else RED)
                put(fr, bar(lab.upper()[:10], f, col, 420, 40), x, 800 + j * 62, 1.0, al)

    def _betrayal(self, fr, p, lt, d):
        sh = (math.sin(lt * 90) * 14 * clamp(1 - abs(lt - 1.05) / 0.25)) if 0.8 < lt < 1.3 else 0
        al = self._out(lt, 0, self.SHOW + 0.4)
        put(fr, ribbon(p.get("title") or "BETRAYAL!", RED, 110), W / 2 + sh, 690, back((lt - 0.3) / 0.3), al)
        frm, to = p.get("from", 1.0), p.get("to", 0.35)
        f = frm - (frm - to) * ease((lt - 0.95) / 0.5)
        put(fr, bar("HP", f, GREEN if f > 0.5 else RED, 460, flash=clamp(1 - abs(lt - 1.0) / 0.15)), W / 2 + sh, 860, 1.0, al)

    def _stealth(self, fr, p, lt, d):
        al = self._out(lt, 0, self.SHOW)
        put(fr, ribbon(p.get("title") or "MISSION: HIDE", (20, 140, 210), 84), W / 2, 690, back((lt - 0.2) / 0.3), al)
        if lt > d - 1.6:
            put(fr, chip(p.get("goal") or "SAFE!", GREEN, 44), W / 2, 760, back((lt - (d - 1.6)) / 0.3))

    def _battle(self, fr, p, lt, d):
        t0 = 1.3 if p.get("twist") else 0.0
        if lt < t0:
            c = GOLD if int(lt * 8) % 2 else PURPLE
            put(fr, ribbon("PLOT TWIST!", c, 90), W / 2, 680, back(lt / 0.3))
        else:
            put(fr, ribbon(p.get("title") or "ATTACK!", RED, 96), W / 2, 680, back((lt - t0) / 0.3), self._out(lt, t0, t0 + self.SHOW))
        frames = soldier_frames()
        for row, (y, spd, size) in enumerate([(950, 260, 0.8), (1020, 330, 0.95), (1090, 400, 1.1)]):
            for j in range(6):
                x = ((lt - 0.5) * spd + j * 230 + row * 90) % (W + 300) - 150
                if lt < 0.5:
                    continue
                k = int((lt * 12 + j * 3 + row) % len(frames))
                im = frames[k] if size == 1 else frames[k].resize((int(frames[k].width * size), int(frames[k].height * size)), Image.BILINEAR)
                fx, fy = x + im.width * 0.28, y - im.height / 2 - 6 * size
                put(fr, glow(int(50 * size)), fx, fy)
                put(fr, im, x, y)
                put(fr, flame(lt, j * 7 + row), fx, fy - 6 * size, size)

    def _victory(self, fr, p, lt, d):
        if lt < 1.5:
            f = 1.0 - ease((lt - 0.4) / 1.0)
            sh = math.sin(lt * 80) * 10 if 0.4 < lt < 1.4 else 0
            put(fr, bar(p.get("boss", "BOSS")[:12], f, RED, 440), W / 2 + sh, 700)
        else:
            u = lt - 1.5
            put(fr, ribbon(p.get("title") or "VICTORY!", GOLD, 110), W / 2, 700, back(u / 0.35), self._out(lt, 1.5, 1.5 + self.SHOW))
            for (vx, vy, c) in self.sparks:
                x, y = W / 2 + vx * 520 * u, 700 + vy * 700 * u + 600 * u * u
                if 0 < y < H and u < 2.2:
                    ImageDraw.Draw(fr).rectangle([x - 7, y - 7, x + 7, y + 7], fill=c + (int(255 * clamp(1.6 - u * 0.7)),))

    def _defeat(self, fr, p, lt, d):
        if lt < d * 0.55:
            put(fr, text_img(p.get("title") or "GAME OVER?", 120, RED, "anton", 8), W / 2, 720, back((lt - 0.4) / 0.35),
                clamp((d * 0.55 - lt) / 0.25))
        else:
            put(fr, ribbon(p.get("title2") or "LEGEND!", GOLD, 84), W / 2, 720, back((lt - d * 0.55) / 0.35))

    def _journey(self, fr, p, lt, d):
        put(fr, ribbon(p.get("title") or "NEW MISSION", (20, 140, 210), 84), W / 2, 680, back((lt - 0.2) / 0.3), self._out(lt, 0, self.SHOW))
        u = clamp(lt / (d - 0.6))
        dr = ImageDraw.Draw(fr)
        x0, x1, y = W / 2 - 340, W / 2 + 340, 860
        dr.line([(x0, y), (x1, y)], fill=WHITE + (200,), width=6)
        for j in range(5):
            xx = x0 + (x1 - x0) * j / 4
            dr.ellipse([xx - 10, y - 10, xx + 10, y + 10], fill=(GOLD if u >= j / 4 else WHITE) + (255,))
        put(fr, glow(40, CYAN), x0 + (x1 - x0) * u, y)
        dr.ellipse([x0 + (x1 - x0) * u - 16, y - 16, x0 + (x1 - x0) * u + 16, y + 16], fill=CYAN + (255,), outline=INK + (255,), width=4)

    def _info(self, fr, p, lt, d):
        if p.get("stat"):
            put(fr, chip(p["stat"][:28], GOLD, 50), W / 2, 720, back((lt - 0.3) / 0.3), self._out(lt, 0, self.SHOW + 0.5))
        else:
            put(fr, ribbon(p.get("title") or "FACT UNLOCKED", (20, 140, 210), 80), W / 2, 700, back((lt - 0.2) / 0.3), self._out(lt, 0, self.SHOW))

    def _outro(self, fr, p, lt, d):
        put(fr, ribbon(p.get("title") or "LEVEL COMPLETE", GOLD, 100), W / 2, 700, back((lt - 0.1) / 0.35))

    def press_start(self, fr, lt, y=1548):
        return


# ------------------------------------------------------------------ 8-bit sound effects
SR = 44100


def _sq(f, d, vol=0.25, decay=6.0):
    t = np.arange(int(SR * d)) / SR
    return np.sign(np.sin(2 * np.pi * f * t)) * vol * np.exp(-decay * t)


def _sweep(f0, f1, d, vol=0.22):
    t = np.arange(int(SR * d)) / SR
    ph = 2 * np.pi * np.cumsum(np.linspace(f0, f1, len(t))) / SR
    return np.sign(np.sin(ph)) * vol * np.linspace(1, 0.2, len(t))


def _seq(notes, step, vol=0.22):
    return np.concatenate([_sq(f, step, vol, 3) for f in notes])


def sfx(name):
    r = np.random.default_rng(3)
    if name == "unlock":
        return _seq([523, 659, 784, 1047], 0.075)
    if name == "levelup":
        return np.concatenate([_seq([392, 523, 659, 784], 0.08), _sq(1047, 0.45, 0.22, 3)])
    if name == "victory":
        return np.concatenate([_seq([392, 523, 659, 784, 659, 784], 0.09), _sq(1047, 0.6, 0.24, 2.5)])
    if name == "hit":
        n = int(SR * 0.16)
        return r.uniform(-1, 1, n) * 0.35 * np.exp(-np.arange(n) / SR * 22) + np.pad(_sq(110, 0.16, 0.3, 14), (0, 0))[:n]
    if name == "alarm":
        return np.concatenate([_sq(880, 0.14, 0.18, 1), _sq(660, 0.14, 0.18, 1)] * 2)
    if name == "checkpoint":
        return np.concatenate([_sq(660, 0.08, 0.2, 4), _sq(990, 0.18, 0.2, 4)])
    if name == "powerup":
        return _sweep(250, 1300, 0.45)
    if name == "gameover":
        return _sweep(520, 90, 0.8, 0.2)
    if name == "drum":
        t = np.arange(int(SR * 0.16)) / SR
        return np.sin(2 * np.pi * (70 - 40 * t) * t) * 0.55 * np.exp(-t * 18)
    if name == "blip":
        return _sq(988, 0.07, 0.16, 8)
    if name == "swish":
        n = int(SR * 0.18)
        x = r.uniform(-1, 1, n) * np.hanning(n) * 0.12
        return np.convolve(x, np.ones(6) / 6, "same")
    return np.zeros(1)


def sfx_track(events, total, path):
    """Write all cues into one mono WAV (16-bit) to mix under the voice."""
    import wave
    buf = np.zeros(int(SR * (total + 1)))
    for t, name in events:
        s = sfx(name)
        a = int(t * SR)
        if 0 <= a < len(buf):
            n = min(len(s), len(buf) - a)
            buf[a:a + n] += s[:n]
    buf = np.clip(buf, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32000).astype(np.int16).tobytes())
    return path
