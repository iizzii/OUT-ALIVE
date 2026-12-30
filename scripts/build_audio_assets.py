#!/usr/bin/env python3
"""Procedural Dark Atmospheric Music Beds & Thriller/Foley SFX Generator (100% Free, Deterministic).
Generates 5 looping 24s music beds in public/music/ and 12 horror/foley SFX in public/sfx/.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT / "public" / "music"
SFX_DIR = ROOT / "public" / "sfx"
SR = 24000


def _bandpass(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    X = np.fft.rfft(x)
    h = (1.0 / (1.0 + (lo / np.maximum(f, 1.0)) ** 4)) * (1.0 / (1.0 + (f / hi) ** 4))
    return np.fft.irfft(X * h, n=len(x)).astype(np.float32)


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    X = np.fft.rfft(x)
    h = 1.0 / (1.0 + (f / cutoff) ** 4)
    return np.fft.irfft(X * h, n=len(x)).astype(np.float32)


def _simple_reverb(sig: np.ndarray, wet: float = 0.32) -> np.ndarray:
    out = sig.copy()
    delays_ms = [37, 61, 97, 149, 211, 293]
    gains = [0.42, 0.34, 0.27, 0.21, 0.16, 0.11]
    for ms, g in zip(delays_ms, gains):
        d = int(ms * SR / 1000)
        if d < len(sig):
            out[d:] += sig[:-d] * (g * wet)
    return out


def _save_wav(path: Path, sig: np.ndarray, peak: float = 0.78, loop_fade: bool = False) -> None:
    sig = np.asarray(sig, dtype=np.float32)
    m = float(np.max(np.abs(sig)) + 1e-8)
    sig = (sig / m) * peak
    fade = int((0.12 if loop_fade else 0.008) * SR)
    fade = min(fade, len(sig) // 6)
    if fade > 1:
        r = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        sig[:fade] *= r
        sig[-fade:] *= r[::-1]
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, sig, SR)


def _music_box_note(freq: float, dur: float) -> np.ndarray:
    t = np.linspace(0, dur, int(dur * SR), endpoint=False, dtype=np.float32)
    # Slightly detuned metallic music-box tine
    sig = (
        np.sin(2 * np.pi * freq * t) * np.exp(-t * 2.4) * 0.65
        + np.sin(2 * np.pi * (freq * 2.004) * t) * np.exp(-t * 5.2) * 0.22
        + np.sin(2 * np.pi * (freq * 4.98) * t) * np.exp(-t * 14.0) * 0.12
    )
    attack = min(len(sig), int(0.004 * SR))
    sig[:attack] *= np.linspace(0, 1, attack, dtype=np.float32)
    return sig.astype(np.float32)


def _piano_chord(freqs: list[float], dur: float) -> np.ndarray:
    t = np.linspace(0, dur, int(dur * SR), endpoint=False, dtype=np.float32)
    acc = np.zeros_like(t)
    for f in freqs:
        acc += (
            np.sin(2 * np.pi * f * t) * np.exp(-t * 0.95) * 0.55
            + np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 2.2) * 0.22
            + np.sin(2 * np.pi * f * 3.0 * t) * np.exp(-t * 4.0) * 0.08
        )
    attack = min(len(acc), int(0.015 * SR))
    acc[:attack] *= np.linspace(0, 1, attack, dtype=np.float32)
    return acc


def build_music_beds(force: bool = False) -> list[Path]:
    rng = np.random.default_rng(707)
    dur = 24.0
    n_tot = int(dur * SR)
    tm = np.linspace(0, dur, n_tot, endpoint=False, dtype=np.float32)
    written: list[Path] = []

    # 1. eerie_music_box — Sparse soft low-passed haunted lullaby + warm dark sub-pad (non-grating!)
    p = MUSIC_DIR / "eerie_music_box.wav"
    if force or not p.exists():
        motif = [293.66, 349.23, 440.0, 466.16, 440.0, 329.63, 293.66, 261.63]
        mel = np.zeros(n_tot, dtype=np.float32)
        for idx, t_cur in enumerate(np.arange(0.4, dur - 2.0, 1.5)):
            freq = motif[idx % len(motif)] * (0.997 if idx % 4 == 3 else 1.0)
            note = _lowpass(_music_box_note(freq, 2.8), 1650.0)
            i0 = int(t_cur * SR)
            i1 = min(n_tot, i0 + len(note))
            mel[i0:i1] += note[: i1 - i0] * (0.34 if idx % 2 == 0 else 0.24)
        mel = _simple_reverb(mel, wet=0.72)
        drone = _lowpass(
            (
                np.sin(2 * np.pi * 73.42 * tm) * 0.44
                + np.sin(2 * np.pi * 110.0 * tm) * 0.24
                + np.sin(2 * np.pi * 146.83 * tm) * 0.14
            )
            * (0.72 + 0.28 * np.sin(2 * np.pi * (1.0 / 12.0) * tm)),
            380.0,
        )
        air = _bandpass(rng.standard_normal(n_tot).astype(np.float32), 140, 440) * 0.10
        _save_wav(p, mel * 0.48 + drone * 0.52 + air, peak=0.62, loop_fade=True)
        written.append(p)

    # 2. midnight_drone — Cold unsettling sub-drone + hollow street wind
    p = MUSIC_DIR / "midnight_drone.wav"
    if force or not p.exists():
        swell = 0.65 + 0.35 * np.sin(2 * np.pi * (1.0 / 8.0) * tm)
        drone = (
            np.sin(2 * np.pi * 55.0 * tm) * 0.48
            + np.sin(2 * np.pi * 82.41 * tm) * 0.28
            + np.sin(2 * np.pi * 130.81 * tm) * 0.15
            + np.sin(2 * np.pi * 134.0 * tm) * 0.10  # eerie beating dissonance
        ) * swell
        wind = _bandpass(rng.standard_normal(n_tot).astype(np.float32), 140, 620) * (
            0.22 + 0.14 * np.sin(2 * np.pi * (1.0 / 6.0) * tm + 1.2)
        )
        _save_wav(p, _lowpass(drone, 420) + wind, peak=0.65, loop_fade=True)
        written.append(p)

    # 3. ticking_dread — Grandfather clock ticks + tightening bass tension
    p = MUSIC_DIR / "ticking_dread.wav"
    if force or not p.exists():
        drone = (
            np.sin(2 * np.pi * 49.0 * tm) * 0.48
            + np.sin(2 * np.pi * 73.42 * tm) * 0.26
            + np.sin(2 * np.pi * 146.83 * tm) * 0.12
        ) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.125 * tm))
        ticks = np.zeros(n_tot, dtype=np.float32)
        for k, sec in enumerate(np.arange(0.0, dur, 0.5)):
            i0 = int(sec * SR)
            nt = min(int(0.04 * SR), n_tot - i0)
            tt = np.linspace(0, nt / SR, nt, endpoint=False, dtype=np.float32)
            lo_f, hi_f = (1600, 4200) if k % 2 == 0 else (1100, 3000)
            ticks[i0 : i0 + nt] += _bandpass(rng.standard_normal(nt).astype(np.float32), lo_f, hi_f) * np.exp(-tt * 115) * 0.55
        _save_wav(p, drone * 0.58 + _simple_reverb(ticks, 0.28) * 0.42, peak=0.68, loop_fade=True)
        written.append(p)

    # 4. winter_hollow — Icy winter chimes + frosty night wind (Christmas/snow towns)
    p = MUSIC_DIR / "winter_hollow.wav"
    if force or not p.exists():
        notes = [523.25, 622.25, 783.99, 698.46, 587.33, 466.16]
        chimes = np.zeros(n_tot, dtype=np.float32)
        for i, sec in enumerate(np.arange(0.3, dur - 2.0, 1.5)):
            note = _music_box_note(notes[i % len(notes)], 2.8)
            i0 = int(sec * SR)
            i1 = min(n_tot, i0 + len(note))
            chimes[i0:i1] += note[: i1 - i0] * 0.42
        chimes = _simple_reverb(chimes, wet=0.62)
        pad = (np.sin(2 * np.pi * 65.41 * tm) * 0.42 + np.sin(2 * np.pi * 98.0 * tm) * 0.26) * (
            0.7 + 0.3 * np.sin(2 * np.pi * (1.0 / 12.0) * tm)
        )
        wind = _bandpass(rng.standard_normal(n_tot).astype(np.float32), 260, 1200) * 0.16
        _save_wav(p, chimes * 0.52 + pad * 0.38 + wind, peak=0.66, loop_fade=True)
        written.append(p)

    # 5. liminal_piano — Warm dark cinematic upright piano chords + deep minor sub-pad
    p = MUSIC_DIR / "liminal_piano.wav"
    if force or not p.exists():
        chords = [
            [146.83, 220.0, 261.63, 329.63],  # Dm9
            [116.54, 174.61, 220.0, 293.66],  # Bbmaj7
            [130.81, 196.0, 233.08, 293.66],  # Cm9
            [110.0, 164.81, 220.0, 277.18],   # A7 eerie resolve
        ]
        piano = np.zeros(n_tot, dtype=np.float32)
        for i in range(6):
            ch = _lowpass(_piano_chord(chords[i % len(chords)], 4.2), 1400.0)
            i0 = int(i * 4.0 * SR)
            i1 = min(n_tot, i0 + len(ch))
            piano[i0:i1] += ch[: i1 - i0] * 0.44
        piano = _simple_reverb(piano, wet=0.72)
        sub_pad = _lowpass(
            (np.sin(2 * np.pi * 73.42 * tm) * 0.42 + np.sin(2 * np.pi * 110.0 * tm) * 0.22)
            * (0.7 + 0.3 * np.sin(2 * np.pi * (1.0 / 12.0) * tm)),
            320.0,
        )
        air = _bandpass(rng.standard_normal(n_tot).astype(np.float32), 120, 460) * 0.08
        _save_wav(p, piano * 0.56 + sub_pad * 0.44 + air, peak=0.62, loop_fade=True)
        written.append(p)

    return written


def build_sfx_library(force: bool = False) -> list[Path]:
    rng = np.random.default_rng(909)
    written: list[Path] = []

    def mk(name: str, dur: float, fn, peak: float = 0.82) -> None:
        p = SFX_DIR / f"{name}.wav"
        if not force and p.exists():
            return
        t = np.linspace(0, dur, int(dur * SR), endpoint=False, dtype=np.float32)
        sig = fn(t)
        _save_wav(p, sig, peak=peak, loop_fade=False)
        written.append(p)

    # 1. door_creak — resonant slow timber groan
    mk(
        "door_creak",
        1.15,
        lambda t: _simple_reverb(
            (
                np.sin(2 * np.pi * (185 + 95 * np.sin(2.8 * t) + 18 * np.sin(28 * t)) * t) * 0.5
                + np.sin(2 * np.pi * (372 + 190 * np.sin(2.8 * t)) * t) * 0.25
                + _bandpass(rng.standard_normal(len(t)).astype(np.float32), 300, 1400) * 0.2
            )
            * np.sin(np.pi * t / 1.15) ** 0.8,
            0.35,
        ),
    )

    # 2. midnight_chime — deep haunting clocktower / grandfather bell toll
    mk(
        "midnight_chime",
        2.6,
        lambda t: _simple_reverb(
            (
                np.sin(2 * np.pi * 130.81 * t) * np.exp(-t * 1.1) * 0.65
                + np.sin(2 * np.pi * 261.63 * t) * np.exp(-t * 1.5) * 0.35
                + np.sin(2 * np.pi * 311.13 * t) * np.exp(-t * 1.9) * 0.24
                + np.sin(2 * np.pi * 524.5 * t) * np.exp(-t * 2.8) * 0.16
                + _bandpass(rng.standard_normal(len(t)).astype(np.float32), 900, 3200) * np.exp(-t * 38) * 0.45
            ),
            0.55,
        ),
    )

    # 3. heavy_knock — 3 resonant hollow front-door knocks
    def _knocks(t: np.ndarray) -> np.ndarray:
        out = np.zeros_like(t)
        for off in [0.05, 0.42, 0.80]:
            mask = t >= off
            dt = np.maximum(0.0, t - off)
            hit = (
                np.sin(2 * np.pi * (135 * np.exp(-dt * 18) + 68) * dt) * np.exp(-dt * 16) * 0.85
                + _bandpass(rng.standard_normal(len(t)).astype(np.float32), 180, 1100) * np.exp(-dt * 24) * 0.45
            )
            out += np.where(mask, hit, 0.0)
        return _simple_reverb(out, 0.45)

    mk("heavy_knock", 1.55, _knocks)

    # 4. sub_boom — deep cinematic horror twist bass drop
    mk(
        "sub_boom",
        1.75,
        lambda t: (
            np.sin(2 * np.pi * (76 * np.exp(-t * 2.8) + 31) * t) * np.exp(-t * 1.9) * 0.90
            + _bandpass(rng.standard_normal(len(t)).astype(np.float32), 45, 360) * np.exp(-t * 3.8) * 0.45
        ),
        peak=0.88,
    )

    # 5. heartbeat — tense double lub-dub thump
    def _hb(t: np.ndarray) -> np.ndarray:
        out = np.zeros_like(t)
        for off, amp in [(0.04, 1.0), (0.28, 0.72), (0.92, 0.95), (1.16, 0.68)]:
            dt = np.maximum(0.0, t - off)
            thump = np.sin(2 * np.pi * (58 * np.exp(-dt * 12) + 34) * dt) * np.exp(-dt * 14) * amp
            out += np.where(t >= off, thump, 0.0)
        return out

    mk("heartbeat", 1.7, _hb)

    # 6. footsteps_snow — 4 soft wintry snow crunches
    def _steps(t: np.ndarray) -> np.ndarray:
        out = np.zeros_like(t)
        for off in [0.05, 0.46, 0.88, 1.30]:
            dt = np.maximum(0.0, t - off)
            crunch = (
                _bandpass(rng.standard_normal(len(t)).astype(np.float32), 550, 3800)
                * np.exp(-dt * 14)
                * (1.0 - np.exp(-dt * 95))
            )
            out += np.where(t >= off, crunch, 0.0)
        return out

    mk("footsteps_snow", 1.75, _steps, peak=0.72)

    # 7. camera_shutter — mechanical Polaroid click + high flash capacitor charge whine
    def _shutter(t: np.ndarray) -> np.ndarray:
        click1 = _bandpass(rng.standard_normal(len(t)).astype(np.float32), 1400, 6200) * np.exp(-t * 95) * 0.95
        dt2 = np.maximum(0.0, t - 0.09)
        click2 = np.where(
            t >= 0.09,
            _bandpass(rng.standard_normal(len(t)).astype(np.float32), 900, 4000) * np.exp(-dt2 * 70) * 0.7,
            0.0,
        )
        whine = np.where(t >= 0.12, np.sin(2 * np.pi * (2400 + 2200 * np.minimum(1.0, (t - 0.12) / 0.7)) * t) * 0.11 * np.exp(-(t - 0.12) * 2.2), 0.0)
        return click1 + click2 + whine

    mk("camera_shutter", 0.95, _shutter)

    # 8. whisper_wind — hollow eerie midnight wind swell
    mk(
        "whisper_wind",
        1.9,
        lambda t: _bandpass(rng.standard_normal(len(t)).astype(np.float32), 190, 960)
        * (np.sin(np.pi * t / 1.9) ** 1.35)
        * (0.7 + 0.3 * np.sin(2 * np.pi * 1.4 * t)),
        peak=0.72,
    )

    # 9. ribbon_snap — sharp taut pull + snap
    mk(
        "ribbon_snap",
        0.55,
        lambda t: (
            _bandpass(rng.standard_normal(len(t)).astype(np.float32), 800, 4800) * np.exp(-t * 28) * 0.9
            + np.sin(2 * np.pi * (420 * np.exp(-t * 16) + 120) * t) * np.exp(-t * 22) * 0.55
        ),
    )

    # 10. static_glitch — brief VHS analog hum & crackle
    mk(
        "static_glitch",
        0.48,
        lambda t: (
            _bandpass(rng.standard_normal(len(t)).astype(np.float32), 400, 5200) * (0.4 + 0.6 * (np.sin(2 * np.pi * 18 * t) > 0))
            + np.sin(2 * np.pi * 60 * t) * 0.35
        )
        * np.sin(np.pi * t / 0.48),
    )

    # 11. gasp_sting — dissonant horror string riser + sudden impact
    mk(
        "gasp_sting",
        1.25,
        lambda t: _simple_reverb(
            (
                np.sin(2 * np.pi * (440 + 480 * (t / 1.25) ** 2) * t)
                + np.sin(2 * np.pi * (466.16 + 505 * (t / 1.25) ** 2) * t) * 0.85
            )
            * ((t / 1.25) ** 1.8)
            * np.where(t < 1.12, 1.0, np.exp(-(t - 1.12) * 35)),
            0.4,
        ),
    )

    # 12. clock_tick — 3 sharp eerie ticks
    def _ticks(t: np.ndarray) -> np.ndarray:
        out = np.zeros_like(t)
        for k, off in enumerate([0.05, 0.55, 1.05]):
            dt = np.maximum(0.0, t - off)
            lo_f, hi_f = (1800, 5400) if k % 2 == 0 else (1200, 3800)
            out += np.where(t >= off, _bandpass(rng.standard_normal(len(t)).astype(np.float32), lo_f, hi_f) * np.exp(-dt * 120), 0.0)
        return out

    mk("clock_tick", 1.35, _ticks, peak=0.76)

    return written


def ensure_all_audio_assets(force: bool = False) -> tuple[list[Path], list[Path]]:
    return build_music_beds(force=force), build_sfx_library(force=force)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate procedural dark music beds and horror SFX.")
    parser.add_argument("--force", action="store_true", help="Regenerate existing WAV files.")
    args = parser.parse_args()
    m, s = ensure_all_audio_assets(force=args.force)
    print(f"Audio assets ready: {len(m)} music beds generated, {len(s)} SFX generated.")


if __name__ == "__main__":
    main()
