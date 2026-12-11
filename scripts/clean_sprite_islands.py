"""Remove stray specks / corner watermarks (e.g. a small sparkle glyph) from the bespoke cutout PNGs.

Runs on GitHub Actions (sprite_cleanup.yml). A connected alpha island is erased when it is tiny compared with the
main artwork (< 2.5% of the largest island) AND sits outside the main artwork's bounding box or in a corner zone.
Multi-part sprites (bird flocks, rebar, crowds) keep every sizeable part.

    python scripts/clean_sprite_islands.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.rescue.config import CORE_CUTOUT_IDS, CUTOUTS_DIR  # noqa: E402

ALPHA_MIN = 16
REL_AREA_MAX = 0.025
CORNER_FRAC = 0.2


def label_islands(mask: np.ndarray) -> tuple[np.ndarray, list[dict]]:
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    islands: list[dict] = []
    cur = 0
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist(), strict=True):
        if labels[y0, x0]:
            continue
        cur += 1
        q = deque([(y0, x0)])
        labels[y0, x0] = cur
        area, minx, maxx, miny, maxy = 0, x0, x0, y0, y0
        while q:
            y, x = q.popleft()
            area += 1
            minx, maxx, miny, maxy = min(minx, x), max(maxx, x), min(miny, y), max(maxy, y)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = cur
                        q.append((ny, nx))
        islands.append({"id": cur, "area": area, "bbox": (minx, miny, maxx, maxy)})
    return labels, islands


def clean(path: Path, dry_run: bool) -> dict:
    with Image.open(path) as im:
        rgba = np.array(im.convert("RGBA"))
    h, w = rgba.shape[:2]
    labels, islands = label_islands(rgba[:, :, 3] >= ALPHA_MIN)
    if len(islands) < 2:
        return {"id": path.stem, "removed": 0}
    main = max(islands, key=lambda i: i["area"])
    mx0, my0, mx1, my1 = main["bbox"]
    removed = []
    for isl in islands:
        if isl is main or isl["area"] >= REL_AREA_MAX * main["area"]:
            continue
        x0, y0, x1, y1 = isl["bbox"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        outside = cx < mx0 or cx > mx1 or cy < my0 or cy > my1
        corner = (cx > w * (1 - CORNER_FRAC) or cx < w * CORNER_FRAC) and (cy > h * (1 - CORNER_FRAC) or cy < h * CORNER_FRAC)
        if outside or corner:
            removed.append(isl)
    if removed and not dry_run:
        for isl in removed:
            rgba[labels == isl["id"], 3] = 0
        Image.fromarray(rgba, mode="RGBA").save(path, format="PNG", optimize=True)
    return {"id": path.stem, "removed": len(removed), "areas": [i["area"] for i in removed]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    results = [clean(CUTOUTS_DIR / f"{aid}.png", args.dry_run) for aid in CORE_CUTOUT_IDS if (CUTOUTS_DIR / f"{aid}.png").is_file()]
    touched = [r for r in results if r["removed"]]
    print(json.dumps({"sprites": len(results), "cleaned": touched}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
