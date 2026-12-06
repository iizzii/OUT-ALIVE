"""Broadcast Studio Anchor Desk: Photorealistic Unified 6-Sprite Canine Viseme Rig & Authentic NEWS246 News Desk."""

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
# Compatibility aliases
MASCOT_BBOX = list(ANCHOR_FACE_ROI)
MASCOT_X0 = 0
MASCOT_Y0 = ANCHOR_Y0

_ANCHORS_ROOT = Path(__file__).resolve().parents[2] / "assets" / "news_anchor"
_STUDIO_SPRITES_DIR = _ANCHORS_ROOT / "studio"


def resolve_mascot_sprites_dir(mascot_dir: str | None = None) -> Path:
    """Resolve an edition's mascot sprite directory under ``assets/news_anchor/`` with fallback to ``studio``."""
    raw = str(mascot_dir or "").strip()
    if raw:
        cand = _ANCHORS_ROOT / raw
        if (cand / "closed.jpg").exists():
            return cand
    return _STUDIO_SPRITES_DIR


def _load_desk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ):
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _apply_desk_nameplate(desk_rgb: np.ndarray, desk_label: str, accent_hex: str) -> np.ndarray:
    """Paint a crisp broadcast desk nameplate over the center desk front panel (replaces baked-in NEWS246)."""
    label = str(desk_label or "").strip().upper()
    if not label:
        return desk_rgb

    h, w = desk_rgb.shape[:2]
    accent = _hex_rgb(accent_hex)
    base = Image.fromarray(desk_rgb, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Wide broadcast nameplate centered across the desk front panel (cleanly covers NEWS246 lettering)
    px0, px1 = int(w * 0.145), int(w * 0.855)
    py0, py1 = max(14, int(h * 0.14)), min(h - 16, int(h * 0.58))
    pw, ph = px1 - px0, py1 - py0

    # Subtle outer drop shadow + accent glow
    draw.rounded_rectangle([px0 - 4, py0 - 3, px1 + 4, py1 + 5], radius=18, fill=(2, 6, 16, 210))
    draw.rounded_rectangle([px0, py0, px1, py1], radius=14, fill=(8, 15, 30, 248), outline=(*accent, 235), width=3)

    # Top glowing broadcast trim bar + subtle inner bevel highlight
    draw.rounded_rectangle([px0 + 18, py0 + 6, px1 - 18, py0 + 11], radius=3, fill=(*accent, 255))
    draw.line([(px0 + 18, py1 - 6), (px1 - 18, py1 - 6)], fill=(*accent, 115), width=2)

    # Auto-fit bold white uppercase label cleanly inside plaque
    max_text_w = pw - 56
    font_size = 44
    font = _load_desk_font(font_size)
    while font_size > 22:
        font = _load_desk_font(font_size)
        bb = draw.textbbox((0, 0), label, font=font)
        if (bb[2] - bb[0]) <= max_text_w:
            break
        font_size -= 2

    bb = draw.textbbox((0, 0), label, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = px0 + (pw - tw) // 2 - bb[0]
    ty = py0 + (ph - th) // 2 - bb[1] + 2

    draw.text((tx + 2, ty + 3), label, fill=(0, 0, 0, 210), font=font)
    draw.text((tx, ty), label, fill=(248, 250, 252, 255), font=font)

    comp = Image.alpha_composite(base, overlay).convert("RGB")
    return np.asarray(comp, dtype=np.uint8)
_O_VOWEL_RE = re.compile(r"(?:oo|ou|ow|au|o|u|w)", flags=re.IGNORECASE)
_VISEME_OPEN_LEVEL: dict[VisemeName, int] = {
    "closed": 0,
    "slight_open": 1,
    "narrow_o": 2,
    "open_mid": 2,
    "open_wide": 3,
}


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
    """Subpixel-register *cand_rgb* to *base_rgb* on glasses & nose bridge so face/muzzle never drift or ghost."""
    h, w = base_rgb.shape[:2]
    ty0, ty1 = int(h * 0.24), int(h * 0.42)
    tx0, tx1 = int(w * 0.39), int(w * 0.62)
    tmpl = cv2.cvtColor(base_rgb[ty0:ty1, tx0:tx1], cv2.COLOR_RGB2GRAY)

    pad = 14
    sy0, sy1 = max(0, ty0 - pad), min(h, ty1 + pad)
    sx0, sx1 = max(0, tx0 - pad), min(w, tx1 + pad)
    search = cv2.cvtColor(cand_rgb[sy0:sy1, sx0:sx1], cv2.COLOR_RGB2GRAY)

    res = cv2.matchTemplate(search, tmpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    # Offset in cand coordinates relative to base coordinates (matches OpenCV WARP_INVERSE_MAP / findTransformECC)
    ecc_tx = float((sx0 + max_loc[0]) - tx0)
    ecc_ty = float((sy0 + max_loc[1]) - ty0)
    if max_val < 0.50 or abs(ecc_tx) > 14.0 or abs(ecc_ty) > 14.0:
        ecc_tx, ecc_ty = 0.0, 0.0

    # Refine to subpixel precision with ECC translation (base -> cand inverse map!)
    ecc_mat = np.array([[1.0, 0.0, ecc_tx], [0.0, 1.0, ecc_ty]], dtype=np.float32)
    with contextlib.suppress(cv2.error):
        cand_g = cv2.cvtColor(cand_rgb[ty0:ty1, tx0:tx1], cv2.COLOR_RGB2GRAY)
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 35, 1e-4)
        cc, refined = cv2.findTransformECC(tmpl, cand_g, ecc_mat.copy(), cv2.MOTION_TRANSLATION, criteria)
        if cc >= 0.72 and abs(float(refined[0, 2])) <= 14.0 and abs(float(refined[1, 2])) <= 14.0:
            ecc_mat = refined

    if abs(float(ecc_mat[0, 2])) < 0.05 and abs(float(ecc_mat[1, 2])) < 0.05:
        return cand_rgb
    return cv2.warpAffine(
        cand_rgb,
        ecc_mat,
        (w, h),
        flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _match_muzzle_tone(base_rgb: np.ndarray, cand_rgb: np.ndarray) -> np.ndarray:
    """Match RGB exposure/tone of *cand_rgb* to *base_rgb* on the cheek/glasses zone to eliminate flicker seams."""
    h, w = base_rgb.shape[:2]
    ry0, ry1 = int(h * 0.24), int(h * 0.40)
    rx0, rx1 = int(w * 0.40), int(w * 0.61)
    ref_patch = base_rgb[ry0:ry1, rx0:rx1].astype(np.float32)
    src_patch = cand_rgb[ry0:ry1, rx0:rx1].astype(np.float32)

    out = cand_rgb.astype(np.float32)
    for c in range(3):
        r_mean, r_std = float(np.mean(ref_patch[:, :, c])), max(6.0, float(np.std(ref_patch[:, :, c])))
        s_mean, s_std = float(np.mean(src_patch[:, :, c])), max(6.0, float(np.std(src_patch[:, :, c])))
        gain = max(0.92, min(1.08, r_std / s_std))
        shift = max(-12.0, min(12.0, r_mean - s_mean * gain))
        out[:, :, c] = out[:, :, c] * gain + shift
    return np.clip(out, 0, 255).astype(np.uint8)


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


def _suppress_pink_tongue_photoreal(vis_rgb: np.ndarray) -> np.ndarray:
    """Keep 100% real 3D canine jaw/lips/fur; tone down ONLY true pink/rose tongue pixels (never golden/tan Shiba fur!)."""
    h, w = vis_rgb.shape[:2]
    y0, y1 = int(h * 0.435), int(h * 0.528)
    x0, x1 = int(w * 0.462), int(w * 0.568)
    roi_u8 = vis_rgb[y0:y1, x0:x1]
    roi_hsv = cv2.cvtColor(roi_u8, cv2.COLOR_RGB2HSV)
    roi_f = roi_u8.astype(np.float32)

    r = roi_f[:, :, 0]
    g = roi_f[:, :, 1]
    b = roi_f[:, :, 2]
    hue = roi_hsv[:, :, 0]
    sat = roi_hsv[:, :, 1]

    # True pink/rose/magenta tongue has Hue >= 152 or <= 5 AND B near/above G (warm tan Shiba fur has H=10..35 & G >> B!)
    is_pink_hue = (hue >= 152) | (hue <= 5)
    is_pink = is_pink_hue & (sat >= 52) & (r > 120.0) & ((r - g) > 28.0) & (b >= g - 18.0)

    if int(np.count_nonzero(is_pink)) == 0:
        return vis_rgb

    soft_mask = cv2.GaussianBlur(is_pink.astype(np.float32), (7, 7), 1.8)
    soft_mask = np.clip(soft_mask * 0.82, 0.0, 0.78)[:, :, None]

    lum = (0.299 * r + 0.587 * g + 0.114 * b)[:, :, None]
    recessed = np.concatenate(
        [
            np.clip(lum * 0.28 + 14.0, 16.0, 64.0),
            np.clip(lum * 0.20 + 10.0, 12.0, 48.0),
            np.clip(lum * 0.22 + 12.0, 14.0, 52.0),
        ],
        axis=2,
    )
    blended_roi = np.clip(roi_f * (1.0 - soft_mask) + recessed * soft_mask, 0, 255).astype(np.uint8)
    out = vis_rgb.copy()
    out[y0:y1, x0:x1] = blended_roi
    return out


def _compute_studio_foreground_alpha(base_rgb: np.ndarray) -> np.ndarray:
    """Key out uniform navy backdrop AND clean stray warm beige tail lump behind suit shoulders while keeping full NEWS246 desk solid."""
    h, w = base_rgb.shape[:2]
    corner_bg = np.median(
        np.vstack([base_rgb[8:40, 8:60].reshape(-1, 3), base_rgb[8:40, w - 60 : w - 8].reshape(-1, 3)]),
        axis=0,
    ).astype(np.float32)
    dist = np.linalg.norm(base_rgb.astype(np.float32) - corner_bg[None, None, :], axis=2)

    fg_alpha = np.clip((dist - 10.0) / 22.0, 0.0, 1.0).astype(np.float32)

    # Protect anchor head, dark navy suit core & full curved NEWS246 studio desk
    protect = Image.new("L", (w, h), 0)
    pdraw = ImageDraw.Draw(protect)
    pdraw.rectangle([0, int(h * 0.68), w, h], fill=255)
    pdraw.ellipse([int(w * 0.365), int(h * 0.14), int(w * 0.640), int(h * 0.56)], fill=255)
    pdraw.polygon(
        [
            (int(w * 0.365), int(h * 0.50)),
            (int(w * 0.625), int(h * 0.50)),
            (int(w * 0.645), int(h * 0.74)),
            (int(w * 0.345), int(h * 0.74)),
        ],
        fill=255,
    )
    protect_arr = np.asarray(protect.filter(ImageFilter.GaussianBlur(radius=8.0)), dtype=np.float32) / 255.0
    fg_alpha = np.maximum(fg_alpha, protect_arr)

    # Mask stray warm beige tail lump strictly below face/chin level (shoulder flanks only!)
    r_ch = base_rgb[:, :, 0].astype(np.int16)
    g_ch = base_rgb[:, :, 1].astype(np.int16)
    b_ch = base_rgb[:, :, 2].astype(np.int16)
    warm_fur = (r_ch > 92) & (g_ch > 70) & ((r_ch - b_ch) > 14)

    flank_roi = np.zeros((h, w), dtype=bool)
    fy0, fy1 = int(h * 0.54), int(h * 0.675)
    flank_roi[fy0:fy1, int(w * 0.28) : int(w * 0.365)] = True
    flank_roi[fy0:fy1, int(w * 0.635) : int(w * 0.71)] = True
    tail_mask = (warm_fur & flank_roi).astype(np.uint8) * 255
    if int(np.count_nonzero(tail_mask)) > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        tail_dil = cv2.dilate(tail_mask, kernel, iterations=1)
        tail_soft = cv2.GaussianBlur(tail_dil.astype(np.float32) / 255.0, (9, 9), 2.5)
        fg_alpha *= 1.0 - np.clip(tail_soft, 0.0, 1.0)

    fg_alpha[:44, :] = 0.0
    top_fade = np.linspace(0.0, 1.0, 20, dtype=np.float32)[:, None]
    fg_alpha[44:64, :] *= top_fade

    fg_alpha = cv2.GaussianBlur(fg_alpha, (5, 5), 1.0)
    return np.clip(fg_alpha, 0.0, 1.0)[:, :, None]


def _build_shiba_body_motion_mask(w: int, h_full: int, h_warp: int) -> np.ndarray:
    """Wide rounded silhouette enclosing 100% of Shiba head, both ears, both cheeks & suit so zero face edge stays frozen."""
    mask = Image.new("L", (w, h_warp), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        [int(w * 0.305), int(h_full * 0.060), int(w * 0.675), h_warp + 24],
        radius=64,
        fill=255,
    )
    mask = mask.filter(ImageFilter.GaussianBlur(radius=16.0))
    arr = np.asarray(mask, dtype=np.float32) / 255.0
    arr[:44, :] = 0.0
    return arr


def _load_canine_sprite_rig(
    sprites_dir: Path = _STUDIO_SPRITES_DIR,
) -> tuple[dict[tuple[str, VisemeName, bool], np.ndarray], np.ndarray, np.ndarray]:
    """Load subpixel-locked, tone-matched real 3D Shiba sprites for consistent, artifact-free canine speech."""
    closed_p = sprites_dir / "closed.jpg"
    if not closed_p.exists():
        raise FileNotFoundError(f"Matched canine studio anchor sprite missing: {closed_p}")

    def _load_rgb(name: str) -> np.ndarray:
        p = sprites_dir / f"{name}.jpg"
        src = p if p.exists() else closed_p
        with Image.open(src) as im:
            return np.asarray(im.convert("RGB").resize((ANCHOR_W, ANCHOR_H), Image.Resampling.LANCZOS), dtype=np.uint8)

    base_closed = _load_rgb("closed")
    has_multi_visemes = any(
        (sprites_dir / f"{name}.jpg").exists()
        for name in ("slight_open", "open_mid", "open_wide", "narrow_o", "blink", "serious")
    )

    if not has_multi_visemes:
        # Single-sprite mascot rig (Cyber Owl, Underwater, Chimp, Axolotl, Elephant): zero alignment/tongue artifacts
        rig: dict[tuple[str, VisemeName, bool], np.ndarray] = {}
        for vis_name in ("closed", "slight_open", "open_mid", "open_wide", "narrow_o"):
            for mood_key in ("welcoming", "serious"):
                rig[(mood_key, vis_name, False)] = base_closed
                rig[(mood_key, vis_name, True)] = base_closed
        fg_alpha = _compute_studio_foreground_alpha(base_closed)
        return rig, base_closed, fg_alpha

    def _prep_sprite(name: str) -> np.ndarray:
        aligned = _align_sprite_to_base(base_closed, _load_rgb(name))
        return _match_muzzle_tone(base_closed, aligned)

    raw_visemes: dict[VisemeName, np.ndarray] = {
        "closed": base_closed,
        "slight_open": _prep_sprite("slight_open"),
        "open_mid": _prep_sprite("open_mid"),
        "open_wide": _prep_sprite("open_wide"),
        "narrow_o": _prep_sprite("narrow_o"),
    }
    raw_blink = _prep_sprite("blink")
    raw_serious = _prep_sprite("serious")

    is_canine = sprites_dir.name == "studio"
    # Silky-smooth anatomical masks: wide feathered transitions across left & right cheeks with zero visible seam!
    jaw_box = (0.405, 0.385, 0.625, 0.560) if is_canine else (0.375, 0.350, 0.640, 0.595)
    eyes_box = (0.412, 0.272, 0.618, 0.358) if is_canine else (0.375, 0.235, 0.640, 0.385)
    brows_box = (0.370, 0.188, 0.638, 0.370) if is_canine else (0.345, 0.165, 0.665, 0.395)
    jaw_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, jaw_box, blur_px=20.0)
    eyes_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, eyes_box, blur_px=8.0)
    brows_mask = _feathered_ellipse_mask(ANCHOR_W, ANCHOR_H, brows_box, blur_px=14.0)

    # Verify serious sprite eye/glasses alignment NCC before blending; if clean, build ONE unified serious base face!
    g_y0, g_y1 = int(ANCHOR_H * 0.25), int(ANCHOR_H * 0.37)
    g_x0, g_x1 = int(ANCHOR_W * 0.40), int(ANCHOR_W * 0.61)
    base_eye_g = cv2.cvtColor(base_closed[g_y0:g_y1, g_x0:g_x1], cv2.COLOR_RGB2GRAY)
    ser_eye_g = cv2.cvtColor(raw_serious[g_y0:g_y1, g_x0:g_x1], cv2.COLOR_RGB2GRAY)
    ncc_val = float(cv2.matchTemplate(ser_eye_g, base_eye_g, cv2.TM_CCOEFF_NORMED)[0, 0])
    serious_face_base = _blend_patch(base_closed, raw_serious, brows_mask) if ncc_val >= 0.45 else base_closed

    def _clean_serious_vis(img: np.ndarray) -> np.ndarray:
        return _suppress_pink_tongue_photoreal(img) if is_canine else img

    # ONE consistent serious base face across closed AND talking visemes -> ZERO eye/glasses/nose jumps on pauses!
    mid_serious_src = _clean_serious_vis(raw_visemes["open_mid"])
    wide_serious_raw = _clean_serious_vis(raw_visemes["open_wide"])
    wide_serious_composed = cv2.addWeighted(mid_serious_src, 0.62, wide_serious_raw, 0.38, 0.0)
    serious_viseme_sources: dict[VisemeName, np.ndarray] = {
        "closed": raw_serious if ncc_val >= 0.45 else base_closed,
        "slight_open": _clean_serious_vis(raw_visemes["slight_open"]),
        "narrow_o": _clean_serious_vis(raw_visemes["narrow_o"]),
        "open_mid": mid_serious_src,
        "open_wide": wide_serious_composed,
    }

    rig: dict[tuple[str, VisemeName, bool], np.ndarray] = {}
    for vis_name, raw_v in raw_visemes.items():
        # Welcoming mode: strictly reserved for tone='confident' stories & final sign-off
        welcoming_frame = base_closed if vis_name == "closed" else _blend_patch(base_closed, raw_v, jaw_mask)
        rig[("welcoming", vis_name, False)] = welcoming_frame
        rig[("welcoming", vis_name, True)] = _blend_patch(welcoming_frame, raw_blink, eyes_mask)

        # Serious/Alert mode: identical upper face (brows/eyes/glasses/nose) across ALL visemes; ONLY jaw moves!
        serious_frame = _blend_patch(serious_face_base, serious_viseme_sources[vis_name], jaw_mask)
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
    desk_label: str = "",
    desk_accent_hex: str = "#2563EB",
) -> tuple[Path, dict[str, Any]]:
    """Render integrated 1080x810 studio anchor desk with per-edition mascot rig and custom desk nameplate."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(15, int(round(total_dur * fps)))
    speech_sidecar = audio_wav.with_suffix(".speech.wav")
    lip_sync_wav = speech_sidecar if speech_sidecar.exists() else audio_wav
    rms_seq = _load_audio_frame_rms(lip_sync_wav, n_frames=n_frames, fps=fps)
    has_multi_visemes = any(
        (sprites_dir / f"{name}.jpg").exists()
        for name in ("slight_open", "open_mid", "open_wide", "narrow_o", "blink", "serious")
    )
    rig, _base_closed, fg_alpha = _load_canine_sprite_rig(sprites_dir)

    with Image.open(studio_backdrop_path) as b_im:
        full_bg = np.asarray(b_im.convert("RGB").resize((1080, 1920), Image.Resampling.LANCZOS), dtype=np.uint8)
    bg_slice = full_bg[ANCHOR_Y0 : ANCHOR_Y0 + ANCHOR_H, 0:ANCHOR_W].astype(np.float32)

    # Curved studio desk front panel with per-edition glowing nameplate (replaces NEWS246 cleanly)
    desk_split_y = int(ANCHOR_H * 0.70)  # y = 567 in strip coords
    h_warp = min(ANCHOR_H, desk_split_y + 18)
    bg_slice_upper = bg_slice[:desk_split_y, :].copy()
    desk_comp = (
        _base_closed[desk_split_y:, :].astype(np.float32) * fg_alpha[desk_split_y:, :]
        + bg_slice[desk_split_y:, :] * (1.0 - fg_alpha[desk_split_y:, :])
    )
    desk_static_ref = np.clip(desk_comp, 0, 255).astype(np.uint8)
    if desk_label:
        desk_static_ref = _apply_desk_nameplate(desk_static_ref, desk_label, desk_accent_hex)

    # Split foreground non-destructively into moving Shiba body + 100% intact stationary desk/mic/props over static bg!
    shiba_motion_mask = _build_shiba_body_motion_mask(ANCHOR_W, ANCHOR_H, h_warp)
    upper_shiba_alpha = np.clip(fg_alpha[:h_warp, :, 0] * shiba_motion_mask, 0.0, 1.0).astype(np.float32)
    static_props_alpha = np.clip(
        fg_alpha[:desk_split_y, :, 0] * (1.0 - shiba_motion_mask[:desk_split_y]),
        0.0,
        1.0,
    ).astype(np.float32)[:, :, None]
    static_props_premul = _base_closed[:desk_split_y, :].astype(np.float32) * static_props_alpha
    rig_upper: dict[tuple[str, VisemeName, bool], np.ndarray] = {k: rgb[:h_warp, :] for k, rgb in rig.items()}

    # Exact spoken word lookup per frame (hard speech gate so mouth NEVER opens during silence/music!)
    has_word_timings = bool(word_timings)
    active_word_at_frame: list[str] = [""] * n_frames
    for wt in word_timings:
        f0 = max(0, int(round(wt.start_sec * fps)))
        f1 = min(n_frames, int(round(wt.end_sec * fps)))
        for fi in range(f0, f1):
            active_word_at_frame[fi] = wt.text

    transition_times = [b[0] for b in segment_bounds[1:]]

    # Natural blink schedule every 3.4 - 4.5s (4-frame blink)
    blink_set: set[int] = set()
    bt = 2.5
    blink_count = 0
    while bt < total_dur - 0.5:
        bf = int(round(bt * fps))
        for off in range(4):
            if bf + off < n_frames:
                blink_set.add(bf + off)
        bt += 3.4 + (blink_count % 3) * 0.55
        blink_count += 1

    def _segment_idx_for_time(t_sec: float) -> int:
        for i, (s0, s1) in enumerate(segment_bounds):
            if s0 <= t_sec < s1:
                return i
        return max(0, len(segment_bounds) - 1)

    # Smooth fluid canine viseme timeline (gradual jaw stepping so mouth NEVER snaps abruptly!)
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
                target_vis: VisemeName = "closed"
            elif rms_pair < 0.32:
                target_vis = "slight_open"
            elif rms_pair < 0.64:
                target_vis = "narrow_o" if (word and _O_VOWEL_RE.search(word) and (fi // 4) % 2 == 0) else "open_mid"
            else:
                target_vis = "narrow_o" if (word and _O_VOWEL_RE.search(word) and (fi // 6) % 3 == 0) else "open_wide"

            # Smooth jaw inertia: step gracefully through intermediate mouth states instead of jarring closed->wide snaps
            cur_lvl = _VISEME_OPEN_LEVEL[cur_vis]
            tgt_lvl = _VISEME_OPEN_LEVEL[target_vis]
            if cur_lvl == 0 and tgt_lvl >= 3:
                cur_vis = "open_mid"
            elif cur_lvl >= 3 and tgt_lvl == 0:
                cur_vis = "slight_open"
            else:
                cur_vis = target_vis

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

    happy_viseme_on_serious_frames = 0
    serious_composed_frames = 0
    welcoming_frames = 0
    max_abs_tilt = 0.0
    smooth_tilt_deg = 0.0
    smooth_nod_dy = 0.0

    story_anchor_moods: list[dict[str, Any]] = []
    for i, m in enumerate(segment_moods):
        rig_mode = "serious" if m in ("serious", "alert") else "welcoming"
        story_anchor_moods.append({"segment_idx": i, "story_tone": m, "anchor_rig_mode": rig_mode})

    pivot_cx = ANCHOR_W * 0.50
    pivot_cy = float(desk_split_y)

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
                    prev_upper_raw: np.ndarray | None = None
                    frame = np.empty((ANCHOR_H, ANCHOR_W, 3), dtype=np.uint8)
                    for fi in range(n_frames):
                        t = fi / float(fps)
                        seg_i = _segment_idx_for_time(t)
                        raw_mood: MoodName = segment_moods[seg_i] if seg_i < len(segment_moods) else "confident"
                        mood_key = "serious" if raw_mood in ("serious", "alert") else "welcoming"
                        moods_used.add(raw_mood)
                        if mood_key == "serious":
                            serious_composed_frames += 1
                        else:
                            welcoming_frames += 1
                            if raw_mood == "serious":
                                happy_viseme_on_serious_frames += 1

                        vis = viseme_seq[fi]
                        is_blink = fi in blink_set
                        cur_upper = rig_upper[(mood_key, vis, is_blink)]

                        # Smooth 58/42 temporal blend during active speech (crisp close when pausing!)
                        if prev_upper_raw is not None and vis != "closed":
                            upper_rgb = cv2.addWeighted(prev_upper_raw, 0.42, cur_upper, 0.58, 0.0)
                        else:
                            upper_rgb = cur_upper
                        prev_upper_raw = cur_upper

                        rms = rms_seq[fi]
                        is_speaking_now = vis != "closed"

                        # Unified desk-anchored body breathing + subtle broadcast lean/nod (ONLY Shiba moves, studio UI stays 100% static!)
                        breath_scale_y = 1.0 + 0.006 * (1.0 + math.sin(2.0 * math.pi * t / 3.6))
                        sway_dx = 1.1 * math.sin(2.0 * math.pi * t / 5.6)
                        target_tilt = 0.45 * math.sin(2.0 * math.pi * t / 5.2)
                        target_nod = 0.0

                        for tr_idx, tr in enumerate(transition_times):
                            dt_tr = t - tr
                            if 0.0 <= dt_tr <= 0.55:
                                tr_wave = math.sin(math.pi * dt_tr / 0.55)
                                tr_sign = 1.0 if (tr_idx % 2 == 0) else -1.0
                                target_tilt += 0.95 * tr_sign * tr_wave
                                target_nod += 2.4 * tr_wave

                        if is_speaking_now and rms > (0.28 if not has_multi_visemes else 0.72):
                            emph = min(1.0, (rms - (0.28 if not has_multi_visemes else 0.72)) / 0.45)
                            target_tilt += (0.75 if not has_multi_visemes else 0.55) * emph * math.sin(2.0 * math.pi * t * 1.4)
                            target_nod += (2.4 if not has_multi_visemes else 1.2) * emph * abs(math.sin(2.0 * math.pi * t * 2.6))

                        target_tilt = max(-1.55, min(1.55, target_tilt))
                        smooth_tilt_deg = 0.80 * smooth_tilt_deg + 0.20 * target_tilt
                        smooth_nod_dy = 0.76 * smooth_nod_dy + 0.24 * target_nod
                        max_abs_tilt = max(max_abs_tilt, abs(smooth_tilt_deg))

                        rad = math.radians(smooth_tilt_deg)
                        cos_a = math.cos(rad)
                        sin_a = math.sin(rad)
                        m00 = cos_a
                        m01 = -sin_a * breath_scale_y
                        m10 = sin_a
                        m11 = cos_a * breath_scale_y
                        tx = pivot_cx - (m00 * pivot_cx + m01 * pivot_cy) + sway_dx
                        ty = pivot_cy - (m10 * pivot_cx + m11 * pivot_cy) + smooth_nod_dy
                        body_mat = np.float32([[m00, m01, tx], [m10, m11, ty]])

                        warped_rgb = cv2.warpAffine(
                            upper_rgb,
                            body_mat,
                            (ANCHOR_W, desk_split_y),
                            flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REPLICATE,
                        ).astype(np.float32)
                        warped_alpha = cv2.warpAffine(
                            upper_shiba_alpha,
                            body_mat,
                            (ANCHOR_W, desk_split_y),
                            flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT,
                            borderValue=0.0,
                        )[:, :, None]

                        weight_sum = warped_alpha + static_props_alpha
                        total_fg_a = np.clip(weight_sum, 0.0, 1.0)
                        fg_rgb = (warped_rgb * warped_alpha + static_props_premul) / np.maximum(weight_sum, 1e-5)
                        frame[:desk_split_y, :] = np.clip(
                            fg_rgb * total_fg_a + bg_slice_upper * (1.0 - total_fg_a),
                            0,
                            255,
                        ).astype(np.uint8)

                        # Keep authentic glowing NEWS246 studio desk 100% pure & stationary (no artificial rim line!)
                        frame[desk_split_y:, :] = desk_static_ref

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
        "animation_method": "matched_6_sprite_canine_viseme_rig_unified_photoreal_studio",
        "speech_gated_on_dry_vocals": speech_sidecar.exists(),
        "bbox": list(ANCHOR_FACE_ROI),
        "strip_bbox": list(ANCHOR_STRIP_BBOX),
        "desk_brand_preserved": True,
        "unified_body_rig": True,
        "stationary_studio_bg": True,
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
        "tail_artifact_cleaned": True,
    }
    return out_mp4, telemetry
