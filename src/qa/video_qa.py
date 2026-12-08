"""Stage 4 QA: Final MP4 ffprobe spec check, mix & fade-out audit, frame motion/black-white check, contact sheet."""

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
from src.rescue.config import MAX_VIDEO_SEC, MIN_VIDEO_SEC, VIDEO_H, VIDEO_W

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


def _extract_sample_frames(mp4_path: Path, duration_sec: float, tmp_dir: Path) -> list[tuple[float, Image.Image]]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found in PATH")
    frames: list[tuple[float, Image.Image]] = []
    for idx, frac in enumerate(SAMPLE_FRACS):
        ts = max(0.1, min(duration_sec - 0.1, duration_sec * frac))
        out_jpg = tmp_dir / f"frame_{idx}.jpg"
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
            frames.append((ts, im.convert("RGB").copy()))
    return frames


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

    # Stitch 2x3 contact sheet (3 columns x 2 rows)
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
    probe_override: dict[str, Any] | None = None,
    volume_override: tuple[float | None, float | None] | None = None,
    tail_volume_override: float | None = None,
    frames_override: list[tuple[float, Image.Image]] | None = None,
) -> dict[str, Any]:
    """Run Stage 4 hard-blocking Video QA and generate 2x3 preview contact sheet."""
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

    # Volume & final 0.4s fade-out check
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

    # Frame audit & contact sheet
    if frames_override is not None:
        frame_res = analyze_frames_and_build_contact_sheet(frames_override, contact_sheet_path)
    else:
        with tempfile.TemporaryDirectory(prefix="news246_qa_") as td:
            frames = _extract_sample_frames(mp4_path, dur, Path(td))
            frame_res = analyze_frames_and_build_contact_sheet(frames, contact_sheet_path)

    metrics["frames"] = frame_res
    errors.extend(frame_res["errors"])

    return {
        "stage": "video_qa",
        "passed": len(errors) == 0,
        "metrics": metrics,
        "errors": errors,
    }
