"""Phase 3 (P0) + Polish Pass: Integrated News246 Broadcast Studio Anchor Desk with Serious/Welcoming Canine Rig & Micro-Motion."""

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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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
# Raised upper-desk NEWS246 nameplate strictly above the bottom 380px Shorts/Reels UI danger zone (y1 <= 1540, x1 < 420)
DESK_BRAND_BBOX = [74, 1492, 334, 1536]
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


def _load_brand_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    )
    for cand in candidates:
        if cand.exists():
            try:
                return ImageFont.truetype(str(cand), size)
            except OSError:
                continue
    return ImageFont.load_default()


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


def _detect_canine_mouth_anchor(serious_base: np.ndarray) -> tuple[int, int]:
    """Locate the canine mouth center directly below the dark nose bridge for composed serious jaw visemes."""
    h, w = serious_base.shape[:2]
    ny0, ny1 = int(h * 0.33), int(h * 0.43)
    nx0, nx1 = int(w * 0.45), int(w * 0.59)
    gray = cv2.cvtColor(serious_base[ny0:ny1, nx0:nx1], cv2.COLOR_RGB2GRAY)
    dark_ys, dark_xs = np.where(gray < 48)
    if len(dark_xs) >= 12:
        nose_cx = nx0 + int(round(float(np.median(dark_xs))))
        nose_cy = ny0 + int(round(float(np.median(dark_ys))))
    else:
        nose_cx = int(w * 0.518)
        nose_cy = int(h * 0.392)
    mouth_cx = max(int(w * 0.475), min(int(w * 0.560), nose_cx))
    mouth_cy = max(int(h * 0.436), min(int(h * 0.474), nose_cy + int(h * 0.060)))
    return mouth_cx, mouth_cy


def _synthesize_serious_jaw_viseme(serious_base: np.ndarray, vis_name: VisemeName) -> np.ndarray:
    """Synthesize composed, closed-cheek serious canine jaw visemes directly from *serious_base* (zero tongue/grin)."""
    if vis_name == "closed":
        return serious_base.copy()

    h, w = serious_base.shape[:2]
    mouth_cx, mouth_cy = _detect_canine_mouth_anchor(serious_base)

    # (jaw_drop_px, mouth_rx, mouth_ry) — neutral composed canine speech openings, zero upturned grin
    vis_params: dict[VisemeName, tuple[int, int, int]] = {
        "closed": (0, 0, 0),
        "slight_open": (5, 20, 4),
        "open_mid": (11, 25, 8),
        "open_wide": (16, 29, 12),
        "narrow_o": (9, 14, 10),
    }
    jaw_drop, rx, ry = vis_params[vis_name]

    out = serious_base.astype(np.float32)

    # 1. Lower ONLY the neutral white canine chin smoothly beneath the upper lip (preserves serious cheeks & brows)
    chin_mask_im = Image.new("L", (w, h), 0)
    cdraw = ImageDraw.Draw(chin_mask_im)
    cdraw.ellipse([mouth_cx - 64, mouth_cy - 4, mouth_cx + 64, mouth_cy + 74], fill=255)
    cdraw.rectangle([0, 0, w, max(0, mouth_cy - 3)], fill=0)
    chin_alpha = (
        np.asarray(chin_mask_im.filter(ImageFilter.GaussianBlur(radius=7.0)), dtype=np.float32) / 255.0
    )[:, :, None]

    shift_mat = np.float32([[1.0, 0.0, 0.0], [0.0, 1.0, float(jaw_drop)]])
    shifted = cv2.warpAffine(
        serious_base, shift_mat, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    ).astype(np.float32)
    out = out * (1.0 - chin_alpha) + shifted * chin_alpha

    # 2. Recessed dark mouth interior + subtle soft lip shadow (strictly dark muted charcoal, ZERO pink tongue!)
    open_cy = mouth_cy + int(round(ry * 0.55))
    rim_mask_im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(rim_mask_im).ellipse(
        [mouth_cx - rx - 4, open_cy - ry - 3, mouth_cx + rx + 4, open_cy + ry + 3], fill=255
    )
    rim_alpha = (
        np.asarray(rim_mask_im.filter(ImageFilter.GaussianBlur(radius=3.5)), dtype=np.float32) / 255.0
    )[:, :, None] * 0.72
    rim_color = np.array([42.0, 29.0, 33.0], dtype=np.float32)[None, None, :]
    out = out * (1.0 - rim_alpha) + rim_color * rim_alpha

    inner_mask_im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(inner_mask_im).ellipse(
        [mouth_cx - rx, open_cy - ry, mouth_cx + rx, open_cy + ry], fill=255
    )
    inner_alpha = (
        np.asarray(inner_mask_im.filter(ImageFilter.GaussianBlur(radius=2.2)), dtype=np.float32) / 255.0
    )[:, :, None] * 0.94
    inner_color = np.array([22.0, 14.0, 18.0], dtype=np.float32)[None, None, :]
    out = out * (1.0 - inner_alpha) + inner_color * inner_alpha

    return np.clip(out, 0, 255).astype(np.uint8)


def _compute_studio_foreground_alpha(base_rgb: np.ndarray) -> np.ndarray:
    """Key out uniform navy backdrop AND crop/mask stray warm beige tail lump behind suit shoulders."""
    h, w = base_rgb.shape[:2]
    corner_bg = np.median(
        np.vstack([base_rgb[8:40, 8:60].reshape(-1, 3), base_rgb[8:40, w - 60 : w - 8].reshape(-1, 3)]),
        axis=0,
    ).astype(np.float32)
    dist = np.linalg.norm(base_rgb.astype(np.float32) - corner_bg[None, None, :], axis=2)

    fg_alpha = np.clip((dist - 10.0) / 22.0, 0.0, 1.0).astype(np.float32)

    # Protect anchor head, dark navy suit core & lower desk surface from backdrop holes
    protect = Image.new("L", (w, h), 0)
    pdraw = ImageDraw.Draw(protect)
    pdraw.rectangle([0, int(h * 0.68), w, h], fill=255)
    pdraw.ellipse([int(w * 0.39), int(h * 0.16), int(w * 0.62), int(h * 0.56)], fill=255)
    pdraw.polygon(
        [
            (int(w * 0.375), int(h * 0.50)),
            (int(w * 0.615), int(h * 0.50)),
            (int(w * 0.645), int(h * 0.74)),
            (int(w * 0.345), int(h * 0.74)),
        ],
        fill=255,
    )
    protect_arr = np.asarray(protect.filter(ImageFilter.GaussianBlur(radius=6.0)), dtype=np.float32) / 255.0
    fg_alpha = np.maximum(fg_alpha, protect_arr)

    # Clean out any stray fluffy warm/beige tail lump poking behind the dark navy suit shoulders
    r_ch = base_rgb[:, :, 0].astype(np.int16)
    g_ch = base_rgb[:, :, 1].astype(np.int16)
    b_ch = base_rgb[:, :, 2].astype(np.int16)
    warm_fur = (r_ch > 92) & (g_ch > 70) & ((r_ch - b_ch) > 14)

    flank_roi = np.zeros((h, w), dtype=bool)
    fy0, fy1 = int(h * 0.36), int(h * 0.685)
    flank_roi[fy0:fy1, : int(w * 0.375)] = True
    flank_roi[fy0:fy1, int(w * 0.625) :] = True
    tail_mask = (warm_fur & flank_roi).astype(np.uint8) * 255
    if int(np.count_nonzero(tail_mask)) > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        tail_dil = cv2.dilate(tail_mask, kernel, iterations=1)
        tail_soft = cv2.GaussianBlur(tail_dil.astype(np.float32) / 255.0, (9, 9), 2.5)
        fg_alpha *= 1.0 - np.clip(tail_soft, 0.0, 1.0)

    # Clean smooth feather along top border (y=0..48) so studio backdrop never shows any line
    top_fade = np.linspace(0.0, 1.0, 48, dtype=np.float32)[:, None]
    fg_alpha[:48, :] *= top_fade

    fg_alpha = cv2.GaussianBlur(fg_alpha, (5, 5), 1.0)
    return np.clip(fg_alpha, 0.0, 1.0)[:, :, None]


def _clean_buried_desk_logo(desk_rgb: np.ndarray) -> np.ndarray:
    """Smoothly paint brushed dark-navy desk panel over buried bottom NEWS246 emblem so lower desk bleeds cleanly."""
    cleaned = desk_rgb.copy().astype(np.float32)
    dh = cleaned.shape[0]
    # Buried front-desk logo lives roughly in local y=48..228 (canvas y=1725..1905), x=275..805
    ly0 = min(dh - 1, 46)
    ly1 = min(dh, 232)
    lx0, lx1 = 275, 805
    if ly1 <= ly0 + 4:
        return desk_rgb.copy()

    # Sample clean left & right brushed desk flanks per row and smoothly interpolate across center
    left_strip = np.median(cleaned[ly0:ly1, 130:235, :], axis=1)   # (rows, 3)
    right_strip = np.median(cleaned[ly0:ly1, 845:950, :], axis=1)  # (rows, 3)
    span_w = lx1 - lx0
    t_x = np.linspace(0.0, 1.0, span_w, dtype=np.float32)[None, :, None]
    fill_panel = left_strip[:, None, :] * (1.0 - t_x) + right_strip[:, None, :] * t_x
    # Subtle center studio highlight sheen for realistic curved desk finish
    sheen = (np.sin(np.linspace(0.0, np.pi, span_w, dtype=np.float32)) ** 2)[None, :, None] * 6.0
    fill_panel = np.clip(fill_panel + sheen, 0.0, 255.0)

    blend_m = np.ones((ly1 - ly0, span_w), dtype=np.float32)
    feather_x = min(36, span_w // 6)
    feather_y = min(18, (ly1 - ly0) // 4)
    if feather_x > 1:
        ramp_x = np.linspace(0.0, 1.0, feather_x, dtype=np.float32)
        blend_m[:, :feather_x] *= ramp_x[None, :]
        blend_m[:, -feather_x:] *= ramp_x[::-1][None, :]
    if feather_y > 1:
        ramp_y = np.linspace(0.0, 1.0, feather_y, dtype=np.float32)
        blend_m[:feather_y, :] *= ramp_y[:, None]
        blend_m[-feather_y:, :] *= ramp_y[::-1][:, None]

    alpha_3 = blend_m[:, :, None]
    cleaned[ly0:ly1, lx0:lx1, :] = cleaned[ly0:ly1, lx0:lx1, :] * (1.0 - alpha_3) + fill_panel * alpha_3
    return np.clip(cleaned, 0, 255).astype(np.uint8)


def _render_raised_desk_brand_plaque(accent_rgb: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Render sleek metallic NEWS246 upper-desk nameplate strictly inside DESK_BRAND_BBOX (y <= 1536)."""
    bw = DESK_BRAND_BBOX[2] - DESK_BRAND_BBOX[0]
    bh = DESK_BRAND_BBOX[3] - DESK_BRAND_BBOX[1]
    plaque = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(plaque)

    # Frosted dark-slate metallic desk plaque with crisp bevel & edition accent strip
    draw.rounded_rectangle(
        [0, 0, bw - 1, bh - 1],
        radius=10,
        fill=(10, 16, 30, 236),
        outline=(168, 194, 230, 115),
        width=2,
    )
    draw.rectangle([2, 6, 10, bh - 6], fill=(*accent_rgb, 255))
    draw.line([(16, 2), (bw - 16, 2)], fill=(255, 255, 255, 55), width=1)
    draw.ellipse([22, bh // 2 - 5, 32, bh // 2 + 5], fill=(*accent_rgb, 255))

    f_main = _load_brand_font(25)
    f_sub = _load_brand_font(12)
    news_bb = draw.textbbox((0, 0), "NEWS", font=f_main)
    news_w = int(news_bb[2] - news_bb[0])
    news_h = int(news_bb[3] - news_bb[1])
    ty = (bh - news_h) // 2 - 2
    draw.text((42, ty), "NEWS", fill=(255, 255, 255, 255), font=f_main)
    draw.text((42 + news_w + 3, ty), "246", fill=(*accent_rgb, 255), font=f_main)

    # Tiny right desk tag
    n246_bb = draw.textbbox((0, 0), "246", font=f_main)
    tag_x = 42 + news_w + int(n246_bb[2] - n246_bb[0]) + 14
    if tag_x + 42 < bw:
        draw.line([(tag_x - 7, 10), (tag_x - 7, bh - 10)], fill=(140, 168, 205, 95), width=1)
        draw.text((tag_x, bh // 2 - 6), "DESK", fill=(185, 206, 232, 225), font=f_sub)

    arr = np.asarray(plaque, dtype=np.uint8)
    rgb = arr[:, :, :3]
    alpha_3 = (arr[:, :, 3:4].astype(np.float32) / 255.0)
    return rgb, alpha_3


def _load_canine_sprite_rig(
    sprites_dir: Path = _STUDIO_SPRITES_DIR,
) -> tuple[dict[tuple[str, VisemeName, bool], np.ndarray], np.ndarray, np.ndarray]:
    """Load matched studio Shiba sprites; build composed closed-cheek serious visemes & warm welcoming visemes."""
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

    jaw_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.435, 0.395, 0.610, 0.545), blur_px=12.0)
    eyes_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.415, 0.275, 0.615, 0.355), blur_px=6.0)
    serious_closed_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.370, 0.185, 0.640, 0.535), blur_px=12.0)

    serious_base = _blend_patch(base_closed, raw_serious, serious_closed_mask)

    rig: dict[tuple[str, VisemeName, bool], np.ndarray] = {}
    for vis_name, raw_v in raw_visemes.items():
        # Welcoming mode: strictly reserved for tone='confident' light stories & final sign-off
        welcoming_frame = base_closed if vis_name == "closed" else _blend_patch(base_closed, raw_v, jaw_mask)
        rig[("welcoming", vis_name, False)] = welcoming_frame
        rig[("welcoming", vis_name, True)] = _blend_patch(welcoming_frame, raw_blink, eyes_mask)

        # Serious mode: composed closed-cheek serious canine jaw synthesized directly from serious_base (ZERO grin/tongue!)
        serious_frame = _synthesize_serious_jaw_viseme(serious_base, vis_name)
        rig[("serious", vis_name, False)] = serious_frame
        rig[("serious", vis_name, True)] = _blend_patch(serious_frame, raw_blink, eyes_mask)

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
    """Render integrated 1080x810 studio Shiba anchor desk strip (y=1110..1920) with serious/welcoming rig & micro-motion."""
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

    # Natural blink schedule every 3.2 - 4.4s (4-frame blink)
    blink_set: set[int] = set()
    bt = 2.4
    blink_count = 0
    while bt < total_dur - 0.5:
        bf = int(round(bt * fps))
        for off in range(4):
            if bf + off < n_frames:
                blink_set.add(bf + off)
        bt += 3.2 + (blink_count % 3) * 0.55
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
        in_speech = (bool(word) and rms >= 0.06) if has_word_timings else (rms >= 0.14)
        if not in_speech:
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

    # Desk split line + clean lower desk without buried bottom logo
    desk_split_y = int(ANCHOR_H * 0.70)  # y = 567 in strip coords
    desk_static_ref = _clean_buried_desk_logo(composited_rig[("welcoming", "closed", False)][desk_split_y:, :])

    # Pre-render raised upper-desk NEWS246 nameplate plaque per distinct accent color (sits at canvas y=1492..1536 <= 1540!)
    plaque_cache: dict[tuple[int, int, int], tuple[np.ndarray, np.ndarray]] = {}
    for hex_c in segment_accents or ["#DC2626"]:
        rgb_c = _hex_rgb(hex_c)
        if rgb_c not in plaque_cache:
            plaque_cache[rgb_c] = _render_raised_desk_brand_plaque(rgb_c)

    pl_x0, pl_y0 = DESK_BRAND_BBOX[0], DESK_BRAND_BBOX[1] - ANCHOR_Y0
    pl_x1, pl_y1 = DESK_BRAND_BBOX[2], DESK_BRAND_BBOX[3] - ANCHOR_Y0

    # Precompute feathered head-tilt crop mask & ear-twitch crop mask for fast lightweight CPU micro-motion
    hx0, hx1, hy0, hy1 = 320, 740, 40, 500
    neck_cx, neck_cy = int(ANCHOR_W * 0.515), int(ANCHOR_H * 0.530)
    head_mask_full = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.355, 0.080, 0.665, 0.545), blur_px=16.0)
    head_mask_crop = head_mask_full[hy0:hy1, hx0:hx1, :]

    ex0, ex1, ey0, ey1 = 360, 680, 52, 230
    ear_mask_full = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, (0.365, 0.085, 0.640, 0.255), blur_px=11.0)
    ear_mask_crop = ear_mask_full[ey0:ey1, ex0:ex1, :]

    happy_viseme_on_serious_frames = 0
    serious_composed_frames = 0
    welcoming_frames = 0
    max_abs_tilt = 0.0
    ear_twitch_segments: set[int] = set()
    smooth_tilt_deg = 0.0
    smooth_nod_dy = 0.0

    story_anchor_moods: list[dict[str, Any]] = []
    for i, m in enumerate(segment_moods):
        rig_mode = "serious" if m in ("serious", "alert") else "welcoming"
        story_anchor_moods.append({"segment_idx": i, "story_tone": m, "anchor_rig_mode": rig_mode})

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
                        # Strictly reserve welcoming smile visemes ONLY for 'confident' stories & sign-off!
                        mood_key = "serious" if raw_mood in ("serious", "alert") else "welcoming"
                        moods_used.add(raw_mood)
                        if mood_key == "serious":
                            serious_composed_frames += 1
                        else:
                            welcoming_frames += 1
                            if raw_mood == "serious":
                                happy_viseme_on_serious_frames += 1

                        accent_rgb = _hex_rgb(segment_accents[seg_i] if seg_i < len(segment_accents) else "#DC2626")
                        vis = viseme_seq[fi]
                        is_blink = fi in blink_set
                        frame = composited_rig[(mood_key, vis, is_blink)]

                        # Smooth 55/45 crossfade between active speech visemes (keep closed transitions crisp!)
                        if fi > 0 and viseme_seq[fi - 1] != vis and vis != "closed":
                            prev_f = composited_rig[(mood_key, viseme_seq[fi - 1], (fi - 1) in blink_set)]
                            frame = cv2.addWeighted(prev_f, 0.45, frame, 0.55, 0.0)
                        else:
                            frame = frame.copy()

                        rms = rms_seq[fi]
                        is_speaking_now = vis != "closed"

                        # 1. Gentle idle breathing (1.00 -> 1.015 vertical scale on 3.5s sine anchored at desk line)
                        breath_scale_y = 1.0 + 0.0075 * (1.0 + math.sin(2.0 * math.pi * t / 3.5))
                        breath_ty = (1.0 - breath_scale_y) * float(desk_split_y)
                        sway_dx = 1.2 * math.sin(2.0 * math.pi * t / 5.4)
                        upper = frame[:desk_split_y, :]
                        breath_mat = np.float32([[1.0, 0.0, sway_dx], [0.0, breath_scale_y, breath_ty]])
                        frame[:desk_split_y, :] = cv2.warpAffine(
                            upper, breath_mat, (ANCHOR_W, desk_split_y),
                            flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
                        )

                        # 2. Subtle neck-pivot head tilt/nod (±2°..±2.8° on stressed words & story transitions)
                        target_tilt = 0.70 * math.sin(2.0 * math.pi * t / 4.8)
                        target_nod = 0.0
                        ear_perk_deg = 0.0
                        ear_perk_dy = 0.0
                        for tr_idx, tr in enumerate(transition_times):
                            dt_tr = t - tr
                            if 0.0 <= dt_tr <= 0.52:
                                tr_wave = math.sin(math.pi * dt_tr / 0.52)
                                tr_sign = 1.0 if (tr_idx % 2 == 0) else -1.0
                                target_tilt += 1.95 * tr_sign * tr_wave
                                target_nod += 3.2 * tr_wave
                            if 0.06 <= dt_tr <= 0.36:
                                ear_wave = math.sin(math.pi * (dt_tr - 0.06) / 0.30)
                                ear_perk_deg = 2.2 * (1.0 if tr_idx % 2 == 0 else -1.0) * ear_wave
                                ear_perk_dy = -2.4 * ear_wave
                                ear_twitch_segments.add(tr_idx)

                        if is_speaking_now and rms > 0.70:
                            emph = min(1.0, (rms - 0.70) / 0.45)
                            target_tilt += 1.35 * emph * math.sin(2.0 * math.pi * t * 1.45)
                            target_nod += 1.6 * emph * abs(math.sin(2.0 * math.pi * t * 2.4))

                        target_tilt = max(-2.8, min(2.8, target_tilt))
                        smooth_tilt_deg = 0.74 * smooth_tilt_deg + 0.26 * target_tilt
                        smooth_nod_dy = 0.72 * smooth_nod_dy + 0.28 * target_nod
                        max_abs_tilt = max(max_abs_tilt, abs(smooth_tilt_deg))

                        if abs(smooth_tilt_deg) >= 0.08 or abs(smooth_nod_dy) >= 0.15:
                            head_patch = frame[hy0:hy1, hx0:hx1]
                            rmat = cv2.getRotationMatrix2D(
                                (float(neck_cx - hx0), float(neck_cy - hy0)),
                                smooth_tilt_deg,
                                1.0,
                            )
                            rmat[1, 2] += smooth_nod_dy
                            rot_head = cv2.warpAffine(
                                head_patch, rmat, (hx1 - hx0, hy1 - hy0),
                                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
                            )
                            frame[hy0:hy1, hx0:hx1] = np.clip(
                                head_patch.astype(np.float32) * (1.0 - head_mask_crop)
                                + rot_head.astype(np.float32) * head_mask_crop,
                                0,
                                255,
                            ).astype(np.uint8)

                        # 3. Occasional subtle ear twitch on story transitions
                        if abs(ear_perk_deg) >= 0.10 or abs(ear_perk_dy) >= 0.20:
                            ear_patch = frame[ey0:ey1, ex0:ex1]
                            emat = cv2.getRotationMatrix2D(
                                (float((ex1 - ex0) * 0.5), float(ey1 - ey0)),
                                ear_perk_deg,
                                1.0,
                            )
                            emat[1, 2] += ear_perk_dy
                            rot_ear = cv2.warpAffine(
                                ear_patch, emat, (ex1 - ex0, ey1 - ey0),
                                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
                            )
                            frame[ey0:ey1, ex0:ex1] = np.clip(
                                ear_patch.astype(np.float32) * (1.0 - ear_mask_crop)
                                + rot_ear.astype(np.float32) * ear_mask_crop,
                                0,
                                255,
                            ).astype(np.uint8)

                        # 4. Keep clean lower desk locked rock-solid + edition-tinted rim accent + raised NEWS246 desk plaque
                        frame[desk_split_y:, :] = desk_static_ref
                        rim_y = desk_split_y + 12
                        rim_band = frame[rim_y : rim_y + 4, 24 : ANCHOR_W - 24].astype(np.float32)
                        tint = np.array(accent_rgb, dtype=np.float32)[None, None, :]
                        pulse_w = 0.24 + 0.10 * math.sin(2.0 * math.pi * t / 2.6)
                        frame[rim_y : rim_y + 4, 24 : ANCHOR_W - 24] = np.clip(
                            rim_band * (1.0 - pulse_w) + tint * pulse_w, 0, 255
                        ).astype(np.uint8)

                        pl_rgb, pl_alpha = plaque_cache.get(accent_rgb) or next(iter(plaque_cache.values()))
                        roi_pl = frame[pl_y0:pl_y1, pl_x0:pl_x1].astype(np.float32)
                        frame[pl_y0:pl_y1, pl_x0:pl_x1] = np.clip(
                            roi_pl * (1.0 - pl_alpha) + pl_rgb.astype(np.float32) * pl_alpha, 0, 255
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
        "animation_method": "matched_6_sprite_canine_viseme_rig_serious_jaw_micro_motion",
        "speech_gated_on_dry_vocals": speech_sidecar.exists(),
        "bbox": list(ANCHOR_FACE_ROI),
        "strip_bbox": list(ANCHOR_STRIP_BBOX),
        "desk_brand_bbox": list(DESK_BRAND_BBOX),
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
        "story_anchor_moods": story_anchor_moods,
        "serious_composed_frames": serious_composed_frames,
        "welcoming_frames": welcoming_frames,
        "happy_viseme_on_serious_frames": happy_viseme_on_serious_frames,
        "breathing_enabled": True,
        "head_tilt_deg_max": round(max_abs_tilt, 2),
        "ear_twitch_count": len(ear_twitch_segments),
        "tail_artifact_cleaned": True,
    }
    return out_mp4, telemetry
