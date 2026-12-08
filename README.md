# OUT ALIVE — Automated Crisis Rescue Engine

Hands-off daily 9:16 vertical documentary Shorts/Reels pipeline (`1080x1920`, `40–52s`, `24fps`) with a **Layered Moving Cutout Choreography Stage**, **Code-Driven Tactical SVG Telemetry HUD**, **Beat-Synced Procedural SFX**, and a **4-Stage Automated QA Hard-Blocker**.

## Repository Layout
```text
├── .github/workflows/
│   ├── daily_rescue.yml        # Daily cron (12:15 UTC) + workflow_dispatch
│   └── ci_smoke_test.yml       # Ruff lint, compileall, and QA unit tests
├── assets/
│   ├── cutouts/                # 24 anatomical, vehicle, and hazard SVG silhouettes
│   └── audio/                  # Optional ambience/ and sfx/ overrides
├── data/
│   ├── rescue_seeds.json       # 70 verified real-life rescue Wikipedia titles
│   └── posted_rescues.json     # Auto-committed deduplication ledger
├── src/
│   ├── rescue/                 # Fetcher, LLM director, cutout factory, audio, Playwright stage, CLI
│   ├── qa/                     # 4-stage QA gate (story, cutouts, audio/sync, video/motion) + runner
│   └── publish/                # YouTube, Instagram, and Facebook uploaders
├── tests/
│   └── test_qa_modules.py      # Deterministic unit tests for all 4 QA stages
└── SETUP_RESCUE.md             # Secrets, optional audio assets, dry-run & Meta token guide
```

See [SETUP_RESCUE.md](SETUP_RESCUE.md) for secret configuration and dry-run instructions.
