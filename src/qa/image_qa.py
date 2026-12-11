"""Stage 2 QA: Unified flat solid-color procedural asset gate (puppet_rig.js + prop_rig.js, zero comic PNGs)."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.rescue.config import CUTOUTS_DIR, PUPPET_ARCHETYPES, STAGE_TEMPLATE_PATH
from src.rescue.cutout_factory import canonical_asset_id, is_procedural_asset, iter_asset_refs, sanitize_asset_id

# Cutout white-knockout alpha bounds
MIN_TRANSPARENT_RATIO = 0.10
MAX_TRANSPARENT_RATIO = 0.92
MIN_CUTOUT_DIM = 64

# Legacy full-frame beat checks (retained for compatibility)
MIN_DIM = 512
MIN_BYTES = 25_000
MIN_GRAY_STD = 14.0
MIN_ENTROPY = 4.2
MAX_MEAN_LUMINANCE = 135.0
MIN_MEAN_LUMINANCE = 8.0
MAX_NEAR_WHITE_RATIO = 0.28
MAX_NEAR_BLACK_RATIO = 0.92


def _shannon_entropy(gray: np.ndarray) -> float:
    hist, _ = np.histogram(gray.ravel(), bins=256, range=(0, 256))
    total = float(hist.sum())
    if total <= 0:
        return 0.0
    probs = hist[hist > 0] / total
    return float(-np.sum(probs * np.log2(probs)))


def inspect_single_image(img_path: Path) -> dict[str, Any]:
    """Deterministic integrity and dark-aesthetic inspector for full-frame raster assets."""
    errors: list[str] = []
    metrics: dict[str, Any] = {"path": str(img_path)}

    if not img_path.is_file():
        return {"passed": False, "errors": [f"Image missing: {img_path}"], "metrics": metrics}

    size_bytes = img_path.stat().st_size
    metrics["size_bytes"] = size_bytes
    if size_bytes <= MIN_BYTES:
        errors.append(f"Image size {size_bytes} B <= {MIN_BYTES} B")

    try:
        with Image.open(img_path) as im:
            im.load()
            w, h = im.size
            metrics["width"] = w
            metrics["height"] = h
            if w < MIN_DIM or h < MIN_DIM:
                errors.append(f"Dimensions {w}x{h} below minimum {MIN_DIM}x{MIN_DIM}")
            gray = np.asarray(im.convert("L"), dtype=np.float32)
    except Exception as exc:
        return {"passed": False, "errors": [f"Image decode failed: {exc}"], "metrics": metrics}

    std_val = float(np.std(gray))
    mean_lum = float(np.mean(gray))
    entropy = _shannon_entropy(gray)
    near_white = float(np.mean(gray > 235.0))
    near_black = float(np.mean(gray < 12.0))

    metrics.update({
        "gray_std": round(std_val, 2),
        "entropy": round(entropy, 2),
        "mean_luminance": round(mean_lum, 2),
        "near_white_ratio": round(near_white, 4),
        "near_black_ratio": round(near_black, 4),
    })

    if std_val < MIN_GRAY_STD:
        errors.append(f"Low contrast/corrupt image: gray std={std_val:.2f} < {MIN_GRAY_STD}")
    if entropy < MIN_ENTROPY or math.isnan(entropy):
        errors.append(f"Low entropy/flat image: entropy={entropy:.2f} < {MIN_ENTROPY}")
    if mean_lum > MAX_MEAN_LUMINANCE:
        errors.append(f"Image too bright for dark tactical style: mean_luminance={mean_lum:.1f} > {MAX_MEAN_LUMINANCE}")
    if near_white > MAX_NEAR_WHITE_RATIO:
        errors.append(f"Too many near-white pixels: {near_white:.1%} > {MAX_NEAR_WHITE_RATIO:.0%}")
    if mean_lum < MIN_MEAN_LUMINANCE:
        errors.append(f"Image nearly pitch black: mean_luminance={mean_lum:.1f} < {MIN_MEAN_LUMINANCE}")
    if near_black > MAX_NEAR_BLACK_RATIO:
        errors.append(f"Too many near-black pixels: {near_black:.1%} > {MAX_NEAR_BLACK_RATIO:.0%}")

    return {"passed": len(errors) == 0, "errors": errors, "metrics": metrics}


def inspect_cutout_png(png_path: Path, *, require_clean_border: bool = True) -> dict[str, Any]:
    """Validate an RGBA PNG cutout (>= 64px, non-empty bbox, 10%-92% transparent, 100% transparent 1px border)."""
    errors: list[str] = []
    metrics: dict[str, Any] = {"path": str(png_path)}

    if not png_path.is_file():
        return {"passed": False, "errors": [f"Cutout PNG missing: {png_path}"], "metrics": metrics}

    try:
        with Image.open(png_path) as im:
            im.load()
            metrics["mode"] = im.mode
            metrics["width"] = im.width
            metrics["height"] = im.height
            if im.mode != "RGBA":
                errors.append(f"Cutout must be RGBA PNG, got mode '{im.mode}'")
                return {"passed": False, "errors": errors, "metrics": metrics}
            if im.width < MIN_CUTOUT_DIM or im.height < MIN_CUTOUT_DIM:
                errors.append(f"Cutout too small: {im.width}x{im.height} < {MIN_CUTOUT_DIM}x{MIN_CUTOUT_DIM}")
            bbox = im.getbbox()
            if bbox is None:
                errors.append("Cutout has empty alpha bounding box (completely blank)")
                return {"passed": False, "errors": errors, "metrics": metrics}
            metrics["bbox"] = list(bbox)
            alpha = np.asarray(im.getchannel("A"), dtype=np.uint8)
    except Exception as exc:
        return {"passed": False, "errors": [f"Cutout decode failed: {exc}"], "metrics": metrics}

    transparent_ratio = float(np.mean(alpha < 16))
    metrics["transparent_ratio"] = round(transparent_ratio, 4)
    if not (MIN_TRANSPARENT_RATIO <= transparent_ratio <= MAX_TRANSPARENT_RATIO):
        errors.append(
            f"Transparent pixel ratio {transparent_ratio:.1%} outside "
            f"[{MIN_TRANSPARENT_RATIO:.0%}, {MAX_TRANSPARENT_RATIO:.0%}] (failed white-knockout)"
        )

    if require_clean_border:
        border_ok = bool(
            np.all(alpha[0, :] == 0)
            and np.all(alpha[-1, :] == 0)
            and np.all(alpha[:, 0] == 0)
            and np.all(alpha[:, -1] == 0)
        )
        metrics["clean_border"] = border_ok
        if not border_ok:
            errors.append("Outer 1px border perimeter is not 100% transparent (alpha == 0)")

    return {"passed": len(errors) == 0, "errors": errors, "metrics": metrics}


def run_cutout_qa(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    regenerate_fn: Callable[..., Path] | None = None,
    cutouts_dir: Path = CUTOUTS_DIR,
    stage_template_path: Path = STAGE_TEMPLATE_PATH,
) -> dict[str, Any]:
    """Unified Procedural Asset Gate: every asset must live in puppet_rig.js or prop_rig.js; zero legacy PNGs."""
    del regenerate_fn
    errors: list[str] = []
    warnings: list[str] = []
    checked: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1. Verify zero legacy comic PNG cutouts remain in assets/cutouts/ or work_dir/cutouts/
    for d in (cutouts_dir, work_dir / "cutouts"):
        if d.is_dir():
            pngs = sorted(p.name for p in d.glob("*.png"))
            if pngs:
                errors.append(
                    f"Unified procedural asset gate failed: legacy comic PNG cutouts found in {d}: {pngs[:5]}"
                )

    # 2. Verify both procedural vector rigs exist
    for rig_name in ("puppet_rig.js", "prop_rig.js"):
        rig_path = stage_template_path.parent / rig_name
        if not rig_path.is_file() or rig_path.stat().st_size < 500:
            errors.append(f"Unified procedural asset gate failed: missing vector rig {rig_path}")

    # 3. Verify every referenced entity asset_id resolves cleanly to puppet_rig.js or prop_rig.js
    for co in iter_asset_refs(script_data):
        raw_aid = sanitize_asset_id(str(co.get("asset_id") or ""))
        if raw_aid in seen:
            continue
        seen.add(raw_aid)
        if not is_procedural_asset(raw_aid):
            errors.append(
                f"Unified procedural asset gate failed: unknown asset_id '{raw_aid}' outside puppet_rig.js + prop_rig.js"
            )
            checked.append({"asset_id": raw_aid, "source": "unknown", "passed": False})
            continue
        cid = canonical_asset_id(raw_aid)
        src = "puppet_rig" if cid in PUPPET_ARCHETYPES else "prop_rig"
        checked.append({"asset_id": raw_aid, "canonical_id": cid, "source": src, "passed": True})

    return {
        "stage": "image_qa",
        "passed": len(errors) == 0,
        "retries_used": 0,
        "cutouts_checked": checked,
        "errors": errors,
        "warnings": warnings,
    }


def run_image_qa(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    regenerate_fn: Callable[..., Path] | None = None,
    enable_vision: bool = False,
    max_retries: int = 2,
    cutouts_dir: Path = CUTOUTS_DIR,
) -> dict[str, Any]:
    """Dispatch to Cutout Alpha QA for choreography scripts, or legacy beat image QA if no cutouts exist."""
    beats = script_data.get("beats") or []
    if script_data.get("entities") or any(isinstance(b, dict) and b.get("cutouts") for b in beats):
        return run_cutout_qa(script_data, work_dir, regenerate_fn=regenerate_fn, cutouts_dir=cutouts_dir)

    # Legacy fallback path for raster beat_*.jpg fixtures
    beat_results: list[dict[str, Any]] = []
    retries_used = 0
    errors: list[str] = []
    for beat in beats:
        idx = int(beat["beat_index"])
        img_path = work_dir / f"beat_{idx}.jpg"
        check = inspect_single_image(img_path)
        attempts = 0
        while not check["passed"] and attempts < max_retries and regenerate_fn is not None:
            img_path = regenerate_fn(idx, beat, work_dir, "dark charcoal silhouette")
            retries_used += 1
            attempts += 1
            check = inspect_single_image(img_path)
        beat_results.append({"beat_index": idx, "retries": attempts, **check})
        if not check["passed"]:
            errors.append(f"Beat {idx} failed image QA: {'; '.join(check['errors'])}")
    return {
        "stage": "image_qa",
        "passed": len(errors) == 0,
        "retries_used": retries_used,
        "beats": beat_results,
        "errors": errors,
        "warnings": [] if not enable_vision else ["Vision audit skipped in legacy mode"],
    }
