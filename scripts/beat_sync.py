#!/usr/bin/env python3
"""Librosa + Video Shotcraft Least-Squares Beat-Grid Analysis & Audio-Reactive Energy Extractor.

Fits an equidistant beat grid (t_i = t0 + i * T) over librosa beat detections (avoiding
beat_track's noisy scalar tempo estimate), computes a deterministic 10 Hz RMS energy curve
for parallel Remotion/Three.js shards, and snaps sub_cuts & SFX triggers onto nearby beats.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np


def _fallback_grid(total_sec: float, fps: int, bpm: float = 92.0) -> dict[str, Any]:
    period = 60.0 / bpm
    beat_frames = [int(round(t * fps)) for t in np.arange(0.0, max(0.5, total_sec), period)]
    n_samples = max(1, int(round(total_sec * 10)))
    return {
        "bpm": round(bpm, 2),
        "beat_frames": beat_frames,
        "energy_hz": 10,
        "energy_curve": [0.35] * min(1200, n_samples),
    }


def analyze_audio_sync(
    music_wav: Path,
    final_mp3: Path,
    total_sec: float,
    fps: int = 30,
) -> dict[str, Any]:
    """Extract least-squares fitted beat_frames from music_wav and 10 Hz RMS energy from final_mp3."""
    if total_sec <= 0.2:
        return _fallback_grid(max(1.0, total_sec), fps)

    try:
        import librosa
        import soundfile as sf
    except Exception as exc:
        print(f"[BeatSync] librosa unavailable ({exc}); using fallback 92 BPM grid.")
        return _fallback_grid(total_sec, fps)

    sr_target = 22050
    bpm = 92.0
    beat_frames: list[int] = []

    # 1. Beat tracking + Video Shotcraft least-squares linear grid fit on the music bed
    try:
        if music_wav.exists():
            y_mus, sr = sf.read(str(music_wav), dtype="float32")
            if y_mus.ndim > 1:
                y_mus = y_mus.mean(axis=1)
            if sr != sr_target:
                y_mus = librosa.resample(y_mus, orig_sr=sr, target_sr=sr_target)
            # Loop music seamlessly to match episode duration (capped at 180s for fast analysis)
            need = int(round(min(180.0, total_sec) * sr_target))
            if len(y_mus) > 0 and len(y_mus) < need:
                reps = int(np.ceil(need / len(y_mus)))
                y_mus = np.tile(y_mus, reps)[:need]
            else:
                y_mus = y_mus[:need]

            _, beats = librosa.beat.beat_track(y=y_mus, sr=sr_target, tightness=400, units="time")
            beats = np.asarray(beats, dtype=np.float64)
            if len(beats) >= 4:
                idx = np.arange(len(beats), dtype=np.float64)
                A = np.vstack([idx, np.ones_like(idx)]).T
                (period, t0), *_ = np.linalg.lstsq(A, beats, rcond=None)
                fit_bpm = 60.0 / max(1e-4, float(period))
                if 45.0 <= fit_bpm <= 190.0:
                    bpm = fit_bpm
                    phase = float(t0) % float(period)
                    t_grid = np.arange(phase, total_sec, float(period))
                    beat_frames = [int(round(t * fps)) for t in t_grid if 0.0 <= t <= total_sec]
                else:
                    beat_frames = [int(round(float(t) * fps)) for t in beats if 0.0 <= t <= total_sec]
                    if len(beats) >= 2:
                        est = 60.0 / max(1e-3, float(np.median(np.diff(beats))))
                        if 40.0 <= est <= 220.0:
                            bpm = est
    except Exception as exc:
        print(f"[BeatSync] Beat fit warning ({exc}); using default grid.")

    if not beat_frames:
        period = 60.0 / bpm
        beat_frames = [int(round(t * fps)) for t in np.arange(0.0, total_sec, period)]

    # 2. Deterministic 10 Hz RMS energy curve from mastered mix (or music fallback)
    energy_hz = 10
    energy_curve: list[float] = []
    try:
        src = final_mp3 if final_mp3.exists() else music_wav
        y_mix, _ = librosa.load(str(src), sr=sr_target, mono=True, duration=min(180.0, total_sec + 0.5))
        hop = max(256, int(round(sr_target / energy_hz)))
        frame_len = hop * 2
        rms = librosa.feature.rms(y=y_mix, frame_length=frame_len, hop_length=hop, center=True)[0]
        if len(rms) > 0:
            p98 = float(np.percentile(rms, 98)) + 1e-6
            norm = np.clip(rms / p98, 0.0, 1.0)
            target_n = min(1200, max(1, int(round(total_sec * energy_hz))))
            xs_src = np.linspace(0.0, 1.0, len(norm))
            xs_dst = np.linspace(0.0, 1.0, target_n)
            energy_curve = [round(float(v), 3) for v in np.interp(xs_dst, xs_src, norm)]
    except Exception as exc:
        print(f"[BeatSync] Energy curve warning ({exc}); using flat curve.")
        energy_curve = [0.35] * min(1200, max(1, int(round(total_sec * energy_hz))))

    return {
        "bpm": round(float(bpm), 2),
        "beat_frames": beat_frames,
        "energy_hz": energy_hz,
        "energy_curve": energy_curve,
    }


def snap_episode_cuts_to_beats(
    ep: dict[str, Any],
    beat_frames: list[int],
    max_snap_frames: int = 8,
) -> int:
    """Snap sub_cuts and shot SFX triggers gently to the nearest fitted beat frame."""
    if not beat_frames:
        return 0
    bf_arr = np.asarray(beat_frames, dtype=np.int32)
    snapped = 0

    for shot in ep.get("shots") or []:
        sf_i = int(shot.get("start_frame", 0))
        ef_i = int(shot.get("end_frame", sf_i))
        span = ef_i - sf_i
        if span <= 12:
            continue

        for sc in shot.get("sub_cuts") or []:
            prog = float(sc.get("at_prog", 0.55))
            raw_f = sf_i + span * prog
            idx = int(np.argmin(np.abs(bf_arr - raw_f)))
            near_f = int(bf_arr[idx])
            if abs(near_f - raw_f) <= max_snap_frames:
                new_prog = (near_f - sf_i) / span
                if 0.18 <= new_prog <= 0.86:
                    sc["at_prog"] = round(new_prog, 3)
                    snapped += 1

        if str(shot.get("sfx", "none") or "none") != "none":
            s_prog = float(shot.get("sfx_at_prog", 0.10))
            raw_f = sf_i + span * s_prog
            idx = int(np.argmin(np.abs(bf_arr - raw_f)))
            near_f = int(bf_arr[idx])
            if abs(near_f - raw_f) <= max_snap_frames:
                new_prog = (near_f - sf_i) / span
                if 0.04 <= new_prog <= 0.90:
                    shot["sfx_at_prog"] = round(new_prog, 3)
                    snapped += 1

    return snapped


def enrich_episode_with_beats(
    ep: dict[str, Any],
    music_wav: Path,
    final_mp3: Path,
) -> dict[str, Any]:
    """Attach audio_sync (BPM, beat_frames, 10Hz energy_curve) and snap sub_cuts/SFX onto beats."""
    fps = int(ep.get("fps", 30) or 30)
    total_frames = int(ep.get("duration_frames", 0) or 0)
    total_sec = total_frames / max(1, fps)
    sync = analyze_audio_sync(music_wav, final_mp3, total_sec, fps=fps)
    ep["audio_sync"] = sync
    snapped = snap_episode_cuts_to_beats(ep, sync["beat_frames"])
    print(f"[BeatSync] bpm={sync['bpm']:.1f} | beats={len(sync['beat_frames'])} | snapped={snapped}")
    return sync
