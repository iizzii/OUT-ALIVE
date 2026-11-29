"""Stage 2: RSS news fetching, deduplication, ranking, and article extraction."""

from __future__ import annotations

import argparse
import hashlib
import logging
import re
import socket
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import feedparser
import trafilatura

from src.config import ChannelConfig, load_all_channels

log = logging.getLogger(__name__)

REGION_COLORS: dict[str, str] = {
    "EUROPE": "#3B82F6",
    "ASIA": "#F59E0B",
    "MIDDLE EAST": "#EF4444",
    "AMERICAS": "#10B981",
    "AFRICA": "#A855F7",
    "GLOBAL": "#06B6D4",
}

_REGION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "MIDDLE EAST",
        (
            "gaza", "israel", "israeli", "palestin", "iran", "iranian", "iraq", "syria",
            "lebanon", "hezbollah", "yemen", "houthi", "saudi", "qatar", "doha", "riyadh",
            "tehran", "rafah", "hormuz", "uae", "dubai", "jordan", "oman", "bahrain", "west bank",
        ),
    ),
    (
        "EUROPE",
        (
            "europe", "european", "ukraine", "ukrainian", "kyiv", "russia", "russian", "moscow",
            "nato", "britain", "british", "london", "france", "french", "paris", "germany",
            "german", "berlin", "spain", "italy", "poland", "sweden", "norway", "geneva",
            "brussels", "hungary", "greece", "turkey", "ankara", "swiss", "ireland",
        ),
    ),
    (
        "ASIA",
        (
            "asia", "asian", "china", "chinese", "beijing", "taiwan", "taipei", "japan", "tokyo",
            "korea", "seoul", "pyongyang", "india", "indian", "delhi", "mumbai", "pakistan",
            "bangladesh", "indonesia", "vietnam", "philippines", "thailand", "myanmar",
            "singapore", "australia", "sydney", "asean", "south china sea", "afghanistan",
        ),
    ),
    (
        "AMERICAS",
        (
            "united states", "u.s.", "washington", "white house", "pentagon", "congress",
            "senate", "trump", "canada", "canadian", "ottawa", "mexico", "brazil", "argentina",
            "falkland", "chile", "colombia", "venezuela", "peru", "costa rica", "panama",
            "cuba", "haiti", "ecuador", "latin america", "wall street", "federal reserve",
        ),
    ),
    (
        "AFRICA",
        (
            "africa", "african", "sudan", "khartoum", "nigeria", "lagos", "kenya", "nairobi",
            "ethiopia", "south africa", "congo", "somalia", "libya", "egypt", "cairo",
            "morocco", "algeria", "tunisia", "sahel", "mali", "niger", "ghana", "tanzania",
        ),
    ),
)

_HIGH_IMPACT_TERMS: tuple[str, ...] = (
    "summit", "treaty", "sanction", "tariff", "ceasefire", "nuclear", "tribunal", "court",
    "un ", "united nations", "nato", "military", "strike", "drones", "oil", "energy",
    "billion", "trillion", "economy", "inflation", "central bank", "trade", "climate",
    "election", "vote", "parliament", "crisis", "emergency", "earthquake", "security",
    "ai ", "chip", "semiconductor", "diplomat", "border", "refugee",
)

_LOW_IMPACT_PENALTY_TERMS: tuple[str, ...] = (
    "on sale", "gift guide", "best deals", "promo code", "discount", "review:", "shopping",
    "time waster", "horoscope", "recipe",
)


@dataclass
class SourceRef:
    name: str
    url: str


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


def infer_region(text: str) -> str:
    """Classify a story headline/summary into a standardized world region."""
    low = f" {str(text or '').lower()} "
    best_region = "GLOBAL"
    best_hits = 0
    for region, keywords in _REGION_KEYWORDS:
        hits = sum(1 for kw in keywords if kw in low)
        if hits > best_hits:
            best_hits = hits
            best_region = region
    return best_region


def _parse_pub_date(entry: Any) -> datetime:
    for key in ("published", "updated"):
        val = entry.get(key)
        if val:
            try:
                dt = parsedate_to_datetime(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                return dt.astimezone(UTC)
            except Exception:
                continue
    return datetime.now(UTC)


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\u0900-\u097f]{3,}", text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def select_diverse_briefing_stories(
    stories: list[NewsStory],
    count: int = 3,
) -> list[NewsStory]:
    """Select *count* non-overlapping top stories prioritizing geographic diversity across world regions."""
    if len(stories) <= count:
        return list(stories)

    ranked = sorted(stories, key=lambda s: s.rank_score, reverse=True)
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

    # Pass 1: pick highest-ranked story from each distinct non-GLOBAL region
    for cand in ranked:
        if len(selected) >= count:
            break
        if _overlaps_selected(cand):
            continue
        if cand.region != "GLOBAL" and cand.region not in used_regions:
            selected.append(cand)
            used_regions.add(cand.region)

    # Pass 2: allow GLOBAL if distinct from already chosen regions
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
) -> tuple[list[NewsStory], list[str]]:
    """Fetch RSS feeds for `channel`, dedupe, rank by impact + freshness, and return `(top_stories, dead_feeds)`."""
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    seen_ids = seen_ids or set()
    raw_items: list[tuple[str, str, str, str, datetime]] = []
    dead_feeds: list[str] = []

    prev_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(12.0)
    try:
        for feed in channel.rss_feeds:
            try:
                parsed = feedparser.parse(feed.url)
                if getattr(parsed, "bozo", False) and not parsed.entries:
                    dead_feeds.append(f"{feed.name} ({feed.url})")
                    continue
                if not parsed.entries:
                    dead_feeds.append(f"{feed.name} ({feed.url})")
                    continue
                for entry in parsed.entries[:18]:
                    title = (entry.get("title") or "").strip()
                    link = (entry.get("link") or "").strip()
                    summary = re.sub(r"<[^>]+>", " ", (entry.get("summary") or "")).strip()
                    pub = _parse_pub_date(entry)
                    if title and link and pub >= cutoff:
                        raw_items.append((feed.name, title, link, summary, pub))
            except Exception as exc:
                dead_feeds.append(f"{feed.name} ({feed.url}): {exc}")
    finally:
        socket.setdefaulttimeout(prev_timeout)

    clusters: list[NewsStory] = []
    for src_name, title, link, summary, pub in raw_items:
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
        else:
            sid = hashlib.sha1(title.lower().encode("utf-8")).hexdigest()[:12]
            if sid in seen_ids:
                continue
            clusters.append(
                NewsStory(
                    id=sid,
                    headline=title,
                    sources=[SourceRef(name=src_name, url=link)],
                    published_at=pub,
                    summary=summary,
                    region=infer_region(f"{title} {summary}"),
                )
            )

    now = datetime.now(UTC)
    for c in clusters:
        age_hours = max(0.0, (now - c.published_at).total_seconds() / 3600.0)
        recency_score = max(0.0, 24.0 - age_hours) / 24.0
        blob = f" {c.headline.lower()} {c.summary.lower()} "
        impact_hits = sum(1 for kw in _HIGH_IMPACT_TERMS if kw in blob)
        penalty_hits = sum(1 for kw in _LOW_IMPACT_PENALTY_TERMS if kw in blob)
        c.rank_score = (
            len(c.sources) * 10.0
            + recency_score * 6.0
            + min(impact_hits, 4) * 2.5
            - penalty_hits * 12.0
        )

    clusters.sort(key=lambda s: s.rank_score, reverse=True)
    top = clusters[:limit]

    if extract_text:
        for story in top:
            text = None
            try:
                downloaded = trafilatura.fetch_url(story.sources[0].url)
                text = trafilatura.extract(downloaded) if downloaded else None
            except Exception as exc:
                log.debug("Article extraction fallback for %s: %s", story.sources[0].url, exc)
            if text and len(text.strip()) >= 120:
                story.full_text = text.strip()
                story.low_detail = False
            else:
                story.full_text = story.summary or story.headline
                story.low_detail = True
            story.region = infer_region(f"{story.headline} {story.summary} {story.full_text[:400]}")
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
            print(f"  {i}. [{s.region} | {s.rank_score:.1f}] {s.headline} (Sources: {srcs}) [low_detail={s.low_detail}]")


if __name__ == "__main__":
    main()
