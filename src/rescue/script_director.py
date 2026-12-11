"""OUT ALIVE Script Director: persistent-world documentary schema, LLM prompt & deterministic normalization.

Output (work/script.json) describes ONE continuous world (world_type) with episode-level `entities[]`
that persist across 5 visual beats. Each beat only says where the camera looks, how the environment
changes (water / collapse / breach / rain), and which zone each entity occupies. stage.html animates the
transitions between beats so victims never vanish, rescuers never teleport and props stay grounded.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from src.rescue.config import (
    ACCENT_COLORS,
    AFTERMATH_SUMMARY_MAX_CHARS,
    ALL_BEAT_ROLES,
    ALLOWED_ACCENTS,
    BACKDROP_CUTOUT_IDS,
    BRAND_NAME,
    CAMERA_SHOTS,
    CAMERA_SHOT_ZOOMS,
    CRISIS_THEMES,
    ENTITY_ROLES,
    ENTITY_STYLES,
    FACINGS,
    FORMATIONS,
    GEMINI_MODELS,
    HEADLINE_MAX_CHARS,
    HOOK_LINE_MAX_CHARS,
    HUD_SUBTITLE_MAX_CHARS,
    HUMAN_ACTOR_ASSETS,
    LAND_VEHICLES,
    MAP_LABEL_MAX_CHARS,
    MAX_ENTITY_COUNT,
    MAX_MAP_LABELS_PER_BEAT,
    MAX_VISUAL_BEATS,
    MILESTONE_MAX_CHARS,
    MIN_VISUAL_BEATS,
    MOBILIZATION_ASSETS,
    MOTION_VERBS,
    SCALE_MAX,
    SCALE_MIN,
    SFX_CUES,
    SURFACE_ONLY_ASSETS,
    TARGET_MAX_WORDS,
    TARGET_MIN_WORDS,
    TRAVEL_VERBS,
    VESSEL_ASSETS,
    VISIBILITY_MODES,
    WORLD_TYPES,
    beat_roles_for,
    get_gemini_keys,
    word_safe_truncate,
)
from src.rescue.cutout_factory import canonical_asset_id, format_catalog_for_prompt
from src.rescue.story_fetcher import RescueStory
from src.rescue.text_utils import numbers_grounded, word_safe_upper
from src.rescue.world_layout import (
    WORLD_LAYOUTS,
    active_zones_for_beat,
    auto_frame,
    camera_contains,
    clamp_camera,
    default_zone_for,
    nearest_valid_zone,
    normalize_world_type,
    resolve_story_continuity,
    zone_point,
    zone_kind,
    zone_spec,
)

_LEGACY_VISIBILITY = {"dark_headlamp": "dark", "storm_heavy": "storm", "smoke_haze": "smoke"}
_LEGACY_MOTION = {
    "extract_out": "swim_guide_out",
    "roll_in_left": "roll_in",
    "roll_in_right": "roll_in",
    "rise_water": "idle_breathe",
    "lift_strain": "work_dig",
}
_TRACK_MIN_DISTANCE = 650.0
MAX_STORY_ENTITIES = 14

# Living surface world: rescue-base kit injected when the LLM leaves the surface empty.
# (entity_id, asset_id, zone, motion on arrival, scale, role)
SURFACE_KITS: dict[str, list[tuple[str, str, str, str, float, str]]] = {
    "cave_cutaway": [
        ("base_pumps", "water_pump_hose", "surface_left", "pump_running", 1.0, "equipment"),
        ("base_ambulance", "ambulance", "surface_left", "roll_in", 1.0, "vehicle"),
        ("base_floodlight", "floodlight_tower", "surface_right", "static_anchor", 1.0, "equipment"),
        ("base_tent", "command_tent", "surface_right", "static_anchor", 1.0, "equipment"),
        ("base_families", "crowd_waiting", "surface_right", "idle_breathe", 1.0, "equipment"),
        ("base_helicopter", "helicopter", "sky_path", "fly_hover", 1.0, "vehicle"),
    ],
    "tunnel_collapse": [
        ("base_ambulance", "ambulance", "surface_left", "roll_in", 1.0, "vehicle"),
        ("base_floodlight", "floodlight_tower", "surface_right", "static_anchor", 1.0, "equipment"),
        ("base_families", "crowd_waiting", "surface_right", "idle_breathe", 1.0, "equipment"),
        ("base_helicopter", "helicopter", "sky_path", "fly_hover", 1.0, "vehicle"),
    ],
    "shaft_vertical": [
        ("base_ambulance", "ambulance", "surface_right", "roll_in", 1.0, "vehicle"),
        ("base_tent", "command_tent", "surface_right", "static_anchor", 1.0, "equipment"),
        ("base_floodlight", "floodlight_tower", "surface_left", "static_anchor", 1.0, "equipment"),
        ("base_families", "crowd_waiting", "surface_left", "idle_breathe", 1.0, "equipment"),
        ("base_helicopter", "helicopter", "sky_path", "fly_hover", 1.0, "vehicle"),
    ],
    "water_aviation": [
        ("base_ferry", "commuter_ferry", "water_left", "roll_in", 1.0, "vehicle"),
        ("base_coast_guard", "coast_guard_boat", "water_right", "roll_in", 1.0, "vehicle"),
        ("base_helicopter", "helicopter", "sky_path", "fly_hover", 1.0, "vehicle"),
        ("base_ambulance", "ambulance", "shore_left", "roll_in", 1.0, "vehicle"),
    ],
    "mountain_canyon": [
        ("base_camp", "basecamp_tent", "surface_left", "static_anchor", 1.0, "equipment"),
        ("base_helicopter", "helicopter_hoist", "sky_path", "fly_hover", 1.0, "vehicle"),
        ("base_floodlight", "floodlight_tower", "surface_left", "static_anchor", 1.0, "equipment"),
    ],
    "urban_disaster": [
        ("base_fire_truck", "fire_truck", "street_right", "roll_in", 1.0, "vehicle"),
        ("base_ambulance", "ambulance", "street_left", "roll_in", 1.0, "vehicle"),
        ("base_floodlight", "floodlight_tower", "street_right", "static_anchor", 1.0, "equipment"),
        ("base_families", "crowd_waiting", "street_left", "idle_breathe", 1.0, "equipment"),
        ("base_helicopter", "helicopter", "sky_path", "fly_hover", 1.0, "vehicle"),
    ],
}
# Camera focus for the surface-mobilization cross-cut (a wide cutaway that also shows the trapped side)
MOBILIZATION_FOCUS: dict[str, list[str]] = {
    "cave_cutaway": ["surface_left", "cave_entrance"],
    "tunnel_collapse": ["surface_left", "tunnel_left"],
    "shaft_vertical": ["surface_right", "shaft_top"],
    "water_aviation": ["water_left", "water_surface"],
    "mountain_canyon": ["surface_left", "crevasse_bottom"],
    "urban_disaster": ["street_right", "rubble_top"],
}
_SURFACE_KINDS = ("surface", "sky", "water_surface")
_ROTOR_ASSETS = ("helicopter", "helicopter_hoist", "helicopter_hoist_litter")
_BIG_VEHICLES = frozenset(VESSEL_ASSETS | {
    "ambulance", "fire_truck", "helicopter", "helicopter_hoist", "helicopter_hoist_litter",
    "airliner_plane", "airliner_ditched", "plane_wreck", "plane_fuselage_wreck", "bird_flock",
    "excavator", "winch_truck", "auger_drill", "drill_rig_vertical", "sedan_car",
})
# Per-arena beat guide so the narration and the on-screen blocking describe the same moment
WORLD_BEAT_GUIDES: dict[str, str] = {
    "water_aviation": ("hook = the bird strike / engine failure IN THE AIR; trap = the powerless glide and the ditching on the "
                       "water; mobilization = ferries, rescue boats and helicopters racing in; breakthrough = passengers "
                       "climbing out onto the wings, slides and rafts; dilemma = the hull slowly sinking in freezing water "
                       "with minutes left; extraction = boat crews pulling everyone off the wings."),
    "cave_cutaway": ("hook = the group walking deep into the cave; trap = floodwater seals the sump to the ceiling; "
                     "mobilization = pumps, ambulances, helicopters and families at the surface; breakthrough = divers "
                     "surface beside the ledge; dilemma = why they cannot simply swim out; extraction = divers towing "
                     "survivors through the flooded passage to the entrance."),
    "tunnel_collapse": ("hook = workers deep inside the tunnel; trap = the roof collapses and rubble seals the bore; "
                        "mobilization = ambulances, floodlights, drills and crews at the portal; breakthrough = the rescue "
                        "pipe or drill advances; dilemma = the real setback (jammed drill, unstable rock); extraction = "
                        "survivors brought out through the pipe to ambulances."),
    "shaft_vertical": ("hook = someone at the bottom of a deep shaft; trap = the way up is lost; mobilization = rigs, "
                       "winches, ambulances and crowds on the surface; breakthrough = the rescue bore reaches them; "
                       "dilemma = the real danger of the lift; extraction = the hoist / capsule rising to the surface."),
    "mountain_canyon": ("hook = climbers high on the mountain; trap = the fall / crevasse / avalanche; mobilization = base "
                        "camp and helicopters; breakthrough = rescuers reach them; dilemma = weather or terrain; "
                        "extraction = the hoist or descent to safety."),
    "urban_disaster": ("hook = ordinary people in the building; trap = the collapse pins them in a void; mobilization = "
                       "fire trucks, ambulances and crews on the street; breakthrough = rescuers hear or reach them; "
                       "dilemma = unstable slabs; extraction = the survivor carried out to the street."),
}


# ---------------------------------------------------------------------------
# Pydantic schema
# ---------------------------------------------------------------------------
class StoryEntity(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    asset_id: str = Field(min_length=2, max_length=48)
    custom_prompt: str = Field(default="", max_length=90)
    role: str = "equipment"
    count: int = Field(default=1, ge=1, le=MAX_ENTITY_COUNT)
    formation: str = "single"
    color_variety: bool = False
    scale: float = Field(default=1.0, ge=SCALE_MIN, le=SCALE_MAX)
    style: str = "default"

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ENTITY_ROLES:
            raise ValueError(f"invalid entity role '{v}'")
        return v

    @field_validator("formation")
    @classmethod
    def _formation(cls, v: str) -> str:
        if v not in FORMATIONS:
            raise ValueError(f"invalid formation '{v}'")
        return v

    @field_validator("style")
    @classmethod
    def _style(cls, v: str) -> str:
        if v not in ENTITY_STYLES:
            raise ValueError(f"invalid style '{v}'")
        return v


class EntityState(BaseModel):
    entity_id: str
    visible: bool = True
    zone: str = ""
    from_zone: str = ""
    motion: str = "idle_breathe"
    headlamp: bool = False
    facing: str = "auto"
    trigger_p: float = Field(default=0.15, ge=0.0, le=0.9)
    sfx_cue: str = "none"

    @field_validator("motion")
    @classmethod
    def _motion(cls, v: str) -> str:
        if v not in MOTION_VERBS:
            raise ValueError(f"invalid motion '{v}'")
        return v

    @field_validator("facing")
    @classmethod
    def _facing(cls, v: str) -> str:
        if v not in FACINGS:
            raise ValueError(f"invalid facing '{v}'")
        return v

    @field_validator("sfx_cue")
    @classmethod
    def _sfx(cls, v: str) -> str:
        if v not in SFX_CUES:
            raise ValueError(f"invalid sfx_cue '{v}'")
        return v


class BeatCamera(BaseModel):
    shot: str = "WIDE_ESTABLISHING"
    focus: list[str] = Field(default_factory=list)
    x: float
    y: float
    zoom: float = Field(ge=0.6, le=2.6)
    track: str = ""

    @field_validator("shot")
    @classmethod
    def _shot(cls, v: str) -> str:
        if v not in CAMERA_SHOTS:
            raise ValueError(f"invalid camera shot '{v}'")
        return v


class BeatEnvironment(BaseModel):
    water_level_start: float = Field(default=0.0, ge=0.0, le=1.0)
    water_level_end: float = Field(default=0.0, ge=0.0, le=1.0)
    vessel_sink_start: float = Field(default=0.0, ge=0.0, le=1.0)
    vessel_sink_end: float = Field(default=0.0, ge=0.0, le=1.0)
    rain: bool = False
    rubble_collapsed: bool = False
    breach_open: bool = False
    visibility: str = "normal"

    @field_validator("visibility")
    @classmethod
    def _vis(cls, v: str) -> str:
        if v not in VISIBILITY_MODES:
            raise ValueError(f"invalid visibility '{v}'")
        return v


class MapLabel(BaseModel):
    anchor: str
    text: str = Field(min_length=2, max_length=MAP_LABEL_MAX_CHARS)


class StoryBeat(BaseModel):
    beat_index: int = Field(ge=0)
    role: str
    narration: str = Field(min_length=18)
    milestone: str = Field(default="", max_length=MILESTONE_MAX_CHARS)
    map_labels: list[MapLabel] = Field(default_factory=list, max_length=MAX_MAP_LABELS_PER_BEAT)
    camera: BeatCamera
    environment: BeatEnvironment = Field(default_factory=BeatEnvironment)
    entity_states: list[EntityState] = Field(min_length=1)

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ALL_BEAT_ROLES:
            raise ValueError(f"invalid beat role '{v}'")
        return v


class AftermathBeat(BaseModel):
    narration: str = Field(min_length=16)
    hero_or_event_name: str = Field(min_length=3, max_length=40)
    date_location: str = Field(min_length=4, max_length=48)
    stat_badge: str = Field(min_length=3, max_length=32)
    aftermath_summary: str = Field(min_length=12, max_length=AFTERMATH_SUMMARY_MAX_CHARS)


class PublishMeta(BaseModel):
    yt_title: str = Field(min_length=10, max_length=88)
    yt_description: str = Field(min_length=20)
    ig_caption: str = Field(min_length=20)


class RescueScript(BaseModel):
    story_id: str
    wikipedia_url: str
    headline_title: str = Field(min_length=4, max_length=44)
    location: str = Field(min_length=2, max_length=48)
    year: str = Field(pattern=r"^\d{4}$")
    crisis_theme: str
    accent_color: str
    world_type: str
    world_arena: str
    hud_subtitle: str = Field(min_length=4, max_length=HUD_SUBTITLE_MAX_CHARS)
    hook_overlay: list[str] = Field(default_factory=list, max_length=2)
    source_label: str = Field(default="Source: Wikipedia Archive", max_length=40)
    entities: list[StoryEntity] = Field(min_length=2, max_length=MAX_STORY_ENTITIES)
    beats: list[StoryBeat] = Field(min_length=MIN_VISUAL_BEATS, max_length=MAX_VISUAL_BEATS)
    aftermath_beat: AftermathBeat
    publish_meta: PublishMeta

    @field_validator("crisis_theme")
    @classmethod
    def _theme(cls, v: str) -> str:
        if v not in CRISIS_THEMES:
            raise ValueError(f"invalid crisis_theme '{v}'")
        return v

    @field_validator("accent_color")
    @classmethod
    def _accent(cls, v: str) -> str:
        if v not in ALLOWED_ACCENTS:
            raise ValueError(f"invalid accent_color '{v}'")
        return v

    @field_validator("world_type")
    @classmethod
    def _world(cls, v: str) -> str:
        if v not in WORLD_TYPES:
            raise ValueError(f"invalid world_type '{v}'")
        return v

    @model_validator(mode="after")
    def _cross_checks(self) -> RescueScript:
        if self.world_arena != self.world_type:
            raise ValueError("world_arena must equal world_type (one locked arena per episode)")
        ids = [e.id for e in self.entities]
        if len(ids) != len(set(ids)):
            raise ValueError("entity ids must be unique")
        zones = WORLD_LAYOUTS[self.world_type]["zones"]
        known = set(ids)
        for beat in self.beats:
            moving = False
            for st in beat.entity_states:
                if st.entity_id not in known:
                    raise ValueError(f"beat {beat.beat_index} references unknown entity '{st.entity_id}'")
                if st.visible and st.zone not in zones:
                    raise ValueError(f"beat {beat.beat_index} entity '{st.entity_id}' invalid zone '{st.zone}'")
                if st.visible and (st.from_zone or st.motion not in ("static_anchor", "idle_breathe")):
                    moving = True
            env = beat.environment
            if abs(env.water_level_end - env.water_level_start) > 0.04 or abs(env.vessel_sink_end - env.vessel_sink_start) > 0.04:
                moving = True
            if not moving:
                raise ValueError(f"beat {beat.beat_index} has no on-screen motion (travel, verb or water change)")
        return self


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------
def _world_catalog_for_prompt() -> str:
    lines: list[str] = []
    for wt, layout in WORLD_LAYOUTS.items():
        zone_bits = ", ".join(f"{z} ({spec['kind']})" for z, spec in layout["zones"].items())
        anchor_bits = ", ".join(layout["anchors"].keys())
        lines.append(f"  - {wt}: zones = {zone_bits}; map_label anchors = {anchor_bits}")
    return "\n".join(lines)


def _build_prompt(story: RescueStory, feedback: str = "") -> str:
    photo_note = (
        f"Wikimedia Commons photo credit to include in yt_description: {story.photo_credit}"
        if story.photo_credit
        else "No external photo credit required (documentary card will be used)."
    )
    fb_block = f"\nCRITICAL CORRECTION FROM PREVIOUS ATTEMPT:\n{feedback}\n" if feedback else ""
    rec_block = (
        f"\nPRIORITIZE THESE RECOMMENDED ASSETS: {', '.join(story.recommended_assets)}\n"
        if story.recommended_assets
        else ""
    )
    hint = normalize_world_type(getattr(story, "world_hint", ""))
    kit = ", ".join(sorted({k[1] for k in SURFACE_KITS.get(hint, [])}))
    return f"""You are the showrunner of {BRAND_NAME}, a viral Vox/Lemmino-style animated mini-documentary channel.
Write a gripping 50-56 second vertical 9:16 rescue Short as ONE continuous animated world.
Return ONLY valid JSON matching the schema below. No markdown fences, no commentary.

SOURCE FACTS (ground EVERY fact, number, name, date, place AND rescue method strictly in this Wikipedia text):
Title: {story.title}
URL: {story.wikipedia_url}
story_id: {story.story_id}
{photo_note}

WIKIPEDIA EXTRACT:
{story.extract}
{fb_block}
RETENTION & NARRATIVE RULES (viewers swipe away in 2 seconds - every line must earn the next):
1. Total spoken words across all beats + aftermath_beat MUST be {TARGET_MIN_WORDS}-{TARGET_MAX_WORDS}. Each beat narration 20-26 words.
2. EXACTLY 6 visual beats (roles in this order) + a short aftermath_beat:
   - Beat 0 "hook" (6-7s): open on the most shocking concrete stake + impossible scale in the FIRST 6 words
     ("Twelve boys. Four kilometres underground. And the water was rising."). End on a curiosity gap.
     NEVER open with a date/year/time ("On June 23", "In 2018", "At 5:30") or a slow setup ("after practice").
   - Beat 1 "trap": the hazard physically SEALS them in on screen (water hits the cave ceiling / rock fills the tunnel
     floor-to-ceiling / both engines die).
   - Beat 2 "mobilization": cross-cut to the surface - vehicles, helicopters, pumps, floodlights, families - with
     concrete numbers FROM THE EXTRACT (rescuers, days without contact, litres pumped, distance).
   - Beat 3 "breakthrough": specialist rescuers push through the sealed hazard and find the survivors alive.
   - Beat 4 "dilemma": the TRUE obstacle and the TRUE method exactly as the extract states it (e.g. sedation +
     full-face masks, rat-hole miners after the auger broke, ferries reaching a sinking plane). NEVER invent or soften a
     method; if the extract does not explain it, state only what it does say.
   - Beat 5 "extraction": ACT OUT the real extraction step by step (divers towing tethered survivors through the flooded
     sump to waiting ambulances, capsule hoisting up the shaft, ferries pulling passengers off the wings).
   - BEAT GUIDE FOR THIS ARENA ({hint}): {WORLD_BEAT_GUIDES.get(hint, "")}
     Each beat's narration MUST describe what is on screen in that beat (never narrate the ditching during the
     boats beat, or the outcome during the extraction beat - the outcome belongs ONLY to aftermath_beat).
   - aftermath_beat: 14-20 words, factual outcome + one short punchy closing line. No cliches ("never give up",
     "against all odds", "human spirit").
     STRICT FACTUAL OUTRO RULE: NEVER confuse "no fatalities / no serious injuries" with "without significant
     aircraft damage", "without structural damage", or "undamaged". Only state outcomes confirmed by the extract
     (e.g. "All 155 aboard survived after the A320 ditched in the icy Hudson River").
   - TTS SMOOTHNESS: write clean, crisp spoken prose that enunciates naturally (avoid awkward vowel-eliding
     phrases like "into immediate" -> write "into an immediate").
3. `hook_overlay`: 1-2 ultra-short kinetic title lines for the first 3 seconds (max {HOOK_LINE_MAX_CHARS} chars each,
   UPPERCASE, complete words, numbers only from the extract) that state the STAKES, never a flight number or a vague
   teaser, e.g. ["12 BOYS. 1 FLOODED CAVE.", "4 KM UNDERGROUND"] or ["BOTH ENGINES DEAD", "155 PEOPLE ON BOARD"].

PERSISTENT WORLD RULES (CRITICAL):
4. Pick ONE `world_arena` for the WHOLE episode (suggested for this story: "{hint}"). Every beat renders inside this same
   single continuous world - never switch arenas between beats:
{_world_catalog_for_prompt()}
5. Declare every character/vehicle/tool ONCE in top-level `entities[]` (max 12) with a unique snake_case `id`.
   - Group fidelity: "12 boys" -> ONE entity {{asset_id:"child_trapped", count:12, formation:"huddle_cluster", color_variety:true}}
     plus a separate count:1 adult coach (asset "adult_civilian_walking" with style:"civilian").
     "2 divers" -> count:2, formation:"pair_tandem". 33-41 miners/workers -> count:14 (max {MAX_ENTITY_COUNT}), huddle_cluster.
   - roles: victim | rescuer | vehicle | equipment | hazard | backdrop.
   - LIVING SURFACE: include at least 3 surface vehicles / base props for this world (e.g. {kit or "ambulance, helicopter"})
     and show them in the "mobilization" beat (roll_in vehicles, fly_hover helicopter, pump_running pumps).
6. Each beat lists `entity_states[]` = where each entity IS in that beat (zones of the chosen world only).
   - Survivors STAY VISIBLE in their zone across beats (they persist automatically if omitted; never hide them mid-story).
   - To move an entity, give it a new `zone` + a travel motion (walk_in / run_escape / swim_approach / swim_guide_out /
     crawl_forward / descend_vertical / ascend_vertical / roll_in / evacuate_out / transfer_stream / fly_hover).
     Use `transfer_stream` when survivors transfer sequentially across a gap (e.g. wing/raft to ferry deck).
   - Survivors reach their refuge in the hook beat; the trap beat then seals them in (they huddle, never walk through rising water).
   - Stationary people use wave_help / huddle_shake / work_dig / idle_breathe (never a walking verb once they stop).
   - The extraction beat travels BACK toward the exit (survivors who walked left->right into a cave are guided right->left out).
   - Prefer action-matched canonical assets: child_walking + adult_civilian_walking (walk-ins), diver_guiding_survivor + child_swimming_guided
     (dive extraction), worker_walking / worker_sitting_waiting / rathole_miner_digging (tunnels), passenger_on_wing / life_raft /
     coast_guard_boat / commuter_ferry / airliner_ditched (water landings), rescue_capsule (shafts), gurney_rolling / survivor_foil_blanket (handover).
   - LIFE RAFTS: whenever narration mentions "life raft" or "life rafts", include a visible `life_raft` entity in that beat!
   - ZONE PHYSICS: ambulance, helicopter, water_pump_hose, fire_truck, floodlight_tower, command_tent, crowd_waiting, suburban_houses,
     mountain_ridge, drill_rig_vertical, rescue_tripod, basecamp_tent ONLY in surface/shore/sky zones. Road vehicles are
     STRICTLY FORBIDDEN on open water_surface. divers NEVER in surface zones. Boats/ferries only on water_surface zones.
   - Set headlamp:true for divers/miners/rescuers in dark underground zones (bright beams light up the survivors).
7. Per beat `environment`: water_level_end (0.0 dry -> 1.0 fully flooded; continues from the previous beat; >= 0.75 means the
   sump is sealed to the ceiling), vessel_sink_end (0.0 floating -> 1.0 sinking deeper into water; MUST increase when narration
   mentions a hull sinking/filling with water), rain (surface only), rubble_collapsed (collapse happens on screen and seals
   the bore), breach_open (rescue pipe/bore completed), visibility (normal | dark | storm | smoke).
8. Per beat `camera`: specify `shot` ("WIDE_ESTABLISHING" | "MEDIUM_ACTION" | "TIGHT_DETAIL") + `focus` (1-2 zone names).
   Vary shots cinematically: WIDE_ESTABLISHING for full scale / skyline / surface mobilization, MEDIUM_ACTION (zoom ~1.75) for
   wing/raft/ferry boarding or chamber action, TIGHT_DETAIL (zoom ~2.25) for intimate sinking/trapped drama.
   Real-world physical proportions are locked automatically (scale stays 0.92-1.08).
9. Minimal HUD only (clean viewport, zero floating orphan labels):
   - `hud_subtitle`: e.g. "THAM LUANG • 2018" (max {HUD_SUBTITLE_MAX_CHARS} chars).
   - Per beat `milestone`: ONE short verified factual anchor from the extract, e.g. "DAY 1", "4 KM DEEP", "DAY 9", "DAY 17 — RESCUED"
     (max {MILESTONE_MAX_CHARS} chars, complete words). Use "" if no verified anchor. Never invent numbers.
   - Leave `map_labels` as `[]`.
10. COMPLETE WORDS ONLY everywhere: headline_title <= {HEADLINE_MAX_CHARS} chars, aftermath_summary <= 92 chars.
11. UNIFIED FLAT SOLID-COLOR VECTOR LIBRARY (canonical real-world scale; people animated as jointed puppets; props rendered by PropRig):
{format_catalog_for_prompt()}
{rec_block}
12. BRANDING: yt_title max 82 chars ending with "#Shorts" (curiosity-driven, no clickbait lies); include
    "#OutAlive #SurvivalStories #RealRescue #Shorts".

EXACT JSON SCHEMA:
{{
  "story_id": "{story.story_id}",
  "wikipedia_url": "{story.wikipedia_url}",
  "headline_title": "max {HEADLINE_MAX_CHARS} chars",
  "location": "City, Country",
  "year": "YYYY",
  "crisis_theme": "{' | '.join(CRISIS_THEMES)}",
  "accent_color": "{' | '.join(ALLOWED_ACCENTS)}",
  "world_type": "{' | '.join(WORLD_TYPES)}",
  "world_arena": "same value as world_type",
  "hud_subtitle": "THAM LUANG • 2018",
  "hook_overlay": ["12 BOYS. 1 FLOODED CAVE.", "4 KM UNDERGROUND"],
  "entities": [
    {{"id": "boys", "asset_id": "child_trapped", "role": "victim", "count": 12, "formation": "huddle_cluster",
      "color_variety": true, "scale": 1.0, "style": "default"}},
    {{"id": "coach", "asset_id": "adult_civilian_walking", "role": "victim", "count": 1, "formation": "single",
      "color_variety": false, "scale": 1.0, "style": "civilian"}},
    {{"id": "divers", "asset_id": "diver_guiding_survivor", "role": "rescuer", "count": 2, "formation": "pair_tandem",
      "color_variety": false, "scale": 1.0, "style": "default"}},
    {{"id": "ambulance", "asset_id": "ambulance", "role": "vehicle", "count": 1, "formation": "single",
      "color_variety": false, "scale": 1.0, "style": "default"}}
  ],
  "beats": [
    {{
      "beat_index": 0,
      "role": "hook",
      "narration": "20-26 words, shocking stake in the first 6 words, no date opener",
      "milestone": "DAY 1",
      "map_labels": [],
      "camera": {{"shot": "WIDE_ESTABLISHING", "focus": ["cave_entrance"]}},
      "environment": {{"water_level_end": 0.0, "vessel_sink_end": 0.0, "rain": true, "rubble_collapsed": false, "breach_open": false, "visibility": "storm"}},
      "entity_states": [
        {{"entity_id": "boys", "visible": true, "zone": "dry_ledge", "from_zone": "cave_entrance", "motion": "walk_in",
          "headlamp": false, "facing": "auto", "trigger_p": 0.1, "sfx_cue": "none"}}
      ]
    }}
  ],
  "aftermath_beat": {{
    "narration": "14-20 words factual outcome + short punchy closing line",
    "hero_or_event_name": "max 36 chars",
    "date_location": "MONTH YYYY • LOCATION",
    "stat_badge": "ALL 13 SAVED • 18 DAYS",
    "aftermath_summary": "max 92 chars complete factual sentence"
  }},
  "publish_meta": {{
    "yt_title": "max 82 chars ending with #Shorts",
    "yt_description": "Concise factual summary + Wikipedia URL + photo credit + #OutAlive #SurvivalStories #RealRescue #Shorts",
    "ig_caption": "Punchy hook + factual caption + 5 hashtags"
  }}
}}"""


def _redact(text: str, keys: list[tuple[str, str]]) -> str:
    out = str(text)
    for _name, key in keys:
        out = out.replace(key, "[REDACTED]")
    return out


def _call_gemini_raw(prompt: str) -> dict[str, Any]:
    keys = get_gemini_keys()
    if not keys:
        raise RuntimeError("No Gemini API key configured. Set GEMINI_API_KEY, GOOGLE_API_KEY, or G_API_KEY.")
    from google import genai
    from google.genai import types

    errors: list[str] = []
    for round_idx in range(2):
        saw_transient = False
        for model in GEMINI_MODELS:
            for env_name, api_key in keys:
                for attempt in range(3):
                    try:
                        client = genai.Client(api_key=api_key)
                        resp = client.models.generate_content(
                            model=model,
                            contents=prompt,
                            config=types.GenerateContentConfig(
                                temperature=0.35,
                                response_mime_type="application/json",
                            ),
                        )
                        raw = (getattr(resp, "text", None) or "").strip()
                        if not raw:
                            msg = f"empty response model={model} key={env_name}"
                            print(f"[script_director] {msg}")
                            errors.append(msg)
                            break
                        if raw.startswith("```"):
                            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                        data = json.loads(raw)
                        if not isinstance(data, dict):
                            msg = f"non-object JSON ({type(data).__name__}) model={model}"
                            print(f"[script_director] {msg}")
                            errors.append(msg)
                            break
                        print(f"[script_director] LLM OK model={model} key={env_name}")
                        return data
                    except json.JSONDecodeError as exc:
                        msg = f"invalid JSON model={model} attempt={attempt + 1}: {exc}"
                        print(f"[script_director] {msg}")
                        errors.append(msg)
                        if attempt == 0:
                            continue
                        break
                    except Exception as exc:
                        code = getattr(exc, "code", None) or getattr(exc, "status_code", None) or ""
                        msg = (
                            f"model={model} key={env_name} attempt={attempt + 1} status={code} "
                            f"{type(exc).__name__}: {_redact(str(exc), keys)[:260]}"
                        )
                        print(f"[script_director] LLM CALL FAILED: {msg}")
                        errors.append(msg)
                        if str(code) in ("429", "503"):
                            saw_transient = True
                            if attempt < 2:
                                time.sleep(4 * (attempt + 1))
                                continue
                        break
        if round_idx == 0 and saw_transient:
            print("[script_director] Transient 429/503 across models; cooling down 15s before retry round 2...")
            time.sleep(15)
        else:
            break

    raise RuntimeError(
        "Gemini script generation failed across all models/keys (zero silent fallback). Errors: "
        + " | ".join(errors[:4])
    )


# ---------------------------------------------------------------------------
# Deterministic normalization
# ---------------------------------------------------------------------------
def _slug_id(raw: Any, fallback: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", str(raw or "").lower()).strip("_")
    if not s or not s[0].isalpha():
        s = fallback
    return s[:32] if len(s) >= 2 else fallback


def _default_role_for_asset(asset_id: str) -> str:
    if asset_id in BACKDROP_CUTOUT_IDS:
        return "backdrop"
    if asset_id in ("child_trapped", "worker_crouching", "victim_pinned", "person_reaching_up"):
        return "victim"
    if asset_id in HUMAN_ACTOR_ASSETS:
        return "rescuer"
    if asset_id in VESSEL_ASSETS or asset_id in ("ambulance", "fire_truck", "helicopter", "sedan_car",
                                                  "airliner_plane", "plane_fuselage_wreck"):
        return "vehicle"
    if asset_id in ("rock_boulder", "rock_debris_pile", "collapsed_beam", "flame_cluster", "steel_rebar", "bird_flock"):
        return "hazard"
    return "equipment"


def _to_float(v: Any, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _short_place(location: str, title: str) -> str:
    return str(location or "").split(",")[0].strip() or str(title or "").strip()


def _normalize_entities(raw_entities: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, ent in enumerate(raw_entities if isinstance(raw_entities, list) else []):
        if not isinstance(ent, dict):
            continue
        raw_aid = re.sub(r"[^a-z0-9_]+", "_", str(ent.get("asset_id") or "").lower()).strip("_")[:48]
        if len(raw_aid) < 2:
            continue
        aid = canonical_asset_id(raw_aid)
        eid = _slug_id(ent.get("id") or aid, f"entity_{idx}")
        while eid in seen:
            eid = f"{eid[:28]}_{idx}"
        seen.add(eid)
        role = str(ent.get("role") or "")
        if role not in ENTITY_ROLES:
            role = _default_role_for_asset(aid)
        cnt = int(max(1, min(MAX_ENTITY_COUNT, round(_to_float(ent.get("count"), 1.0)))))
        if aid in _BIG_VEHICLES:
            cnt = 1  # several hulls / aircraft / trucks in one formation just stack into an unreadable pile
        form = str(ent.get("formation") or "")
        if form not in FORMATIONS:
            form = "huddle_cluster" if cnt > 2 else ("pair_tandem" if cnt == 2 else "single")
        if cnt == 1:
            form = "single"
        style = str(ent.get("style") or "default")
        out.append({
            "id": eid,
            "asset_id": aid,
            "custom_prompt": word_safe_truncate(str(ent.get("custom_prompt") or ""), 88),
            "role": role,
            "count": cnt,
            "formation": form,
            "color_variety": bool(ent.get("color_variety", cnt > 1)),
            "scale": round(max(SCALE_MIN, min(SCALE_MAX, _to_float(ent.get("scale"), 1.0))), 2),
            "style": style if style in ENTITY_STYLES else "default",
        })
    return out[:12]


def _normalize_state(st: dict[str, Any], ent: dict[str, Any], world: str) -> dict[str, Any]:
    aid = ent["asset_id"]
    role = ent["role"]
    zone = str(st.get("zone") or "")
    if not zone_spec(world, zone):
        zone = default_zone_for(world, aid, role)
    zone = nearest_valid_zone(world, aid, role, zone)
    from_zone = str(st.get("from_zone") or "")
    if from_zone and (not zone_spec(world, from_zone) or from_zone == zone):
        from_zone = ""
    if from_zone:
        from_zone = nearest_valid_zone(world, aid, role, from_zone)
        if from_zone == zone:
            from_zone = ""
    motion = str(st.get("motion") or st.get("motion_verb") or "")
    motion = _LEGACY_MOTION.get(motion, motion)
    if motion not in MOTION_VERBS:
        motion = "walk_in" if from_zone else "idle_breathe"
    facing = str(st.get("facing") or "auto")
    sfx = str(st.get("sfx_cue") or "none")
    return {
        "entity_id": ent["id"],
        "visible": bool(st.get("visible", True)),
        "zone": zone,
        "from_zone": from_zone,
        "motion": motion,
        "headlamp": bool(st.get("headlamp", False)),
        "facing": facing if facing in FACINGS else "auto",
        "trigger_p": round(max(0.0, min(0.9, _to_float(st.get("trigger_p"), 0.15))), 2),
        "sfx_cue": sfx if sfx in SFX_CUES else "none",
    }


def _resolve_camera(world: str, beat: dict[str, Any], entities: dict[str, dict[str, Any]]) -> dict[str, Any]:
    raw = beat.get("camera") if isinstance(beat.get("camera"), dict) else {}
    shot = str(raw.get("shot") or beat.get("camera_shot") or "").upper().strip()
    if shot not in CAMERA_SHOTS:
        shot = ""
    focus_raw = raw.get("focus")
    focus_list = [focus_raw] if isinstance(focus_raw, str) else (focus_raw if isinstance(focus_raw, list) else [])
    focus = [str(z) for z in focus_list if zone_spec(world, str(z))][:3]
    zoom_hint = _to_float(raw.get("zoom"), 0.0) if raw.get("zoom") is not None else 0.0
    if shot and zoom_hint <= 0.0:
        zoom_hint = CAMERA_SHOT_ZOOMS[shot]
    visible_zones = [s["zone"] for s in beat.get("entity_states") or [] if s.get("visible") and s.get("zone")]
    # A shot of empty scenery (e.g. only the flooded sump) re-frames with the survivors as the hero zone
    if focus and not any(z in visible_zones for z in focus):
        hero = [s["zone"] for s in beat.get("entity_states") or []
                if s.get("visible") and entities.get(s["entity_id"], {}).get("role") == "victim"]
        hero = hero or visible_zones
        if hero:
            focus = [hero[0], *[z for z in focus if z != hero[0]]][:2]

    def _infer_shot(z_val: float) -> str:
        if shot:
            return shot
        if z_val >= 2.05:
            return "TIGHT_DETAIL"
        if z_val >= 1.45:
            return "MEDIUM_ACTION"
        return "WIDE_ESTABLISHING"

    # Explicit cinematic MEDIUM_ACTION / TIGHT_DETAIL close-up: lock zoom around the focus zone directly
    if shot in ("MEDIUM_ACTION", "TIGHT_DETAIL") and focus:
        target_z = max(1.38, min(2.5, zoom_hint or CAMERA_SHOT_ZOOMS[shot]))
        pts = [zone_point(world, z) for z in focus]
        tx = sum(p[0] for p in pts) / len(pts)
        ty = sum(p[1] for p in pts) / len(pts) - (30.0 if world == "water_aviation" else 60.0)
        cx, cy, cz = clamp_camera(tx, ty, target_z)
        return {"shot": shot, "focus": focus, "x": cx, "y": cy, "zoom": cz, "track": ""}

    # Surface mobilization cross-cut: a wide establishing shot of the rescue base, never a tracking shot
    if beat.get("role") == "mobilization" and focus:
        framed = auto_frame(world, focus, zoom_hint=zoom_hint or 0.9)
        return {"shot": _infer_shot(framed["zoom"]), "focus": focus, "x": framed["x"], "y": framed["y"], "zoom": framed["zoom"], "track": ""}
    # Zones that receive arriving entities this beat (rescuers reaching survivors, etc.)
    visible = [s for s in beat.get("entity_states") or [] if s.get("visible")]
    victim_zones = {s["zone"] for s in visible if entities.get(s["entity_id"], {}).get("role") == "victim"}
    arrival_zones = [s["zone"] for s in visible if s.get("from_zone")]

    # Auto-track the most important long-distance traveller (survivors first, then rescuers). A rescuer
    # arriving INTO the survivors' zone is not tracked: the camera frames the meeting point instead.
    track = ""
    best_rank = 99
    for st in visible:
        if not st.get("from_zone") or st.get("motion") == "transfer_stream":
            continue
        ent = entities.get(st["entity_id"], {})
        role = ent.get("role", "")
        if role != "victim" and st["zone"] in victim_zones:
            continue
        ax, ay = zone_point(world, st["from_zone"])
        bx, by = zone_point(world, st["zone"])
        if ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 < _TRACK_MIN_DISTANCE:
            continue
        rank = {"victim": 0, "rescuer": 1, "vehicle": 2}.get(role, 5)
        if rank < best_rank:
            best_rank, track = rank, st["entity_id"]

    if track:
        st = next(s for s in visible if s["entity_id"] == track)
        sx, sy = zone_point(world, st["from_zone"])
        zoom = max(0.9, min(1.35, zoom_hint or 1.05))
        cx, cy, cz = clamp_camera(sx, sy - 90, zoom)
        return {"shot": _infer_shot(cz), "focus": focus, "x": cx, "y": cy, "zoom": cz, "track": track}

    if focus:
        zones = focus
    else:
        zones = [z for z in arrival_zones if zone_spec(world, z)]
        zones += [z for z in active_zones_for_beat(world, beat, entities) if z not in zones]
    framed = auto_frame(world, zones, zoom_hint=zoom_hint or None, extend_approach=arrival_zones)
    return {"shot": _infer_shot(framed["zoom"]), "focus": zones[:3], "x": framed["x"], "y": framed["y"], "zoom": framed["zoom"], "track": ""}


def _enforce_extraction_direction(data: dict[str, Any], world: str, ents: dict[str, dict[str, Any]]) -> bool:
    """Beat 4 must ACT OUT the rescue back toward the exit (e.g. right -> left out of a deep cave).

    Survivors that stay put (or move deeper) in the extraction beat are routed to the world's exit
    zone, and rescuers sharing their zone travel with them as a convoy. Returns True if anything changed.
    """
    beats = data.get("beats") or []
    if len(beats) < 2:
        return False
    exit_zone = WORLD_LAYOUTS[world]["roles"].get("exit")
    if not exit_zone:
        return False
    ex = zone_point(world, exit_zone)

    def dist(z: str) -> float:
        px, py = zone_point(world, z)
        return ((px - ex[0]) ** 2 + (py - ex[1]) ** 2) ** 0.5

    prev = {s["entity_id"]: s for s in beats[-2]["entity_states"]}
    cur = {s["entity_id"]: s for s in beats[-1]["entity_states"]}
    changed = False
    moved_from: set[str] = set()
    for eid, st in cur.items():
        p = prev.get(eid)
        if ents.get(eid, {}).get("role") != "victim" or not st.get("visible") or not (p and p.get("visible")):
            continue
        if p["zone"] == exit_zone:
            continue
        if st["zone"] == p["zone"] or dist(st["zone"]) >= dist(p["zone"]) - 1.0:
            aid = ents[eid]["asset_id"]
            st["zone"] = nearest_valid_zone(world, aid, "victim", exit_zone)
            st["motion"] = "swim_guide_out" if world == "cave_cutaway" else "evacuate_out"
            st.pop("persisted", None)
            moved_from.add(p["zone"])
            changed = True
    for eid, st in cur.items():
        p = prev.get(eid)
        ent = ents.get(eid, {})
        if ent.get("role") != "rescuer" or not st.get("visible") or not (p and p.get("visible")):
            continue
        if p["zone"] in moved_from and st["zone"] == p["zone"]:
            st["zone"] = nearest_valid_zone(world, ent["asset_id"], "rescuer", exit_zone)
            st["motion"] = "swim_guide_out" if ent["asset_id"].startswith("diver") else "evacuate_out"
            st.pop("persisted", None)
            changed = True
    if changed:
        print(f"[script_director] Extraction routed toward exit zone '{exit_zone}'")
    return changed


def _normalize_hook_overlay(raw: Any, headline: str, fact_corpus: str) -> list[str]:
    """1-2 uppercase kinetic cold-open lines (complete words, grounded numbers); headline fallback."""
    lines = [raw] if isinstance(raw, str) else (raw if isinstance(raw, list) else [])
    out: list[str] = []
    for ln in lines[:2]:
        txt = word_safe_upper(re.sub(r"\s+", " ", str(ln or "")).strip(), HOOK_LINE_MAX_CHARS)
        if len(txt) >= 3 and numbers_grounded(txt, fact_corpus):
            out.append(txt)
    if out:
        return out
    words = str(headline or "").upper().split()
    first: list[str] = []
    for w in words:
        if len(" ".join([*first, w])) > HOOK_LINE_MAX_CHARS:
            break
        first.append(w)
    rest = word_safe_upper(" ".join(words[len(first):]), HOOK_LINE_MAX_CHARS)
    return [ln for ln in (" ".join(first), rest) if len(ln) >= 3][:2]


def _role_index(beats: list[dict[str, Any]], role: str, default: int) -> int:
    for i, b in enumerate(beats):
        if b.get("role") == role:
            return i
    return min(default, len(beats) - 1)


def _inject_surface_kit(data: dict[str, Any], world: str, ent_by_id: dict[str, dict[str, Any]]) -> None:
    """Living surface: guarantee >= 3 grounded vehicles / base props, arriving in the mobilization beat."""
    beats = data.get("beats") or []
    kit = SURFACE_KITS.get(world) or []
    if len(beats) < 3 or not kit:
        return
    mob = _role_index(beats, "mobilization", 2)
    entities = data["entities"]
    present = {e["asset_id"] for e in entities if e["asset_id"] in MOBILIZATION_ASSETS}
    shown_in_mob = {
        ent_by_id[s["entity_id"]]["asset_id"]
        for s in beats[mob]["entity_states"]
        if s.get("visible", True) and ent_by_id.get(s["entity_id"], {}).get("asset_id") in MOBILIZATION_ASSETS
    }
    # LLM-declared base assets that never appear on screen are brought into the mobilization beat
    mob_ids = {s["entity_id"] for s in beats[mob]["entity_states"]}
    for ent in entities:
        if ent["asset_id"] not in MOBILIZATION_ASSETS or ent["id"] in mob_ids:
            continue
        if ent["asset_id"] not in SURFACE_ONLY_ASSETS and ent["asset_id"] not in VESSEL_ASSETS:
            continue
        seen_before = any(s["entity_id"] == ent["id"] and s.get("visible", True)
                          for b in beats[:mob] for s in b["entity_states"])
        if not seen_before:
            zone = nearest_valid_zone(world, ent["asset_id"], ent["role"], default_zone_for(world, ent["asset_id"], ent["role"]))
            motion = "fly_hover" if ent["asset_id"].startswith("helicopter") else ("roll_in" if ent["role"] == "vehicle" else "idle_breathe")
            beats[mob]["entity_states"].append(_normalize_state(
                {"entity_id": ent["id"], "zone": zone, "motion": motion, "trigger_p": 0.08}, ent, world))
            shown_in_mob.add(ent["asset_id"])
    added = 0
    target = min(4, len(kit))
    for eid, aid, zone, motion, scale, role in kit:
        if len(shown_in_mob) >= target:
            break
        if aid in present or eid in ent_by_id or len(entities) >= MAX_STORY_ENTITIES:
            continue
        ent = {"id": eid, "asset_id": aid, "custom_prompt": "", "role": role, "count": 1, "formation": "single",
               "color_variety": False, "scale": scale, "style": "default"}
        entities.append(ent)
        ent_by_id[eid] = ent
        present.add(aid)
        shown_in_mob.add(aid)
        beats[mob]["entity_states"].append(_normalize_state(
            {"entity_id": eid, "zone": zone, "motion": motion, "trigger_p": 0.06 + 0.08 * added}, ent, world))
        added += 1
    if added:
        print(f"[script_director] Living surface: injected {added} rescue-base asset(s) into beat {mob}")
    # Mobilization camera cross-cuts to the surface base when the LLM framed something else
    cam = beats[mob].get("camera") if isinstance(beats[mob].get("camera"), dict) else {}
    focus = cam.get("focus") if isinstance(cam.get("focus"), list) else []
    if not any(zone_kind(world, str(z)) in _SURFACE_KINDS for z in focus):
        beats[mob]["camera"] = {**cam, "focus": list(MOBILIZATION_FOCUS.get(world, [])), "zoom": 0.85}


def _enforce_seal_profile(data: dict[str, Any], world: str, ent_by_id: dict[str, dict[str, Any]]) -> None:
    """Claustrophobic trapping: the hazard must visibly SEAL the survivors in (water to the ceiling / rubble)."""
    beats = data.get("beats") or []
    if len(beats) < 3:
        return
    trap = _role_index(beats, "trap", 1)
    last = len(beats) - 1
    if world == "cave_cutaway":
        beats[0]["environment"]["water_level_end"] = min(0.12, beats[0]["environment"]["water_level_end"])
        for i in range(trap, last + 1):
            env = beats[i]["environment"]
            floor = 0.82 if i == trap else (0.66 if i == last else 0.76)
            env["water_level_end"] = round(max(floor, min(0.95, env["water_level_end"])), 2)
        if beats[trap]["environment"]["visibility"] == "normal":
            beats[trap]["environment"]["visibility"] = "dark"
    elif world == "tunnel_collapse" and not any(b["environment"]["rubble_collapsed"] for b in beats):
        beats[trap]["environment"]["rubble_collapsed"] = True
    # Survivors reach their refuge in the hook beat; in the trap beat they huddle (never wade through rising water)
    for st in beats[trap]["entity_states"]:
        if ent_by_id.get(st["entity_id"], {}).get("role") == "victim" and st.get("motion") in ("walk_in", "run_escape"):
            prev = next((s for s in beats[trap - 1]["entity_states"] if s["entity_id"] == st["entity_id"]), None)
            if prev and prev.get("visible", True) and prev.get("zone") != st.get("zone") and trap > 0:
                prev["zone"] = st["zone"]
                if prev.get("motion") not in TRAVEL_VERBS:
                    prev["motion"] = "walk_in"
            st["motion"] = "huddle_shake"
            st["from_zone"] = ""


def _ensure_entity(data: dict[str, Any], ent_by_id: dict[str, dict[str, Any]], assets: tuple[str, ...], eid: str,
                   role: str, scale: float) -> dict[str, Any]:
    """Return the first declared entity using one of `assets`, or add a single-instance one."""
    for e in data["entities"]:
        if e["asset_id"] in assets:
            return e
    while eid in ent_by_id:
        eid = f"{eid}_x"
    ent = {"id": eid, "asset_id": assets[0], "custom_prompt": "", "role": role, "count": 1, "formation": "single",
           "color_variety": False, "scale": scale, "style": "default"}
    data["entities"].append(ent)
    ent_by_id[eid] = ent
    return ent


def _block(beat: dict[str, Any], ent: dict[str, Any], world: str, **state: Any) -> None:
    """Overwrite one entity's state in a beat with a deterministic, physically valid blocking."""
    beat["entity_states"] = [s for s in beat["entity_states"] if s["entity_id"] != ent["id"]]
    beat["entity_states"].append(_normalize_state({"entity_id": ent["id"], **state}, ent, world))


def _choreograph_water_aviation(data: dict[str, Any], ent_by_id: dict[str, dict[str, Any]]) -> None:
    """Deterministic blocking for water landings at canonical real-world scale + cinematic shot cuts:

    hook (WIDE): airliner climbing, bird flock strike | trap (WIDE): powerless glide + river splashdown |
    mobilization (WIDE): ditched hull + life_raft beside wing, ferry + coast guard racing in, helicopter overhead,
    ambulance anchored strictly on shore_left pier | breakthrough (MEDIUM): wing + raft evacuation close-up |
    dilemma (TIGHT): hull visibly sinking deeper in freezing river | extraction (MEDIUM): staggered transfer_stream
    across drooping catenary rescue rope onto the ferry's lower_boarding_deck.
    """
    world = "water_aviation"
    beats = data["beats"]
    n = len(beats)
    if n < 5:
        return
    trap = _role_index(beats, "trap", 1)
    mob = max(trap + 1, _role_index(beats, "mobilization", 2))
    brk = min(n - 2, max(mob + 1, _role_index(beats, "breakthrough", 3)))
    dil = min(n - 2, max(brk, _role_index(beats, "dilemma", 4)))
    last = n - 1
    corpus = " ".join(str(b.get("narration") or "") for b in beats).lower()
    entities = data["entities"]

    victims = [e for e in entities if e["role"] == "victim" and e["asset_id"] in HUMAN_ACTOR_ASSETS]
    pax = victims[0] if victims else _ensure_entity(data, ent_by_id, ("passenger_on_wing",), "passengers", "victim", 1.0)
    pax["role"] = "victim"
    pax["count"] = max(8, min(12, int(pax.get("count", 10))))
    pax["formation"] = "spread_row"
    pax["color_variety"] = True
    pax["scale"] = 1.0
    flying = _ensure_entity(data, ent_by_id, ("airliner_plane",), "aircraft", "vehicle", 1.0)
    ditched = _ensure_entity(data, ent_by_id, ("airliner_ditched",), "aircraft_ditched", "vehicle", 1.0)
    raft = _ensure_entity(data, ent_by_id, ("life_raft",), "life_raft", "vehicle", 1.0)
    birds = None
    if any(e["asset_id"] == "bird_flock" for e in entities) or re.search(r"\b(bird|birds|geese|goose|flock)\b", corpus):
        birds = _ensure_entity(data, ent_by_id, ("bird_flock",), "geese", "hazard", 1.0)
    ferry = _ensure_entity(data, ent_by_id, ("commuter_ferry", "rescue_boat"), "ferry", "vehicle", 1.0)
    for e in (flying, ditched, raft, ferry):
        e["scale"] = round(max(SCALE_MIN, min(SCALE_MAX, float(e.get("scale", 1.0)))), 2)

    # Keep the river readable: one ditched hull, one life raft beside wing, one ferry, at most one extra rescue boat
    keep_extra_boat = next((e for e in entities if e["asset_id"] in ("coast_guard_boat", "rescue_boat") and e is not ferry), None)
    core = {pax["id"], flying["id"], ditched["id"], raft["id"], ferry["id"]} | ({birds["id"]} if birds else set())
    drop = {e["id"] for e in entities if e["id"] not in core and (
        (e["asset_id"] in VESSEL_ASSETS and e is not keep_extra_boat)
        or e["asset_id"] in ("airliner_plane", "airliner_ditched", "bird_flock", "plane_wreck")
        or e["role"] == "victim")}
    if drop:
        data["entities"] = entities = [e for e in entities if e["id"] not in drop]
        for eid in drop:
            ent_by_id.pop(eid, None)
        for b in beats:
            b["entity_states"] = [s for s in b["entity_states"] if s["entity_id"] not in drop]

    cams: dict[int, tuple[str, list[str], float]] = {
        0: ("WIDE_ESTABLISHING", ["sky_path"], 1.05),
        trap: ("WIDE_ESTABLISHING", ["water_surface"], 1.08),
        mob: ("WIDE_ESTABLISHING", ["water_left", "water_surface", "shore_left"], 0.92),
        brk: ("MEDIUM_ACTION", ["water_surface"], 1.78),
        dil: ("TIGHT_DETAIL", ["water_surface"], 2.25),
        last: ("MEDIUM_ACTION", ["water_left", "water_surface"], 1.42),
    }
    for i, beat in enumerate(beats):
        beat["environment"]["water_level_start"] = 0.0
        beat["environment"]["water_level_end"] = 0.0
        # Real sinking progression during dilemma and extraction beats
        if i < dil:
            beat["environment"]["vessel_sink_start"] = 0.0
            beat["environment"]["vessel_sink_end"] = 0.08 if i == brk else 0.0
        elif i == dil:
            beat["environment"]["vessel_sink_start"] = 0.08
            beat["environment"]["vessel_sink_end"] = 0.82
        else:
            beat["environment"]["vessel_sink_start"] = 0.82
            beat["environment"]["vessel_sink_end"] = 0.96

        # Airliner: climbing -> gliding down onto river -> replaced by ditched hull + life_raft
        if i < trap:
            _block(beat, flying, world, zone="sky_path", motion="fly_hover", trigger_p=0.0)
        elif i == trap:
            _block(beat, flying, world, zone="water_surface", from_zone="sky_path", motion="roll_in", trigger_p=0.08,
                   sfx_cue="water_surge")
        else:
            _block(beat, flying, world, visible=False)
        if i <= trap:
            _block(beat, ditched, world, visible=False)
            _block(beat, raft, world, visible=False)
        else:
            _block(beat, ditched, world, zone="water_surface", motion="idle_breathe")
            _block(beat, raft, world, zone="water_surface", motion="idle_breathe")
        if birds:
            if i == 0:
                _block(beat, birds, world, zone="sky_path", motion="fly_hover", trigger_p=0.04, sfx_cue="impact_boom")
            else:
                _block(beat, birds, world, visible=False)
        # Survivors: emerge on wing + raft once ditched, then sequential transfer_stream onto ferry lower_boarding_deck
        if i <= trap:
            _block(beat, pax, world, visible=False)
        elif i == last:
            _block(beat, pax, world, zone="water_left", from_zone="water_surface", motion="transfer_stream", trigger_p=0.06)
        else:
            motion = "wave_help" if i <= brk else "huddle_shake"
            _block(beat, pax, world, zone="water_surface", motion=motion, trigger_p=0.22 if i == trap + 1 else 0.0)
        if i < mob:
            _block(beat, ferry, world, visible=False)
        elif i == mob:
            _block(beat, ferry, world, zone="water_left", motion="roll_in", trigger_p=0.05, sfx_cue="siren_pass")
        else:
            _block(beat, ferry, world, zone="water_left", motion="idle_breathe")
        # Everything else stays physically grounded: helicopters fly, boats float, road vehicles strictly on shore_left pier
        for st in beat["entity_states"]:
            ent = ent_by_id.get(st["entity_id"], {})
            aid = ent.get("asset_id", "")
            if not st.get("visible"):
                continue
            if aid in _ROTOR_ASSETS:
                if st.get("zone") != "sky_path":
                    st["zone"], st["from_zone"] = "sky_path", ""
                if st.get("motion") not in ("fly_hover", "idle_breathe"):
                    st["motion"] = "fly_hover"
                if i < mob:
                    st["visible"] = False
            elif ent is keep_extra_boat:
                st["zone"] = "water_right"
                st["from_zone"] = ""
                if i < mob:
                    st["visible"] = False
            elif aid in LAND_VEHICLES or aid in ("command_tent", "floodlight_tower"):
                st["zone"], st["from_zone"] = "shore_left", ""
                if i < mob:
                    st["visible"] = False
        shot, focus, zoom = cams.get(i, ("MEDIUM_ACTION", ["water_surface"], 1.75))
        beat["camera"] = {"shot": shot, "focus": focus, "zoom": zoom}
    print(f"[script_director] Water-landing choreography applied (trap={trap}, mobilization={mob}, "
          f"birds={'yes' if birds else 'no'}, raft=yes, survivors={pax['count']})")


def _sync_narration_to_props(data: dict[str, Any], world: str, ent_by_id: dict[str, dict[str, Any]]) -> None:
    """Guarantee narration-to-prop fidelity: life rafts mentioned -> life_raft visible; sinking -> vessel_sink ramps."""
    beats = data.get("beats") or []
    for beat in beats:
        narr = str(beat.get("narration") or "").lower()
        if re.search(r"\blife\s*rafts?\b", narr):
            raft = _ensure_entity(data, ent_by_id, ("life_raft",), "life_raft", "vehicle", 1.0)
            if not any(s["entity_id"] == raft["id"] and s.get("visible", True) for s in beat["entity_states"]):
                zone = nearest_valid_zone(world, "life_raft", "vehicle", default_zone_for(world, "life_raft", "vehicle"))
                _block(beat, raft, world, zone=zone, motion="idle_breathe")
        if world == "water_aviation" and re.search(r"\b(sank|sinking|sink|filling with water|taking on water|going under)\b", narr):
            env = beat["environment"]
            if env.get("vessel_sink_end", 0.0) <= env.get("vessel_sink_start", 0.0) + 0.05:
                env["vessel_sink_end"] = round(min(1.0, max(0.75, float(env.get("vessel_sink_start", 0.0)) + 0.45)), 2)


_HULL_LOSS_RE = re.compile(
    r"\b(hull loss|written off|sank|submerged|ditched|ditching|crash|crashed|collapsed|damaged beyond|destroyed|wrecked|severely damaged)\b",
    re.I,
)
_NO_DAMAGE_CLAIM_RE = re.compile(
    r"\b(without significant (?:aircraft|structural) damage|without significant damage to the aircraft|without (?:any )?(?:aircraft|structural )?damage|no (?:aircraft )?damage|undamaged)\b",
    re.I,
)


def _sanitize_outro_contradictions(am: dict[str, Any], extract: str) -> None:
    """Prevent hallucinated 'without significant aircraft damage' claims when the Wikipedia source confirms hull loss."""
    if not _HULL_LOSS_RE.search(extract or ""):
        return
    for key in ("aftermath_summary", "narration"):
        txt = str(am.get(key) or "")
        if _NO_DAMAGE_CLAIM_RE.search(txt):
            cleaned = _NO_DAMAGE_CLAIM_RE.sub("with zero fatalities", txt)
            cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
            am[key] = cleaned
            print(f"[script_director] Sanitized contradicted no-damage claim in aftermath.{key}")


def _normalize_payload(raw: dict[str, Any], story: RescueStory) -> dict[str, Any]:
    """Normalize LLM output into a strict, physically-grounded, persistent-world script."""
    data = dict(raw)
    data["story_id"] = story.story_id
    data["wikipedia_url"] = story.wikipedia_url
    data["source_label"] = "Source: Wikipedia Archive"

    theme = str(data.get("crisis_theme") or "underground_shaft")
    if theme not in CRISIS_THEMES:
        theme = "underground_shaft"
    data["crisis_theme"] = theme
    accent = str(data.get("accent_color") or "").upper()
    data["accent_color"] = accent if accent in ALLOWED_ACCENTS else ACCENT_COLORS[theme]

    world = normalize_world_type(
        data.get("world_arena") or data.get("world_type"), getattr(story, "world_hint", ""), theme
    )
    data["world_type"] = world
    data["world_arena"] = world
    data["headline_title"] = word_safe_truncate(str(data.get("headline_title") or story.title), HEADLINE_MAX_CHARS)
    data["location"] = word_safe_truncate(str(data.get("location") or story.title), 48)
    year = str(data.get("year") or "").strip()
    data["year"] = year
    sub = str(data.get("hud_subtitle") or "").strip()
    if len(sub) < 4:
        sub = f"{_short_place(data['location'], story.title)} • {year}"
    data["hud_subtitle"] = word_safe_upper(sub, HUD_SUBTITLE_MAX_CHARS) or word_safe_upper(year, 8)

    entities = _normalize_entities(data.get("entities"))
    data["entities"] = entities
    ent_by_id = {e["id"]: e for e in entities}

    raw_beats = [b for b in (data.get("beats") or []) if isinstance(b, dict)][:MAX_VISUAL_BEATS]
    roles = beat_roles_for(len(raw_beats))
    narr_corpus = " ".join(str(b.get("narration") or "") for b in raw_beats)
    fact_corpus = f"{story.extract} {narr_corpus}"
    data["hook_overlay"] = _normalize_hook_overlay(data.get("hook_overlay"), data["headline_title"], fact_corpus)

    for idx, beat in enumerate(raw_beats):
        # ONE arena per episode: per-beat backdrop/arena overrides are discarded
        for legacy_key in ("stage_backdrop", "world_arena", "world_type", "hud_overlay", "status_label", "cutouts"):
            beat.pop(legacy_key, None)
        beat["beat_index"] = idx
        beat["role"] = roles[idx]
        beat["narration"] = re.sub(r"\s+", " ", str(beat.get("narration") or "")).strip()

        ms = word_safe_upper(beat.get("milestone") or "", MILESTONE_MAX_CHARS)
        if ms and not numbers_grounded(ms, fact_corpus):
            print(f"[script_director] Dropping ungrounded milestone chip '{ms}' on beat {idx}")
            ms = ""
        beat["milestone"] = ms

        # Clean viewport: disable floating orphan micro-labels (HUD uses only brand bug + top-right milestone chip)
        beat["map_labels"] = []

        env = beat.get("environment") if isinstance(beat.get("environment"), dict) else {}
        vis = str(env.get("visibility") or env.get("visibility_mode") or "normal")
        vis = _LEGACY_VISIBILITY.get(vis, vis)
        w_start = _to_float(env.get("water_level_start"), 0.0)
        s_start = _to_float(env.get("vessel_sink_start"), 0.0)
        beat["environment"] = {
            "water_level_start": round(max(0.0, min(1.0, w_start)), 2),
            "water_level_end": round(max(0.0, min(1.0, _to_float(env.get("water_level_end"), w_start))), 2),
            "vessel_sink_start": round(max(0.0, min(1.0, s_start)), 2),
            "vessel_sink_end": round(max(0.0, min(1.0, _to_float(env.get("vessel_sink_end"), s_start))), 2),
            "rain": bool(env.get("rain", False)),
            "rubble_collapsed": bool(env.get("rubble_collapsed", env.get("blocked_exit", False))),
            "breach_open": bool(env.get("breach_open", False)),
            "visibility": vis if vis in VISIBILITY_MODES else "normal",
        }

        states: list[dict[str, Any]] = []
        for st in beat.get("entity_states") or []:
            if isinstance(st, dict) and str(st.get("entity_id")) in ent_by_id:
                if any(s["entity_id"] == st["entity_id"] for s in states):
                    continue
                states.append(_normalize_state(st, ent_by_id[str(st["entity_id"])], world))
        beat["entity_states"] = states

    data["beats"] = raw_beats
    _inject_surface_kit(data, world, ent_by_id)
    _enforce_seal_profile(data, world, ent_by_id)
    if world == "water_aviation":
        _choreograph_water_aviation(data, ent_by_id)
    _sync_narration_to_props(data, world, ent_by_id)
    resolve_story_continuity(data)
    if _enforce_extraction_direction(data, world, ent_by_id):
        resolve_story_continuity(data)

    prev_cam: dict[str, Any] | None = None
    for beat in data["beats"]:
        for st in beat["entity_states"]:
            st.pop("persisted", None)
        beat["camera"] = _resolve_camera(world, beat, ent_by_id)
        # Safety net: never ship a beat whose camera frames zero actors / vehicles / props
        cam = beat["camera"]
        pts = [zone_point(world, z) for s in beat["entity_states"] if s.get("visible")
               for z in (s.get("zone"), s.get("from_zone")) if z and zone_spec(world, z)]
        if pts and not any(camera_contains(cam, p, margin=-120.0) for p in pts):
            zones = active_zones_for_beat(world, beat, ent_by_id) or [s["zone"] for s in beat["entity_states"] if s.get("visible")]
            framed = auto_frame(world, zones[:2])
            beat["camera"] = {"shot": "WIDE_ESTABLISHING", "focus": zones[:2], "x": framed["x"], "y": framed["y"], "zoom": framed["zoom"], "track": ""}
        # Cut variety: a beat may never repeat the previous framing (tighten in on the same subject instead)
        if prev_cam and not beat["camera"].get("track") and abs(beat["camera"]["x"] - prev_cam["x"]) < 40 \
                and abs(beat["camera"]["y"] - prev_cam["y"]) < 40 and abs(beat["camera"]["zoom"] - prev_cam["zoom"]) < 0.05:
            vz = [zone_point(world, s["zone"]) for s in beat["entity_states"]
                  if s.get("visible") and ent_by_id.get(s["entity_id"], {}).get("role") == "victim" and zone_spec(world, s["zone"])]
            tx, ty = vz[0] if vz else (beat["camera"]["x"], beat["camera"]["y"])
            cx, cy, cz = clamp_camera((beat["camera"]["x"] + tx) / 2, (beat["camera"]["y"] + ty) / 2 - 40,
                                      min(2.35, prev_cam["zoom"] * 1.18))
            beat["camera"].update({"x": cx, "y": cy, "zoom": cz})
        prev_cam = beat["camera"]

    am = data.get("aftermath_beat")
    if isinstance(am, dict):
        _sanitize_outro_contradictions(am, story.extract)
        am["hero_or_event_name"] = word_safe_truncate(str(am.get("hero_or_event_name") or story.title), 36)
        am["aftermath_summary"] = word_safe_truncate(
            str(am.get("aftermath_summary") or ""), AFTERMATH_SUMMARY_MAX_CHARS
        )
        am["stat_badge"] = word_safe_upper(am.get("stat_badge") or "RESCUE CONFIRMED", 32)
        am["date_location"] = word_safe_upper(am.get("date_location") or f"{year} • {data['location']}", 46)

    pm = data.get("publish_meta")
    if isinstance(pm, dict):
        yt_title = str(pm.get("yt_title") or f"{data['headline_title']} #Shorts").strip()
        stem = yt_title[: -len("#Shorts")].strip() if yt_title.endswith("#Shorts") else yt_title
        pm["yt_title"] = f"{word_safe_truncate(stem, 74)} #Shorts"
        yt_desc = str(pm.get("yt_description") or "").strip()
        if story.wikipedia_url not in yt_desc:
            yt_desc = f"{yt_desc}\n\nSource: {story.wikipedia_url}".strip()
        if story.photo_credit and story.photo_credit not in yt_desc:
            yt_desc = f"{yt_desc}\n{story.photo_credit}".strip()
        if "#OutAlive" not in yt_desc:
            yt_desc = f"{yt_desc}\n\n#OutAlive #SurvivalStories #RealRescue #Shorts".strip()
        pm["yt_description"] = yt_desc
        ig_cap = str(pm.get("ig_caption") or "").strip()
        if "#OutAlive" not in ig_cap:
            ig_cap = f"{ig_cap}\n#OutAlive #SurvivalStories #RealRescue".strip()
        pm["ig_caption"] = ig_cap

    data.pop("status_label", None)
    return data


def normalize_and_validate(raw: dict[str, Any], story: RescueStory) -> dict[str, Any]:
    """Normalize + strictly validate a raw script dict (used by the pipeline and the GitHub preview job)."""
    normalized = _normalize_payload(raw, story)
    return RescueScript.model_validate(normalized).model_dump()


def generate_rescue_script(
    story: RescueStory,
    work_dir: Path,
    *,
    qa_feedback: str = "",
) -> dict[str, Any]:
    """Generate and validate work/script.json (retries the LLM once on schema/JSON validation failure)."""
    last_err = ""
    feedback = qa_feedback
    for attempt in range(2):
        prompt = _build_prompt(story, feedback=feedback)
        raw = _call_gemini_raw(prompt)
        try:
            script_dict = normalize_and_validate(raw, story)
            work_dir.mkdir(parents=True, exist_ok=True)
            out_path = work_dir / "script.json"
            out_path.write_text(json.dumps(script_dict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(
                f"[script_director] Saved validated {BRAND_NAME} persistent-world script -> {out_path} "
                f"(world={script_dict['world_type']}, entities={len(script_dict['entities'])}, beats={len(script_dict['beats'])})"
            )
            return script_dict
        except Exception as exc:
            last_err = str(exc)
            print(f"[script_director] Schema validation failed (attempt {attempt + 1}/2): {last_err[:320]}")
            feedback = f"Previous JSON failed strict schema validation: {last_err[:420]}. Fix every field."

    raise RuntimeError(f"Script failed strict schema validation after 2 attempts: {last_err}")
