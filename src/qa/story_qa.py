"""Stage 1 QA: Script schema, word budget, fact-grounding, prompt hygiene, and deduplication."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.rescue.config import HARD_MAX_WORDS, HARD_MIN_WORDS, POSTED_PATH

_BANNED_CLICHES: tuple[str, ...] = (
    "never give up",
    "heroes live among us",
    "anything is possible",
    "human spirit prevailed",
    "against all odds",
    "miracles happen",
    "true heroes never",
    "power of hope",
)

_PROMPT_TEXT_LEAK_RE = re.compile(
    r"\b("
    r"text\s+overlay|add\s+text|with\s+text|caption|subtitle|written\s+label|"
    r"depth\s+ruler|scale\s+ruler|measurement\s+ruler|numbered\s+axis|"
    r"callout\s+box|hud\s+label|pointing\s+arrow|arrow\s+pointing|red\s+arrow|"
    r"infographic\s+text|speech\s+bubble|headline\s+banner|watermark|typography|letters\s+reading"
    r")\b",
    re.IGNORECASE,
)

_GRAMMAR_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bIn United States\b"), "In the United States"),
    (re.compile(r"\bin United States\b"), "in the United States"),
    (re.compile(r"\bIn United Kingdom\b"), "In the United Kingdom"),
    (re.compile(r"\bin United Kingdom\b"), "in the United Kingdom"),
    (re.compile(r"\s{2,}"), " "),
)

_STOP_NOUNS = {
    "the", "and", "for", "from", "with", "rescue", "collapse", "accident",
    "disaster", "incident", "mine", "cave", "flood", "fire", "flight", "tunnel",
}


def _apply_grammar_fixes(text: str) -> tuple[str, int]:
    fixed = text
    changes = 0
    for pat, repl in _GRAMMAR_FIXES:
        new_val, n = pat.subn(repl, fixed)
        if n:
            fixed = new_val
            changes += n
    return fixed.strip(), changes


def _load_posted_set(posted_path: Path) -> set[str]:
    if not posted_path.exists():
        return set()
    try:
        data = json.loads(posted_path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    out: set[str] = set()
    items = data.get("posted", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for item in items:
        if isinstance(item, str):
            out.add(item.strip().lower())
        elif isinstance(item, dict):
            for k in ("story_id", "slug", "page_id"):
                v = item.get(k)
                if v is not None and str(v).strip():
                    out.add(str(v).strip().lower())
    return out


def _extract_proper_tokens(text: str) -> list[str]:
    tokens = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]{3,}", str(text or ""))
    return [t for t in tokens if t.lower() not in _STOP_NOUNS]


def run_story_qa(
    script_data: dict[str, Any],
    source_extract: str,
    *,
    posted_path: Path = POSTED_PATH,
    allow_posted: bool = False,
) -> dict[str, Any]:
    """Run Stage 1 deterministic QA on script_data. Auto-fixes minor grammar glitches in-place."""
    errors: list[str] = []
    warnings: list[str] = []
    auto_fixes = 0

    # 1. Top-level required fields
    required_top = (
        "story_id", "wikipedia_url", "headline_title", "location", "year",
        "crisis_theme", "accent_color", "status_label", "source_label",
        "beats", "aftermath_beat", "publish_meta",
    )
    for field in required_top:
        val = script_data.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append(f"Missing or empty required field: {field}")

    story_id = str(script_data.get("story_id") or "").strip()
    if not allow_posted and story_id:
        posted = _load_posted_set(posted_path)
        if story_id.lower() in posted:
            errors.append(f"Duplicate story_id already present in {posted_path.name}: {story_id}")

    # 2. Beat count & per-beat validation
    beats = script_data.get("beats") or []
    aftermath = script_data.get("aftermath_beat") or {}
    if not isinstance(beats, list) or not (4 <= len(beats) <= 6):
        errors.append(f"Expected 4-6 story beats, got {len(beats) if isinstance(beats, list) else type(beats).__name__}")
    if not isinstance(aftermath, dict) or not str(aftermath.get("narration") or "").strip():
        errors.append("Missing or empty aftermath_beat.narration")

    # 3. Grammar auto-fix + word counts + cliché & prompt hygiene
    total_words = 0
    all_spoken_parts: list[str] = []

    if isinstance(beats, list):
        for idx, beat in enumerate(beats):
            if not isinstance(beat, dict):
                errors.append(f"Beat {idx} is not an object")
                continue
            narr, n_fix = _apply_grammar_fixes(str(beat.get("narration") or ""))
            beat["narration"] = narr
            auto_fixes += n_fix
            wc = len(narr.split())
            total_words += wc
            all_spoken_parts.append(narr)
            if not (10 <= wc <= 34):
                errors.append(f"Beat {idx} narration word count {wc} outside [10, 34]")

            scene_desc = str(beat.get("scene_description") or "")
            if not scene_desc.strip():
                errors.append(f"Beat {idx} missing scene_description")
            elif _PROMPT_TEXT_LEAK_RE.search(scene_desc):
                m = _PROMPT_TEXT_LEAK_RE.search(scene_desc)
                errors.append(
                    f"Beat {idx} scene_description requests forbidden text/HUD element: '{m.group(0)}'"
                )

            hud = beat.get("hud_overlay") or {}
            if isinstance(hud, dict):
                cl = str(hud.get("callout_label") or "")
                if len(cl) > 26:
                    errors.append(f"Beat {idx} callout_label length {len(cl)} > 26")
                try:
                    rmax = float(hud.get("ruler_max_value") or 0)
                except (TypeError, ValueError):
                    rmax = 0.0
                if rmax <= 0:
                    errors.append(f"Beat {idx} ruler_max_value must be > 0 (got {hud.get('ruler_max_value')})")

    if isinstance(aftermath, dict) and aftermath.get("narration"):
        am_narr, n_fix = _apply_grammar_fixes(str(aftermath["narration"]))
        aftermath["narration"] = am_narr
        auto_fixes += n_fix
        am_wc = len(am_narr.split())
        total_words += am_wc
        all_spoken_parts.append(am_narr)
        if not (10 <= am_wc <= 34):
            errors.append(f"aftermath_beat narration word count {am_wc} outside [10, 34]")

    if not (HARD_MIN_WORDS <= total_words <= HARD_MAX_WORDS):
        errors.append(f"Total spoken word count {total_words} outside [{HARD_MIN_WORDS}, {HARD_MAX_WORDS}]")

    full_spoken_low = " ".join(all_spoken_parts).lower()
    for cliche in _BANNED_CLICHES:
        if cliche in full_spoken_low:
            errors.append(f"Banned motivational cliché detected: '{cliche}'")

    # 4. HUD label length limits
    headline = str(script_data.get("headline_title") or "")
    status_label = str(script_data.get("status_label") or "")
    if len(headline) > 44:
        errors.append(f"headline_title length {len(headline)} > 44")
    if len(status_label) > 26:
        errors.append(f"status_label length {len(status_label)} > 26")

    # 5. Fact-grounding against Wikipedia extract
    extract_low = str(source_extract or "").lower()
    year = str(script_data.get("year") or "").strip()
    if not re.fullmatch(r"\d{4}", year):
        errors.append(f"Invalid 4-digit year: '{year}'")
    elif extract_low and year not in extract_low:
        errors.append(f"Fact-grounding failed: year '{year}' not found in Wikipedia extract")

    loc_tokens = _extract_proper_tokens(str(script_data.get("location") or ""))
    hero_tokens = _extract_proper_tokens(str(aftermath.get("hero_or_event_name") or ""))
    grounding_tokens = loc_tokens + hero_tokens
    if extract_low:
        matched = [t for t in grounding_tokens if t.lower() in extract_low]
        if not matched:
            errors.append(
                f"Fact-grounding failed: none of {grounding_tokens[:6]} from location/hero found in Wikipedia extract"
            )

    passed = len(errors) == 0
    return {
        "stage": "story_qa",
        "passed": passed,
        "word_count": total_words,
        "beat_count": len(beats) if isinstance(beats, list) else 0,
        "auto_fixes": auto_fixes,
        "errors": errors,
        "warnings": warnings,
    }
