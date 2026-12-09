"""Stage 3 QA: Audio duration, FFmpeg volumedetect, .ass safe-zone audit, and timeline sync check."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.rescue.config import MAX_AUDIO_SEC, MIN_AUDIO_SEC

MIN_MEAN_DB = -30.0
MAX_PEAK_DB = -0.1
MIN_MARGIN_LR = 90
# Captions sit at MarginV=360 (~y 1490..1560), fully below the y=220..1440 visual stage
MIN_MARGIN_V = 340
MAX_VISIBLE_LINE_CHARS = 22
MIN_CAPTION_COVERAGE = 0.80

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")
_MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")


def _parse_ass_time(ts: str) -> float:
    parts = ts.strip().split(":")
    if len(parts) != 3:
        return 0.0
    h = int(parts[0])
    m = int(parts[1])
    s = float(parts[2])
    return h * 3600.0 + m * 60.0 + s


def _ffprobe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe not found in PATH")
    res = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())


def detect_volume_db(media_path: Path) -> tuple[float | None, float | None]:
    """Run FFmpeg volumedetect and return (mean_volume_db, max_volume_db)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")
    res = subprocess.run(
        [ffmpeg, "-i", str(media_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    stderr = res.stderr or ""
    m_mean = _MEAN_VOL_RE.search(stderr)
    m_max = _MAX_VOL_RE.search(stderr)
    mean_db = float(m_mean.group(1)) if m_mean else None
    max_db = float(m_max.group(1)) if m_max else None
    return mean_db, max_db


def audit_ass_file(ass_path: Path, spoken_duration: float) -> dict[str, Any]:
    """Audit .ass margins, monotonic non-overlapping dialogue timestamps, coverage, and max line length."""
    errors: list[str] = []
    if not ass_path.is_file():
        return {"passed": False, "errors": [f"Missing .ass file: {ass_path}"], "metrics": {}}

    text = ass_path.read_text(encoding="utf-8")
    style_margins: dict[str, int] = {}
    dialogues: list[tuple[float, float, str]] = []

    for line in text.splitlines():
        if line.startswith("Style:"):
            cols = [c.strip() for c in line[len("Style:"):].split(",")]
            if len(cols) >= 22:
                try:
                    style_margins = {
                        "MarginL": int(cols[19]),
                        "MarginR": int(cols[20]),
                        "MarginV": int(cols[21]),
                    }
                except ValueError:
                    errors.append("Could not parse Style margins in .ass file")
        elif line.startswith("Dialogue:"):
            parts = line[len("Dialogue:"):].split(",", 9)
            if len(parts) == 10:
                st = _parse_ass_time(parts[1])
                en = _parse_ass_time(parts[2])
                visible = _ASS_TAG_RE.sub("", parts[9]).replace("\\N", "\n").strip()
                dialogues.append((st, en, visible))

    if not style_margins:
        errors.append("No V4+ Style line found in .ass file")
    else:
        if style_margins["MarginL"] < MIN_MARGIN_LR:
            errors.append(f"MarginL={style_margins['MarginL']} < {MIN_MARGIN_LR}")
        if style_margins["MarginR"] < MIN_MARGIN_LR:
            errors.append(f"MarginR={style_margins['MarginR']} < {MIN_MARGIN_LR}")
        if style_margins["MarginV"] < MIN_MARGIN_V:
            errors.append(f"MarginV={style_margins['MarginV']} < {MIN_MARGIN_V}")

    if not dialogues:
        errors.append("No Dialogue events found in .ass file")

    max_line_len = 0
    overlaps = 0
    non_monotonic = 0
    prev_st = -1.0
    prev_en = 0.0
    covered_sec = 0.0

    for st, en, visible in dialogues:
        if en <= st or st < prev_st - 1e-4:
            non_monotonic += 1
        if st < prev_en - 1e-4:
            overlaps += 1
        prev_st = st
        prev_en = max(prev_en, en)
        covered_sec += max(0.0, en - st)
        for subline in visible.splitlines():
            ln = len(subline.strip())
            if ln > max_line_len:
                max_line_len = ln

    if non_monotonic:
        errors.append(f"Detected {non_monotonic} non-monotonic dialogue timestamp(s)")
    if overlaps:
        errors.append(f"Detected {overlaps} overlapping dialogue event(s)")
    if max_line_len > MAX_VISIBLE_LINE_CHARS:
        errors.append(f"Visible caption line length {max_line_len} > {MAX_VISIBLE_LINE_CHARS} chars")

    span = (dialogues[-1][1] - dialogues[0][0]) if dialogues else 0.0
    coverage = max(covered_sec, span) / max(spoken_duration, 0.1) if spoken_duration > 0 else 0.0
    if spoken_duration > 0 and coverage < MIN_CAPTION_COVERAGE:
        errors.append(f"Caption coverage {coverage:.1%} < {MIN_CAPTION_COVERAGE:.0%} of spoken duration")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "metrics": {
            "dialogue_count": len(dialogues),
            "max_line_chars": max_line_len,
            "coverage_ratio": round(coverage, 3),
            **style_margins,
        },
    }


def audit_timeline_sync(timeline: dict[str, Any], expected_story_beats: int) -> list[str]:
    """Verify timeline.json matches script beat count + aftermath with strictly monotonic timestamps."""
    errors: list[str] = []
    beats = timeline.get("beats") or []
    am = timeline.get("aftermath") or {}
    if len(beats) != expected_story_beats:
        errors.append(f"Timeline beat count {len(beats)} != script beat count {expected_story_beats}")
    if not am or "start" not in am or "end" not in am:
        errors.append("Timeline missing aftermath start/end block")
        return errors

    prev_end = -0.01
    for i, tb in enumerate(beats):
        st = float(tb.get("start", -1))
        en = float(tb.get("end", -1))
        if en <= st:
            errors.append(f"Timeline beat {i} has non-positive duration ({st} -> {en})")
        if st < prev_end - 0.02:
            errors.append(f"Timeline beat {i} overlaps previous beat ({st} < {prev_end})")
        prev_end = en

    am_st = float(am["start"])
    am_en = float(am["end"])
    if am_en <= am_st:
        errors.append(f"Timeline aftermath has non-positive duration ({am_st} -> {am_en})")
    if am_st < prev_end - 0.02:
        errors.append(f"Timeline aftermath starts before last beat ends ({am_st} < {prev_end})")
    return errors


def audit_caption_beat_boundaries(ass_path: Path, timeline: dict[str, Any]) -> list[str]:
    """No caption line may straddle two beats (e.g. 'PRACTICE HEAVY' = last word of beat 0 + first of beat 1).

    Consecutive Dialogue events with identical visible text form one on-screen caption chunk (the active-word
    highlight re-emits the same line per word); each chunk's [start, end] must sit inside a single beat interval.
    """
    if not ass_path.is_file():
        return []
    boundaries = [float(tb.get("start", 0.0)) for tb in (timeline.get("beats") or [])[1:]]
    am = timeline.get("aftermath") or {}
    if "start" in am:
        boundaries.append(float(am["start"]))
    chunks: list[tuple[float, float, str]] = []
    for line in ass_path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line[len("Dialogue:"):].split(",", 9)
        if len(parts) != 10:
            continue
        st, en = _parse_ass_time(parts[1]), _parse_ass_time(parts[2])
        text = _ASS_TAG_RE.sub("", parts[9]).strip()
        if chunks and chunks[-1][2] == text and st <= chunks[-1][1] + 0.05:
            chunks[-1] = (chunks[-1][0], en, text)
        else:
            chunks.append((st, en, text))
    errors: list[str] = []
    for st, en, text in chunks:
        for bnd in boundaries:
            if st < bnd - 0.06 and en > bnd + 0.06:
                errors.append(f"Caption bleeds across beat boundary {bnd:.2f}s: '{text}' ({st:.2f}-{en:.2f}s)")
                break
    return errors[:6]


def run_audio_qa(
    audio_path: Path,
    ass_path: Path,
    *,
    spoken_duration: float | None = None,
    timeline_path: Path | None = None,
    timeline_data: dict[str, Any] | None = None,
    expected_story_beats: int | None = None,
    duration_override: float | None = None,
    volume_override: tuple[float | None, float | None] | None = None,
) -> dict[str, Any]:
    """Run Stage 3 QA on work/audio_mix.m4a, work/captions.ass, and optional work/timeline.json."""
    errors: list[str] = []
    metrics: dict[str, Any] = {}

    if not audio_path.is_file():
        errors.append(f"Missing audio file: {audio_path}")
        dur = 0.0
    else:
        dur = duration_override if duration_override is not None else _ffprobe_duration(audio_path)
        metrics["duration_sec"] = round(dur, 3)
        if not (MIN_AUDIO_SEC <= dur <= MAX_AUDIO_SEC):
            errors.append(f"Audio duration {dur:.2f}s outside [{MIN_AUDIO_SEC:.1f}s, {MAX_AUDIO_SEC:.1f}s]")

        mean_db, max_db = volume_override if volume_override is not None else detect_volume_db(audio_path)
        metrics["mean_volume_db"] = mean_db
        metrics["max_volume_db"] = max_db
        if mean_db is None or mean_db < MIN_MEAN_DB:
            errors.append(f"Audio too quiet: mean_volume={mean_db} dB < {MIN_MEAN_DB} dB")
        if max_db is None or max_db > MAX_PEAK_DB:
            errors.append(f"Audio clipping detected: max_volume={max_db} dB > {MAX_PEAK_DB} dB")

    eff_spoken = spoken_duration if spoken_duration is not None else max(0.0, dur - 1.8)
    ass_res = audit_ass_file(ass_path, eff_spoken)
    metrics["captions"] = ass_res["metrics"]
    errors.extend(ass_res["errors"])

    tl = timeline_data
    if tl is None and timeline_path is not None and timeline_path.is_file():
        tl = json.loads(timeline_path.read_text(encoding="utf-8"))
    if tl is not None and expected_story_beats is not None:
        tl_errs = audit_timeline_sync(tl, expected_story_beats)
        metrics["timeline_beats"] = len(tl.get("beats") or [])
        errors.extend(tl_errs)
    if tl is not None:
        errors.extend(audit_caption_beat_boundaries(ass_path, tl))

    return {
        "stage": "audio_qa",
        "passed": len(errors) == 0,
        "metrics": metrics,
        "errors": errors,
    }
