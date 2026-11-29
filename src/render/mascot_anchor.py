"""Phase 3 (P2): Deterministic animated studio News246 Mascot Anchor (5-viseme lip-sync, blinking, mood states, micro-motion)."""

from __future__ import annotations

import contextlib
import math
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

if TYPE_CHECKING:
    from src.voice.tts import WordTiming

MoodName = Literal["serious", "alert", "confident"]
VisemeName = Literal["closed", "narrow", "mid", "wide", "o_shape"]

MASCOT_SIZE = 270
MASCOT_X0 = 64
MASCOT_Y0 = 1190
MASCOT_BBOX = [MASCOT_X0, MASCOT_Y0, MASCOT_X0 + MASCOT_SIZE, MASCOT_Y0 + MASCOT_SIZE]

_DEFAULT_ANCHOR_ASSET = Path(__file__).resolve().parents[2] / "assets" / "news_anchor" / "anchor_base.jpg"
_O_VOWEL_RE = re.compile(r"(?:oo|ou|ow|au|o|u|w)", flags=re.IGNORECASE)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _hex_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "#3B82F6").strip().lstrip("#")
    if len(s) != 6:
        return (59, 130, 246)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _load_audio_frame_rms(audio_wav: Path, n_frames: int, fps: int = 30) -> list[float]:
    """Compute per-video-frame normalized speech RMS from a PCM WAV."""
    with wave.open(str(audio_wav), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw != 2 or not raw:
        return [0.0] * n_frames
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        samples = samples.reshape(-1, ch).mean(axis=1)
    spf = max(1, int(round(sr / float(fps))))
    rms: list[float] = []
    for i in range(n_frames):
        chunk = samples[i * spf : (i + 1) * spf]
        rms.append(float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0)
    # Normalize robustly against 92nd percentile active energy
    arr = np.asarray(rms, dtype=np.float32)
    p92 = float(np.percentile(arr, 92)) if len(arr) else 0.1
    scale = max(0.06, p92)
    return [min(1.35, v / scale) for v in rms]


def _make_rounded_mask(size: int, radius: int = 24) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def _paint_mood_brows(img: Image.Image, mood: MoodName) -> Image.Image:
    """Apply subtle, pixel-locked mood brow expression right above the glasses top rim."""
    if mood == "confident":
        return img
    out = img.copy()
    w, h = out.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Left and right brow zones sit strictly above glasses top rim (y ~ 0.260..0.290)
    if mood == "serious":
        # Determined gently angled inner brows toward glasses bridge
        draw.line(
            [(int(w * 0.355), int(h * 0.272)), (int(w * 0.468), int(h * 0.292))],
            fill=(118, 74, 34, 155),
            width=max(3, int(w * 0.015)),
        )
        draw.line(
            [(int(w * 0.645), int(h * 0.272)), (int(w * 0.532), int(h * 0.292))],
            fill=(118, 74, 34, 155),
            width=max(3, int(w * 0.015)),
        )
    elif mood == "alert":
        # Subtle lifted arched bright brow highlights for attentive breaking-news energy
        draw.arc(
            [int(w * 0.355), int(h * 0.252), int(w * 0.465), int(h * 0.292)],
            start=195,
            end=345,
            fill=(255, 245, 224, 130),
            width=max(2, int(w * 0.012)),
        )
        draw.arc(
            [int(w * 0.535), int(h * 0.252), int(w * 0.645), int(h * 0.292)],
            start=195,
            end=345,
            fill=(255, 245, 224, 130),
            width=max(2, int(w * 0.012)),
        )
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=1.2))
    return Image.alpha_composite(out, overlay)


def _paint_blink(img: Image.Image, closed_fraction: float) -> Image.Image:
    """Render natural feathered eyelid closure strictly inside the glasses lenses."""
    if closed_fraction <= 0.05:
        return img
    w, h = img.size
    out = img.copy()
    lid_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(lid_layer)

    # Sample warm golden-cream fur right above the eye for seamless eyelid tone
    sample_px = out.getpixel((int(w * 0.42), int(h * 0.285)))
    fur_col = (int(sample_px[0]), int(sample_px[1]), int(sample_px[2]), 248)
    lash_col = (52, 32, 20, 235)

    for cx_f in (0.420, 0.580):
        cx = int(w * cx_f)
        cy = int(h * 0.330)
        rx = int(w * 0.038)
        ry = int(h * 0.031)
        top_y = cy - ry
        lid_bottom = int(top_y + (2 * ry + 2) * min(1.0, closed_fraction))
        draw.ellipse([cx - rx, top_y - 2, cx + rx, lid_bottom], fill=fur_col)
        draw.arc(
            [cx - rx, lid_bottom - 6, cx + rx, lid_bottom + 4],
            start=10,
            end=170,
            fill=lash_col,
            width=max(2, int(w * 0.008)),
        )

    lid_layer = lid_layer.filter(ImageFilter.GaussianBlur(radius=0.7))
    return Image.alpha_composite(out, lid_layer)


def _paint_viseme(img: Image.Image, viseme: VisemeName, mood: MoodName) -> Image.Image:
    """Render seamless 3D-shaded mouth visemes + subtle chin displacement onto the Shiba anchor's cream muzzle."""
    if viseme == "closed":
        return img

    w, h = img.size
    arr = np.asarray(img, dtype=np.uint8).copy()

    # Subtle natural lower-jaw drop proportional to mouth openness
    jaw_shift = {"narrow": 2, "mid": 4, "o_shape": 5, "wide": 7}.get(viseme, 0)
    if jaw_shift > 0:
        y_start = int(h * 0.486)
        y_end = int(h * 0.556)
        x_start = int(w * 0.395)
        x_end = int(w * 0.605)
        patch = arr[y_start : y_end - jaw_shift, x_start:x_end].copy()
        arr[y_start + jaw_shift : y_end, x_start:x_end] = patch

    out = Image.fromarray(arr, mode="RGBA")
    mouth_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(mouth_layer)

    cx = int(w * 0.500)
    cy = int(h * 0.486) + jaw_shift // 2

    # Sample exact cream muzzle fur color right below nose for feathered edge blend
    muzzle_px = img.getpixel((int(w * 0.455), int(h * 0.466)))
    muzzle_col = (int(muzzle_px[0]), int(muzzle_px[1]), int(muzzle_px[2]))

    if viseme == "narrow":
        rx, ry = int(w * 0.056), int(h * 0.015)
    elif viseme == "mid":
        rx, ry = int(w * 0.064), int(h * 0.028)
    elif viseme == "o_shape":
        rx, ry = int(w * 0.036), int(h * 0.034)
    else:  # wide
        rx, ry = int(w * 0.074), int(h * 0.041)

    # Soft cream blend pad covering original closed-mouth shadow line cleanly
    pad_rx = max(rx + 6, int(w * 0.072))
    pad_ry = max(ry + 5, int(h * 0.024))
    draw.ellipse(
        [cx - pad_rx, cy - pad_ry // 2 - 4, cx + pad_rx, cy + pad_ry + 2],
        fill=(*muzzle_col, 215),
    )

    # Outer soft lip shadow rim
    draw.ellipse(
        [cx - rx - 2, cy - ry - 1, cx + rx + 2, cy + ry + 3],
        fill=(48, 30, 34, 210),
    )

    # Deep shaded oral cavity
    draw.ellipse(
        [cx - rx, cy - ry, cx + rx, cy + ry],
        fill=(54, 16, 24, 250),
    )

    # Subtle warm tongue highlight inside lower cavity for mid/wide/o_shape
    if viseme in ("mid", "wide", "o_shape"):
        t_rx = max(4, int(rx * 0.66))
        t_ry = max(3, int(ry * 0.56))
        draw.ellipse(
            [cx - t_rx, cy + int(ry * 0.08), cx + t_rx, cy + ry - 1],
            fill=(196, 88, 102, 230),
        )
        # Tiny upper muzzle teeth glint on wide vowels
        if viseme == "wide":
            draw.rounded_rectangle(
                [cx - int(rx * 0.52), cy - ry + 1, cx + int(rx * 0.52), cy - int(ry * 0.45)],
                radius=2,
                fill=(246, 242, 236, 210),
            )

    # Crisp dark upper-lip curve matching Shiba smile geometry
    smile_lift = 3 if mood == "confident" else (1 if mood == "alert" else 0)
    draw.arc(
        [cx - rx - 4, cy - ry - 4 - smile_lift, cx + rx + 4, cy + ry // 2 + 2],
        start=15,
        end=165,
        fill=(34, 24, 26, 235),
        width=max(2, int(w * 0.008)),
    )

    mouth_layer = mouth_layer.filter(ImageFilter.GaussianBlur(radius=0.6))
    return Image.alpha_composite(out, mouth_layer)


def _build_sprite_bank(anchor_asset: Path, work_size: int = 304) -> dict[tuple[MoodName, VisemeName, str], Image.Image]:
    """Pre-build all pixel-locked (mood, viseme, blink) sprites once from the single master portrait."""
    if not anchor_asset.exists():
        raise FileNotFoundError(f"News246 anchor portrait asset missing: {anchor_asset}")
    with Image.open(anchor_asset) as raw_im:
        # Preserve exact symmetrical 1:1 framing so eye, brow, and mouth landmarks remain pixel-locked
        base = raw_im.convert("RGBA").resize((work_size, work_size), Image.Resampling.LANCZOS)

    bank: dict[tuple[MoodName, VisemeName, str], Image.Image] = {}
    moods: tuple[MoodName, ...] = ("confident", "alert", "serious")
    visemes: tuple[VisemeName, ...] = ("closed", "narrow", "mid", "wide", "o_shape")

    for mood in moods:
        m_img = _paint_mood_brows(base, mood)
        for vis in visemes:
            v_img = _paint_viseme(m_img, vis, mood)
            bank[(mood, vis, "open")] = v_img
            # Only pre-compute blinks for closed/narrow/mid (blinks rarely happen on peak wide shouts, fallback cleanly)
            if vis in ("closed", "narrow", "mid"):
                bank[(mood, vis, "half")] = _paint_blink(v_img, 0.55)
                bank[(mood, vis, "shut")] = _paint_blink(v_img, 1.0)
    return bank


def render_animated_mascot_pip(
    *,
    audio_wav: Path,
    total_dur: float,
    segment_bounds: list[tuple[float, float]],
    segment_moods: list[MoodName],
    segment_accents: list[str],
    word_timings: list[WordTiming],
    out_mov: Path,
    anchor_asset: Path = _DEFAULT_ANCHOR_ASSET,
    fps: int = 30,
) -> tuple[Path, dict[str, Any]]:
    """Render deterministic 270x270 RGBA animated studio mascot PIP (.mov PNG alpha) + QA telemetry."""
    out_mov.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(15, int(round(total_dur * fps)))
    rms_seq = _load_audio_frame_rms(audio_wav, n_frames=n_frames, fps=fps)

    work_size = 304
    bank = _build_sprite_bank(anchor_asset, work_size=work_size)
    rounded_mask = _make_rounded_mask(MASCOT_SIZE, radius=24)

    # Index spoken word timings into fast frame lookup for O-shape vowel detection & active speech tracking
    active_word_at_frame: list[str] = [""] * n_frames
    for wt in word_timings:
        f0 = max(0, int(math.floor(wt.start_sec * fps)))
        f1 = min(n_frames, int(math.ceil(wt.end_sec * fps)))
        for fi in range(f0, f1):
            active_word_at_frame[fi] = wt.text

    # Precompute story transition timestamps for subtle emphasis nod gesture
    transition_times = [b[0] for b in segment_bounds[1:]]

    # Natural blink schedule every ~3.6 - 4.4s (deterministic)
    blink_frames: dict[int, str] = {}
    bt = 2.4
    step_idx = 0
    while bt < total_dur - 0.5:
        bf = int(round(bt * fps))
        if bf + 3 < n_frames:
            blink_frames[bf] = "half"
            blink_frames[bf + 1] = "shut"
            blink_frames[bf + 2] = "shut"
            blink_frames[bf + 3] = "half"
        bt += 3.6 + (step_idx % 3) * 0.42
        step_idx += 1

    def _segment_idx_for_time(t_sec: float) -> int:
        for i, (s0, s1) in enumerate(segment_bounds):
            if s0 <= t_sec < s1:
                return i
        return max(0, len(segment_bounds) - 1)

    # Telemetry tracking for Pre-Export QA
    speech_frames = 0
    speech_visemes_seen: set[str] = set()
    viseme_counts: dict[str, int] = {"closed": 0, "narrow": 0, "mid": 0, "wide": 0, "o_shape": 0}
    moods_used: set[str] = set()
    prev_vis: VisemeName = "closed"
    viseme_transitions = 0

    stderr_log = out_mov.with_suffix(".mascot.ffmpeg.log")
    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{MASCOT_SIZE}x{MASCOT_SIZE}", "-r", str(fps),
        "-i", "pipe:0",
        "-c:v", "png", "-compression_level", "1",
        "-pix_fmt", "rgba",
        str(out_mov),
    ]

    try:
        with stderr_log.open("wb") as err_fh:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)
            assert proc.stdin is not None
            try:
                with contextlib.suppress(BrokenPipeError):
                    for fi in range(n_frames):
                        t = fi / float(fps)
                        seg_i = _segment_idx_for_time(t)
                        mood: MoodName = segment_moods[seg_i] if seg_i < len(segment_moods) else "confident"
                        accent_rgb = _hex_rgb(segment_accents[seg_i] if seg_i < len(segment_accents) else "#3B82F6")
                        moods_used.add(mood)

                        rms = rms_seq[fi]
                        word = active_word_at_frame[fi]
                        in_speech = bool(word) or rms > 0.24

                        # 5-viseme audio + phonetic vowel lip-sync mapping
                        if not in_speech or rms < 0.14:
                            vis: VisemeName = "closed"
                        elif rms < 0.36:
                            vis = "narrow"
                        elif rms < 0.66:
                            vis = "o_shape" if (word and _O_VOWEL_RE.search(word) and (fi // 3) % 2 == 0) else "mid"
                        else:
                            vis = "o_shape" if (word and _O_VOWEL_RE.search(word) and (fi // 4) % 3 == 0) else "wide"

                        viseme_counts[vis] += 1
                        if in_speech:
                            speech_frames += 1
                            speech_visemes_seen.add(vis)
                        if vis != prev_vis:
                            viseme_transitions += 1
                            prev_vis = vis

                        blink_st = blink_frames.get(fi, "open")
                        sprite = bank.get((mood, vis, blink_st)) or bank[(mood, vis, "open")]

                        # Continuous subtle breathing, head tilt sway, and emphasis nod on transitions / strong vocal stress
                        nod = 0.0
                        for tr in transition_times:
                            dt_tr = t - tr
                            if 0.0 <= dt_tr <= 0.45:
                                nod += 2.2 * math.sin(math.pi * dt_tr / 0.45)
                        if rms > 0.88:
                            nod += 0.9 * math.sin(2.0 * math.pi * t * 3.5)

                        angle = 1.45 * math.sin(2.0 * math.pi * t / 5.4) + nod
                        bob_y = int(round(2.4 * math.sin(2.0 * math.pi * t / 3.2)))
                        zoom = 1.0 + 0.010 * math.sin(2.0 * math.pi * t / 3.2)

                        # Rotate & center-crop cleanly inside MASCOT_SIZE x MASCOT_SIZE
                        rot = sprite.rotate(angle, resample=Image.Resampling.BILINEAR, expand=False)
                        crop_span = int(round(MASCOT_SIZE / zoom))
                        cx0 = max(0, (work_size - crop_span) // 2)
                        cy0 = max(0, min(work_size - crop_span, (work_size - crop_span) // 2 + bob_y))
                        frame_im = rot.crop((cx0, cy0, cx0 + crop_span, cy0 + crop_span)).resize(
                            (MASCOT_SIZE, MASCOT_SIZE), Image.Resampling.BILINEAR
                        )

                        # Compose sleek studio PIP frame border + live subtle desk voice-level meter
                        draw = ImageDraw.Draw(frame_im)
                        # Dark translucent bottom desk gloss bar
                        draw.rectangle([0, MASCOT_SIZE - 26, MASCOT_SIZE, MASCOT_SIZE], fill=(9, 14, 28, 195))
                        # Live micro-EQ bars at bottom-right of anchor desk
                        eq_x = MASCOT_SIZE - 58
                        for bi in range(5):
                            bar_phase = abs(math.sin(t * 9.0 + bi * 1.15))
                            bar_h = int(3 + min(14, rms * 13.0 * (0.45 + 0.55 * bar_phase)))
                            bx0 = eq_x + bi * 8
                            draw.rounded_rectangle(
                                [bx0, MASCOT_SIZE - 7 - bar_h, bx0 + 5, MASCOT_SIZE - 7],
                                radius=2,
                                fill=(*accent_rgb, 235),
                            )
                        # Live studio dot at bottom-left of anchor desk
                        draw.ellipse([14, MASCOT_SIZE - 18, 22, MASCOT_SIZE - 10], fill=(*accent_rgb, 255))

                        # Apply clean rounded-corner alpha mask & crisp closed studio border
                        frame_im.putalpha(rounded_mask)
                        bdraw = ImageDraw.Draw(frame_im)
                        bdraw.rounded_rectangle(
                            [1, 1, MASCOT_SIZE - 2, MASCOT_SIZE - 2],
                            radius=24,
                            outline=(*accent_rgb, 235),
                            width=3,
                        )
                        proc.stdin.write(frame_im.tobytes())
            finally:
                with contextlib.suppress(OSError):
                    proc.stdin.close()
            rc = proc.wait()
        if rc != 0:
            err_tail = stderr_log.read_text(encoding="utf-8", errors="ignore")[-500:] if stderr_log.exists() else ""
            raise RuntimeError(f"FFmpeg mascot PIP render failed (rc={rc}): {err_tail}")
    finally:
        stderr_log.unlink(missing_ok=True)

    telemetry = {
        "enabled": True,
        "bbox": list(MASCOT_BBOX),
        "total_frames": n_frames,
        "speech_frames": speech_frames,
        "unique_mouth_states_in_speech": len(speech_visemes_seen),
        "speech_visemes_seen": sorted(speech_visemes_seen),
        "mouth_state_counts": viseme_counts,
        "viseme_transitions": viseme_transitions,
        "blink_count": step_idx,
        "moods_used": sorted(moods_used),
    }
    return out_mov, telemetry
