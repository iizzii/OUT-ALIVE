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
    ALLOWED_ACCENTS,
    BACKDROP_CUTOUT_IDS,
    BEAT_ROLES,
    BRAND_NAME,
    CRISIS_THEMES,
    ENTITY_ROLES,
    ENTITY_STYLES,
    FACINGS,
    FORMATIONS,
    GEMINI_MODELS,
    HEADLINE_MAX_CHARS,
    HUD_SUBTITLE_MAX_CHARS,
    HUMAN_ACTOR_ASSETS,
    MAP_LABEL_MAX_CHARS,
    MAX_ENTITY_COUNT,
    MAX_MAP_LABELS_PER_BEAT,
    MILESTONE_MAX_CHARS,
    MOTION_VERBS,
    SFX_CUES,
    TARGET_MAX_WORDS,
    TARGET_MIN_WORDS,
    VESSEL_ASSETS,
    VISIBILITY_MODES,
    WORLD_TYPES,
    get_gemini_keys,
    word_safe_truncate,
)
from src.rescue.cutout_factory import format_catalog_for_prompt
from src.rescue.story_fetcher import RescueStory
from src.rescue.text_utils import numbers_grounded, word_safe_upper
from src.rescue.world_layout import (
    WORLD_LAYOUTS,
    active_zones_for_beat,
    auto_frame,
    clamp_camera,
    default_zone_for,
    nearest_valid_zone,
    normalize_world_type,
    resolve_story_continuity,
    zone_point,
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
    scale: float = Field(default=1.0, ge=0.45, le=2.0)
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
    focus: list[str] = Field(default_factory=list)
    x: float
    y: float
    zoom: float = Field(ge=0.6, le=1.4)
    track: str = ""


class BeatEnvironment(BaseModel):
    water_level_start: float = Field(default=0.0, ge=0.0, le=1.0)
    water_level_end: float = Field(default=0.0, ge=0.0, le=1.0)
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
        if v not in BEAT_ROLES:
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
    source_label: str = Field(default="Source: Wikipedia Archive", max_length=40)
    entities: list[StoryEntity] = Field(min_length=2, max_length=10)
    beats: list[StoryBeat] = Field(min_length=5, max_length=5)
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
            if abs(env.water_level_end - env.water_level_start) > 0.04:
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
    return f"""You are the showrunner of {BRAND_NAME}, a clean Vox/Lemmino-style animated mini-documentary channel.
Write a gripping 40-50 second vertical 9:16 rescue Short as ONE continuous animated world.
Return ONLY valid JSON matching the schema below. No markdown fences, no commentary.

SOURCE FACTS (ground EVERY fact, number, name, date and place strictly in this Wikipedia text):
Title: {story.title}
URL: {story.wikipedia_url}
story_id: {story.story_id}
{photo_note}

WIKIPEDIA EXTRACT:
{story.extract}
{fb_block}
NARRATIVE RULES:
1. Total spoken words across the 5 beats + aftermath_beat MUST be {TARGET_MIN_WORDS}-{TARGET_MAX_WORDS} (~115 words).
2. EXACTLY 5 visual beats (roles in order) + a short aftermath_beat:
   - Beat 0 "hook": immediate human stakes + scale IN MOTION. NEVER open with a date/year/time ("On June 23", "In 2018", "At 5:30").
   - Beat 1 "crisis": the physical hazard happens ON SCREEN (water floods the passage / rock collapses the tunnel / birds strike engines).
   - Beat 2 "obstacle": why rescue seems impossible (pumps + divers fighting dark current, auger drill jamming...).
   - Beat 3 "breakthrough": rescuers physically reach the survivors.
   - Beat 4 "extraction": ACT OUT the rescue on screen (divers guide survivors out, capsule hoists up the shaft, boats pull passengers from the river).
   - aftermath_beat: 12-18 word factual outcome (shown on a clean documentary card). No cliches ("never give up", "against all odds", "human spirit").
   Each beat narration: 15-22 words.

PERSISTENT WORLD RULES (CRITICAL):
3. Pick ONE `world_arena` for the WHOLE episode (suggested for this story: "{hint}"). Every beat renders inside this same
   single continuous world — never switch arenas between beats:
{_world_catalog_for_prompt()}
4. Declare every character/vehicle/tool ONCE in top-level `entities[]` with a unique snake_case `id`.
   - Group fidelity: "12 boys" -> ONE entity {{asset_id:"child_trapped", count:12, formation:"huddle_cluster", color_variety:true}}
     plus a separate count:1 adult coach (asset "person_running" or "rescuer_standing" with style:"civilian").
     "2 divers" -> count:2, formation:"pair_tandem". 33-41 miners/workers -> count:14 (max {MAX_ENTITY_COUNT}), huddle_cluster.
   - roles: victim | rescuer | vehicle | equipment | hazard | backdrop.
5. Each beat lists `entity_states[]` = where each entity IS in that beat (zones of the chosen world only).
   - Survivors STAY VISIBLE in their zone across beats (they persist automatically if omitted; never hide them mid-story).
   - To move an entity, give it a new `zone` + a travel motion (walk_in / run_escape / swim_approach / swim_guide_out /
     crawl_forward / descend_vertical / ascend_vertical / roll_in / evacuate_out / fly_hover). The engine animates a collision-free route.
   - Stationary people use wave_help / huddle_shake / work_dig / idle_breathe (never a walking verb once they stop).
   - Beat 4 extraction travels BACK toward the exit (e.g. survivors who walked left->right into a cave are guided right->left out).
   - Prefer action-matched sprites: child_walking + adult_civilian_walking (walk-ins), diver_guiding_survivor + child_swimming_guided
     (dive extraction), worker_walking / worker_sitting_waiting / rathole_miner_digging (tunnels), passenger_on_wing / life_raft_orange /
     coast_guard_boat (water landings), capsule_with_miner (shafts), survivor_foil_blanket (after extraction).
   - ZONE PHYSICS: ambulance, helicopter, water_pump_hose, fire_truck, suburban_houses, mountain_ridge, drill_rig_vertical,
     rescue_tripod, basecamp_tent ONLY in surface/sky zones. diver_swimming NEVER in surface zones. Boats/ferries only on water_surface zones.
   - Set headlamp:true for divers/miners/rescuers in dark underground zones (bright beams light up the survivors).
6. Per beat `environment`: water_level_end (0.0 dry -> 1.0 fully flooded; it continues from the previous beat),
   rain (surface only), rubble_collapsed (collapse happens on screen), breach_open (rescue pipe/bore completed),
   visibility (normal | dark | storm | smoke).
7. Per beat `camera.focus`: 1-2 zone names to frame (optional `camera.zoom` 0.7-1.25). The camera glides across the SAME world.
8. Minimal HUD only:
   - `hud_subtitle`: e.g. "THAM LUANG • 2018" (max {HUD_SUBTITLE_MAX_CHARS} chars).
   - Per beat `milestone`: ONE short verified factual anchor from the extract, e.g. "DAY 1", "4 KM DEEP", "DAY 9", "DAY 17 — RESCUED"
     (max {MILESTONE_MAX_CHARS} chars, complete words). Use "" if no verified anchor. Never invent numbers.
   - Per beat `map_labels`: 0-2 tiny architectural labels [{{"anchor": "<world anchor>", "text": "FLOODED PASSAGE"}}] (max {MAP_LABEL_MAX_CHARS} chars).
9. COMPLETE WORDS ONLY everywhere: headline_title <= {HEADLINE_MAX_CHARS} chars, aftermath_summary <= 92 chars.
10. 92-SPRITE LIBRARY (directional sprites face RIGHT; people are animated as jointed puppets; the engine flips by travel direction):
{format_catalog_for_prompt()}
{rec_block}
11. BRANDING: yt_title max 82 chars ending with "#Shorts"; include "#OutAlive #SurvivalStories #RealRescue #Shorts".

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
  "entities": [
    {{"id": "boys", "asset_id": "child_trapped", "role": "victim", "count": 12, "formation": "huddle_cluster",
      "color_variety": true, "scale": 1.0, "style": "default"}},
    {{"id": "coach", "asset_id": "person_running", "role": "victim", "count": 1, "formation": "single",
      "color_variety": false, "scale": 1.0, "style": "civilian"}},
    {{"id": "divers", "asset_id": "diver_swimming", "role": "rescuer", "count": 2, "formation": "pair_tandem",
      "color_variety": false, "scale": 1.0, "style": "default"}}
  ],
  "beats": [
    {{
      "beat_index": 0,
      "role": "hook",
      "narration": "15-22 words, no date opener",
      "milestone": "DAY 1",
      "map_labels": [{{"anchor": "dry_ledge", "text": "DRY LEDGE"}}],
      "camera": {{"focus": ["cave_entrance"], "zoom": 1.0}},
      "environment": {{"water_level_end": 0.0, "rain": true, "rubble_collapsed": false, "breach_open": false, "visibility": "storm"}},
      "entity_states": [
        {{"entity_id": "boys", "visible": true, "zone": "dry_ledge", "from_zone": "cave_entrance", "motion": "walk_in",
          "headlamp": false, "facing": "auto", "trigger_p": 0.1, "sfx_cue": "none"}}
      ]
    }}
  ],
  "aftermath_beat": {{
    "narration": "12-18 words factual outcome",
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
        aid = re.sub(r"[^a-z0-9_]+", "_", str(ent.get("asset_id") or "").lower()).strip("_")[:48]
        if len(aid) < 2:
            continue
        eid = _slug_id(ent.get("id") or aid, f"entity_{idx}")
        while eid in seen:
            eid = f"{eid[:28]}_{idx}"
        seen.add(eid)
        role = str(ent.get("role") or "")
        if role not in ENTITY_ROLES:
            role = _default_role_for_asset(aid)
        cnt = int(max(1, min(MAX_ENTITY_COUNT, round(_to_float(ent.get("count"), 1.0)))))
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
            "scale": round(max(0.45, min(2.0, _to_float(ent.get("scale"), 1.0))), 2),
            "style": style if style in ENTITY_STYLES else "default",
        })
    return out[:10]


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
    focus_raw = raw.get("focus")
    focus_list = [focus_raw] if isinstance(focus_raw, str) else (focus_raw if isinstance(focus_raw, list) else [])
    focus = [str(z) for z in focus_list if zone_spec(world, str(z))][:3]
    zoom_hint = _to_float(raw.get("zoom"), 0.0) if raw.get("zoom") is not None else 0.0

    # Zones that receive arriving entities this beat (rescuers reaching survivors, etc.)
    visible = [s for s in beat.get("entity_states") or [] if s.get("visible")]
    victim_zones = {s["zone"] for s in visible if entities.get(s["entity_id"], {}).get("role") == "victim"}
    arrival_zones = [s["zone"] for s in visible if s.get("from_zone")]

    # Auto-track the most important long-distance traveller (survivors first, then rescuers). A rescuer
    # arriving INTO the survivors' zone is not tracked: the camera frames the meeting point instead.
    track = ""
    best_rank = 99
    for st in visible:
        if not st.get("from_zone"):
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
        zoom = max(0.9, min(1.2, zoom_hint or 1.05))
        cx, cy, cz = clamp_camera(sx, sy - 90, zoom)
        return {"focus": focus, "x": cx, "y": cy, "zoom": cz, "track": track}

    if focus:
        zones = focus
    else:
        zones = [z for z in arrival_zones if zone_spec(world, z)]
        zones += [z for z in active_zones_for_beat(world, beat, entities) if z not in zones]
    framed = auto_frame(world, zones, zoom_hint=zoom_hint or None, extend_approach=arrival_zones)
    return {"focus": zones[:3], "x": framed["x"], "y": framed["y"], "zoom": framed["zoom"], "track": ""}


def _enforce_extraction_direction(data: dict[str, Any], world: str, ents: dict[str, dict[str, Any]]) -> bool:
    """Beat 4 must ACT OUT the rescue back toward the exit (e.g. right -> left out of a deep cave).

    Survivors that stay put (or move deeper) in the extraction beat are routed to the world's exit
    zone, and rescuers sharing their zone travel with them as a convoy. Returns True if anything changed.
    """
    beats = data.get("beats") or []
    if len(beats) < 5:
        return False
    exit_zone = WORLD_LAYOUTS[world]["roles"].get("exit")
    if not exit_zone:
        return False
    ex = zone_point(world, exit_zone)

    def dist(z: str) -> float:
        px, py = zone_point(world, z)
        return ((px - ex[0]) ** 2 + (py - ex[1]) ** 2) ** 0.5

    prev = {s["entity_id"]: s for s in beats[3]["entity_states"]}
    cur = {s["entity_id"]: s for s in beats[4]["entity_states"]}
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

    raw_beats = [b for b in (data.get("beats") or []) if isinstance(b, dict)][:5]
    narr_corpus = " ".join(str(b.get("narration") or "") for b in raw_beats)
    fact_corpus = f"{story.extract} {narr_corpus}"
    anchors = WORLD_LAYOUTS[world]["anchors"]

    for idx, beat in enumerate(raw_beats):
        # ONE arena per episode: per-beat backdrop/arena overrides are discarded
        for legacy_key in ("stage_backdrop", "world_arena", "world_type", "hud_overlay", "status_label", "cutouts"):
            beat.pop(legacy_key, None)
        beat["beat_index"] = idx
        beat["role"] = BEAT_ROLES[idx]
        beat["narration"] = re.sub(r"\s+", " ", str(beat.get("narration") or "")).strip()

        ms = word_safe_upper(beat.get("milestone") or "", MILESTONE_MAX_CHARS)
        if ms and not numbers_grounded(ms, fact_corpus):
            print(f"[script_director] Dropping ungrounded milestone chip '{ms}' on beat {idx}")
            ms = ""
        beat["milestone"] = ms

        labels: list[dict[str, str]] = []
        for lab in beat.get("map_labels") or []:
            if not isinstance(lab, dict):
                continue
            anc = str(lab.get("anchor") or "")
            if anc not in anchors or any(lb["anchor"] == anc for lb in labels):
                continue
            text = word_safe_upper(lab.get("text") or anchors[anc]["text"], MAP_LABEL_MAX_CHARS)
            if len(text) >= 2:
                labels.append({"anchor": anc, "text": text})
        beat["map_labels"] = labels[:MAX_MAP_LABELS_PER_BEAT]

        env = beat.get("environment") if isinstance(beat.get("environment"), dict) else {}
        vis = str(env.get("visibility") or env.get("visibility_mode") or "normal")
        vis = _LEGACY_VISIBILITY.get(vis, vis)
        w_start = _to_float(env.get("water_level_start"), 0.0)
        beat["environment"] = {
            "water_level_start": round(max(0.0, min(1.0, w_start)), 2),
            "water_level_end": round(max(0.0, min(1.0, _to_float(env.get("water_level_end"), w_start))), 2),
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
    resolve_story_continuity(data)
    if _enforce_extraction_direction(data, world, ent_by_id):
        resolve_story_continuity(data)

    for beat in data["beats"]:
        for st in beat["entity_states"]:
            st.pop("persisted", None)
        beat["camera"] = _resolve_camera(world, beat, ent_by_id)

    am = data.get("aftermath_beat")
    if isinstance(am, dict):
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
                f"(world={script_dict['world_type']}, entities={len(script_dict['entities'])}, beats=5)"
            )
            return script_dict
        except Exception as exc:
            last_err = str(exc)
            print(f"[script_director] Schema validation failed (attempt {attempt + 1}/2): {last_err[:320]}")
            feedback = f"Previous JSON failed strict schema validation: {last_err[:420]}. Fix every field."

    raise RuntimeError(f"Script failed strict schema validation after 2 attempts: {last_err}")
