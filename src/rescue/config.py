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

# Clean documentary frame geometry:
#   y = 0..220      -> minimal HUD band (brand mark top-left, milestone chip top-right)
#   y = 220..1440   -> 100% unobstructed visual stage (persistent world + camera viewport)
#   y = 1440..1920  -> caption band (.ass captions at MarginV=360)
STAGE_TOP = 220
STAGE_BOTTOM = 1440
STAGE_H = STAGE_BOTTOM - STAGE_TOP
CAPTION_MARGIN_L = 100
CAPTION_MARGIN_R = 100
CAPTION_MARGIN_V = 360
CAPTION_FONT_SIZE = 56
CAPTION_MAX_CHARS = 18
CAPTION_LONG_WORD_CHARS = 10

# Timing constants (50-56s elaborative documentary, always < 60s for Shorts/Reels)
BEAT_PAUSE_SEC = 0.28
PRE_AFTERMATH_PAUSE_SEC = 0.45
MIN_VIDEO_SEC = 42.0
MAX_VIDEO_SEC = 59.0
MIN_AUDIO_SEC = 42.0
MAX_AUDIO_SEC = 58.5
TARGET_MIN_WORDS = 135
TARGET_MAX_WORDS = 160
HARD_MIN_WORDS = 115
HARD_MAX_WORDS = 175
MIN_VISUAL_BEATS = 5
MAX_VISUAL_BEATS = 7
# Cold-open hook overlay (kinetic title on the first seconds) + end-card call to action
HOOK_LINE_MAX_CHARS = 24
HOOK_OVERLAY_SEC = 3.2
OUTRO_CTA_TEXT = os.getenv("OUTRO_CTA_TEXT", "FOLLOW FOR MORE TRUE SURVIVAL STORIES").strip()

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

# Persistent world templates (see src/rescue/world_layout.py for geometry)
WORLD_TYPES: tuple[str, ...] = (
    "cave_cutaway",
    "tunnel_collapse",
    "shaft_vertical",
    "water_aviation",
    "mountain_canyon",
    "urban_disaster",
)
# 6-beat documentary arc (5 and 7 beat episodes are mapped by beat_roles_for())
BEAT_ROLES: tuple[str, ...] = ("hook", "trap", "mobilization", "breakthrough", "dilemma", "extraction")
# Every accepted role name (legacy 5-beat names kept for older scripts / fixtures)
ALL_BEAT_ROLES: tuple[str, ...] = (*BEAT_ROLES, "crisis", "obstacle", "escalation")


def beat_roles_for(n: int) -> tuple[str, ...]:
    """Role sequence for an episode with n visual beats (hook first, extraction climax always last)."""
    if n <= 5:
        return ("hook", "trap", "mobilization", "breakthrough", "extraction")[: max(1, n)]
    if n == 6:
        return BEAT_ROLES
    return ("hook", "trap", "mobilization", "escalation", "breakthrough", "dilemma", "extraction")


# Surface / mobilization assets (rescue base, vehicles, aircraft, vessels) for the living-surface gate
MOBILIZATION_ASSETS: frozenset[str] = frozenset({
    "ambulance", "fire_truck", "helicopter", "helicopter_hoist", "helicopter_hoist_litter",
    "water_pump_hose", "floodlight_tower", "command_tent", "excavator", "commuter_ferry",
    "coast_guard_boat", "winch_truck", "crowd_waiting", "generator_unit", "oxygen_tank_rack",
    "reporter_camera", "basecamp_tent", "drill_rig_vertical", "rescue_boat", "life_raft",
    "life_raft_orange", "auger_drill", "rescue_tripod", "gurney_rolling", "stretcher_team",
})
# Road / land vehicles & ground base props: strictly forbidden on open water (must sit on shore_pier / land surface)
LAND_VEHICLES: frozenset[str] = frozenset({
    "ambulance", "fire_truck", "sedan_car", "winch_truck", "excavator",
    "command_tent", "floodlight_tower", "generator_unit",
})
# Cinematic camera shot presets (real-world meter scale stays crisp & dramatic on mobile)
CAMERA_SHOTS: tuple[str, ...] = ("WIDE_ESTABLISHING", "MEDIUM_ACTION", "TIGHT_DETAIL")
CAMERA_SHOT_ZOOMS: dict[str, float] = {
    "WIDE_ESTABLISHING": 1.0,
    "MEDIUM_ACTION": 1.75,
    "TIGHT_DETAIL": 2.32,
}
# Strict entity scale clamp (forbids giant 18-foot humans towering over airliners/ferries)
SCALE_MIN = 0.92
SCALE_MAX = 1.08
# Canonical real-world metrics in meters (synced with prop_rig.js & puppet_rig.js)
ENTITY_METRICS: dict[str, dict[str, float]] = {
    "adult": {"h": 1.75},
    "child": {"h": 1.30},
    "toddler": {"h": 0.85},
    "airliner_plane": {"w": 36.0, "h": 11.5},
    "airliner_ditched": {"w": 36.0, "h": 11.5},
    "plane_wreck": {"w": 22.0, "h": 5.5},
    "helicopter": {"w": 12.5, "h": 3.8},
    "helicopter_hoist": {"w": 12.5, "h": 7.4},
    "bird_flock": {"w": 9.0, "h": 4.5},
    "commuter_ferry": {"w": 22.0, "h": 6.5},
    "coast_guard_boat": {"w": 16.0, "h": 5.2},
    "cargo_ship": {"w": 55.0, "h": 16.0},
    "rescue_boat": {"w": 5.0, "h": 1.5},
    "life_raft": {"w": 4.5, "h": 1.1},
    "wooden_canoe": {"w": 4.6, "h": 0.9},
    "ambulance": {"w": 6.0, "h": 2.5},
    "fire_truck": {"w": 9.0, "h": 3.1},
    "sedan_car": {"w": 4.6, "h": 1.5},
    "winch_truck": {"w": 8.5, "h": 3.4},
    "excavator": {"w": 8.2, "h": 3.6},
    "auger_drill": {"w": 6.5, "h": 2.3},
    "drill_rig_vertical": {"w": 4.2, "h": 11.0},
    "rescue_capsule": {"w": 1.15, "h": 3.2},
    "rescue_tripod": {"w": 3.2, "h": 3.4},
    "water_pump_hose": {"w": 3.0, "h": 1.7},
    "steel_pipe": {"w": 4.5, "h": 1.1},
    "mine_cart": {"w": 2.4, "h": 1.5},
    "crane_hook": {"w": 1.4, "h": 2.2},
    "jackhammer_drill": {"w": 0.85, "h": 1.45},
    "mine_cage_platform": {"w": 2.6, "h": 3.0},
    "command_tent": {"w": 5.5, "h": 3.2},
    "floodlight_tower": {"w": 2.4, "h": 6.2},
    "gurney_rolling": {"w": 2.3, "h": 1.3},
    "stretcher_board": {"w": 2.2, "h": 0.85},
    "basecamp_tent": {"w": 3.4, "h": 1.9},
    "oxygen_tank_rack": {"w": 1.8, "h": 1.9},
    "generator_unit": {"w": 2.2, "h": 1.5},
    "rope_coil_guideline": {"w": 1.0, "h": 0.55},
    "airplane_seat_row": {"w": 2.4, "h": 1.2},
    "rescue_dog": {"w": 1.25, "h": 0.85},
    "rock_boulder": {"w": 2.8, "h": 2.2},
    "rubble_pile": {"w": 6.5, "h": 3.2},
    "collapsed_slab": {"w": 10.0, "h": 5.5},
    "collapsed_beam": {"w": 5.0, "h": 1.4},
    "steel_rebar": {"w": 2.8, "h": 2.0},
    "avalanche_debris": {"w": 8.5, "h": 3.2},
    "flame_cluster": {"w": 3.6, "h": 3.4},
    "suburban_houses": {"w": 14.0, "h": 6.5},
    "city_building": {"w": 14.0, "h": 24.0},
    "mountain_ridge": {"w": 26.0, "h": 12.0},
    "tree_fallen": {"w": 6.5, "h": 2.2},
    "jungle_canopy": {"w": 14.0, "h": 9.0},
    "glacier_crevasse": {"w": 12.0, "h": 9.0},
    "canyon_walls_slot": {"w": 12.0, "h": 16.0},
    "shore_pier": {"w": 16.0, "h": 3.5},
}
PROP_ASSET_ALIASES: dict[str, str] = {
    "airliner_ditched_floating": "airliner_ditched",
    "plane_fuselage_wreck": "plane_wreck",
    "helicopter_hoist_litter": "helicopter_hoist",
    "life_raft_orange": "life_raft",
    "rock_debris_pile": "rubble_pile",
    "collapsed_slab_building": "collapsed_slab",
    "jungle_canopy_trees": "jungle_canopy",
    "rescue_pipe_segment": "steel_pipe",
    "capsule_with_miner": "rescue_capsule",
    "rescue_litter_basket": "stretcher_board",
    "survivor_on_wheeled_stretcher": "gurney_rolling",
}
PROP_ASSET_IDS: frozenset[str] = frozenset(k for k in ENTITY_METRICS if k not in ("adult", "child", "toddler"))
ENTITY_ROLES: tuple[str, ...] = ("victim", "rescuer", "vehicle", "equipment", "hazard", "backdrop")
ENTITY_STYLES: tuple[str, ...] = ("default", "civilian")
FACINGS: tuple[str, ...] = ("auto", "left", "right")
MAX_ENTITY_COUNT = 15
MIN_ACTOR_CLEARANCE_PX = 130
# Word-safe on-screen text limits (complete words only, never sliced mid-word)
MILESTONE_MAX_CHARS = 22
MAP_LABEL_MAX_CHARS = 20
MAX_MAP_LABELS_PER_BEAT = 2
HUD_SUBTITLE_MAX_CHARS = 30
HEADLINE_MAX_CHARS = 42
AFTERMATH_SUMMARY_MAX_CHARS = 95
FORMATIONS: tuple[str, ...] = (
    "single",
    "huddle_cluster",
    "walk_line",
    "pair_tandem",
    "spread_row",
    "stacked_rubble",
)
VISIBILITY_MODES: tuple[str, ...] = ("normal", "dark", "storm", "smoke")
MOTION_VERBS: tuple[str, ...] = (
    "static_anchor",
    "idle_breathe",
    "walk_in",
    "huddle_shake",
    "swim_approach",
    "swim_guide_out",
    "crawl_forward",
    "drop_collapse",
    "drill_advance_and_jam",
    "descend_vertical",
    "ascend_vertical",
    "fly_hover",
    "roll_in",
    "evacuate_out",
    "transfer_stream",
    "pump_running",
    "work_dig",
    "wave_help",
    "run_escape",
)
TRAVEL_VERBS: frozenset[str] = frozenset({
    "run_escape",
    "walk_in",
    "swim_approach",
    "swim_guide_out",
    "crawl_forward",
    "descend_vertical",
    "ascend_vertical",
    "roll_in",
    "evacuate_out",
    "transfer_stream",
    "fly_hover",
})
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
    "jungle_canopy",
    "jungle_canopy_trees",
})

# Assets that physically belong above ground (surface, sky, or water surface ONLY)
SURFACE_ONLY_ASSETS: frozenset[str] = frozenset({
    "mountain_ridge",
    "ambulance",
    "helicopter",
    "helicopter_hoist",
    "helicopter_hoist_litter",
    "suburban_houses",
    "fire_truck",
    "water_pump_hose",
    "city_building",
    "commuter_ferry",
    "coast_guard_boat",
    "cargo_ship",
    "airliner_plane",
    "airliner_ditched",
    "airliner_ditched_floating",
    "life_raft",
    "life_raft_orange",
    "basecamp_tent",
    "sedan_car",
    "drill_rig_vertical",
    "rescue_tripod",
    "bird_flock",
    "jungle_canopy",
    "jungle_canopy_trees",
    "winch_truck",
    "excavator",
    "floodlight_tower",
    "command_tent",
    "generator_unit",
    "crowd_waiting",
    "reporter_camera",
    "collapsed_slab",
    "collapsed_slab_building",
    "ladder_rescue",
    "shore_pier",
})
# Assets that fly (sky zones allowed)
AIR_ASSETS: frozenset[str] = frozenset({
    "helicopter", "helicopter_hoist", "helicopter_hoist_litter", "airliner_plane", "bird_flock",
})
# Floating vessels (must never be underground or in the sky)
VESSEL_ASSETS: frozenset[str] = frozenset({
    "commuter_ferry", "cargo_ship", "rescue_boat", "wooden_canoe", "coast_guard_boat",
    "life_raft", "life_raft_orange", "airliner_ditched", "airliner_ditched_floating",
})
# Zone kinds where surface-only assets are physically impossible
BELOW_GROUND_KINDS: frozenset[str] = frozenset({"underground", "underwater"})

HUMAN_ACTOR_ASSETS: frozenset[str] = frozenset({
    "worker_crouching", "worker_walking", "worker_sitting_waiting",
    "child_trapped", "child_walking", "child_swimming_guided", "child_in_borewell",
    "adult_civilian_walking", "person_reaching_up", "survivor_waving_help",
    "victim_pinned", "victim_under_slab", "person_lifting", "person_running",
    "survivor_on_wheeled_stretcher", "survivor_foil_blanket", "survivor_huddled_blanket",
    "reunion_hug", "passenger_on_wing", "swimmer_life_vest", "climber_injured_sitting",
    "mountaineer_iceaxe", "hiker_backpack", "crowd_waiting",
    "rescuer_standing", "miner_crawling", "rathole_miner_digging", "rescuer_rappelling",
    "stretcher_team", "gurney_rolling", "diver_swimming", "diver_guiding_survivor",
    "rescuer_pulling_rope", "firefighter_carrying", "firefighter_hose", "ladder_rescue",
    "paramedic_kneeling", "rescuer_flashlight", "rescuer_climbing", "capsule_with_miner",
    "reporter_camera",
})

# Articulated 2D skeletal puppet archetypes (rendered by templates/puppet_rig.js instead of a rigid PNG).
# Multi-person / vehicle-bound props (stretcher_team, gurney_rolling, reunion_hug, crowd_waiting,
# survivor_on_wheeled_stretcher, capsule_with_miner, ladder_rescue...) intentionally stay bespoke PNGs.
PUPPET_ARCHETYPES: dict[str, str] = {
    "child_walking": "child_civilian",
    "child_trapped": "child_civilian",
    "child_in_borewell": "child_civilian",
    "child_swimming_guided": "child_civilian",
    "adult_civilian_walking": "adult_civilian",
    "person_running": "adult_civilian",
    "person_lifting": "adult_civilian",
    "person_reaching_up": "adult_civilian",
    "victim_pinned": "adult_civilian",
    "survivor_waving_help": "adult_civilian",
    "hiker_backpack": "adult_civilian",
    "mountaineer_iceaxe": "rescuer_tactical",
    "climber_injured_sitting": "adult_civilian",
    "diver_swimming": "scuba_diver",
    "diver_guiding_survivor": "scuba_diver",
    "worker_walking": "worker_miner",
    "worker_crouching": "worker_miner",
    "worker_sitting_waiting": "worker_miner",
    "miner_crawling": "worker_miner",
    "rathole_miner_digging": "worker_miner",
    "rescuer_standing": "rescuer_tactical",
    "rescuer_flashlight": "rescuer_tactical",
    "rescuer_rappelling": "rescuer_tactical",
    "rescuer_climbing": "rescuer_tactical",
    "rescuer_pulling_rope": "rescuer_tactical",
    "paramedic_kneeling": "rescuer_tactical",
    "firefighter_carrying": "firefighter",
    "firefighter_hose": "firefighter",
    "survivor_foil_blanket": "survivor_wrapped",
    "survivor_huddled_blanket": "survivor_wrapped",
    "passenger_on_wing": "survivor_wrapped",
    "swimmer_life_vest": "survivor_wrapped",
    "stretcher_team": "rescuer_tactical",
    "reunion_hug": "adult_civilian",
    "crowd_waiting": "adult_civilian",
    "victim_under_slab": "adult_civilian",
    "ladder_rescue": "firefighter",
    "reporter_camera": "adult_civilian",
}
PUPPET_ARCHETYPE_NAMES: tuple[str, ...] = (
    "child_civilian", "adult_civilian", "scuba_diver", "worker_miner", "rescuer_tactical", "firefighter",
    "survivor_wrapped",
)
# 100% Unified Procedural Asset Registry (puppet_rig.js + prop_rig.js — ZERO legacy comic PNGs!)
PROCEDURAL_ASSET_IDS: frozenset[str] = frozenset(PUPPET_ARCHETYPES) | PROP_ASSET_IDS | frozenset(PROP_ASSET_ALIASES)
# Discrete count units must always be shown as whole numbers ("2 PEOPLE", never "1.5 PEOPLE")
COUNT_UNITS: tuple[str, ...] = (
    "KIDS", "CHILDREN", "BOYS", "PEOPLE", "MINERS", "WORKERS", "MEN", "PASSENGERS", "DAYS", "SURVIVORS",
    "DIVERS", "CLIMBERS",
)

# HTTP / API constants
WIKI_USER_AGENT = (
    "OutAliveDocBot/1.1 (https://github.com/iizzii/news246; documentary research bot) python-requests"
)
TTS_VOICE = os.environ.get("RESCUE_TTS_VOICE", "en-US-AndrewNeural")
TTS_RATE = os.environ.get("RESCUE_TTS_RATE", "+10%")
TTS_RATE_MIN_PCT = -6
TTS_RATE_MAX_PCT = 30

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
    # If we would cut inside a word, step back to the previous word boundary. A single word longer
    # than the limit is dropped entirely rather than shipped as a clipped fragment like "floodwate".
    if len(clean) > limit and not clean[limit].isspace():
        cut = cut.rsplit(" ", 1)[0] if " " in cut else ""
    cut = cut.rstrip(" ,;:-—–/&")
    # Never end a truncated phrase on a dangling connector ("...escaped AND", "...trapped IN THE")
    words = cut.split(" ")
    while len(words) > 1 and words[-1].lower().strip(".,") in _DANGLING_TAIL_WORDS:
        words.pop()
    cut = " ".join(words).rstrip(" ,;:-—–/&")
    if add_ellipsis and cut:
        return f"{cut}…"
    return cut


_DANGLING_TAIL_WORDS: frozenset[str] = frozenset({
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "by", "with", "from",
    "into", "as", "after", "before", "while", "his", "her", "their", "its", "•",
})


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
