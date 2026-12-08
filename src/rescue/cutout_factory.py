"""On-demand Cloudflare FLUX white-knockout cutout factory with deterministic local SVG fallback."""

from __future__ import annotations

import base64
import io
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image

from src.rescue.config import (
    CF_FLUX_MODEL,
    CF_FLUX_STEPS,
    CORE_CUTOUT_IDS,
    CUTOUTS_DIR,
    get_cloudflare_creds,
    has_cloudflare_creds,
)

_PROMPT_TEMPLATE = (
    "Solid pure black (#000000) flat vector silhouette cutout of {subject}, side-view documentary "
    "graphic style, centered with generous white margin on a pure solid flat white (#FFFFFF) "
    "background, crisp sharp edges, zero shading, zero drop shadow, zero ground line, zero text, "
    "zero numbers"
)

_SEMANTIC_FALLBACKS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("capsule", "pod", "cage", "tube", "pipe", "casing"), "steel_pipe"),
    (("drill", "auger", "bore", "borer"), "auger_drill"),
    (("rig", "derrick", "tower"), "drill_rig_vertical"),
    (("tripod", "winch", "pulley"), "rescue_tripod"),
    (("crane", "hook", "hoist", "cable"), "crane_hook"),
    (("heli", "chopper", "aircraft", "plane"), "helicopter"),
    (("boat", "raft", "ship", "kayak", "vessel"), "rescue_boat"),
    (("ambulance", "ems", "medic"), "ambulance"),
    (("fire_truck", "firetruck", "engine", "ladder"), "fire_truck"),
    (("car", "truck", "bus", "van", "vehicle", "sedan"), "sedan_car"),
    (("diver", "scuba", "swim"), "diver_swimming"),
    (("stretcher", "gurney", "evac"), "stretcher_team"),
    (("rappel", "rope", "harness"), "rescuer_rappelling"),
    (("crawl", "miner"), "miner_crawling"),
    (("child", "kid", "boy", "girl", "baby"), "child_trapped"),
    (("lift", "push", "carry"), "person_lifting"),
    (("rescuer", "firefighter", "guard", "medic"), "rescuer_standing"),
    (("worker", "victim", "survivor", "person", "man"), "worker_crouching"),
    (("rebar", "rod", "bar", "metal", "mesh"), "steel_rebar"),
    (("beam", "girder", "slab", "concrete", "roof", "bridge"), "collapsed_beam"),
    (("tree", "log", "branch"), "tree_fallen"),
    (("fire", "flame", "blaze", "inferno"), "flame_cluster"),
    (("debris", "rubble", "landslide", "pile", "mud"), "rock_debris_pile"),
    (("rock", "boulder", "stone"), "rock_boulder"),
)


def sanitize_asset_id(asset_id: str) -> str:
    clean = re.sub(r"[^a-z0-9_]+", "_", str(asset_id or "").lower()).strip("_")
    return clean[:48] or "rock_boulder"


def local_svg_path(asset_id: str, cutouts_dir: Path = CUTOUTS_DIR) -> Path | None:
    p = cutouts_dir / f"{sanitize_asset_id(asset_id)}.svg"
    return p if p.is_file() else None


def semantic_fallback_asset(asset_id: str, custom_prompt: str = "", role: str = "") -> str:
    """Map an unknown/failed custom cutout slug to the closest built-in anatomical/prop SVG."""
    blob = f"{asset_id} {custom_prompt} {role}".lower()
    for keywords, target in _SEMANTIC_FALLBACKS:
        if any(k in blob for k in keywords):
            return target
    if role == "victim":
        return "worker_crouching"
    if role == "rescuer":
        return "rescuer_standing"
    if role == "hazard":
        return "rock_debris_pile"
    return "steel_pipe"


def white_knockout_to_rgba(raw_image_bytes: bytes, *, pad_px: int = 8) -> Image.Image:
    """Deterministic white-knockout: pure white RGB + soft-edged alpha derived from grayscale darkness."""
    with Image.open(io.BytesIO(raw_image_bytes)) as im:
        gray = np.asarray(im.convert("L"), dtype=np.float32)

    # Soft-edged alpha from white background (g>=235 -> 0, g<=175 -> 255)
    alpha = np.clip((235.0 - gray) * (255.0 / 60.0), 0.0, 255.0).astype(np.uint8)

    # Clear thin border noise (4px frame)
    if alpha.shape[0] > 16 and alpha.shape[1] > 16:
        alpha[:4, :] = 0
        alpha[-4:, :] = 0
        alpha[:, :4] = 0
        alpha[:, -4:] = 0

    # Pure white RGB so stage.html can dynamically tint cleanly to any accent/dark color
    h, w = alpha.shape
    rgba_arr = np.empty((h, w, 4), dtype=np.uint8)
    rgba_arr[:, :, :3] = 255
    rgba_arr[:, :, 3] = alpha
    rgba = Image.fromarray(rgba_arr, mode="RGBA")

    bbox = rgba.getbbox()
    if bbox is None:
        return rgba

    left, top, right, bottom = bbox
    cropped = rgba.crop((left, top, right, bottom))
    cw, ch = cropped.size
    padded = Image.new("RGBA", (cw + pad_px * 2, ch + pad_px * 2), (255, 255, 255, 0))
    padded.paste(cropped, (pad_px, pad_px))
    return padded


def _decode_flux_bytes(resp: requests.Response) -> bytes:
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
    raise RuntimeError(f"Unexpected Cloudflare FLUX payload: {str(payload)[:220]}")


def _call_flux_cutout(prompt: str) -> bytes:
    account_id, api_token = get_cloudflare_creds()
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_FLUX_MODEL}"
    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    # Strictly ONLY prompt and steps
    payload = {"prompt": prompt, "steps": CF_FLUX_STEPS}

    last_err = ""
    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=90)
            if resp.status_code in (429, 500, 502, 503, 504):
                last_err = f"HTTP {resp.status_code}"
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code != 200:
                safe = resp.text.replace(api_token, "[REDACTED]")[:240]
                raise RuntimeError(f"Cloudflare FLUX HTTP {resp.status_code}: {safe}")
            return _decode_flux_bytes(resp)
        except requests.RequestException as exc:
            last_err = str(exc).replace(api_token, "[REDACTED]")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Cloudflare FLUX cutout failed: {last_err}")


def regenerate_cutout(
    asset_id: str,
    custom_prompt: str,
    work_dir: Path,
    *,
    stricter_hint: str = "",
) -> Path:
    """Generate one custom cutout via Cloudflare FLUX and export white-knockout RGBA PNG."""
    slug = sanitize_asset_id(asset_id)
    subject = (custom_prompt or slug.replace("_", " ")).strip()
    if stricter_hint:
        subject = f"{subject}, {stricter_hint.strip()}"
    prompt = _PROMPT_TEMPLATE.format(subject=subject)
    raw = _call_flux_cutout(prompt)
    rgba = white_knockout_to_rgba(raw)
    out_dir = work_dir / "cutouts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{slug}.png"
    rgba.save(out_path, format="PNG")
    print(f"[cutout_factory] Generated custom cutout '{slug}' -> {out_path} ({rgba.size[0]}x{rgba.size[1]})")
    return out_path


def prepare_all_cutouts(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    allow_cloudflare: bool = True,
    cutouts_dir: Path = CUTOUTS_DIR,
) -> dict[str, Any]:
    """Ensure every cutout asset_id referenced in script_data exists as local SVG or generated RGBA PNG."""
    generated: list[dict[str, Any]] = []
    substitutions: list[dict[str, str]] = []
    seen_custom: dict[str, str] = {}

    for beat in script_data.get("beats") or []:
        for co in beat.get("cutouts") or []:
            raw_id = sanitize_asset_id(str(co.get("asset_id") or ""))
            co["asset_id"] = raw_id
            if local_svg_path(raw_id, cutouts_dir) is not None:
                continue

            if raw_id in seen_custom:
                co["asset_id"] = seen_custom[raw_id]
                continue

            custom_prompt = str(co.get("custom_prompt") or raw_id.replace("_", " ")).strip()
            role = str(co.get("role") or "")

            if allow_cloudflare and has_cloudflare_creds():
                try:
                    out_p = regenerate_cutout(raw_id, custom_prompt, work_dir)
                    generated.append({
                        "asset_id": raw_id,
                        "custom_prompt": custom_prompt,
                        "role": role,
                        "path": str(out_p),
                    })
                    seen_custom[raw_id] = raw_id
                    continue
                except Exception as exc:
                    print(f"[cutout_factory] FLUX cutout '{raw_id}' failed ({exc}) -> semantic SVG fallback.")

            fallback_id = semantic_fallback_asset(raw_id, custom_prompt, role)
            if fallback_id not in CORE_CUTOUT_IDS:
                fallback_id = "rock_boulder"
            print(f"[cutout_factory] Mapped custom cutout '{raw_id}' -> local SVG '{fallback_id}'")
            co["asset_id"] = fallback_id
            seen_custom[raw_id] = fallback_id
            substitutions.append({"requested": raw_id, "fallback": fallback_id})

    return {
        "generated": generated,
        "substitutions": substitutions,
    }
