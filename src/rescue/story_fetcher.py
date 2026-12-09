"""Wikipedia & Wikimedia Commons verified Crisis Rescue story and CC-photo fetcher."""

from __future__ import annotations

import html
import io
import json
import random
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from PIL import Image

from src.rescue.config import POSTED_PATH, SEEDS_PATH, WIKI_USER_AGENT

WIKI_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

_HEADERS = {"User-Agent": WIKI_USER_AGENT, "Accept": "application/json"}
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
    if not file_titles:
        return []
    # Query en.wikipedia first (handles both local & Commons files via InstantCommons)
    titles_str = "|".join(file_titles[:15])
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


def _fetch_safe_photo(page: dict[str, Any], work_dir: Path) -> tuple[str | None, str, str, str]:
    """Find and download the best CC0/PD/CC-BY/CC-BY-SA photo (>= 500px wide) to work/real_photo.jpg."""
    candidates: list[str] = []
    page_img = str(page.get("pageimage") or "").strip()
    if page_img:
        ft = page_img if page_img.lower().startswith("file:") else f"File:{page_img}"
        if _candidate_image_ok_name(ft):
            candidates.append(ft)

    for img in page.get("images") or []:
        ft = str(img.get("title") or "").strip()
        if ft and ft not in candidates and _candidate_image_ok_name(ft):
            candidates.append(ft)

    if not candidates:
        print("[story_fetcher] No photographic candidate filenames found on Wikipedia page -> dossier fallback.")
        return None, "", "", ""

    infos = _query_image_metadata(candidates)
    best: dict[str, Any] | None = None
    best_score = -1.0
    best_license = ""

    for info in infos:
        mime = str(info.get("mime") or "").lower()
        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        if mime not in _ALLOWED_MIMES or width < _MIN_PHOTO_WIDTH or height < 300:
            continue
        meta = info.get("extmetadata") or {}
        ok, lic_label = _is_acceptable_license(meta)
        if not ok:
            continue
        # Score: prefer pageimage, JPEG, and clean horizontal/square documentary framing
        aspect = width / max(height, 1)
        if aspect > 3.2 or aspect < 0.35:
            continue
        score = min(width, 2000) / 1000.0
        if page_img and page_img.lower() in str(info.get("title") or "").lower():
            score += 2.0
        if mime == "image/jpeg":
            score += 0.5
        if score > best_score:
            best_score = score
            best = info
            best_license = lic_label

    if best is None:
        print("[story_fetcher] No Commons photo passed CC/PD + resolution checks -> dossier fallback.")
        return None, "", "", ""

    url = str(best["url"])
    meta = best.get("extmetadata") or {}
    artist = _strip_html((meta.get("Artist") or {}).get("value") or "")
    if len(artist) > 60:
        artist = artist[:57].rstrip() + "..."
    credit = f"Photo: {artist} ({best_license}, Wikimedia Commons)" if artist else f"Photo: Wikimedia Commons ({best_license})"

    try:
        resp = requests.get(url, headers=_HEADERS, timeout=30)
        resp.raise_for_status()
        with Image.open(io.BytesIO(resp.content)) as im:
            im_rgb = im.convert("RGB")
            if im_rgb.width < _MIN_PHOTO_WIDTH:
                return None, "", "", ""
            out_path = work_dir / "real_photo.jpg"
            work_dir.mkdir(parents=True, exist_ok=True)
            im_rgb.save(out_path, format="JPEG", quality=92)
        print(f"[story_fetcher] Downloaded CC photo ({best['width']}x{best['height']}, {best_license}) -> {out_path}")
        return str(out_path), credit, best_license, url
    except Exception as exc:
        print(f"[story_fetcher] Failed to download/decode Commons photo ({url}): {exc} -> dossier fallback.")
        return None, "", "", ""


def fetch_rescue_story(
    *,
    work_dir: Path,
    topic: str | None = None,
    seeds_path: Path = SEEDS_PATH,
    posted_path: Path = POSTED_PATH,
) -> RescueStory:
    """Fetch one verified, unposted real-life crisis rescue story from Wikipedia + optional CC photo."""
    posted_ids = load_posted_ids(posted_path)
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
