"""News source check for the GTA channel.

Every headline gets a story-check label before the AI may use it:
  CONFIRMED  - from Rockstar / Take-Two themselves, or carried by 2+ trusted outlets with no rumour words
  REPORTED   - one trusted outlet (or 2+ other outlets) and no rumour words; said as "report ke mutabik"
  RUMOUR     - leak / insider / "reportedly" style story; must be called a rumour in the video, title and description
  UNVERIFIED - one unknown site, nothing else carries it; never used for a video
"""
import re
from urllib.parse import urlparse

OFFICIAL = {"rockstargames.com", "newswire.rockstargames.com", "take2games.com", "ir.take2games.com", "support.rockstargames.com"}
OFFICIAL_NAMES = ("rockstar games", "take-two", "take two interactive")
TRUSTED = {
    "ign.com", "gamespot.com", "polygon.com", "kotaku.com", "eurogamer.net", "theverge.com", "bloomberg.com", "reuters.com",
    "videogameschronicle.com", "pcgamer.com", "gamesradar.com", "pushsquare.com", "purexbox.com", "theguardian.com",
    "bbc.com", "bbc.co.uk", "cnbc.com", "forbes.com", "variety.com", "hollywoodreporter.com", "gamesindustry.biz",
    "rockpapershotgun.com", "windowscentral.com", "xbox.com", "playstation.com", "blog.playstation.com", "news.xbox.com",
    "indiatoday.in", "ndtv.com", "hindustantimes.com", "timesofindia.indiatimes.com", "indianexpress.com", "livemint.com",
    "economictimes.indiatimes.com", "thehindu.com", "news18.com", "gadgets360.com", "techradar.com", "engadget.com",
    "wired.com", "axios.com", "apnews.com", "dexerto.com", "gamerant.com", "thegamer.com", "screenrant.com",
    "esportsinsider.com", "afkgaming.com", "talkesport.com", "sportskeeda.com", "insider-gaming.com",
}
# these outlets mostly carry leaks / speculation: never enough on their own to call a story confirmed
RUMOUR_HEAVY = {"insider-gaming.com", "gamerant.com", "thegamer.com", "screenrant.com", "sportskeeda.com", "dexerto.com"}
RUMOUR_WORDS = re.compile(
    r"\b(leak(s|ed)?|rumou?r(s|ed)?|reportedly|allegedly|insider|could|might|may be|tipped|hint(s|ed)?|theor(y|ies)|"
    r"speculat\w*|fans? (think|believe|spot|found|discover)\w*|unconfirmed|claims?|apparently|possibly|datamin\w*|"
    r"according to (a |an )?(leak|insider|rumou?r|source))\b", re.I)


def domain(url):
    try:
        d = urlparse(url).netloc.lower()
        return d[4:] if d.startswith("www.") else d
    except Exception:
        return ""


def is_official(item):
    d = domain(item.get("source_url", ""))
    return d in OFFICIAL or any(d.endswith("." + o) for o in OFFICIAL) or \
        any(n in (item.get("outlet") or "").lower() for n in OFFICIAL_NAMES)


def is_trusted(item):
    d = domain(item.get("source_url", ""))
    return d in TRUSTED or any(d.endswith("." + t) for t in TRUSTED)


def _related(a, b, key_words):
    ka, kb = key_words(a), key_words(b)
    if not ka or not kb:
        return False
    common = ka & kb
    return len(common) >= 3 or len(common) / max(1, min(len(ka), len(kb))) >= 0.6


def classify(item, pool, key_words):
    """Label one headline using the other headlines in `pool` (same news search + any extra corroboration search)."""
    head = item.get("title", "")
    outlets = {}
    for o in pool:
        if o is item or _related(head, o.get("title", ""), key_words):
            outlets[(o.get("outlet") or domain(o.get("source_url", "")) or "?").lower()] = o
    trusted = [o for o in outlets.values() if is_trusted(o) and domain(o.get("source_url", "")) not in RUMOUR_HEAVY]
    official = [o for o in outlets.values() if is_official(o)]
    rumour = bool(RUMOUR_WORDS.search(head)) or (outlets and all(domain(o.get("source_url", "")) in RUMOUR_HEAVY
                                                                 for o in outlets.values()))
    names = sorted({(o.get("outlet") or domain(o.get("source_url", ""))) for o in outlets.values()})
    if official and not RUMOUR_WORDS.search(head):
        level, why = "CONFIRMED", "official Rockstar / Take-Two source"
    elif rumour:
        level, why = "RUMOUR", "leak / rumour wording or only rumour sites" + (f" ({', '.join(names)})" if names else "")
    elif len(trusted) >= 2:
        level, why = "CONFIRMED", f"{len(trusted)} trusted outlets: " + ", ".join(sorted({o.get('outlet') or '' for o in trusted}))
    elif trusted or len(outlets) >= 2:
        level, why = "REPORTED", "reported by " + ", ".join(names)
    else:
        level, why = "UNVERIFIED", f"only {names[0] if names else 'one unknown site'}; no other outlet carries it"
    return {"level": level, "reason": why, "outlets": names,
            "links": [{"headline": o.get("title", ""), "outlet": o.get("outlet", ""), "url": o.get("link", ""),
                       "outlet_site": o.get("source_url", ""), "published": o.get("date", "")} for o in outlets.values()]}


LABEL_RULE = """
STORY CHECK: every headline above starts with a label. [CONFIRMED] = official or carried by 2+ trusted outlets: you may say it as fact.
[REPORTED] = one trusted outlet: say "report ke mutabik" once. [RUMOUR] = leak/rumour: scene 1 or 2 MUST say "rumour hai" or "leak ke
hisaab se", the title MUST contain the word "Rumour" or "Leak", and the description must start with "Rumour:". Never turn a rumour into a
fact, never mix a rumour's details into a confirmed story. Copy the label of the headline you use into "story_check"."""

RUMOUR_SAID = re.compile(r"rumou?r|leak|अफवाह|लीक|रयूमर|रूमर|अनुमान|दावा|kehna hai|maanna hai|मानना", re.I)


def rumour_mentioned(scenes):
    text = " ".join((s.get("hindi", "") + " " + s.get("caption", "")) for s in scenes[:2])
    return bool(RUMOUR_SAID.search(text))
