# NEWS246 Automated Crisis Rescue Engine — Setup & Operations Guide

## 1. Required GitHub Actions Secrets
Add the **two new Cloudflare Workers AI secrets** in **Settings → Secrets and variables → Actions → Repository secrets**:

| Secret | Purpose | How to Get It |
|---|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Workers AI account ID for `@cf/black-forest-labs/flux-1-schnell` | Cloudflare Dashboard → **Workers & Pages** → right sidebar **Account ID** |
| `CLOUDFLARE_API_TOKEN` | Bearer token with Workers AI inference permission | Cloudflare Dashboard → **My Profile → API Tokens → Create Token** → use template **Workers AI (Read/Run)** |

### Preserved Existing NEWS246 Secrets (Do Not Delete)
The Rescue Engine reuses all existing repository secrets and OAuth uploaders without modification:
- **LLM (Gemini):** `GEMINI_API_KEY` (or existing `G_API_KEY` / `GOOGLE_API_KEY` / `GEMINI_API_KEY1` / `GEMINI_API_KEY2`)
- **YouTube Data API v3:** `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (and optional repo variable `YT_EXPECTED_CHANNEL_ID`)
- **Instagram Reels (Meta Graph API):** `IG_USER_ID`, `IG_ACCESS_TOKEN`
- **Facebook Page Reels (optional):** `FACEBOOK_PAGE_ID`, `FACEBOOK_ACCESS_TOKEN`
- **Telegram Preview (optional):** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`

---

## 2. Optional Audio Assets (Zero-Asset Procedural Fallback Included)
If no audio files are placed under `assets/audio/`, the audio engine automatically synthesizes dark low-pass subterranean/storm rumble (`anoisesrc=color=brown`), pink-noise beat whooshes, and a 58 Hz aftermath sub-hit directly in FFmpeg.

To upgrade with custom royalty-free / CC0 audio beds and SFX, add files at these exact paths:

```text
assets/audio/
├── ambience/
│   ├── underground_shaft.mp3
│   ├── storm_water.mp3
│   ├── fire_smoke.mp3
│   └── vehicle_collapse.mp3
└── sfx/
    ├── whoosh.wav
    └── sub_hit.wav
```

---

## 3. Running Your First `dry_run: true` Test
1. Open **GitHub → Actions → `NEWS246 Automated Crisis Rescue Engine (9:16)`**.
2. Click **Run workflow** on branch `main`:
   - `dry_run`: `true` (default — renders, runs all 4 QA stages, uploads artifacts, skips YouTube/IG/FB publishing)
   - `custom_topic`: leave blank to pick from `data/rescue_seeds.json`, or paste a specific Wikipedia title/URL (e.g. `2010 Copiapó mining accident` or `Tham Luang cave rescue`).
3. Once the run completes:
   - Open the **Summary** tab of the workflow run to inspect the **NEWS246 Crisis Rescue QA Scorecard** table (Story, Duration, Theme, Real Photo?, Auto-Heal Retries, Stage 1–4 Pass/Fail).
   - Download the `news246-rescue-<run_id>` artifact bundle containing:
     - `output/final.mp4` — final 1080×1920 24fps Short/Reel
     - `output/qa_contact_sheet.jpg` — 2×3 timestamped frame strip (`5%–93%`)
     - `output/qa_report.json` — full machine-readable QA metrics & score
     - `work/script.json` — validated documentary script & HUD telemetry
4. If `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set, the dry-run also delivers `final.mp4` to Telegram for mobile review.

---

## 4. Automated Daily Schedule & Deduplication
- `.github/workflows/daily_rescue.yml` runs daily at **12:15 UTC (5:45 PM IST)** with a random `300–1200s` jitter.
- Publishing is **hard-blocked** unless `output/qa_report.json` has `"passed": true`.
- After a live publish succeeds, GitHub Actions commits the story record to `data/posted_rescues.json` (`chore: record posted rescue story [skip ci]`) so topics never repeat.
- The legacy cyber-news cron in `.github/workflows/daily.yml` has been disabled (manual `workflow_dispatch` remains available if ever needed).

---

## 5. Keeping Meta / Instagram 60-Day Graph API Tokens Fresh
Standard long-lived Instagram/Facebook User Access Tokens expire every **60 days**. Two supported options:

### Option A (Recommended): Non-Expiring Business System User Token
1. Open **Meta Business Suite → Business Settings → Users → System Users**.
2. Create a System User (Role: **Admin**), assign your **Instagram Account**, **Facebook Page**, and **Meta App** with full control.
3. Click **Generate New Token**, select scopes `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement` (plus `pages_manage_posts` for Facebook Reels), and set expiration to **Never**.
4. Save the token into `IG_ACCESS_TOKEN` (and `FACEBOOK_ACCESS_TOKEN` if publishing to Facebook Reels).

### Option B: Scheduled 50-Day Token Refresh
If using a standard 60-day long-lived token instead of a System User token:
1. Exchange the token before day 60 via:
   ```bash
   curl -G "https://graph.facebook.com/v21.0/oauth/access_token" \
     -d "grant_type=fb_exchange_token" \
     -d "client_id=<META_APP_ID>" \
     -d "client_secret=<META_APP_SECRET>" \
     -d "fb_exchange_token=<CURRENT_IG_ACCESS_TOKEN>"
   ```
   (For `IGAA...` Instagram Login tokens, call `https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=<CURRENT_TOKEN>`.)
2. Update `IG_ACCESS_TOKEN` in GitHub Repository Secrets (or automate it with a monthly workflow using a PAT with `secrets:write`).

## Hands-free operation (no IDE needed)

Everything runs on GitHub Actions:

| What | Where | Notes |
|---|---|---|
| Daily episode | `OUT ALIVE — Automated Crisis Rescue Engine` (cron 12:15 UTC) | Picks the next unposted seed, runs 4-stage QA, auto-publishes to YouTube / Instagram / Facebook. If a story fails QA it automatically tries the next one (up to 3). |
| One-off / test render | Actions → *OUT ALIVE — Automated Crisis Rescue Engine* → **Run workflow** | `custom_topic` = any Wikipedia title, `dry_run` = true sends the video to Telegram only. |
| Story sources | `Prefetch Story Sources` (weekly + whenever `data/rescue_seeds.json` changes) | Caches every seed's Wikipedia extract + licensed photo in `data/story_cache/` so renders never depend on Wikipedia uptime. Add a story by adding its title to `data/rescue_seeds.json`. |
| Permanent archive | GitHub **Releases** → `render-<story>-<run>` | Final MP4, storyboard, QA report, script, timeline, captions, audio mix and photo for every QA-passed render. |
| Visual check | `World Engine Preview Render` artifact | Storyboards for the cave / tunnel / water fixtures + `sprite_atlas.jpg` of every cutout. |
| Alerts | Telegram | Video preview on every QA pass, publish links, and an alert with the reasons if all attempts are blocked. |
