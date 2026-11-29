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
    (r"\bNews246\b", "News 2 4 6"),
    (r"\bNews247\b", "News 2 4 7"),
    (r"\bNews248\b", "News 2 4 8"),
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


def sanitize_for_tts(text: str, language: str = "en") -> str:
    """Apply pre-TTS pronunciation fixes for foreign names, acronyms, and currency shorthand."""
    out = " ".join(str(text or "").strip().split())
    if not out or language == "hi":
        return out

    # Expand compact financial figures ($1.7B -> 1.7 billion dollars, $500M -> 500 million dollars)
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
    """Map display words accurately across active audio energy of *wav_path*."""
    stereo, sr = _read_wav_stereo_f32(wav_path)
    dur = max(0.25, len(stereo) / float(sr))
    words = [w.strip() for w in display_text.split() if w.strip()]
    if not words:
        return dur, []

    # Compute 20ms active speech envelope so captions stick cleanly to spoken energy
    mono = stereo.mean(axis=1)
    win = max(1, int(sr * 0.02))
    n_bins = max(1, len(mono) // win)
    trimmed = mono[: n_bins * win].reshape(n_bins, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1))
    # Give silent micro-gaps small weight and spoken bins proportional weight
    weights_t = np.where(rms > 0.015, rms + 0.08, 0.015)
    cdf = np.cumsum(weights_t)
    cdf /= float(cdf[-1])

    word_weights = [max(2, len(re.sub(r"[^A-Za-z0-9\u0900-\u097f]", "", w))) for w in words]
    total_w = float(sum(word_weights))

    timings: list[WordTiming] = []
    acc = 0.0
    for w, ww in zip(words, word_weights, strict=True):
        f0 = acc / total_w
        acc += ww
        f1 = acc / total_w
        idx0 = int(np.searchsorted(cdf, f0))
        idx1 = int(np.searchsorted(cdf, f1))
        t0 = max(0.0, min(dur - 0.05, (idx0 * win) / float(sr)))
        t1 = max(t0 + 0.06, min(dur, ((idx1 + 1) * win) / float(sr)))
        timings.append(WordTiming(text=w, start_sec=round(t0, 3), end_sec=round(t1, 3)))
    return dur, timings


def synthesize_briefing_segment(
    display_text: str,
    voice: str,
    out_wav: Path,
    *,
    fallback_voice: str | None = None,
    language: str = "en",
    rate: str = "+6%",
    max_silence_sec: float = 0.25,
) -> tuple[Path, float, list[WordTiming]]:
    """Synthesize a tightly paced broadcast segment with pronunciation fixes & >0.25s silence trimming."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tts_text = sanitize_for_tts(display_text, language=language)
    raw_mp3 = out_wav.with_suffix(".raw.mp3")

    try:
        asyncio.run(_synth_async(tts_text, voice, raw_mp3, rate=rate))
    except Exception:
        if not fallback_voice:
            raise
        asyncio.run(_synth_async(tts_text, fallback_voice, raw_mp3, rate=rate))

    # Trim dead silences > max_silence_sec and normalize segment to stereo 48kHz PCM
    af = (
        f"aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo,"
        "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.03:"
        f"stop_periods=-1:stop_duration={max_silence_sec:.2f}:stop_threshold=-40dB,"
        "areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.04,areverse,"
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


def _synth_newsroom_music_bed(
    total_dur: float,
    hook_start_sec: float,
    transition_times: list[float],
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """Synthesize TV news opening theme + audible -20.5dB electronic newsroom underscore + clean non-overlapping chimes."""
    n = max(sr, int(round(total_dur * sr)))
    t = np.arange(n, dtype=np.float32) / float(sr)

    # 1. Modern broadcast electronic underscore bed (124 BPM D-minor pulse + soft marimba arpeggio + subtle ticker)
    bpm = 124.0
    beat_hz = bpm / 60.0
    pulse = 0.58 + 0.42 * np.sin(2.0 * np.pi * beat_hz * t)
    drone_l = (0.52 * np.sin(2.0 * np.pi * 73.42 * t) + 0.30 * np.sin(2.0 * np.pi * 110.0 * t)) * pulse
    drone_r = (0.52 * np.sin(2.0 * np.pi * 73.42 * t + 0.22) + 0.30 * np.sin(2.0 * np.pi * 146.83 * t)) * pulse

    # Subtle 8th-note electronic broadcast arpeggio (D4, F4, A4, C5, A4, F4, G4, A4)
    arp_notes = np.array([293.66, 349.23, 440.00, 523.25, 440.00, 349.23, 392.00, 440.00], dtype=np.float32)
    step_rate = beat_hz * 2.0  # 8th notes (~4.13/s)
    step_idx = np.floor(t * step_rate).astype(np.int32) % len(arp_notes)
    step_phase = (t * step_rate) % 1.0
    arp_freq = arp_notes[step_idx]
    arp_env = np.minimum(1.0, step_phase / 0.06) * np.exp(-step_phase * 5.2).astype(np.float32)
    arp_wave = (
        np.sin(2.0 * np.pi * arp_freq * t)
        + 0.28 * np.sin(2.0 * np.pi * (arp_freq * 2.0) * t)
    ) * arp_env * 0.36

    # Crisp rhythmic newsroom ticker pulse (subtle alternating stereo pan)
    tick_phase = (t * step_rate) % 1.0
    tick_env = np.exp(-tick_phase * 42.0).astype(np.float32)
    rng = np.random.default_rng(246)
    noise = rng.standard_normal(n).astype(np.float32)
    hp_noise = np.diff(noise, prepend=0.0) * 0.30
    tick_tone = np.sin(2.0 * np.pi * 1760.0 * t) * 0.20 + hp_noise
    pan_l = 0.65 + 0.35 * np.sin(2.0 * np.pi * (beat_hz * 0.5) * t)
    pan_r = 0.65 - 0.35 * np.sin(2.0 * np.pi * (beat_hz * 0.5) * t)

    bed_l = (drone_l * 0.44 + arp_wave * pan_l + tick_tone * tick_env * pan_l * 0.24).astype(np.float32)
    bed_r = (drone_r * 0.44 + arp_wave * pan_r + tick_tone * tick_env * pan_r * 0.24).astype(np.float32)

    # Mix underscore cleanly at ~-20.5 dB under vocals (audible momentum without competing with narration)
    duck_gain = np.full(n, 0.115, dtype=np.float32)
    intro_end_i = min(n, int(round((hook_start_sec + 0.30) * sr)))
    if intro_end_i > 0:
        ramp_i = min(intro_end_i, int(round(hook_start_sec * sr)))
        duck_gain[:ramp_i] = 0.36
        if intro_end_i > ramp_i:
            duck_gain[ramp_i:intro_end_i] = np.linspace(0.36, 0.115, intro_end_i - ramp_i, dtype=np.float32)
    fade_out_i = max(0, n - int(round(0.55 * sr)))
    if fade_out_i < n:
        duck_gain[fade_out_i:] = np.linspace(0.16, 0.0, n - fade_out_i, dtype=np.float32)

    out_l = bed_l * duck_gain
    out_r = bed_r * duck_gain

    # 2. Iconic TV News Opening Theme Stinger (0.00s .. 0.72s): rising fifths broadcast fanfare
    notes = (
        (0.00, 0.24, 293.66, 0.28),  # D4
        (0.19, 0.26, 440.00, 0.30),  # A4
        (0.38, 0.38, 587.33, 0.34),  # D5
        (0.38, 0.42, 880.00, 0.16),  # A5 shimmer
        (0.00, 0.68, 146.83, 0.26),  # D3 bass punch
    )
    for st_s, dur_s, freq, amp in notes:
        i0 = int(round(st_s * sr))
        ln = min(n - i0, int(round(dur_s * sr)))
        if ln <= 10 or i0 >= n:
            continue
        lt = np.arange(ln, dtype=np.float32) / float(sr)
        atk = np.minimum(1.0, lt / 0.015)
        dec = np.exp(-lt * (4.4 / max(0.15, dur_s)))
        wave_s = (
            np.sin(2.0 * np.pi * freq * lt)
            + 0.42 * np.sin(2.0 * np.pi * (freq * 2.0) * lt)
            + 0.18 * np.sin(2.0 * np.pi * (freq * 3.0) * lt)
        ) * atk * dec * amp
        out_l[i0 : i0 + ln] += wave_s
        out_r[i0 : i0 + ln] += wave_s * 0.96

    # 3. Clean 0.22s story-transition chime centered inside the 0.54s breathing window (0.16s clear buffer on both sides!)
    chime_dur = 0.22
    chime_len = int(round(chime_dur * sr))
    ct = np.arange(chime_len, dtype=np.float32) / float(sr)
    whoosh_env = np.sin(np.pi * ct / chime_dur) ** 1.6
    whoosh_noise = np.convolve(
        rng.standard_normal(chime_len + 16).astype(np.float32),
        np.ones(17, dtype=np.float32) / 17.0,
        mode="valid",
    )[:chime_len]
    whoosh = whoosh_noise * whoosh_env * 0.16
    ping1 = np.sin(2.0 * np.pi * 880.0 * ct) * np.exp(-ct * 22.0) * 0.20
    ping2 = np.where(ct >= 0.06, np.sin(2.0 * np.pi * 1318.5 * (ct - 0.06)) * np.exp(-(ct - 0.06) * 20.0) * 0.18, 0.0)
    chime_sig = (whoosh + ping1 + ping2).astype(np.float32)

    for tr_sec in transition_times:
        # Center chime squarely at tr_sec (leaving >= 0.15s clean breathing room before next spoken syllable!)
        i0 = max(0, int(round((tr_sec - chime_dur * 0.5) * sr)))
        ln = min(n - i0, chime_len)
        if ln > 0:
            out_l[i0 : i0 + ln] += chime_sig[:ln]
            out_r[i0 : i0 + ln] += chime_sig[:ln] * 0.95

    return np.column_stack([out_l, out_r]).astype(np.float32)


def build_broadcast_audio_mix(
    segment_wavs: list[tuple[Path, list[WordTiming]]],
    out_wav: Path,
    *,
    intro_lead_sec: float = 0.72,
    segment_gap_sec: float = 0.54,
    outro_tail_sec: float = 0.45,
) -> tuple[Path, list[tuple[float, float]], list[WordTiming], float]:
    """Assemble full broadcast mix (news theme + narration + -20.5dB electronic bed + buffered chimes -> -14 LUFS)."""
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
    music_bed = _synth_newsroom_music_bed(
        total_dur=total_dur,
        hook_start_sec=intro_lead_sec,
        transition_times=transition_times,
        sr=SAMPLE_RATE,
    )
    mixed = narration * 0.92 + music_bed[:total_n]

    raw_mix = out_wav.with_suffix(".pre_norm.wav")
    _write_wav_stereo_f32(mixed, raw_mix, sr=SAMPLE_RATE)

    # Final broadcast loudness normalization to -14 LUFS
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
