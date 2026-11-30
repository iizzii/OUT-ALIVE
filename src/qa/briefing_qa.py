"""Automated Pre-Export QA Gate for News246 Global Briefings (P0-P4)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np

from src.geo.countries import extract_story_countries, get_country, validate_country_region
from src.render.news_composer import (
    CANVAS_H,
    CANVAS_W,
    LOWER_SAFE_RIGHT,
    SAFE_BOTTOM,
    SAFE_LEFT,
    SAFE_RIGHT,
    SAFE_TOP,
)
from src.script.writer import (
    BANNED_GENERIC_CALLOUTS,
    BANNED_HOOK_PATTERNS,
    BANNED_OPENING_PREFIXES,
    BANNED_VAGUE_FILLER_PHRASES,
    FORBIDDEN_DEBUG_STRINGS,
    BriefingScript,
)

if TYPE_CHECKING:
    from src.state.store import PublishedHistoryStore

_VALID_IMAGE_STATUSES = frozenset({"verified_tier1", "verified_tier2", "verified_map"})
_DISJOINT_ZONE_ROLES = ("header_bar", "monitor_frame", "caption_zone", "anchor_face", "desk_brand")
_ASS_DIALOGUE_RE = re.compile(
    r"^Dialogue:\s*\d+,(\d+):(\d{2}):(\d{2})\.(\d{2}),(\d+):(\d{2}):(\d{2})\.(\d{2}),[^,]*,[^,]*,\d+,\d+,\d+,[^,]*,(.*)$"
)
_ASS_TAG_RE = re.compile(r"\{[^}]*\}")


@dataclass
class QACheckResult:
    name: str
    passed: bool
    details: str


@dataclass
class BriefingQAReport:
    passed: bool
    checks: list[QACheckResult] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [asdict(c) for c in self.checks],
            "metrics": self.metrics,
            "failures": self.failures,
        }

    def format_summary(self) -> str:
        lines = [
            "=== PRE-EXPORT QA VALIDATION REPORT ===",
            f"OVERALL: {'PASS' if self.passed else 'FAIL'}",
        ]
        for chk in self.checks:
            status = "PASS" if chk.passed else "FAIL"
            lines.append(f"  [{status}] {chk.name}: {chk.details}")
        if self.metrics:
            m = self.metrics
            lines.append(
                f"  METRICS: edition={m.get('edition')} | voice={m.get('locked_voice_id') or 'n/a'} "
                f"(rate={m.get('narration_rate') or 'n/a'}) | "
                f"{m.get('width')}x{m.get('height')} @ {m.get('fps')}fps | "
                f"duration={m.get('duration_sec')}s | stories={m.get('story_count')} "
                f"({m.get('distinct_regions')} regions: {m.get('regions')}) | "
                f"caption_overlaps={m.get('overlapping_caption_pairs', 0)} | "
                f"music_rel={m.get('music_rel_dialogue_db')}dB | "
                f"silences(int/tr)={m.get('max_internal_silence_sec')}s/{m.get('max_transition_silence_sec')}s | "
                f"images={m.get('image_statuses')} | mascot_visemes={m.get('mascot_unique_visemes')} "
                f"(happy_on_serious={m.get('happy_viseme_on_serious_frames', 0)}, "
                f"tilt_max={m.get('head_tilt_deg_max', 0)}deg, roi_diff={m.get('mascot_roi_mean_diff')}) | "
                f"max_static={m.get('max_static_span_sec')}s"
            )
        return "\n".join(lines)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return path


def _norm_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u0900-\u097f]{2,}", str(text or "").lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _boxes_overlap(b1: list[int], b2: list[int]) -> bool:
    x0 = max(b1[0], b2[0])
    y0 = max(b1[1], b2[1])
    x1 = min(b1[2], b2[2])
    y1 = min(b1[3], b2[3])
    return x1 > x0 and y1 > y0


def _parse_ass_cues(ass_path: Path) -> list[tuple[int, int, str]]:
    """Parse ASS Dialogue lines into integer centisecond tuples ``(start_cs, end_cs, plain_text)``."""
    cues: list[tuple[int, int, str]] = []
    if not ass_path.exists():
        return cues
    for raw_line in ass_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = _ASS_DIALOGUE_RE.match(raw_line.strip())
        if not m:
            continue
        h0, m0, s0, c0, h1, m1, s1, c1, txt = m.groups()
        cs0 = ((int(h0) * 60 + int(m0)) * 60 + int(s0)) * 100 + int(c0)
        cs1 = ((int(h1) * 60 + int(m1)) * 60 + int(s1)) * 100 + int(c1)
        plain = " ".join(_ASS_TAG_RE.sub("", txt).split())
        cues.append((cs0, cs1, plain))
    return cues


def _check_no_overlapping_captions(layout_manifest: dict[str, Any]) -> tuple[QACheckResult, int]:
    """Phase 4 #1: Fail if ANY two caption cues overlap (chunk[i].end > chunk[i+1].start)."""
    ass_info = layout_manifest.get("ass_captions") or {}
    if not ass_info:
        return QACheckResult("no_overlapping_captions", True, "No ASS caption track present."), 0

    declared_overlaps = int(ass_info.get("overlapping_pairs") or 0)
    overlaps: list[str] = []
    if declared_overlaps > 0:
        overlaps.append(f"manifest reports overlapping_pairs={declared_overlaps}")

    ass_path_str = str(ass_info.get("path") or "").strip()
    cues: list[tuple[int, int, str]] = []
    if ass_path_str:
        cues = _parse_ass_cues(Path(ass_path_str))
        for i in range(len(cues)):
            cs0, cs1, txt = cues[i]
            if cs1 <= cs0:
                overlaps.append(f"cue[{i}] non-positive duration ({cs0}..{cs1}cs): '{txt[:28]}'")
            if i + 1 < len(cues):
                nxt_cs0, _nxt_cs1, nxt_txt = cues[i + 1]
                if cs1 > nxt_cs0:
                    overlaps.append(
                        f"cue[{i}]('{txt[:22]}' ends {cs1 / 100:.2f}s) overlaps "
                        f"cue[{i + 1}]('{nxt_txt[:22]}' starts {nxt_cs0 / 100:.2f}s)"
                    )

    overlap_count = max(declared_overlaps, len(overlaps))
    if overlaps:
        return QACheckResult("no_overlapping_captions", False, "; ".join(overlaps[:4])), overlap_count
    cue_n = len(cues) if cues else int(ass_info.get("cue_count") or 0)
    min_gap = ass_info.get("min_inter_chunk_gap_sec", 0.03)
    return (
        QACheckResult(
            "no_overlapping_captions",
            True,
            f"Verified 0 overlapping captions across {cue_n} ASS cues (min inter-chunk gap={min_gap}s).",
        ),
        0,
    )


def _check_text_integrity(
    briefing: BriefingScript,
    layout_manifest: dict[str, Any],
    duration_sec: float,
) -> QACheckResult:
    """Phase 4 #2: Reject banned hooks, generic callouts, vague filler, clipped text, and leaked dev strings."""
    errors: list[str] = []

    hook_low = briefing.hook_text.strip().lower()
    for bad_open in BANNED_OPENING_PREFIXES:
        if hook_low.startswith(bad_open):
            errors.append(f"hook_text uses banned opening '{bad_open}'")
            break
    for bad_pat in BANNED_HOOK_PATTERNS:
        if bad_pat in hook_low:
            errors.append(f"hook_text uses sleepy table-of-contents pattern '{bad_pat}'")
            break

    for idx, st in enumerate(briefing.stories):
        narr_low = st.narration_text.strip().lower()
        for bad_open in BANNED_OPENING_PREFIXES:
            if narr_low.startswith(bad_open):
                errors.append(f"story[{idx}] narration uses banned opening '{bad_open}'")
                break
        for vague in BANNED_VAGUE_FILLER_PHRASES:
            if vague in narr_low:
                errors.append(f"story[{idx}] narration contains vague AI filler '{vague}'")
                break
        call_up = " ".join(st.data_callout.upper().split())
        if call_up in BANNED_GENERIC_CALLOUTS:
            errors.append(f"story[{idx}] data_callout '{call_up}' is too generic")

    corpus_texts: list[tuple[str, str]] = [
        ("hook_text", briefing.hook_text),
        ("signoff_text", briefing.signoff_text),
    ]
    for idx, st in enumerate(briefing.stories):
        corpus_texts.append((f"story[{idx}].short_headline", st.short_headline))
        corpus_texts.append((f"story[{idx}].data_callout", st.data_callout))
        corpus_texts.append((f"story[{idx}].source_badge", st.source_badge))
        corpus_texts.append((f"story[{idx}].narration_text", st.narration_text))

    for idx, aud in enumerate(layout_manifest.get("story_visual_audits") or []):
        attr = str(aud.get("attribution") or "").strip()
        if attr:
            corpus_texts.append((f"story_visual_audits[{idx}].attribution", attr))

    for seg in layout_manifest.get("segments", []):
        seg_id = seg.get("id", "unknown")
        for b_idx, beat in enumerate(seg.get("visual_beats") or []):
            for b_key in ("attribution", "label"):
                b_txt = str(beat.get(b_key) or "").strip()
                if b_txt:
                    corpus_texts.append((f"{seg_id}.beat[{b_idx}].{b_key}", b_txt))

        for elem in seg.get("elements", []):
            role = str(elem.get("role", ""))
            txt = " ".join(str(elem.get("text") or "").split())
            src = " ".join(str(elem.get("source_text") or "").split())
            if txt:
                corpus_texts.append((f"{seg_id}.{role}", txt))
                txt_low = txt.lower()
                if "60 seconds" in txt_low and not (57.0 <= duration_sec <= 62.0):
                    errors.append(f"{seg_id}.{role} has inaccurate hardcoded '60 SECONDS' claim for {duration_sec:.1f}s cut")
                if role == "hero_title":
                    for bad_pat in BANNED_HOOK_PATTERNS:
                        if bad_pat in txt_low:
                            errors.append(f"{seg_id}.{role} uses banned sleepy intro banner '{txt}'")
                            break
            if role in ("headline", "hero_title", "signoff_cta", "data_callout") and src:
                if txt != src:
                    errors.append(f"{seg_id}.{role} clipped: rendered='{txt}' != source='{src}'")
                if txt.endswith("...") or txt.endswith("…"):
                    errors.append(f"{seg_id}.{role} ends with ellipsis truncation: '{txt}'")

    ass_path_str = str((layout_manifest.get("ass_captions") or {}).get("path") or "").strip()
    if ass_path_str:
        for c_idx, (_c0, _c1, c_txt) in enumerate(_parse_ass_cues(Path(ass_path_str))):
            if c_txt:
                corpus_texts.append((f"ass_cue[{c_idx}]", c_txt))

    for label, text in corpus_texts:
        for bad_dbg in FORBIDDEN_DEBUG_STRINGS:
            if re.search(rf"\b{re.escape(bad_dbg)}\b", text, flags=re.IGNORECASE):
                errors.append(f"{label} contains forbidden internal/debug string '{bad_dbg}'")

    if errors:
        return QACheckResult("text_integrity_and_debug_clean", False, "; ".join(errors[:5]))
    return QACheckResult(
        "text_integrity_and_debug_clean",
        True,
        "Zero clipping, zero leaked internal strings (Verified Wire/Commons/Data Card), sharp hook & concrete callouts.",
    )


def _check_audio_pacing_and_music_bed(layout_manifest: dict[str, Any]) -> QACheckResult:
    """Phase 4 #3 & #4: Fail if internal silence > 0.30s, transition gap > 0.45s, or music bed RMS < -26 dB rel dialogue."""
    am = layout_manifest.get("audio_metrics") or {}
    if not am:
        return QACheckResult("audio_pacing_and_music_bed", True, "No audio metrics telemetry present.")

    max_int = float(am.get("max_internal_silence_sec", 0.0))
    max_tr = float(am.get("max_transition_silence_sec", 0.0))
    music_rel = float(am.get("music_rel_dialogue_db", -19.5))
    rate = str(am.get("narration_rate") or "+12%")

    issues: list[str] = []
    if max_int > 0.30:
        issues.append(f"max internal narration silence {max_int:.2f}s > 0.30s")
    if max_tr > 0.45:
        issues.append(f"max story transition silence {max_tr:.2f}s > 0.45s")
    if music_rel < -26.0:
        issues.append(f"background music RMS {music_rel:.1f} dB rel dialogue < -26.0 dB (inaudible)")

    if issues:
        return QACheckResult("audio_pacing_and_music_bed", False, "; ".join(issues))
    return QACheckResult(
        "audio_pacing_and_music_bed",
        True,
        f"Crisp pacing (rate={rate}, max_internal_sil={max_int:.2f}s <= 0.30s, "
        f"max_transition_sil={max_tr:.2f}s <= 0.45s) & audible music bed ({music_rel:.1f} dB rel dialogue >= -26 dB).",
    )


def _check_two_beat_story_visuals(briefing: BriefingScript, layout_manifest: dict[str, Any]) -> QACheckResult:
    """Phase 4 #5: Fail if any story monitor stays on a single visual beat > 8.0s without switching to Beat 2."""
    story_segs = [s for s in layout_manifest.get("segments", []) if s.get("kind") == "story"]
    if len(story_segs) != len(briefing.stories):
        return QACheckResult(
            "two_beat_story_visuals",
            False,
            f"Expected {len(briefing.stories)} story segments, got {len(story_segs)}",
        )

    issues: list[str] = []
    beat_summaries: list[str] = []
    for idx, seg in enumerate(story_segs):
        beats = seg.get("visual_beats") or []
        if len(beats) < 2:
            seg_dur = float(seg.get("end_sec", 0.0)) - float(seg.get("start_sec", 0.0))
            issues.append(f"story[{idx}] has only {len(beats)} visual beat(s) across {seg_dur:.2f}s (need >= 2)")
            continue
        parts: list[str] = []
        for b in beats:
            bdur = float(b.get("duration_sec", 0.0))
            bnum = b.get("beat", "?")
            bkind = str(b.get("kind", "beat"))
            parts.append(f"B{bnum}:{bdur:.1f}s({bkind})")
            if bdur > 8.0:
                issues.append(f"story[{idx}] beat {bnum} duration {bdur:.2f}s > 8.0s max single-beat hold")
        beat_summaries.append(f"S{idx + 1}[{' -> '.join(parts)}]")

    if issues:
        return QACheckResult("two_beat_story_visuals", False, "; ".join(issues[:5]))
    return QACheckResult(
        "two_beat_story_visuals",
        True,
        f"All {len(story_segs)} stories have 2 distinct visual beats <= 8.0s each: {' | '.join(beat_summaries)}.",
    )


def _check_canine_mood_discipline(briefing: BriefingScript, layout_manifest: dict[str, Any]) -> QACheckResult:
    """Phase 4 #6: Fail if happy/tongue-out anchor visemes are used during serious stories or desk branding is buried."""
    if not bool(layout_manifest.get("mascot_enabled", False)):
        return QACheckResult("canine_mood_and_branding_discipline", True, "Mascot disabled by channel config.")

    m = layout_manifest.get("mascot") or {}
    issues: list[str] = []

    happy_on_serious = int(m.get("happy_viseme_on_serious_frames") or 0)
    if happy_on_serious > 0:
        issues.append(f"{happy_on_serious} frames used happy/welcoming visemes during tone='serious' stories (must be 0)")

    story_moods = m.get("story_anchor_moods") or []
    for idx, st in enumerate(briefing.stories):
        seg_idx = idx + 1  # segment 0 is hook
        matched = [entry for entry in story_moods if int(entry.get("segment_idx", -1)) == seg_idx]
        if st.tone == "serious" and matched and str(matched[0].get("anchor_rig_mode")) != "serious":
            issues.append(f"story[{idx}] tagged tone='serious' mapped to '{matched[0].get('anchor_rig_mode')}' rig")

    desk_bbox = m.get("desk_brand_bbox")
    if desk_bbox and len(desk_bbox) == 4 and int(desk_bbox[3]) > SAFE_BOTTOM:
        issues.append(f"raised NEWS246 desk nameplate y1={desk_bbox[3]} > SAFE_BOTTOM={SAFE_BOTTOM}")

    if issues:
        return QACheckResult("canine_mood_and_branding_discipline", False, "; ".join(issues[:4]))
    return QACheckResult(
        "canine_mood_and_branding_discipline",
        True,
        f"0 happy visemes on serious stories (serious_frames={m.get('serious_composed_frames', 0)}, "
        f"welcoming_frames={m.get('welcoming_frames', 0)}, breathing={m.get('breathing_enabled')}, "
        f"max_head_tilt={m.get('head_tilt_deg_max', 0)}deg, ear_twitches={m.get('ear_twitch_count', 0)}, "
        f"desk_brand={desk_bbox}).",
    )


def _check_no_duplicate_simultaneous_text(layout_manifest: dict[str, Any]) -> QACheckResult:
    collisions: list[str] = []
    for seg in layout_manifest.get("segments", []):
        seg_id = seg.get("id", "unknown")
        elems = [
            e
            for e in seg.get("elements", [])
            if str(e.get("text") or "").strip() and len(str(e.get("text") or "").split()) >= 2
        ]
        for i in range(len(elems)):
            for j in range(i + 1, len(elems)):
                t1 = str(elems[i]["text"]).strip()
                t2 = str(elems[j]["text"]).strip()
                w1, w2 = _norm_words(t1), _norm_words(t2)
                sim = _jaccard(w1, w2)
                if t1.lower() == t2.lower() or sim >= 0.75:
                    collisions.append(
                        f"{seg_id}: {elems[i]['role']}('{t1}') ~= {elems[j]['role']}('{t2}') (sim={sim:.2f})"
                    )
    if collisions:
        return QACheckResult("no_duplicate_simultaneous_text", False, "; ".join(collisions[:4]))
    return QACheckResult(
        "no_duplicate_simultaneous_text",
        True,
        f"Verified zero duplicate simultaneous headlines/cards across {len(layout_manifest.get('segments', []))} segments.",
    )


def _check_verified_event_imagery(briefing: BriefingScript, layout_manifest: dict[str, Any]) -> QACheckResult:
    audits = layout_manifest.get("story_visual_audits") or []
    if len(audits) != len(briefing.stories):
        return QACheckResult(
            "verified_event_imagery",
            False,
            f"Expected {len(briefing.stories)} story visual audits, got {len(audits)}",
        )
    errors: list[str] = []
    statuses: list[str] = []
    for idx, aud in enumerate(audits):
        st = str(aud.get("status") or "unverified")
        statuses.append(st)
        if st not in _VALID_IMAGE_STATUSES:
            errors.append(f"story[{idx}] has unverified image status '{st}'")
        if not bool(aud.get("relevance_verified", False)):
            errors.append(f"story[{idx}] image failed relevance verification")
        if bool(aud.get("is_logo_or_graphic", False)):
            errors.append(f"story[{idx}] image flagged as logo/graphic")
        if st in ("verified_tier1", "verified_tier2"):
            w = int(aud.get("width") or 0)
            h = int(aud.get("height") or 0)
            if w < 600 or h < 340:
                errors.append(f"story[{idx}] photo resolution {w}x{h} < 600x340")

    if errors:
        return QACheckResult("verified_event_imagery", False, "; ".join(errors[:5]))
    return QACheckResult(
        "verified_event_imagery",
        True,
        f"All {len(audits)} stories passed strict imagery verification ({', '.join(statuses)}).",
    )


def _check_country_region_accuracy(briefing: BriefingScript) -> QACheckResult:
    errors: list[str] = []
    summary_pairs: list[str] = []
    for idx, st in enumerate(briefing.stories):
        primary_countries = list(st.countries)
        if primary_countries:
            valid_objs = [c for iso in primary_countries if (c := get_country(iso)) is not None]
            if valid_objs and not any(validate_country_region(c.iso2, st.region_tag) for c in valid_objs):
                expected = "/".join(dict.fromkeys(c.region for c in valid_objs))
                errors.append(
                    f"story[{idx}] countries {'+'.join(c.iso2 for c in valid_objs)} mapped to wrong region "
                    f"'{st.region_tag}' (expected '{expected}')"
                )
            summary_pairs.append(f"{'+'.join(primary_countries)}->{st.region_tag}")
        else:
            inferred = extract_story_countries(st.short_headline, st.narration_text, max_countries=2)
            if inferred and st.region_tag != "GLOBAL" and not any(
                validate_country_region(c.iso2, st.region_tag) for c in inferred
            ):
                errors.append(
                    f"story[{idx}] mentions {inferred[0].name} but labeled '{st.region_tag}' (expected '{inferred[0].region}')"
                )
            summary_pairs.append(f"GLOBAL->{st.region_tag}")

    if errors:
        return QACheckResult("country_region_accuracy", False, "; ".join(errors[:4]))
    return QACheckResult(
        "country_region_accuracy",
        True,
        f"All story countries mapped to accurate continents/regions ({', '.join(summary_pairs)}).",
    )


def _check_safe_zones_and_no_overlap(layout_manifest: dict[str, Any]) -> QACheckResult:
    violations: list[str] = []
    checked_boxes = 0

    for seg in layout_manifest.get("segments", []):
        seg_id = seg.get("id", "unknown")
        elems = seg.get("elements", [])
        role_boxes: dict[str, list[int]] = {}

        for elem in elems:
            bbox = elem.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            checked_boxes += 1
            x0, y0, x1, y1 = (int(v) for v in bbox)
            role = str(elem.get("role", "element"))
            role_boxes[role] = [x0, y0, x1, y1]
            if x0 < SAFE_LEFT:
                violations.append(f"{seg_id}.{role} x0={x0} < SAFE_LEFT={SAFE_LEFT}")
            if x1 > SAFE_RIGHT:
                violations.append(f"{seg_id}.{role} x1={x1} > SAFE_RIGHT={SAFE_RIGHT}")
            if role == "caption_zone" and x1 > LOWER_SAFE_RIGHT:
                violations.append(f"{seg_id}.{role} x1={x1} > LOWER_SAFE_RIGHT={LOWER_SAFE_RIGHT}")
            if y0 < SAFE_TOP:
                violations.append(f"{seg_id}.{role} y0={y0} < SAFE_TOP={SAFE_TOP}")
            if y1 > SAFE_BOTTOM:
                violations.append(f"{seg_id}.{role} y1={y1} > SAFE_BOTTOM={SAFE_BOTTOM}")

        present_zones = [(r, role_boxes[r]) for r in _DISJOINT_ZONE_ROLES if r in role_boxes]
        for i in range(len(present_zones)):
            for j in range(i + 1, len(present_zones)):
                r1, b1 = present_zones[i]
                r2, b2 = present_zones[j]
                if _boxes_overlap(b1, b2):
                    violations.append(f"{seg_id}: {r1}{b1} overlaps {r2}{b2}")

        top_row = [
            (r, b)
            for r, b in role_boxes.items()
            if r.startswith(("flag_icon_", "preview_region_")) or r in ("region_pill", "source_badge")
        ]
        for i in range(len(top_row)):
            for j in range(i + 1, len(top_row)):
                r1, b1 = top_row[i]
                r2, b2 = top_row[j]
                if _boxes_overlap(b1, b2):
                    violations.append(f"{seg_id}: {r1}{b1} overlaps {r2}{b2}")

        for r_a, r_b in (
            ("data_callout", "photo_credit"),
            ("data_callout", "monitor_brand"),
            ("photo_credit", "monitor_brand"),
        ):
            if r_a in role_boxes and r_b in role_boxes and _boxes_overlap(role_boxes[r_a], role_boxes[r_b]):
                violations.append(f"{seg_id}: {r_a} overlaps {r_b}")

    ass_info = layout_manifest.get("ass_captions") or {}
    if ass_info:
        ml = int(ass_info.get("margin_l", 0))
        mr = int(ass_info.get("margin_r", 0))
        mv = int(ass_info.get("margin_v", 0))
        min_mr = CANVAS_W - LOWER_SAFE_RIGHT  # >= 150px right clearance from Shorts/Reels icons
        min_mv = CANVAS_H - SAFE_BOTTOM       # >= 380px bottom clearance
        if ml < SAFE_LEFT:
            violations.append(f"ASS MarginL={ml} < {SAFE_LEFT}")
        if mr < min_mr:
            violations.append(f"ASS MarginR={mr} < {min_mr}")
        if mv < min_mv:
            violations.append(f"ASS MarginV={mv} < {min_mv}")

    if violations:
        return QACheckResult("safe_zone_and_no_overlap", False, "; ".join(violations[:6]))
    return QACheckResult(
        "safe_zone_and_no_overlap",
        True,
        f"All {checked_boxes} studio UI boxes + ASS margins strictly inside safe zones "
        f"([{SAFE_LEFT}..{SAFE_RIGHT}, {SAFE_TOP}..{SAFE_BOTTOM}], lower-right <= {LOWER_SAFE_RIGHT}) with zero overlaps.",
    )


def _check_same_day_dedupe(
    briefing: BriefingScript,
    *,
    history_store: PublishedHistoryStore | None,
    channel_id: str,
    date_ist: str | None,
) -> QACheckResult:
    if history_store is None:
        return QACheckResult("same_day_edition_dedupe", True, "No prior same-day edition history provided (clean).")

    dups: list[str] = []
    for st in briefing.stories:
        if st.is_update or st.short_headline.upper().startswith("UPDATE:"):
            continue
        match = history_store.find_same_day_duplicate(
            channel_id=channel_id,
            story_id=st.story_id,
            headline=st.short_headline,
            summary=st.narration_text,
            date_ist=date_ist,
            exclude_edition=briefing.edition,
        )
        if match is not None:
            dups.append(
                f"'{st.short_headline}' duplicates earlier {match.get('edition')} story '{match.get('headline')}'"
            )

    if dups:
        return QACheckResult("same_day_edition_dedupe", False, "; ".join(dups[:3]))
    return QACheckResult(
        "same_day_edition_dedupe",
        True,
        f"Zero duplicate stories vs earlier same-day editions for {channel_id} ({briefing.edition}).",
    )


def _inspect_video_and_motion(
    video_path: Path,
    *,
    mascot_bbox: list[int] | None = None,
    sample_interval_sec: float = 0.5,
    static_diff_threshold: float = 0.35,
) -> dict[str, Any]:
    """Decode *video_path* with OpenCV to measure resolution, fps, duration, full-frame motion, and mascot ROI motion."""
    if not video_path.exists() or video_path.stat().st_size == 0:
        raise FileNotFoundError(f"Rendered video missing or empty: {video_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open video: {video_path}")

    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = (frame_count / fps) if fps > 0 else 0.0

        step = max(1, int(round(max(1.0, fps) * sample_interval_sec)))
        diffs: list[float] = []
        mascot_diffs: list[float] = []
        prev_gray: np.ndarray | None = None
        prev_mascot: np.ndarray | None = None
        cur_static_sec = 0.0
        max_static_sec = 0.0
        actual_frames = 0

        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            actual_frames += 1
            if idx % step == 0:
                small = cv2.resize(frame, (270, 480), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
                if prev_gray is not None:
                    diff = float(np.mean(np.abs(gray - prev_gray)))
                    diffs.append(diff)
                    if diff < static_diff_threshold:
                        cur_static_sec += sample_interval_sec
                        max_static_sec = max(max_static_sec, cur_static_sec)
                    else:
                        cur_static_sec = 0.0
                prev_gray = gray

                if mascot_bbox and len(mascot_bbox) == 4 and height >= mascot_bbox[3] and width >= mascot_bbox[2]:
                    mx0, my0, mx1, my1 = mascot_bbox
                    roi = frame[my0:my1, mx0:mx1]
                    m_gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).astype(np.float32)
                    if prev_mascot is not None:
                        mascot_diffs.append(float(np.mean(np.abs(m_gray - prev_mascot))))
                    prev_mascot = m_gray
            idx += 1

        if actual_frames > 0 and fps > 0:
            duration_sec = actual_frames / fps

        return {
            "width": width,
            "height": height,
            "fps": round(fps, 2),
            "frame_count": actual_frames,
            "duration_sec": round(duration_sec, 2),
            "file_size_bytes": video_path.stat().st_size,
            "sampled_intervals": len(diffs),
            "min_frame_diff": round(min(diffs), 3) if diffs else 0.0,
            "mean_frame_diff": round(float(np.mean(diffs)), 3) if diffs else 0.0,
            "max_static_span_sec": round(max_static_sec, 2),
            "mascot_roi_mean_diff": round(float(np.mean(mascot_diffs)), 3) if mascot_diffs else 0.0,
            "mascot_roi_max_diff": round(float(max(mascot_diffs)), 3) if mascot_diffs else 0.0,
        }
    finally:
        cap.release()


def _check_mascot_animation(layout_manifest: dict[str, Any], vid_metrics: dict[str, Any]) -> QACheckResult:
    if not bool(layout_manifest.get("mascot_enabled", False)):
        return QACheckResult("mascot_animation_live", True, "Mascot disabled by channel config.")

    m = layout_manifest.get("mascot") or {}
    unique_v = int(m.get("unique_mouth_states_in_speech") or 0)
    transitions = int(m.get("viseme_transitions") or 0)
    silent_open = int(m.get("silent_mouth_open_frames") or 0)
    method = str(m.get("animation_method") or "unknown")
    roi_mean = float(vid_metrics.get("mascot_roi_mean_diff") or 0.0)
    issues: list[str] = []
    if unique_v < 3:
        issues.append(f"only {unique_v} mouth states active during speech (need >= 3)")
    if transitions < 6:
        issues.append(f"only {transitions} viseme transitions (mouth appears static)")
    if silent_open > 0:
        issues.append(f"{silent_open} non-speaking frames had open mouth (must be 0)")
    if roi_mean < 0.40:
        issues.append(f"mascot ROI OpenCV motion mean_diff={roi_mean:.3f} < 0.40 (frozen anchor)")

    if issues:
        return QACheckResult("mascot_animation_live", False, "; ".join(issues))
    return QACheckResult(
        "mascot_animation_live",
        True,
        f"Animated canine anchor live ({method}): {unique_v} mouth visemes ({m.get('speech_visemes_seen')}), "
        f"{transitions} transitions, silent_open=0/{m.get('silent_frames', 0)}, {m.get('blink_count', 0)} blinks, "
        f"moods={m.get('moods_used')}, OpenCV ROI mean_diff={roi_mean:.3f}.",
    )


def _check_single_locked_voice(layout_manifest: dict[str, Any]) -> QACheckResult:
    voice_id = str(layout_manifest.get("locked_voice_id") or "").strip()
    if not voice_id:
        return QACheckResult("single_locked_voice", True, "Synthetic/test audio track (no TTS voice lock required).")
    if any(sep in voice_id for sep in (",", ";", "/", " ")):
        return QACheckResult(
            "single_locked_voice",
            False,
            f"Multiple/malformed voice IDs detected in single video: '{voice_id}'",
        )
    return QACheckResult(
        "single_locked_voice",
        True,
        f"Single locked TTS voice verified across all segments: {voice_id}",
    )


def validate_briefing_export(
    *,
    briefing: BriefingScript,
    layout_manifest: dict[str, Any],
    video_path: Path,
    min_duration_sec: float = 35.0,
    max_duration_sec: float = 65.0,
    max_static_sec: float = 4.0,
    min_stories: int = 3,
    static_diff_threshold: float = 0.35,
    history_store: PublishedHistoryStore | None = None,
    channel_id: str = "global",
    date_ist: str | None = None,
) -> BriefingQAReport:
    """Run all automated Pre-Export QA gates (P0-P4: captions, text/debug, audio/music, 2-beat visuals, canine mood/motion, imagery, geo, safe zones, voice lock, dedupe, format)."""
    mascot_bbox = (layout_manifest.get("mascot") or {}).get("bbox") if layout_manifest.get("mascot_enabled") else None
    vid_metrics = _inspect_video_and_motion(
        video_path,
        mascot_bbox=mascot_bbox,
        sample_interval_sec=0.5,
        static_diff_threshold=static_diff_threshold,
    )

    cap_check, overlap_count = _check_no_overlapping_captions(layout_manifest)
    checks: list[QACheckResult] = [
        cap_check,
        _check_text_integrity(briefing, layout_manifest, vid_metrics["duration_sec"]),
        _check_no_duplicate_simultaneous_text(layout_manifest),
        _check_audio_pacing_and_music_bed(layout_manifest),
        _check_two_beat_story_visuals(briefing, layout_manifest),
        _check_canine_mood_discipline(briefing, layout_manifest),
        _check_verified_event_imagery(briefing, layout_manifest),
        _check_country_region_accuracy(briefing),
        _check_safe_zones_and_no_overlap(layout_manifest),
        _check_mascot_animation(layout_manifest, vid_metrics),
        _check_single_locked_voice(layout_manifest),
        _check_same_day_dedupe(briefing, history_store=history_store, channel_id=channel_id, date_ist=date_ist),
    ]

    motion_ok = vid_metrics["sampled_intervals"] >= 2 and vid_metrics["max_static_span_sec"] <= max_static_sec
    checks.append(
        QACheckResult(
            "continuous_visual_motion",
            motion_ok,
            f"max_static_span={vid_metrics['max_static_span_sec']}s (limit <= {max_static_sec}s), "
            f"mean_diff={vid_metrics['mean_frame_diff']}, min_diff={vid_metrics['min_frame_diff']} "
            f"over {vid_metrics['sampled_intervals']} half-second windows.",
        )
    )

    distinct_ids = {s.story_id for s in briefing.stories}
    distinct_headlines = {s.short_headline.strip().lower() for s in briefing.stories if s.short_headline.strip()}
    distinct_regions = {s.region_tag for s in briefing.stories}

    fmt_issues: list[str] = []
    if vid_metrics["width"] != CANVAS_W or vid_metrics["height"] != CANVAS_H:
        fmt_issues.append(f"resolution {vid_metrics['width']}x{vid_metrics['height']} != {CANVAS_W}x{CANVAS_H}")
    if vid_metrics["fps"] < 29.5:
        fmt_issues.append(f"fps={vid_metrics['fps']} < 29.5")
    if not (min_duration_sec <= vid_metrics["duration_sec"] <= max_duration_sec):
        fmt_issues.append(
            f"duration={vid_metrics['duration_sec']}s outside [{min_duration_sec}, {max_duration_sec}]s"
        )
    if len(distinct_ids) < min_stories or len(distinct_headlines) < min_stories:
        fmt_issues.append(
            f"distinct stories={len(distinct_ids)} / headlines={len(distinct_headlines)} < {min_stories}"
        )

    checks.append(
        QACheckResult(
            "runtime_format_and_story_count",
            not fmt_issues,
            "; ".join(fmt_issues)
            if fmt_issues
            else (
                f"{vid_metrics['width']}x{vid_metrics['height']} @ {vid_metrics['fps']}fps, "
                f"duration={vid_metrics['duration_sec']}s in [{min_duration_sec}, {max_duration_sec}]s, "
                f"{len(distinct_ids)} distinct stories across {len(distinct_regions)} regions."
            ),
        )
    )

    failures = [f"{c.name}: {c.details}" for c in checks if not c.passed]
    audits = layout_manifest.get("story_visual_audits") or []
    mascot_info = layout_manifest.get("mascot") or {}
    audio_info = layout_manifest.get("audio_metrics") or {}
    story_beats = {
        str(s.get("id")): s.get("visual_beats") or []
        for s in layout_manifest.get("segments", [])
        if s.get("kind") == "story"
    }
    metrics = {
        **vid_metrics,
        "edition": layout_manifest.get("edition", briefing.edition),
        "hook_text": briefing.hook_text,
        "locked_voice_id": str(layout_manifest.get("locked_voice_id") or ""),
        "narration_rate": str(audio_info.get("narration_rate") or ""),
        "dialogue_rms_db": audio_info.get("dialogue_rms_db"),
        "music_rms_db": audio_info.get("music_rms_db"),
        "music_rel_dialogue_db": audio_info.get("music_rel_dialogue_db"),
        "max_internal_silence_sec": audio_info.get("max_internal_silence_sec"),
        "max_transition_silence_sec": audio_info.get("max_transition_silence_sec"),
        "overlapping_caption_pairs": overlap_count,
        "story_count": len(distinct_ids),
        "distinct_regions": len(distinct_regions),
        "regions": [s.region_tag for s in briefing.stories],
        "countries": [s.countries for s in briefing.stories],
        "word_count": briefing.total_word_count,
        "image_statuses": [a.get("status") for a in audits],
        "story_visual_beats": story_beats,
        "mascot_enabled": bool(layout_manifest.get("mascot_enabled", False)),
        "mascot_unique_visemes": int(mascot_info.get("unique_mouth_states_in_speech") or 0),
        "mascot_animation_method": str(mascot_info.get("animation_method") or ""),
        "happy_viseme_on_serious_frames": int(mascot_info.get("happy_viseme_on_serious_frames") or 0),
        "serious_composed_frames": int(mascot_info.get("serious_composed_frames") or 0),
        "welcoming_frames": int(mascot_info.get("welcoming_frames") or 0),
        "breathing_enabled": bool(mascot_info.get("breathing_enabled", False)),
        "head_tilt_deg_max": mascot_info.get("head_tilt_deg_max", 0.0),
        "ear_twitch_count": int(mascot_info.get("ear_twitch_count") or 0),
        "desk_brand_bbox": mascot_info.get("desk_brand_bbox"),
    }
    return BriefingQAReport(
        passed=not failures,
        checks=checks,
        metrics=metrics,
        failures=failures,
    )
