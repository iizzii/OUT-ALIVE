# NEWS246 Broadcast Assets & Secrets Setup

Drop your custom audio/brand assets into the paths below. Every slot has an automatic procedural fallback so dry runs work even before you upload files.

## 1. Required & Optional GitHub Secrets

| Secret | Required | Purpose |
| :--- | :--- | :--- |
| `PIXABAY_API_KEY` | **New (Recommended)** | Free Pixabay Video API key (`https://pixabay.com/api/docs/`) for HD 9:16 B-roll clips. Falls back to animated dark-tech grid if unset. |
| `GEMINI_API_KEY` (+ optional `GEMINI_API_KEY1`, `GEMINI_API_KEY2`) | Existing | Generates the 30–40s broadcast script JSON. |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | Existing | YouTube Shorts upload. |
| `IG_USER_ID`, `IG_ACCESS_TOKEN` | Existing | Instagram Reels upload. |
| `FACEBOOK_PAGE_ID`, `FACEBOOK_ACCESS_TOKEN` | Optional | Facebook Page Reels upload (skips gracefully if unset). |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Existing | Sends dry-run video previews and live publish receipts. |

## 2. Expected Asset Paths

### Background News Music Beds (`assets/audio/beds/`)
- Add one or more royalty-free `.mp3` files (randomly rotated each run, auto-ducked to `-20 dB` under narration):
  - `assets/audio/beds/news_bed_01.mp3`
  - `assets/audio/beds/news_bed_02.mp3`
  - `assets/audio/beds/news_bed_03.mp3`

### Broadcast Sound Effects (`assets/audio/sfx/`)
- `assets/audio/sfx/whoosh.wav` — Card slide-in (`4.45s`), card slide-out (`15.85s`), and B-roll cuts.
- `assets/audio/sfx/alert_ping.wav` — Hook badge pop-in (`0.25s`) and proof-card logo pop-in (`5.20s`).

### Channel Corner Bug (`assets/brand/`)
- `assets/brand/news246_bug.png` — Transparent RGBA PNG (recommended `240x64` or `480x128`) placed at top-left safe zone `(x=64, y=210)`. Falls back to a clean rendered red/white `NEWS246` pill if absent.

## 3. Running Your First Test
1. Add `PIXABAY_API_KEY` under **Settings -> Secrets and variables -> Actions**.
2. Go to **Actions -> NEWS246 Cyber, Scams & Tech Alerts (9:16) -> Run workflow** with `dry_run: true`.
3. Download the `news246-cyber-alert-<run_id>` artifact (`.mp4` + `.script.json`) or review the Telegram video preview.
4. When ready for automated 2x/day publishing (`08:30` & `19:30 IST` + 5–20m jitter), set repo variable `PAUSED=false`.
