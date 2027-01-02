"""Helpers that let a studio run on GitHub Actions instead of the PC.

- make: the finished video is kept as a GitHub "artifact" of that run (the workflow uploads output/*.mp4);
  the pending item remembers the run id.
- poll: one quick check of Telegram for Approve / Reject taps (no 3-hour wait), then exit.
  On Approve the video is downloaded back from the artifact and posted.
Nothing here runs on the PC: every function returns early when GITHUB_ACTIONS is not set.
"""
import datetime
import json
import os
import subprocess
from pathlib import Path

IN_CLOUD = os.getenv("GITHUB_ACTIONS") == "true"
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def slot_name():
    """'2026-12-22-am' / '-pm' in India time, so the backup schedules never make a second video for the same slot."""
    now = datetime.datetime.now(IST)
    return now.strftime("%Y-%m-%d-") + ("a" if now.hour < 12 else "b" if now.hour < 16 else "c")   # ~10:30 / 1:30 / 7 PM


def already_made(state):
    if not IN_CLOUD or os.getenv("GITHUB_EVENT_NAME") != "schedule":
        return False          # a manual "Run workflow" always makes a video
    return slot_name() in state.get("made_slots", [])


def mark_made(state):
    if IN_CLOUD:
        state["made_slots"] = (state.get("made_slots", []) + [slot_name()])[-20:]


def tag_item(item):
    """Remember where the video lives after this run ends."""
    if IN_CLOUD:
        item["run_id"] = os.getenv("GITHUB_RUN_ID", "")
        item["file"] = Path(item["path"]).name
    return item


def fetch_video(item, out_dir):
    """Make sure the video file exists locally; on GitHub download it from the make run's artifact. Returns the path or None."""
    p = Path(item["path"])
    if p.exists():
        return str(p)
    if not item.get("run_id"):
        return None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"video-{item['run_id']}"
    r = subprocess.run(["gh", "run", "download", str(item["run_id"]), "-n", name, "-D", str(out_dir)],
                       capture_output=True, text=True)
    cand = out_dir / item.get("file", p.name)
    if cand.exists():
        item["path"] = str(cand)
        return str(cand)
    print("  video not downloadable yet:", (r.stderr or r.stdout)[:200], flush=True)
    return None


def poll_once(tg, handle, load_state, save_state, say, quiet=False):
    """One pass over new Telegram taps, then exit (GitHub runs this every ~10 minutes)."""
    chat = str(os.environ["TELEGRAM_CHAT_ID"])
    state = load_state()
    # approvals that came in before the video artifact was ready
    waiting = state.pop("approved_wait", [])
    if waiting:
        save_state(state)
        for w in waiting:
            st = load_state()
            item = w.get("item")
            if item:
                st.setdefault("pending", {})[w["vid"]] = item
                save_state(st)
            try:
                handle("ok", w["vid"], chat, w.get("message"))
            except Exception as e:
                print("Could not post a waiting approval:", str(e)[:200])
    state = load_state()
    params = {"timeout": 0 if not quiet else 10, "allowed_updates": json.dumps(["callback_query"])}
    if state.get("tg_offset"):
        params["offset"] = state["tg_offset"]
    updates = tg("getUpdates", data=params)["result"]
    if "tg_offset" not in state:      # first check on GitHub: skip old taps meant for the PC
        state["tg_offset"] = updates[-1]["update_id"] + 1 if updates else 0
        save_state(state)
        return print(f"First check: skipped {len(updates)} old tap(s).")
    if updates:
        state["tg_offset"] = updates[-1]["update_id"] + 1
        save_state(state)
    for u in updates:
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
    if updates or not quiet:
        print(f"Checked Telegram: {len(updates)} new tap(s).", flush=True)


def wait_for_video(item, vid, message, load_state, save_state, say, chat):
    """Approve came in before the video could be fetched: keep it and post on the next check."""
    st = load_state()
    st.setdefault("approved_wait", []).append({"vid": vid, "message": message, "item": item})
    save_state(st)
    say(chat, "Approved. The video is still uploading on GitHub - it will be posted on the next check (about 10 minutes).")


def listen(tg, handle, load_state, save_state, say, minutes=None):
    """Right after making a video on GitHub, keep checking Telegram for a while so an Approve tap is posted within
    seconds (GitHub runs the separate approval check only about once an hour)."""
    import time
    if not IN_CLOUD:
        return
    minutes = float(minutes or os.getenv("LISTEN_MINUTES", "60"))
    end = time.time() + minutes * 60
    print(f"Listening for Approve / Reject for {int(minutes)} minutes ...", flush=True)
    while time.time() < end:
        try:
            poll_once(tg, handle, load_state, save_state, say, quiet=True)
        except Exception as e:
            print("  check failed:", str(e)[:120], flush=True)
        st = load_state()
        if not st.get("pending") and not st.get("approved_wait"):
            print("Nothing left waiting - done.")
            return
        time.sleep(20)
    print("Still waiting - the hourly approval check will pick up your tap.")
