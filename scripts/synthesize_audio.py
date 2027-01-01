#!/usr/bin/env python3
"""OUT-ALIVE Audio-Locked Storytelling TTS, Whisper Word-Sync & -14 LUFS Mix Pipeline.
- Primary Engine: Local Kokoro 82M (mlx-audio on Apple Silicon M4, 100% free & offline)
- Automatic Fallback: Free Microsoft Edge-TTS neural voices (zero API keys needed)
- Word-Level Caption Alignment: faster-whisper (base.en, local int8) + SequenceMatcher lock
- Audio-Locked Timeline: rewrites shot start_frame / end_frame / words / duration_frames
  so captions, camera cuts, door openings, and SFX hit on the exact frame!
- Mastering: FFmpeg sidechain-ducked dark atmospheric music + foley SFX -> -14 LUFS MP3.
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from dotenv import load_dotenv

from build_audio_assets import ensure_all_audio_assets

ROOT = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT / "public" / "music"
SFX_DIR = ROOT / "public" / "sfx"
AUDIO_OUT_DIR = ROOT / "public" / "audio"
SR = 24000

KOKORO_ROLES: dict[str, dict[str, Any]] = {
    "narrator": {"voice": "am_michael", "speed": 1.03, "fx": "none"},
    "narrator_female": {"voice": "af_bella", "speed": 1.02, "fx": "none"},
    "boy": {"voice": "am_puck", "speed": 1.05, "fx": "boy"},
    "girl": {"voice": "af_sky", "speed": 1.04, "fx": "girl"},
    "kid": {"voice": "am_puck", "speed": 1.05, "fx": "boy"},
    "male": {"voice": "am_adam", "speed": 1.00, "fx": "none"},
    "dad": {"voice": "am_fenrir", "speed": 0.97, "fx": "none"},
    "female": {"voice": "af_jessica", "speed": 1.01, "fx": "none"},
    "mom": {"voice": "af_heart", "speed": 1.00, "fx": "none"},
    "parent": {"voice": "af_heart", "speed": 1.00, "fx": "none"},
    "elder": {"voice": "bm_george", "speed": 0.90, "fx": "none"},
    "elder_female": {"voice": "bf_isabella", "speed": 0.92, "fx": "none"},
    "stranger": {"voice": "bm_lewis", "speed": 0.95, "fx": "none"},
    "ghost": {"voice": "af_nicole", "speed": 0.86, "fx": "ghost"},
    "entity": {"voice": "am_onyx", "speed": 0.88, "fx": "entity"},
    "giant": {"voice": "am_onyx", "speed": 0.82, "fx": "giant"},
}

EDGE_ROLES: dict[str, dict[str, str]] = {
    "narrator": {"voice": "en-US-AndrewNeural", "rate": "+4%", "pitch": "-2Hz"},
    "narrator_female": {"voice": "en-US-AvaNeural", "rate": "+3%", "pitch": "-1Hz"},
    "boy": {"voice": "en-US-BrianNeural", "rate": "+6%", "pitch": "+8Hz"},
    "girl": {"voice": "en-US-AnaNeural", "rate": "+5%", "pitch": "+3Hz"},
    "kid": {"voice": "en-US-BrianNeural", "rate": "+6%", "pitch": "+8Hz"},
    "male": {"voice": "en-US-GuyNeural", "rate": "+2%", "pitch": "-2Hz"},
    "dad": {"voice": "en-US-SteffanNeural", "rate": "+0%", "pitch": "-4Hz"},
    "female": {"voice": "en-US-EmmaNeural", "rate": "+2%", "pitch": "+0Hz"},
    "mom": {"voice": "en-US-JennyNeural", "rate": "+1%", "pitch": "-1Hz"},
    "parent": {"voice": "en-US-JennyNeural", "rate": "+1%", "pitch": "-1Hz"},
    "elder": {"voice": "en-GB-RyanNeural", "rate": "-6%", "pitch": "-6Hz"},
    "elder_female": {"voice": "en-GB-SoniaNeural", "rate": "-5%", "pitch": "-3Hz"},
    "stranger": {"voice": "en-GB-ThomasNeural", "rate": "-4%", "pitch": "-4Hz"},
    "ghost": {"voice": "en-US-AvaNeural", "rate": "-14%", "pitch": "+4Hz"},
    "entity": {"voice": "en-US-ChristopherNeural", "rate": "-10%", "pitch": "-8Hz"},
    "giant": {"voice": "en-US-ChristopherNeural", "rate": "-16%", "pitch": "-12Hz"},
}

_MALE_HINTS = ("dad", "father", "papa", "boy", "son", "brother", "uncle", "grandpa", "grandfather", "mayor", "man", "officer", "sheriff", "sailor", "fisherman", "keeper", "mr", "sir", "king", "santa", "doorman")
_FEMALE_HINTS = ("mom", "mother", "mama", "girl", "daughter", "sister", "aunt", "grandma", "grandmother", "woman", "lady", "mrs", "ms", "miss", "queen", "nurse")
_ELDER_HINTS = ("grandpa", "grandma", "grandfather", "grandmother", "elder", "old ", "mayor", "keeper", "warden", "priest", "librarian")
_GHOST_HINTS = ("ghost", "spirit", "phantom", "wraith", "specter", "apparition", "whisper", "banshee", "echo", "shade", "haunt")
_GIANT_HINTS = ("giant", "titan", "colossus", "leviathan", "behemoth", "goliath")
_MALE_HAIRS = {"messy_boy", "parted_short", "curly_mop", "bald"}
_FEMALE_HAIRS = {"bob_cut", "ponytail", "long_dark"}


def resolve_speaker_voice(shot: dict[str, Any], chars_by_id: dict[str, dict[str, Any]]) -> str:
    """Guarantee accurate voice gender/age/supernatural casting for every shot."""
    raw_role = str(shot.get("voice") or "narrator").strip().lower()
    if raw_role in ("narrator", "narrator_female"):
        return raw_role

    speaker_id = str(shot.get("speaker_id") or "").strip()
    char = chars_by_id.get(speaker_id)
    if not char:
        return raw_role if raw_role in KOKORO_ROLES else "narrator"

    name_blob = f" {char.get('id', '')} {char.get('name', '')} ".lower()
    c_role = str(char.get("role") or "").lower()
    gender = str(char.get("gender") or "").lower()
    age = str(char.get("age_group") or "").lower()
    hair = str(char.get("hair") or "").lower()
    scale = float(char.get("scale") or 1.0)

    # Infer gender from explicit field, then name/role, then hair
    if gender not in ("male", "female"):
        if any(k in name_blob for k in _FEMALE_HINTS) or c_role in ("mom", "girl", "female", "elder_female"):
            gender = "female"
        elif any(k in name_blob for k in _MALE_HINTS) or c_role in ("dad", "boy", "male", "elder"):
            gender = "male"
        elif hair in _FEMALE_HAIRS:
            gender = "female"
        elif hair in _MALE_HAIRS:
            gender = "male"

    # Supernatural overrides first (giant / ghost / entity)
    if scale >= 2.2 or raw_role == "giant" or c_role == "giant" or any(k in name_blob for k in _GIANT_HINTS):
        return "giant"
    if raw_role == "ghost" or c_role == "ghost" or any(k in name_blob for k in _GHOST_HINTS):
        return "ghost"
    if raw_role == "entity" or c_role == "entity" or age == "supernatural":
        return "entity"

    # Elder characters
    if age == "elder" or raw_role in ("elder", "elder_female") or any(k in name_blob for k in _ELDER_HINTS):
        return "elder_female" if gender == "female" else "elder"

    # Kid / child characters
    if age == "kid" or raw_role in ("kid", "boy", "girl") or c_role in ("kid", "boy", "girl") or scale <= 0.88:
        return "girl" if gender == "female" else "boy"

    # Parents (dad vs mom)
    if raw_role in ("parent", "dad", "mom") or c_role in ("parent", "dad", "mom") or any(
        k in name_blob for k in ("dad", "father", "papa", "mom", "mother", "mama")
    ):
        return "mom" if gender == "female" else "dad"

    # Mysterious stranger
    if raw_role == "stranger" or c_role == "stranger":
        return "female" if gender == "female" else "stranger"

    # General adult male / female
    if gender == "female":
        return "female"
    if gender == "male":
        return "male"
    return raw_role if raw_role in KOKORO_ROLES else "male"


def load_env() -> None:
    for p in (ROOT / ".env", Path.home() / ".fiblets" / ".env"):
        if p.exists():
            load_dotenv(p, override=False)


def _trim_silence(a: np.ndarray, sr: int, thresh: float = 0.008, pad_s: float = 0.035) -> np.ndarray:
    idx = np.where(np.abs(a) > thresh)[0]
    if len(idx) == 0:
        return a
    pad = int(round(pad_s * sr))
    return a[max(0, int(idx[0]) - pad) : min(len(a), int(idx[-1]) + pad)]


def _resample(a: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(a) == 0:
        return a.astype(np.float32)
    n = max(1, int(round(len(a) * dst_sr / src_sr)))
    return np.interp(
        np.linspace(0.0, 1.0, n, endpoint=False),
        np.linspace(0.0, 1.0, len(a), endpoint=False),
        a,
    ).astype(np.float32)


def _pitch_shift_ffmpeg(a: np.ndarray, sr: int, ratio: float) -> np.ndarray:
    """Tempo-preserving pitch shift via FFmpeg asetrate+atempo (zero extra Python deps)."""
    if len(a) < 256 or abs(ratio - 1.0) < 0.005:
        return a
    with tempfile.TemporaryDirectory() as td:
        in_w = Path(td) / "in.wav"
        out_w = Path(td) / "out.wav"
        sf.write(in_w, a, sr, subtype="PCM_16")
        tempo = max(0.5, min(2.0, 1.0 / ratio))
        filt = f"asetrate={int(round(sr * ratio))},aresample={sr},atempo={tempo:.4f}"
        res = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(in_w), "-af", filt, "-ar", str(sr), "-ac", "1", str(out_w)],
            check=False,
        )
        if res.returncode == 0 and out_w.exists():
            shifted, _ = sf.read(out_w, dtype="float32")
            return shifted.mean(axis=1) if shifted.ndim > 1 else shifted
    return a


def _apply_entity_fx(a: np.ndarray, sr: int) -> np.ndarray:
    """Clean, menacing low resonance + subtle dark chamber reflection (never muddy)."""
    out = a.copy()
    for ms, g in [(34, 0.14), (72, 0.08)]:
        d = int(ms * sr / 1000)
        if d < len(out):
            out[d:] += a[:-d] * g
    f = np.fft.rfftfreq(len(out), 1.0 / sr)
    X = np.fft.rfft(out)
    boost = 1.0 + 0.22 * np.exp(-((f - 135.0) / 85.0) ** 2)
    out = np.fft.irfft(X * boost, n=len(out)).astype(np.float32)
    peak = float(np.max(np.abs(out)) + 1e-8)
    return out / max(1.0, peak / 0.92)


def _apply_ghost_fx(a: np.ndarray, sr: int) -> np.ndarray:
    """Haunting ethereal spirit voice: airy upper-mid whisper + lingering spectral echoes."""
    pad = int(round(0.32 * sr))
    base = np.concatenate([a, np.zeros(pad, dtype=np.float32)])
    f = np.fft.rfftfreq(len(base), 1.0 / sr)
    X = np.fft.rfft(base)
    # Gentle low-cut below 190Hz + airy spectral presence at 2.6kHz
    eq = (1.0 / (1.0 + (190.0 / np.maximum(f, 1.0)) ** 3)) * (1.0 + 0.34 * np.exp(-((f - 2600.0) / 1100.0) ** 2))
    dry = np.fft.irfft(X * eq, n=len(base)).astype(np.float32)
    out = dry.copy()
    for ms, g in [(55, 0.22), (128, 0.16), (225, 0.10), (340, 0.06)]:
        d = int(ms * sr / 1000)
        if d < len(out):
            out[d:] += dry[:-d] * g
    # Subtle eerie 3.6 Hz spectral tremolo
    t = np.arange(len(out), dtype=np.float32) / sr
    out *= 0.94 + 0.06 * np.sin(2.0 * np.pi * 3.6 * t)
    peak = float(np.max(np.abs(out)) + 1e-8)
    return (out / max(1.0, peak / 0.90)).astype(np.float32)


def _apply_giant_fx(a: np.ndarray, sr: int) -> np.ndarray:
    """Colossal titan voice: -3.8 semitone pitch drop + cavern reflections + 95Hz sub rumble."""
    low = _pitch_shift_ffmpeg(a, sr, 0.80)
    pad = int(round(0.28 * sr))
    out = np.concatenate([low, np.zeros(pad, dtype=np.float32)])
    for ms, g in [(78, 0.22), (165, 0.14), (260, 0.07)]:
        d = int(ms * sr / 1000)
        if d < len(out):
            out[d:] += out[:-d] * g
    f = np.fft.rfftfreq(len(out), 1.0 / sr)
    X = np.fft.rfft(out)
    boost = 1.0 + 0.32 * np.exp(-((f - 95.0) / 65.0) ** 2)
    out = np.fft.irfft(X * boost, n=len(out)).astype(np.float32)
    peak = float(np.max(np.abs(out)) + 1e-8)
    return (out / max(1.0, peak / 0.92)).astype(np.float32)


def _norm_tok(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _proportional_words(text: str, s0: float, s1: float, fps: int) -> list[dict[str, Any]]:
    toks = [t for t in text.strip().split() if t]
    if not toks:
        return []
    weights = [max(2, len(_norm_tok(t))) for t in toks]
    tot = sum(weights)
    dur = max(0.08, s1 - s0)
    cur = s0
    out: list[dict[str, Any]] = []
    for tok, w in zip(toks, weights):
        wdur = dur * (w / tot)
        sf_i = max(0, int(round(cur * fps)))
        ef_i = max(sf_i, int(round((cur + wdur) * fps)) - 1)
        out.append({"word": tok, "start_frame": sf_i, "end_frame": ef_i})
        cur += wdur
    return out


def _align_whisper_words(
    text: str,
    whisper_words: list[dict[str, Any]],
    s0: float,
    s1: float,
    fps: int,
) -> list[dict[str, Any]]:
    toks = [t for t in text.strip().split() if t]
    if not toks:
        return []
    if not whisper_words:
        return _proportional_words(text, s0, s1, fps)

    sm = difflib.SequenceMatcher(
        None, [_norm_tok(t) for t in toks], [_norm_tok(w["word"]) for w in whisper_words]
    )
    matched: list[tuple[float, float] | None] = [None] * len(toks)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                matched[i1 + k] = (
                    s0 + whisper_words[j1 + k]["start"],
                    s0 + whisper_words[j1 + k]["end"],
                )
        elif tag == "replace" and (i2 - i1) > 0 and (j2 - j1) > 0:
            t0 = s0 + whisper_words[j1]["start"]
            t1 = s0 + whisper_words[j2 - 1]["end"]
            for k, i in enumerate(range(i1, i2)):
                matched[i] = (
                    t0 + (t1 - t0) * k / (i2 - i1),
                    t0 + (t1 - t0) * (k + 1) / (i2 - i1),
                )

    # Interpolate any unmatched words smoothly between neighbors
    i, n = 0, len(toks)
    while i < n:
        if matched[i] is not None:
            i += 1
            continue
        j = i
        while j < n and matched[j] is None:
            j += 1
        tl = matched[i - 1][1] if i > 0 and matched[i - 1] is not None else s0
        tr = max(tl + 0.04, matched[j][0] if j < n and matched[j] is not None else s1)
        for k in range(j - i):
            matched[i + k] = (
                tl + (tr - tl) * k / (j - i),
                tl + (tr - tl) * (k + 1) / (j - i),
            )
        i = j

    out: list[dict[str, Any]] = []
    for tok, span in zip(toks, matched):
        ws, we = span if span is not None else (s0, s1)
        ws = max(s0, min(s1, ws))
        we = max(ws + 0.03, min(s1, we))
        sf_i = max(0, int(round(ws * fps)))
        ef_i = max(sf_i, int(round(we * fps)))
        out.append({"word": tok, "start_frame": sf_i, "end_frame": ef_i})
    return out


class VoiceSynthesizer:
    def __init__(self, engine: str = "kokoro"):
        self.requested = engine
        self.active = engine
        self.kokoro_model = None
        self.kokoro_onnx = None
        if engine == "kokoro":
            try:
                from mlx_audio.tts.utils import load_model

                model_id = os.getenv("KOKORO_MODEL", "mlx-community/Kokoro-82M-bf16")
                print(f"[TTS] Loading local Kokoro MLX ({model_id})...")
                self.kokoro_model = load_model(model_id)
                self.active = "kokoro"
            except Exception as exc:
                print(f"[TTS] Kokoro MLX unavailable ({exc}); trying local Kokoro ONNX CPU...")
                if self._init_kokoro_onnx():
                    self.active = "kokoro_onnx"
                else:
                    print("[TTS] Kokoro ONNX unavailable; falling back to free edge-tts.")
                    self.active = "edge"

    def _init_kokoro_onnx(self) -> bool:
        try:
            import urllib.request
            from kokoro_onnx import Kokoro

            cache_dir = Path.home() / ".cache" / "kokoro-onnx"
            cache_dir.mkdir(parents=True, exist_ok=True)
            model_p = cache_dir / "kokoro-v1.0.int8.onnx"
            voices_p = cache_dir / "voices-v1.0.bin"
            base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
            for dst, fname in ((model_p, "kokoro-v1.0.int8.onnx"), (voices_p, "voices-v1.0.bin")):
                if not dst.exists() or dst.stat().st_size < 1_000_000:
                    tmp = dst.with_suffix(".tmp")
                    print(f"[TTS] Downloading {fname}...")
                    urllib.request.urlretrieve(f"{base}/{fname}", tmp)
                    tmp.replace(dst)
            self.kokoro_onnx = Kokoro(str(model_p), str(voices_p))
            print(f"[TTS] Loaded local Kokoro ONNX ({model_p.name})")
            return True
        except Exception as exc:
            print(f"[TTS] Kokoro ONNX init failed: {exc}")
            return False

    def synth_line(self, text: str, role: str) -> tuple[np.ndarray, int]:
        role_key = role if role in KOKORO_ROLES else "narrator"
        if self.active == "kokoro" and self.kokoro_model is not None:
            cfg = KOKORO_ROLES[role_key]
            env_key = f"KOKORO_VOICE_{role_key.upper()}"
            voice = os.getenv(env_key) or cfg["voice"]
            speed = float(cfg["speed"])
            lang = "b" if voice.startswith("b") else "a"
            parts: list[np.ndarray] = []
            sr_got = SR
            for res in self.kokoro_model.generate(text=text, voice=voice, speed=speed, lang_code=lang):
                parts.append(np.array(res.audio, dtype=np.float32).reshape(-1))
                sr_got = int(res.sample_rate)
            audio = np.concatenate(parts) if len(parts) > 1 else parts[0]
            audio = _resample(audio, sr_got, SR)
        elif self.active == "kokoro_onnx" and self.kokoro_onnx is not None:
            audio = self._synth_kokoro_onnx(text, role_key)
        else:
            audio = self._synth_edge(text, role_key)

        audio = _trim_silence(audio, SR)
        fx_kind = str(KOKORO_ROLES.get(role_key, {}).get("fx", "none"))
        if fx_kind == "boy" and self.active != "edge":
            audio = _pitch_shift_ffmpeg(audio, SR, 1.09)
        elif fx_kind == "girl" and self.active != "edge":
            audio = _pitch_shift_ffmpeg(audio, SR, 1.06)
        elif fx_kind == "ghost":
            audio = _apply_ghost_fx(audio, SR)
        elif fx_kind == "giant":
            audio = _apply_giant_fx(audio, SR)
        elif fx_kind == "entity":
            audio = _apply_entity_fx(audio, SR)
        return audio, SR

    def _synth_kokoro_onnx(self, text: str, role_key: str) -> np.ndarray:
        cfg = KOKORO_ROLES[role_key]
        env_key = f"KOKORO_VOICE_{role_key.upper()}"
        voice = os.getenv(env_key) or cfg["voice"]
        speed = float(cfg["speed"])
        lang = "en-gb" if voice.startswith("b") else "en-us"
        samples, sr_got = self.kokoro_onnx.create(text, voice=voice, speed=speed, lang=lang)
        audio = np.array(samples, dtype=np.float32).reshape(-1)
        return _resample(audio, int(sr_got), SR)

    def _synth_edge(self, text: str, role_key: str) -> np.ndarray:
        import time
        import edge_tts

        cfg = EDGE_ROLES.get(role_key, EDGE_ROLES["narrator"])
        attempts = [
            (cfg["voice"], cfg["rate"], cfg["pitch"]),
            (cfg["voice"], cfg["rate"], "+0Hz"),
            ("en-US-GuyNeural", "+2%", "+0Hz"),
            ("en-US-AriaNeural", "+2%", "+0Hz"),
        ]
        last_exc: Exception | None = None
        for idx, (voice, rate, pitch) in enumerate(attempts):
            try:
                if idx > 0:
                    time.sleep(0.8 * idx)
                with tempfile.TemporaryDirectory() as td:
                    mp3_p = Path(td) / "line.mp3"
                    wav_p = Path(td) / "line.wav"

                    async def _run() -> None:
                        comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
                        await comm.save(str(mp3_p))

                    asyncio.run(_run())
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(mp3_p), "-ar", str(SR), "-ac", "1", str(wav_p)],
                        check=True,
                    )
                    a, _ = sf.read(wav_p, dtype="float32")
                    return a.mean(axis=1) if a.ndim > 1 else a
            except Exception as exc:
                last_exc = exc
                print(f"[TTS] edge-tts attempt {idx + 1}/{len(attempts)} ({voice}) failed: {exc}")

        if self.kokoro_onnx is not None or self._init_kokoro_onnx():
            self.active = "kokoro_onnx"
            return self._synth_kokoro_onnx(text, role_key)
        raise RuntimeError(f"All TTS attempts failed: {last_exc}")


def synthesize_episode(
    episode_path: Path,
    engine: str = "kokoro",
    use_whisper: bool = True,
    out_json_path: Path | None = None,
) -> Path:
    load_env()
    ensure_all_audio_assets(force=False)
    ep: dict[str, Any] = json.loads(episode_path.read_text(encoding="utf-8"))
    fps = int(ep.get("fps", 30) or 30)
    ep_id = str(ep.get("id", "episode"))
    shots: list[dict[str, Any]] = ep.get("shots") or []
    if not shots:
        raise ValueError("Episode has no shots.")

    synth = VoiceSynthesizer(engine=engine)
    whisper_model = None
    if use_whisper:
        try:
            from faster_whisper import WhisperModel

            print("[Whisper] Loading local faster-whisper base.en (int8)...")
            whisper_model = WhisperModel("base.en", device="cpu", compute_type="int8")
        except Exception as exc:
            print(f"[Whisper] Unavailable ({exc}); using proportional word timing.")

    voice_chunks: list[np.ndarray] = []
    sfx_events: list[tuple[float, str, float]] = []
    cursor_s = 0.20  # 0.20s atmospheric opening breath before line 1
    voice_chunks.append(np.zeros(int(round(cursor_s * SR)), dtype=np.float32))

    chars_by_id = {str(c.get("id", "")): c for c in (ep.get("characters") or []) if isinstance(c, dict)}

    for i, shot in enumerate(shots):
        text = str(shot.get("text", "")).strip()
        role = resolve_speaker_voice(shot, chars_by_id)
        shot["voice"] = role
        is_last = i == len(shots) - 1
        next_role = resolve_speaker_voice(shots[i + 1], chars_by_id) if not is_last else "narrator"

        # Shot starts at current cursor (Shot 0 anchors at frame 0)
        shot_start_s = 0.0 if i == 0 else cursor_s
        line_start_s = cursor_s

        clip, _ = synth.synth_line(text, role)
        clip_dur_s = len(clip) / SR
        line_end_s = line_start_s + clip_dur_s

        # Word-level alignment on this clip
        ww: list[dict[str, Any]] = []
        if whisper_model is not None and len(clip) > int(0.1 * SR):
            a16 = _resample(clip, SR, 16000)
            segs, _ = whisper_model.transcribe(
                a16,
                language="en",
                word_timestamps=True,
                vad_filter=False,
                beam_size=1,
            )
            for seg in segs:
                for w in seg.words or []:
                    ww.append({"word": w.word.strip(), "start": float(w.start), "end": float(w.end)})

        words = _align_whisper_words(text, ww, line_start_s, line_end_s, fps)

        # Pacing pauses: dramatic silence before entity lines / twist beats & final hold
        if is_last:
            pause_s = 1.05
        elif next_role == "entity" or role == "entity":
            pause_s = 0.34
        elif int(shot.get("act", 1)) >= 3:
            pause_s = 0.24
        else:
            pause_s = 0.18

        voice_chunks.append(clip)
        voice_chunks.append(np.zeros(int(round(pause_s * SR)), dtype=np.float32))
        cursor_s = line_end_s + pause_s

        sf_idx = 0 if i == 0 else int(round(shot_start_s * fps))
        ef_idx = max(sf_idx + 12, int(round(cursor_s * fps)) - 1)
        shot["start_frame"] = sf_idx
        shot["end_frame"] = ef_idx
        shot["words"] = words

        # Schedule shot SFX relative to actual audio-locked shot duration
        sfx_name = str(shot.get("sfx", "none") or "none")
        if sfx_name != "none":
            prog = float(shot.get("sfx_at_prog", 0.10))
            sfx_t = shot_start_s + (cursor_s - shot_start_s) * prog
            gain = 0.62 if sfx_name in {"sub_boom", "heavy_knock", "midnight_chime", "camera_shutter"} else 0.45
            sfx_events.append((sfx_t, sfx_name, gain))

        print(
            f"  [{i+1:02d}/{len(shots):02d}] {shot.get('id')} ({role:8s}) "
            f"{shot_start_s:5.2f}s–{cursor_s:5.2f}s | {len(words)} words | {text[:46]}"
        )

    # Guarantee contiguous monotonic frame boundaries
    for i in range(1, len(shots)):
        shots[i]["start_frame"] = shots[i - 1]["end_frame"] + 1
        if shots[i]["end_frame"] <= shots[i]["start_frame"]:
            shots[i]["end_frame"] = shots[i]["start_frame"] + 15

    total_frames = shots[-1]["end_frame"] + 1
    total_sec = total_frames / fps

    # Pad or trim voice stem to match exact total_frames duration
    voice_full = np.concatenate(voice_chunks)
    target_samples = int(round(total_sec * SR))
    if len(voice_full) < target_samples:
        voice_full = np.pad(voice_full, (0, target_samples - len(voice_full)))
    else:
        voice_full = voice_full[:target_samples]

    # Build beat-locked SFX stem
    sfx_stem = np.zeros(target_samples, dtype=np.float32)
    for t_ev, sfx_name, gain in sfx_events:
        sp = SFX_DIR / f"{sfx_name}.wav"
        if not sp.exists():
            continue
        sa, s_sr = sf.read(sp, dtype="float32")
        if sa.ndim > 1:
            sa = sa.mean(axis=1)
        sa = _resample(sa, s_sr, SR)
        i0 = max(0, int(round(t_ev * SR)))
        i1 = min(target_samples, i0 + len(sa))
        if i1 > i0:
            sfx_stem[i0:i1] += sa[: i1 - i0] * gain

    # Mix voice + SFX + sidechain-ducked dark atmospheric music -> -14 LUFS stereo MP3
    AUDIO_OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp3 = AUDIO_OUT_DIR / f"{ep_id}.mp3"
    music_bed = str(ep.get("music_bed", "eerie_music_box") or "eerie_music_box")
    music_wav = MUSIC_DIR / f"{music_bed}.wav"
    if not music_wav.exists():
        music_wav = MUSIC_DIR / "eerie_music_box.wav"

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        v_wav = td_p / "voice.wav"
        s_wav = td_p / "sfx.wav"
        sf.write(v_wav, np.clip(voice_full, -0.96, 0.96), SR)
        sf.write(s_wav, np.clip(sfx_stem, -0.96, 0.96), SR)

        fade_out_start = max(0.2, total_sec - 0.85)
        fc = (
            f"[0:a]aresample=48000,highpass=f=80,equalizer=f=2200:t=q:w=1.4:g=1.6,"
            f"acompressor=threshold=-18dB:ratio=2.8:attack=10:release=120:makeup=2dB,asplit=2[v_mix][v_sc];"
            f"[1:a]aresample=48000,volume=0.78[sfx];"
            f"[2:a]aresample=48000,aloop=loop=-1:size=2000000000,atrim=0:{total_sec:.3f},"
            f"volume=0.17,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.3f}:d=0.8[mus_raw];"
            f"[mus_raw][v_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=340:makeup=1[mus_duck];"
            f"[v_mix][sfx][mus_duck]amix=inputs=3:duration=first:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=9,"
            f"pan=stereo|c0=c0|c1=c0[out]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(v_wav),
                "-i", str(s_wav),
                "-i", str(music_wav),
                "-filter_complex", fc,
                "-map", "[out]",
                "-t", f"{total_sec:.3f}",
                "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "48000",
                str(out_mp3),
            ],
            check=True,
        )

    ep["duration_frames"] = total_frames
    ep["audio_file"] = f"audio/{ep_id}.mp3"
    try:
        import beat_sync

        beat_sync.enrich_episode_with_beats(ep, music_wav, out_mp3)
    except Exception as exc:
        print(f"[BeatSync] Skipped: {exc}")
    target_json = out_json_path or episode_path
    target_json.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")

    print(
        f"[Audio OK] engine={synth.active} | duration={total_sec:.2f}s ({total_frames}f) "
        f"| audio={out_mp3.relative_to(ROOT)}"
    )
    return out_mp3


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthesize audio-locked voice, SFX & dark score.")
    parser.add_argument("--episode", default="src/data/episode.json", help="Path to episode JSON")
    parser.add_argument("--engine", default=os.getenv("TTS_ENGINE", "kokoro"), choices=["kokoro", "edge"])
    parser.add_argument("--no-whisper", action="store_true", help="Skip faster-whisper word alignment")
    parser.add_argument("--out-json", default=None, help="Optional alternate output JSON path")
    args = parser.parse_args()

    synthesize_episode(
        episode_path=Path(args.episode).resolve(),
        engine=args.engine,
        use_whisper=not args.no_whisper,
        out_json_path=Path(args.out_json).resolve() if args.out_json else None,
    )


if __name__ == "__main__":
    main()
