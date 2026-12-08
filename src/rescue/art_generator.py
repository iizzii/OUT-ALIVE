"""Cloudflare Workers AI FLUX-1-schnell dark tactical silhouette art generator."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from src.rescue.config import CF_FLUX_MODEL, CF_FLUX_STEPS, get_cloudflare_creds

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


def regenerate_beat(
    beat_index: int,
    beat_data: dict[str, Any],
    work_dir: Path,
    stricter_hint: str = "",
) -> Path:
    """Generate or regenerate a single beat artwork file at work/beat_{beat_index}.jpg."""
    scene_desc = str(beat_data.get("scene_description") or "")
    prompt = build_flux_prompt(scene_desc, stricter_hint=stricter_hint)
    raw = _call_flux(prompt)
    out_path = work_dir / f"beat_{beat_index}.jpg"
    _save_jpeg(raw, out_path)
    print(f"[art_generator] Saved beat {beat_index} -> {out_path} ({out_path.stat().st_size // 1024} KB)")
    return out_path


def generate_all_beats(script_data: dict[str, Any], work_dir: Path) -> list[Path]:
    """Generate FLUX dark tactical silhouette art for every story beat in script_data."""
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for beat in script_data["beats"]:
        idx = int(beat["beat_index"])
        paths.append(regenerate_beat(idx, beat, work_dir))
    return paths
