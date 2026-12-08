"""OUT ALIVE Documentary Script, Dynamic HUD Telemetry & Moving Cutout Choreography Director."""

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
    CUTOUT_TINTS,
    GEMINI_MODELS,
    MOTION_VERBS,
    RULER_MODES,
    SFX_CUES,
    STAGE_BACKDROPS,
    TARGET_MAX_WORDS,
    TARGET_MIN_WORDS,
    WEATHER_FX_MODES,
    get_gemini_keys,
)
from src.rescue.cutout_factory import format_catalog_for_prompt
from src.rescue.story_fetcher import RescueStory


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
        x = max(0.18, min(0.82, float(v[0])))
        y = max(0.28, min(0.62, float(v[1])))
        return [round(x, 3), round(y, 3)]


class CutoutItem(BaseModel):
    asset_id: str = Field(min_length=2, max_length=48)
    custom_prompt: str = Field(default="", max_length=90)
    role: Literal["background_prop", "hero_prop", "victim", "rescuer", "hazard"] = "hero_prop"
    tint: Literal["dark", "amber", "white", "crimson", "steel"] = "dark"
    start_xy: list[float] = Field(default_factory=lambda: [0.5, 0.5], min_length=2, max_length=2)
    end_xy: list[float] = Field(default_factory=lambda: [0.5, 0.5], min_length=2, max_length=2)
    scale: float = Field(default=1.0, ge=0.45, le=2.2)
    flip_x: bool = False
    motion_verb: Literal[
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
    ] = "static_anchor"
    trigger_p: float = Field(default=0.25, ge=0.0, le=0.9)
    sfx_cue: Literal["none", "impact_boom", "metal_jam", "drill_rumble", "water_surge", "siren_pass"] = "none"

    @field_validator("start_xy", "end_xy")
    @classmethod
    def _clamp_cutout_xy(cls, v: list[float]) -> list[float]:
        x = max(0.14, min(0.86, float(v[0])))
        y = max(0.22, min(0.68, float(v[1])))
        return [round(x, 3), round(y, 3)]


class StoryBeat(BaseModel):
    beat_index: int = Field(ge=0)
    role: Literal["hook", "obstacle", "climax"]
    narration: str = Field(min_length=20)
    status_label: str = Field(min_length=3, max_length=26)
    stage_backdrop: Literal[
        "tunnel_cross_section",
        "shaft_vertical",
        "flood_street",
        "road_impact",
        "fire_building",
        "cave_underwater",
    ] = "tunnel_cross_section"
    weather_fx: Literal["rain", "embers", "dust", "debris", "sonar_only"] = "dust"
    siren_glow: bool = False
    hud_overlay: HudOverlay
    cutouts: list[CutoutItem] = Field(min_length=2, max_length=5)

    @model_validator(mode="after")
    def _require_motion(self) -> StoryBeat:
        if all(c.motion_verb == "static_anchor" for c in self.cutouts):
            raise ValueError("Every beat must contain at least 1 non-static moving cutout.")
        return self


class AftermathBeat(BaseModel):
    narration: str = Field(min_length=20)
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
    beats: list[StoryBeat] = Field(min_length=4, max_length=6)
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
    return f"""You are the documentary showrunner and 2D motion choreographer for {BRAND_NAME}, writing a 40-50 second vertical 9:16 Crisis Rescue Short.
Return ONLY valid JSON matching the exact schema below. No markdown fences, no commentary.

SOURCE FACTS (Wikipedia — ground EVERY fact, year, name, location, and number strictly in this text):
Title: {story.title}
URL: {story.wikipedia_url}
story_id: {story.story_id}
{photo_note}

WIKIPEDIA EXTRACT:
{story.extract}
{fb_block}
HARD NARRATIVE & HOOK RULES:
1. Total spoken words across ALL beats[] narrations + aftermath_beat.narration MUST be strictly between {TARGET_MIN_WORDS} and {TARGET_MAX_WORDS} words (target ~110 words).
2. Create 4 or 5 story beats in beats[]:
   - Beat 0 (role="hook"): NEVER open with a date, year, or clock time (strictly FORBIDDEN: "On November 12...", "In 2010...", "At 05:30..."). Open IMMEDIATELY with human stakes + impossible physical numbers (15-24 words). Put the year/location in Beat 2 or the HUD.
   - Beats 1..N-2 (role="obstacle"): Escalate why rescue failed — crushing rock, jammed machinery, rising water, oxygen, heat (15-24 words each).
   - Final story beat (role="climax"): The decisive human engineering/rescue action that broke the deadlock (15-24 words).
3. aftermath_beat: Factual outcome with real names, counts, and survival result (14-24 words).
4. STRICTLY BAN motivational clichés ("never give up", "heroes live among us", "anything is possible", "human spirit prevailed", "against all odds", "miracles happen").
5. PER-BEAT ESCALATING status_label: Each beat MUST have its own unique escalating `status_label` (max 22 chars, uppercase, e.g. Beat 0 "TUNNEL COLLAPSE", Beat 1 "AUGER JAMMED", Beat 2 "VERTICAL DRILL PLAN", Beat 3 "BREAKTHROUGH"). At least 3 distinct status_label values across the story.
6. STRICT PHYSICAL UNIT WHITELIST FOR HUD RULER:
   - `hud_overlay.ruler_unit` MUST ONLY be one of: [{units_list}] (or "" if ruler_mode="none").
   - NEVER put highway/route codes (like "NH", "I-35") or wrong durations (like 24 HRS for a 17-day rescue) into ruler_max_value / ruler_unit. Every ruler number MUST come directly from the Wikipedia extract.
7. MOVING CUTOUT CHOREOGRAPHY (every beat MUST have 2 to 5 cutouts, at least 1 non-static moving cutout):
   - Build every beat's `cutouts[]` strictly from this 52-sprite bespoke library (all directional actors/vehicles natively face RIGHT; set `flip_x: true` only when moving LEFT):
{catalog_block}
{rec_block}   - Only invent a custom snake_case `asset_id` + short `custom_prompt` if a story genuinely needs an object outside all 52 sprites above.
   - Keep all `start_xy` and `end_xy` strictly inside x=[0.18, 0.82], y=[0.28, 0.64] so cutouts sit cleanly inside the central stage away from corner bug & bottom captions.
   - Pair key impacts with matching `sfx_cue` (`impact_boom` for `drop_collapse`, `metal_jam` / `drill_rumble` for `drill_advance_and_jam`, `water_surge` for `rise_water`, `siren_pass` for `roll_in_left`/`roll_in_right`).
8. BRANDING (`{BRAND_NAME}`):
   - `publish_meta.yt_title`: max 82 chars, MUST end with `#Shorts`
   - `publish_meta.yt_description`: factual summary + {story.wikipedia_url} + photo credit if present + `#OutAlive #SurvivalStories #RealRescue #Shorts`
   - `publish_meta.ig_caption`: punchy hook + factual caption + 5 hashtags including `#OutAlive #SurvivalStories #RealRescue`

EXACT JSON SCHEMA:
{{
  "story_id": "{story.story_id}",
  "wikipedia_url": "{story.wikipedia_url}",
  "headline_title": "max 42 chars",
  "location": "City, Country",
  "year": "YYYY",
  "crisis_theme": "{' | '.join(CRISIS_THEMES)}",
  "accent_color": "{' | '.join(ALLOWED_ACCENTS)}",
  "source_label": "Source: Wikipedia Archive",
  "beats": [
    {{
      "beat_index": 0,
      "role": "hook",
      "narration": "15-24 words starting immediately with human stakes + numbers (NO date/year/time opener)",
      "status_label": "TUNNEL COLLAPSE",
      "stage_backdrop": "{' | '.join(STAGE_BACKDROPS)}",
      "weather_fx": "{' | '.join(WEATHER_FX_MODES)}",
      "siren_glow": false,
      "hud_overlay": {{
        "enabled": true,
        "ruler_mode": "{' | '.join(RULER_MODES)}",
        "ruler_max_value": 200,
        "ruler_unit": "FT",
        "callout_label": "max 22 chars",
        "callout_subtext": "max 24 chars",
        "target_ring_xy": [0.55, 0.50]
      }},
      "cutouts": [
        {{
          "asset_id": "worker_crouching",
          "custom_prompt": "",
          "role": "{' | '.join(CUTOUT_ROLES)}",
          "tint": "{' | '.join(CUTOUT_TINTS)}",
          "start_xy": [0.72, 0.56],
          "end_xy": [0.72, 0.56],
          "scale": 0.9,
          "flip_x": false,
          "motion_verb": "{' | '.join(MOTION_VERBS)}",
          "trigger_p": 0.15,
          "sfx_cue": "{' | '.join(SFX_CUES)}"
        }},
        {{
          "asset_id": "rock_debris_pile",
          "custom_prompt": "",
          "role": "hazard",
          "tint": "dark",
          "start_xy": [0.45, 0.24],
          "end_xy": [0.45, 0.56],
          "scale": 1.35,
          "flip_x": false,
          "motion_verb": "drop_collapse",
          "trigger_p": 0.22,
          "sfx_cue": "impact_boom"
        }}
      ]
    }}
  ],
  "aftermath_beat": {{
    "narration": "14-24 words factual outcome",
    "hero_or_event_name": "max 36 chars",
    "date_location": "MONTH YYYY • LOCATION",
    "stat_badge": "e.g. 41 WORKERS SAVED",
    "aftermath_summary": "max 95 chars factual summary"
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
    """Normalize deterministic metadata fields while keeping QA gates strict on content/rulers/hooks."""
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

    data["headline_title"] = str(data.get("headline_title") or story.title)[:42].strip()
    default_backdrop = _default_backdrop_for_theme(theme)

    beats = data.get("beats") or []
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            continue
        beat["beat_index"] = idx
        st_lbl = str(beat.get("status_label") or data.get("status_label") or "ACTIVE RESCUE")[:22].strip().upper()
        beat["status_label"] = st_lbl
        if beat.get("stage_backdrop") not in STAGE_BACKDROPS:
            beat["stage_backdrop"] = default_backdrop
        if beat.get("weather_fx") not in WEATHER_FX_MODES:
            beat["weather_fx"] = "dust"

        hud = beat.get("hud_overlay")
        if isinstance(hud, dict):
            if hud.get("ruler_mode") not in RULER_MODES:
                hud["ruler_mode"] = "none"
            hud["ruler_unit"] = str(hud.get("ruler_unit") or "").strip().upper()[:12]
            hud["callout_label"] = str(hud.get("callout_label") or "")[:22].strip().upper()
            hud["callout_subtext"] = str(hud.get("callout_subtext") or "")[:24].strip().upper()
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
                if co.get("role") not in CUTOUT_ROLES:
                    co["role"] = "hero_prop"
                if co.get("tint") not in CUTOUT_TINTS:
                    co["tint"] = "dark"
                if co.get("motion_verb") not in MOTION_VERBS:
                    co["motion_verb"] = "static_anchor"
                if co.get("sfx_cue") not in SFX_CUES:
                    co["sfx_cue"] = "none"
                try:
                    sc = float(co.get("scale", 1.0))
                    co["scale"] = round(max(0.45, min(2.2, sc)), 2)
                except (TypeError, ValueError):
                    co["scale"] = 1.0
                try:
                    tp = float(co.get("trigger_p", 0.25))
                    co["trigger_p"] = round(max(0.0, min(0.9, tp)), 2)
                except (TypeError, ValueError):
                    co["trigger_p"] = 0.25

    first_status = (
        str(beats[0].get("status_label") or "ACTIVE RESCUE")
        if beats and isinstance(beats[0], dict)
        else str(data.get("status_label") or "ACTIVE RESCUE")
    )
    data["status_label"] = first_status[:22].strip().upper()

    am = data.get("aftermath_beat")
    if isinstance(am, dict):
        am["hero_or_event_name"] = str(am.get("hero_or_event_name") or story.title)[:36].strip()
        am["aftermath_summary"] = str(am.get("aftermath_summary") or "")[:95].strip()
        am["stat_badge"] = str(am.get("stat_badge") or "RESCUE CONFIRMED")[:32].strip().upper()

    pm = data.get("publish_meta")
    if isinstance(pm, dict):
        yt_title = str(pm.get("yt_title") or f"{data['headline_title']} #Shorts").strip()
        if not yt_title.endswith("#Shorts"):
            yt_title = f"{yt_title[:74].rstrip()} #Shorts"
        pm["yt_title"] = yt_title[:82]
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
    """Generate and validate work/script.json (retries LLM once on schema/JSON validation failure)."""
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
                f"[script_director] Saved validated {BRAND_NAME} choreography script -> {out_path} "
                f"(beats={len(script_dict['beats'])}, theme={script_dict['crisis_theme']})"
            )
            return script_dict
        except Exception as exc:
            last_err = str(exc)
            print(f"[script_director] Schema validation failed (attempt {attempt + 1}/2): {last_err[:320]}")
            feedback = f"Previous JSON failed strict schema validation: {last_err[:420]}. Fix every field."

    raise RuntimeError(f"Script failed strict schema validation after 2 attempts: {last_err}")
