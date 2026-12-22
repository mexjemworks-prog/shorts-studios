# Shorts studios (GTA 6 Hinglish Daily + Itihaas Ki Kahaniyan)

Runs on GitHub every day, PC not needed:

| Channel | Made at (India time) | Workflow |
|---|---|---|
| GTA 6 Hinglish Daily | ~10:00 AM and ~5:00 PM | Make GTA video |
| Itihaas Ki Kahaniyan | ~11:00 AM and ~8:30 PM | Make history video |

Each video comes to Telegram with Approve / Reject. "Check approvals and post" runs every ~10 minutes and posts what you approved
(press **Run workflow** on it to post at once).

Keys live only in the repository Secrets: `GTA_ENV`, `GTA_YT_TOKEN`, `HISTORY_ENV`, `HISTORY_YT_TOKEN`.

## History channel: 3D animated style

**Actions → Make history video → Run workflow → Style: `3d`** (topic optional) makes an animated film: cut-out paper characters in a
drawn 3D world, with the usual Hindi voice, captions, music and Telegram Approve / Reject. It is drawn by code (`history-studio/world3d/`),
so it uses no AI pictures. The AI script picks from 18 places and 31 objects for each scene. If the drawing fails, the same
story is made with normal pictures. The daily scheduled videos use this style too; pick `normal`, `game` or `explain` in Run workflow for a different one.

## GTA channel: SEO review mode

- Approved GTA videos are uploaded **PRIVATE**. The studio never makes them public and never schedules them.
- Every upload is saved in `gta6-studio/videos/<video id>.json` (video ID, upload date, news sources + links, story check,
  script, transcript, generated title / description / tags / hashtags / thumbnail) with a readable `gta6-studio/reports/<video id>.md`.
- **Dashboard:** `gta6-studio/DASHBOARD.md` — every video starts as 🟡 **SEO Review Pending**; it turns 🔵 Scheduled / 🟢 Published
  automatically (checked hourly, read-only) when you or an authorised SEO tool publish or schedule it on YouTube. Edited titles /
  descriptions / tags are recorded too; the studio never overwrites them.
- **For SEO tools:** `gta6-studio/videos/index.json` lists every video with its status.
- **Actions → GTA review tools:** `report` (pending / all / one video ID → Markdown, JSON and CSV to download), `sync`, or `publish`
  (publish now or schedule one video; needs a login with the `youtube.force-ssl` permission).
- **Story check:** each headline is labelled CONFIRMED / REPORTED / RUMOUR before use; single unknown-site stories are skipped;
  rumours are called rumours in the video, the title and the description. Same-story headlines from other outlets are skipped.
- To change the upload privacy later, add `GTA_UPLOAD_PRIVACY=unlisted` (or `public`) to the `GTA_ENV` secret.

## GTA English reels (separate studio)

`gta-english-studio/` makes GTA 6 news reels in **English with English subtitles** (~12:30 PM and ~7:30 PM India time, or
**Actions → Make GTA English reel → Run workflow**). It uses the same story check (CONFIRMED / REPORTED / RUMOR, unverified stories
skipped) and never repeats a story it already made. The finished reel goes to your GTA Telegram chat with a ready caption, tags
and source links — **no buttons, nothing is uploaded or posted anywhere**. It never reads Telegram, so the GTA approval bot is unaffected.
To use a different Telegram bot/chat, add `EN_TELEGRAM_BOT_TOKEN` and `EN_TELEGRAM_CHAT_ID` to the `GTA_ENV` secret.
