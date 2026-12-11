"""Stage 4 QA: Final MP4 ffprobe spec, mix fade-out, frame check, intra-beat stage motion gate, contact sheet."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from src.qa.audio_qa import detect_volume_db
from src.rescue.config import MAX_VIDEO_SEC, MIN_VIDEO_SEC, STAGE_TEMPLATE_PATH, VIDEO_H, VIDEO_W

SAMPLE_FRACS: tuple[float, ...] = (0.05, 0.20, 0.40, 0.60, 0.80, 0.93)
MIN_SIZE_MB = 1.5
MAX_SIZE_MB = 85.0
MIN_FPS = 23.5
MIN_SAMPLE_RATE = 44100
MEAN_VOL_MIN_DB = -23.0
MEAN_VOL_MAX_DB = -8.0
MAX_BLACK_RATIO = 0.96
MAX_WHITE_RATIO = 0.92
FROZEN_MAD_THRESHOLD = 1.5
MAX_FROZEN_PAIRS = 2  # fail if >= 3 consecutive pairs have MAD < 1.5

# Visual stage viewport (persistent world): x=0..1080, y=220..1440 (HUD band above, captions below)
STAGE_CROP_BOX = (0, 220, 1080, 1440)
INTRA_BEAT_MIN_MAD = 0.8
MAX_FROZEN_BEATS = 0  # every one of the 5 visual beats must show real motion
MAX_STAGE_FLAT_VOID_RATIO = 0.65  # fail if > 65% of the stage is flat empty black void
VOID_BLOCK = 16
VOID_MEAN_MAX = 16.0
VOID_STD_MAX = 2.5
MIN_CAMERA_TRAVEL_PX = 6.0
MIN_CAMERA_ZOOM_DELTA = 0.01
MIN_JOINT_MOTION_DEG = 2.0

# Legacy dashboard clutter that must never come back into stage.html
LEGACY_UI_TOKENS: tuple[str, ...] = (
    "status-pill",
    "STATUS:",
    "ruler",
    "callout",
    "reticle",
    "bullseye",
    "target_ring",
    "tactical-grid",
    "NEWS 246",
)

_MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


def _parse_fps(rate_str: str) -> float:
    raw = str(rate_str or "0")
    if "/" in raw:
        num, den = raw.split("/", 1)
        return float(num) / max(float(den), 1.0)
    return float(raw)


def probe_video_metadata(mp4_path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe not found in PATH")
    res = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,pix_fmt,width,height,r_frame_rate,avg_frame_rate,sample_rate",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(res.stdout or "{}")
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = info.get("format") or {}
    return {
        "duration_sec": float(fmt.get("duration") or 0.0),
        "size_bytes": int(fmt.get("size") or mp4_path.stat().st_size),
        "video": v,
        "audio": a,
    }


def _detect_tail_volume_db(mp4_path: Path, duration_sec: float) -> float | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or duration_sec < 1.0:
        return None
    start = max(0.0, duration_sec - 0.4)
    res = subprocess.run(
        [ffmpeg, "-ss", f"{start:.3f}", "-i", str(mp4_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    m = _MEAN_VOL_RE.search(res.stderr or "")
    return float(m.group(1)) if m else None


def _extract_frame_at(mp4_path: Path, ts: float, out_jpg: Path) -> Image.Image:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")
    subprocess.run(
        [
            ffmpeg, "-y", "-loglevel", "error",
            "-ss", f"{ts:.3f}", "-i", str(mp4_path),
            "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    with Image.open(out_jpg) as im:
        return im.convert("RGB").copy()


def _extract_sample_frames(mp4_path: Path, duration_sec: float, tmp_dir: Path) -> list[tuple[float, Image.Image]]:
    frames: list[tuple[float, Image.Image]] = []
    for idx, frac in enumerate(SAMPLE_FRACS):
        ts = max(0.1, min(duration_sec - 0.1, duration_sec * frac))
        frames.append((ts, _extract_frame_at(mp4_path, ts, tmp_dir / f"frame_{idx}.jpg")))
    return frames


def _extract_intra_beat_pairs(
    mp4_path: Path,
    timeline: dict[str, Any],
    duration_sec: float,
    tmp_dir: Path,
) -> list[tuple[int, Image.Image, Image.Image]]:
    pairs: list[tuple[int, Image.Image, Image.Image]] = []
    for tb in timeline.get("beats") or []:
        bidx = int(tb.get("beat_index", len(pairs)))
        st = float(tb.get("start", 0.0))
        en = float(tb.get("end", st + 1.0))
        dur = max(0.4, en - st)
        t1 = max(0.05, min(duration_sec - 0.15, st + 0.15 * dur))
        t2 = max(t1 + 0.1, min(duration_sec - 0.05, st + 0.80 * dur))
        im1 = _extract_frame_at(mp4_path, t1, tmp_dir / f"b{bidx}_a.jpg")
        im2 = _extract_frame_at(mp4_path, t2, tmp_dir / f"b{bidx}_b.jpg")
        pairs.append((bidx, im1, im2))
    return pairs


def flat_void_ratio(gray: np.ndarray) -> float:
    """Fraction of 16x16 blocks that are near-black AND featureless (true empty void, not textured rock)."""
    h, w = gray.shape
    bh, bw = h // VOID_BLOCK, w // VOID_BLOCK
    if bh == 0 or bw == 0:
        return float(np.mean(gray < VOID_MEAN_MAX))
    blocks = gray[: bh * VOID_BLOCK, : bw * VOID_BLOCK].reshape(bh, VOID_BLOCK, bw, VOID_BLOCK)
    means = blocks.mean(axis=(1, 3))
    stds = blocks.std(axis=(1, 3))
    return float(np.mean((means < VOID_MEAN_MAX) & (stds < VOID_STD_MAX)))


def audit_stage_template_clean(template_path: Path) -> list[str]:
    """Fail if any legacy clutter or comic PNG loader is present, or if puppet_rig.js / prop_rig.js is missing."""
    if not template_path.is_file():
        return [f"Stage template missing: {template_path}"]
    errs: list[str] = []
    stage_text = template_path.read_text(encoding="utf-8")
    if "assets/cutouts" in stage_text or "cutoutAssets[" in stage_text:
        errs.append("Unified procedural asset gate failed: stage.html still references legacy assets/cutouts PNGs")
    for rig_name in ("puppet_rig.js", "prop_rig.js"):
        rig_path = template_path.parent / rig_name
        if not rig_path.is_file():
            if template_path.name == "stage.html":
                errs.append(f"Missing unified procedural rig: {rig_path}")
            continue
        if template_path.name == "stage.html" and f'<script src="{rig_name}"></script>' not in stage_text:
            errs.append(f"stage.html does not load {rig_name}")
    for path in [template_path, template_path.parent / "puppet_rig.js", template_path.parent / "prop_rig.js"]:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        hits = [tok for tok in LEGACY_UI_TOKENS if tok.lower() in text.lower()]
        if hits:
            errs.append(f"Legacy UI clutter found in {path.name}: {hits}")
        if "hue-rotate" in text and path.name == "puppet_rig.js":
            errs.append("puppet_rig.js must never hue-shift human characters")
    return errs


def audit_layout_telemetry(layout_tel: dict[str, Any], expected_beats: int | None = None) -> dict[str, Any]:
    """Check actor clearance, legacy UI, real-world scale ratios, deck/shore physics, and camera/puppet motion."""
    errors: list[str] = []
    overlaps = int(layout_tel.get("actor_overlap_count", 0) or 0)
    if overlaps > 0:
        errors.append(
            f"Actor clearance check failed: rescuer/survivor sprites overlapped on {overlaps} sampled frame(s)"
        )
    if layout_tel.get("legacy_ui_present"):
        errors.append("Legacy UI clutter rendered on stage (ruler/callout/status pill)")
    if layout_tel.get("has_legacy_png"):
        errors.append("Unified procedural asset gate failed: stage rendered legacy comic PNG cutouts")
    deck_violations = int(layout_tel.get("deck_violations", 0) or 0)
    if deck_violations > 0:
        errors.append(
            f"Water/shore physics gate failed: survivors placed above vessel roof on {deck_violations} frame(s)"
        )
    land_on_water = int(layout_tel.get("land_vehicle_on_water", 0) or 0)
    if land_on_water > 0:
        errors.append(
            f"Water/shore physics gate failed: land vehicle rendered on open water on {land_on_water} frame(s)"
        )
    sm = layout_tel.get("scale_metrics") or {}
    human_px = float(sm.get("human_px_max", 0) or 0)
    airliner_tail = float(sm.get("airliner_tail_px", 0) or 0)
    ferry_h = float(sm.get("ferry_height_px", 0) or 0)
    cave_ceil = float(sm.get("cave_ceiling_px", 0) or 0)
    if human_px > 0 and airliner_tail > 0 and human_px > 0.65 * airliner_tail:
        errors.append(
            f"Real-world scale ratio gate failed: human_px ({human_px:.1f}) > 0.65 * airliner_tail_height ({airliner_tail:.1f})"
        )
    if human_px > 0 and ferry_h > 0 and human_px > 0.55 * ferry_h:
        errors.append(
            f"Real-world scale ratio gate failed: human_px ({human_px:.1f}) > 0.55 * commuter_ferry_height ({ferry_h:.1f})"
        )
    if human_px > 0 and cave_ceil > 0 and human_px > 0.78 * cave_ceil:
        errors.append(
            f"Real-world scale ratio gate failed: human_px ({human_px:.1f}) > 0.78 * cave_ceiling_height ({cave_ceil:.1f})"
        )
    beats = layout_tel.get("beats") or {}
    arenas = layout_tel.get("arenas") or []
    if len(arenas) > 1:
        errors.append(f"Arena consistency check failed: episode switched world arenas mid-video {arenas}")
    frozen_puppets: list[str] = []
    for b, info in beats.items():
        if info.get("puppet_entities") and float(info.get("joint_motion_deg", 0) or 0) < MIN_JOINT_MOTION_DEG:
            frozen_puppets.append(str(b))
    if frozen_puppets:
        errors.append(
            f"Joint animation sanity failed: puppets frozen in a single static pose on beats {frozen_puppets}"
        )
    static_cams: list[str] = []
    for b, info in beats.items():
        travel = float(info.get("camera_travel_px", 0) or 0)
        dz = float(info.get("camera_zoom_delta", 0) or 0)
        if travel < MIN_CAMERA_TRAVEL_PX and dz < MIN_CAMERA_ZOOM_DELTA:
            static_cams.append(str(b))
    if static_cams:
        errors.append(f"Camera motion gate failed: beats {static_cams} have a locked-off camera")
    if expected_beats is not None and beats and len(beats) < expected_beats:
        errors.append(f"Telemetry covers only {len(beats)} of {expected_beats} visual beats")
    # Claustrophobic trapping: cave / tunnel episodes must visibly SEAL the hazard at least once
    seal_arenas = [a for a in arenas if a in ("cave_cutaway", "tunnel_collapse")]
    if seal_arenas and "sealed_beats" in layout_tel:
        water_sealed = any(float(info.get("water_max", 0) or 0) >= 0.70 for info in beats.values())
        if not layout_tel.get("sealed_beats") and not (seal_arenas[0] == "cave_cutaway" and water_sealed):
            errors.append(
                f"Hazard seal gate failed: {seal_arenas[0]} never seals the survivors in "
                "(need water_level >= 0.70 to the ceiling or a floor-to-ceiling rubble seal)"
            )
    return {
        "passed": not errors,
        "errors": errors,
        "actor_overlap_count": overlaps,
        "static_camera_beats": static_cams,
        "frozen_puppet_beats": frozen_puppets,
        "arenas": arenas,
    }


def audit_intra_beat_stage_motion(
    pairs: list[tuple[int, Image.Image, Image.Image]],
) -> dict[str, Any]:
    """Crop the stage viewport (y=220..1440), audit flat-void fill (<= 65%) & real intra-beat motion."""
    beat_mads: list[dict[str, Any]] = []
    frozen_beats = 0
    void_beats = 0

    for bidx, im_a, im_b in pairs:
        w, h = im_a.size
        x0 = int(round(STAGE_CROP_BOX[0] * w / VIDEO_W))
        y0 = int(round(STAGE_CROP_BOX[1] * h / VIDEO_H))
        x1 = max(x0 + 8, int(round(STAGE_CROP_BOX[2] * w / VIDEO_W)))
        y1 = max(y0 + 8, int(round(STAGE_CROP_BOX[3] * h / VIDEO_H)))
        crop_a = np.asarray(im_a.crop((x0, y0, x1, y1)).convert("L"), dtype=np.float32)
        crop_b = np.asarray(im_b.resize((w, h)).crop((x0, y0, x1, y1)).convert("L"), dtype=np.float32)
        mad = float(np.mean(np.abs(crop_a - crop_b)))
        flat_void = flat_void_ratio(crop_b)
        is_frozen = mad < INTRA_BEAT_MIN_MAD
        is_void = flat_void > MAX_STAGE_FLAT_VOID_RATIO
        if is_frozen:
            frozen_beats += 1
        if is_void:
            void_beats += 1
        beat_mads.append({
            "beat_index": bidx,
            "stage_mad": round(mad, 3),
            "flat_dark_ratio": round(flat_void, 3),
            "frozen": is_frozen,
            "flat_void": is_void,
        })

    errors: list[str] = []
    if frozen_beats > MAX_FROZEN_BEATS:
        errors.append(
            f"Intra-beat stage-motion gate failed: {frozen_beats} beat(s) have frozen central stage "
            f"(MAD < {INTRA_BEAT_MIN_MAD}; max allowed {MAX_FROZEN_BEATS}): {beat_mads}"
        )
    if void_beats > 0:
        errors.append(
            f"Stage fill & contrast audit failed: {void_beats} beat(s) have > {MAX_STAGE_FLAT_VOID_RATIO:.0%} "
            f"flat empty black void in the stage viewport: {beat_mads}"
        )

    return {
        "passed": len(errors) == 0,
        "frozen_beats": frozen_beats,
        "void_beats": void_beats,
        "beat_mads": beat_mads,
        "errors": errors,
    }


def analyze_frames_and_build_contact_sheet(
    frames: list[tuple[float, Image.Image]],
    contact_sheet_path: Path,
) -> dict[str, Any]:
    """Audit extracted frames for black/white freeze and stitch a 2x3 timestamped preview contact sheet."""
    errors: list[str] = []
    frame_stats: list[dict[str, Any]] = []
    arrays: list[np.ndarray] = []

    for idx, (ts, im) in enumerate(frames):
        gray = np.asarray(im.convert("L"), dtype=np.float32)
        arrays.append(gray)
        black_ratio = float(np.mean(gray < 12.0))
        white_ratio = float(np.mean(gray > 240.0))
        frame_stats.append({
            "index": idx,
            "timestamp_sec": round(ts, 2),
            "black_ratio": round(black_ratio, 4),
            "white_ratio": round(white_ratio, 4),
        })
        if black_ratio > MAX_BLACK_RATIO:
            errors.append(f"Frame {idx} (@{ts:.1f}s) is {black_ratio:.1%} solid black (> {MAX_BLACK_RATIO:.0%})")
        if white_ratio > MAX_WHITE_RATIO:
            errors.append(f"Frame {idx} (@{ts:.1f}s) is {white_ratio:.1%} solid white (> {MAX_WHITE_RATIO:.0%})")

    mads: list[float] = []
    frozen_pairs = 0
    for i in range(len(arrays) - 1):
        a, b = arrays[i], arrays[i + 1]
        if a.shape != b.shape:
            b = np.asarray(frames[i + 1][1].resize(frames[i][1].size).convert("L"), dtype=np.float32)
        mad = float(np.mean(np.abs(a - b)))
        mads.append(round(mad, 3))
        if mad < FROZEN_MAD_THRESHOLD:
            frozen_pairs += 1

    if frozen_pairs > MAX_FROZEN_PAIRS:
        errors.append(
            f"Frozen animation detected: {frozen_pairs} consecutive frame pairs have MAD < {FROZEN_MAD_THRESHOLD} (mads={mads})"
        )

    cell_w, cell_h = 360, 640
    cols, rows = 3, 2
    pad = 12
    sheet = Image.new("RGB", (cols * cell_w + (cols + 1) * pad, rows * cell_h + (rows + 1) * pad), (10, 14, 20))
    draw = ImageDraw.Draw(sheet)

    for idx, (ts, im) in enumerate(frames[:6]):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + pad)
        tile = im.resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x, y))
        label = f"#{idx + 1}  {ts:05.2f}s ({int(SAMPLE_FRACS[idx] * 100)}%)"
        draw.rectangle([x + 8, y + 8, x + 215, y + 36], fill=(7, 10, 15))
        draw.text((x + 16, y + 14), label, fill=(245, 166, 35))

    contact_sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(contact_sheet_path, format="JPEG", quality=88)

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "frame_stats": frame_stats,
        "consecutive_mads": mads,
        "frozen_pairs": frozen_pairs,
        "contact_sheet": str(contact_sheet_path),
    }


def run_video_qa(
    mp4_path: Path,
    contact_sheet_path: Path,
    *,
    timeline: dict[str, Any] | None = None,
    layout_telemetry_path: Path | None = None,
    layout_telemetry_override: dict[str, Any] | None = None,
    probe_override: dict[str, Any] | None = None,
    volume_override: tuple[float | None, float | None] | None = None,
    tail_volume_override: float | None = None,
    frames_override: list[tuple[float, Image.Image]] | None = None,
    intra_beat_pairs_override: list[tuple[int, Image.Image, Image.Image]] | None = None,
    stage_template_path: Path = STAGE_TEMPLATE_PATH,
) -> dict[str, Any]:
    """Run Stage 4 hard-blocking Video QA, intra-beat stage motion audit, and 2x3 contact sheet."""
    errors: list[str] = []
    metrics: dict[str, Any] = {}

    if not mp4_path.is_file() and probe_override is None:
        return {"stage": "video_qa", "passed": False, "errors": [f"Missing output video: {mp4_path}"], "metrics": {}}

    probe = probe_override if probe_override is not None else probe_video_metadata(mp4_path)
    dur = float(probe.get("duration_sec") or 0.0)
    size_mb = float(probe.get("size_bytes") or 0) / (1024 * 1024)
    v = probe.get("video") or {}
    a = probe.get("audio") or {}

    fps = _parse_fps(str(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0"))
    vw, vh = int(v.get("width") or 0), int(v.get("height") or 0)
    vcodec = str(v.get("codec_name") or "").lower()
    pix_fmt = str(v.get("pix_fmt") or "").lower()
    acodec = str(a.get("codec_name") or "").lower()
    sr = int(a.get("sample_rate") or 0)

    metrics.update({
        "width": vw,
        "height": vh,
        "vcodec": vcodec,
        "pix_fmt": pix_fmt,
        "fps": round(fps, 2),
        "acodec": acodec,
        "sample_rate": sr,
        "duration_sec": round(dur, 2),
        "size_mb": round(size_mb, 2),
    })

    if (vw, vh) != (VIDEO_W, VIDEO_H):
        errors.append(f"Expected {VIDEO_W}x{VIDEO_H}, got {vw}x{vh}")
    if vcodec != "h264":
        errors.append(f"Expected h264 video codec, got '{vcodec}'")
    if pix_fmt != "yuv420p":
        errors.append(f"Expected yuv420p pixel format, got '{pix_fmt}'")
    if fps < MIN_FPS:
        errors.append(f"FPS {fps:.2f} < {MIN_FPS}")
    if acodec != "aac":
        errors.append(f"Expected aac audio codec, got '{acodec}'")
    if sr < MIN_SAMPLE_RATE:
        errors.append(f"Audio sample_rate {sr} Hz < {MIN_SAMPLE_RATE} Hz")
    if not (MIN_VIDEO_SEC <= dur <= MAX_VIDEO_SEC):
        errors.append(f"Video duration {dur:.2f}s outside [{MIN_VIDEO_SEC:.1f}s, {MAX_VIDEO_SEC:.1f}s]")
    if not (MIN_SIZE_MB <= size_mb <= MAX_SIZE_MB):
        errors.append(f"File size {size_mb:.2f} MB outside [{MIN_SIZE_MB:.1f} MB, {MAX_SIZE_MB:.1f} MB]")

    mean_db, max_db = volume_override if volume_override is not None else detect_volume_db(mp4_path)
    tail_db = tail_volume_override if tail_volume_override is not None else _detect_tail_volume_db(mp4_path, dur)
    metrics["mean_volume_db"] = mean_db
    metrics["max_volume_db"] = max_db
    metrics["tail_04s_mean_db"] = tail_db

    if mean_db is None or not (MEAN_VOL_MIN_DB <= mean_db <= MEAN_VOL_MAX_DB):
        errors.append(f"Final mix mean_volume={mean_db} dB outside [{MEAN_VOL_MIN_DB}, {MEAN_VOL_MAX_DB}] dB")
    if tail_db is not None and mean_db is not None and tail_db > mean_db - 4.0 and tail_db > -26.0:
        errors.append(
            f"Abrupt ending detected: final 0.4s mean={tail_db:.1f} dB not faded below mix mean={mean_db:.1f} dB"
        )

    # Global 6-frame audit + contact sheet + intra-beat cutout motion audit
    with tempfile.TemporaryDirectory(prefix="outalive_qa_") as td:
        tmp_dir = Path(td)
        frames = frames_override if frames_override is not None else _extract_sample_frames(mp4_path, dur, tmp_dir)
        frame_res = analyze_frames_and_build_contact_sheet(frames, contact_sheet_path)
        metrics["frames"] = frame_res
        errors.extend(frame_res["errors"])

        pairs = intra_beat_pairs_override
        if pairs is None and timeline is not None and mp4_path.is_file():
            pairs = _extract_intra_beat_pairs(mp4_path, timeline, dur, tmp_dir)
        if pairs is not None:
            intra_res = audit_intra_beat_stage_motion(pairs)
            metrics["intra_beat_motion"] = intra_res
            errors.extend(intra_res["errors"])

    # Stage telemetry: actor clearance, legacy UI, per-beat camera motion
    layout_tel = layout_telemetry_override
    if layout_tel is None and layout_telemetry_path is not None and layout_telemetry_path.is_file():
        layout_tel = json.loads(layout_telemetry_path.read_text(encoding="utf-8"))
    if layout_tel is not None:
        expected = len(timeline.get("beats") or []) if timeline else None
        tel_res = audit_layout_telemetry(layout_tel, expected_beats=expected)
        metrics["stage_layout"] = {
            "sampled_frames": int(layout_tel.get("sampled_frames", 0) or 0),
            "actor_overlap_count": tel_res["actor_overlap_count"],
            "static_camera_beats": tel_res["static_camera_beats"],
        }
        errors.extend(tel_res["errors"])

    # Clean-engine gates: zero legacy clutter in the template + a rendered 2x3 contact sheet
    errors.extend(audit_stage_template_clean(stage_template_path))
    if not contact_sheet_path.is_file():
        errors.append(f"QA contact sheet was not rendered: {contact_sheet_path}")
    else:
        with Image.open(contact_sheet_path) as cs:
            metrics["contact_sheet_size"] = list(cs.size)
            if cs.size[0] < 900 or cs.size[1] < 1000:
                errors.append(f"QA contact sheet too small: {cs.size}")

    return {
        "stage": "video_qa",
        "passed": len(errors) == 0,
        "metrics": metrics,
        "errors": errors,
    }
