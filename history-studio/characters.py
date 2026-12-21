import math, random
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, DUR = 1080, 1920, 24, 12.0
S = 2
FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def font(sz): return ImageFont.truetype(FB, sz)

# ---------------------------------------------------------------- drawing helper (2x supersample)
_gc, _sp, _mk = {}, {}, {}


def _hlmap(w, h):
    k = (w, h)
    if k not in _gc:
        g = Image.radial_gradient("L").resize((int(w*1.7)+2, int(h*1.7)+2), Image.BILINEAR)
        ox, oy = int(g.width/2 - 0.36*w), int(g.height/2 - 0.32*h)
        _gc[k] = g.crop((ox, oy, ox+w, oy+h)).point(lambda v: int(v*0.55))
    return _gc[k]


def _shaded(w, h, col, kind, r):
    """Clay-style sprite: light from upper-left, darker toward the lower-right edge."""
    k = (w, h, col, kind, r)
    if k not in _sp:
        if len(_sp) > 400: _sp.clear()
        light = tuple(min(255, int(c + (255-c)*0.22)) for c in col)
        dark = (int(col[0]*0.80), int(col[1]*0.68), int(col[2]*0.64))
        img = Image.composite(Image.new("RGB", (w, h), dark), Image.new("RGB", (w, h), light), _hlmap(w, h))
        m = Image.new("L", (w, h), 0); md = ImageDraw.Draw(m)
        if kind == "e": md.ellipse([0, 0, w-1, h-1], fill=255)
        else: md.rounded_rectangle([0, 0, w-1, h-1], radius=r, fill=255)
        _sp[k] = (img, m)
    return _sp[k]


def _spec(w):
    if w not in _mk:
        a = Image.new("L", (w, w), 0); ImageDraw.Draw(a).ellipse([w*0.2, w*0.2, w*0.8, w*0.8], fill=110)
        a = a.filter(ImageFilter.GaussianBlur(w*0.16))
        sp = Image.new("RGBA", (w, w), (255, 255, 255, 0)); sp.putalpha(a)
        _mk[w] = sp
    return _mk[w]


class P:
    def __init__(s, w=540, h=720):
        s.w, s.h = w, h
        s.im = Image.new("RGBA", (w*S, h*S), (0, 0, 0, 0)); s.d = ImageDraw.Draw(s.im)
    def ell(s, cx, cy, rx, ry, fill=None, outline=None, w=0):
        if fill and not outline and len(fill) == 3 and rx >= 26 and ry >= 18 and max(fill) >= 120:
            ww, hh = int(2*rx*S), int(2*ry*S)
            img, m = _shaded(ww, hh, tuple(fill), "e", 0)
            s.im.paste(img, (int((cx-rx)*S), int((cy-ry)*S)), m)
            if rx >= 80:  # soft specular highlight on big round shapes (heads)
                sw = int(rx*0.9*S); s.im.alpha_composite(_spec(sw), (int((cx-rx*0.62)*S), int((cy-ry*0.78)*S)))
            return
        s.d.ellipse([(cx-rx)*S, (cy-ry)*S, (cx+rx)*S, (cy+ry)*S], fill=fill, outline=outline, width=int(w*S))
    def poly(s, pts, fill=None): s.d.polygon([(x*S, y*S) for x, y in pts], fill=fill)
    def rr(s, b, r, fill=None, outline=None, w=0):
        bw, bh = b[2]-b[0], b[3]-b[1]
        if fill and not outline and len(fill) == 3 and min(bw, bh) >= 40 and max(fill) >= 120:
            img, m = _shaded(int(bw*S), int(bh*S), tuple(fill), "r", int(r*S))
            s.im.paste(img, (int(b[0]*S), int(b[1]*S)), m)
            return
        s.d.rounded_rectangle([v*S for v in b], radius=r*S, fill=fill, outline=outline, width=int(w*S))
    def line(s, pts, fill, w): s.d.line([(x*S, y*S) for x, y in pts], fill=fill, width=int(w*S), joint="curve")
    def out(s): return s.im.resize((s.w, s.h), Image.LANCZOS)

SKIN1 = (222, 168, 125); SKIN2 = (240, 198, 160); DARK = (45, 32, 30)

def dada(mouth, blink, bob, t, g=0.0, look=(6, 1), brow=0.0, hx=0.0, mw=1.0):
    """g = hand gesture 0..1, look = pupil offset, brow = raised-eyebrow 0..1, hx = head sway, mw = mouth width."""
    p = P(); by = bob; X = lambda v: v + hx
    p.rr((45, 385+by, 495, 860), 150, fill=(238, 226, 190))
    p.poly([(60, 440+by), (180, 392+by), (270, 530+by), (130, 660+by), (50, 590+by)], fill=(224, 124, 40))
    p.line([(75, 470+by), (170, 420+by)], (176, 84, 24), 8)
    p.line([(100, 560+by), (200, 450+by)], (176, 84, 24), 8)
    p.rr((236, 318+by, 304, 400+by), 20, fill=SKIN1)
    p.ell(X(178), 238+by, 15, 26, SKIN1); p.ell(X(362), 238+by, 15, 26, SKIN1)
    p.ell(X(188), 200+by, 24, 50, (245, 245, 245)); p.ell(X(352), 200+by, 24, 50, (245, 245, 245))
    p.ell(X(270), 232+by, 92, 106, SKIN1)
    p.poly([(X(190), 160+by), (X(215), 128+by), (X(270), 118+by), (X(325), 128+by), (X(350), 160+by), (X(330), 150+by), (X(270), 140+by), (X(210), 150+by)], fill=(245, 245, 245))
    lift = 11*brow
    p.rr((X(200), 190+by-lift, X(255), 204+by-lift), 7, fill=(250, 250, 250)); p.rr((X(285), 190+by-lift, X(340), 204+by-lift), 7, fill=(250, 250, 250))
    for cx in (230, 310):
        if blink > 0.5:
            p.line([(X(cx-15), 226+by), (X(cx+15), 226+by)], DARK, 4)
        else:
            p.ell(X(cx), 226+by, 17, 13+2*brow, (255, 255, 255)); p.ell(X(cx)+look[0], 227+by+look[1], 7, 7, DARK)
        p.ell(X(cx), 226+by, 33, 29, None, (60, 50, 50), 5)
    p.line([(X(263), 224+by), (X(277), 224+by)], (60, 50, 50), 5)
    p.ell(X(270), 262+by, 13, 17, (205, 150, 108))
    p.ell(X(270), 335+by, 72, 64, (248, 248, 248))
    mh = 3 + 17*mouth
    p.ell(X(270), 312+by, 22*mw, mh, (110, 30, 36))
    if mouth > 0.35: p.ell(X(270), 312+by+mh*0.45, 13*mw, mh*0.4, (200, 90, 90))
    p.ell(X(243), 293+by, 34, 14, (250, 250, 250)); p.ell(X(297), 293+by, 34, 14, (250, 250, 250))
    bk = by*0.6; tl = 18*g
    p.poly([(140, 468+bk), (400, 452+bk+tl), (410, 640+bk+tl), (148, 652+bk)], fill=(150, 30, 36))
    p.poly([(140, 468+bk), (400, 452+bk+tl), (400, 460+bk+tl), (140, 476+bk)], fill=(120, 20, 26))
    p.line([(190, 520+bk), (360, 512+bk+tl*0.8)], (232, 190, 80), 6); p.line([(205, 548+bk), (345, 541+bk+tl*0.8)], (232, 190, 80), 4)
    p.ell(270, 585+bk+tl*0.5, 22, 22, None, (232, 190, 80), 4)
    p.ell(144, 560+bk, 27, 30, SKIN1)
    rx, ry = 408+30*g, 548+bk+(-140)*g + tl*(1-g)
    if g > 0.15:  # raised hand with pointing finger
        p.rr((rx-7, ry-62*g, rx+7, ry), 7, fill=SKIN1)
        p.rr((rx-34, ry-14, rx+22, ry+34), 22, fill=SKIN1)
    else:
        p.ell(408, 548+bk+tl, 27, 30, SKIN1)
    return p.out()


def chintu(blink, bob, mood, r, scroll, glance, t):
    """mood: idle | shock | laugh | think ; r = how strongly the mood shows (0..1); glance = look at Dada 0..1."""
    p = P(); by = bob
    hx = 5*math.sin(t*26)*r if mood == "laugh" else 0
    X = lambda v: v + hx
    pd = int(r*{"shock": 70, "laugh": 45, "think": 22}.get(mood, 0))
    p.rr((45, 395+by, 495, 870), 150, fill=(28, 150, 150))
    p.ell(270, 380+by, 120, 46, (20, 115, 118))
    p.line([(240, 420+by), (240, 500+by)], (240, 240, 240), 5); p.line([(300, 420+by), (300, 500+by)], (240, 240, 240), 5)
    p.rr((236, 318+by, 304, 400+by), 20, fill=SKIN2)
    p.d.arc([150*S, 330*S+by*S, 390*S, 470*S+by*S], 15, 165, fill=(40, 40, 48), width=14*S)
    p.rr((140, 360+by, 172, 420+by), 12, fill=(235, 90, 70)); p.rr((368, 360+by, 400, 420+by), 12, fill=(235, 90, 70))
    p.ell(X(182), 240+by, 14, 24, SKIN2); p.ell(X(358), 240+by, 14, 24, SKIN2)
    p.ell(X(270), 235+by, 88, 102, SKIN2)
    p.poly([(X(176), 215+by), (X(170), 150+by), (X(205), 118+by), (X(225), 82+by), (X(250), 112+by), (X(275), 66+by), (X(298), 110+by), (X(326), 80+by), (X(338), 118+by), (X(372), 140+by), (X(364), 215+by), (X(338), 170+by), (X(270), 156+by), (X(200), 172+by)], fill=(28, 24, 30))
    bl = 14 + (8 if mood == "laugh" else 0)*r
    p.ell(X(210), 275+by, 16, 9, (244, 140, 135) if mood == "laugh" else (244, 160, 150)); p.ell(X(330), 275+by, 16, 9, (244, 140, 135) if mood == "laugh" else (244, 160, 150))
    for k, cx in enumerate((230, 310)):
        if mood == "laugh" and r > 0.3:
            p.d.arc([(X(cx)-16)*S, (222+by)*S, (X(cx)+16)*S, (248+by)*S], 200, 340, fill=DARK, width=5*S)
        elif blink > 0.5 and not (mood == "shock" and r > 0.3):
            p.line([(X(cx)-14, 232+by), (X(cx)+14, 232+by)], DARK, 4)
        else:
            ry = 13 + (6*r if mood == "shock" else 0)
            p.ell(X(cx), 232+by, 16, ry, (255, 255, 255))
            if mood == "shock":
                pdx, pdy = -5*r, 6*(1-r)-1
            elif mood == "think":
                pdx, pdy = -6*r, 6*(1-r)-1-7*r
            else:
                pdx, pdy = -6*glance, 5*(1-glance)-1-4*glance
            p.ell(X(cx)+pdx, 232+by+pdy, 7.5, 7.5, DARK)
        if mood == "shock": ya, yb = 205-14*r, 205-14*r
        elif mood == "think": ya, yb = (205-12*r, 203-12*r) if k == 0 else (209+3*r, 213+3*r)
        elif mood == "laugh": ya, yb = 203-6*r, 203-6*r
        else: ya, yb = 205-3*glance, 205-3*glance
        p.line([(X(cx)-17, ya+by), (X(cx)+17, yb+by)], DARK, 6)
    p.ell(X(270), 262+by, 9, 12, (222, 170, 130))
    if mood == "shock" and r > 0.3:
        p.ell(X(270), 305+by, 12+4*r, 10+9*r, (110, 30, 36))
    elif mood == "laugh" and r > 0.3:
        p.ell(X(270), 300+by, 30, 8+22*r, (110, 30, 36)); p.rr((X(246), 292+by, X(294), 302+by), 4, fill=(255, 255, 255))
    elif mood == "think" and r > 0.3:
        p.line([(X(252), 309+by), (X(272), 305+by), (X(292), 311+by)], (110, 40, 40), 5)
    else:
        p.line([(X(250), 302+by), (X(270), 308+by), (X(290), 302+by)], (110, 40, 40), 5)
    p.rr((205, 385+pd, 335, 577+pd), 16, fill=(30, 30, 38))
    sx0, sy0, sx1, sy1 = 212, 397+pd, 328, 565+pd
    p.rr((sx0, sy0, sx1, sy1), 8, fill=(245, 245, 250))
    pitch = 62; off = (scroll*pitch) % pitch
    cols = [(255, 120, 120), (120, 190, 255), (255, 210, 110), (150, 220, 150), (200, 150, 255)]
    for i in range(-1, 5):
        y = sy0 + 6 + i*pitch - off
        y0, y1 = max(y, sy0+2), min(y+52, sy1-2)
        if y1 > y0 + 2:
            p.rr((sx0+6, y0, sx1-6, y1), 6, fill=cols[int((i + scroll//1) % 5)])
            if y >= sy0 and y+52 <= sy1:
                p.ell(sx0+22, y+16, 8, 8, (255, 255, 255)); p.line([(sx0+36, y+14), (sx1-14, y+14)], (255, 255, 255), 5); p.line([(sx0+36, y+30), (sx1-30, y+30)], (255, 255, 255), 4)
    p.ell(300, 550+pd - 60*((scroll*1.0) % 1), 12, 15, SKIN2)
    p.ell(198, 540+pd, 24, 28, SKIN2); p.ell(342, 540+pd, 24, 28, SKIN2)
    return p.out()


def mood_at(t, events):
    """events: list of (start_time, mood). Returns (mood, strength 0..1)."""
    best = ("idle", 0.0)
    for e, m in events:
        u = t-e
        if 0 <= u < 1.9:
            r = min(1, u/0.2) if u < 0.2 else (1 if u < 1.5 else max(0, 1-(u-1.5)/0.4))
            if r > best[1]: best = (m, r)
    return best


def pulse(t, events, dur=1.4):
    """Smooth 0..1..0 bump for each event start time (used for Dada's gestures)."""
    v = 0.0
    for e in events:
        u = t-e
        if 0 <= u < dur: v = max(v, math.sin(math.pi*u/dur)**0.7)
    return v


# ---------------------------------------------------------------- static scene pieces
def vgrad(w, h, c0, c1):
    im = Image.new("RGB", (w, h)); d = ImageDraw.Draw(im)
    for y in range(h):
        t = y/(h-1); d.line([(0, y), (w, y)], fill=tuple(int(c0[i]+(c1[i]-c0[i])*t) for i in range(3)))
    return im

def make_bg():
    bg = vgrad(W, H, (252, 236, 205), (232, 196, 146))
    d = ImageDraw.Draw(bg)
    # window
    d.rounded_rectangle([420, 1120, 660, 1420], 18, fill=(110, 70, 40))
    d.rounded_rectangle([432, 1132, 648, 1408], 10, fill=(150, 205, 240))
    d.ellipse([560, 1160, 620, 1220], fill=(255, 238, 160))
    d.line([(540, 1132), (540, 1408)], fill=(110, 70, 40), width=8); d.line([(432, 1270), (648, 1270)], fill=(110, 70, 40), width=8)
    d.polygon([(415, 1115), (480, 1115), (455, 1440), (415, 1440)], fill=(190, 70, 60))
    d.polygon([(665, 1115), (600, 1115), (625, 1440), (665, 1440)], fill=(190, 70, 60))
    # lamp
    d.line([(540, 990), (540, 1050)], fill=(80, 60, 40), width=5)
    d.polygon([(480, 1100), (600, 1100), (570, 1050), (510, 1050)], fill=(240, 170, 60))
    # wainscot
    d.rectangle([0, 1470, W, 1600], fill=(196, 150, 100))
    bg = bg.filter(ImageFilter.GaussianBlur(2.2))  # soft depth-of-field on the room
    glow = Image.radial_gradient("L").resize((1000, 1000), Image.BILINEAR)
    a = glow.point(lambda v: max(0, int((255 - v) * 0.30)))
    gl = Image.new("RGB", (1000, 1000), (255, 214, 130))
    bg.paste(gl, (40, 640), a)
    vg = Image.radial_gradient("L").resize((W*2, H*2), Image.BILINEAR).crop((W//2, H//2, W//2+W, H//2+H))
    va = vg.point(lambda v: max(0, int((v - 120) * 0.9)))
    bg.paste(Image.new("RGB", (W, H), (60, 30, 10)), (0, 0), va)
    return bg

def make_table():
    t = Image.new("RGBA", (W, H-1580), (0, 0, 0, 0)); d = ImageDraw.Draw(t)
    d.rectangle([0, 0, W, 90], fill=(176, 114, 62)); d.rectangle([0, 0, W, 12], fill=(206, 146, 90))
    d.rectangle([0, 90, W, H], fill=(122, 76, 42))
    rnd = random.Random(4)
    for _ in range(40):
        y = rnd.randint(100, H-1580-5); x = rnd.randint(0, W-200)
        d.line([(x, y), (x+rnd.randint(80, 300), y)], fill=(108, 66, 36), width=2)
    sh = Image.new("RGBA", (W, H-1580), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
    for cx in (270, 810): sd.ellipse([cx-230, 18, cx+230, 70], fill=(40, 20, 8, 120))
    t.alpha_composite(sh.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(t)
    # cups
    for cx in (360, 720):
        d.rounded_rectangle([cx-34, 20-34, cx+34, 60], 10, fill=(250, 250, 250)); d.ellipse([cx+26, 8, cx+56, 40], outline=(250, 250, 250), width=7)
        d.ellipse([cx-30, -4, cx+30, 12], fill=(150, 90, 50))
    return t

PW, PH = 980, 880

def kb(card, p, i):
    z = 1 + 0.08*p
    cw, ch = PW/z, PH/z
    px = (PW-cw) * (0.2 if i % 2 == 0 else 0.8)*p + (PW-cw)*(0.5)*(1-p)
    py = (PH-ch) * 0.5
    return card.crop((int(px), int(py), int(px+cw), int(py+ch))).resize((PW, PH), Image.BILINEAR)


def react_at(t, events):
    r = 0.0
    for e in events:
        u = t-e
        if 0 <= u < 1.6:
            r = max(r, min(1, u/0.2) if u < 0.2 else (1 if u < 1.2 else max(0, 1-(u-1.2)/0.4)))
    return r

def blink_at(t, off):
    u = (t+off) % 3.1
    return 1.0 if u < 0.13 else 0.0
