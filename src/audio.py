"""edge-tts voiceover, WordBoundary synced .ass captions, and FFmpeg broadcast audio mix."""

from __future__ import annotations

import asyncio
import math
import random
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import edge_tts
import numpy as np

SR = 48_000
DEFAULT_VOICE = "en-US-AndrewNeural"
FALLBACK_VOICE = "en-US-GuyNeural"
DEFAULT_RATE = "+5%"
TAIL_PAD_SEC = 1.5

_BEDS_DIR = Path("assets/audio/beds")
_SFX_DIR = Path("assets/audio/sfx")


@dataclass
class WordTiming:
    text: str
    start_sec: float
    end_sec: float


@dataclass
class AudioBundle:
    voice_wav: Path
    mixed_wav: Path
    ass_path: Path
    word_timings: list[WordTiming]
    speech_duration_sec: float
    total_duration_sec: float
    highlight_start_sec: float
    bed_used: str


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _ffprobe() -> str:
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    return "ffprobe"


def _probe_duration(path: Path) -> float:
    res = subprocess.run(
        [
            _ffprobe(), "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float((res.stdout or "0").strip() or 0.0)


async def _edge_tts_stream(
    text: str,
    out_mp3: Path,
    voice: str,
    rate: str,
) -> list[WordTiming]:
    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    timings: list[WordTiming] = []
    with out_mp3.open("wb") as fh:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                fh.write(chunk["data"])
            elif ctype == "WordBoundary":
                w = str(chunk.get("text") or "").strip()
                if not w:
                    continue
                start_s = float(chunk.get("offset", 0)) / 1e7
                dur_s = max(0.06, float(chunk.get("duration", 0)) / 1e7)
                timings.append(WordTiming(text=w, start_sec=start_s, end_sec=start_s + dur_s))
    return timings


def synthesize_voiceover(
    text: str,
    work_dir: Path,
    *,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
) -> tuple[Path, list[WordTiming], float]:
    """Synthesize authoritative English narration with edge-tts and capture WordBoundary timings."""
    work_dir.mkdir(parents=True, exist_ok=True)
    raw_mp3 = work_dir / "narration_raw.mp3"
    voice_wav = work_dir / "narration.wav"

    timings: list[WordTiming] = []
    last_exc: Exception | None = None
    for cand_voice in (voice, FALLBACK_VOICE):
        try:
            timings = asyncio.run(_edge_tts_stream(text, raw_mp3, cand_voice, rate))
            if raw_mp3.exists() and raw_mp3.stat().st_size > 2000:
                last_exc = None
                break
        except Exception as exc:
            last_exc = exc
            continue
    if last_exc is not None or not raw_mp3.exists():
        raise RuntimeError(f"edge-tts synthesis failed: {last_exc}")

    # Convert to clean 48kHz stereo WAV with subtle broadcast highpass + speech clarity
    subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(raw_mp3),
            "-af", "highpass=f=75,acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120",
            "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
            str(voice_wav),
        ],
        check=True,
    )
    speech_dur = _probe_duration(voice_wav)
    if not timings:
        # Synthesize evenly spaced word timings if edge-tts omitted boundaries
        words = text.split()
        step = speech_dur / max(1, len(words))
        timings = [WordTiming(w, i * step, (i + 1) * step) for i, w in enumerate(words)]
    return voice_wav, timings, speech_dur


def _ass_ts(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


CAPTION_MAX_CHARS = 17  # hard per-chunk cap (16-18) so no word ever touches the screen edges
CAPTION_LONG_WORD = 10  # words this long force chunks of at most 2 words


def chunk_words(timings: list[WordTiming]) -> list[list[WordTiming]]:
    """Group words into caption chunks: <=17 chars, <=3 words (<=2 when any word is >=10 chars)."""
    def _chars(ws: list[WordTiming]) -> int:
        return sum(len(x.text) for x in ws) + max(0, len(ws) - 1)

    chunks: list[list[WordTiming]] = []
    cur: list[WordTiming] = []
    for wt in timings:
        cand = [*cur, wt]
        has_long = any(len(re.sub(r"[^A-Za-z0-9-]", "", x.text)) >= CAPTION_LONG_WORD for x in cand)
        max_words = 2 if has_long else 3
        if cur and (_chars(cand) > CAPTION_MAX_CHARS or len(cand) > max_words):
            chunks.append(cur)
            cur = [wt]
        else:
            cur = cand
        if re.search(r"[.!?,;:]$", wt.text):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def build_synced_ass(
    timings: list[WordTiming],
    out_ass: Path,
    *,
    font_name: str = "DejaVu Sans",
    font_size: int = 58,
) -> Path:
    """Build 1080x1920 mobile-safe .ass captions (bottom-center, symmetric 110px margins, 470px bottom)."""
    header = "\n".join([
        "[Script Info]",
        "Title: NEWS246 Cyber Alert Captions",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        # Mobile safe zone: Alignment=2 (bottom-center), symmetric MarginL/R=110, MarginV=470, Bold, Outline 4, Shadow 2
        f"Style: AlertCap,{font_name},{font_size},&H00FFFFFF,&H0000E6FF,&H00000000,&H88000000,"
        "-1,0,0,0,100,100,0,0,1,4,2,2,110,110,470,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])

    chunks = chunk_words(timings)

    # Emit active-word highlighted events (yellow #FFE600 = &H0000E6FF, alternating cyan #00E5FF = &H00FFE500 on alert words)
    alert_words = {"scam", "breach", "hack", "hackers", "patch", "update", "warning", "alert", "stolen", "password", "bank", "malware", "phishing", "zero-day"}
    lines: list[str] = []
    for ch_idx, chunk in enumerate(chunks):
        next_chunk_start = chunks[ch_idx + 1][0].start_sec if ch_idx + 1 < len(chunks) else None
        for wi, active in enumerate(chunk):
            st = active.start_sec
            if wi + 1 < len(chunk):
                en = max(st + 0.05, chunk[wi + 1].start_sec)
            else:
                en = max(st + 0.12, active.end_sec + 0.08)
                if next_chunk_start is not None:
                    en = min(en, max(st + 0.06, next_chunk_start - 0.01))

            parts: list[str] = []
            for j, item in enumerate(chunk):
                clean_w = _esc_ass(item.text.upper())
                if j == wi:
                    low = re.sub(r"[^a-z0-9-]", "", item.text.lower())
                    col = "&H00FFE500&" if low in alert_words else "&H0000E6FF&"
                    parts.append(f"{{\\c{col}\\fscx106\\fscy106}}{clean_w}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                else:
                    parts.append(clean_w)
            lines.append(f"Dialogue: 0,{_ass_ts(st)},{_ass_ts(en)},AlertCap,,0,0,0,,{' '.join(parts)}")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return out_ass


def locate_highlight_timestamp(timings: list[WordTiming], highlight_phrase: str, hook_word_count: int) -> float:
    """Find best timestamp inside Proof Beat [5.2s, 13.5s] to fire the 1.2s yellow highlight wipe."""
    hl_words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in highlight_phrase.split() if len(w) >= 3]
    if hl_words and timings:
        for wt in timings:
            w_norm = re.sub(r"[^a-z0-9]", "", wt.text.lower())
            if w_norm and w_norm == hl_words[0] and 4.8 <= wt.start_sec <= 13.5:
                return round(wt.start_sec, 2)
    # Fallback cleanly to ~1.2s after Proof Beat card lands (4.5s + 1.2s = 5.7s)
    if hook_word_count < len(timings):
        t = timings[hook_word_count].start_sec
        if 4.9 <= t <= 12.5:
            return round(t + 0.4, 2)
    return 5.8


def _write_wav_stereo(path: Path, stereo: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.round(np.clip(stereo, -0.96, 0.96) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


def _generate_fallback_news_bed(out_wav: Path, duration_sec: float) -> Path:
    """Generate a subtle dark broadcast pulse news bed when assets/audio/beds/*.mp3 is empty."""
    n = max(SR, int(round((duration_sec + 2.0) * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    # Deep D-minor sub pad + subtle 110 BPM broadcast tick pulse
    pad = (
        0.18 * np.sin(2.0 * math.pi * 73.42 * t)
        + 0.11 * np.sin(2.0 * math.pi * 110.0 * t)
        + 0.06 * np.sin(2.0 * math.pi * 146.83 * t)
    )
    bpm_hz = 110.0 / 60.0
    pulse_env = 0.55 + 0.45 * np.power(0.5 + 0.5 * np.sin(2.0 * math.pi * bpm_hz * t), 4.0)
    sig = pad * pulse_env * 0.38
    stereo = np.stack([sig, sig * 0.96], axis=1)
    return _write_wav_stereo(out_wav, stereo)


def _generate_fallback_sfx(out_wav: Path, kind: str) -> Path:
    """Generate clean procedural whoosh or alert_ping WAV when assets/audio/sfx/ files are absent."""
    rng = np.random.default_rng(42 if kind == "whoosh" else 99)
    if kind == "alert_ping":
        dur = 0.42
        n = int(dur * SR)
        t = np.arange(n, dtype=np.float64) / SR
        env = np.exp(-t * 9.0) * np.minimum(1.0, t / 0.008)
        tone = (0.65 * np.sin(2.0 * math.pi * 1174.66 * t) + 0.35 * np.sin(2.0 * math.pi * 1760.0 * t)) * env * 0.45
        return _write_wav_stereo(out_wav, np.stack([tone, tone], axis=1))
    # whoosh
    dur = 0.38
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float64) / SR
    env = np.sin(math.pi * t / dur) ** 1.6
    noise = rng.standard_normal(n)
    # Simple moving-average lowpass sweep feel
    k = 18
    smooth = np.convolve(noise, np.ones(k) / k, mode="same") * env * 0.42
    return _write_wav_stereo(out_wav, np.stack([smooth, smooth], axis=1))


def _resolve_sfx(name: str, work_dir: Path) -> Path:
    cand = _SFX_DIR / f"{name}.wav"
    if cand.exists() and cand.stat().st_size > 1000:
        return cand
    return _generate_fallback_sfx(work_dir / f"sfx_{name}.wav", name)


def build_broadcast_audio(
    full_text: str,
    highlight_phrase: str,
    hook_text: str,
    work_dir: Path,
    *,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    tail_pad_sec: float = TAIL_PAD_SEC,
) -> AudioBundle:
    """Synthesize narration, write safe-zone .ass captions, and mix ducked music bed + SFX + 1.5s tail buffer."""
    work_dir.mkdir(parents=True, exist_ok=True)
    voice_wav, timings, speech_dur = synthesize_voiceover(full_text, work_dir, voice=voice, rate=rate)
    ass_path = build_synced_ass(timings, work_dir / "captions.ass")
    hl_start = locate_highlight_timestamp(timings, highlight_phrase, len(hook_text.split()))
    total_dur = speech_dur + tail_pad_sec

    # Pick random music bed from assets/audio/beds/*.mp3 (or generated dark pulse fallback)
    beds = sorted(_BEDS_DIR.glob("*.mp3")) if _BEDS_DIR.exists() else []
    if beds:
        bed_path = random.choice(beds)
        bed_used = bed_path.name
    else:
        bed_path = _generate_fallback_news_bed(work_dir / "fallback_bed.wav", total_dur)
        bed_used = "procedural_news_pulse"

    whoosh_wav = _resolve_sfx("whoosh", work_dir)
    ping_wav = _resolve_sfx("alert_ping", work_dir)

    # Exact SFX cues: alert_ping on badge pop (0.25s) & card logo pop (5.2s); whoosh on card in/out & major cuts
    whoosh_times = [t for t in (4.45, 15.85, 20.2, 24.8) if t < speech_dur - 1.0]
    ping_times = [t for t in (0.25, 5.20) if t < speech_dur - 1.0]

    inputs = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(voice_wav),
        "-stream_loop", "-1", "-i", str(bed_path),
    ]
    fc_parts: list[str] = [
        # Pad narration with mandatory 1.5s tail silence and split for sidechain ducking
        f"[0:a]aresample={SR},aformat=channel_layouts=stereo,apad=pad_dur={tail_pad_sec:.2f},atrim=duration={total_dur:.3f},asplit=2[v_main][v_sc]",
        # Duck music bed to ~-20dB under narration + gentle fade-out over the 1.5s tail buffer
        (
            f"[1:a]aresample={SR},aformat=channel_layouts=stereo,atrim=duration={total_dur:.3f},"
            "volume=-20dB,afade=t=in:st=0:d=0.4,"
            f"afade=t=out:st={max(0.5, total_dur - 1.45):.3f}:d=1.40[bed_base]"
        ),
        "[bed_base][v_sc]sidechaincompress=threshold=0.04:ratio=4:attack=35:release=320:makeup=1[bed_duck]",
    ]

    mix_labels = ["[v_main]", "[bed_duck]"]
    next_idx = 2
    for wt in whoosh_times:
        inputs.extend(["-i", str(whoosh_wav)])
        ms = int(round(wt * 1000))
        fc_parts.append(f"[{next_idx}:a]aresample={SR},aformat=channel_layouts=stereo,volume=-11dB,adelay={ms}|{ms}[sfx_{next_idx}]")
        mix_labels.append(f"[sfx_{next_idx}]")
        next_idx += 1
    for pt in ping_times:
        inputs.extend(["-i", str(ping_wav)])
        ms = int(round(pt * 1000))
        fc_parts.append(f"[{next_idx}:a]aresample={SR},aformat=channel_layouts=stereo,volume=-10dB,adelay={ms}|{ms}[sfx_{next_idx}]")
        mix_labels.append(f"[sfx_{next_idx}]")
        next_idx += 1

    fc_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        "alimiter=limit=0.92,loudnorm=I=-14:TP=-1.5:LRA=9[aout]"
    )

    mixed_wav = work_dir / "broadcast_mix.wav"
    cmd = [
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[aout]",
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
        "-t", f"{total_dur:.3f}",
        str(mixed_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
    if res.returncode != 0 or not mixed_wav.exists():
        raise RuntimeError(f"FFmpeg audio mix failed: {res.stderr[-400:]}")

    return AudioBundle(
        voice_wav=voice_wav,
        mixed_wav=mixed_wav,
        ass_path=ass_path,
        word_timings=timings,
        speech_duration_sec=speech_dur,
        total_duration_sec=_probe_duration(mixed_wav),
        highlight_start_sec=hl_start,
        bed_used=bed_used,
    )
