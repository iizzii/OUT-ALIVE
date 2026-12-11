"""Render a labelled atlas of every bespoke cutout sprite (runs on GitHub Actions; no local execution needed).

    python scripts/sprite_atlas.py --out output/sprite_atlas.jpg

Each tile shows the sprite on the dark documentary background it is used on, its id, pixel size, opaque-area %,
and whether stage.html draws it as a PNG or replaces it with the articulated puppet rig (PUPPET).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from src.qa.image_qa import inspect_cutout_png  # noqa: E402
from src.rescue.config import CORE_CUTOUT_IDS, CUTOUTS_DIR, PUPPET_ARCHETYPES  # noqa: E402
from src.rescue.cutout_factory import CUTOUT_CATALOG  # noqa: E402

CELL_W, CELL_H, COLS, PAD = 230, 250, 8, 10
BG = (16, 24, 34)


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "output" / "sprite_atlas.jpg")
    args = ap.parse_args()
    category = {aid: cat for cat, items in CUTOUT_CATALOG.items() for aid in items}
    ids = sorted(CORE_CUTOUT_IDS, key=lambda a: (category.get(a, "zz"), a))
    rows = (len(ids) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * (CELL_W + PAD) + PAD, rows * (CELL_H + PAD) + PAD + 60), (6, 9, 13))
    draw = ImageDraw.Draw(sheet)
    f_title, f_id, f_meta = _font(26), _font(15), _font(12)
    draw.text((PAD, 16), f"OUT ALIVE sprite atlas - {len(ids)} cutouts (PUPPET = drawn by the jointed rig)", fill=(245, 166, 35), font=f_title)
    report: list[dict] = []
    for i, aid in enumerate(ids):
        r, c = divmod(i, COLS)
        x0, y0 = PAD + c * (CELL_W + PAD), 60 + PAD + r * (CELL_H + PAD)
        draw.rectangle([x0, y0, x0 + CELL_W, y0 + CELL_H], fill=BG)
        path = CUTOUTS_DIR / f"{aid}.png"
        qa = inspect_cutout_png(path, require_clean_border=True) if path.is_file() else {"passed": False, "errors": ["missing"], "metrics": {}}
        m = qa.get("metrics") or {}
        if path.is_file():
            with Image.open(path) as im:
                im = im.convert("RGBA")
                bbox = im.getbbox() or (0, 0, im.width, im.height)
                im = im.crop(bbox)
                scale = min((CELL_W - 20) / im.width, (CELL_H - 70) / im.height)
                im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.Resampling.LANCZOS)
                sheet.paste(im, (x0 + (CELL_W - im.width) // 2, y0 + 10 + (CELL_H - 70 - im.height) // 2), im)
        tag = "PUPPET" if aid in PUPPET_ARCHETYPES else "PNG"
        ok = qa.get("passed")
        draw.text((x0 + 8, y0 + CELL_H - 54), aid, fill=(255, 255, 255), font=f_id)
        opaque = 100.0 * (1.0 - float(m.get("transparent_ratio", 1.0) or 1.0))
        draw.text((x0 + 8, y0 + CELL_H - 34), f"{m.get('width', '?')}x{m.get('height', '?')}  opaque {opaque:.0f}%",
                  fill=(170, 190, 210), font=f_meta)
        draw.text((x0 + 8, y0 + CELL_H - 18), f"{tag}  {category.get(aid, '?')}", fill=(120, 200, 255) if tag == "PNG" else (255, 190, 90), font=f_meta)
        draw.rectangle([x0 + CELL_W - 18, y0 + 6, x0 + CELL_W - 6, y0 + 18], fill=(60, 200, 110) if ok else (230, 60, 60))
        report.append({"id": aid, "render": tag, "category": category.get(aid), "qa_passed": bool(ok),
                       "errors": qa.get("errors", []), "width": m.get("width"), "height": m.get("height"),
                       "opaque_pct": round(opaque, 1)})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.out, format="JPEG", quality=88)
    args.out.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    bad = [r["id"] for r in report if not r["qa_passed"]]
    print(f"sprite atlas -> {args.out} ({len(report)} sprites, {len(bad)} failing QA: {bad})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
