#!/usr/bin/env python3
"""
Dada ki Kahani - history studio (Hinglish Shorts with Dada + Chintu).

  python hstudio.py initenv    create .env (copies your Gemini key / chat id from the GTA 6 studio if found)
  python hstudio.py selftest   offline test: renders a sample video with a beep voice (no keys needed)
  python hstudio.py imgtest    test the AI picture generator (needs Cloudflare keys in .env)
  python hstudio.py login      one-time YouTube sign-in for the history channel
  python hstudio.py chatid     find your Telegram chat id for the history bot
  python hstudio.py make       pick topic -> Wikipedia facts -> script -> voice -> video -> Telegram approval
  python hstudio.py 3d [topic] the same, but as an animated film: cut-out people in a 3D world
  python hstudio.py bot        wait for Approve / Reject taps and post approved videos
  python hstudio.py daily      make, then run the bot for a few hours (Task Scheduler)
"""
import array
import asyncio
import datetime
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import characters as C
import cloud
try:
    import gamehud
except Exception:          # the game look is optional
    gamehud = None
try:
    import explainhud
except Exception:          # the explainer look is optional
    explainhud = None
try:
    import world3d
except Exception:          # the 3D world look is optional
    world3d = None

ROOT = Path(__file__).parent
OUT, MUSIC = ROOT / "output", ROOT / "assets" / "music"
STATE, TOKEN_FILE = ROOT / "state.json", ROOT / "token.json"
_secrets = sorted(ROOT.glob("client_secret*.json"))
SECRET_FILE = _secrets[0] if _secrets else ROOT / "client_secret.json"
W, H, FPS = C.W, C.H, C.FPS

VOICE = os.getenv("VOICE", "hi-IN-MadhurNeural")
CHANNEL = os.getenv("CHANNEL_NAME", "Dada ki Kahani")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")
UA = {"User-Agent": "DadaKiKahani/1.0 (educational history channel; contact via YouTube)"}
WIKI = "https://en.wikipedia.org/w/api.php"
SCENES = int(os.getenv("SCENES", "7"))
MAX_SECONDS = float(os.getenv("MAX_SECONDS", "50"))
GAME_STYLE = os.getenv("GAME_STYLE", "off").lower() in ("on", "1", "yes", "true")   # history told like a video game
EXPLAIN_STYLE = os.getenv("EXPLAIN_STYLE", "off").lower() in ("on", "1", "yes", "true")   # "why was it built like this?" explainer
WORLD_STYLE = os.getenv("WORLD_STYLE", "off").lower() in ("on", "1", "yes", "true")   # cut-out people in a drawn 3D world

EXPLAIN_PROMPT = """

EXPLAINER MODE: this video is an engineering / science explainer - "why or how was it built / made like this?" (like the 3D explainer
channels). Explain the real reason step by step, simply, using only what the article says. Keep the Hinglish narration but calm and clear.
In EVERY scene add a "diagram" object that will be drawn on top of the picture:
  scene 1: {"kind":"title","title":"the question in 2-6 words, e.g. Kile pahadon par kyun?","sub":"Illustration"}
  other scenes - pick what fits the sentence:
    {"kind":"label","labels":["1-2 word part name","another part"]}      point at two parts of the thing
    {"kind":"line","label":"1-3 words"}                                    a path, wall, line of sight, distance
    {"kind":"arrow","label":"what moves, e.g. Paani neeche"}               movement of water, air, force, people
    {"kind":"measure","cells":["number+unit","number+unit"]}               ONLY numbers that are in the article
    {"kind":"compare","items":[["Thing A",0.9],["Thing B",0.3]]}           two things compared
    {"kind":"steps","items":["step 1","step 2","step 3"]}                  how it was made, max 3 short steps
    {"kind":"none"}
  Use at least 4 different kinds. Labels are short Roman Hinglish or English.
  "image_prompt" for every scene: describe the structure or object itself clearly (wide shot, cut-away, top-down or close-up view of
  its parts) so the diagram makes sense; no people's faces."""

GAME_PROMPT = """

GAME MODE: this video is shown like a video game level. Also return:
- "hero_name": the main person's short name in CAPS, max 14 characters (e.g. "RANI ABBAKKA"); for an event use the key person or "THE ARMY".
- "hero_sub": max 26 characters in CAPS, who/where/when (e.g. "QUEEN OF ULLAL - 1500s").
- "hero_bars": exactly 3 stats as [label, value 0-1], labels max 9 CAPS letters, true to the story (e.g. [["COURAGE",1.0],["STRATEGY",0.9],["ARMY",0.3]]).
- in EVERY scene a "game" object: {"kind": one of hero, betrayal, stealth, battle, victory, defeat, journey, info, outro, "title": 1-3 CAPS words for the on-screen banner (Roman Hinglish or simple English, e.g. "DHOKHA!", "NIGHT RAID!", "BOSS DEFEATED!")}.
  Scene 1 kind = "hero". The LAST scene kind = "outro". Pick the others from what happens in that scene: betrayal (someone turns against the hero), stealth (hiding, escaping, spying), battle (attack, war, raid; add "count": number of soldiers if the article gives it, else omit), victory (enemy beaten; add "boss": the enemy leader or side, max 12 CAPS letters), defeat (loss, prison, death), journey (travel; add "from_place" and "to_place"), info (a fact or result; add "stat": max 24 characters, e.g. "30,000 YODDHA").
  Never invent numbers for "count" or "stat" - only from the article."""


# ------------------------------------------------------------------ helpers
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]} failed:\n{r.stderr[-1500:]}")
    return r.stdout


def media_duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]).strip())


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"used": [], "pending": {}}


def save_state(s):
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def find_font():
    for c in (os.getenv("FONT_PATH", ""), "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if c and Path(c).exists():
            return c
    raise SystemExit("No font found. Set FONT_PATH in .env to any bold .ttf file.")


C.FB = find_font()


# ------------------------------------------------------------------ Gemini (same approach as the GTA studio)
GEM = "https://generativelanguage.googleapis.com/v1beta/"
_model_cache = []


def gemini_headers():
    return {"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip(), "Content-Type": "application/json"}


def pick_models():
    if GEMINI_MODEL:
        return [GEMINI_MODEL]
    if _model_cache:
        return _model_cache
    r = requests.get(GEM + "models", headers=gemini_headers(), params={"pageSize": 1000}, timeout=60)
    if r.status_code in (400, 401, 403):
        raise SystemExit("Google rejected GEMINI_API_KEY. Re-copy the key into .env (no spaces or quotes).")
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("image", "tts", "live", "audio", "embedding", "vision", "robotics", "computer", "learn", "gemma")
    flash = [n for n in names if "flash" in n and not any(b in n for b in bad)]

    def score(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return (float(v.group(1)) if v else 0, "lite" not in n, "preview" not in n and "exp" not in n)

    ranked = sorted(flash, key=score, reverse=True) or [n for n in names if n.startswith("gemini")]
    if not ranked:
        raise SystemExit("No Gemini model is available for this key.")
    _model_cache.extend(ranked[:5])
    return _model_cache


def _llm_json_once(prompt, temperature=0.7):
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": temperature}}
    last = None
    for model in pick_models():
        print(f"Asking {model} ...")
        try:
            r = requests.post(GEM + f"models/{model}:generateContent", headers=gemini_headers(), json=body, timeout=90)
        except requests.exceptions.RequestException as e:
            last = f"{model}: {type(e).__name__}"
            continue
        if r.status_code in (404, 429, 503):
            last = f"{model}: HTTP {r.status_code}"
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
        if model in _model_cache:
            _model_cache.remove(model)
            _model_cache.insert(0, model)
        return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    raise RuntimeError("No Gemini model worked. Last: " + str(last))


def llm_json(prompt, *a, **k):
    """Gemini is sometimes overloaded (HTTP 503) for a few minutes: wait and try the whole model list again."""
    for n, wait in enumerate((0, 30, 60, 120, 180)):
        if wait:
            print(f"  Gemini is busy - waiting {wait} s, then trying again ({n}/4) ...", flush=True)
            time.sleep(wait)
        try:
            return _llm_json_once(prompt, *a, **k)
        except RuntimeError as e:
            if "No Gemini model worked" not in str(e) or n == 4:
                raise


# ------------------------------------------------------------------ 1. research: trends -> topic -> Wikipedia facts
def history_headlines(limit=10):
    out = []
    for q in ("history discovery when:14d", "archaeology discovery when:14d", "ancient civilization mystery when:30d",
              "India history discovery when:30d"):
        try:
            url = "https://news.google.com/rss/search?q=" + requests.utils.quote(q) + "&hl=en-IN&gl=IN&ceid=IN:en"
            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            for it in ET.fromstring(r.content).iter("item"):
                out.append(it.findtext("title", ""))
        except Exception:
            pass
    return out[:limit * 2]


def trending_titles(n=15):
    """Needs YOUTUBE_API_KEY in .env: the most-viewed history Shorts of the last 10 days, with their views."""
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key:
        return []
    after = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in ("history facts hindi shorts", "itihas ki kahani shorts", "world history hindi shorts", "rahasya itihas shorts"):
        try:
            r = requests.get("https://www.googleapis.com/youtube/v3/search", timeout=30, params={
                "part": "snippet", "q": q, "type": "video", "videoDuration": "short", "order": "viewCount",
                "publishedAfter": after, "maxResults": 10, "relevanceLanguage": "hi", "regionCode": "IN", "key": key})
            if r.status_code == 403:
                print("  YouTube trending lookup refused (quota or key):", r.text[:150])
                return []
            ids += [i["id"]["videoId"] for i in r.json().get("items", []) if i.get("id", {}).get("videoId")]
        except Exception as e:
            print("  YouTube trending lookup failed:", type(e).__name__)
    ids = list(dict.fromkeys(ids))[:50]
    if not ids:
        return []
    try:
        r = requests.get("https://www.googleapis.com/youtube/v3/videos", timeout=30,
                         params={"part": "snippet,statistics", "id": ",".join(ids), "key": key})
        vids = [(int(v["statistics"].get("viewCount", 0)), v["snippet"]["title"]) for v in r.json().get("items", [])]
    except Exception:
        return []
    noise = re.compile(r"comedy|funny|bhakt|moral story|animation|cartoon|santa|prank|\(\d{4}\)", re.I)
    vids = [(v, t) for v, t in vids if not noise.search(t)]   # keep real history, drop skits / devotional / film clips
    vids.sort(reverse=True)
    out = [f"{t}  ({v:,} views)" for v, t in vids[:n]]
    print(f"  Trending history Shorts found: {len(out)} (top: {out[0] if out else '-'})", flush=True)
    return out


TOPIC_PROMPT = """You are the researcher for "@CHANNEL@", a Hinglish YouTube Shorts channel for Indian viewers about surprising, lesser-known WORLD history: every country and era (ancient Egypt, Rome, China, Japan, the Mayas, Vikings, Mughals, World Wars, explorers, inventors, lost cities, strange true events), and India too.

Recent history headlines (ideas only):
@NEWS@

Most-viewed history Shorts in India in the last 10 days, with views (what people want right now):
@TRENDING@
Use these to choose: at least 3 of your 6 topics should be the same KIND of story as the top ones (same type of hero, mystery, place or era - or even the same subject if it is trending, told with our own facts from Wikipedia). Never copy their titles or wording.

Topics already made (never repeat): @USED@

@FOCUS@
Suggest 6 candidate topics. Each must be ONE specific, real, well documented story or fact (a person, place, event, invention, battle, discovery), surprising to most Indians, and exactly matching an existing English Wikipedia article. Prefer stories with a strong "kya sach mein?!" moment. Avoid gore, and keep religion and politics neutral.
Return only JSON: {"topics":[{"wiki":"exact English Wikipedia article title","hook":"one-line curiosity hook"}]}"""

SCRIPT_PROMPT = """You write a 40-48 second YouTube Short for "@CHANNEL@". A gripping storyteller narrates it in spoken Hinglish, like a campfire tale: short punchy sentences, curiosity, wonder, dramatic pauses ("..." and "-").

SOURCE ARTICLE (the ONLY facts you may use; text from Wikipedia: "@TITLE@"):
\"\"\"
@ARTICLE@
\"\"\"

Rules:
- Use only facts stated in the article. Never invent names, dates, numbers or quotes. If the article says "according to tradition" or "reportedly", say so. Say nothing about politics or religion beyond what the article states neutrally.
- Tell it in your own words as a fresh story, not a copy of the article's sentences.
- Exactly @N@ scenes. Each "hindi" line is ONE short spoken sentence, max 12 words, in Devanagari (names may stay in Latin letters). Keep only the most surprising facts; skip background details.
- STYLE TO COPY (the channel's best-performing narration, the user's favourite): it uses the signature line "Itihaas ki ek aur kahani, jo tumko shayad hi pata hogi..." - but NEVER as the first words (viewers swipe away in the first second): scene 1 is the shock, and the signature line opens scene 2. Then it paints the person vividly with physical, visual details, mentions what people believed or said about them (only if the article says it), and builds to one big number or result. Example of the style:
  Scene 1: "4 foot 8 inch ki rani ne 30,000 yoddhaon se Dilli bachayi!" Scene 2: "Itihaas ki ek aur kahani, jo tumko shayad hi pata hogi... is rani ne apni riyasat bachane ke liye pagdi pehni, ghode par sawaar hui aur yuddh ka netritva kiya. Andhvishwasi log maante the ki woh chogha phenk kar dushmanon ko mita deti hai. 1783 mein usne sirf baatcheet se hi 30,000 yoddhaon se Dilli ko bachaya."
  Speak to the viewer as "tum". Scene 1 is max 10 words; scene 2 may be up to 20 words because of the signature line.
- SCENE 1 IS THE HOOK and decides if people swipe away (data: almost half of viewers leave in the FIRST SECOND). Its very first words must be the single most shocking or unbelievable fact, number or question (not "aaj main aapko...", no greeting, no "kya aap jaante hain", no channel name, no slow setup). Start in the middle of the action. Example style: "Is aadmi ne bina kisi machine ke poora Tibet naap diya - sirf kadam gin kar."
- Scene 2 = the signature line, then immediately a question or stakes that make people stay ("Par ek problem thi..." style).
- The scene 1 "image_prompt" must be the most dramatic, striking picture of the whole story (the shocking moment itself), because it is the first thing people see.
- Halfway through (scene 4) put a TWIST line that resets attention, e.g. "Lekin asli kahani toh ab shuru hoti hai..." followed by the most surprising part. Scenes 3-5 stay very short and fast.
- The LAST scene gives a reason to subscribe for the daily series, e.g. "Roz ek bhoola hua itihaas - kal ki kahani aur bhi shocking hai, subscribe karo!" (max 18 words; this scene only may have two sentences). Never say "follow".
- "hook_text" = 3-6 words in Roman Hinglish, shown in BIG letters on screen from second 0 (e.g. "BINA GPS POORA TIBET NAAPA"). It must make people curious; no names they wouldn't know.
- "caption" = the SAME sentence written in Roman letters as Hindi/Hinglish (transliteration, e.g. "Yeh kahani bahut purani hai"), NEVER an English translation. Max 12 words, with one key word in ALL CAPS.
- "delivery" = how the line is spoken: "calm", "excited" (surprising or triumphant), or "dramatic" (tense, mysterious, sad). Mix them, with the hook "excited" or "dramatic".
- "image_prompt" per scene = English, 25-40 words, ONE clear picture that illustrates that scene (setting, objects, action, lighting). Accurate to the article. Never show a recognisable real person's face; use distant figures, silhouettes, hands, objects or buildings instead. No text in the picture. "hero" = always false. Do not show any boy, child or cartoon character as the main subject; show places, objects, hands, buildings, landscapes and distant silhouettes instead.
- "title" under 45 characters and must START with the full name of the main person, place or event exactly as people would search it (e.g. "Pandit Nain Singh Rawat: ..."), then a short curiosity phrase in Roman Hinglish that the story really answers (no claim the article does not support).
- "title_hindi" = the same name in Devanagari + "का इतिहास" or "की कहानी" or "का रहस्य" (whichever fits the story), max 22 characters, e.g. "नैन सिंह रावत की कहानी", "रानी की वाव का इतिहास". Hindi viewers search history this way.
- "description" = 3-4 short sentences in Roman Hinglish. Sentence 1 repeats the full name and says what the story is, with words people search (e.g. "Rani ki Vav ka itihaas Hindi mein: ..."); then the most surprising facts; then one question for the comments.
- "hashtags" = 4 items: one with the subject's name (e.g. #RaniKiVav), then #itihas, #historyinhindi, and one for the place, era or kind of story (e.g. #MughalHistory, #Gujarat, #AncientHistory). No #Shorts (added later).
- "tags" = 10-12 lowercase search keywords people really type: first the full name, then "<name> history in hindi", "<name> ki kahani" or "<name> ka itihas", the name in Devanagari, then the place, era and kind of story (Hinglish + English).
- "facts" = list of the factual claims you used, each short, so a human can check them against the article.

Return only JSON: {"title":"","title_hindi":"","hook_text":"","description":"","hashtags":[],"tags":[],"facts":[],"scenes":[{"hindi":"","caption":"","delivery":"calm","image_prompt":"","hero":false}]}"""


def wiki_extract(title, search=True):
    r = requests.get(WIKI, headers=UA, timeout=30, params={
        "action": "query", "prop": "extracts|info", "explaintext": 1, "exsectionformat": "plain", "redirects": 1,
        "titles": title, "format": "json", "inprop": "url"})
    p = next(iter(r.json()["query"]["pages"].values()))
    if "missing" in p or len(p.get("extract", "")) < 800:
        if not search:
            return None
        try:   # the AI often gives a slightly different page name: search Wikipedia for the closest page
            hits = requests.get(WIKI, headers=UA, timeout=30, params={
                "action": "query", "list": "search", "srsearch": title, "srlimit": 1, "format": "json"}).json()
            best = hits["query"]["search"][0]["title"]
        except Exception:
            return None
        return wiki_extract(best, search=False) if best != title else None
    return {"title": p["title"], "url": p["fullurl"], "text": p["extract"][:7000]}


FORCED_TOPIC = ""   # set by: python hstudio.py game "Birsa Munda"


def pick_topic(state):
    if FORCED_TOPIC:
        art = wiki_extract(FORCED_TOPIC)
        if art:
            return art
        print("No Wikipedia page found for", FORCED_TOPIC, "- picking a topic as usual.")
    world_day = len(state.get("used", [])) % 3 == 2      # 2 of every 3 videos India, 1 world
    focus = ("TODAY: a WORLD story from outside India (different countries each time; a story with an Indian connection is a bonus)."
             if world_day else
             "TODAY: an INDIAN story - an unknown or forgotten Indian hero, ruler, warrior, explorer, scientist, temple, fort or event "
             "with a dramatic angle (viewers loved 'Malik Ambar: Gulam Jisne Mughal Hilaye' and 'Nain Singh Rawat: The Secret Pundit Explorer').")
    if EXPLAIN_STYLE and explainhud:
        focus = ("TODAY: an ENGINEERING / SCIENCE 'how or why was it built like this' story - a fort, stepwell, temple, dam, bridge, "
                 "weapon, metal, tool or ancient invention whose design has a clever reason (e.g. why forts were built on hills, how "
                 "stepwells stayed cool, why the Iron Pillar of Delhi does not rust, how Damascus steel was made). "
                 + ("Outside India this time." if world_day else "From India."))
    print("Topic focus:", ("explainer, " if EXPLAIN_STYLE else "") + ("world" if world_day else "India"), flush=True)
    prompt = (TOPIC_PROMPT.replace("@FOCUS@", focus).replace("@CHANNEL@", CHANNEL)
              .replace("@NEWS@", "\n".join("- " + h for h in history_headlines()) or "(none)")
              .replace("@TRENDING@", "\n".join("- " + t for t in trending_titles()) or "(none)")
              .replace("@USED@", ", ".join(state["used"][-60:]) or "(none)"))
    for attempt in range(3):
        got = llm_json(prompt, 0.9 + 0.1 * attempt)
        topics = got.get("topics", []) if isinstance(got, dict) else got   # the AI sometimes sends a plain list
        for t in topics or []:
            name = (t if isinstance(t, str) else (t.get("wiki") or t.get("title") or t.get("name") or "")) if t else ""
            try:
                art = wiki_extract(name) if name else None
            except Exception as e:
                print("  Wikipedia lookup failed:", type(e).__name__)
                art = None
            if art and art["title"] not in state["used"]:
                return art
        print(f"  none of the {len(topics)} suggested topics had a usable Wikipedia page - asking again ...", flush=True)
    raise SystemExit("No usable topic found today. Run it again.")


ENG = {"the", "of", "and", "was", "were", "is", "are", "in", "to", "for", "with", "that", "this", "from", "his", "her", "their",
       "it", "as", "by", "on", "at", "an", "had", "has", "have", "be", "been", "which", "who", "when", "where", "after", "before"}
HIN = {"hai", "hain", "tha", "thi", "the", "ke", "ki", "ka", "ko", "mein", "men", "se", "aur", "par", "ne", "ho", "kya", "nahi", "yeh", "ye",
       "woh", "wo", "bhi", "toh", "to", "kab", "kaise", "jab", "tab", "ek", "hum", "aap", "main", "tum", "yahan", "wahan", "kar", "karke", "gaya", "gayi"}


def looks_english(caption):
    w = [x.strip(".,!?-\"'").lower() for x in caption.split()]
    eng = sum(x in ENG for x in w)
    hin = sum(x in HIN for x in w)
    return eng >= 2 and eng > hin


_CONS = {"क":"k","ख":"kh","ग":"g","घ":"gh","ङ":"n","च":"ch","छ":"chh","ज":"j","झ":"jh","ञ":"n","ट":"t","ठ":"th","ड":"d","ढ":"dh",
         "ण":"n","त":"t","थ":"th","द":"d","ध":"dh","न":"n","प":"p","फ":"f","ब":"b","भ":"bh","म":"m","य":"y","र":"r","ल":"l","व":"v",
         "श":"sh","ष":"sh","स":"s","ह":"h","क़":"q","ख़":"kh","ग़":"g","ज़":"z","ड़":"d","ढ़":"dh","फ़":"f"}
_VOW = {"अ":"a","आ":"aa","इ":"i","ई":"ee","उ":"u","ऊ":"oo","ए":"e","ऐ":"ai","ओ":"o","औ":"au","ऋ":"ri","ऑ":"o"}
_MAT = {"ा":"aa","ि":"i","ी":"ee","ु":"u","ू":"oo","े":"e","ै":"ai","ो":"o","ौ":"au","ृ":"ri","ॉ":"o"}


def devanagari_to_roman(text):
    """Offline fallback: spell Hindi words in Roman letters (approximate, drops the final 'a')."""
    out = []
    for word in text.split():
        r, i, n = "", 0, len(word)
        while i < n:
            ch = word[i]
            if i + 1 < n and word[i + 1] == "\u093c" and ch + "\u093c" in _CONS:
                ch, i = ch + "\u093c", i + 1
            if ch in _CONS:
                r += _CONS[ch]
                nxt = word[i + 1] if i + 1 < n else ""
                if nxt in _MAT:
                    r += _MAT[nxt]; i += 1
                elif nxt == "\u094d":
                    i += 1
                elif nxt and nxt not in "ंँः":
                    r += "a"
                elif nxt and nxt in "ंँः":
                    r += "a"
            elif ch in _VOW:
                r += _VOW[ch]
            elif ch in "ंँ":
                r += "n"
            elif ch == "ः":
                r += "h"
            elif ch.isascii():
                r += ch
            i += 1
        out.append(r)
    return " ".join(out)


def has_devanagari(t):
    return any("\u0900" <= c <= "\u097f" for c in t)


def romanize(scenes):
    """Make every caption a Roman-letter Hinglish version of the spoken Hindi line (never an English translation)."""
    items = [{"i": i, "hindi": sc["hindi"]} for i, sc in enumerate(scenes)]
    prompt = ("Write each Hindi sentence below in Roman letters exactly as it is spoken (Hinglish transliteration, same words, "
              "NOT an English translation). Keep English loanwords/names in normal Roman spelling. Max 12 words each, and put ONE "
              "important word in ALL CAPS.\nReturn only JSON: {\"captions\":[{\"i\":0,\"caption\":\"\"}]}\n\n" + json.dumps(items, ensure_ascii=False))
    done = set()
    for _ in range(3):
        try:
            res = {int(c["i"]): c["caption"].strip() for c in llm_json(prompt, 0.2).get("captions", []) if c.get("caption")}
            for i, sc in enumerate(scenes):
                if i in res and not has_devanagari(res[i]) and not looks_english(res[i]):
                    sc["caption"] = res[i]
                    done.add(i)
            if len(done) == len(scenes):
                return scenes
        except Exception as e:
            print("Caption pass failed:", str(e).split("?key=")[0][:200])
        time.sleep(2)
    for i, sc in enumerate(scenes):  # anything still not Roman-Hinglish: spell it offline, never show English
        if i not in done and has_devanagari(sc["hindi"]):
            words = devanagari_to_roman(sc["hindi"]).split()
            if words:
                k = max(range(len(words)), key=lambda j: len(words[j]))
                words[k] = words[k].upper()
            sc["caption"] = " ".join(words[:14])
            print(f"  caption {i + 1}: used offline spelling")
    return scenes


OPENER = re.compile(r"^\s*(itihaa?s ki ek aur kahani[^.!?…]*(\.\.\.|…|[.!?,])\s*|इतिहास की एक और कहानी[^.!?…।]*(\.\.\.|…|[.!?,।])\s*)", re.I)


def hook_first(scenes):
    """Viewers leave in the first second: the signature line must never be scene 1's opening words."""
    if len(scenes) < 2:
        return
    s0 = scenes[0]
    if OPENER.match(s0.get("caption", "")) or OPENER.match(s0.get("hindi", "")):
        for k in ("caption", "hindi"):
            rest = OPENER.sub("", s0.get(k, ""), count=1).strip()
            if rest:
                s0[k] = rest[:1].upper() + rest[1:]
        print("Moved the signature line out of the first second.", flush=True)


def write_script(art):
    prompt = (SCRIPT_PROMPT.replace("@CHANNEL@", CHANNEL).replace("@TITLE@", art["title"])
              .replace("@ARTICLE@", art["text"]).replace("@N@", str(SCENES)))
    if WORLD_STYLE and world3d:
        prompt += world3d.PROMPT
    elif EXPLAIN_STYLE and explainhud:
        prompt += EXPLAIN_PROMPT
    elif GAME_STYLE and gamehud:
        prompt += GAME_PROMPT
    for _ in range(3):
        try:
            d = llm_json(prompt)
            sc = d.get("scenes") or []
            if len(sc) >= 6 and all(s.get("hindi") and s.get("caption") for s in sc) and d.get("title"):
                d["hashtags"] = [h if h.startswith("#") else "#" + h for h in d.get("hashtags", [])]
                d["scenes"] = romanize(d["scenes"])
                hook_first(d["scenes"])
                return d
        except Exception as e:
            print("Script attempt failed:", str(e).split("?key=")[0][:300])
        time.sleep(3)
    raise SystemExit("Could not get a valid script from the AI.")


# ------------------------------------------------------------------ 2. pictures (Wikimedia, free licences only)
OK_LICENCE = re.compile(r"public domain|^pd|cc0|cc by", re.I)
BAD_NAME = re.compile(r"icon|logo|flag|symbol|commons-|wiki|stub|map|locator|signature|\.svg|\.gif|\.tif", re.I)


def wiki_images(title, work, limit=6):
    """Download up to `limit` freely licensed pictures from the article. Returns [(path, credit)]."""
    try:
        r = requests.get(WIKI, headers=UA, timeout=30, params={
            "action": "query", "generator": "images", "gimlimit": 50, "titles": title, "redirects": 1,
            "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": 1400, "format": "json"})
        pages = list(r.json().get("query", {}).get("pages", {}).values())
    except Exception:
        return []
    got = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = meta.get("LicenseShortName", {}).get("value", "")
        if (info.get("mime") not in ("image/jpeg", "image/png") or BAD_NAME.search(p.get("title", ""))
                or not OK_LICENCE.search(lic) or info.get("width", 0) < 600 or not info.get("thumburl")):
            continue
        artist = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()[:60] or "Unknown"
        got.append((info["thumburl"], f'"{p["title"].replace("File:", "")[:50]}" by {artist} ({lic}), via Wikimedia Commons'))
    random.shuffle(got)
    out = []
    for i, (url, credit) in enumerate(got[:limit]):
        try:
            img = requests.get(url, headers=UA, timeout=60)
            img.raise_for_status()
            path = work / f"img{i}.jpg"
            path.write_bytes(img.content)
            Image.open(path).convert("RGB").save(path, quality=92)
            out.append((path, credit))
        except Exception:
            continue
    return out


STYLE = ("warm painterly storybook illustration, semi-3D anime-inspired, rich golden-hour lighting, soft glowing atmosphere, "
         "detailed environment, cinematic composition, no text, no letters, no watermark")
HERO = "Arjun, the boy from the reference image (shaggy dark hair, grey-blue shirt, red suspender straps)"
HERO_REF = ROOT / "assets" / "character" / "hero.png"
HERO_REFS = []     # optional: several reference pictures (one per character in the scene); used instead of HERO_REF
USE_HERO = os.getenv("HERO", "off").lower() == "on"   # the boy character is off unless HERO=on in .env
_cf_dead = False


def cf_ready():
    return bool(os.getenv("CF_ACCOUNT_ID") and os.getenv("CF_API_TOKEN"))


def cf_image(prompt, path, hero=False, w=960, h=864):
    """One picture from Cloudflare Workers AI (FLUX.2 klein 4B, free daily allowance). Returns True on success."""
    global _cf_dead
    if _cf_dead or not cf_ready():
        return False
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID'].strip()}"
           "/ai/run/@cf/black-forest-labs/flux-2-klein-4b")
    look = explainhud.STYLE if (EXPLAIN_STYLE and explainhud) else STYLE
    text = (HERO + ", " if hero else "") + prompt.strip().rstrip(".") + ". " + look + (", tall vertical 9:16 composition" if h > w else "")
    fields = {"prompt": text, "width": str(w), "height": str(h)}
    refs = [Path(x) for x in (HERO_REFS or [HERO_REF]) if Path(x).exists()] if hero else []
    for attempt in range(3):
        if attempt:
            time.sleep(4)
        try:
            files = {k: (None, v) for k, v in fields.items()}
            handles = []
            for k, ref in enumerate(refs[:4]):
                fh = open(ref, "rb")
                handles.append(fh)
                files[f"input_image_{k}"] = (f"ref{k}.png", fh, "image/png")
            try:
                r = requests.post(url, headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"].strip()}, files=files, timeout=120)
            finally:
                for fh in handles:
                    fh.close()
            if r.status_code == 400 and len(refs) > 1 and "flagged" not in r.text.lower():
                print("  several reference pictures not accepted - using one")
                refs = refs[:1]
                continue
        except requests.exceptions.RequestException as e:
            print("  picture request failed:", type(e).__name__)
            continue
        if r.status_code in (401, 403):
            print("  Cloudflare rejected the token / account id. Check CF_ACCOUNT_ID and CF_API_TOKEN in .env")
            _cf_dead = True
            return False
        if r.status_code == 429 or (r.status_code >= 400 and "limit" in r.text.lower()):
            print("  Cloudflare free daily allowance used up - using fallback pictures for the rest.")
            _cf_dead = True
            return False
        if r.status_code >= 400:
            print("  picture error", r.status_code, r.text[:150])
            continue
        try:
            if "application/json" in r.headers.get("content-type", ""):
                import base64
                j = r.json()
                data = base64.b64decode((j.get("result") or j)["image"])
            else:
                data = r.content
            path.write_bytes(data)
            Image.open(path).convert("RGB").save(path, quality=93)
            return True
        except Exception as e:
            print("  could not read picture:", str(e)[:100])
    return False


PALETTES = [((255, 196, 120), (255, 240, 200)), ((170, 215, 235), (235, 245, 235)), ((120, 90, 150), (230, 200, 220)),
            ((110, 160, 120), (225, 240, 200)), ((200, 110, 90), (250, 220, 190))]


def placeholder_card(label, i, size=None):
    c0, c1 = PALETTES[i % len(PALETTES)]
    pw, ph = size or (C.PW, C.PH)
    im = C.vgrad(pw, ph, c0, c1)
    d = ImageDraw.Draw(im)
    d.ellipse([560, 90, 760, 290], fill=(255, 255, 255, 0) and (255, 246, 190))
    f = C.font(64)
    words, lines, cur = label.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= 800:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    y = ph // 2 - 40 * len(lines)
    for ln in lines:
        d.text((pw // 2, y), ln, font=f, fill=(70, 40, 30), anchor="mm", stroke_width=2, stroke_fill=(255, 255, 255))
        y += 80
    return im


def cover(path, size=None):
    tw, th = size or (C.PW, C.PH)
    im = Image.open(path).convert("RGB")
    s = max(tw / im.width, th / im.height)
    im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
    l, t = (im.width - tw) // 2, (im.height - th) // 2
    return im.crop((l, t, l + tw, t + th))


# ------------------------------------------------------------------ 3. voice
DELIVERY = {"calm": ("-3%", "+0Hz"), "excited": ("+7%", "+3Hz"), "dramatic": ("-9%", "-4Hz")}


PRONOUNCE_DEFAULT = {  # spoken-form fixes: left side as the AI writes it -> right side as the voice should read it
    "ton": "टन", "tons": "टन", "tonne": "टन", "टन्": "टन", "dhamake": "धमाके", "dhamaka": "धमाका",
    "goonj": "गूँज", "गूंज": "गूँज", "गूंजा": "गूँजा", "गूंजी": "गूँजी", "गूंजे": "गूँजे",
}


def pronounce_map():
    m = dict(PRONOUNCE_DEFAULT)
    p = ROOT / "pronounce.txt"      # your own fixes: one per line,  word = how it should be written
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                a, b = line.split("=", 1)
                if a.strip() and b.strip():
                    m[a.strip().lower()] = b.strip()
    return m


def fix_pronunciation(text):
    m = pronounce_map()
    def rep(mo):
        return m.get(mo.group(0).lower(), mo.group(0))
    return re.sub(r"[A-Za-z]+|[\u0900-\u097f]+", rep, text)


async def _tts(text, path, delivery="calm", voice=None):
    import edge_tts
    text = fix_pronunciation(text)
    rate, pitch = DELIVERY.get(delivery, DELIVERY["calm"])
    await edge_tts.Communicate(text, voice or VOICE, rate=rate, pitch=pitch).save(str(path))



def voice_key():
    """Paid key used ONLY for the voice: GEMINI_VOICE_KEY in .env, or Desktop\\voice_key.txt (shared by all studios).
    Falls back to the normal free key."""
    k = os.getenv("GEMINI_VOICE_KEY", "").strip().strip('"')
    if not k:
        desk = Path(__file__).resolve().parent.parent
        f = next((x for x in (desk / "voice_key.txt", desk / "voice_key.txt.txt") if x.exists()), None)
        if f:
            k = f.read_text(encoding="utf-8-sig").strip().split()[0] if f.read_text(encoding="utf-8-sig").strip() else ""
            if "=" in k:
                k = k.split("=", 1)[1]
    return k or os.getenv("GEMINI_API_KEY", "").strip().strip('"')


GEMINI_TTS_MODELS = [m for m in [os.getenv("GEMINI_TTS_MODEL", "").strip(), "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts"] if m]
def _gta_voice():
    """Use exactly the same narrator voice as the gaming channel (its .env), so both channels sound alike."""
    try:
        from dotenv import dotenv_values
        v = dotenv_values(ROOT.parent / "gta6-studio" / ".env").get("GEMINI_VOICE")
        return (v or "").strip().strip('"') or None
    except Exception:
        return None


GEMINI_VOICE = os.getenv("HISTORY_GEMINI_VOICE") or _gta_voice() or "Orus"   # try Charon, Orus, Fenrir, Puck, Kore ... in .env
_gem_tts_dead = False


def gemini_tts(text, path, style):
    """Human-sounding Hindi voice from the Gemini API (uses your existing GEMINI_API_KEY). Returns True on success."""
    global _gem_tts_dead
    if _gem_tts_dead or not voice_key():
        return False
    import base64
    style = re.sub(r"\s*Read only the text after this line\.?", "", style).rstrip(" .:")
    prompt = f"{style}. Speak ONLY the words inside the quotes, nothing else:\n\"{text}\""
    words = max(1, len(text.split()))
    max_secs = words / 1.4 + 2.5     # longer than this = it also read the instructions aloud
    too_long = 0
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": GEMINI_VOICE}}}}}
    for model in GEMINI_TTS_MODELS:
        for attempt in range(3):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": voice_key(), "Content-Type": "application/json"},
                                  json=body, timeout=120)
            except requests.exceptions.RequestException as e:
                print("  gemini voice request failed:", type(e).__name__)
                time.sleep(5)
                continue
            if r.status_code == 429:
                if re.search(r"per.?day", r.text, re.I):   # today's free voice allowance is used up: stop asking
                    print("  gemini voice: daily free limit reached", flush=True)
                    break
                print("  gemini voice: busy/limit, waiting ...", flush=True)
                time.sleep(20)
                continue
            if r.status_code in (400, 403, 404):
                print("  gemini voice model not usable:", model, r.status_code)
                break
            if r.status_code >= 400:
                time.sleep(5)
                continue
            try:
                part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
                pcm = base64.b64decode(part["data"])
                if len(pcm) < 8000:
                    continue
                if len(pcm) / 48000 > max_secs:    # spoke the instructions too - ask again
                    too_long += 1
                    print(f"  voice too long ({len(pcm)/48000:.0f}s for {words} words) - retrying", flush=True)
                    continue
                p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "pipe:0",
                                    "-codec:a", "libmp3lame", "-q:a", "3", str(path)], input=pcm, capture_output=True)
                if p.returncode == 0 and Path(path).exists() and Path(path).stat().st_size > 1000:
                    return True
            except Exception as e:
                print("  gemini voice unreadable:", str(e)[:80])
    if too_long:
        print("  Gemini kept reading the instructions - standard voice for this part only.")
        return False
    _gem_tts_dead = True
    print("  Gemini voice not available - using the standard voice instead.")
    return False


GEMINI_STYLES = {
    # same presenter accent as the gaming channel, telling a true history story
    "calm": "Narrate this in natural spoken Hindi like an excited Indian news presenter revealing a true history story: lively, confident, clear, quick pace, with real emotion. Read only the text after this line.",
    "excited": "Narrate this in natural spoken Hindi like an excited Indian news presenter revealing a true history story: lively, confident, clear, quick pace, with real emotion. Read only the text after this line.",
    "dramatic": "Narrate this in natural spoken Hindi like an Indian news presenter revealing a shocking true history story: confident, clear, a little slower on the key words, with real emotion. Read only the text after this line.",
}


def make_voice(text, path, delivery="calm"):
    if os.getenv("VOICE_ENGINE", "gemini").lower() == "gemini":
        d = "calm" if os.getenv("VOICE_STYLE", "calm").lower() == "calm" else delivery
        if gemini_tts(fix_pronunciation(text), path, GEMINI_STYLES.get(d, GEMINI_STYLES["calm"])):
            return
    if os.getenv("VOICE_STYLE", "calm").lower() == "calm":
        delivery = "calm"
    last = None
    for attempt in range(6):   # the free voice service sometimes drops the connection - wait and retry
        try:
            asyncio.run(_tts(text, path, delivery))
            if Path(path).exists() and Path(path).stat().st_size > 1000:
                return
        except Exception as e:
            last = e
            print(f"  voice retry {attempt + 1}/6 ({type(e).__name__})", flush=True)
        time.sleep(4 + attempt * 5)
    raise last or RuntimeError("voice failed")


def tone_voice(text, path):
    """Offline test voice: a pulsing tone as long as the sentence would take."""
    d = max(1.6, len(text.split()) * 0.38)
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=140:duration={d:.2f}",
         "-af", "tremolo=f=5:d=0.95,volume=0.6", str(path)])


def envelope(wav_path, fps):
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    step = sr // fps
    out = [math.sqrt(sum(x * x for x in a[i:i + step]) / step) for i in range(0, len(a) - step, step)]
    ref = sorted(out)[int(len(out) * 0.95)] or 1
    sm, prev = [], 0.0
    for v in out:
        prev = 0.55 * min(1.0, v / ref) + 0.45 * prev
        sm.append(prev)
    return sm


# ------------------------------------------------------------------ 4. video
_GRAD = None


def caption_layer(words, active):
    """Bottom gradient + caption with the spoken word highlighted (karaoke style)."""
    global _GRAD
    if _GRAD is None:
        g = Image.new("RGBA", (C.PW, C.PH), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for y in range(C.PH - 300, C.PH):
            gd.line([(0, y), (C.PW, y)], fill=(0, 0, 0, int(200 * ((y - (C.PH - 300)) / 300))))
        _GRAD = g
    ov = _GRAD.copy()
    d = ImageDraw.Draw(ov)
    f = C.font(46)
    sp = d.textlength(" ", font=f)
    lines, cur = [], []
    for i, w in enumerate(words):
        trial = cur + [(i, w)]
        if sum(d.textlength(x, font=f) for _, x in trial) + sp * (len(trial) - 1) <= C.PW - 90:
            cur = trial
        else:
            lines.append(cur)
            cur = [(i, w)]
    lines.append(cur)
    lh = 64
    y0 = C.PH - 42 - lh * len(lines)
    for li, ln in enumerate(lines):
        total = sum(d.textlength(x, font=f) for _, x in ln) + sp * (len(ln) - 1)
        x = (C.PW - total) / 2
        for i, w in ln:
            wl = d.textlength(w, font=f)
            key = len(w) > 1 and w.isupper()
            if i == active:
                d.rounded_rectangle([x - 10, y0 + li * lh - 4, x + wl + 10, y0 + li * lh + 56], 16, fill=(255, 205, 0))
                d.text((x, y0 + li * lh), w, font=f, fill=(40, 25, 10))
            else:
                d.text((x, y0 + li * lh), w, font=f, fill=(255, 170, 60) if key else (255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0))
            x += wl + sp
    return ov


def word_index(words, lt, dur):
    """Which caption word is being spoken at time lt (spread over the speech part of the scene by word length)."""
    t0, t1 = 0.12, max(0.5, dur - 0.45)
    wt = [len(w) + 2 for w in words]
    pos = (lt - t0) / (t1 - t0) * sum(wt)
    acc = 0
    for i, w in enumerate(wt):
        acc += w
        if pos < acc:
            return i if pos >= 0 else -1
    return len(words) - 1


def steam(fr, t):
    for k, cx in enumerate((360, 720)):
        lay = Image.new("RGBA", (100, 60), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for j in range(3):
            pts = [(28 + j * 20 + 6 * math.sin(t * 2.2 + k + j + yy / 9), 58 - yy) for yy in range(0, 56, 5)]
            d.line(pts, fill=(255, 255, 255, 120), width=4)
        fr.alpha_composite(lay, (cx - 50, 1520))


BUBBLE = {"shock": ("!?", 74, (210, 40, 40)), "laugh": ("HA HA", 50, (230, 120, 20)), "think": ("hmm?", 54, (60, 90, 190))}


def build_video_table(scenes, work, out, cards):
    durs, wavs = [], []
    for i in range(len(scenes)):
        d = media_duration(work / f"v{i}.mp3") + 0.35
        durs.append(d)
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / f"v{i}.mp3"), "-af", "apad", "-t", f"{d:.3f}",
             "-ar", "22050", "-ac", "1", str(work / f"s{i}.wav")])
        wavs.append(work / f"s{i}.wav")
    lst = work / "wavs.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in wavs), encoding="utf-8")
    voice = work / "voice.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(voice)])
    env = envelope(voice, FPS)
    starts = [sum(durs[:i]) for i in range(len(durs))]
    total = sum(durs)
    moods = [(s.get("mood") or ("shock" if s.get("react") else "none")) for s in scenes]
    mood_events = [(starts[i] + 0.8, m) for i, m in enumerate(moods) if m in ("shock", "laugh", "think")]
    gest = [starts[i] + 0.5 for i in range(len(scenes)) if i in (0, len(scenes) - 1) or moods[i] != "none"]
    words = [s["caption"].split() for s in scenes]

    from PIL import ImageFilter
    bg = C.make_bg().convert("RGBA")
    tbl = C.make_table()
    mask = Image.new("L", (C.PW, C.PH), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, C.PW - 1, C.PH - 1], 40, fill=255)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([58, 128, 1038, 1018], 44, fill=(0, 0, 0, 90))
    bg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14)))
    ImageDraw.Draw(bg).text((W // 2, 58), CHANNEL.upper(), font=C.font(54), fill=(110, 60, 30), anchor="mm")
    frame_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(frame_img).rounded_rectangle([34, 110, 1046, 1000], 52, outline=(98, 60, 34), width=14)

    silent = work / "silent.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                           "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    n = int(total * FPS)
    print(f"Rendering {n} frames (about {max(1, n // 25)} seconds). Please keep this window open ...")
    cap_key, cap_img, scroll = None, None, 0.0
    for f in range(n):
        if f % 60 == 0:
            print(f"  frame {f}/{n}", flush=True)
        t = f / FPS
        i = max(k for k in range(len(starts)) if starts[k] <= t)
        lt = t - starts[i]
        rem = durs[i] - lt
        img = C.kb(cards[i], min(1.0, lt / durs[i]), i)
        if rem < 0.35 and i + 1 < len(cards):  # slide-in transition
            e = 1 - rem / 0.35
            sh = int(e * e * (3 - 2 * e) * C.PW)
            canvas = Image.new("RGB", (C.PW, C.PH))
            canvas.paste(img, (-sh, 0))
            canvas.paste(C.kb(cards[i + 1], 0, i + 1), (C.PW - sh, 0))
            img = canvas
        wi = word_index(words[i], lt, durs[i])
        if (i, wi) != cap_key:
            cap_key, cap_img = (i, wi), caption_layer(words[i], wi)
        img = img.convert("RGBA")
        img.alpha_composite(cap_img)
        fr = bg.copy()
        fr.paste(img.convert("RGB"), (50, 110), mask)
        fr.alpha_composite(frame_img)

        m = env[min(f, len(env) - 1)]
        gp = C.pulse(t, gest)
        look = (0, 8) if lt < 0.6 else (6, 1)
        dd = C.dada(m, C.blink_at(t, 0.0), 3 * math.sin(t * 2.2) + 3 * m, t, g=gp, look=look, brow=max(gp, 0.5 * m),
                    hx=3 * math.sin(t * 0.9) + 2 * m * math.sin(t * 7), mw=0.85 + 0.3 * abs(math.sin(t * 9)))
        mood, r = C.mood_at(t, mood_events)
        if not (mood != "idle" and r > 0.5):
            scroll += 1.6 / FPS
        gk = t % 5.3
        gl = math.sin(math.pi * gk) ** 0.7 if gk < 1.0 and mood == "idle" else 0.0
        ch = C.chintu(C.blink_at(t, 1.3), 2 * math.sin(t * 1.9 + 1), mood, r, scroll, gl, t)
        fr.alpha_composite(dd, (0, 980))
        fr.alpha_composite(ch, (540, 980))
        fr.alpha_composite(tbl, (0, 1580))
        steam(fr, t)
        if mood != "idle" and r > 0.6:
            txt, size, col = BUBBLE[mood]
            b = ImageDraw.Draw(fr)
            b.rounded_rectangle([700, 1010, 930, 1110], 30, fill=(255, 255, 255), outline=(60, 60, 60), width=4)
            b.polygon([(780, 1108), (820, 1108), (800, 1150)], fill=(255, 255, 255))
            b.text((815, 1060), txt, font=C.font(size), fill=col, anchor="mm")
        rgb = fr.convert("RGB")
        z = 1 + 0.04 * max(r if mood != "idle" else 0, 0.7 * gp)  # gentle camera push-in on big moments
        if z > 1.002:
            big = rgb.resize((int(W * z), int(H * z)), Image.BILINEAR)
            left = (big.width - W) // 2
            top = max(0, min(big.height - H, int(450 * (z - 1))))
            rgb = big.crop((left, top, left + W, top + H))
        ff.stdin.write(rgb.tobytes())
    ff.stdin.close()
    ff.wait()

    print("Adding sound and finishing ...")
    tracks = [p for p in MUSIC.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a"}] if MUSIC.exists() else []
    if tracks:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-stream_loop", "-1", "-i",
             str(random.choice(tracks)), "-filter_complex", "[2:a]volume=0.08[m];[1:a][m]amix=inputs=2:duration=first[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(out)])
    else:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-c:v", "copy", "-c:a", "aac",
             "-b:a", "160k", "-shortest", str(out)])
    return out


# ------------------------------------------------------------------ 4b. full-screen cinematic layout (no characters)
FW, FH = 1080, 1920
SRC_W, SRC_H = 1296, 2304
KBS = [(1.00, 1.15, (0.5, 0.6), (0.5, 0.4)), (1.15, 1.00, (0.5, 0.5), (0.5, 0.5)), (1.06, 1.17, (0.25, 0.5), (0.75, 0.5)),
       (1.06, 1.17, (0.75, 0.5), (0.25, 0.5)), (1.0, 1.14, (0.5, 0.35), (0.5, 0.65))]


def kb_full(src, p, i, t):
    z0, z1, c0, c1 = KBS[i % len(KBS)]
    e = p * p * (3 - 2 * p)
    z = z0 + (z1 - z0) * e
    cw, ch = src.width / z, src.height / z
    fx = c0[0] + (c1[0] - c0[0]) * e
    fy = c0[1] + (c1[1] - c0[1]) * e
    left = (src.width - cw) * fx + 5 * math.sin(t * 0.9)
    top = (src.height - ch) * fy + 5 * math.sin(t * 0.7 + 1)
    left = max(0, min(src.width - cw, left))
    top = max(0, min(src.height - ch, top))
    return src.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((FW, FH), Image.BILINEAR)


def make_shade():
    """Vignette + dark gradient behind the captions, made once."""
    g = Image.radial_gradient("L").resize((FW * 2, FH * 2), Image.BILINEAR).crop((FW // 2, FH // 2, FW // 2 + FW, FH // 2 + FH))
    vig = g.point(lambda v: max(0, int((v - 110) * 0.8)))
    sh = Image.new("RGBA", (FW, FH), (20, 10, 5, 0))
    sh.putalpha(vig)
    bot = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bot)
    for y in range(1000, FH):
        bd.line([(0, y), (FW, y)], fill=(0, 0, 0, int(190 * min(1.0, (y - 1000) / 520))))
    sh.alpha_composite(bot)
    return sh


def caption_full(words, active):
    f = C.font(68)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    sp = probe.textlength(" ", font=f)
    lines, cur = [], []
    for i, w in enumerate(words):
        trial = cur + [(i, w)]
        if sum(probe.textlength(x, font=f) for _, x in trial) + sp * (len(trial) - 1) <= FW - 150:
            cur = trial
        else:
            lines.append(cur)
            cur = [(i, w)]
    lines.append(cur)
    lh = 96
    ov = Image.new("RGBA", (FW, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for li, ln in enumerate(lines):
        total = sum(d.textlength(x, font=f) for _, x in ln) + sp * (len(ln) - 1)
        x = (FW - total) / 2
        y = li * lh + 10
        for i, w in ln:
            wl = d.textlength(w, font=f)
            if i == active:
                d.rounded_rectangle([x - 14, y - 2, x + wl + 14, y + 80], 20, fill=(255, 205, 0))
                d.text((x, y), w, font=f, fill=(35, 20, 8))
            else:
                key = len(w) > 1 and w.isupper()
                d.text((x, y), w, font=f, fill=(255, 170, 60) if key else (255, 255, 255), stroke_width=7, stroke_fill=(0, 0, 0))
            x += wl + sp
    return ov


def mix_audio(silent, voice, bed, out, music_file=None, sfx=None):
    """Master the voice, duck the music under it, finish the video."""
    mastered = silent.parent / "voice_m.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-af",
         "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=90:makeup=3,loudnorm=I=-15:TP=-1.5:LRA=7",
         "-ar", "44100", str(mastered)])
    music_in = ["-stream_loop", "-1", "-i", str(music_file)] if music_file else ["-i", str(bed)]
    if sfx:   # game sound effects sit between the voice and the music
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(mastered), *music_in, "-i", str(sfx), "-filter_complex",
             "[1:a]asplit[v1][v2];[2:a]aresample=44100,volume=0.30[m];[m][v2]sidechaincompress=threshold=0.03:ratio=9:attack=15:release=500[d];"
             "[3:a]aresample=44100,volume=0.55[x];[v1][d][x]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)])
        return
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(mastered), *music_in, "-filter_complex",
         "[1:a]asplit[v1][v2];[2:a]aresample=44100,volume=0.42[m];[m][v2]sidechaincompress=threshold=0.03:ratio=9:attack=15:release=500[d];"
         "[v1][d]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)])


HOOK_TEXT = ""
SERIES_NAME = os.getenv("SERIES_NAME", "Bhoola Hua Itihaas")
SERIES_NO = 0


def series_chip():
    f = C.font(44)
    t = f"{SERIES_NAME.upper()} #{SERIES_NO}"
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    w = int(probe.textlength(t, font=f)) + 50
    ov = Image.new("RGBA", (w, 74), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([0, 0, w - 1, 73], 20, fill=(120, 20, 30, 230))
    d.text((25, 10), t, font=f, fill=(255, 220, 120))
    return ov


def subscribe_card(font_fn):
    """Red SUBSCRIBE button + bell, shown during the last scene."""
    f = font_fn(64)
    ov = Image.new("RGBA", (1080, 190), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tw = d.textlength("SUBSCRIBE", font=f)
    bw = int(tw + 110)
    x0 = (1080 - bw - 170) // 2
    d.rounded_rectangle([x0, 30, x0 + bw, 160], 30, fill=(230, 20, 20))
    d.text((x0 + 55, 52), "SUBSCRIBE", font=f, fill=(255, 255, 255))
    cx, cy = x0 + bw + 100, 95          # bell icon
    d.ellipse([cx - 62, cy - 62, cx + 62, cy + 62], fill=(255, 255, 255))
    d.pieslice([cx - 32, cy - 40, cx + 32, cy + 24], 180, 360, fill=(30, 30, 30))
    d.rectangle([cx - 32, cy - 8, cx + 32, cy + 18], fill=(30, 30, 30))
    d.polygon([(cx - 42, cy + 26), (cx + 42, cy + 26), (cx + 32, cy + 14), (cx - 32, cy + 14)], fill=(30, 30, 30))
    d.ellipse([cx - 10, cy + 26, cx + 10, cy + 44], fill=(30, 30, 30))
    d.ellipse([cx - 6, cy - 50, cx + 6, cy - 38], fill=(30, 30, 30))
    return ov


def hook_banner(text):
    """Big curiosity line shown from the very first frame."""
    f = C.font(84)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if probe.textlength(t, font=f) <= FW - 170 or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    lh = 108
    ov = Image.new("RGBA", (FW, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for li, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        x, y = (FW - tw) / 2, 20 + li * lh
        d.rounded_rectangle([x - 26, y - 6, x + tw + 26, y + 96], 22, fill=(255, 205, 0))
        d.text((x, y), ln, font=f, fill=(30, 15, 5))
    return ov


GAME_INFO = {}   # hero_name / hero_sub / hero_bars from the script


def game_hud(scenes, durs):
    plan = []
    for k, sc in enumerate(scenes):
        g = dict(sc.get("game") or {})
        if g.get("kind") not in gamehud.KINDS:
            g["kind"] = "hero" if k == 0 else ("outro" if k == len(scenes) - 1 else "info")
        if k == 0:
            g["kind"] = "hero"
        if k == len(scenes) - 1:
            g["kind"] = "outro"
        for key in ("title", "title2", "boss", "stat", "from_place", "to_place", "name"):
            if g.get(key):
                g[key] = str(g[key]).upper()[:28]
        try:
            g["count"] = int(re.sub(r"[^0-9]", "", str(g["count"])))
        except Exception:
            g.pop("count", None)
        plan.append(g)
    hero = str(GAME_INFO.get("hero_name") or "HERO").upper()[:14]
    plan[0].setdefault("name", hero)
    if GAME_INFO.get("hero_sub"):
        plan[0]["sub"] = str(GAME_INFO["hero_sub"]).upper()[:26]
    bars = []
    for b in GAME_INFO.get("hero_bars") or []:
        try:
            bars.append([str(b[0]).upper()[:9], clampf(float(b[1]))])
        except Exception:
            pass
    if bars:
        plan[0]["bars"] = bars[:3]
    plan[0].pop("title", None)
    if len(plan) > 4:
        plan[3]["twist"] = True        # scene 4 carries the script's twist line
    return gamehud.GameHUD(plan, durs, hero)


def clampf(x):
    return max(0.05, min(1.0, x))


def build_video_full(scenes, work, out, cards):
    durs, wavs = [], []
    raw = [media_duration(work / f"v{i}.mp3") for i in range(len(scenes))]
    gap = 0.2
    speed = 1.0
    if sum(raw) + gap * len(raw) > MAX_SECONDS:   # too long: speak a little faster (max 15%)
        speed = min(1.15, (sum(raw) + gap * len(raw)) / MAX_SECONDS)
        print(f"Story is {sum(raw):.0f}s - speeding the voice up x{speed:.2f}")
    for i in range(len(scenes)):
        d = raw[i] / speed + gap
        durs.append(d)
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / f"v{i}.mp3"), "-af", f"atempo={speed:.3f},apad", "-t", f"{d:.3f}",
             "-ar", "22050", "-ac", "1", str(work / f"s{i}.wav")])
        wavs.append(work / f"s{i}.wav")
    lst = work / "wavs.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in wavs), encoding="utf-8")
    voice = work / "voice.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(voice)])
    starts = [sum(durs[:i]) for i in range(len(durs))]
    total = sum(durs)
    words = [s["caption"].split() for s in scenes]

    tracks = [p for p in MUSIC.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a"}] if MUSIC.exists() else []
    bed = work / "bed.wav"
    try:
        import music
        raga = music.make_bed(bed, total + 1, starts[1:], seed=random.randint(1, 10**6), style=os.getenv("MUSIC_STYLE", "ambient"))
        print("Background music: original", raga, "raga")
    except Exception as e:
        print("Could not generate music (run setup.bat to install numpy):", str(e)[:100])
        bed = None

    world = None
    if WORLD_STYLE and world3d:
        worlds = [sc["world"] for sc in scenes]
        world = world3d.Frames(world3d.render(worlds, durs, work, FPS))
        print("3D world style: on")
    shade = make_shade()
    srcs = [] if world else [c.resize((SRC_W, SRC_H), Image.LANCZOS) for c in cards]
    rnd = random.Random(5)
    dust = [(rnd.random() * FW, rnd.random() * FH, rnd.uniform(14, 40), rnd.uniform(2, 5), rnd.random() * 6.28) for _ in range(22)]

    silent = work / "silent.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{FW}x{FH}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           *(["-maxrate", "6M", "-bufsize", "12M"] if world else []),   # Telegram bots can send max 50 MB
                           "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    n = int(total * FPS)
    print(f"Rendering {n} frames (about {max(1, n // 20)} seconds). Please keep this window open ...")
    cap_key, cap_img = None, None
    hook_img = hook_banner(HOOK_TEXT) if HOOK_TEXT else None
    chip_img = series_chip() if SERIES_NO else None
    sub_img = subscribe_card(C.font)
    explain = EXPLAIN_STYLE and explainhud is not None and not world
    hud = game_hud(scenes, durs) if GAME_STYLE and gamehud and not explain and not world else None
    ehud = None
    if explain:
        plan = []
        for k, sc in enumerate(scenes):
            g = dict(sc.get("diagram") or {})
            if g.get("kind") not in explainhud.KINDS:
                g["kind"] = "none"
            plan.append(g)
        if plan and plan[0]["kind"] != "title":
            plan[0] = {"kind": "title", "title": HOOK_TEXT.title(), "sub": "Illustration"}
        ehud = explainhud.ExplainHUD(plan, durs)
        hook_img = None
        print("Explainer style: on")
    sfx_path = None
    if world:
        sfx_path = world3d.sfx_track(starts, worlds, total, work / "sfx.wav")
    if hud:
        sfx_path = gamehud.sfx_track(hud.sfx_events(), total, work / "sfx.wav")
        print("Game style: on")
    for f in range(n):
        if f % 60 == 0:
            print(f"  frame {f}/{n}", flush=True)
        t = f / FPS
        i = max(k for k in range(len(starts)) if starts[k] <= t)
        lt = t - starts[i]
        rem = durs[i] - lt
        img = world.next() if world else kb_full(srcs[i], min(1.0, lt / durs[i]), i, t)
        if rem < 0.3 and i + 1 < len(srcs):
            e = 1 - rem / 0.3
            img = Image.blend(img, kb_full(srcs[i + 1], 0.0, i + 1, t), e * e * (3 - 2 * e))
        fr = img.convert("RGBA")
        if not world:
            fr.alpha_composite(shade)
        lay = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        for (x, y, sp_, r, ph) in ([] if ehud or world else dust):
            yy = (y - t * sp_) % FH
            xx = x + 14 * math.sin(t * 0.6 + ph)
            ld.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 235, 190, 70))
        fr.alpha_composite(lay)
        if hud:
            fr = hud.apply(fr, i, lt)
        if ehud:
            fr = ehud.apply(fr, i, lt)
        wi = word_index(words[i], lt, durs[i])
        if world and cap_key != (i, wi):
            cap_key, cap_img = (i, wi), world3d.captions(words[i], wi)
        elif ehud and cap_key != (i, -1):
            cap_key, cap_img = (i, -1), explainhud.captions(words[i], -1)
        elif not ehud and (i, wi) != cap_key:
            cap_key, cap_img = (i, wi), caption_full(words[i], wi)
        pop = min(1.0, lt / 0.18)
        fr.alpha_composite(cap_img, (0, int((1540 if world else 1500) - cap_img.height + (1 - pop) * 24)))
        if hook_img is not None and t < durs[0] + 0.6:
            a = min(1.0, (durs[0] + 0.6 - t) / 0.4)
            hi = hook_img if a >= 1 else Image.blend(Image.new("RGBA", hook_img.size, (0, 0, 0, 0)), hook_img, a)
            fr.alpha_composite(hi, (0, 230))
        if i == len(scenes) - 1:
            pop2 = min(1.0, lt / 0.25)
            fr.alpha_composite(sub_img, (0, int(1560 + (1 - pop2) * 60)))
        if chip_img is not None:
            fr.alpha_composite(chip_img, ((FW - chip_img.width) // 2, 110))
        bar = ImageDraw.Draw(fr)
        bar.rounded_rectangle([60, 70, 60 + int((FW - 120) * t / total), 78], 4, fill=(255, 205, 0))
        if hud:
            if i == len(scenes) - 1:
                hud.press_start(fr, lt)
            fr = hud.glitch(fr, i, lt)
        ff.stdin.write(fr.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    if world:
        world.close()
    print("Mixing voice and music ...")
    mix_audio(silent, voice, bed, out, random.choice(tracks) if tracks else None, sfx_path) if (bed or tracks) else run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-c:v", "copy", "-c:a", "aac", "-shortest", str(out)])
    return out


LAYOUT = os.getenv("LAYOUT", "full").lower()  # "full" = full-screen pictures; "table" = Dada and Chintu scene


def build_video(scenes, work, out, cards):
    return (build_video_table if LAYOUT == "table" else build_video_full)(scenes, work, out, cards)


# ------------------------------------------------------------------ 5. approval (Telegram)
def tg(method, **kw):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", timeout=120, **kw)
    if not r.ok:
        raise RuntimeError(f"Telegram {method} failed: {r.status_code} {r.text[:200]}")
    return r.json()


def say(chat, text):
    tg("sendMessage", data={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"})


def send_for_approval(vid, item):
    kb = {"inline_keyboard": [[{"text": "✅ Approve & post", "callback_data": f"ok:{vid}"},
                               {"text": "❌ Reject", "callback_data": f"no:{vid}"}]]}
    with open(item["path"], "rb") as f:
        tg("sendVideo", data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": item["title"][:200],
                              "reply_markup": json.dumps(kb), "supports_streaming": "true"}, files={"video": f})
    if item.get("check"):
        say(os.environ["TELEGRAM_CHAT_ID"], "FACT CHECK before you approve\n" + item["check"])


def fb_ready():
    return bool(os.getenv("FB_PAGE_ID", "").strip() and os.getenv("FB_PAGE_TOKEN", "").strip())


def facebook_reel(path, caption):
    """Post the video as a Reel on the Facebook Page (needs FB_PAGE_ID and FB_PAGE_TOKEN in .env)."""
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip().strip('"')
    g = "https://graph.facebook.com/v21.0"
    r = requests.post(f"{g}/{page}/video_reels", timeout=60, data={"upload_phase": "start", "access_token": token})
    if not r.ok:
        raise RuntimeError(f"start {r.status_code}: {r.text[:200]}")
    vid_id = r.json()["video_id"]
    size = Path(path).stat().st_size
    with open(path, "rb") as f:
        r = requests.post(f"https://rupload.facebook.com/video-upload/v21.0/{vid_id}", timeout=600, data=f,
                          headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    if not r.ok:
        raise RuntimeError(f"upload {r.status_code}: {r.text[:200]}")
    r = requests.post(f"{g}/{page}/video_reels", timeout=120, data={
        "upload_phase": "finish", "video_id": vid_id, "video_state": "PUBLISHED",
        "description": caption[:2000], "access_token": token})
    if not r.ok:
        raise RuntimeError(f"publish {r.status_code}: {r.text[:200]}")
    return vid_id


def fb_caption(item):
    text = f"{item['title']}\n\n{item['description']}"
    return re.sub(r"(?i)subscribe karo|subscribe", "Follow karo", text)


def handle(action, vid, chat, message):
    state = load_state()
    item = state["pending"].pop(vid, None)
    try:
        tg("editMessageReplyMarkup", data={"chat_id": chat, "message_id": message, "reply_markup": "{}"})
    except Exception:
        pass
    if not item:
        return say(chat, "That video was already handled.")
    save_state(state)
    if action == "no":
        return say(chat, "Rejected. Nothing was posted.")
    if not cloud.fetch_video(item, OUT):
        return cloud.wait_for_video(item, vid, message, load_state, save_state, say, chat)
    try:
        yt_id = youtube_upload(item["path"], item["title"], item["description"], item.get("tags"))
        if item.get("no"):
            st = load_state()
            st["posted_no"] = max(st.get("posted_no", 0), item["no"])
            save_state(st)
        say(chat, f"Posted to YouTube: https://youtube.com/shorts/{yt_id}")
        print("Posted to YouTube:", yt_id, flush=True)
        if fb_ready():
            try:
                facebook_reel(item["path"], fb_caption(item))
                say(chat, "Posted to the Facebook Page as a Reel too.")
            except Exception as e:
                say(chat, f"Facebook Reel failed (YouTube is fine): {str(e)[:250]}")
        else:
            say(chat, f"For Instagram + Facebook: save the video above and post it as a Reel with this caption:\n\n"
                      f"{item['title']}\n\n{item['description']}")
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg or "RefreshError" in type(e).__name__ or "expired" in msg.lower():
            say(chat, ("YouTube login has expired, so nothing was posted (the video is kept). Fix: on your PC double-click login_youtube.bat in "
                      "history-studio, sign in, then put the new token.json into the GitHub secret HISTORY_YT_TOKEN. Then tell Claude to post it."
                      if cloud.IN_CLOUD else "YouTube login expired. Double-click login_youtube.bat, sign in, then tap Approve again."))
            state = load_state()
            state["pending"][vid] = item
            save_state(state)
            send_for_approval(vid, item)
        else:
            say(chat, f"YouTube upload failed: {msg[:300]}")
            print("YouTube upload failed:", msg[:300], flush=True)


def bot(max_hours=None):
    chat = str(os.environ["TELEGRAM_CHAT_ID"])
    end = time.time() + max_hours * 3600 if max_hours else None
    offset = None
    print("Waiting for your Approve / Reject taps. Ctrl+C to stop.")
    while end is None or time.time() < end:
        params = {"timeout": 50, "allowed_updates": json.dumps(["callback_query"])}
        if offset:
            params["offset"] = offset
        try:
            updates = tg("getUpdates", data=params)["result"]
        except Exception as e:
            print("Telegram hiccup, retrying:", str(e)[:150])
            time.sleep(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            cq = u.get("callback_query")
            if not cq or str(cq["message"]["chat"]["id"]) != chat:
                continue
            action, vid = cq["data"].split(":", 1)
            try:
                tg("answerCallbackQuery", data={"callback_query_id": cq["id"]})
            except Exception:
                pass
            try:
                handle(action, vid, chat, cq["message"]["message_id"])
            except Exception as e:
                print("Could not handle tap:", str(e)[:200])


# ------------------------------------------------------------------ 6. posting (YouTube)
def youtube_creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), scopes) if TOKEN_FILE.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:   # Google ends the login after 7 days while the app is in "Testing" mode
                print("YouTube login expired (" + type(e).__name__ + "). A browser window opens - sign in and pick this channel again.",
                      flush=True)
                creds = None
        if not creds or not creds.valid:
            if cloud.IN_CLOUD:
                raise RuntimeError("YouTube login expired - update the YouTube token secret on GitHub")
            creds = InstalledAppFlow.from_client_secrets_file(str(SECRET_FILE), scopes).run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())
    return creds


BASE_TAGS = ["history in hindi", "itihas", "itihaas ki kahaniyan", "इतिहास", "इतिहास की कहानी", "hindi history shorts",
             "untold history", "history facts in hindi", "world history in hindi", "indian history"]
CHANNEL_LINE = "Roz ek bhoola hua itihaas, Hindi mein. Subscribe karo aur bell icon dabao!"


def seo_title(data, tail):
    """"Name: curiosity phrase | देवनागरी name का इतिहास | series #N", within YouTube's 100 characters (the Hindi part is dropped first)."""
    main = re.sub(r"\s+", " ", data.get("title", "")).strip(" |:-")
    hindi = re.sub(r"\s+", " ", str(data.get("title_hindi") or "")).strip(" |:-")
    if not re.search(r"[\u0900-\u097F]", hindi) or len(hindi) > 40:
        hindi = ""
    mid = f" | {hindi}" if hindi else ""
    if len(main) + len(mid) + len(tail) > 95:      # a little under YouTube's 100 for safety with Devanagari
        mid = ""
    return main[:95 - len(mid) - len(tail)].rstrip(" |:-") + mid + tail


def seo_hashtags(tags):
    """4-5 clean hashtags with #itihas and #historyinhindi always in; #Shorts is added in the description."""
    out = []
    for h in list(tags or []) + ["#itihas", "#historyinhindi"]:
        h = "#" + re.sub(r"[^\w]", "", str(h).lstrip("#"))
        if len(h) > 1 and h.lower() not in ("#shorts", "#short") and h.lower() not in [x.lower() for x in out]:
            out.append(h)
    keep = [h for h in out if h.lower() in ("#itihas", "#historyinhindi")]
    return [h for h in out if h not in keep][:3] + keep


def youtube_upload(path, title, description, tags=None):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=youtube_creds())
    clean, total = [], 0
    for t in (tags or []) + BASE_TAGS:
        t = str(t).strip().lower()
        if t and t not in clean and total + len(t) + 1 < 450:
            clean.append(t)
            total += len(t) + 1
    body = {"snippet": {"title": title[:100], "description": description, "categoryId": "27", "tags": clean,
                        "defaultLanguage": "hi", "defaultAudioLanguage": "hi"},
            "status": {"privacyStatus": os.getenv("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(path, chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


# ------------------------------------------------------------------ main flow
def make_cards(data, art, work):
    """One picture per scene: AI painting, else a free Wikimedia picture, else a plain card."""
    full = LAYOUT != "table"
    gen_size = (768, 1360) if full else (960, 864)
    card_size = (FW, FH) if full else None
    ai_ok = []
    pics = []
    if cf_ready():
        print("Painting the story pictures ...")
        for i, sc in enumerate(data["scenes"]):
            ok = bool(sc.get("image_prompt")) and cf_image(sc["image_prompt"], work / f"ai{i}.png", USE_HERO and bool(sc.get("hero")), *gen_size)
            ai_ok.append(ok)
            print(f"  picture {i + 1}/{len(data['scenes'])}: {'ok' if ok else 'fallback'}")
    if not all(ai_ok) or not ai_ok:
        pics = wiki_images(art["title"], work)
    cards = []
    for i, sc in enumerate(data["scenes"]):
        if ai_ok and ai_ok[i]:
            cards.append(cover(work / f"ai{i}.png", card_size))
        elif pics:
            cards.append(cover(pics[i % len(pics)][0], card_size))
        elif any(ai_ok):
            j = min((k for k, v in enumerate(ai_ok) if v), key=lambda k: abs(k - i))
            cards.append(cover(work / f"ai{j}.png", card_size))
        else:
            cards.append(placeholder_card(sc["caption"].title(), i, card_size))
    return cards, pics, ai_ok


def make():
    global WORLD_STYLE
    if cloud.already_made(load_state()):
        return print("This slot's video was already made - nothing to do.")
    state = load_state()
    art = pick_topic(state)
    print("Topic:", art["title"])
    data = write_script(art)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    work = OUT / stamp
    work.mkdir(parents=True, exist_ok=True)
    for i, sc in enumerate(data["scenes"]):
        make_voice(sc["hindi"], work / f"v{i}.mp3", sc.get("delivery", "calm"))
    world = WORLD_STYLE and world3d is not None and LAYOUT != "table"
    if world:
        for sc, w in zip(data["scenes"], world3d.clean(data["scenes"], art["text"])):
            sc["world"] = w
        cards, pics, ai_ok = [], [], []
    else:
        cards, pics, ai_ok = make_cards(data, art, work)
    global HOOK_TEXT, SERIES_NO
    GAME_INFO.clear()
    GAME_INFO.update({k: data.get(k) for k in ("hero_name", "hero_sub", "hero_bars")})
    HOOK_TEXT = (data.get("hook_text") or "").strip().upper()
    SERIES_NO = load_state().get("posted_no", 0) + 1
    tail = f" | {SERIES_NAME} #{SERIES_NO}"
    data["title"] = seo_title(data, tail)
    data["hashtags"] = seo_hashtags(data.get("hashtags"))
    try:
        video = build_video(data["scenes"], work, OUT / f"{stamp}.mp4", cards)
    except Exception as e:
        if not world:
            raise
        print("3D drawing failed - making this video with normal pictures instead:", str(e)[:300], flush=True)
        WORLD_STYLE = world = False
        cards, pics, ai_ok = make_cards(data, art, work)
        video = build_video(data["scenes"], work, OUT / f"{stamp}.mp4", cards)
    credits = "\n".join(c for _, c in pics)
    desc = (f"{data['description']}\n\nFacts from Wikipedia: {art['url']}\n"
            + ("Animated illustration, not real footage.\n" if world else "")
            + ("Illustrations are AI-generated (storybook style).\n" if any(ai_ok) else "")
            + (f"Pictures:\n{credits}\n" if credits else "")
            + f"\n{CHANNEL_LINE}\n\n{' '.join(data['hashtags'])} #Shorts")
    check = (f"Source: {art['url']}\n\nClaims used:\n" + "\n".join("- " + f for f in data.get("facts", []))
             + "\n\nNarration:\n" + "\n".join(f"{i+1}. {s['hindi']}" for i, s in enumerate(data["scenes"])))
    item = {"path": str(video), "title": data["title"], "tags": data.get("tags", []), "description": desc, "check": check,
            "no": SERIES_NO}
    state = load_state()
    state["used"].append(art["title"])
    state["pending"][stamp] = cloud.tag_item(item)
    cloud.mark_made(state)
    save_state(state)
    send_for_approval(stamp, item)
    print("Video sent to your Telegram for approval:", video)


SAMPLE = [
    ("Aaj ek aisi jagah ki kahani sunao.", "Aaj ek AISI jagah ki kahani sunao", "excited"),
    ("Bihar mein ek bahut purani university thi.", "Bihar mein ek bahut purani UNIVERSITY thi", "calm"),
    ("Wahan door door se students padhne aate the.", "Door-door se STUDENTS padhne aate the", "dramatic"),
    ("Uski library mein hazaaron kitaabein thi.", "Library mein hazaaron KITAABEIN thi", "calm"),
    ("Aisi aur kahaniyan sunne ke liye follow karo.", "Aisi aur KAHANIYAN ke liye follow karo", "excited"),
]


def selftest():
    print("Making a test video (no internet needed). This takes about a minute - do not close the window.")
    work = OUT / "selftest"
    work.mkdir(parents=True, exist_ok=True)
    scenes = [{"hindi": h, "caption": c, "delivery": r} for h, c, r in SAMPLE]
    for i, s in enumerate(scenes):
        tone_voice(s["hindi"], work / f"v{i}.mp3")
    size = (FW, FH) if LAYOUT != "table" else None
    cards = [placeholder_card(s["caption"].title(), i, size) for i, s in enumerate(scenes)]
    out = build_video(scenes, work, OUT / "selftest.mp4", cards)
    print("Test video written:", out)


def voicetest():
    """Make short samples so you can choose the voice you like best."""
    OUT.mkdir(exist_ok=True)
    text = "Dosto, aaj main aapko ek aisi kahani sunata hoon, jo shayad aapne kabhi nahi suni hogi."
    for name, v, d in (("madhur_calm", "hi-IN-MadhurNeural", "calm"), ("madhur_dramatic", "hi-IN-MadhurNeural", "dramatic"),
                       ("madhur_excited", "hi-IN-MadhurNeural", "excited"), ("swara_calm", "hi-IN-SwaraNeural", "calm"),
                       ("swara_dramatic", "hi-IN-SwaraNeural", "dramatic")):
        asyncio.run(_tts(text, OUT / f"voice_{name}.mp3", d, v))
        print("made output\\voice_" + name + ".mp3")
    print("Listen to them and tell me which you like. Set VOICE=hi-IN-SwaraNeural in .env for the female voice.")


def geminivoice():
    """Make short Hindi samples in several Gemini voices (free tier) so you can listen before paying for anything."""
    global GEMINI_VOICE, _gem_tts_dead
    OUT.mkdir(exist_ok=True)
    text = "दोस्तों, आज मैं आपको एक ऐसी कहानी सुनाता हूँ, जो शायद आपने पहले कभी नहीं सुनी होगी। बात बहुत पुरानी है, लेकिन आज भी हैरान कर देती है।"
    made = 0
    for v in ("Charon", "Orus", "Fenrir", "Puck", "Kore"):
        GEMINI_VOICE, _gem_tts_dead = v, False
        if gemini_tts(text, OUT / f"gemini_{v}.mp3", GEMINI_STYLES["calm"]):
            print("made output\\gemini_" + v + ".mp3")
            made += 1
        else:
            print("could not make", v, "(free limit or not available right now)")
        time.sleep(8)
    print(f"Done: {made} sample(s). Open the output folder and listen. Charon/Orus/Fenrir/Puck are male, Kore is female.")


def musictest():
    import music
    OUT.mkdir(exist_ok=True)
    for raga in ("bhupali", "yaman", "bhairavi"):
        music.make_bed(OUT / f"music_{raga}.wav", 30.0, [8.0, 16.0, 24.0], seed=7, raga=raga)
        print("made output\\music_" + raga + ".wav")


def imgtest():
    work = OUT / "imgtest"
    work.mkdir(parents=True, exist_ok=True)
    ok1 = cf_image("an ancient university with red brick arches and monks walking under a golden sunset sky", work / "scene.png")
    ok2 = cf_image("sitting under a banyan tree reading an old leather book, golden hour", work / "hero.png", hero=True)
    print("scene picture:", "ok" if ok1 else "FAILED", "| hero picture:", "ok" if ok2 else "FAILED", "-> look in", work)


def initenv():
    env = ROOT / ".env"
    if env.exists():
        print(".env already exists - left unchanged.")
        return
    lines = (ROOT / "env_template.txt").read_text(encoding="utf-8").splitlines()
    gta = ROOT.parent / "gta6-studio" / ".env"
    carry = {}
    if gta.exists():
        for l in gta.read_text(encoding="utf-8").splitlines():
            k, _, v = l.partition("=")
            if k in ("GEMINI_API_KEY", "TELEGRAM_CHAT_ID", "YOUTUBE_API_KEY") and v.strip():
                carry[k] = v.strip()
    lines = [(f"{l.split('=')[0]}={carry[l.split('=')[0]]}" if "=" in l and l.split("=")[0] in carry else l) for l in lines]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(".env created." + (" Copied Gemini key / chat id from the GTA 6 studio." if carry else ""))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "initenv":
        initenv()
    elif cmd == "fbcheck":
        if not fb_ready():
            print("FB_PAGE_ID / FB_PAGE_TOKEN are missing in .env")
        else:
            r = requests.get(f"https://graph.facebook.com/v21.0/{os.environ['FB_PAGE_ID'].strip()}", timeout=30,
                             params={"fields": "name", "access_token": os.environ["FB_PAGE_TOKEN"].strip().strip('"')})
            print("Facebook Page connected:", r.json().get("name") if r.ok else f"NOT working - {r.text[:300]}")
    elif cmd == "trendcheck":
        if not os.getenv("YOUTUBE_API_KEY", "").strip():
            print("YOUTUBE_API_KEY is empty in .env")
        else:
            got = trending_titles()
            print("\nWORKING - top trending history Shorts:" if got else "\nNOT working - see the message above.")
            for t in got:
                print(" ", t)
    elif cmd == "selftest":
        selftest()
    elif cmd == "imgtest":
        imgtest()
    elif cmd == "voicetest":
        voicetest()
    elif cmd == "geminivoice":
        geminivoice()
    elif cmd == "musictest":
        musictest()
    elif cmd == "login":
        youtube_creds()
        print("YouTube connected.")
    elif cmd == "chatid":
        ups = tg("getUpdates")["result"]
        chats = [u["message"]["chat"] for u in ups if "message" in u]
        if not chats:
            raise SystemExit("No message found. Open your NEW history bot in Telegram, press Start, send 'hi', then run this again.")
        cid = str(chats[-1]["id"])
        env = ROOT / ".env"
        lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
        lines = [("TELEGRAM_CHAT_ID=" + cid) if l.startswith("TELEGRAM_CHAT_ID=") else l for l in lines]
        if not any(l.startswith("TELEGRAM_CHAT_ID=") for l in lines):
            lines.append("TELEGRAM_CHAT_ID=" + cid)
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        say(cid, "Connected. The history studio can now send videos here for approval.")
        print("Saved TELEGRAM_CHAT_ID to .env and sent you a confirmation in Telegram.")
    elif cmd == "poll":
        cloud.poll_once(tg, handle, load_state, save_state, say)
    elif cmd == "approve":   # post a waiting video by hand (when a tap was missed): python hstudio.py approve <video id>
        vid = sys.argv[2] if len(sys.argv) > 2 else ""
        if vid not in load_state().get("pending", {}):
            sys.exit(f"No waiting video called {vid!r}. Waiting: {', '.join(load_state().get('pending', {})) or 'none'}")
        handle("ok", vid, str(os.environ["TELEGRAM_CHAT_ID"]), 0)
    elif cmd == "make":
        make()
        cloud.listen(tg, handle, load_state, save_state, say)
    elif cmd == "3d":        # one video with cut-out people in a 3D world, optionally on a topic you choose
        WORLD_STYLE = True
        FORCED_TOPIC = " ".join(sys.argv[2:]).strip()
        if world3d is None:
            raise SystemExit("world3d.py is missing from the history-studio folder.")
        make()
        if not cloud.IN_CLOUD:
            bot(max_hours=3)
        cloud.listen(tg, handle, load_state, save_state, say)
    elif cmd == "explain":   # one explainer video, optionally on a topic you choose
        EXPLAIN_STYLE = True
        FORCED_TOPIC = " ".join(sys.argv[2:]).strip()
        if explainhud is None:
            raise SystemExit("explainhud.py is missing from the history-studio folder.")
        make()
        if not cloud.IN_CLOUD:
            bot(max_hours=3)
        cloud.listen(tg, handle, load_state, save_state, say)
    elif cmd == "game":      # one game-style video, optionally on a topic you choose
        GAME_STYLE = True
        FORCED_TOPIC = " ".join(sys.argv[2:]).strip()
        if gamehud is None:
            raise SystemExit("gamehud.py is missing from the history-studio folder.")
        make()
        if not cloud.IN_CLOUD:
            bot(max_hours=3)
        cloud.listen(tg, handle, load_state, save_state, say)
    elif cmd == "bot":
        bot()
    elif cmd == "daily":
        make()
        bot(max_hours=3)
    else:
        print(__doc__)
