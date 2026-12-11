"""Stage 1 QA: persistent-world schema, hook rules, group fidelity, zone physics, continuity & word-safe text."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from src.rescue.config import (
    AFTERMATH_SUMMARY_MAX_CHARS,
    COUNT_UNITS,
    HARD_MAX_WORDS,
    HARD_MIN_WORDS,
    HEADLINE_MAX_CHARS,
    HUD_SUBTITLE_MAX_CHARS,
    HOOK_LINE_MAX_CHARS,
    HUMAN_ACTOR_ASSETS,
    LAND_VEHICLES,
    MAP_LABEL_MAX_CHARS,
    MAX_MAP_LABELS_PER_BEAT,
    MAX_VISUAL_BEATS,
    MILESTONE_MAX_CHARS,
    MIN_VISUAL_BEATS,
    MOBILIZATION_ASSETS,
    MOTION_VERBS,
    POSTED_PATH,
    SCALE_MAX,
    SCALE_MIN,
    SURFACE_ONLY_ASSETS,
    WORLD_TYPES,
)
from src.rescue.text_utils import NUMBER_WORDS, looks_midword_truncated, numbers_grounded
from src.rescue.world_layout import (
    WORLD_LAYOUTS,
    camera_contains,
    physically_valid_zone,
    resolve_story_continuity,
    zone_kind,
    zone_point,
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

# Spec gate: reject date/time openings in Beat 0 (^(On |In 19|In 20|At \d)) + spelled-out month openers
_DATE_OPENER_RE = re.compile(
    r"^(On\s|In\s+19\d{2}|In\s+20\d{2}|At\s+\d|On\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b)",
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

_FRACTIONAL_COUNT_RE = re.compile(r"\b\d+[.,]\d{1,2}\s*(?:" + "|".join(COUNT_UNITS) + r")\b", re.IGNORECASE)
_LIFE_RAFT_RE = re.compile(r"\blife\s*rafts?\b", re.IGNORECASE)
_SINKING_RE = re.compile(r"\b(sank|sinking|sink|filling with water|taking on water|going under)\b", re.IGNORECASE)
_HULL_LOSS_RE = re.compile(
    r"\b(hull loss|written off|sank|submerged|ditched|ditching|crash|crashed|collapsed|damaged|destroyed|wrecked)\b",
    re.IGNORECASE,
)
_NO_DAMAGE_CLAIM_RE = re.compile(
    r"\b(without significant (?:aircraft|structural) damage|without significant damage to the aircraft|without (?:any )?(?:aircraft|structural )?damage|no (?:aircraft )?damage|undamaged)\b",
    re.IGNORECASE,
)

_GROUP_NUM = r"\d+|" + "|".join(sorted((re.escape(k) for k in NUMBER_WORDS if " " not in k), key=len, reverse=True))
_GROUP_MENTION_RE = re.compile(
    rf"\b({_GROUP_NUM})\s+"
    r"(?:[a-z\-]+\s+){0,2}?"
    r"(boys|children|kids|teens|players|miners|workers|divers|rescuers|passengers|people|survivors|victims|climbers|men)\b",
    re.IGNORECASE,
)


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


def extract_group_counts(narration: str) -> list[tuple[int, str]]:
    """Plural human group mentions like '12 children', 'two divers', 'forty-one workers'."""
    found: list[tuple[int, str]] = []
    for m in _GROUP_MENTION_RE.finditer(narration):
        raw_num = m.group(1).lower()
        noun = m.group(2).lower()
        n = int(raw_num) if raw_num.isdigit() else NUMBER_WORDS.get(raw_num, 0)
        if n >= 2:
            found.append((n, noun))
    return found


def _check_word_safe(label: str, text: str, limit: int, errors: list[str]) -> None:
    s = str(text or "").strip()
    if not s:
        return
    if len(s) > limit:
        errors.append(f"Word-safe text gate: {label} length {len(s)} > {limit}: '{s}'")
    if looks_midword_truncated(s, max_limit=limit):
        errors.append(f"Word-safe text gate: {label} appears truncated mid-word: '{s}'")


def run_story_qa(
    script_data: dict[str, Any],
    source_extract: str,
    *,
    posted_path: Path = POSTED_PATH,
    allow_posted: bool = False,
) -> dict[str, Any]:
    """Run Stage 1 deterministic QA on a persistent-world script (mutates only grammar auto-fixes)."""
    errors: list[str] = []
    warnings: list[str] = []
    auto_fixes = 0

    required_top = (
        "story_id", "wikipedia_url", "headline_title", "location", "year", "crisis_theme", "accent_color",
        "source_label", "world_type", "hud_subtitle", "entities", "beats", "aftermath_beat", "publish_meta",
    )
    for field in required_top:
        val = script_data.get(field)
        if val is None or (isinstance(val, str | list) and not val):
            errors.append(f"Missing or empty required field: {field}")

    story_id = str(script_data.get("story_id") or "").strip()
    if not allow_posted and story_id and story_id.lower() in _load_posted_set(posted_path):
        errors.append(f"Duplicate story_id already present in {posted_path.name}: {story_id}")

    world = str(script_data.get("world_type") or "")
    if world not in WORLD_TYPES:
        errors.append(f"Invalid world_type '{world}' (allowed: {list(WORLD_TYPES)})")
        world = ""
    arena = str(script_data.get("world_arena") or "")
    if not arena:
        errors.append("Arena lock failed: missing root-level world_arena")
    elif arena != world:
        errors.append(f"Arena lock failed: world_arena '{arena}' != world_type '{world}'")
    for b_idx, beat in enumerate(script_data.get("beats") or []):
        if not isinstance(beat, dict):
            continue
        for key in ("stage_backdrop", "world_arena", "world_type"):
            if beat.get(key) and str(beat.get(key)) != world:
                errors.append(
                    f"Arena lock failed: beat {b_idx} overrides {key}='{beat.get(key)}' (episode arena is '{world}')"
                )

    # Discrete count units are always whole numbers (never "1.5 PEOPLE")
    aftermath_d = script_data.get("aftermath_beat") if isinstance(script_data.get("aftermath_beat"), dict) else {}
    on_screen = [str(script_data.get("hud_subtitle") or ""), str(script_data.get("headline_title") or ""),
                 str(aftermath_d.get("stat_badge") or ""), str(aftermath_d.get("aftermath_summary") or "")]
    for beat in script_data.get("beats") or []:
        if isinstance(beat, dict):
            on_screen.append(str(beat.get("milestone") or ""))
            on_screen.extend(str(lab.get("text") or "") for lab in beat.get("map_labels") or [] if isinstance(lab, dict))
    for text in on_screen:
        m = _FRACTIONAL_COUNT_RE.search(text)
        if m:
            errors.append(f"Integer count-unit gate failed: '{m.group(0)}' must be a whole number in '{text}'")

    entities = [e for e in (script_data.get("entities") or []) if isinstance(e, dict)]
    ent_by_id = {str(e.get("id")): e for e in entities}
    for ent in entities:
        sc = float(ent.get("scale", 1.0) or 1.0)
        if not (SCALE_MIN <= sc <= SCALE_MAX):
            errors.append(
                f"Real-world scale gate failed: entity '{ent.get('id')}' scale {sc} outside [{SCALE_MIN}, {SCALE_MAX}]"
            )
    beats = script_data.get("beats") or []
    aftermath = script_data.get("aftermath_beat") or {}
    if not isinstance(beats, list) or not (MIN_VISUAL_BEATS <= len(beats) <= MAX_VISUAL_BEATS):
        errors.append(
            f"Expected {MIN_VISUAL_BEATS}-{MAX_VISUAL_BEATS} visual beats, got {len(beats) if isinstance(beats, list) else 0}"
        )
    if not isinstance(aftermath, dict) or not str(aftermath.get("narration") or "").strip():
        errors.append("Missing or empty aftermath_beat.narration")

    # Resolve continuity on a copy (QA never silently rewrites positions)
    resolved_script = copy.deepcopy(script_data)
    per_beat_states = resolve_story_continuity(resolved_script) if entities and isinstance(beats, list) else []

    total_words = 0
    spoken_parts: list[str] = []
    anchors = WORLD_LAYOUTS[world]["anchors"] if world else {}
    zones = WORLD_LAYOUTS[world]["zones"] if world else {}
    fact_corpus = f"{source_extract} " + " ".join(str(b.get("narration") or "") for b in beats if isinstance(b, dict))

    for idx, beat in enumerate(beats if isinstance(beats, list) else []):
        if not isinstance(beat, dict):
            errors.append(f"Beat {idx} is not an object")
            continue
        narr, n_fix = _apply_grammar_fixes(str(beat.get("narration") or ""))
        beat["narration"] = narr
        auto_fixes += n_fix
        wc = len(narr.split())
        total_words += wc
        spoken_parts.append(narr)
        if not (10 <= wc <= 34):
            errors.append(f"Beat {idx} narration word count {wc} outside [10, 34]")

        # 1. Hook gate: never open on a date/time
        if idx == 0 and _DATE_OPENER_RE.match(narr):
            errors.append(f"Beat 0 hook opens with a forbidden date/year/time pattern: '{narr[:42]}'")

        # 2. Minimal HUD text: milestone chip + map labels (word-safe, verified numbers, valid anchors)
        ms = str(beat.get("milestone") or "").strip()
        _check_word_safe(f"Beat {idx} milestone", ms, MILESTONE_MAX_CHARS, errors)
        if ms and not numbers_grounded(ms, fact_corpus):
            errors.append(f"Beat {idx} milestone '{ms}' contains a number not grounded in the source facts")
        labels = beat.get("map_labels") or []
        if len(labels) > MAX_MAP_LABELS_PER_BEAT:
            errors.append(f"Beat {idx} has {len(labels)} map labels (max {MAX_MAP_LABELS_PER_BEAT})")
        for lab in labels:
            if not isinstance(lab, dict):
                continue
            if anchors and str(lab.get("anchor")) not in anchors:
                errors.append(f"Beat {idx} map label anchor '{lab.get('anchor')}' not in world '{world}'")
            _check_word_safe(f"Beat {idx} map label", str(lab.get("text") or ""), MAP_LABEL_MAX_CHARS, errors)

        # 3. Zone physics + motion verbs on the explicit states
        has_motion = False
        for st in beat.get("entity_states") or []:
            if not isinstance(st, dict):
                continue
            eid = str(st.get("entity_id") or "")
            ent = ent_by_id.get(eid)
            if ent is None:
                errors.append(f"Beat {idx} references unknown entity '{eid}'")
                continue
            motion = str(st.get("motion") or "idle_breathe")
            if motion not in MOTION_VERBS:
                errors.append(f"Beat {idx} entity '{eid}' invalid motion '{motion}'")
            if not st.get("visible", True):
                continue
            if st.get("from_zone") or motion not in ("static_anchor", "idle_breathe"):
                has_motion = True
            zone = str(st.get("zone") or "")
            aid = str(ent.get("asset_id") or "").lower()
            if world and zone not in zones:
                errors.append(f"Beat {idx} entity '{eid}' invalid zone '{zone}' for world '{world}'")
                continue
            if world and not physically_valid_zone(world, aid, zone):
                kind = zone_kind(world, zone)
                if aid in ("diver_swimming", "diver_guiding_survivor", "child_swimming_guided"):
                    errors.append(f"Beat {idx} zone physics failed: {aid} (diver) placed on surface ground zone '{zone}'")
                elif aid in LAND_VEHICLES and kind in ("water_surface", "underwater"):
                    errors.append(
                        f"Water/shore physics gate failed: land vehicle '{aid}' placed on {kind} zone '{zone}' without shore_pier"
                    )
                elif aid in SURFACE_ONLY_ASSETS:
                    errors.append(
                        f"Beat {idx} zone physics failed: surface asset '{aid}' placed in {kind} zone '{zone}'"
                    )
                else:
                    errors.append(f"Beat {idx} zone physics failed: '{aid}' cannot occupy {kind} zone '{zone}'")
        env = beat.get("environment") or {}
        if abs(float(env.get("water_level_end", 0) or 0) - float(env.get("water_level_start", 0) or 0)) > 0.04:
            has_motion = True
        if abs(float(env.get("vessel_sink_end", 0) or 0) - float(env.get("vessel_sink_start", 0) or 0)) > 0.04:
            has_motion = True
        if env.get("rubble_collapsed") or env.get("breach_open"):
            has_motion = has_motion or idx > 0
        if not has_motion:
            errors.append(f"Beat {idx} has zero on-screen motion (no travel, motion verb or environment change)")

        # 3b. Narration-to-prop fidelity gate (life raft + sinking hull)
        if _LIFE_RAFT_RE.search(narr) and idx < len(per_beat_states):
            has_raft = any(
                st.get("visible") and str(ent_by_id.get(eid, {}).get("asset_id") or "") in ("life_raft", "life_raft_orange")
                for eid, st in per_beat_states[idx].items()
            )
            if not has_raft:
                errors.append(
                    f"Narration-to-prop fidelity failed: Beat {idx} mentions life raft(s) but no life_raft entity is visible"
                )
        if world == "water_aviation" and _SINKING_RE.search(narr):
            s0 = float(env.get("vessel_sink_start", 0.0) or 0.0)
            s1 = float(env.get("vessel_sink_end", 0.0) or 0.0)
            if s1 <= s0:
                errors.append(
                    f"Narration-to-prop fidelity failed: Beat {idx} mentions sinking but vessel_sink_end ({s1}) <= vessel_sink_start ({s0})"
                )

        # 4. Group count fidelity against the entities VISIBLE in this beat (after persistence)
        groups = extract_group_counts(narr)
        if groups and idx < len(per_beat_states):
            visible_humans = 0
            for eid, st in per_beat_states[idx].items():
                ent = ent_by_id.get(eid, {})
                if st.get("visible") and (
                    str(ent.get("asset_id") or "") in HUMAN_ACTOR_ASSETS or ent.get("role") in ("victim", "rescuer")
                ):
                    visible_humans += int(ent.get("count", 1) or 1)
            biggest = max(n for n, _ in groups)
            desc = ", ".join(f"{n} {noun}" for n, noun in groups)
            if visible_humans < 2:
                errors.append(
                    f"Beat {idx} group count fidelity failed: narration mentions ({desc}) but visible human entities total {visible_humans}"
                )
            elif biggest >= 10 and visible_humans < 8:
                errors.append(
                    f"Beat {idx} group count fidelity failed: narration mentions ({desc}) but only {visible_humans} figures are visible (need >= 8)"
                )

    # 5. Entity continuity: at least one primary survivor persists across >= 3 visual beats
    survivor_ids = [eid for eid, e in ent_by_id.items() if e.get("role") == "victim"]
    if per_beat_states:
        best = 0
        for eid in survivor_ids:
            best = max(best, sum(1 for bs in per_beat_states if bs.get(eid, {}).get("visible")))
        if best < 3:
            errors.append(
                f"Entity continuity failed: no survivor entity stays visible across >= 3 beats (best={best})"
            )
    if not survivor_ids:
        errors.append("Entity continuity failed: no entity with role 'victim' declared")

    # 5b. Living surface: arenas with a surface layer need >= 1 mobilization beat with >= 2 vehicles/base props
    has_surface = bool(world) and any(z["kind"] in ("surface", "water_surface") for z in zones.values())
    if has_surface and per_beat_states:
        best_mob = 0
        for bs in per_beat_states:
            n = sum(1 for eid, st in bs.items()
                    if st.get("visible") and str(ent_by_id.get(eid, {}).get("asset_id") or "") in MOBILIZATION_ASSETS)
            best_mob = max(best_mob, n)
        if best_mob < 2:
            errors.append(
                f"Living surface gate failed: no beat shows >= 2 rescue vehicles / base props (best={best_mob})"
            )

    # 5c. No empty visual beats: something visible must sit inside every beat's camera viewport
    if world and per_beat_states:
        for idx, (beat, bs) in enumerate(zip(beats, per_beat_states, strict=False)):
            cam = beat.get("camera") if isinstance(beat, dict) else None
            if not isinstance(cam, dict) or "x" not in cam or "y" not in cam:
                continue
            in_view = 0
            for st in bs.values():
                if not st.get("visible"):
                    continue
                for z in (st.get("zone"), st.get("from_zone")):
                    if z and z in zones and camera_contains(cam, zone_point(world, z), margin=-120.0):
                        in_view += 1
                        break
            if in_view == 0:
                errors.append(f"Empty visual beat {idx}: zero actors, vehicles or props inside the camera viewport")

    # 5d. Cold-open hook overlay: complete words, short, grounded numbers
    hook_lines = script_data.get("hook_overlay") or []
    if isinstance(hook_lines, list):
        for ln in hook_lines[:2]:
            _check_word_safe("hook_overlay", str(ln or ""), HOOK_LINE_MAX_CHARS, errors)
            if not numbers_grounded(str(ln or ""), fact_corpus):
                errors.append(f"hook_overlay '{ln}' contains a number not grounded in the source facts")

    # 6. Aftermath + global text gates
    if isinstance(aftermath, dict):
        if aftermath.get("narration"):
            am_narr, n_fix = _apply_grammar_fixes(str(aftermath["narration"]))
            aftermath["narration"] = am_narr
            auto_fixes += n_fix
            am_wc = len(am_narr.split())
            total_words += am_wc
            spoken_parts.append(am_narr)
            if not (8 <= am_wc <= 34):
                errors.append(f"aftermath_beat narration word count {am_wc} outside [8, 34]")
        _check_word_safe("aftermath_summary", str(aftermath.get("aftermath_summary") or ""), AFTERMATH_SUMMARY_MAX_CHARS, errors)
        _check_word_safe("stat_badge", str(aftermath.get("stat_badge") or ""), 32, errors)
        # 6b. Outro fact-check gate: reject contradictory no-damage claims when Wikipedia mentions hull loss / sinking
        if _HULL_LOSS_RE.search(str(source_extract or "")):
            for field in ("aftermath_summary", "narration"):
                m = _NO_DAMAGE_CLAIM_RE.search(str(aftermath.get(field) or ""))
                if m:
                    errors.append(
                        f"Outro fact-check gate failed: {field} claims '{m.group(0)}' contradicting source extract"
                    )

    _check_word_safe("headline_title", str(script_data.get("headline_title") or ""), HEADLINE_MAX_CHARS + 2, errors)
    _check_word_safe("hud_subtitle", str(script_data.get("hud_subtitle") or ""), HUD_SUBTITLE_MAX_CHARS, errors)

    if not (HARD_MIN_WORDS <= total_words <= HARD_MAX_WORDS):
        errors.append(f"Total spoken word count {total_words} outside [{HARD_MIN_WORDS}, {HARD_MAX_WORDS}]")

    full_spoken_low = " ".join(spoken_parts).lower()
    for cliche in _BANNED_CLICHES:
        if cliche in full_spoken_low:
            errors.append(f"Banned motivational cliché detected: '{cliche}'")

    # 7. Fact-grounding against the Wikipedia extract
    extract_low = str(source_extract or "").lower()
    year = str(script_data.get("year") or "").strip()
    if not re.fullmatch(r"\d{4}", year):
        errors.append(f"Invalid 4-digit year: '{year}'")
    elif extract_low and year not in extract_low:
        errors.append(f"Fact-grounding failed: year '{year}' not found in Wikipedia extract")
    grounding_tokens = _extract_proper_tokens(str(script_data.get("location") or "")) + _extract_proper_tokens(
        str(aftermath.get("hero_or_event_name") or "") if isinstance(aftermath, dict) else ""
    )
    if extract_low and grounding_tokens and not any(t.lower() in extract_low for t in grounding_tokens):
        errors.append(
            f"Fact-grounding failed: none of {grounding_tokens[:6]} from location/hero found in Wikipedia extract"
        )

    return {
        "stage": "story_qa",
        "passed": len(errors) == 0,
        "word_count": total_words,
        "beat_count": len(beats) if isinstance(beats, list) else 0,
        "world_type": world,
        "auto_fixes": auto_fixes,
        "errors": errors,
        "warnings": warnings,
    }
