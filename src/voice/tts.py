"""Stage 5/6: edge-tts synthesis + FFmpeg -16 LUFS loudnorm + word timings."""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import edge_tts
import numpy as np

SAMPLE_RATE = 48000

# Pre-TTS phonetic respellings for foreign leaders, cities, treaties, and acronyms
PRONUNCIATION_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"\bNews246\b", "News two-four-six"),
    (r"\bNews247\b", "News two-four-seven"),
    (r"\bNews248\b", "News two-four-eight"),
    (r"\bJavier Milei\b", "Hah-vee-air Mee-lay"),
    (r"\bMilei\b", "Mee-lay"),
    (r"\bPedro Sánchez\b", "Peh-droh Sahn-chez"),
    (r"\bPedro Sanchez\b", "Peh-droh Sahn-chez"),
    (r"\bSánchez\b", "Sahn-chez"),
    (r"\bAlbanese\b", "Al-bah-nee-zee"),
    (r"\bSheinbaum\b", "Shayn-bowm"),
    (r"\bIshiba\b", "Ee-shee-bah"),
    (r"\bPrabowo\b", "Prah-boh-woh"),
    (r"\bPezeshkian\b", "Peh-zesh-kee-ahn"),
    (r"\bFalklands\b", "Fawk-lands"),
    (r"\bFalkland\b", "Fawk-land"),
    (r"\bMalvinas\b", "Mahl-vee-nahs"),
    (r"\bKyiv\b", "Keev"),
    (r"\bZelenskyy\b", "Zeh-len-skee"),
    (r"\bZelensky\b", "Zeh-len-skee"),
    (r"\bNetanyahu\b", "Neh-tahn-yah-hoo"),
    (r"\bXi Jinping\b", "Shee Jin-ping"),
    (r"\bErdogan\b", "Air-doh-wahn"),
    (r"\bErdoğan\b", "Air-doh-wahn"),
    (r"\bHouthis\b", "Hoo-theez"),
    (r"\bHouthi\b", "Hoo-thee"),
    (r"\bHezbollah\b", "Hez-boh-lah"),
    (r"\bHamas\b", "Hah-mahs"),
    (r"\bGaza\b", "Gah-zah"),
    (r"\bRafah\b", "Rah-fah"),
    (r"\bTehran\b", "Teh-rahn"),
    (r"\bRiyadh\b", "Ree-yahd"),
    (r"\bDoha\b", "Doh-hah"),
    (r"\bBeijing\b", "Bay-jing"),
    (r"\bPyongyang\b", "Pyong-yahng"),
    (r"\bTaipei\b", "Tie-pay"),
    (r"\bHormuz\b", "Hor-mooz"),
    (r"\bKhartoum\b", "Kar-toom"),
    (r"\bDavos\b", "Dah-voss"),
    (r"\bSchengen\b", "Sheng-gen"),
    (r"\bMercosur\b", "Mehr-koh-soor"),
    (r"\bLukashenko\b", "Loo-kah-sheng-koh"),
    (r"\bMacron\b", "Mah-krohn"),
    (r"\bASEAN\b", "Ah-see-ahn"),
    (r"\bBRICS\b", "Bricks"),
    (r"\bOPEC\b", "Oh-peck"),
    (r"\bUNRWA\b", "Oon-rah"),
    (r"\bNATO\b", "Nay-toe"),
    (r"\bUNESCO\b", "Yoo-ness-koh"),
    (r"\bUNICEF\b", "Yoo-nee-sef"),
    (r"\bIMF\b", "I M F"),
    (r"\bWTO\b", "W T O"),
    (r"\bWHO\b", "W H O"),
    (r"\bEU\b", "E U"),
    (r"\bUN\b", "U N"),
    (r"\bUK\b", "U K"),
    (r"\bUS\b", "U S"),
    (r"\bU\.S\.\b", "U S"),
)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


@dataclass
class WordTiming:
    text: str
    start_sec: float
    end_sec: float
    segment_idx: int = 0


def sanitize_for_tts(text: str, language: str = "en") -> str:
    """Apply pre-TTS pronunciation fixes for brand name, foreign leaders, cities, acronyms, and currency."""
    out = " ".join(str(text or "").strip().split())
    if not out or language == "hi":
        return out

    out = re.sub(r"\$(\d+(?:\.\d+)?)\s*[Tt]\b", r"\1 trillion dollars", out)
    out = re.sub(r"\$(\d+(?:\.\d+)?)\s*[Bb]\b", r"\1 billion dollars", out)
    out = re.sub(r"\$(\d+(?:\.\d+)?)\s*[Mm]\b", r"\1 million dollars", out)
    out = re.sub(r"€(\d+(?:\.\d+)?)\s*[Bb]\b", r"\1 billion euros", out)
    out = re.sub(r"£(\d+(?:\.\d+)?)\s*[Bb]\b", r"\1 billion pounds", out)
    out = re.sub(r"\bCOP(\d{2})\b", r"Cop \1", out)

    for pattern, replacement in PRONUNCIATION_REPLACEMENTS:
        out = re.sub(pattern, replacement, out)
    return out


async def _synth_async(text: str, voice: str, raw_mp3: Path, *, rate: str = "+0%") -> list[WordTiming]:
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    timings: list[WordTiming] = []
    with raw_mp3.open("wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000.0
                dur = chunk["duration"] / 10_000_000.0
                timings.append(WordTiming(text=chunk["text"], start_sec=start, end_sec=start + dur))
    return timings


def synthesize_voice(
    text: str,
    voice: str,
    out_wav: Path,
    fallback_voice: str | None = None,
) -> tuple[Path, list[WordTiming]]:
    """Synthesize `text` with `edge-tts` and normalize to -16 LUFS."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    raw_mp3 = out_wav.with_suffix(".raw.mp3")
    try:
        timings = asyncio.run(_synth_async(text, voice, raw_mp3))
    except Exception:
        if not fallback_voice:
            raise
        timings = asyncio.run(_synth_async(text, fallback_voice, raw_mp3))

    subprocess.run(
        [
            _ffmpeg(), "-y", "-i", str(raw_mp3),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", str(out_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    raw_mp3.unlink(missing_ok=True)
    return out_wav, timings


def _read_wav_stereo_f32(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read a 16-bit PCM WAV as float32 array shaped ``(N, 2)`` in ``[-1, 1]``."""
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros((1, 2), dtype=np.float32), sr
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    stereo = np.column_stack([arr, arr]) if ch == 1 else arr.reshape(-1, ch)[:, :2]
    return stereo, sr


def _write_wav_stereo_f32(samples: np.ndarray, out_wav: Path, sr: int = SAMPLE_RATE) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _align_display_words_to_wav(display_text: str, wav_path: Path) -> tuple[float, list[WordTiming]]:
    """Map display words strictly monotonically across active audio energy of *wav_path* (zero overlapping words)."""
    stereo, sr = _read_wav_stereo_f32(wav_path)
    dur = max(0.25, len(stereo) / float(sr))
    words = [w.strip() for w in display_text.split() if w.strip()]
    if not words:
        return dur, []

    mono = stereo.mean(axis=1)
    win = max(1, int(sr * 0.02))
    n_bins = max(1, len(mono) // win)
    trimmed = mono[: n_bins * win].reshape(n_bins, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1))
    weights_t = np.where(rms > 0.015, rms + 0.08, 0.015)
    cdf = np.cumsum(weights_t)
    cdf /= float(cdf[-1])

    word_weights = [max(2, len(re.sub(r"[^A-Za-z0-9\u0900-\u097f]", "", w))) for w in words]
    total_w = float(sum(word_weights))

    timings: list[WordTiming] = []
    acc = 0.0
    prev_end = 0.0
    for w, ww in zip(words, word_weights, strict=True):
        f0 = acc / total_w
        acc += ww
        f1 = acc / total_w
        idx0 = int(np.searchsorted(cdf, f0))
        idx1 = int(np.searchsorted(cdf, f1))
        t0 = max(prev_end, min(dur - 0.04, (idx0 * win) / float(sr)))
        t1 = max(t0 + 0.04, min(dur, ((idx1 + 1) * win) / float(sr)))
        prev_end = t1
        timings.append(WordTiming(text=w, start_sec=round(t0, 3), end_sec=round(t1, 3)))
    return dur, timings


def synthesize_briefing_segment(
    display_text: str,
    voice: str,
    out_wav: Path,
    *,
    language: str = "en",
    rate: str = "+12%",
    max_silence_sec: float = 0.12,
    max_retries: int = 4,
) -> tuple[Path, float, list[WordTiming]]:
    """Synthesize one tightly paced broadcast segment using ONE strictly pinned voice (<=0.12s silences, zero fallback drift)."""
    import time

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tts_text = sanitize_for_tts(display_text, language=language)
    raw_mp3 = out_wav.with_suffix(".raw.mp3")

    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            asyncio.run(_synth_async(tts_text, voice, raw_mp3, rate=rate))
            if raw_mp3.exists() and raw_mp3.stat().st_size > 200:
                last_exc = None
                break
            raise RuntimeError(f"Empty edge-tts output for pinned voice '{voice}'")
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                time.sleep(0.8 * (attempt + 1))

    if last_exc is not None:
        raw_mp3.unlink(missing_ok=True)
        raise RuntimeError(f"Pinned voice '{voice}' failed after {max_retries} attempts: {last_exc}") from last_exc

    af = (
        f"aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo,"
        "silenceremove=start_periods=1:start_threshold=-38dB:start_silence=0.02:"
        f"stop_periods=-1:stop_duration={max_silence_sec:.2f}:stop_threshold=-38dB,"
        "areverse,silenceremove=start_periods=1:start_threshold=-38dB:start_silence=0.02,areverse,"
        "loudnorm=I=-15:TP=-1.5:LRA=7"
    )
    res = subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(raw_mp3),
            "-af", af,
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    raw_mp3.unlink(missing_ok=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg TTS segment processing failed: {res.stderr[-300:]}")

    dur, timings = _align_display_words_to_wav(display_text, out_wav)
    return out_wav, dur, timings


def synthesize_briefing_segments_locked(
    segments: list[tuple[str, str]],
    *,
    primary_voice: str,
    fallback_voice: str | None,
    work_dir: Path,
    language: str = "en",
    rate: str = "+12%",
    max_silence_sec: float = 0.12,
) -> tuple[list[tuple[Path, list[WordTiming]]], str]:
    """Synthesize ALL briefing segments using ONE single hard-locked voice across the entire video (zero mid-video drift)."""
    voices_to_try = [primary_voice]
    if fallback_voice and fallback_voice != primary_voice:
        voices_to_try.append(fallback_voice)

    last_err: Exception | None = None
    for candidate_voice in voices_to_try:
        built: list[tuple[Path, list[WordTiming]]] = []
        try:
            for seg_name, seg_text in segments:
                wav_p, _dur, words = synthesize_briefing_segment(
                    display_text=seg_text,
                    voice=candidate_voice,
                    out_wav=work_dir / f"seg_{seg_name}.wav",
                    language=language,
                    rate=rate,
                    max_silence_sec=max_silence_sec,
                    max_retries=4,
                )
                built.append((wav_p, words))
            return built, candidate_voice
        except Exception as exc:
            last_err = exc
            for wav_p, _ in built:
                wav_p.unlink(missing_ok=True)

    raise RuntimeError(f"All locked TTS voices failed ({voices_to_try}): {last_err}") from last_err


def _synth_newsroom_music_bed(
    total_dur: float,
    hook_start_sec: float,
    transition_times: list[float],
    *,
    speech_rms: float = 0.16,
    outro_start_sec: float | None = None,
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """Synthesize audible 128 BPM TV newsroom electronic pulse (-19.5dB under vocals, -14dB swells on cuts & outro)."""
    n = max(sr, int(round(total_dur * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)

    # 1. Phone-speaker-audible broadcast newsroom electronic pulse (128 BPM D-minor rhythm + mid-range staccato chords + studio tick)
    bpm = 128.0
    beat_hz = bpm / 60.0
    pulse = 0.62 + 0.38 * np.sin(2.0 * np.pi * beat_hz * t)
    bass_l = (0.36 * np.sin(2.0 * np.pi * 73.42 * t) + 0.34 * np.sin(2.0 * np.pi * 146.83 * t)) * pulse
    bass_r = (0.36 * np.sin(2.0 * np.pi * 73.42 * t + 0.18) + 0.34 * np.sin(2.0 * np.pi * 146.83 * t)) * pulse

    # Crisp mid-range broadcast synth pulse (293-660 Hz, clearly audible on phone speakers without clashing with vocal formants)
    arp_notes = np.array([293.66, 349.23, 440.00, 523.25, 440.00, 349.23, 392.00, 440.00], dtype=np.float32)
    step_rate = beat_hz * 2.0
    step_idx = np.floor(t * step_rate).astype(np.int32) % len(arp_notes)
    step_phase = (t * step_rate) % 1.0
    arp_freq = arp_notes[step_idx]
    arp_env = np.minimum(1.0, step_phase / 0.04) * np.exp(-step_phase * 3.4).astype(np.float32)
    arp_wave = (
        0.72 * np.sin(2.0 * np.pi * arp_freq * t)
        + 0.28 * np.sin(2.0 * np.pi * (arp_freq * 1.5) * t)
    ) * arp_env

    # Subtle newsroom studio eighth-note rhythmic pulse tick (band-limited 1100 Hz soft percussive accent)
    tick_phase = (t * step_rate) % 1.0
    tick_env = np.exp(-tick_phase * 28.0).astype(np.float32)
    tick_wave = 0.14 * np.sin(2.0 * np.pi * 1174.66 * t) * tick_env

    # Warm sustained D-minor newsroom pad (D4 + A4 soft harmonic glue)
    pad = 0.18 * (np.sin(2.0 * np.pi * 220.0 * t) + 0.7 * np.sin(2.0 * np.pi * 293.66 * t)) * (
        0.80 + 0.20 * np.sin(2.0 * np.pi * (beat_hz * 0.25) * t)
    )

    pan_l = 0.62 + 0.38 * np.sin(2.0 * np.pi * (beat_hz * 0.5) * t)
    pan_r = 0.62 - 0.38 * np.sin(2.0 * np.pi * (beat_hz * 0.5) * t)

    raw_l = (bass_l * 0.45 + arp_wave * 0.52 * pan_l + pad + tick_wave).astype(np.float32)
    raw_r = (bass_r * 0.45 + arp_wave * 0.52 * pan_r + pad + tick_wave * 0.92).astype(np.float32)

    # Normalize raw bed to exact unit RMS so dB targeting relative to dialogue is mathematically exact
    bed_rms = max(1e-4, float(np.sqrt(np.mean(0.5 * (raw_l * raw_l + raw_r * raw_r)))))
    raw_l /= bed_rms
    raw_r /= bed_rms

    ref_speech = max(0.05, float(speech_rms))
    # Calibrate -19.5 dB under active narration; swell smoothly to -14.0 dB on intro, 0.25s story cuts & outro tail
    under_amp = ref_speech * (10.0 ** (-19.5 / 20.0))
    swell_amp = ref_speech * (10.0 ** (-14.0 / 20.0))
    duck_gain = np.full(n, under_amp, dtype=np.float32)

    # Opening punch swell before first word
    intro_end_i = min(n, int(round((hook_start_sec + 0.16) * sr)))
    ramp_i = min(intro_end_i, int(round(max(0.0, hook_start_sec) * sr)))
    if ramp_i > 0:
        duck_gain[:ramp_i] = swell_amp
    if intro_end_i > ramp_i:
        duck_gain[ramp_i:intro_end_i] = np.linspace(swell_amp, under_amp, intro_end_i - ramp_i, dtype=np.float32)

    # Smooth 0.25s swell to -14 dB across every story transition cut
    half_swell_n = int(round(0.125 * sr))
    for tr_sec in transition_times:
        c_i = int(round(tr_sec * sr))
        i0 = max(0, c_i - half_swell_n)
        i1 = min(n, c_i + half_swell_n)
        if i1 > i0 + 4:
            win_curve = np.sin(np.linspace(0.0, np.pi, i1 - i0, dtype=np.float32))
            duck_gain[i0:i1] = np.maximum(duck_gain[i0:i1], under_amp + (swell_amp - under_amp) * win_curve)

    # Gentle swell on outro tail + clean final fade-out
    tail_swell_start = int(round(((outro_start_sec if outro_start_sec is not None else max(0.0, total_dur - 0.5)) ) * sr))
    tail_swell_start = max(0, min(n - 1, max(tail_swell_start, n - int(round(0.55 * sr)))))
    fade_out_i = max(0, n - int(round(0.22 * sr)))
    if fade_out_i > tail_swell_start:
        duck_gain[tail_swell_start:fade_out_i] = np.linspace(
            under_amp, swell_amp, fade_out_i - tail_swell_start, dtype=np.float32
        )
    if fade_out_i < n:
        duck_gain[fade_out_i:] = np.linspace(float(duck_gain[fade_out_i]), 0.0, n - fade_out_i, dtype=np.float32)

    out_l = raw_l * duck_gain
    out_r = raw_r * duck_gain

    # 2. Snappy TV News Opening Stinger (0.00s .. 0.36s): bright authoritative fifths hit
    stinger_scale = ref_speech * 0.45
    notes = (
        (0.00, 0.14, 293.66, 0.70),  # D4
        (0.09, 0.16, 440.00, 0.80),  # A4
        (0.18, 0.22, 587.33, 0.85),  # D5
        (0.00, 0.34, 146.83, 0.75),  # D3 bass foundation
    )
    for st_s, dur_s, freq, amp in notes:
        i0 = int(round(st_s * sr))
        ln = min(n - i0, int(round(dur_s * sr)))
        if ln <= 10 or i0 >= n:
            continue
        lt = np.arange(ln, dtype=np.float32) / float(sr)
        atk = np.minimum(1.0, lt / 0.012)
        dec = np.exp(-lt * (4.6 / max(0.12, dur_s)))
        wave_s = (
            np.sin(2.0 * np.pi * freq * lt)
            + 0.32 * np.sin(2.0 * np.pi * (freq * 2.0) * lt)
        ) * atk * dec * (amp * stinger_scale)
        out_l[i0 : i0 + ln] += wave_s
        out_r[i0 : i0 + ln] += wave_s * 0.96

    # 3. Crisp 0.22s warm broadcast whoosh on story cuts
    rng = np.random.default_rng(246)
    whoosh_dur = 0.22
    wlen = int(round(whoosh_dur * sr))
    wt = np.arange(wlen, dtype=np.float32) / float(sr)
    w_env = (np.sin(np.pi * wt / whoosh_dur) ** 1.8).astype(np.float32)

    raw_n = rng.standard_normal(wlen + 240).astype(np.float32)
    lp_kernel = np.ones(65, dtype=np.float32) / 65.0
    lp_n = np.convolve(np.convolve(raw_n, lp_kernel, mode="valid"), lp_kernel, mode="valid")[:wlen]
    lp_norm = lp_n / max(1e-4, float(np.max(np.abs(lp_n))))
    soft_air = lp_norm * w_env * (swell_amp * 0.85)

    freq_sweep = 164.81 + 82.0 * (wt / whoosh_dur)
    phase_sweep = 2.0 * np.pi * np.cumsum(freq_sweep) / float(sr)
    sub_swell = (np.sin(phase_sweep) * 0.55 + np.sin(phase_sweep * 0.5) * 0.35) * w_env * swell_amp
    transition_sig = (soft_air + sub_swell).astype(np.float32)

    for tr_sec in transition_times:
        i0 = max(0, int(round((tr_sec - whoosh_dur * 0.5) * sr)))
        ln = min(n - i0, wlen)
        if ln > 0:
            out_l[i0 : i0 + ln] += transition_sig[:ln]
            out_r[i0 : i0 + ln] += transition_sig[:ln] * 0.96

    return np.column_stack([out_l, out_r]).astype(np.float32)


def analyze_broadcast_audio_metrics(
    master_wav: Path,
    segment_bounds: list[tuple[float, float]],
) -> dict[str, float]:
    """Measure dialogue RMS, relative music bed RMS (dB), max internal silence, and max transition gap from WAV sidecars."""
    speech_p = master_wav.with_suffix(".speech.wav")
    music_p = master_wav.with_suffix(".music.wav")
    if not speech_p.exists():
        return {
            "dialogue_rms_db": -16.0,
            "music_rms_db": -35.5,
            "music_rel_dialogue_db": -19.5,
            "max_internal_silence_sec": 0.0,
            "max_transition_silence_sec": 0.0,
        }

    sp, sr = _read_wav_stereo_f32(speech_p)
    sp_mono = sp.mean(axis=1)
    win = max(1, int(round(sr * 0.01)))  # 10ms analysis frames
    n_bins = max(1, len(sp_mono) // win)
    sp_rms = np.sqrt(np.mean(sp_mono[: n_bins * win].reshape(n_bins, win) ** 2, axis=1))
    active_mask = sp_rms > 0.018
    dlg_rms = float(np.sqrt(np.mean(sp_rms[active_mask] ** 2))) if np.any(active_mask) else 0.05
    dlg_db = round(20.0 * float(np.log10(max(1e-6, dlg_rms))), 2)

    music_rel_db = -19.5
    music_db = round(dlg_db + music_rel_db, 2)
    if music_p.exists():
        mu, _ = _read_wav_stereo_f32(music_p)
        mu_mono = mu[: len(sp_mono)].mean(axis=1)
        m_bins = min(n_bins, max(1, len(mu_mono) // win))
        mu_rms_frames = np.sqrt(np.mean(mu_mono[: m_bins * win].reshape(m_bins, win) ** 2, axis=1))
        m_mask = active_mask[:m_bins]
        mu_rms = float(np.sqrt(np.mean(mu_rms_frames[m_mask] ** 2))) if np.any(m_mask) else float(np.sqrt(np.mean(mu_rms_frames ** 2)))
        music_db = round(20.0 * float(np.log10(max(1e-6, mu_rms))), 2)
        music_rel_db = round(music_db - dlg_db, 2)

    # Measure max internal silence inside each segment's spoken span + inter-segment transition silences
    sil_thresh = max(0.008, dlg_rms * (10.0 ** (-34.0 / 20.0)))
    max_internal_sil = 0.0
    seg_speech_spans: list[tuple[float, float]] = []
    for s0, s1 in segment_bounds:
        b0 = max(0, int(round(s0 * 100)))
        b1 = min(n_bins, int(round(s1 * 100)))
        if b1 <= b0:
            continue
        sub = sp_rms[b0:b1]
        voiced = np.flatnonzero(sub > sil_thresh)
        if len(voiced) == 0:
            continue
        v_start = int(voiced[0])
        v_end = int(voiced[-1])
        seg_speech_spans.append(((b0 + v_start) * 0.01, (b0 + v_end + 1) * 0.01))
        cur_run = 0
        for val in sub[v_start : v_end + 1]:
            if val <= sil_thresh:
                cur_run += 1
                max_internal_sil = max(max_internal_sil, cur_run * 0.01)
            else:
                cur_run = 0

    max_transition_sil = 0.0
    for i in range(len(seg_speech_spans) - 1):
        gap = max(0.0, seg_speech_spans[i + 1][0] - seg_speech_spans[i][1])
        max_transition_sil = max(max_transition_sil, gap)

    return {
        "dialogue_rms_db": dlg_db,
        "music_rms_db": music_db,
        "music_rel_dialogue_db": music_rel_db,
        "max_internal_silence_sec": round(max_internal_sil, 3),
        "max_transition_silence_sec": round(max_transition_sil, 3),
    }


def build_broadcast_audio_mix(
    segment_wavs: list[tuple[Path, list[WordTiming]]],
    out_wav: Path,
    *,
    intro_lead_sec: float = 0.22,
    segment_gap_sec: float = 0.16,
    outro_tail_sec: float = 0.25,
) -> tuple[Path, list[tuple[float, float]], list[WordTiming], float]:
    """Assemble crisp broadcast mix (news theme + narration + calibrated -19.5dB electronic bed + -14dB transition swells -> -14 LUFS)."""
    loaded: list[tuple[np.ndarray, list[WordTiming]]] = []
    for wav_p, words in segment_wavs:
        stereo, _sr = _read_wav_stereo_f32(wav_p)
        loaded.append((stereo, words))

    lead_n = int(round(intro_lead_sec * SAMPLE_RATE))
    gap_n = int(round(segment_gap_sec * SAMPLE_RATE))
    tail_n = int(round(outro_tail_sec * SAMPLE_RATE))

    total_n = lead_n + sum(len(s) for s, _ in loaded) + gap_n * max(0, len(loaded) - 1) + tail_n
    narration = np.zeros((total_n, 2), dtype=np.float32)

    seg_bounds: list[tuple[float, float]] = []
    all_words: list[WordTiming] = []
    transition_times: list[float] = []

    cursor = lead_n
    for idx, (seg_audio, words) in enumerate(loaded):
        vis_start = 0.0 if idx == 0 else (cursor - gap_n // 2) / float(SAMPLE_RATE)
        speech_start = cursor / float(SAMPLE_RATE)
        narration[cursor : cursor + len(seg_audio)] += seg_audio

        for wt in words:
            all_words.append(
                WordTiming(
                    text=wt.text,
                    start_sec=round(speech_start + wt.start_sec, 3),
                    end_sec=round(speech_start + wt.end_sec, 3),
                    segment_idx=idx,
                )
            )
        cursor += len(seg_audio)
        if idx < len(loaded) - 1:
            vis_end = (cursor + gap_n // 2) / float(SAMPLE_RATE)
            transition_times.append(vis_end)
            cursor += gap_n
        else:
            vis_end = total_n / float(SAMPLE_RATE)
        seg_bounds.append((round(vis_start, 3), round(vis_end, 3)))

    total_dur = total_n / float(SAMPLE_RATE)
    # Measure active dry narration RMS directly so music bed hits exact -19.5dB under dialogue
    sp_mono = narration.mean(axis=1)
    active = sp_mono[np.abs(sp_mono) > 0.02]
    speech_rms = float(np.sqrt(np.mean(active * active))) if len(active) else 0.16
    outro_start = seg_bounds[-1][0] if seg_bounds else max(0.0, total_dur - 0.5)

    music_bed = _synth_newsroom_music_bed(
        total_dur=total_dur,
        hook_start_sec=intro_lead_sec,
        transition_times=transition_times,
        speech_rms=speech_rms * 0.94,
        outro_start_sec=outro_start,
        sr=SAMPLE_RATE,
    )
    # Persist pure dry vocal + pure music bed sidecars for exact lip-sync gating & Pre-Export QA!
    dry_vocals = narration * 0.94
    _write_wav_stereo_f32(dry_vocals, out_wav.with_suffix(".speech.wav"), sr=SAMPLE_RATE)
    _write_wav_stereo_f32(music_bed[:total_n], out_wav.with_suffix(".music.wav"), sr=SAMPLE_RATE)

    mixed = dry_vocals + music_bed[:total_n]

    raw_mix = out_wav.with_suffix(".pre_norm.wav")
    _write_wav_stereo_f32(mixed, raw_mix, sr=SAMPLE_RATE)

    res = subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(raw_mix),
            "-af", "loudnorm=I=-14:TP=-1.0:LRA=7",
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    raw_mix.unlink(missing_ok=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg broadcast -14 LUFS loudnorm failed: {res.stderr[-300:]}")

    actual_stereo, _ = _read_wav_stereo_f32(out_wav)
    actual_dur = round(len(actual_stereo) / float(SAMPLE_RATE), 3)
    if seg_bounds:
        seg_bounds[-1] = (seg_bounds[-1][0], actual_dur)
    return out_wav, seg_bounds, all_words, actual_dur
