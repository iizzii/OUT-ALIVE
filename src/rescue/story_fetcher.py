"""Wikipedia & Wikimedia Commons verified Crisis Rescue story and CC-photo fetcher."""

from __future__ import annotations

import html
import io
import json
import random
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from PIL import Image

from src.rescue.config import DATA_DIR, POSTED_PATH, SEEDS_PATH, WIKI_USER_AGENT

STORY_CACHE_DIR = DATA_DIR / "story_cache"

WIKI_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

_HEADERS = {"User-Agent": WIKI_USER_AGENT, "Accept": "application/json"}
_IMG_HEADERS = {"User-Agent": WIKI_USER_AGENT, "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*;q=0.8"}
_THUMB_WIDTH = 1600
_MAX_PHOTO_TRIES = 6
_BAD_IMAGE_PATTERNS = (
    "flag_of",
    "flag of",
    "map",
    "location",
    "locator",
    "coat_of_arms",
    "emblem",
    "logo",
    "icon",
    "symbol",
    "commons-logo",
    "wikisource",
    "wikinews",
    "ambox",
    "question_book",
    "edit-clear",
    "crystal_clear",
    "diagram",
    "chart",
    "route",
    "plan",
    "seal_of",
    "insignia",
)
_ALLOWED_MIMES = {"image/jpeg", "image/png", "image/webp"}
_MIN_PHOTO_WIDTH = 500


@dataclass
class RescueStory:
    story_id: str
    page_id: int
    slug: str
    title: str
    wikipedia_url: str
    extract: str
    real_photo_path: str | None = None
    photo_credit: str = ""
    photo_license: str = ""
    photo_url: str = ""
    recommended_assets: list[str] = field(default_factory=list)
    world_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    return s[:80] or "rescue_story"


def _strip_html(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", str(raw or ""))
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()


def load_posted_ids(posted_path: Path = POSTED_PATH) -> set[str]:
    """Load all previously published story_ids, page_ids, and slugs."""
    if not posted_path.exists():
        return set()
    try:
        data = json.loads(posted_path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    ids: set[str] = set()
    entries = data.get("posted", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for item in entries:
        if isinstance(item, str):
            ids.add(item.strip().lower())
        elif isinstance(item, dict):
            for k in ("story_id", "slug", "page_id", "title"):
                v = item.get(k)
                if v is not None and str(v).strip():
                    ids.add(str(v).strip().lower())
    return ids


def _parse_topic_arg(topic: str) -> str:
    raw = topic.strip()
    if raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        path = parsed.path.strip("/")
        if "/wiki/" in parsed.path:
            title = parsed.path.split("/wiki/", 1)[1]
        else:
            title = path.rsplit("/", 1)[-1]
        return unquote(title).replace("_", " ").strip()
    return raw


def _cache_key(title: str) -> str:
    return _slugify(_parse_topic_arg(title))


def load_cached_story(title: str, work_dir: Path, cache_dir: Path | None = None) -> RescueStory | None:
    """Story source bundle pre-fetched into the repo (data/story_cache/<slug>/): extract, metadata + CC photo.

    Renders stay reproducible and never depend on Wikipedia / Wikimedia being reachable (or rate limiting).
    """
    root = cache_dir or STORY_CACHE_DIR
    d = root / _cache_key(title)
    meta_p = d / "story.json"
    if not meta_p.is_file():
        return None
    try:
        data = json.loads(meta_p.read_text(encoding="utf-8"))
        story = RescueStory(**{k: v for k, v in data.items() if k in RescueStory.__dataclass_fields__})
    except Exception as exc:
        print(f"[story_fetcher] story cache unreadable for '{title}': {exc}")
        return None
    photo = d / "photo.jpg"
    story.real_photo_path = None
    if photo.is_file():
        work_dir.mkdir(parents=True, exist_ok=True)
        dst = work_dir / "real_photo.jpg"
        dst.write_bytes(photo.read_bytes())
        story.real_photo_path = str(dst)
    return story


def save_story_cache(title: str, story: RescueStory, cache_dir: Path | None = None) -> Path | None:
    """Persist a fetched story into the repo cache (enabled with STORY_CACHE_WRITE=1, e.g. by prefetch_stories.yml)."""
    import os

    if os.environ.get("STORY_CACHE_WRITE", "").strip() != "1":
        return None
    root = cache_dir or STORY_CACHE_DIR
    d = root / _cache_key(title)
    d.mkdir(parents=True, exist_ok=True)
    meta = story.to_dict()
    meta["real_photo_path"] = None
    (d / "story.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if story.real_photo_path and Path(story.real_photo_path).is_file():
        with Image.open(story.real_photo_path) as im:
            im = im.convert("RGB")
            if im.width > 1280:
                im = im.resize((1280, int(im.height * 1280 / im.width)), Image.Resampling.LANCZOS)
            im.save(d / "photo.jpg", format="JPEG", quality=86)
    print(f"[story_fetcher] cached story bundle -> {d}")
    return d


def _wiki_get(api_url: str, params: dict[str, Any], timeout: int = 25) -> dict[str, Any]:
    full_params = {"format": "json", "formatversion": "2", **params}
    resp = requests.get(api_url, params=full_params, headers=_HEADERS, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def _fetch_page_details(title: str) -> dict[str, Any] | None:
    data = _wiki_get(
        WIKI_API,
        {
            "action": "query",
            "redirects": "1",
            "titles": title,
            "prop": "extracts|pageimages|info|images",
            "explaintext": "1",
            "exchars": "6000",
            "inprop": "url",
            "piprop": "original|name",
            "imlimit": "20",
        },
    )
    pages = (data.get("query") or {}).get("pages") or []
    if not pages:
        return None
    page = pages[0]
    if page.get("missing") or not page.get("pageid"):
        return None
    extract = str(page.get("extract") or "").strip()
    if len(extract) < 400:
        return None
    return page


def _search_wikipedia_candidates(query: str, limit: int = 12) -> list[str]:
    data = _wiki_get(
        WIKI_API,
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": str(limit),
            "srnamespace": "0",
        },
    )
    hits = (data.get("query") or {}).get("search") or []
    return [str(h.get("title") or "").strip() for h in hits if h.get("title")]


def _is_acceptable_license(meta: dict[str, Any]) -> tuple[bool, str]:
    non_free = str((meta.get("NonFree") or {}).get("value") or "").strip().lower()
    if non_free in ("true", "1", "yes"):
        return False, ""
    lic_short = _strip_html((meta.get("LicenseShortName") or {}).get("value") or "")
    usage = _strip_html((meta.get("UsageTerms") or {}).get("value") or "")
    combined = f"{lic_short} {usage}".upper()
    if not combined.strip():
        return False, ""
    # Reject Fair Use, NonCommercial (NC), NoDerivatives (ND), Copyrighted
    if any(bad in combined for bad in ("FAIR USE", "NON-FREE", "COPYRIGHTED", "ALL RIGHTS RESERVED")):
        return False, ""
    if re.search(r"\bNC\b|-NC\b|NONCOMMERCIAL|NON-COMMERCIAL|\bND\b|-ND\b", combined):
        return False, ""
    if any(ok in combined for ok in ("PUBLIC DOMAIN", "PD-", "PD ", "CC0", "CC-ZERO", "CC BY-SA", "CC-BY-SA", "CC BY ", "CC-BY ", "CC BY-", "CC-BY-")):
        return True, lic_short or usage[:40]
    if combined.strip() in ("PD", "CC BY", "CC-BY"):
        return True, lic_short or usage[:40]
    return False, ""


def _candidate_image_ok_name(file_title: str) -> bool:
    low = file_title.lower()
    if not any(low.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
        return False
    return not any(bad in low for bad in _BAD_IMAGE_PATTERNS)


def _query_image_metadata(file_titles: list[str]) -> list[dict[str, Any]]:
    """imageinfo (+ a 1600px thumbnail URL, far less rate-limited than originals) for up to 20 files."""
    if not file_titles:
        return []
    titles_str = "|".join(file_titles[:20])
    results: list[dict[str, Any]] = []
    for api_url in (WIKI_API, COMMONS_API):
        try:
            data = _wiki_get(
                api_url,
                {
                    "action": "query",
                    "titles": titles_str,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime|extmetadata",
                    "iiurlwidth": str(_THUMB_WIDTH),
                },
            )
            pages = (data.get("query") or {}).get("pages") or []
            for p in pages:
                infos = p.get("imageinfo") or []
                if not infos:
                    continue
                ii = infos[0]
                if ii.get("url"):
                    results.append({"title": p.get("title", ""), **ii})
            if results:
                break
        except Exception as exc:
            print(f"[story_fetcher] imageinfo query warning ({api_url}): {exc}")
    return results


def _search_commons_files(query: str, limit: int = 12) -> list[str]:
    """Fallback: search Wikimedia Commons File: namespace by article title for real photographs."""
    try:
        data = _wiki_get(
            COMMONS_API,
            {"action": "query", "list": "search", "srsearch": f"{query} filetype:bitmap", "srnamespace": "6",
             "srlimit": str(limit)},
        )
    except Exception as exc:
        print(f"[story_fetcher] Commons search warning: {exc}")
        return []
    hits = (data.get("query") or {}).get("search") or []
    return [str(h.get("title") or "") for h in hits if _candidate_image_ok_name(str(h.get("title") or ""))]


def _rank_photo_infos(infos: list[dict[str, Any]], page_img: str) -> list[tuple[float, dict[str, Any], str]]:
    ranked: list[tuple[float, dict[str, Any], str]] = []
    for info in infos:
        mime = str(info.get("mime") or "").lower()
        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        if mime not in _ALLOWED_MIMES or width < _MIN_PHOTO_WIDTH or height < 300:
            continue
        ok, lic_label = _is_acceptable_license(info.get("extmetadata") or {})
        if not ok:
            continue
        aspect = width / max(height, 1)
        if aspect > 3.2 or aspect < 0.35:
            continue
        # Prefer the article lead image, JPEG photographs and documentary landscape framing
        score = min(width, 2000) / 1000.0
        if page_img and page_img.lower().replace("_", " ") in str(info.get("title") or "").lower().replace("_", " "):
            score += 2.0
        if mime == "image/jpeg":
            score += 0.5
        if 1.1 <= aspect <= 1.9:
            score += 0.4
        ranked.append((score, info, lic_label))
    ranked.sort(key=lambda r: r[0], reverse=True)
    return ranked


def _download_image_bytes(urls: list[str]) -> bytes | None:
    """GET the first URL that works; 429/5xx are retried with exponential backoff (honours Retry-After)."""
    for url in [u for u in urls if u]:
        for attempt in range(4):
            try:
                resp = requests.get(url, headers=_IMG_HEADERS, timeout=30)
            except Exception as exc:
                print(f"[story_fetcher] photo GET error ({exc.__class__.__name__}) attempt {attempt + 1}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code == 200 and resp.content:
                return resp.content
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After", "")
                wait = float(retry_after) if retry_after.isdigit() else 2.0 * (2 ** attempt)
                print(f"[story_fetcher] photo HTTP {resp.status_code}; backing off {min(wait, 20):.0f}s")
                time.sleep(min(wait, 20.0))
                continue
            print(f"[story_fetcher] photo HTTP {resp.status_code} for {url[:90]} -> next candidate URL")
            break
    return None


def _save_photo(raw: bytes, work_dir: Path) -> Path | None:
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im_rgb = im.convert("RGB")
            if im_rgb.width < _MIN_PHOTO_WIDTH:
                return None
            out_path = work_dir / "real_photo.jpg"
            work_dir.mkdir(parents=True, exist_ok=True)
            im_rgb.save(out_path, format="JPEG", quality=92)
            return out_path
    except Exception as exc:
        print(f"[story_fetcher] photo decode failed: {exc}")
        return None


def _fetch_safe_photo(page: dict[str, Any], work_dir: Path) -> tuple[str | None, str, str, str]:
    """Download the best CC0/PD/CC-BY/CC-BY-SA photo to work/real_photo.jpg.

    Order: article lead image -> next page images -> Wikimedia Commons search by article title.
    Each ranked candidate is tried thumbnail-first (1600px) with 429 backoff before moving on, so a single
    rate-limited original never drops the episode to the typographic fallback card.
    """
    page_img = str(page.get("pageimage") or "").strip()
    candidates: list[str] = []
    if page_img:
        ft = page_img if page_img.lower().startswith("file:") else f"File:{page_img}"
        if _candidate_image_ok_name(ft):
            candidates.append(ft)
    for img in page.get("images") or []:
        ft = str(img.get("title") or "").strip()
        if ft and ft not in candidates and _candidate_image_ok_name(ft):
            candidates.append(ft)

    tried: set[str] = set()
    for source in ("page", "commons_search"):
        if source == "commons_search":
            title = str(page.get("title") or "").strip()
            candidates = [c for c in _search_commons_files(title) if c not in tried] if title else []
        if not candidates:
            continue
        ranked = _rank_photo_infos(_query_image_metadata(candidates), page_img)
        for _score, info, lic_label in ranked[:_MAX_PHOTO_TRIES]:
            tried.add(str(info.get("title") or ""))
            raw = _download_image_bytes([str(info.get("thumburl") or ""), str(info.get("url") or "")])
            if raw is None:
                continue
            out_path = _save_photo(raw, work_dir)
            if out_path is None:
                continue
            meta = info.get("extmetadata") or {}
            artist = _strip_html((meta.get("Artist") or {}).get("value") or "")
            if len(artist) > 60:
                artist = artist[:57].rstrip() + "..."
            credit = (f"Photo: {artist} ({lic_label}, Wikimedia Commons)" if artist
                      else f"Photo: Wikimedia Commons ({lic_label})")
            print(f"[story_fetcher] Downloaded CC photo via {source} ({info.get('title')}, {lic_label}) -> {out_path}")
            return str(out_path), credit, lic_label, str(info.get("url") or "")
        print(f"[story_fetcher] No usable photo from {source} candidates ({len(ranked)} licensed).")

    print("[story_fetcher] Zero valid CC/PD photographs -> clean typographic documentary card.")
    return None, "", "", ""


def fetch_rescue_story(
    *,
    work_dir: Path,
    topic: str | None = None,
    seeds_path: Path = SEEDS_PATH,
    posted_path: Path = POSTED_PATH,
    extra_exclude: set[str] | None = None,
) -> RescueStory:
    """Fetch one verified, unposted real-life crisis rescue story from Wikipedia + optional CC photo."""
    posted_ids = load_posted_ids(posted_path) | {str(x).lower() for x in (extra_exclude or set())}
    candidates: list[tuple[str, list[str], str]] = []
    search_queries: list[str] = []

    if topic and topic.strip():
        candidates.append((_parse_topic_arg(topic), [], ""))
    else:
        if not seeds_path.exists():
            raise FileNotFoundError(f"Rescue seeds file not found: {seeds_path}")
        seed_cfg = json.loads(seeds_path.read_text(encoding="utf-8"))
        raw_seeds = seed_cfg.get("seeds") or []
        priority_entries: list[tuple[str, list[str], str]] = []
        other_entries: list[tuple[str, list[str], str]] = []
        for entry in raw_seeds:
            if isinstance(entry, dict) and str(entry.get("title") or "").strip():
                rec = [str(a).strip() for a in (entry.get("recommended_assets") or []) if str(a).strip()]
                priority_entries.append((str(entry["title"]).strip(), rec, str(entry.get("theme") or "")))
            elif isinstance(entry, str) and entry.strip():
                other_entries.append((entry.strip(), [], ""))
        random.shuffle(other_entries)
        candidates.extend(priority_entries)
        candidates.extend(other_entries)

        # Auto-expand via Wikipedia Search API if seeds are exhausted
        search_queries = list(seed_cfg.get("search_queries") or [])
        random.shuffle(search_queries)

    tried: set[str] = set()

    def _try_title(
        title: str,
        *,
        allow_posted: bool = False,
        recommended_assets: list[str] | None = None,
        world_hint: str = "",
    ) -> RescueStory | None:
        key = title.lower()
        if key in tried:
            return None
        tried.add(key)
        cached = load_cached_story(title, work_dir)
        if cached is not None:
            if not allow_posted and any(
                k in posted_ids for k in (cached.story_id.lower(), str(cached.page_id), cached.slug.lower(), cached.title.lower())
            ):
                return None
            cached.recommended_assets = list(recommended_assets or cached.recommended_assets)
            cached.world_hint = str(world_hint or cached.world_hint)
            work_dir.mkdir(parents=True, exist_ok=True)
            (work_dir / "story_source.json").write_text(
                json.dumps(cached.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            print(f"[story_fetcher] Using repo story cache for '{cached.title}' (photo={'yes' if cached.real_photo_path else 'no'})")
            return cached
        try:
            page = _fetch_page_details(title)
        except Exception as exc:
            print(f"[story_fetcher] Wikipedia fetch failed for '{title}': {exc}")
            return None
        if page is None:
            return None
        page_id = int(page["pageid"])
        canon_title = str(page.get("title") or title).strip()
        slug = _slugify(canon_title)
        story_id = f"wiki_{page_id}_{slug[:40]}"
        if not allow_posted and any(
            k in posted_ids for k in (story_id.lower(), str(page_id), slug.lower(), canon_title.lower())
        ):
            return None

        wiki_url = str(page.get("fullurl") or f"https://en.wikipedia.org/wiki/{canon_title.replace(' ', '_')}")
        extract = str(page.get("extract") or "").strip()[:6000]
        photo_path, photo_credit, photo_license, photo_url = _fetch_safe_photo(page, work_dir)
        story = RescueStory(
            story_id=story_id,
            page_id=page_id,
            slug=slug,
            title=canon_title,
            wikipedia_url=wiki_url,
            extract=extract,
            real_photo_path=photo_path,
            photo_credit=photo_credit,
            photo_license=photo_license,
            photo_url=photo_url,
            recommended_assets=list(recommended_assets or []),
            world_hint=str(world_hint or ""),
        )
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "story_source.json").write_text(
            json.dumps(story.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        save_story_cache(title, story)
        return story

    # 1. Explicit --topic (allows re-rendering a posted topic for testing if user explicitly asked)
    if topic and topic.strip():
        topic_title = candidates[0][0]
        # Check if topic matches a priority seed to attach its recommended_assets
        rec_for_topic: list[str] = []
        hint_for_topic = ""
        if seeds_path.exists():
            try:
                for entry in json.loads(seeds_path.read_text(encoding="utf-8")).get("seeds") or []:
                    if isinstance(entry, dict) and str(entry.get("title") or "").strip().lower() == topic_title.lower():
                        rec_for_topic = [str(a).strip() for a in (entry.get("recommended_assets") or []) if str(a).strip()]
                        hint_for_topic = str(entry.get("theme") or "")
                        break
            except Exception:
                pass
        story = _try_title(topic_title, allow_posted=True, recommended_assets=rec_for_topic, world_hint=hint_for_topic)
        if story is not None:
            return story
        # Fallback: search Wikipedia for the user's topic string
        for hit in _search_wikipedia_candidates(topic_title, limit=5):
            story = _try_title(hit, allow_posted=True, recommended_assets=rec_for_topic, world_hint=hint_for_topic)
            if story is not None:
                return story
        raise RuntimeError(f"Could not resolve usable Wikipedia article for --topic='{topic}'.")

    # 2. Seed pool (priority curated stories first, then shuffled extended pool)
    for seed_title, rec_assets, theme_hint in candidates:
        story = _try_title(seed_title, recommended_assets=rec_assets, world_hint=theme_hint)
        if story is not None:
            print(f"[story_fetcher] Selected seed story: {story.title} ({story.story_id})")
            return story

    # 3. Auto-expansion via Wikipedia Search API
    print("[story_fetcher] Seed pool exhausted or all posted; expanding via Wikipedia Search API...")
    for query in search_queries:
        try:
            hits = _search_wikipedia_candidates(query, limit=12)
        except Exception as exc:
            print(f"[story_fetcher] Wikipedia search failed for '{query}': {exc}")
            continue
        for hit in hits:
            story = _try_title(hit)
            if story is not None:
                print(f"[story_fetcher] Selected auto-expanded story: {story.title} ({story.story_id})")
                return story

    raise RuntimeError("No unposted Wikipedia rescue story could be fetched from seeds or search expansion.")
