"""Stage 1 QA: 5-beat schema, group count fidelity, unit consistency, zone sanity, word-safe check."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.rescue.config import (
    ALLOWED_RULER_UNITS,
    FORMATIONS,
    HARD_MAX_WORDS,
    HARD_MIN_WORDS,
    HORIZONTAL_SLOTS,
    MOTION_VERBS,
    POSTED_PATH,
    SEMANTIC_ZONES,
    SURFACE_ONLY_ASSETS,
    UNDERGROUND_ONLY_ZONES,
)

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

_DATE_OPENER_RE = re.compile(
    r"^(On\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b|"
    r"In\s+(19|20)\d{2}\b|"
    r"At\s+\d{1,2}:\d{2})",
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

_NUMBER_WORDS: dict[str, int] = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "twenty": 20, "thirty": 30, "thirty-three": 33, "forty": 40, "forty-one": 41,
}

_GROUP_MENTION_RE = re.compile(
    r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|twenty|thirty|thirty-three|forty|forty-one)\s+"
    r"(?:young\s+|trapped\s+|thai\s+|british\s+|cave\s+|chilean\s+|stranded\s+|construction\s+|football\s+|soccer\s+)?"
    r"(boys|children|kids|teens|players|miners|workers|divers|rescuers|passengers|people|survivors|victims|climbers)\b",
    re.IGNORECASE,
)

_CHILD_NOUN_RE = re.compile(r"\b(children|boys|kids|teens|schoolboys|youth)\b", re.IGNORECASE)

_HUMAN_ACTOR_ASSETS: frozenset[str] = frozenset({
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

_VALID_SHORT_END_WORDS: frozenset[str] = frozenset({
    "a", "i", "in", "on", "to", "of", "at", "up", "by", "or", "an", "as",
    "it", "is", "no", "so", "us", "we", "he", "be", "do", "go", "ft", "m",
    "km", "kg", "o2", "am", "pm",
})

_KNOWN_CLIPPED_ENDINGS: frozenset[str] = frozenset({
    "floodwate", "underwat", "emergen", "evacuat", "submerg", "extracti",
    "survivor", "collaps", "trappe", "rescu", "mountai", "passeng",
})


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


def _extract_group_counts(narration: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for m in _GROUP_MENTION_RE.finditer(narration):
        raw_num = m.group(1).lower()
        noun = m.group(2).lower()
        n = int(raw_num) if raw_num.isdigit() else _NUMBER_WORDS.get(raw_num, 0)
        if n >= 2:
            found.append((n, noun))
    return found


def _looks_midword_truncated(text: str, *, max_limit: int) -> bool:
    """Detect raw string-slice mid-word truncation like 'floodwate' or dangling trailing fragments."""
    s = str(text or "").strip()
    if not s:
        return False
    # Trailing unfinished hyphen/connector
    if s.endswith(("-", "—", "–", "/", "(")):
        return True
    last_tok = re.sub(r"[^A-Za-z0-9%]+$", "", s.split()[-1]).lower()
    if not last_tok:
        return False
    if last_tok in _KNOWN_CLIPPED_ENDINGS:
        return True
    # Only flag suspiciously cut 1-2 char non-word fragment when text is jammed right at its char cap
    return (
        len(s) >= max_limit - 1
        and last_tok.isalpha()
        and len(last_tok) <= 2
        and last_tok not in _VALID_SHORT_END_WORDS
    )


def run_story_qa(
    script_data: dict[str, Any],
    source_extract: str,
    *,
    posted_path: Path = POSTED_PATH,
    allow_posted: bool = False,
) -> dict[str, Any]:
    """Run Stage 1 deterministic QA including group count fidelity, unit match, zone sanity & truncation."""
    errors: list[str] = []
    warnings: list[str] = []
    auto_fixes = 0

    required_top = (
        "story_id", "wikipedia_url", "headline_title", "location", "year",
        "crisis_theme", "accent_color", "source_label",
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

    beats = script_data.get("beats") or []
    aftermath = script_data.get("aftermath_beat") or {}
    if not isinstance(beats, list) or not (5 <= len(beats) <= 6):
        errors.append(
            f"Expected 5-6 continuous story beats (incl. dedicated extraction beat), got {len(beats) if isinstance(beats, list) else type(beats).__name__}"
        )
    if not isinstance(aftermath, dict) or not str(aftermath.get("narration") or "").strip():
        errors.append("Missing or empty aftermath_beat.narration")

    total_words = 0
    all_spoken_parts: list[str] = []
    unique_statuses: set[str] = set()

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

            # 1. No Date-Opener Regex Gate on Beat 0
            if idx == 0 and _DATE_OPENER_RE.match(narr):
                errors.append(f"Beat 0 hook opens with a forbidden date/year/time pattern: '{narr[:42]}'")

            # 2. Per-beat dynamic status_label + no mid-word truncation
            st_lbl = str(beat.get("status_label") or "").strip()
            if not st_lbl:
                errors.append(f"Beat {idx} missing status_label")
            else:
                if len(st_lbl) > 26:
                    errors.append(f"Beat {idx} status_label length {len(st_lbl)} > 26")
                if _looks_midword_truncated(st_lbl, max_limit=22):
                    errors.append(f"Beat {idx} status_label appears truncated mid-word: '{st_lbl}'")
                unique_statuses.add(st_lbl.upper())

            # 3. HUD ruler unit whitelist & subject consistency
            hud = beat.get("hud_overlay") or {}
            if isinstance(hud, dict):
                cl = str(hud.get("callout_label") or "")
                if len(cl) > 26:
                    errors.append(f"Beat {idx} callout_label length {len(cl)} > 26")
                if _looks_midword_truncated(cl, max_limit=24):
                    errors.append(f"Beat {idx} callout_label appears truncated mid-word: '{cl}'")
                enabled = bool(hud.get("enabled", True))
                rmode = str(hud.get("ruler_mode") or "none")
                runit = str(hud.get("ruler_unit") or "").strip().upper()
                try:
                    rmax = float(hud.get("ruler_max_value") or 0)
                except (TypeError, ValueError):
                    rmax = 0.0
                if enabled and rmode != "none":
                    if rmax <= 0:
                        errors.append(f"Beat {idx} ruler_max_value must be > 0 (got {hud.get('ruler_max_value')})")
                    if runit not in ALLOWED_RULER_UNITS:
                        errors.append(
                            f"Beat {idx} invalid ruler_unit '{runit}' (allowed: {sorted(ALLOWED_RULER_UNITS)})"
                        )
                    if runit == "MEN" and _CHILD_NOUN_RE.search(narr):
                        errors.append(
                            f"Beat {idx} unit mismatch: narration refers to children/boys but ruler_unit='MEN' (use KIDS or PEOPLE)"
                        )

            # 4. Cutout choreography, zone sanity & group count fidelity
            cutouts = beat.get("cutouts")
            if not isinstance(cutouts, list) or not (2 <= len(cutouts) <= 6):
                errors.append(
                    f"Beat {idx} cutouts must have 2-6 items (got {len(cutouts) if isinstance(cutouts, list) else 0})"
                )
            else:
                has_motion = False
                actor_total_count = 0
                for c_idx, co in enumerate(cutouts):
                    if not isinstance(co, dict):
                        errors.append(f"Beat {idx} cutout {c_idx} is not an object")
                        continue
                    aid = str(co.get("asset_id") or "").strip().lower()
                    role = str(co.get("role") or "")
                    zone = str(co.get("zone") or "")
                    slot = str(co.get("horizontal_slot") or "")
                    form = str(co.get("formation") or "single")
                    verb = str(co.get("motion_verb") or "")
                    cnt = int(co.get("count", 1) or 1)

                    if verb not in MOTION_VERBS:
                        errors.append(f"Beat {idx} cutout {c_idx} invalid motion_verb '{verb}'")
                    elif verb != "static_anchor":
                        has_motion = True
                    if zone not in SEMANTIC_ZONES:
                        errors.append(f"Beat {idx} cutout {c_idx} invalid zone '{zone}'")
                    if slot not in HORIZONTAL_SLOTS:
                        errors.append(f"Beat {idx} cutout {c_idx} invalid horizontal_slot '{slot}'")
                    if form not in FORMATIONS:
                        errors.append(f"Beat {idx} cutout {c_idx} invalid formation '{form}'")

                    # Zone Sanity Check: surface props NEVER inside submerged_passage or cave_floor
                    if (aid in SURFACE_ONLY_ASSETS or role == "surface_prop") and zone in UNDERGROUND_ONLY_ZONES:
                        errors.append(
                            f"Beat {idx} zone sanity failed: surface asset '{aid}' placed in underground zone '{zone}'"
                        )

                    if role in ("victim", "rescuer") or aid in _HUMAN_ACTOR_ASSETS:
                        actor_total_count += max(1, cnt)

                if not has_motion:
                    errors.append(f"Beat {idx} has zero moving cutouts (all static_anchor)")

                # Group Count Fidelity Check
                mentioned_groups = _extract_group_counts(narr)
                if mentioned_groups and actor_total_count <= 1:
                    desc = ", ".join(f"{n} {noun}" for n, noun in mentioned_groups)
                    errors.append(
                        f"Beat {idx} group count fidelity failed: narration mentions ({desc}) "
                        f"but matching actor cutouts have total count={actor_total_count}"
                    )

        if len(beats) >= 4 and len(unique_statuses) < 3:
            errors.append(
                f"Dynamic status gate failed: only {len(unique_statuses)} unique status_label(s) across {len(beats)} beats (need >= 3)"
            )

    if isinstance(aftermath, dict):
        if aftermath.get("narration"):
            am_narr, n_fix = _apply_grammar_fixes(str(aftermath["narration"]))
            aftermath["narration"] = am_narr
            auto_fixes += n_fix
            am_wc = len(am_narr.split())
            total_words += am_wc
            all_spoken_parts.append(am_narr)
            if not (8 <= am_wc <= 34):
                errors.append(f"aftermath_beat narration word count {am_wc} outside [8, 34]")
        am_sum = str(aftermath.get("aftermath_summary") or "").strip()
        if _looks_midword_truncated(am_sum, max_limit=95):
            errors.append(f"aftermath_summary appears truncated mid-word: '{am_sum}'")

    if not (HARD_MIN_WORDS <= total_words <= HARD_MAX_WORDS):
        errors.append(f"Total spoken word count {total_words} outside [{HARD_MIN_WORDS}, {HARD_MAX_WORDS}]")

    full_spoken_low = " ".join(all_spoken_parts).lower()
    for cliche in _BANNED_CLICHES:
        if cliche in full_spoken_low:
            errors.append(f"Banned motivational cliché detected: '{cliche}'")

    headline = str(script_data.get("headline_title") or "")
    if len(headline) > 44:
        errors.append(f"headline_title length {len(headline)} > 44")

    # Fact-grounding against Wikipedia extract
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

    return {
        "stage": "story_qa",
        "passed": len(errors) == 0,
        "word_count": total_words,
        "beat_count": len(beats) if isinstance(beats, list) else 0,
        "unique_statuses": len(unique_statuses),
        "auto_fixes": auto_fixes,
        "errors": errors,
        "warnings": warnings,
    }
