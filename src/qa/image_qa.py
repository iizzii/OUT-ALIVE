"""Stage 2 QA: Image integrity, dark tactical aesthetic audit, optional Vision check, and auto-heal."""

from __future__ import annotations

import io
import json
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.rescue.config import GEMINI_MODELS, get_gemini_keys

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
    """Run deterministic integrity, corruption, and Dark Tactical aesthetic checks on one beat image."""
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


def _vision_audit_batch(image_paths: list[Path]) -> dict[int, dict[str, bool]]:
    """Optional batched Gemini Flash Vision audit for gibberish text or overly bright cartoon look."""
    keys = get_gemini_keys()
    if not keys or not image_paths:
        return {}

    try:
        from google import genai
        from google.genai import types

        parts: list[Any] = [
            "Inspect these numbered documentary silhouette images (0-indexed). "
            "Return ONLY valid JSON: {\"results\": [{\"index\": 0, \"has_gibberish_text\": false, \"is_cartoon_bright\": false}]}. "
            "Set has_gibberish_text=true ONLY if visible letters, words, gibberish labels, or numbers appear inside the art. "
            "Set is_cartoon_bright=true ONLY if the image is a bright daytime/pastel cartoon instead of a dark moody silhouette."
        ]
        for idx, p in enumerate(image_paths):
            with Image.open(p) as im:
                thumb = im.convert("RGB")
                thumb.thumbnail((384, 384))
                buf = io.BytesIO()
                thumb.save(buf, format="JPEG", quality=78)
            parts.append(f"Image {idx}:")
            parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))

        for model in GEMINI_MODELS[:3]:
            for _env, api_key in keys:
                try:
                    client = genai.Client(api_key=api_key)
                    resp = client.models.generate_content(
                        model=model,
                        contents=parts,
                        config=types.GenerateContentConfig(
                            temperature=0.0,
                            response_mime_type="application/json",
                        ),
                    )
                    raw = (getattr(resp, "text", None) or "").strip()
                    if raw.startswith("```"):
                        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                    parsed = json.loads(raw)
                    out: dict[int, dict[str, bool]] = {}
                    for item in parsed.get("results") or []:
                        if isinstance(item, dict) and "index" in item:
                            out[int(item["index"])] = {
                                "has_gibberish_text": bool(item.get("has_gibberish_text", False)),
                                "is_cartoon_bright": bool(item.get("is_cartoon_bright", False)),
                            }
                    return out
                except Exception as exc:
                    print(f"[image_qa] Vision audit skipped on {model}: {type(exc).__name__}: {str(exc)[:180]}")
                    continue
    except Exception as exc:
        print(f"[image_qa] Vision audit unavailable, continuing with deterministic checks: {exc}")
    return {}


def run_image_qa(
    script_data: dict[str, Any],
    work_dir: Path,
    *,
    regenerate_fn: Callable[[int, dict[str, Any], Path, str], Path] | None = None,
    enable_vision: bool = True,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Audit all beat images; auto-heal failing beats up to max_retries via regenerate_fn."""
    beats = script_data.get("beats") or []
    beat_results: list[dict[str, Any]] = []
    retries_used = 0
    errors: list[str] = []
    warnings: list[str] = []

    stricter_hints = [
        "deep charcoal midnight atmosphere, dim moody rim light, high-contrast solid silhouettes, zero text or symbols anywhere",
        "very dark slate shadows, single narrow amber flashlight beam, stark black figures, minimal flat vector geometry, strictly blank surfaces with no markings",
    ]

    # 1. Deterministic audit + auto-heal loop per beat
    paths_for_vision: list[tuple[int, Path, dict[str, Any]]] = []
    for beat in beats:
        idx = int(beat["beat_index"])
        img_path = work_dir / f"beat_{idx}.jpg"
        check = inspect_single_image(img_path)
        attempts = 0
        while not check["passed"] and attempts < max_retries and regenerate_fn is not None:
            hint = stricter_hints[min(attempts, len(stricter_hints) - 1)]
            print(f"[image_qa] Auto-healing beat {idx} (retry {attempts + 1}/{max_retries}): {check['errors']}")
            try:
                img_path = regenerate_fn(idx, beat, work_dir, hint)
                retries_used += 1
                attempts += 1
                check = inspect_single_image(img_path)
            except Exception as exc:
                check["errors"].append(f"Auto-heal regeneration failed: {exc}")
                break

        entry = {"beat_index": idx, "retries": attempts, **check}
        beat_results.append(entry)
        if check["passed"]:
            paths_for_vision.append((idx, img_path, beat))
        else:
            errors.append(f"Beat {idx} failed image QA: {'; '.join(check['errors'])}")

    # 2. Optional batched Vision audit + auto-heal for gibberish text / bright cartoon
    if enable_vision and paths_for_vision:
        vision_map = _vision_audit_batch([p for _, p, _ in paths_for_vision])
        for pos, (idx, _img_path, beat) in enumerate(paths_for_vision):
            v = vision_map.get(pos)
            if not v:
                continue
            flags = [k for k in ("has_gibberish_text", "is_cartoon_bright") if v.get(k)]
            if not flags:
                continue
            entry = next(e for e in beat_results if e["beat_index"] == idx)
            if entry["retries"] < max_retries and regenerate_fn is not None:
                print(f"[image_qa] Vision flagged beat {idx} ({flags}) -> auto-healing...")
                try:
                    new_p = regenerate_fn(idx, beat, work_dir, stricter_hints[-1])
                    retries_used += 1
                    entry["retries"] += 1
                    recheck = inspect_single_image(new_p)
                    entry["metrics"] = recheck["metrics"]
                    if not recheck["passed"]:
                        entry["passed"] = False
                        entry["errors"].extend(recheck["errors"])
                        errors.append(f"Beat {idx} failed re-check after Vision heal: {recheck['errors']}")
                    else:
                        warnings.append(f"Beat {idx} healed after Vision flags: {flags}")
                except Exception as exc:
                    warnings.append(f"Beat {idx} Vision heal skipped: {exc}")
            else:
                entry["passed"] = False
                entry["errors"].append(f"Vision check failed: {flags}")
                errors.append(f"Beat {idx} failed Vision QA: {flags}")

    return {
        "stage": "image_qa",
        "passed": len(errors) == 0,
        "retries_used": retries_used,
        "beats": beat_results,
        "errors": errors,
        "warnings": warnings,
    }
