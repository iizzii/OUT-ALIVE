"""OUT ALIVE 5-Beat Semantic Staging, Crowd Spawning & Visual Continuity Script Director."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.rescue.config import (
    ACCENT_COLORS,
    ALLOWED_ACCENTS,
    ALLOWED_RULER_UNITS,
    BRAND_NAME,
    CRISIS_THEMES,
    CUTOUT_ROLES,
    FORMATIONS,
    GEMINI_MODELS,
    HORIZONTAL_SLOTS,
    MOTION_VERBS,
    RULER_MODES,
    SEMANTIC_ZONES,
    SFX_CUES,
    STAGE_BACKDROPS,
    SURFACE_ONLY_ASSETS,
    TARGET_MAX_WORDS,
    TARGET_MIN_WORDS,
    UNDERGROUND_ONLY_ZONES,
    VISIBILITY_MODES,
    WEATHER_FX_MODES,
    get_gemini_keys,
    word_safe_truncate,
)
from src.rescue.cutout_factory import format_catalog_for_prompt
from src.rescue.story_fetcher import RescueStory


class BeatEnvironment(BaseModel):
    water_level_start: float = Field(default=0.0, ge=0.0, le=1.0)
    water_level_end: float = Field(default=0.0, ge=0.0, le=1.0)
    visibility_mode: Literal["normal", "dark_headlamp", "smoke_haze", "storm_heavy"] = "normal"
    blocked_exit: bool = False


class HudOverlay(BaseModel):
    enabled: bool = True
    ruler_mode: Literal["none", "depth_vertical", "weight_gauge", "time_elapsed", "count_gauge"] = "none"
    ruler_max_value: float = Field(default=100, gt=0)
    ruler_unit: str = Field(default="FT", max_length=12)
    callout_label: str = Field(default="", max_length=26)
    callout_subtext: str = Field(default="", max_length=28)
    target_ring_xy: list[float] = Field(default_factory=lambda: [0.55, 0.50], min_length=2, max_length=2)

    @field_validator("target_ring_xy")
    @classmethod
    def _clamp_xy(cls, v: list[float]) -> list[float]:
        x = max(0.18, min(0.84, float(v[0])))
        y = max(0.28, min(0.68, float(v[1])))
        return [round(x, 3), round(y, 3)]


class CutoutItem(BaseModel):
    asset_id: str = Field(min_length=2, max_length=48)
    custom_prompt: str = Field(default="", max_length=90)
    role: Literal["victim", "rescuer", "hero_prop", "hazard", "surface_prop", "background_prop"] = "hero_prop"
    zone: Literal[
        "surface_ground",
        "elevated_ledge",
        "cave_floor",
        "submerged_passage",
        "water_surface",
        "tunnel_interior",
        "shaft_bottom",
        "sky_air",
    ] = "tunnel_interior"
    horizontal_slot: Literal["left", "center_left", "center", "center_right", "right"] = "center"
    target_slot: Literal["left", "center_left", "center", "center_right", "right"] = "center"
    count: int = Field(default=1, ge=1, le=200)
    formation: Literal[
        "single",
        "huddle_cluster",
        "walk_line",
        "pair_tandem",
        "spread_row",
        "stacked_rubble",
    ] = "single"
    color_variety: bool = False
    scale: float = Field(default=1.0, ge=0.45, le=2.2)
    flip_x: bool = False
    motion_verb: Literal[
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
    ] = "static_anchor"
    trigger_p: float = Field(default=0.20, ge=0.0, le=0.9)
    sfx_cue: Literal["none", "impact_boom", "metal_jam", "drill_rumble", "water_surge", "siren_pass"] = "none"


class StoryBeat(BaseModel):
    beat_index: int = Field(ge=0)
    role: Literal["hook", "escalation", "obstacle", "breakthrough", "extraction", "climax"]
    narration: str = Field(min_length=18)
    status_label: str = Field(min_length=3, max_length=26)
    stage_backdrop: Literal[
        "tunnel_cross_section",
        "shaft_vertical",
        "flood_street",
        "road_impact",
        "fire_building",
        "cave_underwater",
        "mountain_ridge",
    ] = "tunnel_cross_section"
    environment: BeatEnvironment = Field(default_factory=BeatEnvironment)
    weather_fx: Literal["rain", "embers", "dust", "debris", "sonar_only"] = "dust"
    siren_glow: bool = False
    hud_overlay: HudOverlay
    cutouts: list[CutoutItem] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def _require_motion(self) -> StoryBeat:
        if all(c.motion_verb == "static_anchor" for c in self.cutouts):
            raise ValueError("Every beat must contain at least 1 non-static moving cutout.")
        return self


class AftermathBeat(BaseModel):
    narration: str = Field(min_length=16)
    hero_or_event_name: str = Field(min_length=3, max_length=40)
    date_location: str = Field(min_length=4, max_length=48)
    stat_badge: str = Field(min_length=3, max_length=32)
    aftermath_summary: str = Field(min_length=12, max_length=105)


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
    crisis_theme: Literal["underground_shaft", "storm_water", "fire_smoke", "vehicle_collapse"]
    accent_color: Literal["#00D4FF", "#FF5A1F", "#F5A623", "#E63946"]
    status_label: str = Field(default="ACTIVE EXTRACTION", min_length=3, max_length=26)
    source_label: str = Field(default="Source: Wikipedia Archive", max_length=40)
    beats: list[StoryBeat] = Field(min_length=5, max_length=6)
    aftermath_beat: AftermathBeat
    publish_meta: PublishMeta


def _redact(text: str, keys: list[tuple[str, str]]) -> str:
    out = str(text)
    for _name, key in keys:
        out = out.replace(key, "[REDACTED]")
    return out


def _default_backdrop_for_theme(theme: str) -> str:
    return {
        "underground_shaft": "tunnel_cross_section",
        "storm_water": "flood_street",
        "fire_smoke": "fire_building",
        "vehicle_collapse": "road_impact",
    }.get(theme, "tunnel_cross_section")


def _default_zone_for_asset(asset_id: str, role: str, backdrop: str) -> str:
    if asset_id in ("helicopter", "helicopter_hoist_litter", "airliner_plane", "bird_flock"):
        return "sky_air"
    if asset_id in ("airliner_ditched_floating", "life_raft_orange", "coast_guard_boat", "swimmer_life_vest"):
        return "water_surface"
    if asset_id in SURFACE_ONLY_ASSETS or role == "surface_prop":
        return "surface_ground"
    if backdrop == "cave_underwater":
        if asset_id in ("diver_swimming", "diver_guiding_survivor", "child_swimming_guided"):
            return "submerged_passage"
        if role == "victim":
            return "elevated_ledge"
        return "cave_floor"
    if backdrop == "shaft_vertical":
        return "shaft_bottom" if role == "victim" else "surface_ground"
    if backdrop == "flood_street":
        return "water_surface" if asset_id in ("rescue_boat", "wooden_canoe", "commuter_ferry") else "surface_ground"
    if backdrop == "mountain_ridge":
        return "elevated_ledge" if role in ("victim", "rescuer") else "surface_ground"
    return "tunnel_interior"


def _build_prompt(story: RescueStory, feedback: str = "") -> str:
    photo_note = (
        f"Wikimedia Commons photo credit to include in yt_description: {story.photo_credit}"
        if story.photo_credit
        else "No external photo credit required (dossier card will be used)."
    )
    fb_block = f"\nCRITICAL CORRECTION FROM PREVIOUS ATTEMPT:\n{feedback}\n" if feedback else ""
    units_list = ", ".join(sorted(ALLOWED_RULER_UNITS))
    catalog_block = format_catalog_for_prompt()
    rec_block = (
        f"\nPRIORITIZE THESE RECOMMENDED ASSETS FOR THIS STORY: {', '.join(story.recommended_assets)}\n"
        if story.recommended_assets
        else ""
    )
    return f"""You are the documentary showrunner and 2D motion choreographer for {BRAND_NAME}, writing a gripping 42-50 second vertical 9:16 Crisis Rescue Short.
Return ONLY valid JSON matching the exact schema below. No markdown fences, no commentary.

SOURCE FACTS (Wikipedia — ground EVERY fact, year, name, location, and number strictly in this text):
Title: {story.title}
URL: {story.wikipedia_url}
story_id: {story.story_id}
{photo_note}

WIKIPEDIA EXTRACT:
{story.extract}
{fb_block}
HARD NARRATIVE, CONTINUITY & 5-BEAT ARC RULES:
1. Total spoken words across ALL 5 story beats + aftermath_beat MUST be strictly between {TARGET_MIN_WORDS} and {TARGET_MAX_WORDS} words (~115 words total).
2. Output EXACTLY 5 story beats in `beats[]` telling ONE continuous visual story, followed by a short 5-6s `aftermath_beat`:
   - Beat 0 (role="hook"): NEVER open with a date, year, or clock time (NO "On June 23...", "In 2018...", "At 05:30..."). Open immediately with visceral physical tension and exact numbers (15-22 words).
   - Beat 1 (role="escalation"): How the trap sealed (floodwater rising, oxygen dropping, rock collapse blocking exit) while keeping the victims visible in their zone (15-22 words).
   - Beat 2 (role="obstacle"): Why initial rescue attempts failed (pitch-black currents, jammed drills, zero visibility, cramped shafts) — keep victims visible in their zone! (15-22 words).
   - Beat 3 (role="breakthrough"): The decisive moment rescuers reached or breached the barrier to find the victims (15-22 words).
   - Beat 4 (role="extraction"): DEDICATED VISUAL EXTRACTION BEAT — physically animate HOW the victims were pulled out alive (divers guiding through flooded passage, capsule hoisting up shaft, crawling through steel pipe, ferry rescue on river) (15-22 words).
   - `aftermath_beat`: Crisp 12-18 word factual wrap-up & survival count. Strictly ban clichés ("never give up", "heroes live among us", "anything is possible", "human spirit prevailed").
3. VISUAL CONTINUITY & MULTI-ACTOR CROWD FIDELITY (CRITICAL):
   - NEVER use `count: 1` when the beat's narration mentions a group (e.g., 12 boys -> `asset_id: "child_trapped", count: 12, formation: "huddle_cluster", color_variety: true` + optional separate `count: 1` adult coach/leader beside them; 2 divers -> `count: 2, formation: "pair_tandem"`; 33 miners -> `count: 33, formation: "huddle_cluster", color_variety: true`).
   - Keep the trapped survivors PERSISTENT in their zone across beats 0..3 instead of deleting them mid-story!
   - Ground every cutout to its real physical `zone` (`{' | '.join(SEMANTIC_ZONES)}`) and `horizontal_slot` (`{' | '.join(HORIZONTAL_SLOTS)}`).
   - STRICT ZONE RULE: Surface props (`mountain_ridge`, `ambulance`, `helicopter`, `suburban_houses`, `fire_truck`, `water_pump_hose`) MUST ONLY use `zone: "surface_ground"` or `"sky_air"` (NEVER `"submerged_passage"` or `"cave_floor"`!).
   - Use `environment` per beat (`water_level_start`, `water_level_end` in `0.0..1.0`, `visibility_mode`, `blocked_exit`) to visibly flood, darken, or seal the cutaway stage!
4. PER-BEAT ESCALATING `status_label`: Every beat MUST have its own unique escalating uppercase `status_label` (max 22 chars, complete words only — e.g. `CAVE FLOODING`, `EXIT SEALED`, `OXYGEN DROPPING`, `DIVERS MAKE CONTACT`, `UNDERWATER EXTRACTION`).
5. ACCURATE PHYSICAL HUD RULER UNITS:
   - `hud_overlay.ruler_unit` MUST be from [{units_list}] (or "" if `ruler_mode="none"`).
   - STRICT UNIT MATCH: NEVER use `"MEN"` for children or boys — use `"KIDS"` or `"PEOPLE"`. Use `"MINERS"` for miners, `"PASSENGERS"` for flight passengers, `"O2%"` for oxygen levels.
6. COMPLETE WORDS ONLY: Keep `headline_title` <= 40 chars, `callout_label` <= 22 chars, `callout_subtext` <= 24 chars, `aftermath_summary` <= 92 chars — complete words, never cut off mid-word.
7. 92-SPRITE BESPOKE LIBRARY (all directional actors/vehicles natively face RIGHT; set `flip_x: true` only when moving LEFT):
   - Always pick exact action-matched sprites over generic placeholders (e.g., `child_walking` + `adult_civilian_walking` for cave walk-in; `diver_guiding_survivor` + `child_swimming_guided` for dive extraction; `worker_walking`, `worker_sitting_waiting`, `rathole_miner_digging`, `survivor_on_wheeled_stretcher`, `gurney_rolling` for tunnel/mine rescues; `airliner_ditched_floating`, `passenger_on_wing`, `life_raft_orange`, `coast_guard_boat` for water landings; `capsule_with_miner` for vertical shaft hoists; `survivor_foil_blanket` or `reunion_hug` for post-extraction arrival).
{catalog_block}
{rec_block}
8. BRANDING (`{BRAND_NAME}`): `yt_title` max 82 chars ending with `#Shorts`; include `#OutAlive #SurvivalStories #RealRescue #Shorts` in descriptions/captions.

EXACT JSON SCHEMA:
{{
  "story_id": "{story.story_id}",
  "wikipedia_url": "{story.wikipedia_url}",
  "headline_title": "max 40 chars complete words",
  "location": "City, Country",
  "year": "YYYY",
  "crisis_theme": "{' | '.join(CRISIS_THEMES)}",
  "accent_color": "{' | '.join(ALLOWED_ACCENTS)}",
  "source_label": "Source: Wikipedia Archive",
  "beats": [
    {{
      "beat_index": 0,
      "role": "hook",
      "narration": "15-22 words gripping hook (NO date/year/time opener)",
      "status_label": "CAVE FLOODING",
      "stage_backdrop": "{' | '.join(STAGE_BACKDROPS)}",
      "environment": {{
        "water_level_start": 0.15,
        "water_level_end": 0.65,
        "visibility_mode": "{' | '.join(VISIBILITY_MODES)}",
        "blocked_exit": true
      }},
      "weather_fx": "{' | '.join(WEATHER_FX_MODES)}",
      "siren_glow": false,
      "hud_overlay": {{
        "enabled": true,
        "ruler_mode": "{' | '.join(RULER_MODES)}",
        "ruler_max_value": 12,
        "ruler_unit": "KIDS",
        "callout_label": "max 22 chars",
        "callout_subtext": "max 24 chars",
        "target_ring_xy": [0.72, 0.50]
      }},
      "cutouts": [
        {{
          "asset_id": "child_trapped",
          "custom_prompt": "",
          "role": "{' | '.join(CUTOUT_ROLES)}",
          "zone": "elevated_ledge",
          "horizontal_slot": "right",
          "target_slot": "right",
          "count": 12,
          "formation": "{' | '.join(FORMATIONS)}",
          "color_variety": true,
          "scale": 0.85,
          "flip_x": false,
          "motion_verb": "{' | '.join(MOTION_VERBS)}",
          "trigger_p": 0.15,
          "sfx_cue": "{' | '.join(SFX_CUES)}"
        }}
      ]
    }}
  ],
  "aftermath_beat": {{
    "narration": "12-18 words factual outcome",
    "hero_or_event_name": "max 36 chars",
    "date_location": "MONTH YYYY • LOCATION",
    "stat_badge": "e.g. ALL 13 SAVED • 18 DAYS",
    "aftermath_summary": "max 92 chars complete factual sentence"
  }},
  "publish_meta": {{
    "yt_title": "max 82 chars ending with #Shorts",
    "yt_description": "Concise factual summary + Wikipedia URL + photo credit + #OutAlive #SurvivalStories #RealRescue #Shorts",
    "ig_caption": "Punchy hook + factual caption + 5 hashtags"
  }}
}}"""


def _call_gemini_raw(prompt: str) -> dict[str, Any]:
    keys = get_gemini_keys()
    if not keys:
        raise RuntimeError(
            "No Gemini API key configured. Set GEMINI_API_KEY, GOOGLE_API_KEY, or G_API_KEY."
        )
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


def _normalize_payload(raw: dict[str, Any], story: RescueStory) -> dict[str, Any]:
    """Normalize metadata cleanly with word_safe_truncate (never chop words mid-word)."""
    data = dict(raw)
    data["story_id"] = story.story_id
    data["wikipedia_url"] = story.wikipedia_url
    data["source_label"] = "Source: Wikipedia Archive"

    theme = str(data.get("crisis_theme") or "underground_shaft")
    if theme not in CRISIS_THEMES:
        theme = "underground_shaft"
    data["crisis_theme"] = theme

    accent = str(data.get("accent_color") or "").upper()
    if accent not in ALLOWED_ACCENTS:
        accent = ACCENT_COLORS[theme]
    data["accent_color"] = accent

    data["headline_title"] = word_safe_truncate(str(data.get("headline_title") or story.title), 42)
    default_backdrop = _default_backdrop_for_theme(theme)

    beats = data.get("beats") or []
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            continue
        beat["beat_index"] = idx
        st_lbl = word_safe_truncate(
            str(beat.get("status_label") or data.get("status_label") or "ACTIVE RESCUE").upper(), 22
        )
        beat["status_label"] = st_lbl

        backdrop = str(beat.get("stage_backdrop") or default_backdrop)
        if backdrop not in STAGE_BACKDROPS:
            backdrop = default_backdrop
        beat["stage_backdrop"] = backdrop

        if beat.get("weather_fx") not in WEATHER_FX_MODES:
            beat["weather_fx"] = "dust"

        env = beat.get("environment")
        if not isinstance(env, dict):
            env = {}
        env["water_level_start"] = round(max(0.0, min(1.0, float(env.get("water_level_start", 0.0) or 0.0))), 2)
        env["water_level_end"] = round(max(0.0, min(1.0, float(env.get("water_level_end", 0.0) or 0.0))), 2)
        if env.get("visibility_mode") not in VISIBILITY_MODES:
            env["visibility_mode"] = "normal"
        env["blocked_exit"] = bool(env.get("blocked_exit", False))
        beat["environment"] = env

        hud = beat.get("hud_overlay")
        if isinstance(hud, dict):
            if hud.get("ruler_mode") not in RULER_MODES:
                hud["ruler_mode"] = "none"
            hud["ruler_unit"] = str(hud.get("ruler_unit") or "").strip().upper()[:12]
            hud["callout_label"] = word_safe_truncate(str(hud.get("callout_label") or "").upper(), 24)
            hud["callout_subtext"] = word_safe_truncate(str(hud.get("callout_subtext") or "").upper(), 26)
            try:
                val = float(hud.get("ruler_max_value") or 100)
                hud["ruler_max_value"] = val if val > 0 else 100.0
            except (TypeError, ValueError):
                hud["ruler_max_value"] = 100.0

        cutouts = beat.get("cutouts")
        if isinstance(cutouts, list):
            for co in cutouts:
                if not isinstance(co, dict):
                    continue
                aid = str(co.get("asset_id") or "").strip().lower()
                role = str(co.get("role") or "hero_prop")
                if role not in CUTOUT_ROLES:
                    role = "hero_prop"
                co["role"] = role

                zone = str(co.get("zone") or "")
                if zone not in SEMANTIC_ZONES:
                    zone = _default_zone_for_asset(aid, role, backdrop)
                # Auto-guard surface props out of underground zones only when LLM omits/mislabels role
                if aid in SURFACE_ONLY_ASSETS and zone in UNDERGROUND_ONLY_ZONES and role == "surface_prop":
                    zone = "sky_air" if aid in ("helicopter", "airliner_plane") else "surface_ground"
                co["zone"] = zone

                slot = str(co.get("horizontal_slot") or "center")
                if slot not in HORIZONTAL_SLOTS:
                    slot = "center"
                co["horizontal_slot"] = slot

                t_slot = str(co.get("target_slot") or slot)
                if t_slot not in HORIZONTAL_SLOTS:
                    t_slot = slot
                co["target_slot"] = t_slot

                try:
                    cnt = max(1, min(200, int(co.get("count", 1) or 1)))
                except (TypeError, ValueError):
                    cnt = 1
                co["count"] = cnt

                form = str(co.get("formation") or ("huddle_cluster" if cnt > 2 else "pair_tandem" if cnt == 2 else "single"))
                if form not in FORMATIONS:
                    form = "huddle_cluster" if cnt > 2 else ("pair_tandem" if cnt == 2 else "single")
                co["formation"] = form
                co["color_variety"] = bool(co.get("color_variety", cnt > 1))

                if co.get("motion_verb") not in MOTION_VERBS:
                    co["motion_verb"] = "static_anchor"
                if co.get("sfx_cue") not in SFX_CUES:
                    co["sfx_cue"] = "none"
                try:
                    co["scale"] = round(max(0.45, min(2.2, float(co.get("scale", 1.0)))), 2)
                except (TypeError, ValueError):
                    co["scale"] = 1.0
                try:
                    co["trigger_p"] = round(max(0.0, min(0.9, float(co.get("trigger_p", 0.20)))), 2)
                except (TypeError, ValueError):
                    co["trigger_p"] = 0.20

    first_status = (
        str(beats[0].get("status_label") or "ACTIVE RESCUE")
        if beats and isinstance(beats[0], dict)
        else str(data.get("status_label") or "ACTIVE RESCUE")
    )
    data["status_label"] = word_safe_truncate(first_status.upper(), 22)

    am = data.get("aftermath_beat")
    if isinstance(am, dict):
        am["hero_or_event_name"] = word_safe_truncate(str(am.get("hero_or_event_name") or story.title), 36)
        am["aftermath_summary"] = word_safe_truncate(str(am.get("aftermath_summary") or ""), 95)
        am["stat_badge"] = word_safe_truncate(str(am.get("stat_badge") or "RESCUE CONFIRMED").upper(), 32)
        am["date_location"] = word_safe_truncate(str(am.get("date_location") or f"{data.get('year', '')} • {data.get('location', '')}").upper(), 46)

    pm = data.get("publish_meta")
    if isinstance(pm, dict):
        yt_title = str(pm.get("yt_title") or f"{data['headline_title']} #Shorts").strip()
        if not yt_title.endswith("#Shorts"):
            yt_title = f"{word_safe_truncate(yt_title, 74)} #Shorts"
        else:
            stem = yt_title[: -len("#Shorts")].strip()
            yt_title = f"{word_safe_truncate(stem, 74)} #Shorts"
        pm["yt_title"] = yt_title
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

    return data


def generate_rescue_script(
    story: RescueStory,
    work_dir: Path,
    *,
    qa_feedback: str = "",
) -> dict[str, Any]:
    """Generate and validate 5-beat work/script.json (retries LLM once on schema/JSON validation failure)."""
    last_err = ""
    feedback = qa_feedback
    for attempt in range(2):
        prompt = _build_prompt(story, feedback=feedback)
        raw = _call_gemini_raw(prompt)
        normalized = _normalize_payload(raw, story)
        try:
            validated = RescueScript.model_validate(normalized)
            script_dict = validated.model_dump()
            work_dir.mkdir(parents=True, exist_ok=True)
            out_path = work_dir / "script.json"
            out_path.write_text(
                json.dumps(script_dict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            print(
                f"[script_director] Saved validated {BRAND_NAME} 5-beat script -> {out_path} "
                f"(beats={len(script_dict['beats'])}, theme={script_dict['crisis_theme']})"
            )
            return script_dict
        except Exception as exc:
            last_err = str(exc)
            print(f"[script_director] Schema validation failed (attempt {attempt + 1}/2): {last_err[:320]}")
            feedback = f"Previous JSON failed strict schema validation: {last_err[:420]}. Fix every field."

    raise RuntimeError(f"Script failed strict schema validation after 2 attempts: {last_err}")
