"""Cloudflare Workers AI FLUX-1-schnell dark tactical silhouette art generator."""

from __future__ import annotations

import base64
import io
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

from src.rescue.config import ACCENT_COLORS, CF_FLUX_MODEL, CF_FLUX_STEPS, get_cloudflare_creds

STYLE_PREFIX = (
    "Dark minimalist tactical silhouette illustration, high-contrast flat vector style on deep charcoal "
    "and midnight slate background, crisp solid black and muted amber/white human silhouettes, dramatic "
    "moody volumetric flashlight beam or emergency rim lighting, graphic novel documentary cross-section "
    "composition: "
)

STYLE_SUFFIX = (
    ", ultra-clean dark atmosphere, minimal geometric detail, pure dark edges, completely textless artwork, "
    "absolutely no words, no letters, no numbers, no labels, no rulers, no arrows, no watermarks, "
    "no UI boxes, no speech bubbles"
)


def build_flux_prompt(scene_description: str, stricter_hint: str = "") -> str:
    """Wrap a concrete scene description in the mandatory Dark Tactical Silhouette style envelope."""
    core = " ".join(str(scene_description or "").split()).strip(" .")
    extra = f", {stricter_hint.strip()}" if stricter_hint and stricter_hint.strip() else ""
    return f"{STYLE_PREFIX}{core}{extra}{STYLE_SUFFIX}"


def _decode_image_bytes(resp: requests.Response) -> bytes:
    """Decode Cloudflare Workers AI FLUX response (base64 JSON result.image or raw image bytes)."""
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if ctype.startswith("image/"):
        return resp.content
    payload = resp.json()
    if isinstance(payload, dict):
        if payload.get("success") is False:
            raise RuntimeError(f"Cloudflare AI error: {payload.get('errors')}")
        result = payload.get("result")
        if isinstance(result, dict) and result.get("image"):
            return base64.b64decode(result["image"])
    raise RuntimeError(f"Unexpected Cloudflare Workers AI response shape: {str(payload)[:260]}")


def _call_flux(prompt: str) -> bytes:
    account_id, api_token = get_cloudflare_creds()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_FLUX_MODEL}"
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }
    # Strictly ONLY prompt and steps (no width/height/negative_prompt/seed)
    payload = {"prompt": prompt, "steps": CF_FLUX_STEPS}

    last_err = ""
    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=90)
            if resp.status_code in (429, 500, 502, 503, 504):
                last_err = f"HTTP {resp.status_code}: {resp.text[:220]}"
                print(f"[art_generator] Transient Cloudflare error (attempt {attempt + 1}/3): {last_err}")
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code != 200:
                safe_body = resp.text.replace(api_token, "[REDACTED]")[:300]
                raise RuntimeError(f"Cloudflare FLUX HTTP {resp.status_code}: {safe_body}")
            return _decode_image_bytes(resp)
        except requests.RequestException as exc:
            last_err = str(exc).replace(api_token, "[REDACTED]")
            print(f"[art_generator] Network error (attempt {attempt + 1}/3): {last_err}")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Cloudflare FLUX failed after 3 attempts: {last_err}")


def _save_jpeg(raw_bytes: bytes, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw_bytes)) as im:
        rgb = im.convert("RGB")
        rgb.save(out_path, format="JPEG", quality=92)
    return out_path


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = str(hex_color or "#F5A623").strip().lstrip("#")
    if len(c) != 6:
        return (245, 166, 35)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _draw_person_silhouette(draw: ImageDraw.ImageDraw, cx: int, foot_y: int, scale: float, fill: tuple[int, int, int]) -> None:
    """Draw a clean standing/crouching dark human silhouette (zero text)."""
    r_head = max(4, int(11 * scale))
    body_h = int(42 * scale)
    body_w = int(20 * scale)
    leg_h = int(34 * scale)
    head_cy = foot_y - leg_h - body_h - r_head + 2
    # Helmet/head
    draw.ellipse([cx - r_head, head_cy - r_head, cx + r_head, head_cy + r_head], fill=fill)
    # Torso
    top_y = head_cy + r_head - 2
    draw.rounded_rectangle(
        [cx - body_w // 2, top_y, cx + body_w // 2, top_y + body_h],
        radius=max(3, int(6 * scale)),
        fill=fill,
    )
    # Legs
    hip_y = top_y + body_h - 4
    draw.line([(cx - int(5 * scale), hip_y), (cx - int(8 * scale), foot_y)], fill=fill, width=max(4, int(8 * scale)))
    draw.line([(cx + int(5 * scale), hip_y), (cx + int(9 * scale), foot_y)], fill=fill, width=max(4, int(8 * scale)))


def _render_procedural_tactical_beat(
    beat_index: int,
    beat_data: dict[str, Any],
    out_path: Path,
    *,
    accent_hex: str = "#F5A623",
) -> Path:
    """Explicit opt-in dark tactical silhouette cross-section renderer (used only when art_provider='procedural')."""
    size = 1024
    rng = np.random.default_rng(24600 + beat_index * 137)
    ar, ag, ab = _hex_to_rgb(accent_hex)

    # 1. Deep charcoal-slate atmospheric vertical gradient + subtle organic rock/cloud grain
    yy = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    radial = np.sqrt((xx - 0.5) ** 2 + (yy - 0.48) ** 2)
    glow = np.clip(1.0 - radial * 1.45, 0.0, 1.0) ** 2

    # Smooth geological wave strata modulation
    strata = (
        np.sin(yy * 18.0 + np.sin(xx * 6.0 + beat_index) * 1.4) * 9.0
        + np.cos(yy * 42.0 - xx * 9.0 + beat_index * 2.1) * 5.0
    )
    grain = rng.normal(0.0, 6.5, (size, size)).astype(np.float32)

    r_ch = 16.0 + 30.0 * (1.0 - yy) + glow * (ar * 0.36) + strata + grain
    g_ch = 21.0 + 34.0 * (1.0 - yy) + glow * (ag * 0.32) + strata + grain
    b_ch = 30.0 + 42.0 * (1.0 - yy) + glow * (ab * 0.28) + strata + grain
    rgb = np.stack([
        np.clip(r_ch, 4, 215).astype(np.uint8),
        np.clip(g_ch, 6, 215).astype(np.uint8),
        np.clip(b_ch, 10, 220).astype(np.uint8),
    ], axis=-1)

    base = Image.fromarray(rgb, mode="RGB").convert("RGBA")
    beam_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(beam_layer)
    sdraw = ImageDraw.Draw(base)

    role = str(beat_data.get("role") or "obstacle")
    variant = beat_index % 5
    dark_rock = (9, 13, 19, 255)
    mid_rock = (20, 28, 39, 255)
    rim = (ar, ag, ab, 170)

    # 2. Distinct cross-section compositions per beat
    if variant == 0 or role == "hook":
        # Mountain ridge + sealed collapsed tunnel cross-section + trapped workers with headlamps
        ridge = [(0, 220), (180, 140), (390, 185), (620, 115), (840, 175), (size, 130), (size, 0), (0, 0)]
        sdraw.polygon(ridge, fill=(7, 10, 15, 255))
        # Tunnel bore corridor across middle
        sdraw.rounded_rectangle([60, 410, 964, 670], radius=120, fill=(28, 38, 52, 255), outline=(65, 82, 104, 255), width=6)
        # Massive jagged collapse rubble sealing left-center
        rubble = [(280, 675), (340, 460), (430, 395), (520, 435), (605, 520), (650, 675)]
        sdraw.polygon(rubble, fill=dark_rock, outline=rim)
        # Volumetric headlamp cones from trapped silhouettes on right
        bdraw.polygon([(745, 585), (500, 465), (515, 650)], fill=(ar, ag, ab, 95))
        bdraw.polygon([(830, 590), (610, 500), (620, 655)], fill=(255, 235, 190, 70))
        for px, sc in ((755, 1.15), (825, 1.05), (880, 0.95)):
            _draw_person_silhouette(sdraw, px, 668, sc, dark_rock)
        # Floor strata
        sdraw.rectangle([0, 670, size, size], fill=dark_rock)
    elif variant == 1:
        # Deep subterranean pocket + narrow steel pipe + overhead geological layers
        for y0 in (240, 330, 740, 840):
            pts = [(x, y0 + int(24 * math.sin(x / 110.0 + y0))) for x in range(0, size + 64, 64)]
            sdraw.line(pts, fill=(46, 60, 78, 255), width=4)
        # Narrow horizontal steel casing pipe piercing rock
        sdraw.rectangle([0, 495, 560, 545], fill=(35, 45, 58, 255), outline=rim, width=4)
        bdraw.polygon([(555, 520), (960, 350), (960, 720)], fill=(ar, ag, ab, 105))
        # Dark cavern roof & floor framing trapped chamber
        sdraw.polygon([(0, 0), (size, 0), (size, 370), (760, 415), (550, 485), (0, 485)], fill=dark_rock)
        sdraw.polygon([(0, 555), (550, 555), (650, 715), (size, 705), (size, size), (0, size)], fill=dark_rock)
        for px, sc in ((690, 1.25), (780, 1.15), (860, 1.1)):
            _draw_person_silhouette(sdraw, px, 708, sc, (5, 8, 12, 255))
    elif variant == 2:
        # Heavy drilling rig driving shaft through dense fractured strata
        sdraw.rectangle([0, 290, size, size], fill=mid_rock)
        # Fractured dark rock blocks
        for x0, y0, w0, h0 in ((40, 340, 290, 210), (670, 360, 310, 240), (70, 610, 320, 270), (650, 640, 330, 260)):
            sdraw.polygon([(x0, y0), (x0 + w0, y0 + 25), (x0 + w0 - 20, y0 + h0), (x0 + 15, y0 + h0 - 15)], fill=dark_rock)
        # Surface rig tower silhouette
        sdraw.polygon([(465, 295), (512, 95), (559, 295)], fill=dark_rock, outline=rim)
        sdraw.rectangle([420, 260, 604, 296], fill=dark_rock)
        # Vertical glowing drill shaft + spark bloom
        bdraw.ellipse([412, 620, 612, 820], fill=(ar, ag, ab, 130))
        sdraw.rectangle([496, 260, 528, 735], fill=(235, 240, 248, 255))
        sdraw.polygon([(488, 735), (536, 735), (512, 795)], fill=(ar, ag, ab, 255))
        for px, sc in ((325, 1.1), (380, 1.0), (655, 1.1)):
            _draw_person_silhouette(sdraw, px, 292, sc, dark_rock)
    elif variant == 3:
        # Claustrophobic circular steel escape pipe POV with rescuer silhouettes & headlamp cone
        sdraw.rectangle([0, 0, size, size], fill=dark_rock)
        for rad, shade in ((410, 28), (340, 38), (265, 50), (190, 64)):
            sdraw.ellipse(
                [512 - rad, 512 - rad, 512 + rad, 512 + rad],
                fill=(shade, shade + 8, shade + 18, 255),
                outline=(ar, ag, ab, 120) if rad == 410 else (72, 90, 112, 255),
                width=5,
            )
        bdraw.polygon([(512, 500), (220, 240), (800, 240)], fill=(ar, ag, ab, 90))
        bdraw.ellipse([432, 432, 592, 592], fill=(255, 235, 185, 135))
        _draw_person_silhouette(sdraw, 445, 760, 1.55, dark_rock)
        _draw_person_silhouette(sdraw, 585, 745, 1.45, dark_rock)
    else:
        # Climax: dramatic backlit tunnel breakthrough + extraction capsule/stretcher + rescue crew
        sdraw.rectangle([0, 0, size, size], fill=dark_rock)
        # Backlit arch portal
        bdraw.ellipse([230, 230, 794, 794], fill=(ar, ag, ab, 155))
        sdraw.chord([210, 250, 814, 960], start=180, end=360, fill=(56, 72, 92, 255), outline=rim, width=6)
        sdraw.rectangle([210, 600, 814, 750], fill=(42, 54, 70, 255))
        # Floodlight rays fanning outward
        bdraw.polygon([(512, 430), (80, 920), (944, 920)], fill=(ar, ag, ab, 95))
        # Silhouetted rescue team + wheeled extraction sled
        sdraw.rounded_rectangle([430, 668, 594, 712], radius=14, fill=dark_rock, outline=rim, width=3)
        for px, sc in ((320, 1.35), (390, 1.25), (635, 1.3), (710, 1.2)):
            _draw_person_silhouette(sdraw, px, 748, sc, dark_rock)
        sdraw.rectangle([0, 748, size, size], fill=(6, 9, 13, 255))

    beam_blurred = beam_layer.filter(ImageFilter.GaussianBlur(radius=28))
    composed = Image.alpha_composite(base, beam_blurred).convert("RGB")

    # Apply subtle post-composite rock strata texture, atmospheric depth gradient & film grain
    # so dark silhouette regions retain rich tonal detail (natural graphic-novel print feel, entropy > 5.8)
    arr = np.asarray(composed, dtype=np.float32)
    tex_wave = (
        np.sin(yy * 28.0 + np.cos(xx * 11.0 + beat_index) * 1.6) * 8.0
        + np.cos(xx * 22.0 - yy * 15.0 + beat_index * 1.7) * 6.0
    )
    depth_lift = 14.0 * (1.0 - np.clip(radial * 1.15, 0.0, 1.0)) + 8.0 * (1.0 - yy)
    post_grain = rng.normal(0.0, 9.0, (size, size)).astype(np.float32)
    delta = (tex_wave + depth_lift + post_grain)[:, :, None]
    arr = np.clip(arr + delta, 8.0, 222.0).astype(np.uint8)
    composed = Image.fromarray(arr, mode="RGB")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    composed.save(out_path, format="JPEG", quality=92)
    print(f"[art_generator] Procedural tactical beat {beat_index} -> {out_path} ({out_path.stat().st_size // 1024} KB)")
    return out_path


def regenerate_beat(
    beat_index: int,
    beat_data: dict[str, Any],
    work_dir: Path,
    stricter_hint: str = "",
    *,
    art_provider: str = "cloudflare",
    accent_hex: str = "#F5A623",
) -> Path:
    """Generate or regenerate a single beat artwork file at work/beat_{beat_index}.jpg."""
    out_path = work_dir / f"beat_{beat_index}.jpg"
    if art_provider == "procedural":
        return _render_procedural_tactical_beat(beat_index, beat_data, out_path, accent_hex=accent_hex)

    scene_desc = str(beat_data.get("scene_description") or "")
    prompt = build_flux_prompt(scene_desc, stricter_hint=stricter_hint)
    raw = _call_flux(prompt)
    _save_jpeg(raw, out_path)
    print(f"[art_generator] Saved beat {beat_index} -> {out_path} ({out_path.stat().st_size // 1024} KB)")
    return out_path


def generate_all_beats(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    art_provider: str = "cloudflare",
) -> list[Path]:
    """Generate dark tactical silhouette art for every story beat in script_data."""
    work_dir.mkdir(parents=True, exist_ok=True)
    theme = str(script_data.get("crisis_theme") or "underground_shaft")
    accent_hex = str(script_data.get("accent_color") or ACCENT_COLORS.get(theme, "#F5A623"))
    paths: list[Path] = []
    for beat in script_data["beats"]:
        idx = int(beat["beat_index"])
        paths.append(
            regenerate_beat(idx, beat, work_dir, art_provider=art_provider, accent_hex=accent_hex)
        )
    return paths
