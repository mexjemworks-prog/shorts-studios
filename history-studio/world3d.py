"""3D paper-world look: 2D cut-out people inside a drawn 3D world (like animated explainer Shorts), made for free with three.js in
a hidden Chrome window. No AI pictures and no video model are used.

The script writer adds a "world" object to every scene (place, people, object, action ...). clean() fixes anything the AI gets wrong,
render() draws the text-free video and hstudio.py puts the captions, voice and music on top, as with the other styles.

  python world3d.py demo     draws a small sample (no keys needed) -> output/world_demo.mp4
"""
import base64
import functools
import http.server
import json
import math
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
W, H = 1080, 1920

PLACES = ["sea", "harbor", "river", "city", "village", "palace", "fort", "battlefield", "desert", "mountains", "jungle", "snow",
          "ruins", "study", "factory", "cave", "underwater", "museum"]
PROPS = ["ship", "boat", "cannon", "treasure", "gold", "book", "scroll", "map", "statue", "tower", "pillar", "pyramid", "temple",
         "bridge", "machine", "horse", "elephant", "cart", "globe", "crown", "sword", "crate", "train", "plane", "tank", "wall",
         "throne", "lab", "telescope", "fire", "explosion"]
ROLES = ["king", "queen", "soldier", "general", "scholar", "scientist", "explorer", "merchant", "worker", "villager", "sailor",
         "monk", "spy", "noble"]
CULTURES = ["indian", "european", "east_asian", "middle_eastern", "african", "american", "roman", "egyptian"]
TIMES = ["day", "sunset", "night", "storm"]
MOODS = ["happy", "angry", "worried", "sad", "proud"]
ACTIONS = ["talk", "point", "cheer", "walk", "run", "work", "still"]
CROWD_ACTIONS = ["stand", "march", "run", "cheer", "fight"]
PROP_ACTIONS = ["still", "appear", "rise", "sink", "shake", "tilt", "collapse", "spin", "move"]
CAMERAS = ["push_in", "pull_out", "orbit", "pan", "low", "top", "shake"]
EFFECTS = ["none", "rain", "snow", "dust", "sparks", "wind", "smoke"]
HATS = ["turban", "crown", "helmet", "brim", "cap", "hood", "topknot", "none"]
ITEMS = ["none", "spear", "sword", "book", "scroll", "torch", "tool"]

PROMPT = f"""

3D WORLD MODE: this video is an animated film with ADULT paper cut-out characters inside a 3D world
(still fill "image_prompt" as a backup).
In EVERY scene add a "world" object that shows exactly what the sentence says, using ONLY these words:
- "place": one of {', '.join(PLACES)}
- "culture": one of {', '.join(CULTURES)} (where this scene happens; decides houses, faces and clothes)
- "time": one of {', '.join(TIMES)}
- "actors": 0 to 3 big characters, each {{"role": one of {', '.join(ROLES)}, "side": left/center/right, "mood": one of {', '.join(MOODS)}, "action": one of {', '.join(ACTIONS)}, "culture": the person's own origin from the culture list, "woman": true/false, "beard": true/false, "hat": one of {', '.join(HATS)}, "item": one of {', '.join(ITEMS)}, "color": clothes colour as "#rrggbb"}}
- "crowd": {{"role": a role, "count": 0 to 30, "action": one of {', '.join(CROWD_ACTIONS)}}} (fight = two armies clash; count 0 = nobody)
- "prop": the ONE main object, one of {', '.join(PROPS)}, none
- "prop_action": one of {', '.join(PROP_ACTIONS)}
- "effect": one of {', '.join(EFFECTS)}
- "camera": one of {', '.join(CAMERAS)}
- "tag": a short sign on screen, max 16 characters (a year, place or name that is in the article), or ""
- "count": a big number that counts up on screen (plain digits, ONLY a number stated in the article), or 0; "count_label": max 10 characters
Rules: the main person keeps the SAME role, culture, woman, beard, hat and color in every scene. Change place, camera or prop between scenes
so that no two scenes in a row look alike. Scene 1 = the most dramatic action. Never show blood, killing or dead bodies; for a defeat
or death show a worried crowd, a fallen flag-coloured camp, a sunset or a collapsing wall. No children. Never show the founder or
holy figures of any religion as a character: use a book, building or landscape instead."""


def _one(v, allowed, default):
    v = str(v or "").strip().lower().replace(" ", "_").replace("-", "_")
    return v if v in allowed else default


def _num(v, lo, hi):
    try:
        x = float(re.sub(r"[^0-9.]", "", str(v)) or 0)
    except ValueError:
        x = 0
    return int(max(lo, min(hi, x)))


def _digits(text):
    return set(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", str(text))))


def clean(scenes, article=""):
    """Turn whatever the AI wrote into safe scene descriptions. Numbers that are not in the article are dropped."""
    out, known, hero = [], _digits(article), {}
    for k, sc in enumerate(scenes):
        w = sc.get("world") if isinstance(sc.get("world"), dict) else {}
        s = {"seed": k, "place": _one(w.get("place"), PLACES, ["city", "fort", "palace", "mountains"][k % 4]),
             "culture": _one(w.get("culture"), CULTURES, out[-1]["culture"] if out else "indian"),
             "time": _one(w.get("time"), TIMES, "day"), "prop": _one(w.get("prop"), PROPS, ""),
             "prop_action": _one(w.get("prop_action"), PROP_ACTIONS, "still"), "effect": _one(w.get("effect"), EFFECTS, "none"),
             "camera": _one(w.get("camera"), CAMERAS, CAMERAS[k % 4])}
        actors = []
        for a in (w.get("actors") if isinstance(w.get("actors"), list) else [])[:3]:
            if not isinstance(a, dict):
                continue
            b = {"role": _one(a.get("role"), ROLES, "villager"), "side": _one(a.get("side"), ["left", "center", "right"], "center"),
                 "mood": _one(a.get("mood"), MOODS, "proud"), "action": _one(a.get("action"), ACTIONS, "talk"),
                 "woman": a.get("woman") is True}
            if isinstance(a.get("beard"), bool):
                b["beard"] = a["beard"]
            if _one(a.get("hat"), HATS, ""):
                b["hat"] = _one(a.get("hat"), HATS, "")
            if _one(a.get("item"), ITEMS, ""):
                b["item"] = _one(a.get("item"), ITEMS, "")
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(a.get("color") or "")):
                b["color"] = a["color"]
            if _one(a.get("culture"), CULTURES, ""):
                b["culture"] = _one(a.get("culture"), CULTURES, "")
            key = (b["role"], b["woman"], b.get("culture", ""))          # the same person keeps the same clothes all through the film
            keep = hero.setdefault(key, {f: b[f] for f in ("beard", "hat", "color") if f in b})
            b.update(keep)
            actors.append(b)
        s["actors"] = actors
        c = w.get("crowd") if isinstance(w.get("crowd"), dict) else {}
        s["crowd"] = {"role": _one(c.get("role"), ROLES, "villager"), "count": _num(c.get("count"), 0, 30),
                      "action": _one(c.get("action"), CROWD_ACTIONS, "stand")}
        if not actors and not s["crowd"]["count"] and not s["prop"]:      # never an empty stage
            s["crowd"].update(count=12)
        tag = re.sub(r"[^A-Za-z0-9 ,.'!?&:-]", "", str(w.get("tag") or "")).strip().upper()[:18]
        s["tag"] = tag if not article or _digits(tag) <= known else ""
        n = _num(w.get("count"), 0, 10 ** 9)
        s["count"] = n if n and (not article or str(n) in known) else 0
        s["count_label"] = re.sub(r"[^A-Za-z ]", "", str(w.get("count_label") or "")).strip().upper()[:12]
        if 1000 <= n <= 2100 and not s["count_label"]:                       # a year: show it as a sign, not a counter
            s["tag"], s["count"] = (str(n) if s["count"] else s["tag"]), 0
        out.append(s)
    return out


# ------------------------------------------------------------------ drawing
class _Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def log_message(self, *a):
        pass


def _part(spec_file, a, b, fps, out):
    """Draw frames a..b into one video file (runs in its own process)."""
    from playwright.sync_api import sync_playwright
    spec = Path(spec_file).read_text(encoding="utf-8")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(HERE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    args = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(args=args)
        except Exception:
            br = p.chromium.launch(args=args, channel="chrome")     # the Chrome that is already on GitHub's machines / your PC
        pg = br.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("window.SPEC=" + spec)
        pg.goto(f"http://127.0.0.1:{srv.server_port}/world3d/index.html")
        try:
            pg.wait_for_function("window.ready", timeout=90000)
        except Exception:
            raise RuntimeError("3D page did not start: " + "; ".join(errors)[:300])
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
                               "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)],
                              stdin=subprocess.PIPE)
        for f in range(a, b):
            ff.stdin.write(base64.b64decode(pg.evaluate("t=>frame(t)", f / fps)))
            if (f - a) % 120 == 0:
                print(f"  3D frame {f - a}/{b - a} (part {Path(out).stem})", flush=True)
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("ffmpeg could not write the 3D part")
        br.close()
    srv.shutdown()


def render(worlds, durs, work, fps):
    """Draw the whole film (no captions, no sound). Returns the video path."""
    work = Path(work)
    spec = work / "world.json"
    spec.write_text(json.dumps({"durs": durs, "scenes": worlds}), encoding="utf-8")
    n = math.ceil(sum(durs) * fps) + 2
    k = max(1, min(4, os.cpu_count() or 1))
    cuts = [round(n * i / k) for i in range(k + 1)]
    parts = [work / f"world{i}.mp4" for i in range(k)]
    print(f"Drawing the 3D world: {n} frames in {k} parts (several minutes) ...", flush=True)
    ps = [subprocess.Popen([sys.executable, str(HERE / "world3d.py"), "part", str(spec), str(cuts[i]), str(cuts[i + 1]), str(fps), str(parts[i])])
          for i in range(k)]
    if any([p.wait() for p in ps]):
        raise RuntimeError("the 3D drawing failed (see the messages above)")
    lst = work / "world.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    out = work / "world.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
    return out


class Frames:
    """Reads the drawn film back, one Pillow picture per frame."""

    def __init__(self, path):
        self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  stdout=subprocess.PIPE)
        self.last = None

    def next(self):
        b = self.p.stdout.read(W * H * 3)
        if len(b) == W * H * 3:
            self.last = Image.frombytes("RGB", (W, H), b)
        if self.last is None:
            raise RuntimeError("the 3D video is empty")
        return self.last

    def close(self):
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


# ------------------------------------------------------------------ captions and sounds
_font = {}


def _anton(size):
    if size not in _font:
        _font[size] = ImageFont.truetype(str(HERE / "fonts" / "Anton-Regular.ttf"), size)
    return _font[size]


def captions(words, active):
    """Big poster letters; words appear as they are spoken, the KEYWORD is yellow."""
    f = _anton(82)
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    sp, lines, cur, lw = 22, [], [], 0
    for i, w in enumerate(words):
        item = (i, w.upper(), len(w) > 1 and w.isupper())
        wl = probe.textlength(item[1], font=f)
        if cur and lw + wl > W - 190:
            lines.append(cur)
            cur, lw = [], 0
        cur.append(item)
        lw += wl + sp
    lines.append(cur)
    page = next((k for k, ln in enumerate(lines) if ln[-1][0] >= active), len(lines) - 1) // 2 * 2
    lines = lines[page:page + 2]          # never more than two lines at a time
    lh = 112
    im = Image.new("RGBA", (W, lh * len(lines) + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for li, ln in enumerate(lines):
        x = (W - sum(d.textlength(t, font=f) + sp for _, t, _ in ln) + sp) / 2
        for i, t, key in ln:
            if i <= active:
                d.text((x, li * lh + 8), t, font=f, fill=(255, 201, 60) if key else (255, 250, 240), stroke_width=10, stroke_fill=(33, 18, 15))
            x += d.textlength(t, font=f) + sp
    return im


def sfx_track(starts, worlds, total, path):
    """Soft whoosh on every cut and a pop when a sign appears; written as one WAV under the voice."""
    import wave

    import numpy as np
    sr = 22050
    buf, rng = np.zeros(int(sr * (total + 1))), np.random.default_rng(4)

    def add(x, t):
        a = int(max(0, t) * sr)
        n = min(len(x), len(buf) - a)
        if n > 0:
            buf[a:a + n] += x[:n]
    u = np.linspace(0, 1, int(sr * 0.5))
    noise = np.convolve(rng.normal(size=len(u)), np.ones(5) / 5, "same")
    tt = np.arange(int(sr * 0.1)) / sr
    pop = np.sin(2 * np.pi * (300 * tt + 1600 * tt ** 2)) * np.exp(-tt * 30) * 0.35
    bt = np.arange(int(sr * 1.4)) / sr
    boom = (np.sin(2 * np.pi * 48 * bt) + 0.4 * rng.normal(size=len(bt)) * np.exp(-bt * 9)) * np.exp(-bt * 3.5) * 0.6
    for i, (s, w) in enumerate(zip(starts, worlds)):
        if i:
            add(noise * np.sin(np.pi * u) ** 3 * 0.35, s - 0.25)
            if w["tag"] or w["count"]:
                add(pop, s + 0.15)
        if w["prop"] in ("explosion", "cannon") or w["prop_action"] == "collapse":
            add(boom, s + (0.05 if w["prop"] != "" and w["prop_action"] != "collapse" else 1.5))
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((np.clip(buf, -1, 1) * 32000).astype(np.int16).tobytes())
    return path


if __name__ == "__main__":
    if sys.argv[1:2] == ["part"]:
        _part(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]) if "." in sys.argv[5] else int(sys.argv[5]), sys.argv[6])
    elif sys.argv[1:2] == ["demo"]:
        o = HERE / "output" / "world_demo"
        o.mkdir(parents=True, exist_ok=True)
        demo = clean([{"world": {"place": "fort", "culture": "indian", "actors": [{"role": "queen", "side": "left", "action": "point"}],
                                 "prop": "cannon"}},
                      {"world": {"place": "battlefield", "crowd": {"role": "soldier", "count": 24, "action": "fight"}}}])
        print("made", render(demo, [2.0, 2.0], o, 24))
    else:
        print(__doc__)
