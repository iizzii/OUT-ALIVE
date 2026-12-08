"""LLM Documentary Script, HUD Telemetry & Text-Free Art Prompt Director."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from src.rescue.config import (
    ACCENT_COLORS,
    ALLOWED_ACCENTS,
    CAMERA_MOTIONS,
    CRISIS_THEMES,
    GEMINI_MODELS,
    RULER_MODES,
    TARGET_MAX_WORDS,
    TARGET_MIN_WORDS,
    WEATHER_FX_MODES,
    get_gemini_keys,
)
from src.rescue.story_fetcher import RescueStory


class HudOverlay(BaseModel):
    enabled: bool = True
    ruler_mode: Literal["none", "depth_vertical", "weight_gauge", "time_elapsed"] = "none"
    ruler_max_value: float = Field(default=100, gt=0)
    ruler_unit: str = Field(default="FT", max_length=12)
    callout_label: str = Field(default="", max_length=26)
    callout_subtext: str = Field(default="", max_length=28)
    target_ring_xy: list[float] = Field(default_factory=lambda: [0.5, 0.55], min_length=2, max_length=2)

    @field_validator("target_ring_xy")
    @classmethod
    def _clamp_xy(cls, v: list[float]) -> list[float]:
        x = max(0.18, min(0.82, float(v[0])))
        y = max(0.28, min(0.62, float(v[1])))
        return [round(x, 3), round(y, 3)]


class StoryBeat(BaseModel):
    beat_index: int = Field(ge=0)
    role: Literal["hook", "obstacle", "climax"]
    narration: str = Field(min_length=20)
    scene_description: str = Field(min_length=20)
    camera_motion: Literal["pan_down", "pan_up", "zoom_in", "zoom_out", "pan_right", "micro_shake"]
    weather_fx: Literal["rain", "embers", "dust", "sonar_only"]
    siren_glow: bool = False
    hud_overlay: HudOverlay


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
    status_label: str = Field(min_length=3, max_length=26)
    source_label: str = Field(default="Source: Wikipedia Archive", max_length=40)
    beats: list[StoryBeat] = Field(min_length=4, max_length=6)
    aftermath_beat: AftermathBeat
    publish_meta: PublishMeta


def _redact(text: str, keys: list[tuple[str, str]]) -> str:
    out = str(text)
    for _name, key in keys:
        out = out.replace(key, "[REDACTED]")
    return out


def _build_prompt(story: RescueStory, feedback: str = "") -> str:
    photo_note = (
        f"Wikimedia Commons photo credit to include in yt_description: {story.photo_credit}"
        if story.photo_credit
        else "No external photo credit required (dossier card will be used)."
    )
    fb_block = f"\nCRITICAL CORRECTION FROM PREVIOUS ATTEMPT:\n{feedback}\n" if feedback else ""
    return f"""You are an elite documentary showrunner for NEWS246, writing a 40-50 second vertical 9:16 Crisis Rescue Short.
Return ONLY valid JSON matching the exact schema below. No markdown fences, no commentary.

SOURCE FACTS (Wikipedia — ground EVERY fact, year, name, location, and number strictly in this text):
Title: {story.title}
URL: {story.wikipedia_url}
story_id: {story.story_id}
{photo_note}

WIKIPEDIA EXTRACT:
{story.extract}
{fb_block}
NARRATIVE RULES ("IMPOSSIBLE PHYSICS ARC"):
1. Total spoken words across ALL beats[] narrations + aftermath_beat.narration MUST be strictly between {TARGET_MIN_WORDS} and {TARGET_MAX_WORDS} words (target ~110 words).
2. Create 4 to 5 story beats in beats[]:
   - Beat 0 (role="hook"): Immediate physical impossibility with concrete numbers from the extract (15-24 words).
   - Beats 1..N-2 (role="obstacle"): Escalate why normal rescue failed — depth, water rise, oxygen, crushing weight, darkness, heat (15-25 words each).
   - Final story beat (role="climax"): The decisive human engineering/rescue action that broke the deadlock (15-25 words).
3. aftermath_beat: Factual outcome with real names, numbers, and survival result (14-24 words).
4. STRICTLY BAN generic motivational clichés ("never give up", "heroes live among us", "anything is possible", "human spirit prevailed", "against all odds", "miracles happen"). Keep tone taut, journalistic, documentary.
5. Grammar must be clean broadcast English (e.g., "In the United States", never "In United States").
6. Every beat's scene_description MUST describe ONLY visual dark minimalist tactical silhouettes & lighting composition — strictly NO text, NO letters, NO words, NO numbers, NO rulers, NO arrows, NO labels, NO HUD graphics (the code renderer draws all HUD/rulers separately).
7. HUD telemetry limits:
   - headline_title: max 42 chars
   - status_label: max 22 chars (e.g. "ACTIVE EXTRACTION", "SUBTERRANEAN RESCUE")
   - callout_label: max 22 chars (e.g. "12-INCH CASING PIPE")
   - callout_subtext: max 24 chars (e.g. "ZERO VISIBILITY")
   - ruler_max_value: positive number (> 0) matching a real metric from the story
   - aftermath_beat.hero_or_event_name: max 36 chars
   - aftermath_beat.aftermath_summary: max 95 chars
   - publish_meta.yt_title: max 82 chars, MUST end with "#Shorts"
   - publish_meta.yt_description: concise factual summary + {story.wikipedia_url} + photo credit if present
   - publish_meta.ig_caption: punchy hook + factual caption + exactly 5 relevant hashtags

EXACT JSON SCHEMA:
{{
  "story_id": "{story.story_id}",
  "wikipedia_url": "{story.wikipedia_url}",
  "headline_title": "max 42 chars",
  "location": "City, Country",
  "year": "YYYY",
  "crisis_theme": "{' | '.join(CRISIS_THEMES)}",
  "accent_color": "{' | '.join(ALLOWED_ACCENTS)}",
  "status_label": "max 22 chars",
  "source_label": "Source: Wikipedia Archive",
  "beats": [
    {{
      "beat_index": 0,
      "role": "hook",
      "narration": "15-26 words factual broadcast narration",
      "scene_description": "Pure visual silhouette scene with zero text/numbers/labels/rulers/arrows",
      "camera_motion": "{' | '.join(CAMERA_MOTIONS)}",
      "weather_fx": "{' | '.join(WEATHER_FX_MODES)}",
      "siren_glow": true,
      "hud_overlay": {{
        "enabled": true,
        "ruler_mode": "{' | '.join(RULER_MODES)}",
        "ruler_max_value": 60,
        "ruler_unit": "FT",
        "callout_label": "max 22 chars",
        "callout_subtext": "max 24 chars",
        "target_ring_xy": [0.5, 0.48]
      }}
    }}
  ],
  "aftermath_beat": {{
    "narration": "14-24 words factual outcome",
    "hero_or_event_name": "max 36 chars",
    "date_location": "MONTH YYYY • LOCATION",
    "stat_badge": "e.g. 69 DAYS UNDERGROUND",
    "aftermath_summary": "max 95 chars factual summary"
  }},
  "publish_meta": {{
    "yt_title": "max 82 chars ending with #Shorts",
    "yt_description": "Concise factual summary + Wikipedia URL + photo credit",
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
    """Enforce deterministic metadata fields (story_id, url, sequential beat_index, #Shorts suffix)."""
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
    data["status_label"] = str(data.get("status_label") or "ACTIVE EXTRACTION")[:22].strip().upper()

    beats = data.get("beats") or []
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            continue
        beat["beat_index"] = idx
        hud = beat.get("hud_overlay")
        if isinstance(hud, dict):
            hud["callout_label"] = str(hud.get("callout_label") or "")[:22].strip().upper()
            hud["callout_subtext"] = str(hud.get("callout_subtext") or "")[:24].strip().upper()
            try:
                val = float(hud.get("ruler_max_value") or 100)
                hud["ruler_max_value"] = val if val > 0 else 100.0
            except (TypeError, ValueError):
                hud["ruler_max_value"] = 100.0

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
        pm["yt_description"] = yt_desc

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
                f"[script_director] Saved validated script -> {out_path} "
                f"(beats={len(script_dict['beats'])}, theme={script_dict['crisis_theme']})"
            )
            return script_dict
        except Exception as exc:
            last_err = str(exc)
            print(f"[script_director] Schema validation failed (attempt {attempt + 1}/2): {last_err[:300]}")
            feedback = f"Previous JSON failed strict schema validation: {last_err[:400]}. Fix every field."

    raise RuntimeError(f"Script failed strict schema validation after 2 attempts: {last_err}")
