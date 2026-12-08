"""Configuration, branding, choreography enums, and paths for OUT ALIVE Crisis Rescue Engine."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Brand identity
BRAND_NAME = os.getenv("BRAND_NAME", "OUT ALIVE").strip() or "OUT ALIVE"
BRAND_TAGLINE = "True Survival & Rescue Archive"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
WORK_DIR = REPO_ROOT / "work"
OUTPUT_DIR = REPO_ROOT / "output"
ASSETS_AUDIO_DIR = REPO_ROOT / "assets" / "audio"
CUTOUTS_DIR = REPO_ROOT / "assets" / "cutouts"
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

STAGE_BACKDROPS: tuple[str, ...] = (
    "tunnel_cross_section",
    "shaft_vertical",
    "flood_street",
    "road_impact",
    "fire_building",
    "cave_underwater",
)
CAMERA_MOTIONS: tuple[str, ...] = (
    "pan_down",
    "pan_up",
    "zoom_in",
    "zoom_out",
    "pan_right",
    "micro_shake",
)
WEATHER_FX_MODES: tuple[str, ...] = ("rain", "embers", "dust", "debris", "sonar_only")
RULER_MODES: tuple[str, ...] = (
    "none",
    "depth_vertical",
    "weight_gauge",
    "time_elapsed",
    "count_gauge",
)
ALLOWED_RULER_UNITS: frozenset[str] = frozenset(
    {"FT", "M", "DAYS", "HRS", "KG", "TONS", "MEN", "IN", "KM", "MIN"}
)
MOTION_VERBS: tuple[str, ...] = (
    "drop_collapse",
    "drill_advance_and_jam",
    "descend_vertical",
    "crawl_forward",
    "roll_in_left",
    "roll_in_right",
    "rise_water",
    "lift_strain",
    "huddle_shake",
    "evacuate_out",
    "fly_hover",
    "static_anchor",
)
CUTOUT_TINTS: tuple[str, ...] = ("dark", "amber", "white", "crimson", "steel")
CUTOUT_ROLES: tuple[str, ...] = ("background_prop", "hero_prop", "victim", "rescuer", "hazard")
SFX_CUES: tuple[str, ...] = (
    "none",
    "impact_boom",
    "metal_jam",
    "drill_rumble",
    "water_surge",
    "siren_pass",
)
CORE_CUTOUT_IDS: tuple[str, ...] = (
    # Sheet 1: Humans Core (8)
    "worker_crouching",
    "child_trapped",
    "person_reaching_up",
    "victim_pinned",
    "rescuer_standing",
    "miner_crawling",
    "rescuer_rappelling",
    "person_lifting",
    # Sheet 2: Humans Action (8)
    "stretcher_team",
    "diver_swimming",
    "rescuer_pulling_rope",
    "firefighter_carrying",
    "person_running",
    "paramedic_kneeling",
    "rescuer_flashlight",
    "rescuer_climbing",
    # Sheet 3: Vehicles & Gear (8)
    "ambulance",
    "fire_truck",
    "sedan_car",
    "rescue_boat",
    "helicopter",
    "auger_drill",
    "drill_rig_vertical",
    "rescue_tripod",
    # Sheet 4: Props & Hazards (8)
    "steel_pipe",
    "steel_rebar",
    "crane_hook",
    "rescue_capsule",
    "rock_boulder",
    "rock_debris_pile",
    "collapsed_beam",
    "flame_cluster",
    # Sheet 5: Backdrops (4)
    "suburban_houses",
    "tree_fallen",
    "mountain_ridge",
    "city_building",
    # Sheet 6: Specialty Vehicles & Props (8)
    "airliner_plane",
    "plane_fuselage_wreck",
    "commuter_ferry",
    "wooden_canoe",
    "airplane_seat_row",
    "water_pump_hose",
    "basecamp_tent",
    "bird_flock",
    # Sheet 7: Wilderness & Actors (8)
    "mountaineer_iceaxe",
    "hiker_backpack",
    "jackhammer_drill",
    "mine_cage_platform",
    "glacier_crevasse",
    "canyon_walls_slot",
    "jungle_canopy_trees",
    "cargo_ship",
)

BACKDROP_CUTOUT_IDS: frozenset[str] = frozenset({
    "suburban_houses",
    "tree_fallen",
    "mountain_ridge",
    "city_building",
    "glacier_crevasse",
    "canyon_walls_slot",
    "jungle_canopy_trees",
})

# HTTP / API constants
WIKI_USER_AGENT = "OutAliveDocBot/1.0 (automated documentary archive)"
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


def has_cloudflare_creds() -> bool:
    """Return True when both CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are present."""
    return bool(
        os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        and os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    )


def ensure_dirs(work_dir: Path = WORK_DIR, output_dir: Path = OUTPUT_DIR) -> tuple[Path, Path]:
    """Ensure work and output directories exist."""
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    return work_dir, output_dir
