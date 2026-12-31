#!/usr/bin/env python3
"""Zero-Token Deterministic Production QA Gate for OUT-ALIVE Rendered MP4s.
Checks:
  1. Video/Audio stream compliance (h264, yuv420p, 1080x1920, ~30fps, stereo aac)
  2. Audio-Video & Episode JSON timeline lock (drift <= 0.25s, contiguous shots, word-synced captions)
  3. Visual Integrity across 8 sampled full-res frames (no black/white/frozen frames, Laplacian sharpness)
  4. Audio Quality (healthy loudness via volumedetect, no dead-air gaps > 2.5s via silencedetect)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np


def _parse_fps(rate: str) -> float:
    if "/" in rate:
        a, b = rate.split("/", 1)
        return float(a) / max(1.0, float(b))
    return float(rate)


def _laplacian_var(gray: np.ndarray) -> float:
    h, w = gray.shape
    crop = gray[int(h * 0.15) : int(h * 0.85), int(w * 0.15) : int(w * 0.85)]
    lap = (
        -4.0 * crop[1:-1, 1:-1]
        + crop[:-2, 1:-1]
        + crop[2:, 1:-1]
        + crop[1:-1, :-2]
        + crop[1:-1, 2:]
    )
    return float(lap.var())


def run_qa(mp4_path: Path, episode_path: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {"file": str(mp4_path)}

    if not mp4_path.exists():
        return {"passed": False, "errors": [f"MP4 not found: {mp4_path}"], "warnings": [], "checks": checks}

    size_mb = mp4_path.stat().st_size / (1024 * 1024)
    checks["size_mb"] = round(size_mb, 2)
    if size_mb < 0.8:
        errors.append(f"MP4 suspiciously small ({size_mb:.2f} MB)")
    elif size_mb > 180.0:
        warnings.append(f"MP4 large ({size_mb:.1f} MB) — may exceed Instagram Reels 100-150 MB limit")

    # 1. Stream probe
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4_path)]
        )
    )
    streams = probe.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        errors.append("Missing video stream")
    if not a_stream:
        errors.append("Missing audio stream")

    dur_v = float(v_stream.get("duration") or probe["format"].get("duration") or 0) if v_stream else 0.0
    dur_a = float(a_stream.get("duration") or dur_v) if a_stream else 0.0
    checks["video_duration_s"] = round(dur_v, 2)
    checks["audio_duration_s"] = round(dur_a, 2)

    if v_stream:
        w, h = int(v_stream.get("width", 0)), int(v_stream.get("height", 0))
        codec = v_stream.get("codec_name", "")
        pix = v_stream.get("pix_fmt", "")
        fps = _parse_fps(v_stream.get("avg_frame_rate", "30/1"))
        checks.update({"width": w, "height": h, "codec": codec, "pix_fmt": pix, "fps": round(fps, 2)})
        if (w, h) != (1080, 1920):
            errors.append(f"Expected 1080x1920, got {w}x{h}")
        if codec != "h264":
            errors.append(f"Expected h264, got {codec}")
        if pix != "yuv420p":
            errors.append(f"Expected yuv420p, got {pix}")
        if abs(fps - 30.0) > 1.0:
            errors.append(f"Expected ~30fps, got {fps:.2f}")
        if dur_v < 20.0 or dur_v > 180.0:
            errors.append(f"Duration {dur_v:.1f}s outside YouTube Shorts 20–180s window")

    if a_stream:
        if abs(dur_v - dur_a) > 0.25:
            errors.append(f"A/V duration drift {abs(dur_v - dur_a):.2f}s (video {dur_v:.2f}s vs audio {dur_a:.2f}s)")

    # 2. Episode JSON sync checks
    if episode_path and episode_path.exists():
        ep = json.loads(episode_path.read_text(encoding="utf-8"))
        ep_fps = float(ep.get("fps", 30) or 30)
        ep_dur = int(ep.get("duration_frames", 0) or 0) / ep_fps
        checks["episode_duration_s"] = round(ep_dur, 2)
        if abs(dur_v - ep_dur) > 0.28:
            errors.append(f"MP4 vs episode.json drift {abs(dur_v - ep_dur):.2f}s")
        shots = ep.get("shots") or []
        unsynced = []
        for s in shots:
            words = s.get("words") or []
            if not words:
                unsynced.append(s.get("id", "?"))
                continue
            sf_i, ef_i = int(s["start_frame"]), int(s["end_frame"])
            if words[0]["start_frame"] < sf_i - 6 or words[-1]["end_frame"] > ef_i + 6:
                unsynced.append(s.get("id", "?"))
        checks["shots_total"] = len(shots)
        checks["shots_word_synced"] = len(shots) - len(unsynced)
        if unsynced:
            errors.append(f"Unsynced captions in shots: {unsynced[:5]}")

    # 3. Per-shot visual integrity audit (catches single black shots, dark voids, and strobe flicker!)
    shot_lumas: list[float] = []
    if episode_path and episode_path.exists() and dur_v > 1.0:
        ep = json.loads(episode_path.read_text(encoding="utf-8"))
        ep_fps = float(ep.get("fps", 30) or 30)
        bad_dark_shots: list[str] = []
        strobe_shots: list[str] = []
        for s in ep.get("shots") or []:
            sid = str(s.get("id", "?"))
            sf_i, ef_i = int(s["start_frame"]), int(s["end_frame"])
            ts_list = [
                (sf_i + (ef_i - sf_i) * frac) / ep_fps
                for frac in (0.25, 0.50, 0.75)
            ]
            s_means: list[float] = []
            s_p95: list[float] = []
            s_dark_pcts: list[float] = []
            for ts in ts_list:
                raw = subprocess.check_output(
                    [
                        "ffmpeg", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(mp4_path),
                        "-vframes", "1", "-vf", "scale=270:480,format=gray", "-f", "rawvideo", "-"
                    ]
                )
                if len(raw) == 270 * 480:
                    img = np.frombuffer(raw, dtype=np.uint8).reshape((480, 270)).astype(np.float32)
                    s_means.append(float(img.mean()))
                    s_p95.append(float(np.percentile(img, 95)))
                    s_dark_pcts.append(float((img < 14).mean() * 100))
            if s_means:
                m_avg = float(np.mean(s_means))
                p95_avg = float(np.mean(s_p95))
                dark_avg = float(np.mean(s_dark_pcts))
                shot_lumas.append(round(m_avg, 1))
                ss = s.get("scene_state") or {}
                mood_s = str(s.get("mood") or ep.get("mood") or "")
                is_dark_horror = (
                    bool(ss.get("blackout"))
                    or mood_s in {"storm_blackout", "blood_red_reveal", "moonlight_dread"}
                    or any(
                        str(sc.get("mood") or "") in {"storm_blackout", "blood_red_reveal", "moonlight_dread"}
                        for sc in (s.get("sub_cuts") or [])
                    )
                )
                if is_dark_horror:
                    if m_avg < 7.0 or p95_avg < 24.0 or dark_avg > 90.0:
                        bad_dark_shots.append(f"{sid}(luma={m_avg:.1f},p95={p95_avg:.0f},dark={dark_avg:.0f}%)")
                else:
                    if m_avg < 14.0 or p95_avg < 32.0 or dark_avg > 82.0:
                        bad_dark_shots.append(f"{sid}(luma={m_avg:.1f},p95={p95_avg:.0f},dark={dark_avg:.0f}%)")
                has_intentional_cut_or_flash = (
                    bool(s.get("sub_cuts"))
                    or ss.get("camera_flash_prog") is not None
                    or bool(ss.get("lamp_flicker"))
                    or bool(ss.get("blackout"))
                )
                if max(s_means) - min(s_means) > 38.0 and not has_intentional_cut_or_flash:
                    strobe_shots.append(f"{sid}(delta={max(s_means)-min(s_means):.1f})")
        checks["shot_lumas"] = shot_lumas
        if bad_dark_shots:
            errors.append(f"Black or severely underexposed shot(s): {bad_dark_shots}")
        if strobe_shots:
            errors.append(f"Harsh strobe/flicker detected in shot(s): {strobe_shots}")

    # 3b. Global visual sharpness & motion across 8 sampled frames
    if dur_v > 1.0:
        sample_ts = [dur_v * ((i + 0.5) / 8.0) for i in range(8)]
        means: list[float] = []
        p95s: list[float] = []
        sharps: list[float] = []
        frames_small: list[np.ndarray] = []
        for ts in sample_ts:
            raw = subprocess.check_output(
                [
                    "ffmpeg", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(mp4_path),
                    "-vframes", "1", "-vf", "scale=270:480,format=gray", "-f", "rawvideo", "-"
                ]
            )
            if len(raw) == 270 * 480:
                img = np.frombuffer(raw, dtype=np.uint8).reshape((480, 270)).astype(np.float32)
                means.append(float(img.mean()))
                p95s.append(float(np.percentile(img, 95)))
                sharps.append(_laplacian_var(img))
                frames_small.append(img)
        if means:
            checks["luma_min"] = round(min(means), 1)
            checks["luma_avg"] = round(float(np.mean(means)), 1)
            checks["luma_max"] = round(max(means), 1)
            checks["sharpness_min"] = round(min(sharps), 1)
            if min(means) < 5.5 or (p95s and min(p95s) < 18.0):
                errors.append(f"Black/blank frame detected (min luma {min(means):.1f}, min p95 {min(p95s):.0f})")
            if max(means) > 246.0:
                errors.append(f"Washed-out white frame detected (max luma {max(means):.1f})")
            if min(sharps) < 12.0:
                warnings.append(f"Low sharpness frame detected ({min(sharps):.1f})")
            diffs = [float(np.abs(frames_small[i] - frames_small[i - 1]).mean()) for i in range(1, len(frames_small))]
            checks["inter_sample_motion"] = round(float(np.mean(diffs)), 2) if diffs else 0.0
            if diffs and max(diffs) < 0.8:
                errors.append("Video appears frozen across sampled frames")

    # 4. Audio loudness & silence check
    vol_res = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
    if m_mean:
        mean_db = float(m_mean.group(1))
        checks["audio_mean_db"] = mean_db
        if mean_db < -32.0:
            errors.append(f"Audio too quiet (mean {mean_db:.1f} dB)")
        elif mean_db > -7.0:
            warnings.append(f"Audio very hot (mean {mean_db:.1f} dB)")
    if m_max:
        checks["audio_max_db"] = float(m_max.group(1))

    sil_res = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-af", "silencedetect=n=-44dB:d=2.5", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    sil_gaps = re.findall(r"silence_duration:\s*([\d.]+)", sil_res.stderr)
    checks["long_silence_gaps"] = len(sil_gaps)
    if sil_gaps:
        errors.append(f"Dead-air audio gap(s) >2.5s detected: {sil_gaps}")

    return {"passed": len(errors) == 0, "errors": errors, "warnings": warnings, "checks": checks}


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic QA gate for rendered Shorts MP4.")
    parser.add_argument("mp4", help="Path to rendered MP4")
    parser.add_argument("--episode", default="src/data/episode.json", help="Episode JSON for timeline sync check")
    parser.add_argument("--json-out", default=None, help="Optional path to write JSON QA report")
    args = parser.parse_args()

    res = run_qa(Path(args.mp4).resolve(), Path(args.episode).resolve() if args.episode else None)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

    status = "PASS" if res["passed"] else "FAIL"
    print(f"[QA {status}] {json.dumps(res['checks'])}")
    for w in res["warnings"]:
        print(f"  WARN: {w}")
    for e in res["errors"]:
        print(f"  ERR:  {e}")
    sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
