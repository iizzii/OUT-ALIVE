"""Configuration, branding, semantic staging enums, and helpers for OUT ALIVE Crisis Rescue Engine."""

from __future__ import annotations

import os
import re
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

# Safe zones & subtitle geometry (STATUS pill sits at y=1320; captions at MarginV=420 -> ~y=1440..1500)
CAPTION_MARGIN_L = 110
CAPTION_MARGIN_R = 110
CAPTION_MARGIN_V = 420
CAPTION_FONT_SIZE = 56
CAPTION_MAX_CHARS = 18
CAPTION_LONG_WORD_CHARS = 10

# Timing constants
BEAT_PAUSE_SEC = 0.28
PRE_AFTERMATH_PAUSE_SEC = 0.45
MIN_VIDEO_SEC = 33.0
MAX_VIDEO_SEC = 59.5
TARGET_MIN_WORDS = 95
TARGET_MAX_WORDS = 135
HARD_MIN_WORDS = 80
HARD_MAX_WORDS = 155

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
    "mountain_ridge",
)
SEMANTIC_ZONES: tuple[str, ...] = (
    "surface_ground",
    "elevated_ledge",
    "cave_floor",
    "submerged_passage",
    "water_surface",
    "tunnel_interior",
    "shaft_bottom",
    "sky_air",
)
HORIZONTAL_SLOTS: tuple[str, ...] = (
    "left",
    "center_left",
    "center",
    "center_right",
    "right",
)
FORMATIONS: tuple[str, ...] = (
    "single",
    "huddle_cluster",
    "walk_line",
    "pair_tandem",
    "spread_row",
    "stacked_rubble",
)
VISIBILITY_MODES: tuple[str, ...] = (
    "normal",
    "dark_headlamp",
    "smoke_haze",
    "storm_heavy",
)
WEATHER_FX_MODES: tuple[str, ...] = ("rain", "embers", "dust", "debris", "sonar_only")
RULER_MODES: tuple[str, ...] = (
    "none",
    "depth_vertical",
    "weight_gauge",
    "time_elapsed",
    "count_gauge",
)
ALLOWED_RULER_UNITS: frozenset[str] = frozenset({
    "PEOPLE",
    "KIDS",
    "MINERS",
    "PASSENGERS",
    "MEN",
    "FT",
    "M",
    "KM",
    "IN",
    "DAYS",
    "HRS",
    "MIN",
    "KG",
    "TONS",
    "O2%",
})
MOTION_VERBS: tuple[str, ...] = (
    "walk_in",
    "huddle_shake",
    "swim_approach",
    "rise_water",
    "drop_collapse",
    "drill_advance_and_jam",
    "descend_vertical",
    "extract_out",
    "evacuate_out",
    "crawl_forward",
    "lift_strain",
    "fly_hover",
    "roll_in_left",
    "roll_in_right",
    "static_anchor",
)
CUTOUT_TINTS: tuple[str, ...] = ("dark", "amber", "white", "crimson", "steel")
CUTOUT_ROLES: tuple[str, ...] = (
    "victim",
    "rescuer",
    "hero_prop",
    "hazard",
    "surface_prop",
    "background_prop",
)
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
    # Sheet 8: P1 Actors (8)
    "child_walking",
    "child_swimming_guided",
    "adult_civilian_walking",
    "diver_guiding_survivor",
    "worker_walking",
    "worker_sitting_waiting",
    "survivor_on_wheeled_stretcher",
    "gurney_rolling",
    # Sheet 9: Water & Air Survivors/Vessels (8)
    "survivor_foil_blanket",
    "reunion_hug",
    "passenger_on_wing",
    "swimmer_life_vest",
    "airliner_ditched_floating",
    "life_raft_orange",
    "coast_guard_boat",
    "survivor_huddled_blanket",
    # Sheet 10: Mountain & Mine (8)
    "climber_injured_sitting",
    "rescue_litter_basket",
    "helicopter_hoist_litter",
    "avalanche_debris",
    "child_in_borewell",
    "capsule_with_miner",
    "winch_truck",
    "rathole_miner_digging",
    # Sheet 11: Base & Heavy Gear (8)
    "rescue_pipe_segment",
    "excavator",
    "mine_cart",
    "floodlight_tower",
    "command_tent",
    "generator_unit",
    "oxygen_tank_rack",
    "rope_coil_guideline",
    # Sheet 12: SAR & Disaster (8)
    "crowd_waiting",
    "reporter_camera",
    "rescue_dog",
    "collapsed_slab_building",
    "victim_under_slab",
    "firefighter_hose",
    "ladder_rescue",
    "survivor_waving_help",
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

SURFACE_ONLY_ASSETS: frozenset[str] = frozenset({
    "mountain_ridge",
    "ambulance",
    "helicopter",
    "helicopter_hoist_litter",
    "suburban_houses",
    "fire_truck",
    "water_pump_hose",
    "city_building",
    "commuter_ferry",
    "coast_guard_boat",
    "cargo_ship",
    "airliner_plane",
    "airliner_ditched_floating",
    "winch_truck",
    "excavator",
    "floodlight_tower",
    "command_tent",
    "generator_unit",
    "crowd_waiting",
    "reporter_camera",
    "collapsed_slab_building",
    "ladder_rescue",
})

UNDERGROUND_ONLY_ZONES: frozenset[str] = frozenset({
    "submerged_passage",
    "cave_floor",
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


def word_safe_truncate(text: str, max_chars: int, *, add_ellipsis: bool = False) -> str:
    """Truncate text strictly at a word boundary (never chop a word in half like 'floodwate')."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_chars:
        return clean
    limit = max_chars - 1 if add_ellipsis else max_chars
    if limit <= 0:
        return ""
    cut = clean[:limit]
    # If next char in original is non-space and we're mid-word, step back to last space
    if len(clean) > limit and not clean[limit].isspace() and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    cut = cut.rstrip(" ,;:-—–/")
    if add_ellipsis and cut:
        return f"{cut}…"
    return cut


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
