"""Search assets/catalog.json without loading the whole file into LLM context.

Usage:
    python scripts/find_asset.py <keyword1> [keyword2 ...] [--pack <pack>] [--limit 15]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "assets" / "catalog.json"


def main():
    ap = argparse.ArgumentParser(description="Search local CC0 3D asset catalog.")
    ap.add_argument("keywords", nargs="+", help="Search keywords")
    ap.add_argument("--pack", default=None, help="Filter by pack name (exact or substring)")
    ap.add_argument("--limit", type=int, default=15, help="Max results to print")
    args = ap.parse_args()

    if not CATALOG_PATH.exists():
        print("Catalog not found. Run: python scripts/index_assets.py", file=sys.stderr)
        return 1

    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    kws = [k.lower() for k in args.keywords]
    pack_flt = args.pack.lower() if args.pack else None

    scored = []
    for item in catalog:
        if pack_flt and pack_flt not in item["pack"].lower():
            continue
        tags = item.get("tags", [])
        hay = f"{item['id']} {' '.join(tags)}".lower()
        if not all(k in hay for k in kws):
            continue
        # Prefer exact tag hits and shorter IDs
        exact_hits = sum(1 for k in kws if k in tags)
        scored.append((-exact_hits, len(item["id"]), item))

    scored.sort(key=lambda x: (x[0], x[1], x[2]["id"]))
    if not scored:
        print(f"No matches for: {' '.join(args.keywords)}")
        return 0

    for _, _, it in scored[: args.limit]:
        sz = it.get("size_m")
        sz_s = f"{sz[0]:.2f}x{sz[1]:.2f}x{sz[2]:.2f} m" if sz else "unknown"
        print(f"{it['id']} | {sz_s} | {it['path']}")
    if len(scored) > args.limit:
        print(f"... ({len(scored) - args.limit} more; pass --limit or add keywords)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
