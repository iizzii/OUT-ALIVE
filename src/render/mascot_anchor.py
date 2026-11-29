"""Phase 3 (P0): Integrated News246 Broadcast Studio Anchor Desk with Matched 6-State Canine Viseme Sprite Rig."""

from __future__ import annotations

import contextlib
import math
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

if TYPE_CHECKING:
    from src.voice.tts import WordTiming

MoodName = Literal["serious", "alert", "confident"]
VisemeName = Literal["closed", "slight_open", "open_mid", "open_wide", "narrow_o"]

# Full-width lower studio foreground geometry (exact 4:3 matching studio anchor desk assets)
ANCHOR_W = 1080
ANCHOR_H = 810
ANCHOR_Y0 = 1110  # Spans y = 1110..1920; head/muzzle sits cleanly in y = 1195..1525 (above bottom 380px UI!)
ANCHOR_STRIP_BBOX = [0, ANCHOR_Y0, ANCHOR_W, ANCHOR_Y0 + ANCHOR_H]
# Exact head/muzzle ROI inside 1080x1920 canvas (used by Pre-Export QA to verify live canine lip-sync!)
ANCHOR_FACE_ROI = [420, 1290, 660, 1525]
# Compatibility aliases
MASCOT_BBOX = list(ANCHOR_FACE_ROI)
MASCOT_X0 = 0
MASCOT_Y0 = ANCHOR_Y0

_STUDIO_SPRITES_DIR = Path(__file__).resolve().parents[2] / "assets" / "news_anchor" / "studio"
_O_VOWEL_RE = re.compile(r"(?:oo|ou|ow|au|o|u|w)", flags=re.IGNORECASE)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _hex_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "#DC2626").strip().lstrip("#")
    if len(s) != 6:
        return (220, 38, 38)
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
    arr = np.asarray(rms, dtype=np.float32)
    p92 = float(np.percentile(arr, 92)) if len(arr) else 0.1
    scale = max(0.06, p92)
    return [min(1.35, v / scale) for v in rms]


def _align_sprite_to_base(base_rgb: np.ndarray, cand_rgb: np.ndarray) -> np.ndarray:
    """Register *cand_rgb* to *base_rgb* using glasses/nose-bridge template match so suit & desk never drift."""
    h, w = base_rgb.shape[:2]
    # Anchor on the crisp glasses bridge + black nose zone
    ty0, ty1 = int(h * 0.25), int(h * 0.43)
    tx0, tx1 = int(w * 0.40), int(w * 0.62)
    tmpl = cv2.cvtColor(base_rgb[ty0:ty1, tx0:tx1], cv2.COLOR_RGB2GRAY)

    pad = 14
    sy0, sy1 = max(0, ty0 - pad), min(h, ty1 + pad)
    sx0, sx1 = max(0, tx0 - pad), min(w, tx1 + pad)
    search = cv2.cvtColor(cand_rgb[sy0:sy1, sx0:sx1], cv2.COLOR_RGB2GRAY)

    res = cv2.matchTemplate(search, tmpl, cv2.TM_CCOEFF_NORMED)
    _, _, _, max_loc = cv2.minMaxLoc(res)
    dx = (tx0 - sx0) - max_loc[0]
    dy = (ty0 - sy0) - max_loc[1]
    if abs(dx) > 12 or abs(dy) > 12 or (dx == 0 and dy == 0):
        return cand_rgb
    mat = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(cand_rgb, mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _feathered_ellipse_mask(w: int, h: int, box_norm: tuple[float, float, float, float], blur_px: float) -> np.ndarray:
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    x0, y0, x1, y1 = (
        int(w * box_norm[0]),
        int(h * box_norm[1]),
        int(w * box_norm[2]),
        int(h * box_norm[3]),
    )
    draw.ellipse([x0, y0, x1, y1], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=blur_px))
    return (np.asarray(mask, dtype=np.float32) / 255.0)[:, :, None]


def _blend_patch(base_rgb: np.ndarray, patch_rgb: np.ndarray, alpha_3: np.ndarray) -> np.ndarray:
    out = base_rgb.astype(np.float32) * (1.0 - alpha_3) + patch_rgb.astype(np.float32) * alpha_3
    return np.clip(out, 0, 255).astype(np.uint8)


def _compute_studio_foreground_alpha(base_rgb: np.ndarray) -> np.ndarray:
    """Compute smooth foreground matte keying out ONLY the uniform dark navy studio backdrop above the desk."""
    h, w = base_rgb.shape[:2]
    # Sample top-left & top-right uniform studio backdrop color
    corner_bg = np.median(
        np.vstack([base_rgb[8:40, 8:60].reshape(-1, 3), base_rgb[8:40, w - 60 : w - 8].reshape(-1, 3)]),
        axis=0,
    ).astype(np.float32)
    dist = np.linalg.norm(base_rgb.astype(np.float32) - corner_bg[None, None, :], axis=2)

    # Smooth key ramp: pure backdrop -> alpha 0, anchor silhouette -> alpha 1
    fg_alpha = np.clip((dist - 10.0) / 22.0, 0.0, 1.0).astype(np.float32)

    # Protect the entire anchor face/body interior & lower curved NEWS246 desk from any accidental holes
    protect = Image.new("L", (w, h), 0)
    pdraw = ImageDraw.Draw(protect)
    # Full curved desk + mic foreground below y = 0.67*h stays 100% solid opaque
    pdraw.rectangle([0, int(h * 0.68), w, h], fill=255)
    # Interior of anchor head & dark navy suit jacket stays 100% solid opaque (never keyed out by navy backdrop!)
    pdraw.ellipse([int(w * 0.39), int(h * 0.16), int(w * 0.63), int(h * 0.56)], fill=255)
    pdraw.polygon(
        [
            (int(w * 0.36), int(h * 0.50)),
            (int(w * 0.62), int(h * 0.50)),
            (int(w * 0.66), int(h * 0.76)),
            (int(w * 0.30), int(h * 0.76)),
        ],
        fill=255,
    )
    protect_arr = np.asarray(protect.filter(ImageFilter.GaussianBlur(radius=6.0)), dtype=np.float32) / 255.0
    fg_alpha = np.maximum(fg_alpha, protect_arr)

    # Clean smooth feather along top border (y=0..48) so studio backdrop never shows any line
    top_fade = np.linspace(0.0, 1.0, 48, dtype=np.float32)[:, None]
    fg_alpha[:48, :] *= top_fade

    # Gentle anti-aliased edge smoothing
    fg_alpha = cv2.GaussianBlur(fg_alpha, (5, 5), 1.0)
    return np.clip(fg_alpha, 0.0, 1.0)[:, :, None]


def _load_canine_sprite_rig(
    sprites_dir: Path = _STUDIO_SPRITES_DIR,
) -> tuple[dict[tuple[str, VisemeName, bool], np.ndarray], np.ndarray, np.ndarray]:
    """Load the 7 pixel-locked studio Shiba sprites & compose seamless canine mouth/blink/serious combinations."""
    closed_p = sprites_dir / "closed.jpg"
    if not closed_p.exists():
        raise FileNotFoundError(f"Matched canine studio anchor sprite missing: {closed_p}")

    def _load_rgb(name: str) -> np.ndarray:
        p = sprites_dir / f"{name}.jpg"
        src = p if p.exists() else closed_p
        with Image.open(src) as im:
            return np.asarray(im.convert("RGB").resize((ANCHOR_W, ANCHOR_H), Image.Resampling.LANCZOS), dtype=np.uint8)

    base_closed = _load_rgb("closed")
    raw_visemes: dict[VisemeName, np.ndarray] = {
        "closed": base_closed,
        "slight_open": _align_sprite_to_base(base_closed, _load_rgb("slight_open")),
        "open_mid": _align_sprite_to_base(base_closed, _load_rgb("open_mid")),
        "open_wide": _align_sprite_to_base(base_closed, _load_rgb("open_wide")),
        "narrow_o": _align_sprite_to_base(base_closed, _load_rgb("narrow_o")),
    }
    raw_blink = _align_sprite_to_base(base_closed, _load_rgb("blink"))
    raw_serious = _align_sprite_to_base(base_closed, _load_rgb("serious"))

    # Precise anatomical feathered masks (ONLY canine lower jaw/muzzle changes; suit, glasses, nose, desk stay 100% locked!)
    jaw_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.435, 0.395, 0.610, 0.545), blur_px=12.0)
    eyes_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.415, 0.275, 0.615, 0.355), blur_px=6.0)
    brows_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.370, 0.190, 0.640, 0.365), blur_px=10.0)
    serious_closed_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.370, 0.190, 0.640, 0.520), blur_px=12.0)

    rig: dict[tuple[str, VisemeName, bool], np.ndarray] = {}
    for mood_key in ("welcoming", "serious"):
        mood_base = (
            _blend_patch(base_closed, raw_serious, serious_closed_mask)
            if mood_key == "serious"
            else base_closed
        )
        for vis_name, raw_v in raw_visemes.items():
            if vis_name == "closed":
                frame = mood_base
            else:
                # Start from base + subtle serious brows if serious mood, then blend ONLY the real canine open-jaw patch
                canvas = _blend_patch(base_closed, raw_serious, brows_mask) if mood_key == "serious" else base_closed
                frame = _blend_patch(canvas, raw_v, jaw_mask)
            rig[(mood_key, vis_name, False)] = frame
            rig[(mood_key, vis_name, True)] = _blend_patch(frame, raw_blink, eyes_mask)

    fg_alpha = _compute_studio_foreground_alpha(base_closed)
    return rig, base_closed, fg_alpha


def render_studio_anchor_desk(
    *,
    audio_wav: Path,
    studio_backdrop_path: Path,
    total_dur: float,
    segment_bounds: list[tuple[float, float]],
    segment_moods: list[MoodName],
    segment_accents: list[str],
    word_timings: list[WordTiming],
    out_mp4: Path,
    sprites_dir: Path = _STUDIO_SPRITES_DIR,
    fps: int = 30,
) -> tuple[Path, dict[str, Any]]:
    """Render integrated 1080x810 studio Shiba anchor desk strip (y=1110..1920) with matched canine visemes & smooth crossfade."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(15, int(round(total_dur * fps)))
    speech_sidecar = audio_wav.with_suffix(".speech.wav")
    lip_sync_wav = speech_sidecar if speech_sidecar.exists() else audio_wav
    rms_seq = _load_audio_frame_rms(lip_sync_wav, n_frames=n_frames, fps=fps)
    rig, _base_closed, fg_alpha = _load_canine_sprite_rig(sprites_dir)

    # Load exact lower studio backdrop slice [y=1110..1920] so anchor blends seamlessly with ZERO box edges!
    with Image.open(studio_backdrop_path) as b_im:
        full_bg = np.asarray(b_im.convert("RGB").resize((1080, 1920), Image.Resampling.LANCZOS), dtype=np.uint8)
    bg_slice = full_bg[ANCHOR_Y0 : ANCHOR_Y0 + ANCHOR_H, 0:ANCHOR_W].astype(np.float32)

    # Pre-bake studio backdrop blend once per rig state -> blazing-fast frame rendering!
    composited_rig: dict[tuple[str, VisemeName, bool], np.ndarray] = {}
    for k, rgb in rig.items():
        comp = rgb.astype(np.float32) * fg_alpha + bg_slice * (1.0 - fg_alpha)
        composited_rig[k] = np.clip(comp, 0, 255).astype(np.uint8)

    # Exact spoken word lookup per frame (tight boundaries so mouth NEVER opens during music or pauses!)
    has_word_timings = bool(word_timings)
    active_word_at_frame: list[str] = [""] * n_frames
    for wt in word_timings:
        f0 = max(0, int(round(wt.start_sec * fps)))
        f1 = min(n_frames, int(round(wt.end_sec * fps)))
        for fi in range(f0, f1):
            active_word_at_frame[fi] = wt.text

    transition_times = [b[0] for b in segment_bounds[1:]]

    # Natural blink schedule every 3.6 - 4.5s (4-frame blink)
    blink_set: set[int] = set()
    bt = 2.6
    blink_count = 0
    while bt < total_dur - 0.5:
        bf = int(round(bt * fps))
        for off in range(4):
            if bf + off < n_frames:
                blink_set.add(bf + off)
        bt += 3.6 + (blink_count % 3) * 0.45
        blink_count += 1

    def _segment_idx_for_time(t_sec: float) -> int:
        for i, (s0, s1) in enumerate(segment_bounds):
            if s0 <= t_sec < s1:
                return i
        return max(0, len(segment_bounds) - 1)

    # 15 fps smoothed canine viseme timeline strictly gated on actual speech (0% mouth motion when silent!)
    viseme_seq: list[VisemeName] = []
    speech_frames = 0
    silent_frames = 0
    silent_mouth_open_frames = 0
    speech_visemes_seen: set[str] = set()
    viseme_counts: dict[str, int] = {"closed": 0, "slight_open": 0, "open_mid": 0, "open_wide": 0, "narrow_o": 0}
    moods_used: set[str] = set()

    cur_vis: VisemeName = "closed"
    for fi in range(n_frames):
        word = active_word_at_frame[fi]
        rms = rms_seq[fi]
        # Hard speech gate: if word timings exist, mouth ONLY moves inside spoken words AND when vocal energy is present!
        in_speech = (bool(word) and rms >= 0.06) if has_word_timings else (rms >= 0.14)
        if not in_speech:
            # Snap closed immediately on EVERY silent/music/pause frame (never hold open across pauses!)
            cur_vis = "closed"
        elif fi % 2 == 0 or cur_vis == "closed":
            rms_pair = 0.5 * (rms + rms_seq[min(n_frames - 1, fi + 1)])
            if rms_pair < 0.10:
                cur_vis = "closed"
            elif rms_pair < 0.30:
                cur_vis = "slight_open"
            elif rms_pair < 0.62:
                cur_vis = "narrow_o" if (word and _O_VOWEL_RE.search(word) and (fi // 4) % 2 == 0) else "open_mid"
            else:
                cur_vis = "narrow_o" if (word and _O_VOWEL_RE.search(word) and (fi // 6) % 3 == 0) else "open_wide"

        viseme_seq.append(cur_vis)
        viseme_counts[cur_vis] += 1
        if in_speech:
            speech_frames += 1
            speech_visemes_seen.add(cur_vis)
        else:
            silent_frames += 1
            if cur_vis != "closed":
                silent_mouth_open_frames += 1

    viseme_transitions = sum(1 for i in range(1, n_frames) if viseme_seq[i] != viseme_seq[i - 1])

    # Desk split line: lower curved NEWS246 desk stays rock-solid; upper Shiba torso breathes & nods gently!
    desk_split_y = int(ANCHOR_H * 0.70)  # y = 567 in strip coords
    desk_static_ref = composited_rig[("welcoming", "closed", False)][desk_split_y:, :].copy()

    stderr_log = out_mp4.with_suffix(".anchor.ffmpeg.log")
    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{ANCHOR_W}x{ANCHOR_H}", "-r", str(fps),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "17",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        str(out_mp4),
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
                        raw_mood: MoodName = segment_moods[seg_i] if seg_i < len(segment_moods) else "confident"
                        mood_key = "serious" if raw_mood == "serious" else "welcoming"
                        moods_used.add(raw_mood)
                        accent_rgb = _hex_rgb(segment_accents[seg_i] if seg_i < len(segment_accents) else "#DC2626")

                        vis = viseme_seq[fi]
                        is_blink = fi in blink_set
                        frame = composited_rig[(mood_key, vis, is_blink)]

                        # Smooth 50/50 crossfade between active speech visemes (keep transitions to closed crisp!)
                        if fi > 0 and viseme_seq[fi - 1] != vis and vis != "closed":
                            prev_f = composited_rig[(mood_key, viseme_seq[fi - 1], (fi - 1) in blink_set)]
                            frame = cv2.addWeighted(prev_f, 0.45, frame, 0.55, 0.0)
                        else:
                            frame = frame.copy()

                        # Subtle studio idle breathing + gentle head nod ONLY on stressed spoken words & transitions
                        rms = rms_seq[fi]
                        is_speaking_now = vis != "closed"
                        nod_y = 0.0
                        for tr in transition_times:
                            dt_tr = t - tr
                            if 0.0 <= dt_tr <= 0.48:
                                nod_y += 3.0 * math.sin(math.pi * dt_tr / 0.48)
                        if is_speaking_now and rms > 0.80:
                            nod_y += 1.6 * math.sin(2.0 * math.pi * t * 3.0)

                        breath_dy = int(round(2.0 * math.sin(2.0 * math.pi * t / 3.8) + nod_y))
                        sway_dx = int(round(1.5 * math.sin(2.0 * math.pi * t / 5.8)))

                        if breath_dy != 0 or sway_dx != 0:
                            upper = frame[:desk_split_y, :]
                            mat = np.float32([[1, 0, sway_dx], [0, 1, breath_dy]])
                            frame[:desk_split_y, :] = cv2.warpAffine(
                                upper, mat, (ANCHOR_W, desk_split_y),
                                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
                            )

                        # Keep curved NEWS246 desk locked rock-solid + subtle edition-tinted rim light accent strip
                        frame[desk_split_y:, :] = desk_static_ref
                        rim_y = desk_split_y + 12
                        rim_band = frame[rim_y : rim_y + 4, 24 : ANCHOR_W - 24].astype(np.float32)
                        tint = np.array(accent_rgb, dtype=np.float32)[None, None, :]
                        pulse_w = 0.24 + 0.10 * math.sin(2.0 * math.pi * t / 2.6)
                        frame[rim_y : rim_y + 4, 24 : ANCHOR_W - 24] = np.clip(
                            rim_band * (1.0 - pulse_w) + tint * pulse_w, 0, 255
                        ).astype(np.uint8)

                        proc.stdin.write(frame.tobytes())
            finally:
                with contextlib.suppress(OSError):
                    proc.stdin.close()
            rc = proc.wait()
        if rc != 0:
            err_tail = stderr_log.read_text(encoding="utf-8", errors="ignore")[-500:] if stderr_log.exists() else ""
            raise RuntimeError(f"FFmpeg studio anchor desk render failed (rc={rc}): {err_tail}")
    finally:
        stderr_log.unlink(missing_ok=True)

    telemetry = {
        "enabled": True,
        "animation_method": "matched_6_sprite_canine_viseme_rig_15fps_crossfade",
        "speech_gated_on_dry_vocals": speech_sidecar.exists(),
        "bbox": list(ANCHOR_FACE_ROI),
        "strip_bbox": list(ANCHOR_STRIP_BBOX),
        "total_frames": n_frames,
        "speech_frames": speech_frames,
        "silent_frames": silent_frames,
        "silent_mouth_open_frames": silent_mouth_open_frames,
        "unique_mouth_states_in_speech": len(speech_visemes_seen),
        "speech_visemes_seen": sorted(speech_visemes_seen),
        "mouth_state_counts": viseme_counts,
        "viseme_transitions": viseme_transitions,
        "blink_count": blink_count,
        "moods_used": sorted(moods_used),
    }
    return out_mp4, telemetry
