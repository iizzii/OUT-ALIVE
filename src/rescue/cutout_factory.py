"""Unified Procedural Asset Registry & Resolver (puppet_rig.js + prop_rig.js; zero raster/FLUX cutouts)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from src.rescue.config import (
    CUTOUTS_DIR,
    PROCEDURAL_ASSET_IDS,
    PROP_ASSET_ALIASES,
)

_SEMANTIC_FALLBACKS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("raft", "slide", "inflatable"), "life_raft"),
    (("pier", "dock", "wharf"), "shore_pier"),
    (("ferry",), "commuter_ferry"),
    (("coast_guard", "cutter"), "coast_guard_boat"),
    (("ship", "cargo", "tanker"), "cargo_ship"),
    (("canoe", "kayak"), "wooden_canoe"),
    (("boat", "vessel"), "rescue_boat"),
    (("ditched", "floating_plane"), "airliner_ditched"),
    (("wreck", "fuselage"), "plane_wreck"),
    (("airliner", "jet", "plane", "aircraft"), "airliner_plane"),
    (("hoist", "litter"), "helicopter_hoist"),
    (("heli", "chopper"), "helicopter"),
    (("bird", "geese", "goose", "flock"), "bird_flock"),
    (("capsule", "pod", "cage"), "rescue_capsule"),
    (("tube", "pipe", "casing"), "steel_pipe"),
    (("drill", "auger", "bore", "borer"), "auger_drill"),
    (("rig", "derrick", "tower"), "drill_rig_vertical"),
    (("tripod", "pulley"), "rescue_tripod"),
    (("winch",), "winch_truck"),
    (("excavator", "digger"), "excavator"),
    (("crane", "hook"), "crane_hook"),
    (("pump", "hose"), "water_pump_hose"),
    (("floodlight", "spotlight"), "floodlight_tower"),
    (("tent", "basecamp"), "command_tent"),
    (("ambulance", "ems"), "ambulance"),
    (("fire_truck", "firetruck", "engine"), "fire_truck"),
    (("car", "truck", "bus", "van", "vehicle", "sedan"), "sedan_car"),
    (("diver", "scuba", "swim"), "diver_swimming"),
    (("gurney", "wheeled"), "gurney_rolling"),
    (("stretcher", "board"), "stretcher_board"),
    (("rappel", "harness"), "rescuer_rappelling"),
    (("crawl", "miner"), "miner_crawling"),
    (("toddler", "baby", "borewell"), "child_in_borewell"),
    (("child", "kid", "boy", "girl"), "child_trapped"),
    (("passenger", "wing"), "passenger_on_wing"),
    (("lift", "push", "carry"), "person_lifting"),
    (("rescuer", "firefighter", "guard", "medic"), "rescuer_standing"),
    (("worker", "victim", "survivor", "person", "man"), "worker_crouching"),
    (("rebar", "rod", "bar", "metal", "mesh"), "steel_rebar"),
    (("slab", "pancake"), "collapsed_slab"),
    (("beam", "girder", "concrete", "roof", "bridge"), "collapsed_beam"),
    (("avalanche", "snow"), "avalanche_debris"),
    (("tree", "log", "branch"), "tree_fallen"),
    (("jungle", "forest"), "jungle_canopy"),
    (("fire", "flame", "blaze", "inferno"), "flame_cluster"),
    (("debris", "rubble", "landslide", "pile", "mud"), "rubble_pile"),
    (("rock", "boulder", "stone"), "rock_boulder"),
)


CUTOUT_CATALOG: dict[str, dict[str, str]] = {
    "survivors": {
        "worker_crouching": "Trapped worker crouching in hard hat",
        "worker_walking": "Worker in safety vest walking",
        "worker_sitting_waiting": "Seated worker waiting inside dark chamber",
        "child_trapped": "Seated child hugging knees in darkness",
        "child_walking": "Child with backpack walking",
        "child_swimming_guided": "Child in wetsuit and mask swimming underwater",
        "child_in_borewell": "Small toddler/child inside narrow borewell",
        "adult_civilian_walking": "Adult coach or civilian walking",
        "person_reaching_up": "Kneeling survivor reaching up for help",
        "survivor_waving_help": "Standing survivor waving for rescue",
        "victim_pinned": "Pinned victim lying back",
        "victim_under_slab": "Trapped survivor beneath collapsed concrete slab",
        "person_lifting": "Person straining upward lifting heavy load",
        "person_running": "Survivor sprinting away from danger",
        "survivor_foil_blanket": "Rescued survivor wrapped in thermal foil blanket",
        "survivor_huddled_blanket": "Cold survivor huddled in blanket",
        "reunion_hug": "Survivor reunion at safety zone",
        "passenger_on_wing": "Passenger in orange life vest on ditched plane wing or life raft",
        "swimmer_life_vest": "Survivor in orange life vest treading water",
        "climber_injured_sitting": "Injured mountaineer sitting on ledge",
        "mountaineer_iceaxe": "Alpine climber with ice axe",
        "hiker_backpack": "Backpacker trekking through wilderness",
        "crowd_waiting": "Waiting family members at rescue perimeter",
    },
    "rescuers": {
        "rescuer_standing": "Responder in helmet and orange harness",
        "miner_crawling": "Miner crawling low with headlamp",
        "rathole_miner_digging": "Kneeling miner digging rock by hand with pickaxe",
        "rescuer_rappelling": "Rescuer descending vertical rope in harness",
        "stretcher_team": "Paramedics moving survivor on stretcher",
        "diver_swimming": "Cave scuba diver swimming with headlamp",
        "diver_guiding_survivor": "Cave diver with tank and yellow guideline",
        "rescuer_pulling_rope": "Rescuer braced hauling rescue rope",
        "firefighter_carrying": "Firefighter in turnout coat carrying survivor",
        "firefighter_hose": "Firefighter operating pressurized hose",
        "ladder_rescue": "Firefighter on aerial rescue ladder",
        "paramedic_kneeling": "Kneeling medic aiding survivor",
        "rescuer_flashlight": "Rescuer scanning ahead with flashlight",
        "rescuer_climbing": "Climber ascending rope with harness",
        "rescue_dog": "Search-and-rescue dog in orange vest",
        "reporter_camera": "News crew filming rescue from perimeter",
    },
    "aviation_and_maritime": {
        "airliner_plane": "Commercial twin-engine jet airliner (36m) in flight",
        "airliner_ditched": "Ditched jet airliner (36m) floating on water with low horizontal wing deck",
        "plane_wreck": "Broken crashed aircraft fuselage hull",
        "helicopter": "Rescue helicopter (12.5m) with spinning rotor and sweeping searchlight",
        "helicopter_hoist": "Rescue helicopter hovering with lowered hoist litter",
        "bird_flock": "Flock of minimal V-wing birds in flight",
        "commuter_ferry": "Harbor commuter ferry (22m) with open lower boarding deck and glowing cabin windows",
        "coast_guard_boat": "Coast Guard patrol rescue boat (16m) with flashing strobe",
        "cargo_ship": "Large ocean cargo vessel (55m)",
        "rescue_boat": "Inflatable rescue boat (5m)",
        "life_raft": "Hi-vis orange inflatable life raft (4.5m) floating beside ditched aircraft",
        "wooden_canoe": "Wooden river canoe",
        "shore_pier": "Grounded shoreline pier/dock for waterfront ambulances",
    },
    "road_and_heavy_machinery": {
        "ambulance": "Emergency ambulance (6m) with red/blue siren glow (land/pier ONLY)",
        "fire_truck": "Fire engine (9m) with ladder bar and strobes (land/pier ONLY)",
        "sedan_car": "Passenger sedan (land/pier ONLY)",
        "winch_truck": "Heavy-duty surface winch crane truck",
        "excavator": "Tracked hydraulic earth excavator",
        "auger_drill": "Horizontal tracked auger boring machine with spinning spiral tip",
        "drill_rig_vertical": "Tall vertical lattice drilling rig",
        "rescue_tripod": "Three-legged confined-space winch tripod",
        "crane_hook": "Industrial hoist crane hook",
        "rescue_capsule": "Yellow Fenix cylindrical steel rescue capsule",
        "water_pump_hose": "Portable industrial dewatering pump with discharge water arc",
        "jackhammer_drill": "Pneumatic rock jackhammer",
        "mine_cage_platform": "Steel mine elevator hoist cage",
        "mine_cart": "Underground mine cart on rails",
        "steel_pipe": "Flanged steel escape casing pipe",
    },
    "base_medical_and_hazards": {
        "command_tent": "Surface rescue command canopy tent (land/pier ONLY)",
        "basecamp_tent": "Alpine expedition dome basecamp tent",
        "floodlight_tower": "Surface rescue floodlight tower with wide warm beam (land/pier ONLY)",
        "gurney_rolling": "Rolling medical gurney",
        "stretcher_board": "Rescue stretcher / litter basket",
        "generator_unit": "Portable power generator",
        "oxygen_tank_rack": "Rack of compressed oxygen cylinders",
        "rope_coil_guideline": "Coiled dive guideline rope",
        "airplane_seat_row": "Commercial airliner cabin seat row",
        "rock_boulder": "Jagged mountain rock boulder",
        "rubble_pile": "Collapsed landslide rubble and rock pile",
        "collapsed_slab": "Pancaked concrete floor slabs",
        "collapsed_beam": "Shattered concrete beam",
        "steel_rebar": "Tangled steel rebar obstacle",
        "avalanche_debris": "Piled snow and avalanche debris",
        "flame_cluster": "Flickering layered fire blaze",
        "suburban_houses": "Row of suburban houses",
        "city_building": "Multi-story city building",
        "mountain_ridge": "Jagged mountain peak ridge",
        "tree_fallen": "Fallen tree trunk",
        "jungle_canopy": "Dense rainforest canopy",
        "glacier_crevasse": "Icy glacier crevasse walls",
        "canyon_walls_slot": "Narrow towering slot canyon walls",
    },
}


def format_catalog_for_prompt() -> str:
    """Format the unified flat solid-color vector library for LLM prompt injection."""
    lines: list[str] = []
    for cat, items in CUTOUT_CATALOG.items():
        entries = ", ".join(f"{aid} ({desc})" for aid, desc in items.items())
        lines.append(f"  - {cat}: {entries}")
    return "\n".join(lines)


def sanitize_asset_id(asset_id: str) -> str:
    clean = re.sub(r"[^a-z0-9_]+", "_", str(asset_id or "").lower()).strip("_")
    return clean[:48] or "rock_boulder"


def canonical_asset_id(asset_id: str) -> str:
    """Normalize aliases (e.g. life_raft_orange -> life_raft, airliner_ditched_floating -> airliner_ditched)."""
    slug = sanitize_asset_id(asset_id)
    return PROP_ASSET_ALIASES.get(slug, slug)


def is_procedural_asset(asset_id: str) -> bool:
    """True when asset_id is supported natively by puppet_rig.js or prop_rig.js."""
    slug = sanitize_asset_id(asset_id)
    return slug in PROCEDURAL_ASSET_IDS or canonical_asset_id(slug) in PROCEDURAL_ASSET_IDS


def local_asset_path(asset_id: str, cutouts_dir: Path = CUTOUTS_DIR) -> Path | None:
    """Legacy comic PNG/SVG lookup disabled in v4 (100% procedural flat vector engine)."""
    _ = (asset_id, cutouts_dir)
    return None


def semantic_fallback_asset(asset_id: str, custom_prompt: str = "", role: str = "") -> str:
    """Map an unknown slug to the closest unified flat vector asset in puppet_rig.js / prop_rig.js."""
    blob = f"{asset_id} {custom_prompt} {role}".lower()
    for keywords, target in _SEMANTIC_FALLBACKS:
        if any(k in blob for k in keywords):
            return target
    if role == "victim":
        return "worker_crouching"
    if role == "rescuer":
        return "rescuer_standing"
    if role == "hazard":
        return "rubble_pile"
    if role == "vehicle":
        return "ambulance"
    return "steel_pipe"


def regenerate_cutout(
    asset_id: str,
    custom_prompt: str,
    work_dir: Path,
    *,
    stricter_hint: str = "",
) -> Path:
    """Disabled in v4: Cloudflare FLUX raster cutouts are permanently off to guarantee unified flat vector art."""
    _ = (asset_id, custom_prompt, work_dir, stricter_hint)
    raise RuntimeError("Raster FLUX cutouts are disabled in Engine v4 (100% unified procedural flat vector mode).")


def iter_asset_refs(script_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Return every mutable asset reference dict (episode `entities[]` + legacy `beats[].cutouts[]`)."""
    refs: list[dict[str, Any]] = [e for e in (script_data.get("entities") or []) if isinstance(e, dict)]
    for beat in script_data.get("beats") or []:
        if isinstance(beat, dict):
            refs.extend(c for c in (beat.get("cutouts") or []) if isinstance(c, dict))
    return refs


def prepare_all_cutouts(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    allow_cloudflare: bool = False,
    cutouts_dir: Path = CUTOUTS_DIR,
) -> dict[str, Any]:
    """Resolve every asset_id strictly into puppet_rig.js + prop_rig.js (zero raster PNGs or FLUX calls)."""
    _ = (work_dir, allow_cloudflare, cutouts_dir)
    substitutions: list[dict[str, str]] = []
    seen_custom: dict[str, str] = {}

    for co in iter_asset_refs(script_data):
        raw_id = sanitize_asset_id(str(co.get("asset_id") or ""))
        canon = canonical_asset_id(raw_id)
        if canon in PROCEDURAL_ASSET_IDS:
            co["asset_id"] = canon
            continue

        if raw_id in seen_custom:
            co["asset_id"] = seen_custom[raw_id]
            continue

        custom_prompt = str(co.get("custom_prompt") or raw_id.replace("_", " ")).strip()
        role = str(co.get("role") or "")
        fallback_id = canonical_asset_id(semantic_fallback_asset(raw_id, custom_prompt, role))
        if fallback_id not in PROCEDURAL_ASSET_IDS:
            fallback_id = "rock_boulder"
        print(f"[cutout_factory] Mapped unknown asset '{raw_id}' -> procedural vector '{fallback_id}'")
        co["asset_id"] = fallback_id
        seen_custom[raw_id] = fallback_id
        substitutions.append({"requested": raw_id, "fallback": fallback_id})

    return {
        "generated": [],
        "substitutions": substitutions,
    }
