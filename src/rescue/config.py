"""Configuration, paths, visual constants, and environment helpers for NEWS246 Rescue Engine."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
WORK_DIR = REPO_ROOT / "work"
OUTPUT_DIR = REPO_ROOT / "output"
ASSETS_AUDIO_DIR = REPO_ROOT / "assets" / "audio"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

SEEDS_PATH = DATA_DIR / "rescue_seeds.json"
POSTED_PATH = DATA_DIR / "posted_rescues.json"
STAGE_TEMPLATE_PATH = TEMPLATES_DIR / "stage.html"

# Video & canvas specifications (strict 9:16 vertical Shorts/Reels)
VIDEO_W = 1080
VIDEO_H = 1920
VIDEO_FPS = 24
TAIL_PAD_SEC = 1.8

# Safe zones & subtitle geometry
CAPTION_MARGIN_L = 110
CAPTION_MARGIN_R = 110
CAPTION_MARGIN_V = 440
CAPTION_FONT_SIZE = 56
CAPTION_MAX_CHARS = 18
CAPTION_LONG_WORD_CHARS = 10

# Timing constants
BEAT_PAUSE_SEC = 0.28
PRE_AFTERMATH_PAUSE_SEC = 0.45
MIN_VIDEO_SEC = 33.0
MAX_VIDEO_SEC = 59.5
TARGET_MIN_WORDS = 95
TARGET_MAX_WORDS = 130
HARD_MIN_WORDS = 80
HARD_MAX_WORDS = 145

# Allowed enums & palettes
CRISIS_THEMES: tuple[str, ...] = (
    "underground_shaft",
    "storm_water",
    "fire_smoke",
    "vehicle_collapse",
)
ACCENT_COLORS: dict[str, str] = {
    "underground_shaft": "#F5A623",
    "storm_water": "#00D4FF",
    "fire_smoke": "#FF5A1F",
    "vehicle_collapse": "#E63946",
}
ALLOWED_ACCENTS: tuple[str, ...] = ("#00D4FF", "#FF5A1F", "#F5A623", "#E63946")
CAMERA_MOTIONS: tuple[str, ...] = (
    "pan_down",
    "pan_up",
    "zoom_in",
    "zoom_out",
    "pan_right",
    "micro_shake",
)
WEATHER_FX_MODES: tuple[str, ...] = ("rain", "embers", "dust", "sonar_only")
RULER_MODES: tuple[str, ...] = ("none", "depth_vertical", "weight_gauge", "time_elapsed")

# HTTP / API constants
WIKI_USER_AGENT = "NEWS246RescueBot/1.0 (automated documentary pipeline)"
TTS_VOICE = os.environ.get("RESCUE_TTS_VOICE", "en-US-AndrewNeural")
TTS_RATE = os.environ.get("RESCUE_TTS_RATE", "+4%")

GEMINI_KEY_ENVS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "G_API_KEY",
    "GEMINI_API_KEY1",
    "GEMINI_API_KEY2",
)
GEMINI_MODELS: tuple[str, ...] = (
    "gemini-flash-lite-latest",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-flash-latest",
)

CF_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"
CF_FLUX_STEPS = 6


def get_gemini_keys() -> list[tuple[str, str]]:
    """Return all configured non-empty Gemini API keys as (env_name, value) tuples."""
    keys: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name in GEMINI_KEY_ENVS:
        val = os.environ.get(name, "").strip()
        if val and val not in seen:
            keys.append((name, val))
            seen.add(val)
    return keys


def get_cloudflare_creds() -> tuple[str, str]:
    """Return (account_id, api_token) for Cloudflare Workers AI or raise clearly."""
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        raise RuntimeError(
            "Missing Cloudflare Workers AI credentials: set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN."
        )
    return account_id, api_token


def ensure_dirs(work_dir: Path = WORK_DIR, output_dir: Path = OUTPUT_DIR) -> tuple[Path, Path]:
    """Ensure work and output directories exist."""
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    return work_dir, output_dir
