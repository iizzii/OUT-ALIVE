"""Pre-fetch every seed story (Wikipedia extract + licensed Wikimedia photo) into data/story_cache/.

Runs on GitHub Actions (prefetch_stories.yml) and commits the cache, so every later render compiles from files that
already live in the repo - no Wikipedia / Wikimedia dependency or rate limiting at render time.

    STORY_CACHE_WRITE=1 python scripts/prefetch_stories.py [--refresh] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.rescue.config import SEEDS_PATH  # noqa: E402
from src.rescue.story_fetcher import STORY_CACHE_DIR, _cache_key, fetch_rescue_story  # noqa: E402


def seed_titles() -> list[str]:
    cfg = json.loads(SEEDS_PATH.read_text(encoding="utf-8"))
    out: list[str] = []
    for entry in cfg.get("seeds") or []:
        title = entry.get("title") if isinstance(entry, dict) else entry
        if isinstance(title, str) and title.strip():
            out.append(title.strip())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="Re-download stories that are already cached")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    os.environ["STORY_CACHE_WRITE"] = "1"
    titles = seed_titles()
    if args.limit:
        titles = titles[: args.limit]
    ok, skipped, failed = 0, 0, []
    for title in titles:
        d = STORY_CACHE_DIR / _cache_key(title)
        if (d / "story.json").is_file() and not args.refresh:
            skipped += 1
            continue
        if args.refresh and d.is_dir():
            for f in d.iterdir():
                f.unlink()
        with tempfile.TemporaryDirectory() as td:
            empty_posted = Path(td) / "posted.json"
            empty_posted.write_text('{"posted": []}', encoding="utf-8")
            try:
                fetch_rescue_story(work_dir=Path(td) / "work", topic=title, posted_path=empty_posted)
                ok += 1
            except Exception as exc:
                failed.append(f"{title}: {str(exc)[:120]}")
        time.sleep(1.5)
    summary = {"fetched": ok, "already_cached": skipped, "failed": failed,
               "cached_total": len(list(STORY_CACHE_DIR.glob("*/story.json")))}
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
