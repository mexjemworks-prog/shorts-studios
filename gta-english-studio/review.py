"""SEO review layer for the GTA channel.

- Uploads go to YouTube as PRIVATE (never auto-public, never scheduled by the studio).
- Every upload gets a record in videos/<video_id>.json (video id, upload date, news sources, script, transcript,
  metadata, verification) and a readable report in reports/<video_id>.md.
- DASHBOARD.md lists every video with its status, starting as "SEO Review Pending".
- `sync` reads each video's real status from YouTube, so when an external authorised tool (or you in YouTube Studio)
  edits the metadata, publishes or schedules a video, the dashboard follows. The studio never overwrites those edits.
- `report` exports a review report (Markdown + JSON + CSV) for pending / all / one video.
- `publish` is an optional built-in tool to publish or schedule one video (needs a login with the youtube.force-ssl scope).
- Duplicate guards: the same video file or the same pending item is never uploaded twice; topics are compared by
  meaning (word overlap), not only exact text.
"""
import csv
import datetime
import hashlib
import io
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).parent
VIDEOS = ROOT / "videos"
REPORTS = ROOT / "reports"
DASHBOARD = ROOT / "DASHBOARD.md"
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

PENDING = "SEO Review Pending"
SCHEDULED = "Scheduled"
PUBLISHED = "Published"
UNLISTED = "Unlisted"
REMOVED = "Removed from YouTube"
ICON = {PENDING: "🟡", SCHEDULED: "🔵", PUBLISHED: "🟢", UNLISTED: "⚪", REMOVED: "⚫"}


def upload_privacy():
    """Private unless GTA_UPLOAD_PRIVACY is set explicitly. YT_PRIVACY (old setting) is ignored on purpose."""
    p = os.getenv("GTA_UPLOAD_PRIVACY", "private").strip().lower()
    return p if p in ("private", "unlisted", "public") else "private"


# ------------------------------------------------------------------ duplicates
STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "is", "are", "was", "with", "at", "by", "from", "as",
        "it", "its", "this", "that", "be", "has", "have", "new", "gta", "6", "vi", "grand", "theft", "auto", "rockstar",
        "games", "game", "news", "update", "report", "reports", "says", "could", "will", "after", "about", "how", "why",
        "what", "when", "you", "your", "all", "more", "first", "just", "now", "here", "everything", "know"}


def strip_outlet(headline):
    return headline.rsplit(" - ", 1)[0] if " - " in headline else headline


def key_words(text):
    words = re.findall(r"[a-z0-9]+", strip_outlet(text).lower())
    return {w for w in words if w not in STOP and len(w) > 1}


def similar(a, b, threshold=0.6):
    ka, kb = key_words(a), key_words(b)
    if not ka or not kb:
        return False
    return len(ka & kb) / len(ka | kb) >= threshold or (len(ka & kb) >= 4 and len(ka & kb) / min(len(ka), len(kb)) >= 0.8)


def is_duplicate_topic(headline, state, days=30):
    """True when this headline is the same story as one already used or already uploaded."""
    used = list(state.get("used", []))[-200:]
    recent = [r.get("source", {}).get("headline", "") for r in all_records()
              if _age_days(r.get("upload_date")) <= days]
    return any(headline == u or similar(headline, u) for u in used + recent if u)


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def already_uploaded(state, stamp, path):
    """Returns the existing YouTube id when this pending item or this exact file was uploaded before."""
    up = state.get("uploaded", {})
    if stamp in up:
        return up[stamp]
    try:
        h = file_hash(path)
    except Exception:
        return None
    for vid, rec_hash in state.get("uploaded_hashes", {}).items():
        if rec_hash == h:
            return vid
    return None


def remember_upload(state, stamp, path, video_id):
    state.setdefault("uploaded", {})[stamp] = video_id
    try:
        state.setdefault("uploaded_hashes", {})[video_id] = file_hash(path)
    except Exception:
        pass
    state["uploaded"] = dict(list(state["uploaded"].items())[-500:])
    state["uploaded_hashes"] = dict(list(state["uploaded_hashes"].items())[-500:])


# ------------------------------------------------------------------ records
def _now():
    return datetime.datetime.now(IST).isoformat(timespec="seconds")


def _age_days(iso):
    try:
        t = datetime.datetime.fromisoformat(iso)
        return (datetime.datetime.now(IST) - t).total_seconds() / 86400
    except Exception:
        return 9999


def record_path(video_id):
    return VIDEOS / f"{video_id}.json"


def load_record(video_id):
    p = record_path(video_id)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save_record(rec):
    VIDEOS.mkdir(exist_ok=True)
    record_path(rec["video_id"]).write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")


def all_records():
    if not VIDEOS.exists():
        return []
    out = []
    for p in VIDEOS.glob("*.json"):
        if p.name == "index.json":
            continue
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return sorted(out, key=lambda r: r.get("upload_date", ""), reverse=True)


def build_record(video_id, item, privacy):
    """Everything about one upload, in one file. `item` is the pending item the studio built in make()."""
    meta = item.get("meta", {})
    scenes = meta.get("scenes", [])
    return {
        "video_id": video_id,
        "url": f"https://youtube.com/shorts/{video_id}",
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit",
        "upload_date": _now(),
        "uploaded_privacy": privacy,
        "status": PENDING if privacy == "private" else (UNLISTED if privacy == "unlisted" else PUBLISHED),
        "status_checked": _now(),
        "stamp": item.get("stamp", ""),
        "topic": meta.get("topic", ""),
        "source": meta.get("source", {}),
        "sources": meta.get("sources", []),
        "verification": meta.get("verification", {}),
        "script": [{"scene": i + 1, "voice_hindi": s.get("hindi", ""), "caption": s.get("caption", ""),
                    "visual": s.get("visual", ""), "asset_hint": s.get("asset_hint", "")} for i, s in enumerate(scenes)],
        "transcript": " ".join(s.get("hindi", "") for s in scenes).strip(),
        "transcript_roman": " ".join(s.get("caption", "") for s in scenes).strip(),
        "metadata": {
            "title": item.get("title", ""),
            "description": item.get("description", ""),
            "tags": item.get("tags_sent", item.get("tags", [])),
            "hashtags": meta.get("hashtags", []),
            "hook_text": meta.get("hook_text", ""),
            "category_id": "20",
            "language": "hi",
            "thumbnail": item.get("thumbnail_status", "not set"),
        },
        "metadata_live": None,          # filled by `sync` when YouTube's copy differs (edited by you / an SEO tool)
        "publish_at": None,
        "history": [{"at": _now(), "event": f"uploaded as {privacy}"}],
    }


def write_index():
    VIDEOS.mkdir(exist_ok=True)
    idx = [{"video_id": r["video_id"], "status": r["status"], "upload_date": r["upload_date"],
            "title": (r.get("metadata_live") or r["metadata"]).get("title", ""), "publish_at": r.get("publish_at"),
            "verification": r.get("verification", {}).get("level", ""), "record": f"videos/{r['video_id']}.json"}
           for r in all_records()]
    (VIDEOS / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")


def write_dashboard():
    recs = all_records()
    counts = {}
    for r in recs:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    lines = ["# GTA 6 Hinglish Daily - studio dashboard", "",
             f"Updated {_now()} (India time). Uploads are **private**; the studio never publishes on its own.", "",
             " · ".join(f"{ICON.get(k, '')} {k}: **{v}**" for k, v in counts.items()) or "No uploads yet.", "",
             "| Uploaded | Status | Title | Video | Story check | Main source |",
             "|---|---|---|---|---|---|"]
    for r in recs:
        m = r.get("metadata_live") or r["metadata"]
        st = r["status"] + (f" ({r['publish_at']})" if r.get("publish_at") and r["status"] == SCHEDULED else "")
        src = r.get("source", {})
        src_md = f"[{src.get('outlet') or 'link'}]({src['url']})" if src.get("url") else (src.get("outlet") or "-")
        title = m.get("title", "").replace("|", "/")
        lines.append(f"| {r['upload_date'][:16].replace('T', ' ')} | {ICON.get(r['status'], '')} {st} | {title} | "
                     f"[{r['video_id']}]({r['studio_url']}) | {r.get('verification', {}).get('level', '-')} | {src_md} |")
    lines += ["", "Full details of each video: `videos/<video id>.json` · readable report: `reports/<video id>.md`.",
              "Machine-readable list for SEO tools: `videos/index.json`."]
    DASHBOARD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_index()


def report_md(r):
    m = r["metadata"]
    live = r.get("metadata_live")
    v = r.get("verification", {})
    out = [f"# {m['title']}", "",
           f"- **Video ID:** `{r['video_id']}` — {r['url']} (edit: {r['studio_url']})",
           f"- **Uploaded:** {r['upload_date']} as **{r['uploaded_privacy']}**",
           f"- **Status:** {ICON.get(r['status'], '')} {r['status']}" + (f" — goes live {r['publish_at']}" if r.get('publish_at') else ""),
           f"- **Topic:** {r.get('topic', '')}",
           f"- **Story check:** {v.get('level', '-')} — {v.get('reason', '')}", "",
           "## Sources"]
    src = r.get("source", {})
    if src:
        out.append(f"- **Used:** {src.get('headline', '')} — {src.get('outlet', '')} — {src.get('url', '')} ({src.get('published', '')})")
    for s in r.get("sources", []):
        out.append(f"- {s.get('headline', '')} — {s.get('outlet', '')} — {s.get('url', '')}")
    out += ["", "## Metadata (as generated)", f"**Title:** {m['title']}", "", "**Description:**", "", m["description"], "",
            f"**Tags:** {', '.join(m.get('tags', []))}", f"**Hashtags:** {' '.join(m.get('hashtags', []))}",
            f"**Hook text:** {m.get('hook_text', '')}", f"**Thumbnail:** {m.get('thumbnail', '')}"]
    if live:
        out += ["", "## Metadata now on YouTube (edited after upload)", f"**Title:** {live.get('title', '')}", "",
                live.get("description", ""), "", f"**Tags:** {', '.join(live.get('tags', []))}"]
    out += ["", "## Script", "| # | Voice (Hindi) | Caption | Visual |", "|---|---|---|---|"]
    for s in r.get("script", []):
        out.append(f"| {s['scene']} | {s['voice_hindi'].replace('|', '/')} | {s['caption'].replace('|', '/')} | {s['visual']} |")
    out += ["", "## Transcript", r.get("transcript", ""), "", r.get("transcript_roman", ""), "",
            "## History"] + [f"- {h['at']}: {h['event']}" for h in r.get("history", [])]
    return "\n".join(out) + "\n"


def write_video_report(r):
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{r['video_id']}.md").write_text(report_md(r), encoding="utf-8")


def on_uploaded(video_id, item, privacy):
    rec = build_record(video_id, item, privacy)
    save_record(rec)
    write_video_report(rec)
    write_dashboard()
    return rec


def export_report(which="pending"):
    """which = 'pending' | 'all' | a video id. Writes reports/review_<time>.{md,json,csv}; returns the paths."""
    recs = all_records()
    if which == "pending":
        recs = [r for r in recs if r["status"] == PENDING]
    elif which != "all":
        recs = [r for r in recs if r["video_id"] == which]
    REPORTS.mkdir(exist_ok=True)
    tag = datetime.datetime.now(IST).strftime("%Y%m%d_%H%M")
    base = REPORTS / f"review_{which if which in ('pending', 'all') else 'video'}_{tag}"
    md = [f"# GTA channel review report ({which}) - {_now()}", "", f"{len(recs)} video(s).", ""]
    for r in recs:
        md.append(report_md(r))
        md.append("\n---\n")
    Path(str(base) + ".md").write_text("\n".join(md), encoding="utf-8")
    Path(str(base) + ".json").write_text(json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["video_id", "url", "status", "upload_date", "publish_at", "title", "description", "tags", "hashtags",
                "verification", "source_headline", "source_outlet", "source_url", "all_source_urls", "transcript"])
    for r in recs:
        m = r["metadata"]
        s = r.get("source", {})
        w.writerow([r["video_id"], r["url"], r["status"], r["upload_date"], r.get("publish_at") or "", m["title"],
                    m["description"], ", ".join(m.get("tags", [])), " ".join(m.get("hashtags", [])),
                    r.get("verification", {}).get("level", ""), s.get("headline", ""), s.get("outlet", ""), s.get("url", ""),
                    " ".join(x.get("url", "") for x in r.get("sources", [])), r.get("transcript", "")])
    Path(str(base) + ".csv").write_text(buf.getvalue(), encoding="utf-8")
    return [Path(str(base) + ext) for ext in (".md", ".json", ".csv")]


# ------------------------------------------------------------------ YouTube status sync / publish
def sync(youtube_service):
    """Read each video's real status + metadata from YouTube. Never writes anything to YouTube."""
    recs = [r for r in all_records() if r["status"] != REMOVED]
    changed = 0
    for i in range(0, len(recs), 50):
        chunk = recs[i:i + 50]
        resp = youtube_service.videos().list(part="status,snippet", id=",".join(r["video_id"] for r in chunk)).execute()
        found = {v["id"]: v for v in resp.get("items", [])}
        for r in chunk:
            v = found.get(r["video_id"])
            old = (r["status"], r.get("publish_at"), json.dumps(r.get("metadata_live"), sort_keys=True))
            if not v:
                r["status"], r["publish_at"] = REMOVED, None
            else:
                st, sn = v.get("status", {}), v.get("snippet", {})
                priv, pub_at = st.get("privacyStatus"), st.get("publishAt")
                if priv == "public":
                    r["status"], r["publish_at"] = PUBLISHED, None
                elif priv == "unlisted":
                    r["status"], r["publish_at"] = UNLISTED, None
                elif pub_at:
                    r["status"], r["publish_at"] = SCHEDULED, pub_at
                else:
                    r["status"], r["publish_at"] = PENDING, None
                live = {"title": sn.get("title", ""), "description": sn.get("description", ""), "tags": sn.get("tags", [])}
                gen = r["metadata"]
                r["metadata_live"] = None if (live["title"] == gen["title"] and live["description"] == gen["description"]
                                               and sorted(live["tags"]) == sorted(gen.get("tags", []))) else live
            new = (r["status"], r.get("publish_at"), json.dumps(r.get("metadata_live"), sort_keys=True))
            r["status_checked"] = _now()
            if new != old:
                ev = f"status now {r['status']}" + (f" ({r['publish_at']})" if r.get("publish_at") else "")
                if new[2] != old[2] and r.get("metadata_live"):
                    ev += "; metadata edited on YouTube"
                r.setdefault("history", []).append({"at": _now(), "event": ev})
                changed += 1
            save_record(r)
            write_video_report(r)
    write_dashboard()
    return changed


FORCE_SSL = "https://www.googleapis.com/auth/youtube.force-ssl"


def publish(youtube_service, video_id, publish_at=None, title=None, description=None, tags=None):
    """Optional: publish now (publish_at=None) or schedule (ISO time). Only touches the fields you pass."""
    v = youtube_service.videos().list(part="status,snippet", id=video_id).execute().get("items", [])
    if not v:
        raise RuntimeError(f"Video {video_id} not found on the channel")
    sn, st = v[0]["snippet"], v[0]["status"]
    body = {"id": video_id, "status": {"privacyStatus": "private" if publish_at else "public",
                                       "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False)}}
    if publish_at:
        t = datetime.datetime.fromisoformat(publish_at.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=IST)
        body["status"]["publishAt"] = t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = ["status"]
    if title or description or tags:
        body["snippet"] = {"title": title or sn["title"], "description": description if description is not None else sn.get("description", ""),
                           "tags": tags if tags is not None else sn.get("tags", []), "categoryId": sn.get("categoryId", "20"),
                           "defaultLanguage": sn.get("defaultLanguage", "hi"), "defaultAudioLanguage": sn.get("defaultAudioLanguage", "hi")}
        parts.append("snippet")
    youtube_service.videos().update(part=",".join(parts), body=body).execute()
    return body
