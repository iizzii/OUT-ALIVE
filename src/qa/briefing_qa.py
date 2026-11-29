"""Automated Pre-Export QA Gate for the 60s Global News Briefing."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from src.render.news_composer import (
    CANVAS_H,
    CANVAS_W,
    SAFE_BOTTOM,
    SAFE_LEFT,
    SAFE_RIGHT,
    SAFE_TOP,
)
from src.script.writer import (
    BANNED_OPENING_PREFIXES,
    FORBIDDEN_DEBUG_STRINGS,
    BriefingScript,
)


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
                f"  METRICS: {m.get('width')}x{m.get('height')} @ {m.get('fps')}fps | "
                f"duration={m.get('duration_sec')}s | stories={m.get('story_count')} "
                f"({m.get('distinct_regions')} regions) | words={m.get('word_count')} | "
                f"max_static={m.get('max_static_span_sec')}s | mean_motion={m.get('mean_frame_diff')}"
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


def _check_text_integrity(
    briefing: BriefingScript,
    layout_manifest: dict[str, Any],
) -> QACheckResult:
    errors: list[str] = []

    # 1. Check spoken script openings and forbidden debug strings
    hook_low = briefing.hook_text.strip().lower()
    for bad_open in BANNED_OPENING_PREFIXES:
        if hook_low.startswith(bad_open):
            errors.append(f"hook_text uses banned opening '{bad_open}'")
            break

    for idx, st in enumerate(briefing.stories):
        narr_low = st.narration_text.strip().lower()
        for bad_open in BANNED_OPENING_PREFIXES:
            if narr_low.startswith(bad_open):
                errors.append(f"story[{idx}] narration uses banned opening '{bad_open}'")
                break

    # Scan full spoken script + all rendered UI elements for forbidden placeholder/debug text
    corpus_texts: list[tuple[str, str]] = [
        ("hook_text", briefing.hook_text),
        ("signoff_text", briefing.signoff_text),
    ]
    for idx, st in enumerate(briefing.stories):
        corpus_texts.append((f"story[{idx}].short_headline", st.short_headline))
        corpus_texts.append((f"story[{idx}].data_callout", st.data_callout))
        corpus_texts.append((f"story[{idx}].source_badge", st.source_badge))
        corpus_texts.append((f"story[{idx}].narration_text", st.narration_text))

    for seg in layout_manifest.get("segments", []):
        seg_id = seg.get("id", "unknown")
        for elem in seg.get("elements", []):
            role = str(elem.get("role", ""))
            txt = " ".join(str(elem.get("text") or "").split())
            src = " ".join(str(elem.get("source_text") or "").split())
            if txt:
                corpus_texts.append((f"{seg_id}.{role}", txt))
            # Strict zero-clipping check on headlines, titles, CTAs, and callouts
            if role in ("headline", "hero_title", "signoff_cta", "data_callout") and src:
                if txt != src:
                    errors.append(f"{seg_id}.{role} clipped: rendered='{txt}' != source='{src}'")
                if txt.endswith("...") or txt.endswith("…"):
                    errors.append(f"{seg_id}.{role} ends with ellipsis truncation: '{txt}'")

    for label, text in corpus_texts:
        for bad_dbg in FORBIDDEN_DEBUG_STRINGS:
            if re.search(rf"\b{re.escape(bad_dbg)}\b", text, flags=re.IGNORECASE):
                errors.append(f"{label} contains forbidden debug/placeholder string '{bad_dbg}'")

    if errors:
        return QACheckResult("text_integrity_and_debug_clean", False, "; ".join(errors[:5]))
    return QACheckResult(
        "text_integrity_and_debug_clean",
        True,
        "Zero mid-word clipping, zero debug strings, zero banned openings.",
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


def _check_safe_zones(layout_manifest: dict[str, Any]) -> QACheckResult:
    violations: list[str] = []
    checked_boxes = 0
    for seg in layout_manifest.get("segments", []):
        seg_id = seg.get("id", "unknown")
        for elem in seg.get("elements", []):
            bbox = elem.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            checked_boxes += 1
            x0, y0, x1, y1 = (int(v) for v in bbox)
            role = elem.get("role", "element")
            if x0 < SAFE_LEFT:
                violations.append(f"{seg_id}.{role} x0={x0} < SAFE_LEFT={SAFE_LEFT}")
            if x1 > SAFE_RIGHT:
                violations.append(f"{seg_id}.{role} x1={x1} > SAFE_RIGHT={SAFE_RIGHT}")
            if y0 < SAFE_TOP:
                violations.append(f"{seg_id}.{role} y0={y0} < SAFE_TOP={SAFE_TOP}")
            if y1 > SAFE_BOTTOM:
                violations.append(f"{seg_id}.{role} y1={y1} > SAFE_BOTTOM={SAFE_BOTTOM}")

    ass_info = layout_manifest.get("ass_captions") or {}
    if ass_info:
        ml = int(ass_info.get("margin_l", 0))
        mr = int(ass_info.get("margin_r", 0))
        mv = int(ass_info.get("margin_v", 0))
        min_mr = CANVAS_W - SAFE_RIGHT
        min_mv = CANVAS_H - SAFE_BOTTOM
        if ml < SAFE_LEFT:
            violations.append(f"ASS MarginL={ml} < {SAFE_LEFT}")
        if mr < min_mr:
            violations.append(f"ASS MarginR={mr} < {min_mr}")
        if mv < min_mv:
            violations.append(f"ASS MarginV={mv} < {min_mv}")

    if violations:
        return QACheckResult("safe_zone_compliance", False, "; ".join(violations[:5]))
    return QACheckResult(
        "safe_zone_compliance",
        True,
        f"All {checked_boxes} rendered UI boxes + kinetic ASS margins strictly inside [{SAFE_LEFT}..{SAFE_RIGHT}, {SAFE_TOP}..{SAFE_BOTTOM}].",
    )


def _inspect_video_and_motion(
    video_path: Path,
    *,
    sample_interval_sec: float = 0.5,
    static_diff_threshold: float = 0.35,
) -> dict[str, Any]:
    """Decode *video_path* with OpenCV to measure resolution, fps, duration, and max static span."""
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
        prev_gray: np.ndarray | None = None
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
        }
    finally:
        cap.release()


def validate_briefing_export(
    *,
    briefing: BriefingScript,
    layout_manifest: dict[str, Any],
    video_path: Path,
    min_duration_sec: float = 35.0,
    max_duration_sec: float = 60.0,
    max_static_sec: float = 4.0,
    min_stories: int = 3,
    static_diff_threshold: float = 0.35,
) -> BriefingQAReport:
    """Run all automated Pre-Export QA gates on a rendered Global News Briefing video."""
    checks: list[QACheckResult] = []
    checks.append(_check_text_integrity(briefing, layout_manifest))
    checks.append(_check_no_duplicate_simultaneous_text(layout_manifest))
    checks.append(_check_safe_zones(layout_manifest))

    vid_metrics = _inspect_video_and_motion(
        video_path,
        sample_interval_sec=0.5,
        static_diff_threshold=static_diff_threshold,
    )

    # Check 4: Continuous visual motion (no static frame longer than max_static_sec)
    motion_ok = (
        vid_metrics["sampled_intervals"] >= 2
        and vid_metrics["max_static_span_sec"] <= max_static_sec
    )
    checks.append(
        QACheckResult(
            "continuous_visual_motion",
            motion_ok,
            f"max_static_span={vid_metrics['max_static_span_sec']}s (limit <= {max_static_sec}s), "
            f"mean_diff={vid_metrics['mean_frame_diff']}, min_diff={vid_metrics['min_frame_diff']} "
            f"over {vid_metrics['sampled_intervals']} half-second windows.",
        )
    )

    # Check 5: Runtime window, 9:16 30fps format, and >= 3 distinct stories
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
    metrics = {
        **vid_metrics,
        "story_count": len(distinct_ids),
        "distinct_regions": len(distinct_regions),
        "regions": [s.region_tag for s in briefing.stories],
        "word_count": briefing.total_word_count,
        "mascot_enabled": bool(layout_manifest.get("mascot_enabled", False)),
    }
    return BriefingQAReport(
        passed=not failures,
        checks=checks,
        metrics=metrics,
        failures=failures,
    )
