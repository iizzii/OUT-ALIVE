# OUT-ALIVE — Automated 3D "In This Town" Storytelling Studio

100%-free, fully automated 3D Roblox-style horror storytelling Shorts engine (`1080×1920`, `30 fps`, YouTube Shorts & Instagram Reels) powered by **Remotion 4 + Three.js V3.5 Cinema Pipeline**, **Kokoro 82M (Apple Silicon MLX)** + **Edge-TTS**, **faster-whisper**, and **GitHub Actions `macos-latest` Metal Cloud Publishing**.

---

## Architecture

```
Story Prompt / state/queue.json
   │
   ▼
scripts/story_brain.py + llm_router.py (Free Gemini / Groq / OpenRouter / NVIDIA)
   │  └─ Generates episode JSON + word-locked mid-shot sub_cuts + optional custom Three.js sets/props
   ▼
scripts/synthesize_audio.py
   │  └─ Local Kokoro 82M (MLX) -> Edge-TTS fallback + faster-whisper word alignment + -14 LUFS dark mix
   ▼
src/engine/ (Remotion 4 + Three.js V3.5 Cinema Engine on Apple Metal)
   │  ├─ Watertight p=4 superellipsoid Roblox UGC R6/R15 rigs & 1024x1024 classic faces
   │  ├─ 22 KayKit stylized furniture + 8 KayKit city models + Kenney suburban/nature packs
   │  ├─ Real 360° PolyHaven HDRI IBL (eerie_noir, warm_vintage, bizarre_daylight)
   │  ├─ Cinema DepthOfFieldEffect bokeh, ChromaticAberration shock pulses, Bloom & ACES tone mapping
   │  ├─ WebGLRenderTarget 3D in-engine Polaroid photography & extruded 3D props
   │  └─ Dynamic word-locked kinetic captions + sub_cuts (~2.5-3.5s viral pacing)
   ▼
scripts/qa_gate.py (Deterministic Per-Shot Black/Strobe/Audio/Sync Gate)
   │
   ▼
src/publish/youtube.py & src/publish/instagram.py (Daily macos-latest Auto-Publish + Telegram Alert)
```

---

## Quick Start (Local M4 / Apple Silicon Mac)

### 1. Launch the Dark Studio Portal
Double-click **`OUTALIVE`** on your Desktop (or run `./Open_Studio.command`), then open `http://127.0.0.1:8766`.

From the portal you can:
- **Generate** new *In This Town* episodes (`punchy` 50–75s or `epic` 90–170s) with AI or paste ChatGPT/Claude Master Bundles
- **Preview & edit** live Three.js **Custom Town Sets** (`src/data/custom_arenas.json`) and **Custom 3D Assets** (`src/data/custom_assets.json`)
- **Audition voices**, render 9-shot QA sheets or full `1080×1920` broadcast MP4s, and trigger cloud/local publishing

### 2. CLI Commands
```bash
# Typecheck
npm run typecheck

# Synthesize Kokoro MLX voice + Whisper word-sync + -14 LUFS mix
.venv/bin/python scripts/synthesize_audio.py src/data/episode.json --engine kokoro

# Render broadcast 1080x1920 30fps MP4 (Metal GPU)
node scripts/render_episode.mjs src/data/episode.json out/ep_santa_thief_01.mp4

# Run strict per-shot QA Gate
.venv/bin/python scripts/qa_gate.py out/ep_santa_thief_01.mp4 --episode src/data/episode.json

# Run full end-to-end daily publish locally (add --dry-run to test without uploading)
.venv/bin/python scripts/publish_today.py --story stories/ep_santa_thief_01.json --dry-run
```

---

## 100% Cloud Daily Publishing (GitHub Actions `macos-latest`)

Because this repository is public, **`.github/workflows/daily-publish.yml`** runs completely free on **GitHub `macos-latest` (Apple Silicon Metal GPU)** without needing your Mac turned on:

- **Schedule:** Every day at `13:30 UTC` (`7:00 PM IST` / `9:30 AM EST`)
- **Queue:** Pulls the next episode or story idea from [`state/queue.json`](state/queue.json), records every upload in [`state/published.json`](state/published.json), and auto-invents non-duplicate *In This Town* stories when the queue empties.
- **Manual Trigger:** Go to **Actions → Daily Publish — OUT-ALIVE → Run workflow** to test with `dry_run: true`, pick a specific `story_file`, or enter a `custom_idea`.
- **Token Monitor:** [`.github/workflows/token-health.yml`](.github/workflows/token-health.yml) checks YouTube, Instagram, Gemini, and Telegram credentials daily and opens a GitHub Issue on failure.

See [`SETUP.md`](SETUP.md) for environment variables and GitHub Secrets setup.
