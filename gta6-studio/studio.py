#!/usr/bin/env python3
"""
Gaming news studio (Hinglish) - one-file studio. Topics rotate every day:
game news, upcoming games, gaming creators, esports tournaments, GTA 6.

  python studio.py login    one-time YouTube sign-in
  python studio.py make     research -> script -> Hindi voice -> 9:16 video -> sent to your Telegram to approve
  python studio.py bot      waits for your Approve / Reject tap and posts approved videos
  python studio.py daily    make, then run the bot for a few hours (use this in Task Scheduler)
"""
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
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont
import cloud
import review
import sources

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
try:  # reuse the Cloudflare picture keys from the history studio if they are not set here
    from dotenv import dotenv_values
    for _k, _v in dotenv_values(ROOT.parent / "history-studio" / ".env").items():
        if _k in ("CF_ACCOUNT_ID", "CF_API_TOKEN") and _v and not os.getenv(_k):
            os.environ[_k] = _v
except Exception:
    pass
CLIPS, MUSIC, OUT = ROOT / "assets" / "clips", ROOT / "assets" / "music", ROOT / "output"
STATE = ROOT / "state.json"
TOKEN_FILE = ROOT / "token.json"
_secrets = sorted(ROOT.glob("client_secret*.json"))  # tolerates client_secret.json.json from hidden extensions
SECRET_FILE = _secrets[0] if _secrets else ROOT / "client_secret.json"
W, H, FPS = 1080, 1920, 30
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}

VOICE = os.getenv("VOICE", "hi-IN-MadhurNeural")
CHANNEL = os.getenv("CHANNEL_NAME", "GTA 6 Hinglish Daily")

# Topics rotate one per slot. Only the GTA series is covered (GTA 1 to GTA 6), as the channel owner asked on 2026-12-30.
# "query" = Google News search, "label" = the tag shown on the video.
TOPICS = [
    {"key": "gta", "label": "GTA 6 NEWS", "query": "\"GTA 6\" OR \"GTA VI\" OR \"Grand Theft Auto VI\"",
     "trend": "GTA 6 hindi", "about": ("GTA 6 (Grand Theft Auto VI). Prefer angles Indian gamers search and argue about: questions "
     "(\"GTA 6 PC par kab?\", \"PS5 par kitne FPS?\"), hidden details and secrets players found, \"what happens if...\" moments, "
     "price/size/performance, sales and records, updates and GTA 6 Online. Pick the angle that makes people curious, not plain news")},
    {"key": "gtaseries", "label": "GTA NEWS", "query": "\"GTA 5\" OR \"GTA V\" OR \"GTA Online\" OR \"GTA San Andreas\" OR \"GTA Vice City\" OR \"GTA IV\" OR \"GTA 4\" OR \"GTA III\" OR \"GTA Trilogy\" OR \"GTA Liberty City\" OR \"GTA Chinatown Wars\" -\"GTA 6\" -\"GTA VI\"",
     "trend": "GTA 5 hindi", "about": ("the older Grand Theft Auto games only (GTA 1, GTA 2, GTA III, Vice City, San Andreas, Liberty City Stories, Chinatown Wars, GTA IV, GTA V and GTA Online): updates, events, records, remasters, anniversaries, hidden details and secrets players found. Always name the exact GTA game in the title and in scene 1. Skip any headline that is not about a GTA game")},
]
# Other gaming topics, switched off on 2026-12-30 (GTA series only). Not used anywhere; kept for reference.
OLD_TOPICS = [
    {"key": "news", "label": "GAMING NEWS", "query": "video game news OR game update OR game patch",
     "trend": "gaming news hindi", "about": "the gaming world: new updates, patches, announcements, sales records, big studio news"},
    {"key": "upcoming", "label": "UPCOMING GAMES", "query": "upcoming game release date OR new game announced OR game trailer",
     "trend": "upcoming games hindi", "about": "new and upcoming games: release dates, announcements, trailers, platforms, price if official"},
    {"key": "esports", "label": "ESPORTS", "query": "esports tournament BGMI OR Valorant OR \"Free Fire\" OR \"Call of Duty Mobile\" India",
     "trend": "bgmi tournament hindi", "about": "official esports tournaments: who won, prize pool, schedule, teams, how to register for official events"},
    {"key": "creators", "label": "GAMER NEWS", "query": "gaming YouTuber OR gaming streamer OR esports player India",
     "trend": "gaming youtuber news hindi", "about": "gaming creators, streamers and pro players: milestones, new channels, collaborations, achievements"},
]
# 7 of every 10 slots are GTA 6; the other 3 are the older GTA games. Only the topics above can ever be picked.
SCHEDULE = os.getenv("TOPIC_SCHEDULE", "gta,gta,gtaseries,gta,gta,gtaseries,gta,gta,gtaseries,gta").split(",")
TOPIC = TOPICS[0]
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")  # empty = pick the newest working Flash model automatically


# ------------------------------------------------------------------ helpers
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]} failed:\n{r.stderr[-1500:]}")
    return r.stdout


def media_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)])
    return float(out.strip())


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"used": [], "pending": {}}


def save_state(s):
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ 1. research
def fetch_news(limit=12, query=None):
    q = requests.utils.quote(f"{query or TOPIC['query']} when:2d")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    items = []
    for it in ET.fromstring(r.content).iter("item"):
        src = it.find("source")
        items.append({"title": it.findtext("title", ""), "date": it.findtext("pubDate", ""), "link": it.findtext("link", ""),
                      "outlet": (src.text or "").strip() if src is not None else "",
                      "source_url": src.get("url", "") if src is not None else ""})
        if len(items) >= limit:
            break
    return items


def check_sources(news):
    """Give every headline a story-check label; look for more outlets for the weak ones; drop the unverifiable."""
    pool = list(news)
    for n in news:
        n["check"] = sources.classify(n, pool, review.key_words)
    weak = [n for n in news if n["check"]["level"] in ("UNVERIFIED", "REPORTED")][:5]
    for n in weak:
        q = " ".join(sorted(review.key_words(n["title"]), key=len, reverse=True)[:5])
        try:
            extra = fetch_news(limit=15, query=f'"GTA 6" {q}' if TOPIC["key"] == "gta" else q)
        except Exception:
            extra = []
        n["check"] = sources.classify(n, pool + extra, review.key_words)
    kept = [n for n in news if n["check"]["level"] != "UNVERIFIED"]
    print("Story check: " + ", ".join(f"{lvl} {sum(n['check']['level'] == lvl for n in news)}"
                                     for lvl in ("CONFIRMED", "REPORTED", "RUMOUR", "UNVERIFIED")), flush=True)
    return kept


def find_used(news, headline):
    for n in news:
        if n["title"] == headline:
            return n
    for n in news:
        if review.similar(n["title"], headline, 0.5):
            return n
    return None


def trending_titles(n=8):
    """Optional: titles of the most-viewed recent GTA 6 Hindi shorts, to study hook style."""
    key = os.getenv("YOUTUBE_API_KEY")
    if not key:
        return []
    after = (datetime.datetime.utcnow() - datetime.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        r = requests.get("https://www.googleapis.com/youtube/v3/search", timeout=30, params={
            "part": "snippet", "q": TOPIC["trend"], "type": "video", "videoDuration": "short",
            "order": "viewCount", "publishedAfter": after, "maxResults": n, "key": key})
        return [i["snippet"]["title"] for i in r.json().get("items", [])]
    except Exception:
        return []


# ------------------------------------------------------------------ 2. script
PROMPT = """You write 22-30 second YouTube Shorts / Reels scripts for the channel "@CHANNEL@" (gaming news in Hinglish, faceless).
Today's topic: @ABOUT@.

Today's headlines (the ONLY facts you may use):
@HEADLINES@

Titles of other recent Hindi gaming shorts (study the hook style, do not copy):
@TRENDING@

@BEST@
Pick the single most useful, newest story that fits today's topic. Rules:
- Use only facts present in the headlines. Never invent dates, numbers, prices, prize pools or quotes. If the story is a leak, rumour, theory or fan finding, say so in scene 1 or 2 ("rumour hai", "leak ke hisaab se", "fans ka maanna hai") and in the description - never present it as confirmed. Never state a release date that is not official.
- SAFETY: never promote betting, gambling, real-money games or paid-entry cash contests (they are banned in India). For tournaments, only cover official esports events (organiser, dates, prize pool, how to register officially). Skip any headline that is about a betting or money-game app. About real people (creators, players): only the facts in the headline, no rumours about their private life, nothing insulting.
- VOICE OF THE CHANNEL (copy this speaking style): short, direct sentences, news first, plain everyday Hindi. Typical openers: "Gamers ke liye nayi khabar saamne aayi hai", "Gaming duniya se badi khabar aayi hai". Keep English words as they are (update, launch, tournament, prize pool, players). State the fact first, then the detail, then the reaction. The last scene asks the viewer a direct question, then asks them to subscribe and press the bell icon, for example "Tum kya sochte ho? Comment karo, subscribe karo aur bell icon dabao!".
- Exactly 6 scenes, whole video 22-30 seconds. Each voiceover line is ONE short sentence, max 10 words. No greeting, no intro, no "friends", no "nayi khabar aayi hai" filler in scene 1.
- Scene 1 is the hook: the single most surprising fact or number, OR a curious question that the video answers (e.g. "GTA 6 PC par kab aayega?"), said in the first 2 seconds. Scene 2 gives the answer or the stakes fast. Scenes 3-5 give one new detail each, no filler, no repeating. Scene 6 asks viewers one direct question for the comments, then "subscribe karo aur bell icon dabao" (this scene only may have two sentences, max 16 words). Never say "follow".
- "hook_text" = 2-5 words in Roman Hinglish, shown in BIG letters on screen from second 0, usually a question or a shocking number (e.g. "GTA 6 PC PAR KAB?", "60 MILLION KOPIYAN!"). Same facts as scene 1.
- SAFE WORDS: YouTube hides Shorts that look sexual or adult. Never write words like sex, sexual, nude, nudity, adult content, hot scenes, drugs or porn in the title, hook, captions, voice or tags. If the news is about a ban or rating, say "mature content", "rating issue" or "controversy" instead. Never pick a romantic or close-up couple picture (asset_hint) for such stories - use the cover, city or cars picture.
- NUMBERS: copy every number exactly as the headline you use says it. Never round up, never add numbers from different headlines together, never mix totals from different years or events. If two headlines give different numbers for the same thing, use the number most headlines agree on, or leave the number out.
- "hindi" = the voiceover in Devanagari script, casual spoken style. Game, company and player names may stay in Latin letters.
- "caption" = the SAME sentence written in Roman letters as Hindi/Hinglish (transliteration like "Yeh khabar bahut badi hai"), NEVER an English translation. Max 9 words, one key word in ALL CAPS.
- "title" = under 60 characters, main keyword first (game name first), curious question style works best, in Hinglish (for example "BGMI Tournament Ka Winner Kaun?"). Never leave the title or description in plain English.@TITLE_RULE@
- SEARCH WORDS: write the title, the first description sentence and the tags the way Indian gamers actually type searches on YouTube, in Roman letters (e.g. "gta 6 kab aayega", "gta 6 price in india", "gta 6 pc release date", "gta 6 lucia", "gta 6 map", "gta 6 news hindi"). Use the same main keyword (the exact game name + the subject, e.g. "GTA 6 PC release") in the title, in the first description sentence and in the first tag. Never add a keyword the story is not about.
- "description" = 3-4 short sentences in Hinglish (Roman letters). Sentence 1 repeats the title's main keyword and says this is GTA news in Hindi (e.g. "GTA 6 PC release ki nayi khabar, Hindi mein."). Then the facts, then end with the question from scene 6, then "Roz GTA 6 ki news Hindi mein - channel SUBSCRIBE karo!". If the story is a rumour or leak, say so in the description too.
- "hashtags" = 4 hashtags: the exact game first (#GTA6 for GTA 6, else e.g. #GTA5 or #GTASanAndreas), then a Hindi one (e.g. #GTA6Hindi), then 2 specific to this story (e.g. #GTA6PC). No #Shorts (it is added later), no hashtags about other games.
- "tags" = 10 to 12 YouTube search keywords people really type (lowercase, Roman Hinglish + English mix): first the main keyword, then 3-4 close variations people search (with "hindi", "kab", "kya", "news", "update", "release date", "price in india" where they fit the story), then the GTA name variations ("gta vi", "grand theft auto 6") only if the story is about GTA 6.
- "visual" per scene: @VISUALS@
- "headline_used" = the exact headline you based the video on.
- "asset_hint" per scene (only when "visual" is "official") = ONE word from this list that best matches the scene: @HINTS@.

Return only JSON: {"headline_used":"","title":"","hook_text":"","description":"","hashtags":[],"tags":[],"scenes":[{"hindi":"","caption":"","visual":"stock","stock_query":"","image_prompt":"","asset_hint":""}]}"""

VISUALS_STOCK = ('"stock" (use this for at least 3 scenes) = a real stock video; then write "stock_query": 2-4 plain English words '
                 'that a stock-video site would have, about people and things, never a game title (for example "gamer playing console", '
                 '"esports arena crowd", "mobile gaming hands", "streamer microphone neon", "game controller closeup"). '
                 'Or "ai" for abstract ideas (a date, a rumour, money, a trophy, a question); then write "image_prompt": English, 25-40 words, '
                 'a striking stylized illustration of the IDEA. It must never claim to show real game footage and must contain no real people, '
                 'no logos and no text.')
VISUALS_GTA = ('"official" = real GTA 6 media from Rockstar (use this for scene 1 and at least 4 of the 6 scenes), "stock" for real-world gaming '
               'shots (then "stock_query": 2-4 plain English words like "gamer playing console"), or "ai" for abstract ideas (then '
               '"image_prompt": English, 25-40 words, a stylized illustration of the IDEA, no real people, no logos, no text).')

# Added after the story's own tags. The channel covers only the GTA series (GTA 1 to GTA 6) since 2026-12-30.
BASE_TAGS = ["gta 6 hindi", "gta 6 news hindi", "gta news hindi", "gta 6", "gta vi", "grand theft auto 6", "rockstar games",
             "gta hindi", "gaming news hindi"]
CHANNEL_LINE = "GTA 6 aur GTA series ki har khabar Hindi mein, roz. Subscribe karo aur bell icon dabao!"


GEM = "https://generativelanguage.googleapis.com/v1beta/"
_model_cache = []


def gemini_headers():
    return {"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip(), "Content-Type": "application/json"}


def pick_models():
    """Ordered list of Gemini models to try (newest Flash first)."""
    if GEMINI_MODEL:
        return [GEMINI_MODEL]
    if _model_cache:
        return _model_cache
    import re
    r = requests.get(GEM + "models", headers=gemini_headers(), params={"pageSize": 1000}, timeout=60)
    if r.status_code in (400, 401, 403):
        raise SystemExit("Google rejected GEMINI_API_KEY. Re-copy the key into .env (no spaces or quotes).")
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("image", "tts", "live", "audio", "embedding", "vision", "robotics", "computer", "learn", "gemma")
    flash = [n for n in names if "flash" in n and not any(b in n for b in bad)]

    def score(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return (float(v.group(1)) if v else 0, "lite" not in n, "preview" not in n and "exp" not in n)

    ranked = sorted(flash, key=score, reverse=True) or [n for n in names if n.startswith("gemini")]
    if not ranked:
        raise SystemExit("No Gemini model is available for this key.")
    _model_cache.extend(ranked[:5])
    print("Using AI model:", _model_cache[0])
    return _model_cache


def _llm_json_once(prompt):
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7}}
    last = None
    for model in pick_models():
        print(f"Asking {model} to write the script ...")
        try:
            r = requests.post(GEM + f"models/{model}:generateContent", headers=gemini_headers(), json=body, timeout=150)
        except requests.exceptions.RequestException as e:  # too slow / network hiccup: try the next model
            last = f"{model}: {type(e).__name__}"
            print(f"  {model} too slow, trying the next model")
            continue
        if r.status_code in (404, 429, 503):  # model gone / busy: try the next one
            last = f"{model}: HTTP {r.status_code}"
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
        if model in _model_cache:  # remember the model that worked and try it first next time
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


ENG = {"the", "of", "and", "was", "were", "is", "are", "in", "to", "for", "with", "that", "this", "from", "his", "her", "their",
       "it", "as", "by", "on", "at", "an", "had", "has", "have", "be", "been", "which", "who", "when", "where", "after", "before"}
HIN = {"hai", "hain", "tha", "thi", "the", "ke", "ki", "ka", "ko", "mein", "men", "se", "aur", "par", "ne", "ho", "kya", "nahi", "yeh", "ye",
       "woh", "wo", "bhi", "toh", "to", "kab", "kaise", "jab", "tab", "ek", "hum", "aap", "main", "tum", "yahan", "wahan", "kar", "gaya", "gayi"}


def looks_english(caption):
    w = [x.strip(".,!?-\"'").lower() for x in caption.split()]
    eng = sum(x in ENG for x in w)
    hin = sum(x in HIN for x in w)
    return eng >= 2 and eng > hin


def romanize(scenes):
    """Make every caption a Roman-letter Hinglish version of the spoken Hindi line (no English mix-ups)."""
    items = [{"i": i, "hindi": sc["hindi"]} for i, sc in enumerate(scenes)]
    prompt = ("Write each Hindi sentence below in Roman letters exactly as it is spoken (Hinglish transliteration, same words, "
              "NOT an English translation). Keep English loanwords/names in normal Roman spelling. Max 9 words each, and put ONE "
              "important word in ALL CAPS.\nReturn only JSON: {\"captions\":[{\"i\":0,\"caption\":\"\"}]}\n\n" + json.dumps(items, ensure_ascii=False))
    for _ in range(2):
        try:
            res = {int(c["i"]): c["caption"].strip() for c in llm_json(prompt).get("captions", []) if c.get("caption")}
            if len(res) >= len(scenes) - 1:
                for i, sc in enumerate(scenes):
                    if i in res and not looks_english(res[i]):
                        sc["caption"] = res[i]
                return scenes
        except Exception as e:
            print("Caption pass failed:", str(e).split("?key=")[0][:200])
    return scenes


TITLE_RULE_GTA = ('\n- GTA 6 TITLE FORMAT (this channel\'s proven winner): "GTA 6 Mein ... ?" - a question about a secret, mystery, '
                  'hidden detail or "kya sach hai?" angle, e.g. "GTA 6 Mein 3rd Character? Rockstar Big Update!", '
                  '"GTA 6 Mein Acting Kisine Ki? Voice Actors Secret!". The scene 1 hook asks the same question.')


def best_recent_line():
    """The channel's best video of the last ~10 uploads, so the AI can make a follow-up when there is real new news."""
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        if not TOKEN_FILE.exists():
            return ""
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))
        if "https://www.googleapis.com/auth/youtube.readonly" not in (creds.scopes or []):
            return ""          # old login without read access - run login_youtube.bat once to enable follow-ups
        yt = build("youtube", "v3", credentials=creds)
        up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in
               yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=10).execute().get("items", [])]
        vids = yt.videos().list(part="snippet,statistics", id=",".join(ids)).execute().get("items", [])
        best = max(vids, key=lambda v: int(v["statistics"].get("viewCount", 0)))
        views = int(best["statistics"].get("viewCount", 0))
        if views < 200:
            return ""
        print(f"Best recent video: {best['snippet']['title']} ({views} views)", flush=True)
        return (f'\nYOUR BEST RECENT VIDEO: "{best["snippet"]["title"]}" ({views} views). If a headline today gives a genuinely NEW '
                f'development on that same story, prefer it and make a follow-up (title like "... Ka Naya Clue!" or "... Ka Sach Aaya!"). '
                f'If there is no new news on it, ignore this and pick the best fresh story. Never repeat the same video.\n')
    except Exception as e:
        print("  (could not read channel stats:", type(e).__name__ + ")", flush=True)
        return ""


def write_script(news, trending):
    prompt = (PROMPT.replace("@CHANNEL@", CHANNEL).replace("@ABOUT@", TOPIC["about"])
              .replace("@VISUALS@", VISUALS_GTA if TOPIC["key"] == "gta" and has_official_assets() else VISUALS_STOCK)
              .replace("@HINTS@", ", ".join(asset_hints()) or "vicecity")
              .replace("@BEST@", best_recent_line())
              .replace("@TITLE_RULE@", TITLE_RULE_GTA if TOPIC["key"] == "gta" else "")
              .replace("@HEADLINES@", "\n".join(f"- [{n.get('check', {}).get('level', 'REPORTED')}] {n['title']} ({n['date']})"
                                                for n in news) + "\n" + sources.LABEL_RULE)
              .replace("@TRENDING@", "\n".join(f"- {t}" for t in trending) or "(none)"))
    if BRIEF.get("brief"):
        prompt += ("\n\nTHE CHANNEL OWNER ASKED FOR THIS VIDEO - follow the hook, angle, description and tags below as closely as the "
                   "checked headlines allow. If the brief has a number or claim that is not in the headlines, use the headline's facts "
                   "instead (the brief is a wish, the headlines are the truth):\n" + BRIEF["brief"])
    for attempt in range(3):
        try:
            d = llm_json(prompt)
            ok = d.get("scenes") and all(s.get("hindi") and s.get("caption") for s in d["scenes"])
            bad = numbers_not_in_news(d, news)
            if ok and bad:
                print("Script used numbers not in the news, asking again:", ", ".join(bad))
                ok = False
            used_item = find_used(news, d.get("headline_used", "")) if ok else None
            if ok and not used_item:
                print("Script used a headline that is not in today's checked list, asking again.")
                ok = False
            if ok and used_item and used_item.get("check", {}).get("level") == "RUMOUR":
                if not sources.rumour_mentioned(d["scenes"]):
                    print("Rumour story but the video does not say it is a rumour, asking again.")
                    ok = False
                elif not re.search(r"rumou?r|leak", d.get("title", ""), re.I):
                    d["title"] = (d["title"].rstrip() + " (Rumour)")[:100]
            if ok and d.get("title"):
                d["_used"] = used_item
                d = soften(d)
                d["hashtags"] = seo_hashtags(d.get("hashtags", []), d.get("title", ""))
                d["scenes"] = romanize(d["scenes"])
                return d
        except Exception as e:
            print("Script attempt failed:", str(e).split("?key=")[0][:300])
        time.sleep(3)
    raise SystemExit("Could not get a valid script from the AI. Check GEMINI_API_KEY / GEMINI_MODEL.")


def seo_hashtags(tags, title):
    """4-5 clean hashtags, the game's own hashtag first (#GTA6 when the title is about GTA 6). #Shorts is added in the description."""
    out = []
    for h in tags or []:
        h = "#" + re.sub(r"[^\w]", "", str(h).lstrip("#"))
        if len(h) > 1 and h.lower() not in ("#shorts", "#short") and h.lower() not in [x.lower() for x in out]:
            out.append(h)
    if re.search(r"gta\s*(6|vi)\b", title, re.I):
        rest = [h for h in out if h.lower() not in ("#gta6", "#gta6hindi")]
        out = ["#GTA6", "#GTA6Hindi"] + rest
    return out[:5]


SOFT = [(r"\bsexual(ly)?\b", "mature"), (r"\bsex\b", "mature"), (r"\bnud(e|ity)\b", "mature"), (r"\bporn\w*", "mature"),
        (r"\badult content\b", "mature content"), (r"\bnangi?\b", "mature"), (r"\bdrugs?\b", "illegal stuff"),
        (r"\bhot scenes?\b", "mature scenes")]


def soften(d):
    """Last safety net: swap words that make YouTube hide a Short."""
    def fix(t):
        if not isinstance(t, str):
            return t
        for pat, rep_ in SOFT:
            t = re.sub(pat, lambda m: rep_.upper() if m.group(0).isupper() else rep_, t, flags=re.I)
        return t
    for k in ("title", "hook_text", "description"):
        d[k] = fix(d.get(k, ""))
    d["tags"] = [fix(x) for x in d.get("tags", [])]
    d["hashtags"] = [fix(x).replace(" ", "") for x in d.get("hashtags", [])]
    for sc in d.get("scenes", []):
        for k in ("hindi", "caption"):
            sc[k] = fix(sc.get(k, ""))
        if str(sc.get("asset_hint", "")).lower() in ROMANTIC_HINTS and re.search(r"ban|rating|mature|controvers", json.dumps(d).lower()):
            sc["asset_hint"] = "cover"
    return d


ROMANTIC_HINTS = {"couple"}


def _nums(text):
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def numbers_not_in_news(d, news):
    """Numbers in the title / hook / captions must appear in today's headlines (stops '10 awards' style mistakes)."""
    allowed = set()
    for n in news:
        allowed |= _nums(n["title"])
    allowed |= {"6", "2.0"}   # "GTA 6" itself
    used = _nums(d.get("title", "")) | _nums(d.get("hook_text", ""))
    for sc in d.get("scenes", []):
        used |= _nums(sc.get("caption", ""))
    return sorted(u for u in used if u not in allowed and not re.fullmatch(r"20\d\d", u))


# ------------------------------------------------------------------ 3. voice
async def _tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+3%").save(str(path))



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
GEMINI_VOICE = os.getenv("GEMINI_VOICE", "Orus")   # try Charon, Orus, Fenrir, Puck, Kore ... in .env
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


GEMINI_STYLE = "Narrate this in natural spoken Hindi like an excited Indian gaming news presenter: lively, confident, clear, quick pace, with real emotion. Read only the text after this line."


def make_voice(text, path):
    if os.getenv("VOICE_ENGINE", "gemini").lower() == "gemini" and gemini_tts(text, path, GEMINI_STYLE):
        return
    """The free voice service sometimes drops the connection - wait and try again (up to 6 times)."""
    last = None
    for attempt in range(6):
        try:
            asyncio.run(_tts(text, path))
            if Path(path).exists() and Path(path).stat().st_size > 1000:
                return
        except Exception as e:
            last = e
            print(f"  voice retry {attempt + 1}/6 ({type(e).__name__})", flush=True)
        time.sleep(4 + attempt * 5)
    raise last or RuntimeError("voice failed")


# ------------------------------------------------------------------ 4. video
def find_font():
    cands = [os.getenv("FONT_PATH", ""), "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/impact.ttf",
             "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    for c in cands:
        if c and Path(c).exists():
            return c
    raise SystemExit("No font found. Set FONT_PATH in .env to any bold .ttf file.")


_FONTS = {}


def fnt(size):
    if size not in _FONTS:
        _FONTS[size] = ImageFont.truetype(find_font(), size)
    return _FONTS[size]


def word_index(words, lt, dur):
    """Which caption word is being spoken at time lt (spread over the speech part of the scene by word length)."""
    t0, t1 = 0.10, max(0.5, dur - 0.35)
    wt = [len(w) + 2 for w in words]
    pos = (lt - t0) / (t1 - t0) * sum(wt)
    acc = 0
    for i, w in enumerate(wt):
        acc += w
        if pos < acc:
            return i if pos >= 0 else -1
    return len(words) - 1


def caption_layer(words, active):
    """Big karaoke-style caption: the word being spoken sits in a yellow pill."""
    f = fnt(74)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    sp = probe.textlength(" ", font=f)
    lines, cur = [], []
    for i, w in enumerate(words):
        trial = cur + [(i, w)]
        if sum(probe.textlength(x, font=f) for _, x in trial) + sp * (len(trial) - 1) <= W - 140:
            cur = trial
        else:
            lines.append(cur)
            cur = [(i, w)]
    lines.append(cur)
    lh = 104
    ov = Image.new("RGBA", (W, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for li, ln in enumerate(lines):
        total = sum(d.textlength(x, font=f) for _, x in ln) + sp * (len(ln) - 1)
        x = (W - total) / 2
        y = li * lh + 10
        for i, w in ln:
            wl = d.textlength(w, font=f)
            if i == active:
                d.rounded_rectangle([x - 14, y - 2, x + wl + 14, y + 88], 22, fill=(255, 205, 0))
                d.text((x, y), w, font=f, fill=(35, 20, 8))
            else:
                key = len(w) > 1 and w.isupper()
                d.text((x, y), w, font=f, fill=(255, 200, 40) if key else (255, 255, 255), stroke_width=7, stroke_fill=(0, 0, 0))
            x += wl + sp
    return ov


def hook_banner(text):
    """Big yellow curiosity line, shown from the very first frame of scene 1."""
    f = fnt(92)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if probe.textlength(t, font=f) <= W - 170 or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    lh = 118
    ov = Image.new("RGBA", (W, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for li, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        x, y = (W - tw) / 2, 20 + li * lh
        d.rounded_rectangle([x - 28, y - 6, x + tw + 28, y + 106], 22, fill=(255, 205, 0))
        d.text((x, y), ln, font=f, fill=(25, 12, 5))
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


def make_shade():
    """Vignette, dark gradient behind the captions and the 'GTA 6 NEWS' tag - made once."""
    g = Image.radial_gradient("L").resize((W * 2, H * 2), Image.BILINEAR).crop((W // 2, H // 2, W // 2 + W, H // 2 + H))
    sh = Image.new("RGBA", (W, H), (10, 5, 20, 0))
    sh.putalpha(g.point(lambda v: max(0, int((v - 105) * 0.85))))
    bot = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bot)
    for y in range(1000, H):
        bd.line([(0, y), (W, y)], fill=(0, 0, 0, int(200 * min(1.0, (y - 1000) / 520))))
    sh.alpha_composite(bot)
    d = ImageDraw.Draw(sh)
    small = fnt(44)
    lw = d.textlength(TOPIC["label"], font=small)
    d.rounded_rectangle([(W - lw) / 2 - 30, 190, (W + lw) / 2 + 30, 262], 30, fill=(230, 40, 110, 235))
    d.text(((W - lw) / 2, 202), TOPIC["label"], font=small, fill=(255, 255, 255))
    return sh


AI_STYLE = ("stylized digital illustration, vibrant gaming atmosphere, neon purple and teal lighting, cinematic lighting, "
            "highly detailed, tall vertical 9:16 composition, no text, no letters, no logos, no watermark")


def cf_ready():
    return bool(os.getenv("CF_ACCOUNT_ID") and os.getenv("CF_API_TOKEN"))


_cf_dead = False


def cf_image(prompt, path, w=768, h=1360):
    """One illustration from Cloudflare Workers AI (free daily allowance). Returns True on success."""
    global _cf_dead
    if _cf_dead or not cf_ready():
        return False
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID'].strip()}"
           "/ai/run/@cf/black-forest-labs/flux-2-klein-4b")
    fields = {"prompt": prompt.strip().rstrip(".") + ". " + AI_STYLE, "width": str(w), "height": str(h)}
    for _ in range(2):
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"].strip()},
                              files={k: (None, v) for k, v in fields.items()}, timeout=120)
        except requests.exceptions.RequestException as e:
            print("  picture request failed:", type(e).__name__)
            continue
        if r.status_code in (401, 403):
            print("  Cloudflare rejected the token / account id.")
            _cf_dead = True
            return False
        if r.status_code == 429 or (r.status_code >= 400 and "limit" in r.text.lower()):
            print("  Cloudflare daily allowance used up - using official pictures instead.")
            _cf_dead = True
            return False
        if r.status_code >= 400:
            print("  picture error", r.status_code, r.text[:120])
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


def has_official_assets():
    return CLIPS.exists() and any(p.suffix.lower() in VIDEO_EXT | IMG_EXT for p in CLIPS.rglob("*"))


# words the script can use to pick a matching official picture -> parts of the file path
OFFICIAL_HINTS = {
    "jason": ["jason_duval"], "lucia": ["lucia_caminos"], "couple": ["jason_and_lucia"],
    "vicecity": ["vice_city/"], "city": ["vice_city/", "vice_city_"], "beach": ["leonida_keys"],
    "swamp": ["grassrivers"], "mountains": ["mount_kalaga"], "port": ["port_gellhorn"], "town": ["ambrosia"],
    "cars": ["vapid_stanier", "vintage_vice_city_pack_0"], "fashion": ["exclusive_looks"],
    "characters": ["boobie", "brian", "cal_hampton", "drequan", "raul", "real_dimez"],
    "trailer": ["_video_clip.mp4"], "cover": ["cover_art"],
}


def asset_hints():
    return list(OFFICIAL_HINTS) if has_official_assets() else []


def pick_official(hint, used, prefer_video=False):
    """An official Rockstar picture/clip matching the hint, not used yet in this video."""
    files = [p for p in CLIPS.rglob("*") if p.suffix.lower() in VIDEO_EXT | IMG_EXT]
    if not files:
        return None
    keys = OFFICIAL_HINTS.get((hint or "").lower().replace(" ", ""), [])
    norm = lambda p: p.as_posix().lower().replace(" ", "_")
    match = [p for p in files if any(k in norm(p) for k in keys)] or files
    if prefer_video and any(p.suffix.lower() in VIDEO_EXT for p in match):
        match = [p for p in match if p.suffix.lower() in VIDEO_EXT]
    fresh = [p for p in match if p not in used] or [p for p in files if p not in used] or files
    pick = random.choice(fresh)
    used.add(pick)
    return pick


def list_assets():
    files = [p for p in CLIPS.rglob("*") if p.suffix.lower() in VIDEO_EXT | IMG_EXT]
    if not files:
        raise SystemExit(f"Put official GTA 6 trailer clips / images in {CLIPS} first.")
    return files


def pexels_ready():
    return bool(os.getenv("PEXELS_API_KEY", "").strip())


def pexels_video(query, path, used):
    """Download one free portrait stock video from Pexels for this search. Returns True on success."""
    if not pexels_ready() or not query:
        return False
    try:
        r = requests.get("https://api.pexels.com/videos/search", timeout=30,
                         headers={"Authorization": os.environ["PEXELS_API_KEY"].strip()},
                         params={"query": query, "orientation": "portrait", "size": "medium", "per_page": 15})
        if r.status_code in (401, 403):
            print("  Pexels rejected the key - check PEXELS_API_KEY.")
            return False
        vids = [v for v in r.json().get("videos", []) if v.get("id") not in used and v.get("duration", 0) >= 4]
        if not vids:
            return False
        v = random.choice(vids[:8])
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
        files = [f for f in files if f["height"] >= f["width"]] or files
        files.sort(key=lambda f: abs(f["height"] - 1920))
        if not files:
            return False
        data = requests.get(files[0]["link"], timeout=180)
        data.raise_for_status()
        path.write_bytes(data.content)
        used.append(v["id"])
        return True
    except Exception as e:
        print("  stock video failed:", str(e)[:120])
        return False


def pixabay_ready():
    return bool(os.getenv("PIXABAY_API_KEY", "").strip())


def pixabay_video(query, path, used):
    """Download one free stock video from Pixabay for this search. Returns True on success."""
    if not pixabay_ready() or not query:
        return False
    try:
        r = requests.get("https://pixabay.com/api/videos/", timeout=30,
                         params={"key": os.environ["PIXABAY_API_KEY"].strip(), "q": query[:100],
                                 "per_page": 30, "safesearch": "true", "order": "popular"})
        if r.status_code in (400, 401, 403) and "key" in r.text.lower():
            print("  Pixabay rejected the key - check PIXABAY_API_KEY.")
            return False
        r.raise_for_status()
        vids = [v for v in r.json().get("hits", []) if f"px{v.get('id')}" not in used and v.get("duration", 0) >= 3]
        if not vids:
            return False
        v = random.choice(vids[:12])
        sizes = v.get("videos", {})
        pick = None
        for k in ("medium", "large", "small"):     # medium is ~1080p: sharp enough, quick to download
            f = sizes.get(k) or {}
            if f.get("url") and (k != "large" or f.get("size", 0) < 60_000_000):
                pick = f
                break
        if not pick:
            return False
        data = requests.get(pick["url"], timeout=180)
        data.raise_for_status()
        path.write_bytes(data.content)
        used.append(f"px{v['id']}")
        return True
    except Exception as e:
        print("  Pixabay video failed:", str(e)[:120])
        return False


STOCK_SOURCE = []   # which sites gave today's stock videos, for the description credit


def stock_video(query, path, used):
    """Free stock video: Pexels if that key is set, otherwise Pixabay."""
    if pexels_ready() and pexels_video(query, path, used):
        STOCK_SOURCE.append("Pexels")
        return True
    if pixabay_video(query, path, used):
        STOCK_SOURCE.append("Pixabay")
        return True
    return False


def stock_ready():
    return pexels_ready() or pixabay_ready()


# Real-world shots with the Vice City feel, cut in for 2 seconds before an official GTA picture.
GTA_BROLL = ["miami night", "miami beach", "neon city night", "sports car night", "police car lights",
             "palm trees sunset", "speedboat ocean", "city traffic night", "highway night drive", "nightclub lights",
             "luxury car", "helicopter city", "beach sunset aerial", "night city aerial", "car chase"]


SRC_W, SRC_H = 1296, 2304


class Visual:
    """One scene's picture: a slowly moving still image, or a clip panned across its width."""

    def __init__(self, src, dur, idx):
        self.proc, self.last, self.idx = None, None, idx
        if src.suffix.lower() in IMG_EXT:
            from PIL import ImageEnhance
            im = Image.open(src).convert("RGB")
            s = max(SRC_H / im.height, SRC_W / im.width)
            im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
            im = ImageEnhance.Contrast(im).enhance(1.08)
            self.img = ImageEnhance.Color(im).enhance(1.12)
        else:
            self.img = None
            total = media_duration(src)
            start = random.uniform(0, max(0.0, total - dur - 0.1))
            sweep = (0.2, 0.8) if idx % 2 == 0 else (0.8, 0.2)
            x = f"(iw-ow)*({sweep[0]}+({sweep[1]}-{sweep[0]})*min(1,t/{dur:.3f}))"
            vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:x='{x}':y='(ih-oh)/2',"
                  f"eq=contrast=1.08:saturation=1.15:brightness=-0.03,unsharp=5:5:0.5,fps={FPS},format=rgb24")
            self.proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", str(src),
                                          "-t", f"{dur + 0.2:.2f}", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                         stdout=subprocess.PIPE)

    def frame(self, p, t):
        if self.img is not None:  # Ken Burns on a still
            e = p * p * (3 - 2 * p)
            z = 1.0 + 0.13 * e if self.idx % 2 == 0 else 1.13 - 0.13 * e
            ch = SRC_H / z
            cw = ch * W / H
            fx = (0.25 + 0.5 * e) if self.idx % 3 != 1 else (0.75 - 0.5 * e)
            left = max(0, min(self.img.width - cw, (self.img.width - cw) * fx + 5 * math.sin(t * 0.9)))
            top = max(0, min(self.img.height - ch, (self.img.height - ch) * 0.5 + 5 * math.sin(t * 0.7)))
            return self.img.crop((int(left), int(top), int(left + cw), int(top + ch))).resize((W, H), Image.BILINEAR)
        data = self.proc.stdout.read(W * H * 3)
        if len(data) == W * H * 3:
            self.last = Image.frombytes("RGB", (W, H), data)
        return self.last if self.last is not None else Image.new("RGB", (W, H))

    def close(self):
        if self.proc:
            try:
                self.proc.stdout.close()
                self.proc.kill()
            except Exception:
                pass


def mix_audio(silent, voice, out, music_file=None):
    """Clean up the voice, tuck optional music under it, and finish the video."""
    mastered = silent.parent / "voice_m.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-af",
         "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=90:makeup=3,loudnorm=I=-15:TP=-1.5:LRA=7",
         "-ar", "44100", str(mastered)])
    if not music_file:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(mastered), "-c:v", "copy", "-c:a", "aac",
             "-b:a", "192k", "-shortest", str(out)])
        return
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(mastered), "-stream_loop", "-1", "-i", str(music_file),
         "-filter_complex", "[1:a]asplit[v1][v2];[2:a]aresample=44100,volume=0.40[m];[m][v2]sidechaincompress=threshold=0.03:ratio=9:attack=15:release=500[d];"
         "[v1][d]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)])


def build_video(scenes, work, out, assets=None, hook_text=""):
    """scenes: list of {"caption": str}; work/v{i}.mp3 must already exist."""
    pool = [s["asset"] for s in scenes if s.get("asset")]
    if assets is None:
        if all(s.get("asset") for s in scenes) or (pool and not has_official_assets()):
            for s in scenes:                     # reuse today's stock / AI visuals for any scene without one
                s.setdefault("asset", random.choice(pool))
            assets = []
        else:
            assets = list_assets()
    assets = list(assets)
    random.shuffle(assets)
    durs, wavs = [], []
    for i in range(len(scenes)):
        d = media_duration(work / f"v{i}.mp3") + 0.3
        durs.append(d)
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / f"v{i}.mp3"), "-af", "apad", "-t", f"{d:.3f}",
             "-ar", "22050", "-ac", "1", str(work / f"s{i}.wav")])
        wavs.append(work / f"s{i}.wav")
    lst = work / "wavs.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in wavs), encoding="utf-8")
    voice = work / "voice.wav"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(voice)])
    total = sum(durs)
    words = [s["caption"].split() for s in scenes]
    shade = make_shade()
    hook_img = hook_banner(hook_text.upper()) if hook_text else None
    sub_img = subscribe_card(fnt)
    silent = work / "silent.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    print(f"Rendering about {int(total * FPS)} frames. Please keep this window open ...")
    t_start = 0.0
    for i in range(len(scenes)):
        dur = durs[i]
        n = int(round(dur * FPS))
        vis = Visual(scenes[i].get("asset") or assets[i % len(assets)], dur, i)
        bl, vis_b = 0.0, None
        if scenes[i].get("broll"):
            bl = min(2.2, dur * 0.45)
            try:
                vis_b = Visual(Path(scenes[i]["broll"]), bl, i + 1)
            except Exception:
                bl, vis_b = 0.0, None
        cap_key, cap_img = None, None
        print(f"  scene {i + 1}/{len(scenes)}", flush=True)
        for k in range(n):
            lt = k / FPS
            t = t_start + lt
            if vis_b is not None and lt < bl:
                fr = vis_b.frame(lt / bl, t)
            else:
                fr = vis.frame(min(1.0, max(0.0, lt - bl) / max(0.1, dur - bl)), t)
            cut = lt if lt < bl or not bl else lt - bl     # time since the last cut
            if cut < 0.3:                                  # punch-in zoom on every cut
                z = 1.0 + 0.09 * (1 - cut / 0.3) ** 2
                cw, chh = int(W / z), int(H / z)
                dx = dy = 0
                if i == 0 and lt < 0.3:                    # small camera shake on the opening
                    dx, dy = int(14 * math.sin(lt * 90)), int(10 * math.cos(lt * 70))
                x0 = max(0, min(W - cw, (W - cw) // 2 + dx))
                y0 = max(0, min(H - chh, (H - chh) // 2 + dy))
                fr = fr.crop((x0, y0, x0 + cw, y0 + chh)).resize((W, H), Image.BILINEAR)
            fr = fr.convert("RGBA")
            fr.alpha_composite(shade)
            wi = word_index(words[i], lt, dur)
            if (i, wi) != cap_key:
                cap_key, cap_img = (i, wi), caption_layer(words[i], wi)
            pop = min(1.0, lt / 0.16)
            fr.alpha_composite(cap_img, (0, int(1480 - cap_img.height + (1 - pop) * 26)))
            if i == len(scenes) - 1:
                pop2 = min(1.0, lt / 0.25)
                fr.alpha_composite(sub_img, (0, int(1560 + (1 - pop2) * 60)))
            if i == 0 and hook_img is not None:
                a = min(1.0, (dur - lt) / 0.25)
                hi = hook_img if a >= 1 else Image.blend(Image.new("RGBA", hook_img.size, (0, 0, 0, 0)), hook_img, a)
                fr.alpha_composite(hi, (0, 290))
            ImageDraw.Draw(fr).rounded_rectangle([60, 70, 60 + int((W - 120) * t / total) + 1, 78], 4, fill=(255, 205, 0))
            if cut < 0.14:  # quick white flash on every cut
                flash = Image.new("RGBA", (W, H), (255, 255, 255, int(120 * (1 - cut / 0.14))))
                fr.alpha_composite(flash)
            ff.stdin.write(fr.convert("RGB").tobytes())
        vis.close()
        if vis_b is not None:
            vis_b.close()
        t_start += n / FPS
    ff.stdin.close()
    ff.wait()
    tracks = [p for p in MUSIC.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a"}] if MUSIC.exists() else []
    print("Mixing voice ...")
    mix_audio(silent, voice, out, random.choice(tracks) if tracks else None)
    return out


# ------------------------------------------------------------------ 5. approval (Telegram)
def tg(method, **kw):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    for attempt in range(4):       # a slow network once must not lose the whole video
        try:
            for f in (kw.get("files") or {}).values():
                if hasattr(f, "seek"):
                    f.seek(0)
            r = requests.post(f"https://api.telegram.org/bot{token}/{method}", timeout=300, **kw)
            break
        except requests.exceptions.RequestException as e:
            if attempt == 3:
                raise RuntimeError(f"Telegram {method} failed: {type(e).__name__}") from None
            print(f"  Telegram {method} network problem - retrying", flush=True)
            time.sleep(15)
    if not r.ok:  # raise a clean error that never includes the bot token
        raise RuntimeError(f"Telegram {method} failed: {r.status_code} {r.text[:200]}")
    return r.json()


def send_for_approval(vid, item):
    kb = {"inline_keyboard": [[{"text": f"✅ Approve (uploads {review.upload_privacy().upper()})", "callback_data": f"ok:{vid}"},
                               {"text": "❌ Reject", "callback_data": f"no:{vid}"}]]}
    v = item.get("meta", {}).get("verification", {})
    check = f"Story check: {v['level']} - {v.get('reason', '')}\n" if v.get("level") else ""
    links = "\n".join(s.get("url", "") for s in item.get("meta", {}).get("sources", [])[:3] if s.get("url"))
    cap = (check + item["title"] + "\n\n" + item["description"] + ("\n\nSources:\n" + links if links else ""))[:1000]
    with open(item["path"], "rb") as f:
        tg("sendVideo", data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "caption": cap,
                              "reply_markup": json.dumps(kb), "supports_streaming": "true"},
           files={"video": f})


def say(chat, text):
    tg("sendMessage", data={"chat_id": chat, "text": text, "disable_web_page_preview": "true"})


def handle(action, vid, chat, message):
    state = load_state()
    item = state["pending"].pop(vid, None)
    try:
        tg("editMessageReplyMarkup", data={"chat_id": chat, "message_id": message, "reply_markup": "{}"})
    except Exception:
        pass  # removing the buttons is cosmetic; never let it block the post
    if not item:
        return say(chat, "That video was already handled.")
    save_state(state)
    if action == "no":
        return say(chat, "Rejected. Nothing was posted.")
    if not cloud.fetch_video(item, OUT):
        return cloud.wait_for_video(item, vid, message, load_state, save_state, say, chat)
    st = load_state()
    dup = review.already_uploaded(st, vid, item["path"])
    if dup:
        return say(chat, f"Not uploaded again - this video is already on YouTube: https://studio.youtube.com/video/{dup}/edit")
    try:
        privacy = review.upload_privacy()
        item["tags_sent"] = clean_tags(item.get("tags"))
        sched = schedule_time(item.get("publish_at"))
        yt_id = youtube_upload(item["path"], item["title"], item["description"], item.get("tags"), privacy=privacy, publish_at=sched)
        st = load_state()
        review.remember_upload(st, vid, item["path"], yt_id)
        save_state(st)
        item["thumbnail_status"] = set_thumbnail(yt_id, item)
        try:
            rec = review.on_uploaded(yt_id, item, privacy)
            if sched:
                rec["status"], rec["publish_at"] = review.SCHEDULED, sched
                review.save_record(rec); review.write_video_report(rec); review.write_dashboard()
        except Exception as e:
            print("Could not write the review record:", str(e)[:200])
        if sched:
            when = item["publish_at"][11:16]
            return say(chat, f"Uploaded and SCHEDULED - it goes public by itself at {when} IST (your topic's publish time).\n"
                             f"Change or cancel in YouTube Studio: https://studio.youtube.com/video/{yt_id}/edit\n\n"
                             f"For Instagram + Facebook: save the video above and post it as a Reel with this caption:\n\n"
                             f"{item['title']}\n\n{item['description']}")
        if item.get("publish_at"):
            say(chat, "Your topic's publish time has already passed, so it was uploaded PRIVATE instead.")
        say(chat, f"Uploaded to YouTube as {privacy.upper()} - status: {review.PENDING if privacy == 'private' else review.PUBLISHED}.\n"
                  f"Review / publish it in YouTube Studio: https://studio.youtube.com/video/{yt_id}/edit\n"
                  f"(The studio never makes it public by itself.)\n\n"
                  f"For Instagram + Facebook after review: save the video above and post it as a Reel with this caption:\n\n"
                  f"{item['title']}\n\n{item['description']}")
    except Exception as e:
        msg = str(e)
        if "invalid_grant" in msg or "RefreshError" in type(e).__name__ or "expired" in msg.lower():
            say(chat, ("YouTube login has expired, so nothing was uploaded (the video is kept). Fix: on your PC double-click "
                       "login_youtube.bat in gta6-studio, sign in, then put the new token.json into the GitHub secret GTA_YT_TOKEN.")
                      if cloud.IN_CLOUD else "YouTube login expired. Double-click login_youtube.bat on your PC, sign in, then tap Approve again.")
            state = load_state()
            state["pending"][vid] = item  # keep the video so Approve works again after re-login
            save_state(state)
            send_for_approval(vid, item)
        else:
            say(chat, f"YouTube upload failed: {msg[:300]}")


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
            if not cq or str(cq["message"]["chat"]["id"]) != chat:  # only YOU can approve
                continue
            action, vid = cq["data"].split(":", 1)
            try:
                tg("answerCallbackQuery", data={"callback_query_id": cq["id"]})
            except Exception:
                pass  # stale tap from while the bot was off: Telegram rejects the answer, ignore it
            try:
                handle(action, vid, chat, cq["message"]["message_id"])
            except Exception as e:
                print("Could not handle tap:", str(e)[:200])


# ------------------------------------------------------------------ 6. posting (YouTube)
def youtube_creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    scopes = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE)) if TOKEN_FILE.exists() else None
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


def clean_tags(tags):
    clean, total = [], 0
    for t in (tags or []) + BASE_TAGS:  # YouTube limits the tag list to about 500 characters
        t = str(t).strip().lower()
        if t and t not in clean and total + len(t) + 1 < 450:
            clean.append(t)
            total += len(t) + 1
    return clean


def youtube_service():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=youtube_creds())


def schedule_time(publish_at):
    """Your brief's publish time (e.g. 2026-12-24T19:00:00+05:30) as YouTube's UTC time, or None if it is missing or too close / past."""
    if not publish_at:
        return None
    import datetime as _dt
    try:
        t = _dt.datetime.fromisoformat(publish_at)
    except ValueError:
        return None
    now = _dt.datetime.now(_dt.timezone.utc)
    if t.tzinfo is None or t - now < _dt.timedelta(minutes=10):
        return None
    return t.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def youtube_upload(path, title, description, tags=None, privacy=None, publish_at=None):
    """Uploads PRIVATE by default (review.upload_privacy). Sets publishAt ONLY when you put a publish time in your own topic brief."""
    from googleapiclient.http import MediaFileUpload
    yt = youtube_service()
    clean = clean_tags(tags)
    privacy = privacy or review.upload_privacy()
    body = {"snippet": {"title": title[:100], "description": description, "categoryId": "20", "tags": clean,
                        "defaultLanguage": "hi", "defaultAudioLanguage": "hi"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    if publish_at:
        body["status"].update({"privacyStatus": "private", "publishAt": publish_at})
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def make_thumbnail(video, out):
    """A still from second 1.2 (the hook text is already on screen), 720x1280 JPEG under 2 MB."""
    try:
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.2", "-i", str(video), "-frames:v", "1",
             "-vf", "scale=720:1280", "-q:v", "3", str(out)])
        return out if Path(out).exists() else None
    except Exception as e:
        print("Thumbnail not made:", str(e)[:120])
        return None


def set_thumbnail(video_id, item):
    p = Path(item.get("thumb") or "")
    if p.name and not p.exists():
        p = OUT / p.name           # on GitHub the file comes back from the run's artifact into output/
    if not p.name or not p.exists():
        return "not set (no thumbnail file)"
    try:
        from googleapiclient.http import MediaFileUpload
        youtube_service().thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(p), mimetype="image/jpeg")).execute()
        return "set (frame with hook text)"
    except Exception as e:
        print("Thumbnail upload skipped:", str(e)[:160])
        return "generated, not accepted by YouTube: " + str(e)[:80]


# ------------------------------------------------------------------ official assets
BASE = "https://media-rockstargames-com.akamaized.net/VI/downloads/"
ASSET_ZIPS = {
    "screenshots": BASE + "screenshots/GTAVI_Screenshots.zip",
    "clips": BASE + "videos/GTAVI_Videos.zip",
    "vintage_vice_city": BASE + "screenshots/GTAVI_Vintage_Vice_City_Pack.zip",
}


def get_official_assets():
    """Download the official GTA VI media Rockstar offers for download on rockstargames.com/VI/media."""
    import zipfile
    tmp = ROOT / "assets" / "_downloads"
    tmp.mkdir(parents=True, exist_ok=True)
    for name, url in ASSET_ZIPS.items():
        dest = CLIPS / name
        if dest.exists() and any(dest.rglob("*")):
            print(f"{name}: already there, skipping")
            continue
        zpath = tmp / (name + ".zip")
        print(f"Downloading {name} ...")
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(zpath, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(dest)
        zpath.unlink()
        print(f"{name}: done")
    print("All official assets are in", CLIPS)


# ------------------------------------------------------------------ main flow
BRIEF_FILE = ROOT / "next_topic.json"   # your own topic for the next video (used once, then removed)
BRIEF = {}


def make():
    if cloud.already_made(load_state()):
        return print("This slot's video was already made - nothing to do.")
    global TOPIC, BRIEF, BRIEF_FILE
    state = load_state()
    BRIEF = {}
    slot_file = ROOT / "briefs" / (cloud.slot_name() + ".json")   # your topic for this exact slot, e.g. briefs/2027-01-02-b.json
    if slot_file.exists():
        BRIEF_FILE = slot_file
    else:
        BRIEF_FILE = ROOT / "next_topic.json"
    if BRIEF_FILE.exists():
        try:
            BRIEF = json.loads(BRIEF_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            print("next_topic.json could not be read:", e)
    if BRIEF.get("slot") and not cloud.slot_name().endswith(BRIEF["slot"]):
        print(f"Your topic is saved for the {BRIEF['slot']} video - making a normal video now.")
        BRIEF = {}
    if BRIEF.get("query"):
        TOPIC = next(t for t in TOPICS if t["key"] == "gta")
        try:
            news = [n for n in fetch_news(limit=15, query=BRIEF["query"]) if n["title"] not in state["used"]]
            news = check_sources(news) if news else []
        except Exception as e:
            print("News search for your topic failed:", str(e)[:120])
            news = []
        if news:
            print("Your topic:", BRIEF["query"], flush=True)
            return make_from(news, state, brief=True)
        print("No checked headlines for your topic - making today's normal video and keeping your topic for later.")
        BRIEF = {}
    slot = state.get("slot_i", -1) + 1
    today = SCHEDULE[slot % len(SCHEDULE)].strip()
    keys = [t["key"] for t in TOPICS]
    start = keys.index(today) if today in keys else state.get("topic_i", -1) + 1
    state["slot_i"] = slot
    news = []
    for k in range(len(TOPICS)):          # today's topic; if it has no fresh news, the next one
        TOPIC = TOPICS[(start + k) % len(TOPICS)]
        if TOPIC["key"] == "gta" and os.getenv("SKIP_GTA", "").lower() in ("1", "yes", "on", "true"):
            continue
        try:
            news = [n for n in fetch_news() if not review.is_duplicate_topic(n["title"], state)]
            news = check_sources(news) if news else []
        except Exception as e:
            print("News search failed:", str(e)[:120])
            news = []
        if news:
            state["topic_i"] = (start + k) % len(TOPICS)
            break
    if not news:
        print("No fresh headlines today.")
        return
    print("Today's topic:", TOPIC["label"], flush=True)
    return make_from(news, state)


def make_from(news, state, brief=False):
    data = write_script(news, trending_titles())
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    work = OUT / stamp
    work.mkdir(parents=True, exist_ok=True)
    for i, sc in enumerate(data["scenes"]):
        make_voice(sc["hindi"], work / f"v{i}.mp3")
    n_official = 0
    if has_official_assets() and TOPIC["key"] == "gta":
        used_off = set()
        for i, sc in enumerate(data["scenes"]):
            if sc.get("visual") == "official" or i == 0:
                pick = pick_official(sc.get("asset_hint"), used_off, prefer_video=(i == 0))
                if pick:
                    sc["asset"] = pick
                    n_official += 1
    n_stock = 0
    used_stock = state.setdefault("pexels_used", [])
    for i, sc in enumerate(data["scenes"]):
        if sc.get("asset"):
            continue
        if sc.get("visual") == "stock" or (sc.get("visual") == "official" and (TOPIC["key"] != "gta" or not has_official_assets())):
            p = work / f"stock{i}.mp4"
            if stock_video(sc.get("stock_query") or "gamer playing video game", p, used_stock):
                sc["asset"] = p
                n_stock += 1
            elif not sc.get("image_prompt"):
                sc["visual"], sc["image_prompt"] = "ai", f"{sc.get('stock_query') or 'video games'}, gaming scene"
    n_broll = 0
    if TOPIC["key"] == "gta" and stock_ready():   # 2-second real-world cutaways inside the middle scenes
        mids = [i for i, sc in enumerate(data["scenes"]) if 0 < i < len(data["scenes"]) - 1
                and sc.get("asset") and Path(sc["asset"]).suffix.lower() in IMG_EXT]
        queries = random.sample(GTA_BROLL, len(GTA_BROLL))
        for i in mids[1::2][:2] or mids[:2]:
            p = work / f"broll{i}.mp4"
            if stock_video(queries.pop(), p, used_stock):
                data["scenes"][i]["broll"] = p
                n_broll += 1
    n_stock += n_broll
    if n_stock:
        print(f"Stock videos: {n_stock}")
    n_ai = 0
    if cf_ready():
        for i, sc in enumerate(data["scenes"]):
            if not sc.get("asset") and sc.get("image_prompt"):
                p = work / f"ai{i}.png"
                if cf_image(sc["image_prompt"], p):
                    sc["asset"] = p
                    n_ai += 1
        print(f"AI illustrations made: {n_ai}")
    video = build_video(data["scenes"], work, OUT / f"{stamp}.mp4", hook_text=(data.get("hook_text") or "").strip())
    used_item = data.get("_used") or {}
    check = used_item.get("check", {})
    source = used_item.get("outlet") or (data["headline_used"].rsplit(" - ", 1)[-1].strip() if " - " in data["headline_used"] else "")
    level = check.get("level", "REPORTED")
    status_line = {"CONFIRMED": "Status: Confirmed news", "REPORTED": f"Status: Reported by {source}" if source else "Status: Reported",
                   "RUMOUR": "Status: RUMOUR / LEAK - not confirmed by Rockstar Games"}.get(level, "")
    desc_main = data["description"]
    if level == "RUMOUR" and not desc_main.lower().startswith("rumour"):
        desc_main = "Rumour: " + desc_main
    src_line = f"\n\n{status_line}" + (f"\nSource: {source}" if source else "")
    thumb = make_thumbnail(video, OUT / f"{stamp}_thumb.jpg")
    item = {"path": str(video), "title": data["title"], "tags": data.get("tags", []), "stamp": stamp,
            "publish_at": BRIEF.get("publish_at") if brief else None,
            "thumb": str(thumb) if thumb else "",
            "meta": {"topic": TOPIC["label"], "hook_text": data.get("hook_text", ""), "hashtags": data.get("hashtags", []),
                     "scenes": [{k: sc.get(k, "") for k in ("hindi", "caption", "visual", "asset_hint")} for sc in data["scenes"]],
                     "verification": {"level": level, "reason": check.get("reason", ""), "outlets": check.get("outlets", [])},
                     "source": {"headline": data["headline_used"], "outlet": source, "url": used_item.get("link", ""),
                                "outlet_site": used_item.get("source_url", ""), "published": used_item.get("date", "")},
                     "sources": check.get("links", [])},
            "description": f"{desc_main}{src_line}" + ("\n\nSome illustrations are AI-generated and are not game footage." if n_ai else "") + ("\nGTA VI media: Rockstar Games (official press kit)." if n_official else "") + (f"\nStock videos: {', '.join(sorted(set(STOCK_SOURCE)))}." if n_stock and STOCK_SOURCE else "") + f"\n\n{CHANNEL_LINE}\n\n{' '.join(data['hashtags'])} #Shorts"}
    topic_i, slot_i = state.get("topic_i"), state.get("slot_i")
    state = load_state()
    state["topic_i"], state["slot_i"] = topic_i, slot_i
    state["pexels_used"] = used_stock[-300:]
    state["used"].append(data["headline_used"])
    state["pending"][stamp] = cloud.tag_item(item)
    cloud.mark_made(state)
    save_state(state)
    send_for_approval(stamp, item)
    print("Video sent to your Telegram for approval:", video, f"[{level}]")
    if brief and BRIEF_FILE.exists():
        BRIEF_FILE.unlink()          # your topic is done; the next videos pick topics by themselves again


def selftest():
    """Offline test of the video look: made-up pictures and beep voices (no internet or keys needed)."""
    work = OUT / "selftest"
    work.mkdir(parents=True, exist_ok=True)
    from PIL import ImageDraw as _D
    imgs = []
    for k, (c0, c1) in enumerate((((255, 120, 60), (60, 20, 90)), ((20, 160, 200), (250, 220, 120)))):
        im = Image.new("RGB", (3840, 2160))
        d = _D.Draw(im)
        for y in range(2160):
            t = y / 2159
            d.line([(0, y), (3840, y)], fill=tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3)))
        for x in range(200, 3800, 420):
            d.rectangle([x, 900 + (x % 5) * 40, x + 260, 2160], fill=(20, 20, 30))
        p = work / f"img{k}.jpg"
        im.save(p)
        imgs.append(p)
    clip = work / "clip.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=8", "-pix_fmt", "yuv420p", str(clip)])
    lines = [("GTA 6 ka naya trailer aa gaya", "GTA 6 ka naya TRAILER aa gaya"), ("Rockstar ne kuch bada dikhaya hai", "Rockstar ne kuch BADA dikhaya hai"),
             ("Aisi aur khabron ke liye follow karo", "Aisi aur KHABRON ke liye follow karo")]
    scenes = []
    for i, (h, c) in enumerate(lines):
        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=140:duration={len(h.split()) * 0.4:.2f}",
             "-af", "tremolo=f=5:d=0.95,volume=0.6", str(work / f"v{i}.mp3")])
        scenes.append({"caption": c})
    out = build_video(scenes, work, OUT / "selftest.mp4", [imgs[0], clip, imgs[1]])
    print("Test video written:", out)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        selftest()
    elif cmd == "login":
        youtube_creds()
        print("YouTube connected.")
    elif cmd == "assets":
        get_official_assets()
    elif cmd == "chatid":
        ups = tg("getUpdates")["result"]
        chats = [u["message"]["chat"] for u in ups if "message" in u]
        if not chats:
            raise SystemExit("No message found. Open your bot in Telegram, press Start, send 'hi', then run this again.")
        cid = str(chats[-1]["id"])
        env = ROOT / ".env"
        lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
        lines = [("TELEGRAM_CHAT_ID=" + cid) if l.startswith("TELEGRAM_CHAT_ID=") else l for l in lines]
        if not any(l.startswith("TELEGRAM_CHAT_ID=") for l in lines):
            lines.append("TELEGRAM_CHAT_ID=" + cid)
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        say(cid, "Connected. Your studio can now send videos here for approval.")
        print("Saved TELEGRAM_CHAT_ID to .env and sent you a confirmation message in Telegram.")
    elif cmd == "sync":          # read real status / metadata of every uploaded video from YouTube (read-only)
        try:
            n = review.sync(youtube_service())
            print(f"Synced with YouTube: {n} video(s) changed.")
        except Exception as e:
            print("Sync skipped:", str(e)[:200])
            review.write_dashboard()
    elif cmd == "report":        # python studio.py report [pending|all|VIDEO_ID]
        for p in review.export_report(sys.argv[2] if len(sys.argv) > 2 else "pending"):
            print("Report:", p)
    elif cmd == "publish":       # python studio.py publish VIDEO_ID [2026-12-25T18:00] - publish now, or schedule
        vid_ = sys.argv[2]
        at = sys.argv[3] if len(sys.argv) > 3 else None
        try:
            review.publish(youtube_service(), vid_, at)
            print("Scheduled for", at) if at else print("Published", vid_)
            review.sync(youtube_service())
        except Exception as e:
            msg = str(e)
            if "insufficient" in msg.lower() or "403" in msg:
                print("This login may only upload. To publish/schedule from here, log in again with the "
                      "youtube.force-ssl permission, or use YouTube Studio / your SEO tool.")
            raise SystemExit(f"Publish failed: {msg[:300]}")
    elif cmd == "poll":
        cloud.poll_once(tg, handle, load_state, save_state, say)
    elif cmd == "make":
        make()
        cloud.listen(tg, handle, load_state, save_state, say)
    elif cmd == "bot":
        bot()
    elif cmd == "daily":
        make()
        bot(max_hours=3)
    else:
        print(__doc__)
