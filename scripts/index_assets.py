"""Index all CC0 .glb/.gltf models in assets/packs/ into assets/catalog.json.

Computes real-world dimensions [width_x, depth_y, height_z] in pure Python by
parsing glTF/GLB JSON accessor POSITION bounds (mapped from glTF Y-up to Blender
Z-up), taking seconds for 1,500+ models without booting Blender.

Usage:
    python scripts/index_assets.py
"""
import json
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "assets" / "packs"
CATALOG_OUT = ROOT / "assets" / "catalog.json"
SUMMARY_OUT = ROOT / "assets" / "CATALOG_SUMMARY.md"


def read_gltf_json(path: Path):
    ext = path.suffix.lower()
    if ext == ".gltf":
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    if ext == ".glb":
        with open(path, "rb") as f:
            header = f.read(12)
            if len(header) < 12:
                return None
            magic, _ver, _length = struct.unpack("<4sII", header)
            if magic != b"glTF":
                return None
            chunk_hdr = f.read(8)
            if len(chunk_hdr) < 8:
                return None
            chunk_len, chunk_type = struct.unpack("<II", chunk_hdr)
            if chunk_type != 0x4E4F534A:  # JSON
                return None
            raw = f.read(chunk_len)
            return json.loads(raw.decode("utf-8", errors="ignore"))
    return None


def compute_bounds_m(gltf):
    """Return [width_x, depth_y, height_z] in Blender Z-up meters, or None."""
    if not isinstance(gltf, dict):
        return None
    meshes = gltf.get("meshes") or []
    accessors = gltf.get("accessors") or []
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    found = False
    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            pos_idx = (prim.get("attributes") or {}).get("POSITION")
            if pos_idx is None or pos_idx >= len(accessors):
                continue
            acc = accessors[pos_idx]
            mn, mx = acc.get("min"), acc.get("max")
            if mn and mx and len(mn) >= 3 and len(mx) >= 3:
                for i in range(3):
                    lo[i] = min(lo[i], float(mn[i]))
                    hi[i] = max(hi[i], float(mx[i]))
                found = True
    if not found:
        return None
    # glTF is Y-up (X=width, Y=height, Z=depth) -> Blender Z-up [width_x, depth_y, height_z]
    dx = round(max(0.0, hi[0] - lo[0]), 3)
    dy = round(max(0.0, hi[2] - lo[2]), 3)
    dz = round(max(0.0, hi[1] - lo[1]), 3)
    return [dx, dy, dz]


PACK_SYNONYMS = {
    "kenney_industrial": ["factory", "warehouse", "plant"],
    "kenney_suburban": ["house", "home", "suburb"],
    "kenney_commercial": ["shop", "store", "office"],
    "kenney_cars": ["car", "vehicle", "auto"],
    "kenney_characters": ["person", "human", "figure"],
    "kaykit_adventurers": ["character", "hero", "person"],
}


def tokenize(text):
    # Split camelCase, underscores, hyphens, spaces, digits
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    s = re.sub(r"[^a-zA-Z0-9]+", " ", s).lower()
    return [t for t in s.split() if len(t) >= 2 or t.isdigit()]


def main():
    entries = []
    seen_ids = {}
    pack_entries = defaultdict(list)

    for pack_dir in sorted(PACKS_DIR.iterdir()):
        if not pack_dir.is_dir() or pack_dir.name == "hdri":
            continue
        pack = pack_dir.name
        model_files = sorted(
            p for p in pack_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in {".glb", ".gltf"}
        )
        for p in model_files:
            rel_path = p.relative_to(ROOT).as_posix()
            stem = re.sub(r"[^a-zA-Z0-9]+", "_", p.stem).strip("_").lower()
            base_id = f"{pack}__{stem}"
            if base_id in seen_ids:
                seen_ids[base_id] += 1
                asset_id = f"{base_id}_{seen_ids[base_id]}"
            else:
                seen_ids[base_id] = 1
                asset_id = base_id

            try:
                gltf = read_gltf_json(p)
                size_m = compute_bounds_m(gltf)
            except Exception:
                size_m = None

            rel_sub = p.relative_to(pack_dir).with_suffix("").as_posix()
            tags = sorted(set(tokenize(pack) + tokenize(rel_sub) + PACK_SYNONYMS.get(pack, [])))
            item = {
                "id": asset_id,
                "pack": pack,
                "path": rel_path,
                "size_m": size_m,
                "tags": tags,
                "license": "CC0",
            }
            entries.append(item)
            pack_entries[pack].append(item)

    CATALOG_OUT.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_OUT.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")

    # Build compact CATALOG_SUMMARY.md
    lines = [
        "# CC0 Asset Library Summary",
        "",
        "Query models via `python scripts/find_asset.py <keywords>` (never open `assets/catalog.json` directly).",
        "",
        "| Pack | Models | Size (MB) | Example IDs |",
        "| :--- | ---: | ---: | :--- |",
    ]
    total_models = 0
    total_mb = 0.0
    for pack in sorted(pack_entries.keys()):
        items = pack_entries[pack]
        pdir = PACKS_DIR / pack
        mb = sum(f.stat().st_size for f in pdir.rglob("*") if f.is_file()) / (1024 * 1024)
        total_models += len(items)
        total_mb += mb
        examples = ", ".join(f"`{it['id']}`" for it in items[:5])
        lines.append(f"| `{pack}` | {len(items)} | {mb:.1f} | {examples} |")

    # Include HDRIs row if present
    hdri_dir = PACKS_DIR / "hdri"
    if hdri_dir.exists():
        hdris = sorted(p.name for p in hdri_dir.glob("*.hdr"))
        h_mb = sum(f.stat().st_size for f in hdri_dir.rglob("*") if f.is_file()) / (1024 * 1024)
        total_mb += h_mb
        lines.append(f"| `hdri` | {len(hdris)} | {h_mb:.1f} | " + ", ".join(f"`{h}`" for h in hdris) + " |")

    lines.append(f"| **Total** | **{total_models} models** | **{total_mb:.1f}** | CC0 |")
    SUMMARY_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"INDEX_OK: {total_models} models across {len(pack_entries)} packs ({total_mb:.1f} MB) -> {CATALOG_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
