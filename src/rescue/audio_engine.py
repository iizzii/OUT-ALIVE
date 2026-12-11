"""Per-beat Edge-TTS voiceover, synced mobile-safe .ass captions, and beat-synced procedural SFX audio mix."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.rescue.config import (
    MAX_AUDIO_SEC,
    MIN_AUDIO_SEC,
    TTS_RATE_MAX_PCT,
    TTS_RATE_MIN_PCT,
    ASSETS_AUDIO_DIR,
    BEAT_PAUSE_SEC,
    BRAND_NAME,
    CAPTION_FONT_SIZE,
    CAPTION_LONG_WORD_CHARS,
    CAPTION_MARGIN_L,
    CAPTION_MARGIN_R,
    CAPTION_MARGIN_V,
    CAPTION_MAX_CHARS,
    PRE_AFTERMATH_PAUSE_SEC,
    TAIL_PAD_SEC,
    TTS_RATE,
    TTS_VOICE,
    VIDEO_H,
    VIDEO_W,
)


@dataclass
class WordEvent:
    text: str
    start: float
    end: float
    seg: int = 0        # beat / sentence segment (captions never bleed across segments)
    brk: bool = False   # sentence-ending word (. ? ! ; :) -> hard caption flush after it


def _ffmpeg() -> str:
    bin_path = shutil.which("ffmpeg")
    if not bin_path:
        raise RuntimeError("ffmpeg binary not found in PATH.")
    return bin_path


def _ffprobe() -> str:
    bin_path = shutil.which("ffprobe")
    if not bin_path:
        raise RuntimeError("ffprobe binary not found in PATH.")
    return bin_path


def probe_duration(media_path: Path) -> float:
    res = subprocess.run(
        [
            _ffprobe(),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())


def hex_to_ass_color(hex_color: str) -> str:
    """Convert #RRGGBB to ASS &H00BBGGRR&."""
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
        return "&H0023A6F5&"
    rr, gg, bb = clean[0:2], clean[2:4], clean[4:6]
    return f"&H00{bb.upper()}{gg.upper()}{rr.upper()}&"


def _ass_ts(sec: float) -> str:
    sec = max(0.0, sec)
    cs_total = round(sec * 100)
    h = cs_total // 360000
    m = (cs_total % 360000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def chunk_words(
    words: list[WordEvent],
    *,
    max_chars: int = CAPTION_MAX_CHARS,
    long_word_chars: int = CAPTION_LONG_WORD_CHARS,
) -> list[list[WordEvent]]:
    """Group word events into safe-width chunks (max 16-18 chars, 1-3 words; single word if >= 10 chars).

    Chunks are hard-flushed at every beat boundary (seg change) and after sentence punctuation, so the last
    word of one sentence never shares a caption line with the first word of the next ("PRACTICE HEAVY").
    """
    chunks: list[list[WordEvent]] = []
    cur: list[WordEvent] = []
    cur_len = 0

    for w in words:
        tok = w.text.strip()
        if not tok:
            continue
        if cur and (w.seg != cur[-1].seg or cur[-1].brk):
            chunks.append(cur)
            cur = []
            cur_len = 0
        tlen = len(tok)
        if tlen >= long_word_chars:
            if cur:
                chunks.append(cur)
                cur = []
                cur_len = 0
            chunks.append([w])
            continue
        projected = tlen if not cur else cur_len + 1 + tlen
        if cur and (len(cur) >= 3 or projected > max_chars):
            chunks.append(cur)
            cur = [w]
            cur_len = tlen
        else:
            cur.append(w)
            cur_len = projected

    if cur:
        chunks.append(cur)
    return chunks


def build_captions_ass(
    words: list[WordEvent],
    accent_color: str,
    out_ass: Path,
) -> Path:
    """Write mobile-safe 1080x1920 .ass subtitles with active-word accent highlight."""
    ass_accent = hex_to_ass_color(accent_color)
    header = "\n".join([
        "[Script Info]",
        f"Title: {BRAND_NAME} Documentary Captions",
        "ScriptType: v4.00+",
        f"PlayResX: {VIDEO_W}",
        f"PlayResY: {VIDEO_H}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: RescueCap,DejaVu Sans,{CAPTION_FONT_SIZE},&H00FFFFFF&,{ass_accent},&H00000000&,&H90000000&,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,{CAPTION_MARGIN_L},{CAPTION_MARGIN_R},{CAPTION_MARGIN_V},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])

    chunks = chunk_words(words)
    events: list[tuple[float, float, str]] = []
    prev_end = 0.0

    for chunk in chunks:
        for wi, w in enumerate(chunk):
            st = max(prev_end, w.start)
            en = chunk[wi + 1].start if wi + 1 < len(chunk) else max(w.end, st + 0.08)
            en = max(en, st + 0.04)
            parts: list[str] = []
            for j, item in enumerate(chunk):
                clean = _escape_ass(item.text.upper())
                if j == wi:
                    parts.append(f"{{\\c{ass_accent}\\fscx106\\fscy106}}{clean}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                else:
                    parts.append(clean)
            events.append((st, en, " ".join(parts)))
            prev_end = en

    lines: list[str] = []
    last_en_cs = 0
    for st, en, body in events:
        st_cs = max(last_en_cs, round(st * 100))
        en_cs = max(st_cs + 3, round(en * 100))
        lines.append(f"Dialogue: 0,{_ass_ts(st_cs / 100.0)},{_ass_ts(en_cs / 100.0)},RescueCap,,0,0,0,,{body}")
        last_en_cs = en_cs

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return out_ass


async def _synth_beat_async(text: str, out_mp3: Path, voice: str, rate: str) -> list[WordEvent]:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    words: list[WordEvent] = []
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with out_mp3.open("wb") as fh:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                fh.write(chunk["data"])
            elif ctype == "WordBoundary":
                offset_s = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                tok = str(chunk.get("text") or "").strip()
                if tok:
                    words.append(WordEvent(text=tok, start=offset_s, end=offset_s + max(0.05, dur_s)))
    return words


def _fallback_proportional_words(text: str, duration: float) -> list[WordEvent]:
    tokens = [t for t in text.split() if t.strip()]
    if not tokens:
        return []
    weights = [max(2, len(t)) for t in tokens]
    total_w = float(sum(weights))
    cursor = 0.04
    usable = max(0.2, duration - 0.08)
    out: list[WordEvent] = []
    for tok, w in zip(tokens, weights, strict=True):
        dur = usable * (w / total_w)
        out.append(WordEvent(text=tok, start=cursor, end=cursor + max(0.05, dur)))
        cursor += dur
    return out


def polish_tts_text(text: str) -> str:
    """Smooth awkward vowel-eliding phrases so Edge-TTS enunciates cleanly without clipping."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    s = re.sub(r"\binto immediate\b", "into an immediate", s, flags=re.IGNORECASE)
    s = re.sub(r"\bonto immediate\b", "onto an immediate", s, flags=re.IGNORECASE)
    return s


def _synthesize_single_beat(text: str, out_mp3: Path, rate: str = TTS_RATE) -> tuple[float, list[WordEvent]]:
    spoken = polish_tts_text(text)
    last_exc: Exception | None = None
    words: list[WordEvent] = []
    for attempt in range(3):
        try:
            words = asyncio.run(_synth_beat_async(spoken, out_mp3, TTS_VOICE, rate))
            if out_mp3.is_file() and out_mp3.stat().st_size > 200:
                last_exc = None
                break
        except Exception as exc:
            last_exc = exc
            print(f"[audio_engine] Edge-TTS attempt {attempt + 1}/3 failed: {exc}")
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    if last_exc is not None:
        raise last_exc
    dur = probe_duration(out_mp3)
    if not words:
        words = _fallback_proportional_words(spoken, dur)
    return dur, mark_sentence_breaks(spoken, words)


def _norm_tok(tok: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", tok.lower())


def mark_sentence_breaks(text: str, words: list[WordEvent]) -> list[WordEvent]:
    """Copy sentence punctuation from the narration onto TTS word boundaries (which carry no punctuation)."""
    toks = [t for t in str(text or "").split() if _norm_tok(t)]
    j = 0
    for w in words:
        key = _norm_tok(w.text)
        if not key:
            continue
        for k in range(j, min(len(toks), j + 4)):
            nk = _norm_tok(toks[k])
            if nk == key or nk.startswith(key) or key.startswith(nk):
                w.brk = bool(re.search(r"[.!?;:]['\")\u2019\u201d]*$", toks[k]))
                j = k + 1
                break
    return words



def _rate_pct(rate: str) -> int:
    m = re.match(r"^\s*([+-]?\d+)\s*%\s*$", str(rate or ""))
    return int(m.group(1)) if m else 0


def _fmt_rate(pct: int) -> str:
    return f"{pct:+d}%"


def _concat_voice_track(beat_files: list[tuple[Path, float]], out_wav: Path) -> None:
    """Concatenate beat MP3s with exact silence gaps between them into a 48kHz stereo WAV."""
    cmd = [_ffmpeg(), "-y", "-loglevel", "error"]
    fc_parts: list[str] = []
    labels: list[str] = []
    for idx, (mp3_path, pause_after) in enumerate(beat_files):
        cmd.extend(["-i", str(mp3_path)])
        fc_parts.append(
            f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[b{idx}]"
        )
        labels.append(f"[b{idx}]")
        if pause_after > 0.005:
            fc_parts.append(f"aevalsrc=0:c=stereo:s=48000:d={pause_after:.3f}[p{idx}]")
            labels.append(f"[p{idx}]")
    fc_parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[voice]")
    cmd.extend([
        "-filter_complex", ";".join(fc_parts),
        "-map", "[voice]",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(out_wav),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"FFmpeg voice concat failed: {res.stderr[-400:]}")


def _collect_cutout_sfx_events(
    beats: list[dict[str, Any]],
    timeline_beats: list[dict[str, Any]],
    entities: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Compute exact millisecond SFX cues from entity states + on-screen world events, locked to timeline.json."""
    ent_by_id = {str(e.get("id")): e for e in (entities or []) if isinstance(e, dict)}
    events: list[dict[str, Any]] = []
    prev_env: dict[str, Any] = {}

    def _add(cue: str, b_start: float, b_dur: float, eff_p: float, beat_index: int) -> None:
        cue_ms = max(0, int(round((b_start + max(0.0, min(0.97, eff_p)) * b_dur) * 1000)))
        if not any(ev["cue"] == cue and abs(ev["cue_ms"] - cue_ms) < 400 for ev in events):
            events.append({"cue": cue, "cue_ms": cue_ms, "beat_index": beat_index})

    for beat, tb in zip(beats, timeline_beats, strict=False):
        b_start = float(tb["start"])
        b_dur = max(0.5, float(tb["end"]) - b_start)
        bidx = int(beat.get("beat_index", 0))
        env = beat.get("environment") or {}

        # World events (match stage.html timing: collapse lands at p~0.40, water surges over the beat)
        if env.get("rubble_collapsed") and not prev_env.get("rubble_collapsed"):
            _add("impact_boom", b_start, b_dur, 0.40, bidx)
        if float(env.get("water_level_end", 0) or 0) - float(env.get("water_level_start", 0) or 0) > 0.25:
            _add("water_surge", b_start, b_dur, 0.22, bidx)
        prev_env = env

        for st in beat.get("entity_states") or []:
            if not isinstance(st, dict) or not st.get("visible", True):
                continue
            cue = str(st.get("sfx_cue") or "none").strip().lower()
            motion = str(st.get("motion") or "")
            trig = float(st.get("trigger_p", 0.15) or 0.0)
            asset = str(ent_by_id.get(str(st.get("entity_id")), {}).get("asset_id") or "")
            if motion == "drill_advance_and_jam":
                _add("drill_rumble", b_start, b_dur, trig, bidx)
                _add("metal_jam", b_start, b_dur, 0.62, bidx)
            if motion == "roll_in" and asset in ("ambulance", "fire_truck"):
                _add("siren_pass", b_start, b_dur, trig, bidx)
            if cue in ("", "none"):
                continue
            eff_p = 0.62 if (cue == "metal_jam" and motion == "drill_advance_and_jam") else trig
            if cue == "impact_boom" and motion == "drop_collapse":
                eff_p = trig + 0.18
            _add(cue, b_start, b_dur, eff_p, bidx)

        # Legacy per-beat cutouts (backwards compatibility)
        for co in beat.get("cutouts") or []:
            cue = str(co.get("sfx_cue") or "none").strip().lower()
            if cue not in ("", "none"):
                _add(cue, b_start, b_dur, float(co.get("trigger_p", 0.25)), bidx)

    events.sort(key=lambda ev: ev["cue_ms"])
    # Cap to 12 SFX cues so the FFmpeg filtergraph stays fast and clean
    return events[:12]


def _procedural_sfx_chain(cue: str, cue_ms: int, tag: str) -> list[str]:
    """Build procedural FFmpeg lavfi SFX graph producing stereo 48kHz audio delayed to cue_ms."""
    if cue == "impact_boom":
        return [
            f"sine=frequency=55:sample_rate=48000:duration=0.45,"
            f"afade=t=in:st=0:d=0.01,afade=t=out:st=0.06:d=0.39,volume=-9dB[{tag}s]",
            f"anoisesrc=color=brown:amplitude=0.35:sample_rate=48000:duration=0.45,"
            f"lowpass=f=220,afade=t=in:st=0:d=0.01,afade=t=out:st=0.05:d=0.40,volume=-11dB[{tag}n]",
            f"[{tag}s][{tag}n]amix=inputs=2:duration=longest:normalize=0,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"adelay={cue_ms}|{cue_ms}[{tag}]",
        ]
    if cue == "metal_jam":
        return [
            f"sine=frequency=800:sample_rate=48000:duration=0.25,afade=t=out:st=0.03:d=0.22,volume=-18dB[{tag}a]",
            f"sine=frequency=1140:sample_rate=48000:duration=0.25,afade=t=out:st=0.02:d=0.23,volume=-18dB[{tag}b]",
            f"anoisesrc=color=white:amplitude=0.25:sample_rate=48000:duration=0.25,"
            f"bandpass=f=980:width_type=h:w=520,afade=t=out:st=0.02:d=0.23,volume=-15dB[{tag}c]",
            f"[{tag}a][{tag}b][{tag}c]amix=inputs=3:duration=longest:normalize=0,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"adelay={cue_ms}|{cue_ms}[{tag}]",
        ]
    if cue == "drill_rumble":
        return [
            f"anoisesrc=color=brown:amplitude=0.28:sample_rate=48000:duration=1.35,"
            f"bandpass=f=110:width_type=h:w=90,tremolo=f=16:d=0.55,"
            f"afade=t=in:st=0:d=0.15,afade=t=out:st=1.05:d=0.30,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"volume=-14dB,adelay={cue_ms}|{cue_ms}[{tag}]",
        ]
    if cue == "water_surge":
        return [
            f"anoisesrc=color=pink:amplitude=0.25:sample_rate=48000:duration=0.65,"
            f"bandpass=f=420:width_type=h:w=360,"
            f"afade=t=in:st=0:d=0.22,afade=t=out:st=0.32:d=0.33,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"volume=-14dB,adelay={cue_ms}|{cue_ms}[{tag}]",
        ]
    if cue == "siren_pass":
        return [
            f"sine=frequency=660:sample_rate=48000:duration=0.85,"
            f"vibrato=f=3.2:d=0.45,afade=t=in:st=0:d=0.25,afade=t=out:st=0.45:d=0.40,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"volume=-22dB,adelay={cue_ms}|{cue_ms}[{tag}]",
        ]
    return []


def _mix_final_audio(
    voice_wav: Path,
    crisis_theme: str,
    beat_transitions: list[float],
    sfx_events: list[dict[str, Any]],
    aftermath_start: float,
    spoken_dur: float,
    out_m4a: Path,
) -> dict[str, Any]:
    """Mix voiceover + ambience + cutout SFX cues + transition whooshes + reveal breath/sub-hit + loudnorm."""
    total_dur = spoken_dur + TAIL_PAD_SEC
    amb_file = ASSETS_AUDIO_DIR / "ambience" / f"{crisis_theme}.mp3"
    whoosh_file = ASSETS_AUDIO_DIR / "sfx" / "whoosh.wav"
    subhit_file = ASSETS_AUDIO_DIR / "sfx" / "sub_hit.wav"

    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-i", str(voice_wav)]
    next_idx = 1
    amb_mode = "procedural_brown_rumble"
    fc: list[str] = []

    # 1. Voiceover + 1.8s tail silence
    fc.append(
        f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
        f"apad=pad_dur={TAIL_PAD_SEC:.3f},atrim=duration={total_dur:.3f},asetpts=PTS-STARTPTS[vo]"
    )

    # 2. Ambience bed with -12 dB reveal breath dip during 0.45s pause before aftermath_beat
    dip_start = max(0.0, aftermath_start - PRE_AFTERMATH_PAUSE_SEC)
    dip_end = max(dip_start + 0.1, aftermath_start - 0.03)
    dip_expr = f"if(between(t,{dip_start:.3f},{dip_end:.3f}),0.25,1.0)"

    if amb_file.is_file() and amb_file.stat().st_size > 1000:
        cmd.extend(["-stream_loop", "-1", "-i", str(amb_file)])
        amb_idx = next_idx
        next_idx += 1
        amb_mode = amb_file.name
        fc.append(
            f"[{amb_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"atrim=duration={total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume=-18dB,volume='{dip_expr}':eval=frame[amb]"
        )
    else:
        fc.append(
            f"anoisesrc=color=brown:amplitude=0.045:sample_rate=48000:duration={total_dur:.3f},"
            f"lowpass=f=180,highpass=f=32,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"volume=-12dB,volume='{dip_expr}':eval=frame[amb]"
        )

    mix_inputs = ["[vo]", "[amb]"]

    # 3. Beat-synced cutout SFX cues (optional WAV in assets/audio/sfx/{cue}.wav or procedural lavfi)
    for k, ev in enumerate(sfx_events):
        cue = ev["cue"]
        cue_ms = int(ev["cue_ms"])
        tag = f"sfx{k}"
        wav_file = ASSETS_AUDIO_DIR / "sfx" / f"{cue}.wav"
        if wav_file.is_file() and wav_file.stat().st_size > 500:
            cmd.extend(["-i", str(wav_file)])
            idx = next_idx
            next_idx += 1
            fc.append(
                f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"atrim=duration=1.5,volume=-13dB,adelay={cue_ms}|{cue_ms}[{tag}]"
            )
            mix_inputs.append(f"[{tag}]")
        else:
            chain = _procedural_sfx_chain(cue, cue_ms, tag)
            if chain:
                fc.extend(chain)
                mix_inputs.append(f"[{tag}]")

    # 4. Soft 0.22s cut_whoosh on every beat transition
    valid_transitions = [t for t in beat_transitions if 0.5 < t < spoken_dur - 0.5][:7]
    if valid_transitions:
        if whoosh_file.is_file() and whoosh_file.stat().st_size > 500:
            cmd.extend(["-i", str(whoosh_file)])
            w_idx = next_idx
            next_idx += 1
            for k, ts in enumerate(valid_transitions):
                ms = int(round(ts * 1000))
                fc.append(
                    f"[{w_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    f"atrim=duration=0.35,volume=-16dB,adelay={ms}|{ms}[wh{k}]"
                )
                mix_inputs.append(f"[wh{k}]")
        else:
            for k, ts in enumerate(valid_transitions):
                ms = int(round(ts * 1000))
                fc.append(
                    f"anoisesrc=color=pink:amplitude=0.06:sample_rate=48000:duration=0.22,"
                    f"highpass=f=600,lowpass=f=2400,afade=t=in:st=0:d=0.08,afade=t=out:st=0.10:d=0.12,"
                    f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    f"volume=-16dB,adelay={ms}|{ms}[wh{k}]"
                )
                mix_inputs.append(f"[wh{k}]")

    # 5. Deep sub-bass hit right on the aftermath reveal frame
    if aftermath_start > 1.0:
        ms_am = int(round(aftermath_start * 1000))
        if subhit_file.is_file() and subhit_file.stat().st_size > 500:
            cmd.extend(["-i", str(subhit_file)])
            s_idx = next_idx
            next_idx += 1
            fc.append(
                f"[{s_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"atrim=duration=0.9,volume=-13dB,adelay={ms_am}|{ms_am}[sub]"
            )
        else:
            fc.append(
                f"sine=frequency=52:sample_rate=48000:duration=0.60,"
                f"afade=t=in:st=0:d=0.02,afade=t=out:st=0.10:d=0.50,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                f"volume=-12dB,adelay={ms_am}|{ms_am}[sub]"
            )
        mix_inputs.append("[sub]")

    # 6. Mix, loudnorm to -15 LUFS, and clean 0.55s fade-out tail
    fade_st = max(0.5, total_dur - 0.55)
    fc.append(
        f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0,"
        f"loudnorm=I=-15:TP=-1.5:LRA=9,"
        f"atrim=duration={total_dur:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=out:st={fade_st:.3f}:d=0.55[aout]"
    )

    cmd.extend([
        "-filter_complex", ";".join(fc),
        "-map", "[aout]",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(out_m4a),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    if res.returncode != 0 or not out_m4a.exists():
        raise RuntimeError(f"FFmpeg audio mix failed: {res.stderr[-450:]}")

    return {"ambience_source": amb_mode, "total_duration": round(probe_duration(out_m4a), 3)}


def build_rescue_audio(script_data: dict[str, Any], work_dir: Path) -> dict[str, Any]:
    """Synthesize per-beat TTS, save work/timeline.json, work/captions.ass, and work/audio_mix.m4a."""
    audio_dir = work_dir / "audio_beats"
    audio_dir.mkdir(parents=True, exist_ok=True)

    beats = script_data["beats"]
    aftermath = script_data["aftermath_beat"]
    crisis_theme = str(script_data.get("crisis_theme") or "underground_shaft")
    accent_color = str(script_data.get("accent_color") or "#F5A623")

    rate_pct = _rate_pct(TTS_RATE)
    for attempt in range(3):
        rate = _fmt_rate(rate_pct)
        beat_files: list[tuple[Path, float]] = []
        timeline_beats: list[dict[str, Any]] = []
        all_words: list[WordEvent] = []
        transitions: list[float] = []
        cursor = 0.0

        for i, beat in enumerate(beats):
            mp3_path = audio_dir / f"beat_{i}.mp3"
            dur, b_words = _synthesize_single_beat(str(beat["narration"]), mp3_path, rate)
            start_t = cursor
            end_t = start_t + dur
            for w in b_words:
                all_words.append(WordEvent(text=w.text, start=start_t + w.start, end=start_t + w.end, seg=i, brk=w.brk))

            pause_after = PRE_AFTERMATH_PAUSE_SEC if i == len(beats) - 1 else BEAT_PAUSE_SEC
            beat_files.append((mp3_path, pause_after))
            timeline_beats.append({
                "beat_index": int(beat["beat_index"]),
                "role": beat["role"],
                "start": round(start_t, 3),
                "end": round(end_t + pause_after, 3),
                "speech_end": round(end_t, 3),
                "duration": round(dur, 3),
            })
            cursor = end_t + pause_after
            if i < len(beats) - 1:
                transitions.append(round(cursor, 3))

        # Aftermath beat starts on exact frame cursor = last beat end + PRE_AFTERMATH_PAUSE_SEC
        am_mp3 = audio_dir / "aftermath.mp3"
        am_dur, am_words = _synthesize_single_beat(str(aftermath["narration"]), am_mp3, rate)
        am_start = cursor
        am_end = am_start + am_dur
        for w in am_words:
            all_words.append(WordEvent(text=w.text, start=am_start + w.start, end=am_start + w.end,
                                       seg=len(beats), brk=w.brk))
        beat_files.append((am_mp3, 0.0))

        # Duration guard: Shorts/Reels must stay < 60s -> retime the voice instead of failing QA
        total = am_end + TAIL_PAD_SEC
        if total > MAX_AUDIO_SEC - 0.3 and rate_pct < TTS_RATE_MAX_PCT:
            new_pct = min(TTS_RATE_MAX_PCT, rate_pct + int((total / (MAX_AUDIO_SEC - 1.2) - 1.0) * 100) + 2)
        elif total < MIN_AUDIO_SEC + 0.3 and rate_pct > TTS_RATE_MIN_PCT:
            new_pct = max(TTS_RATE_MIN_PCT, rate_pct - int((1.0 - total / (MIN_AUDIO_SEC + 1.0)) * 100) - 2)
        else:
            break
        if new_pct == rate_pct or attempt == 2:
            break
        print(f"[audio_engine] total {total:.2f}s outside target window -> re-voicing at rate {_fmt_rate(new_pct)}")
        rate_pct = new_pct

    spoken_dur = am_end
    voice_wav = work_dir / "voice_concat.wav"
    _concat_voice_track(beat_files, voice_wav)

    ass_path = work_dir / "captions.ass"
    build_captions_ass(all_words, accent_color, ass_path)

    sfx_events = _collect_cutout_sfx_events(beats, timeline_beats, script_data.get("entities") or [])
    # Cold-open sting: a deep impact hit on the very first frame grabs attention before the hook line lands
    if not any(ev["cue_ms"] < 400 for ev in sfx_events):
        sfx_events.insert(0, {"cue": "impact_boom", "cue_ms": 40, "beat_index": 0})
    mix_m4a = work_dir / "audio_mix.m4a"
    mix_info = _mix_final_audio(
        voice_wav=voice_wav,
        crisis_theme=crisis_theme,
        beat_transitions=transitions,
        sfx_events=sfx_events,
        aftermath_start=am_start,
        spoken_dur=spoken_dur,
        out_m4a=mix_m4a,
    )

    timeline = {
        "spoken_duration": round(spoken_dur, 3),
        "tail_pad_sec": TAIL_PAD_SEC,
        "total_duration": mix_info["total_duration"],
        "ambience_source": mix_info["ambience_source"],
        "sfx_events": sfx_events,
        "beats": timeline_beats,
        "aftermath": {
            "start": round(am_start, 3),
            "end": round(am_end, 3),
            "duration": round(am_dur, 3),
        },
        "word_count": len(all_words),
        "tts_rate": _fmt_rate(rate_pct),
        "words": [asdict(w) for w in all_words],
    }
    timeline_path = work_dir / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"[audio_engine] speech={spoken_dur:.2f}s total={mix_info['total_duration']:.2f}s "
        f"words={len(all_words)} sfx={len(sfx_events)} amb={mix_info['ambience_source']}"
    )
    return timeline
