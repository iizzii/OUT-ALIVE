# OUT-ALIVE Setup & Secrets Guide

## 1. Local macOS Installation (Apple Silicon)

```bash
# Node 20+ dependencies (Remotion 4 + Three.js + Postprocessing)
npm ci

# Python 3.12 virtualenv via uv
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
# Prevent unused torch/spacy-curated-transformers conflict with mlx-audio
uv pip uninstall --python .venv/bin/python spacy-curated-transformers curated-transformers torch || true

# Copy environment template and add your free API keys
cp .env.example .env
```

Ensure `ffmpeg` is installed (`brew install ffmpeg`).

---

## 2. GitHub Repository Secrets (for 100% Cloud `macos-latest` Daily Publish)

Configure these under **Settings → Secrets and variables → Actions** in `iizzii/OUT-ALIVE`:

### Story AI (at least one free key required)
| Secret | Provider | Notes |
|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio | Primary writer & Vision critic (`gemini-3-flash-preview`, free tier) |
| `GROQ_API_KEY` | Groq Console | Optional fast fallback (`openai/gpt-oss-120b`) |
| `OPENROUTER_API_KEY` | OpenRouter | Optional fallback (`openrouter/free`) |
| `NVIDIA_API_KEY` | NVIDIA NIM | Optional fallback (`qwen/qwen4-35b-a3b`) |

### YouTube Shorts Publishing
| Secret | Description |
|---|---|
| `YT_CLIENT_ID` | Google Cloud OAuth 2.0 Client ID |
| `YT_CLIENT_SECRET` | Google Cloud OAuth 2.0 Client Secret |
| `YT_REFRESH_TOKEN` | Long-lived OAuth refresh token (`youtube.upload` scope, app set to *In Production*) |
| `YT_EXPECTED_CHANNEL_ID` | Optional safety guard verifying the exact target channel ID before upload |

### Instagram Reels Publishing
| Secret | Description |
|---|---|
| `IG_USER_ID` | Numeric Instagram Business/Creator Account ID |
| `IG_ACCESS_TOKEN` | Long-lived / never-expiring Page or IG Graph API token |
| `IG_API_HOST` | Optional (`graph.facebook.com` or `graph.instagram.com`) |

### Optional Notifications
| Secret | Description |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Telegram bot token for daily publish success/failure pings |
| `TELEGRAM_CHAT_ID` | Target Telegram chat ID |

---

## 3. Verifying Your Cloud Setup

1. Run **Actions → Token Health → Run workflow** to verify YouTube, Instagram, Gemini, and Telegram credentials.
2. Run **Actions → Daily Publish — OUT-ALIVE → Run workflow** with **`story_file: stories/ep_santa_thief_01.json`** and **`dry_run: true`** to verify the full `macos-latest` Apple Silicon render + QA Gate in the cloud before your first live upload.
3. Run again with `dry_run: false` (or let the `13:30 UTC` daily schedule fire automatically).
