"""Stage 2: RSS news fetching, lead-image extraction, country/region mapping, local-story filtering, and ranking."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import re
import socket
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlparse

import feedparser
import trafilatura

from src.config import ChannelConfig, load_all_channels
from src.geo.countries import (
    REGION_COLORS as REGION_COLORS,
    infer_region_and_countries,
    is_minor_local_story,
)

if TYPE_CHECKING:
    from src.editions import EditionSpec
    from src.state.store import PublishedHistoryStore

log = logging.getLogger(__name__)

_HIGH_IMPACT_TERMS: tuple[str, ...] = (
    "summit", "treaty", "sanction", "tariff", "ceasefire", "nuclear", "tribunal", "court",
    "un ", "united nations", "nato", "military", "troops", "strike", "drones", "missile",
    "oil", "energy", "billion", "trillion", "economy", "inflation", "central bank", "trade",
    "climate", "general election", "national election", "parliament", "crisis", "emergency",
    "earthquake", "security", "ai ", "chip", "semiconductor", "diplomat", "border", "refugee",
)

_LOW_IMPACT_PENALTY_TERMS: tuple[str, ...] = (
    "on sale", "gift guide", "best deals", "promo code", "discount", "review:", "shopping",
    "time waster", "horoscope", "recipe", "crossword", "podcast:", "opinion:",
)

_META_TAG_RE = re.compile(r"<meta\s+[^>]+>", flags=re.IGNORECASE)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


@dataclass
class SourceRef:
    name: str
    url: str


@dataclass
class ArticleImageCandidate:
    url: str
    alt_text: str = ""
    source_name: str = ""
    tier: int = 1


@dataclass
class NewsStory:
    id: str
    headline: str
    sources: list[SourceRef]
    published_at: datetime
    summary: str
    full_text: str = ""
    low_detail: bool = False
    text_hash: str = ""
    rank_score: float = 0.0
    region: str = "GLOBAL"
    countries: list[str] = field(default_factory=list)
    image_candidates: list[ArticleImageCandidate] = field(default_factory=list)


def infer_region(text: str) -> str:
    """Classify a story headline/summary into an accurate standardized world region."""
    region, _countries = infer_region_and_countries(text)
    return region


def _parse_pub_date(entry: Any) -> datetime:
    for key in ("published", "updated"):
        val = entry.get(key)
        if val:
            try:
                parsed = parsedate_to_datetime(val)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=UTC)
                return parsed.astimezone(UTC)
            except Exception:
                continue
    return datetime.now(UTC)


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u0900-\u097f]{3,}", text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


_IMG_TAG_RE = re.compile(r"<(?:img|source)\s+[^>]+>", flags=re.IGNORECASE)
_JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    flags=re.IGNORECASE | re.DOTALL,
)
_BBC_ICHEF_SMALL_RE = re.compile(
    r"(https://ichef\.bbci\.co\.uk/(?:news|ace/standard|ace/ws)/)(\d{2,3})(/.*)",
    flags=re.IGNORECASE,
)
_SHARE_CARD_URL_RE = re.compile(
    r"(?:overlay-bottom|overlay-top|overlay-align|overlay-base64|overlay-width|"
    r"social[-_]?card|share[-_]?card|brand[-_]?overlay|theguardian-logo|"
    r"logo|favicon|avatar|sprite|icon|placeholder|1x1|pixel\.gif|\.svg(?:\?|$))",
    flags=re.IGNORECASE,
)


def _is_https_url(url: str) -> bool:
    p = urlparse(str(url or "").strip())
    return p.scheme == "https" and bool(p.hostname)


def _upgrade_wire_photo_url(url: str) -> str:
    """Upgrade low-res BBC RSS `ichef.bbci.co.uk/.../240/...` wire thumbnails to crisp 1024px editorial photos."""
    u = str(url or "").strip()
    m = _BBC_ICHEF_SMALL_RE.match(u)
    if m and int(m.group(2)) < 976:
        return f"{m.group(1)}1024{m.group(3)}"
    return u


def _extract_rss_images(entry: Any, source_name: str, fallback_alt: str) -> list[ArticleImageCandidate]:
    """Extract clean Tier 1 editorial lead-photo URLs from RSS media:content, enclosures, and thumbnails."""
    found: list[tuple[int, ArticleImageCandidate]] = []
    seen: set[str] = set()

    def _add(raw_url: str, width_hint: int, alt: str = "") -> None:
        u = _upgrade_wire_photo_url(html.unescape(str(raw_url or "").strip()))
        if not u or u in seen or not _is_https_url(u) or _SHARE_CARD_URL_RE.search(u):
            return
        seen.add(u)
        found.append((width_hint, ArticleImageCandidate(url=u, alt_text=alt or fallback_alt, source_name=source_name, tier=1)))

    for mc in entry.get("media_content") or []:
        if not isinstance(mc, dict):
            continue
        mtype = str(mc.get("type") or "").lower()
        medium = str(mc.get("medium") or "").lower()
        u = str(mc.get("url") or "").strip()
        if mtype.startswith("video/") or medium == "video":
            continue
        if u and (not mtype or mtype.startswith("image/") or medium == "image"):
            try:
                w = int(mc.get("width") or 0)
            except (ValueError, TypeError):
                w = 0
            _add(u, w + 1000, str(mc.get("title") or mc.get("description") or fallback_alt))

    for enc in entry.get("enclosures") or []:
        if not isinstance(enc, dict):
            continue
        etype = str(enc.get("type") or "").lower()
        u = str(enc.get("href") or enc.get("url") or "").strip()
        if u and (etype.startswith("image/") or re.search(r"\.(?:jpe?g|png|webp)(?:\?|$)", u, re.IGNORECASE)):
            _add(u, 900, fallback_alt)

    for mt in entry.get("media_thumbnail") or []:
        if not isinstance(mt, dict):
            continue
        u = str(mt.get("url") or "").strip()
        if u:
            try:
                w = int(mt.get("width") or 0)
            except (ValueError, TypeError):
                w = 0
            _add(u, max(w, 850) if "ichef.bbci.co.uk" in u else w, fallback_alt)

    found.sort(key=lambda item: item[0], reverse=True)
    return [c for _, c in found[:5]]


def _extract_jsonld_images(page_html: str, page_url: str, source_name: str, fallback_alt: str) -> list[tuple[int, ArticleImageCandidate]]:
    """Extract clean, unbranded full-res hero images from Schema.org NewsArticle JSON-LD blocks."""
    out: list[tuple[int, ArticleImageCandidate]] = []
    seen: set[str] = set()

    def _collect(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj[:12]:
                _collect(item)
            return
        if not isinstance(obj, dict):
            return
        raw_img = obj.get("image")
        img_items = raw_img if isinstance(raw_img, list) else [raw_img]
        for entry in img_items:
            u_raw = ""
            w_val = 1200
            if isinstance(entry, str):
                u_raw = entry
            elif isinstance(entry, dict):
                u_raw = str(entry.get("url") or entry.get("contentUrl") or "")
                try:
                    w_val = int(entry.get("width") or 1200)
                except (ValueError, TypeError):
                    w_val = 1200
            if not u_raw:
                continue
            u = _upgrade_wire_photo_url(urljoin(page_url, html.unescape(u_raw.strip())))
            if u and u not in seen and _is_https_url(u) and not _SHARE_CARD_URL_RE.search(u):
                seen.add(u)
                out.append((w_val + 400, ArticleImageCandidate(url=u, alt_text=fallback_alt[:240], source_name=source_name, tier=1)))
        if "@graph" in obj:
            _collect(obj["@graph"])

    for block in _JSONLD_RE.findall(page_html[:220_000])[:6]:
        try:
            _collect(json.loads(block.strip()))
        except Exception:
            continue
    return out


def _extract_article_main_images(
    page_html: str,
    page_url: str,
    source_name: str,
    fallback_alt: str,
) -> list[ArticleImageCandidate]:
    """Extract clean high-res hero photos from Schema.org JSON-LD + `<article>` `<picture><source>` & `<img>` tags."""
    if not page_html:
        return []
    candidates: list[tuple[int, ArticleImageCandidate]] = _extract_jsonld_images(
        page_html, page_url, source_name, fallback_alt
    )
    seen: set[str] = {c.url for _, c in candidates}

    # Narrow to <article> or <main> if present so nav/footer promo images are skipped
    art_m = re.search(r"<article\b[^>]*>(.*?)</article>", page_html[:240_000], flags=re.IGNORECASE | re.DOTALL)
    scope = art_m.group(1) if art_m else page_html[:160_000]

    for tag in _IMG_TAG_RE.findall(scope)[:45]:
        attrs: dict[str, str] = {}
        for k, v1, v2 in _ATTR_RE.findall(tag):
            attrs[k.lower()] = html.unescape(v1 or v2).strip()
        alt = attrs.get("alt") or fallback_alt
        best_url = ""
        best_w = 0

        # Parse srcset first to grab the sharpest editorial resolution (works for both <source> and <img>!)
        srcset = attrs.get("srcset") or attrs.get("data-srcset") or ""
        if srcset:
            for part in srcset.split(","):
                bits = part.strip().split()
                if not bits:
                    continue
                u = _upgrade_wire_photo_url(urljoin(page_url, bits[0]))
                w_val = 0
                if len(bits) >= 2 and bits[1].lower().endswith("w"):
                    try:
                        w_val = int(bits[1][:-1])
                    except ValueError:
                        w_val = 0
                if _is_https_url(u) and not _SHARE_CARD_URL_RE.search(u) and w_val >= best_w:
                    best_w = w_val
                    best_url = u

        if not best_url:
            raw_src = attrs.get("data-src") or attrs.get("src") or ""
            if raw_src:
                u = _upgrade_wire_photo_url(urljoin(page_url, raw_src))
                if _is_https_url(u) and not _SHARE_CARD_URL_RE.search(u):
                    try:
                        best_w = int(attrs.get("width") or 800)
                    except ValueError:
                        best_w = 800
                    best_url = u

        if best_url and best_url not in seen and (best_w == 0 or best_w >= 560):
            seen.add(best_url)
            candidates.append(
                (best_w, ArticleImageCandidate(url=best_url, alt_text=alt[:240], source_name=source_name, tier=1))
            )

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [c for _, c in candidates[:5]]


def _extract_og_image_from_html(page_html: str, page_url: str, source_name: str, fallback_alt: str) -> ArticleImageCandidate | None:
    """Extract `<meta property='og:image'>` as LAST Tier-1 fallback (rejecting branded social-share cards)."""
    if not page_html:
        return None
    meta_vals: dict[str, str] = {}
    for tag in _META_TAG_RE.findall(page_html[:120_000]):
        attrs: dict[str, str] = {}
        for k, v1, v2 in _ATTR_RE.findall(tag):
            attrs[k.lower()] = html.unescape(v1 or v2).strip()
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        val = attrs.get("content") or ""
        if key and val and key not in meta_vals:
            meta_vals[key] = val

    img_url = (
        meta_vals.get("og:image:secure_url")
        or meta_vals.get("og:image")
        or meta_vals.get("twitter:image:src")
        or meta_vals.get("twitter:image")
        or ""
    )
    if not img_url:
        return None
    full_url = urljoin(page_url, img_url)
    if not _is_https_url(full_url) or _SHARE_CARD_URL_RE.search(full_url):
        return None
    alt_text = (
        meta_vals.get("og:image:alt")
        or meta_vals.get("twitter:image:alt")
        or meta_vals.get("og:title")
        or fallback_alt
    )
    return ArticleImageCandidate(url=full_url, alt_text=alt_text[:240], source_name=source_name, tier=1)


def select_diverse_briefing_stories(
    stories: list[NewsStory],
    count: int = 3,
    *,
    history_store: PublishedHistoryStore | None = None,
    channel_id: str = "global",
    edition: str | None = None,
    date_ist: str | None = None,
    skip_local_penalty: bool = False,
) -> list[NewsStory]:
    """Select *count* non-overlapping globally relevant stories across distinct world regions & cross-edition dedupe."""
    eligible: list[NewsStory] = []
    local_fallback: list[NewsStory] = []

    for st in stories:
        if history_store is not None:
            dup = history_store.find_same_day_duplicate(
                channel_id=channel_id,
                story_id=st.id,
                headline=st.headline,
                summary=st.summary,
                date_ist=date_ist,
                exclude_edition=edition,
            )
            if dup is not None:
                log.info(
                    "Skipping same-day duplicate story '%s' (already covered in %s edition)",
                    st.headline[:70],
                    dup.get("edition"),
                )
                continue

        if not skip_local_penalty and is_minor_local_story(st.headline, st.summary, len(st.sources)):
            local_fallback.append(st)
        else:
            eligible.append(st)

    pool = eligible if len(eligible) >= count else [*eligible, *local_fallback]
    if len(pool) <= count:
        return list(pool)

    ranked = sorted(pool, key=lambda s: s.rank_score, reverse=True)
    selected: list[NewsStory] = []
    used_regions: set[str] = set()

    def _overlaps_selected(cand: NewsStory) -> bool:
        cand_toks = _norm_tokens(f"{cand.headline} {cand.summary[:120]}")
        for ex in selected:
            if ex.id == cand.id:
                return True
            ex_toks = _norm_tokens(f"{ex.headline} {ex.summary[:120]}")
            if _jaccard(cand_toks, ex_toks) >= 0.30:
                return True
        return False

    # Pass 1: highest-ranked story from each distinct non-GLOBAL region
    for cand in ranked:
        if len(selected) >= count:
            break
        if _overlaps_selected(cand):
            continue
        if cand.region != "GLOBAL" and cand.region not in used_regions:
            selected.append(cand)
            used_regions.add(cand.region)

    # Pass 2: allow GLOBAL if distinct from chosen regions
    for cand in ranked:
        if len(selected) >= count:
            break
        if _overlaps_selected(cand):
            continue
        if cand.region not in used_regions:
            selected.append(cand)
            used_regions.add(cand.region)

    # Pass 3: fill remaining slots by highest rank_score
    for cand in ranked:
        if len(selected) >= count:
            break
        if _overlaps_selected(cand):
            continue
        selected.append(cand)

    return selected


def fetch_and_rank(
    channel: ChannelConfig,
    hours: int = 24,
    limit: int = 3,
    seen_ids: set[str] | None = None,
    extract_text: bool = True,
    edition: EditionSpec | None = None,
) -> tuple[list[NewsStory], list[str]]:
    """Fetch RSS feeds for `channel` (or edition-specific niche feeds), dedupe, extract clean lead photos, and rank."""
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    seen_ids = seen_ids or set()
    raw_items: list[tuple[str, str, str, str, datetime, list[ArticleImageCandidate]]] = []
    dead_feeds: list[str] = []

    use_edition_feeds = bool(edition and edition.rss_feeds and channel.id == "global")
    feed_list = (
        [(name, url) for name, url in edition.rss_feeds]
        if use_edition_feeds and edition is not None
        else [(f.name, f.url) for f in channel.rss_feeds]
    )
    impact_terms = (
        edition.impact_terms
        if (edition and edition.impact_terms and channel.id == "global")
        else _HIGH_IMPACT_TERMS
    )
    skip_local = bool(edition and edition.skip_local_penalty and channel.id == "global")

    prev_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(12.0)
    try:
        for feed_name, feed_url in feed_list:
            try:
                parsed = feedparser.parse(feed_url)
                if getattr(parsed, "bozo", False) and not parsed.entries:
                    dead_feeds.append(f"{feed_name} ({feed_url})")
                    continue
                if not parsed.entries:
                    dead_feeds.append(f"{feed_name} ({feed_url})")
                    continue
                for entry in parsed.entries[:18]:
                    title = (entry.get("title") or "").strip()
                    link = (entry.get("link") or "").strip()
                    summary = re.sub(r"<[^>]+>", " ", (entry.get("summary") or "")).strip()
                    pub = _parse_pub_date(entry)
                    if title and link and pub >= cutoff:
                        rss_imgs = _extract_rss_images(entry, feed_name, title)
                        raw_items.append((feed_name, title, link, summary, pub, rss_imgs))
            except Exception as exc:
                dead_feeds.append(f"{feed_name} ({feed_url}): {exc}")
    finally:
        socket.setdefaulttimeout(prev_timeout)

    clusters: list[NewsStory] = []
    for src_name, title, link, summary, pub, rss_imgs in raw_items:
        tokens = _norm_tokens(title)
        matched = None
        for c in clusters:
            if _jaccard(tokens, _norm_tokens(c.headline)) >= 0.40:
                matched = c
                break
        if matched:
            if all(s.name != src_name for s in matched.sources):
                matched.sources.append(SourceRef(name=src_name, url=link))
            if pub > matched.published_at:
                matched.published_at = pub
            if len(summary) > len(matched.summary):
                matched.summary = summary
            existing_urls = {ic.url for ic in matched.image_candidates}
            for ic in rss_imgs:
                if ic.url not in existing_urls:
                    matched.image_candidates.append(ic)
                    existing_urls.add(ic.url)
        else:
            sid = hashlib.sha1(title.lower().encode("utf-8")).hexdigest()[:12]
            if sid in seen_ids:
                continue
            region, countries = infer_region_and_countries(title, summary)
            clusters.append(
                NewsStory(
                    id=sid,
                    headline=title,
                    sources=[SourceRef(name=src_name, url=link)],
                    published_at=pub,
                    summary=summary,
                    region=region,
                    countries=countries,
                    image_candidates=list(rss_imgs),
                )
            )

    now = datetime.now(UTC)
    for c in clusters:
        age_hours = max(0.0, (now - c.published_at).total_seconds() / 3600.0)
        recency_score = max(0.0, 24.0 - age_hours) / 24.0
        blob = f" {c.headline.lower()} {c.summary.lower()} "
        impact_hits = sum(1 for kw in impact_terms if kw in blob)
        penalty_hits = sum(1 for kw in _LOW_IMPACT_PENALTY_TERMS if kw in blob)
        local_penalty = 0.0 if skip_local else (24.0 if is_minor_local_story(c.headline, c.summary, len(c.sources)) else 0.0)
        photo_bonus = 2.0 if c.image_candidates else 0.0
        c.rank_score = (
            len(c.sources) * 10.0
            + recency_score * 6.0
            + min(impact_hits, 4) * 2.5
            + photo_bonus
            - penalty_hits * 12.0
            - local_penalty
        )

    clusters.sort(key=lambda s: s.rank_score, reverse=True)
    top = clusters[:limit]

    if extract_text:
        for story in top:
            text = None
            downloaded = None
            try:
                downloaded = trafilatura.fetch_url(story.sources[0].url)
                text = trafilatura.extract(downloaded) if downloaded else None
            except Exception as exc:
                log.debug("Article extraction fallback for %s: %s", story.sources[0].url, exc)
            if downloaded:
                existing_urls = {ic.url for ic in story.image_candidates}
                # Clean <article>/<img> photos BEFORE og:image (which often carries branded publisher overlays!)
                article_imgs = _extract_article_main_images(
                    downloaded, story.sources[0].url, story.sources[0].name, story.headline
                )
                for a_img in article_imgs:
                    if a_img.url not in existing_urls:
                        story.image_candidates.append(a_img)
                        existing_urls.add(a_img.url)
                # Append og:image strictly LAST as final Tier-1 fallback
                og_cand = _extract_og_image_from_html(
                    downloaded,
                    story.sources[0].url,
                    story.sources[0].name,
                    story.headline,
                )
                if og_cand and og_cand.url not in existing_urls:
                    story.image_candidates.append(og_cand)
            if text and len(text.strip()) >= 120:
                story.full_text = text.strip()
                story.low_detail = False
            else:
                story.full_text = story.summary or story.headline
                story.low_detail = True
            region, countries = infer_region_and_countries(
                story.headline,
                f"{story.summary} {story.full_text[:450]}",
            )
            story.region = region
            story.countries = countries
            story.text_hash = hashlib.sha256(story.full_text.encode("utf-8")).hexdigest()[:16]

    return top, dead_feeds


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch, dedupe, and rank RSS stories.")
    parser.add_argument("--channel", default="all", help="Channel id or 'all'")
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_args()

    channels = load_all_channels(Path("config/channels"))
    targets = list(channels.values()) if args.channel == "all" else [channels[args.channel]]
    for ch in targets:
        stories, dead = fetch_and_rank(ch, limit=args.limit)
        print(f"\n=== {ch.id.upper()} ({ch.name}) ===")
        if dead:
            print(f"Dead feeds: {dead}")
        for i, s in enumerate(stories, 1):
            srcs = ", ".join(x.name for x in s.sources)
            print(
                f"  {i}. [{s.region} | {','.join(s.countries) or 'GLOBAL'} | {s.rank_score:.1f}] "
                f"{s.headline} (Sources: {srcs}, imgs={len(s.image_candidates)})"
            )


if __name__ == "__main__":
    main()
