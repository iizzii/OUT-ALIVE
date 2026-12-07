"""Single-story Cyber, Scams & Tech Alerts RSS scraper with history deduplication."""

from __future__ import annotations

import hashlib
import logging
import re
import socket
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import feedparser
import trafilatura

from src.state.store import ChannelState, PublishedHistoryStore, _token_jaccard, _topic_tokens

log = logging.getLogger(__name__)

CYBER_TECH_FEEDS: tuple[tuple[str, str], ...] = (
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/"),
    ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews"),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("Wired Security", "https://www.wired.com/feed/category/security/latest/rss"),
    ("Dark Reading", "https://www.darkreading.com/rss.xml"),
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("CISA Advisories", "https://www.cisa.gov/cybersecurity-advisories/all.xml"),
)

_URGENCY_KEYWORDS: tuple[str, ...] = (
    "scam", "fraud", "phishing", "smishing", "breach", "leak", "exposed", "stolen",
    "zero-day", "0-day", "patch", "update now", "critical flaw", "vulnerability",
    "ransomware", "malware", "spyware", "trojan", "infostealer", "backdoor",
    "hack", "hacked", "hijack", "takeover", "warning", "alert", "fbi", "ftc", "cisa",
    "password", "passkey", "2fa", "mfa", "bank", "credit card", "crypto", "wallet",
    "iphone", "ios", "android", "chrome", "windows", "macos", "gmail", "outlook",
    "whatsapp", "telegram", "instagram", "facebook", "apple", "google", "microsoft",
    "amazon", "paypal", "openai", "chatgpt", "ai voice", "deepfake", "million", "billion",
)

_PENALTY_KEYWORDS: tuple[str, ...] = (
    "deal", "deals", "on sale", "gift guide", "best deals", "promo code", "discount",
    "review:", "hands-on", "opinion:", "podcast:", "webinar", "sponsored", "crossword",
    "horoscope", "movie", "trailer", "box office", "gaming chair", "headphones review",
)

_BRAND_DOMAINS: dict[str, str] = {
    "apple": "apple.com",
    "iphone": "apple.com",
    "ipad": "apple.com",
    "macos": "apple.com",
    "icloud": "apple.com",
    "google": "google.com",
    "gmail": "google.com",
    "chrome": "google.com",
    "android": "android.com",
    "youtube": "youtube.com",
    "microsoft": "microsoft.com",
    "windows": "microsoft.com",
    "outlook": "microsoft.com",
    "office 365": "microsoft.com",
    "teams": "microsoft.com",
    "meta": "meta.com",
    "facebook": "facebook.com",
    "instagram": "instagram.com",
    "whatsapp": "whatsapp.com",
    "amazon": "amazon.com",
    "aws": "aws.amazon.com",
    "paypal": "paypal.com",
    "venmo": "venmo.com",
    "openai": "openai.com",
    "chatgpt": "openai.com",
    "anthropic": "anthropic.com",
    "claude": "anthropic.com",
    "nvidia": "nvidia.com",
    "cisco": "cisco.com",
    "adobe": "adobe.com",
    "netflix": "netflix.com",
    "spotify": "spotify.com",
    "coinbase": "coinbase.com",
    "binance": "binance.com",
    "samsung": "samsung.com",
    "tiktok": "tiktok.com",
    "discord": "discord.com",
    "telegram": "telegram.org",
    "signal": "signal.org",
    "zoom": "zoom.us",
    "dropbox": "dropbox.com",
    "cloudflare": "cloudflare.com",
    "github": "github.com",
    "linkedin": "linkedin.com",
    "uber": "uber.com",
    "tesla": "tesla.com",
    "chase": "chase.com",
    "bank of america": "bankofamerica.com",
    "wells fargo": "wellsfargo.com",
    "verizon": "verizon.com",
    "at&t": "att.com",
    "t-mobile": "t-mobile.com",
    "lastpass": "lastpass.com",
    "1password": "1password.com",
    "okta": "okta.com",
    "crowdstrike": "crowdstrike.com",
    "fortinet": "fortinet.com",
    "ivanti": "ivanti.com",
    "sony": "sony.com",
    "steam": "steampowered.com",
    "roblox": "roblox.com",
    "mozilla": "mozilla.org",
    "firefox": "mozilla.org",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_DOMAIN_RE = re.compile(r"\b([a-z0-9-]{2,}\.(?:com|org|net|io|ai|gov|co\.uk))\b", re.IGNORECASE)


@dataclass
class AlertStory:
    story_id: str
    title: str
    url: str
    source_name: str
    published_at: str
    summary: str
    company_domain: str | None = None
    rank_score: float = 0.0
    article_excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "story_id": self.story_id,
            "title": self.title,
            "url": self.url,
            "source_name": self.source_name,
            "published_at": self.published_at,
            "summary": self.summary,
            "company_domain": self.company_domain,
            "rank_score": round(self.rank_score, 2),
        }


def _clean_text(raw: str) -> str:
    return _SPACE_RE.sub(" ", _HTML_TAG_RE.sub(" ", str(raw or ""))).strip()


def _parse_pub_date(entry: Any) -> datetime:
    for key in ("published", "updated"):
        val = entry.get(key)
        if val:
            try:
                parsed = parsedate_to_datetime(str(val))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=UTC)
                return parsed.astimezone(UTC)
            except Exception:
                continue
    return datetime.now(UTC)


def _story_id(title: str, url: str) -> str:
    norm = re.sub(r"\s+", " ", f"{title.strip().lower()}|{url.strip().lower()}")
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


def infer_company_domain(title: str, summary: str, article_url: str) -> str | None:
    """Identify affected brand/app domain from story text, falling back to publisher domain."""
    blob = f" {title.lower()} {summary[:300].lower()} "
    for brand, domain in _BRAND_DOMAINS.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(brand)}(?![a-z0-9])", blob):
            return domain

    # Look for explicit non-publisher domain mentions in headline/summary
    pub_host = (urlparse(article_url).hostname or "").lower().removeprefix("www.")
    for match in _DOMAIN_RE.findall(f"{title} {summary[:240]}"):
        cand = match.lower()
        if cand != pub_host and not cand.endswith(("rss.xml", "feed.xml")):
            return cand
    return pub_host or None


def _is_already_posted(
    story_id: str,
    title: str,
    url: str,
    summary: str,
    seen_ids: set[str],
    recent_entries: list[dict[str, Any]],
) -> bool:
    url_hash = hashlib.sha1(url.strip().lower().encode("utf-8")).hexdigest()[:12]
    title_hash = hashlib.sha1(title.strip().lower().encode("utf-8")).hexdigest()[:12]
    if story_id in seen_ids or url_hash in seen_ids or title_hash in seen_ids:
        return True
    cand_tokens = set(_topic_tokens(f"{title} {summary[:160]}"))
    for entry in recent_entries:
        if entry.get("story_id") in (story_id, url_hash, title_hash):
            return True
        if url and entry.get("url") == url:
            return True
        prev_tokens = set(entry.get("topic_tokens") or _topic_tokens(str(entry.get("headline") or "")))
        if _token_jaccard(cand_tokens, prev_tokens) >= 0.38:
            return True
    return False


def _score_candidate(title: str, summary: str, source_name: str, age_hours: float, has_brand: bool) -> float:
    blob = f" {title.lower()} {summary.lower()} "
    urgency_hits = sum(1 for kw in _URGENCY_KEYWORDS if kw in blob)
    penalty_hits = sum(1 for kw in _PENALTY_KEYWORDS if kw in blob)
    recency = max(0.0, 48.0 - age_hours) / 48.0 * 10.0
    source_boost = 4.0 if source_name in ("BleepingComputer", "The Hacker News", "Krebs on Security", "CISA Advisories") else 1.5
    brand_boost = 3.5 if has_brand else 0.0
    # Require concrete consumer-alert signal rather than generic corporate news
    return urgency_hits * 3.2 + recency + source_boost + brand_boost - penalty_hits * 15.0


def _enrich_summary(story: AlertStory) -> AlertStory:
    """Fetch clean article lead text via trafilatura when RSS summary is sparse."""
    try:
        downloaded = trafilatura.fetch_url(story.url)
        extracted = trafilatura.extract(downloaded) if downloaded else None
        if extracted:
            cleaned = _clean_text(extracted)
            if len(cleaned) >= 120:
                story.article_excerpt = cleaned[:1800]
                if len(story.summary) < 120:
                    story.summary = cleaned[:420]
    except Exception as exc:
        log.debug("trafilatura enrich skipped for %s: %s", story.url, exc)
    if not story.article_excerpt:
        story.article_excerpt = story.summary or story.title
    return story


def fetch_top_alert_story(
    *,
    channel_id: str = "global",
    state_dir: Path = Path("state"),
    hours: int = 48,
    feeds: tuple[tuple[str, str], ...] = CYBER_TECH_FEEDS,
) -> tuple[AlertStory, list[str]]:
    """Fetch cyber/scam/tech RSS feeds, deduplicate against history, and return the #1 urgent story."""
    ch_state = ChannelState(channel_id, state_dir=state_dir)
    history = PublishedHistoryStore(state_dir / "published_history.json")
    seen_ids = ch_state.seen_ids
    # Look back across last 120 history entries (~30+ days) so we never repeat an alert
    recent_entries = history.entries[-120:]

    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=hours)
    candidates: list[AlertStory] = []
    dead_feeds: list[str] = []
    seen_urls: set[str] = set()

    prev_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(12.0)
    try:
        for source_name, feed_url in feeds:
            try:
                parsed = feedparser.parse(feed_url)
                if not parsed.entries:
                    dead_feeds.append(f"{source_name} ({feed_url})")
                    continue
                for entry in parsed.entries[:16]:
                    title = _clean_text(entry.get("title") or "")
                    url = str(entry.get("link") or "").strip()
                    summary = _clean_text(entry.get("summary") or entry.get("description") or "")
                    pub = _parse_pub_date(entry)
                    if not title or not url or url in seen_urls or pub < cutoff:
                        continue
                    seen_urls.add(url)
                    sid = _story_id(title, url)
                    if _is_already_posted(sid, title, url, summary, seen_ids, recent_entries):
                        continue
                    domain = infer_company_domain(title, summary, url)
                    pub_host = (urlparse(url).hostname or "").lower().removeprefix("www.")
                    has_brand = bool(domain and domain != pub_host)
                    age_h = max(0.0, (now - pub).total_seconds() / 3600.0)
                    score = _score_candidate(title, summary, source_name, age_h, has_brand)
                    candidates.append(
                        AlertStory(
                            story_id=sid,
                            title=title,
                            url=url,
                            source_name=source_name,
                            published_at=pub.isoformat(),
                            summary=summary[:500],
                            company_domain=domain,
                            rank_score=score,
                        )
                    )
            except Exception as exc:
                dead_feeds.append(f"{source_name} ({feed_url}): {exc}")
    finally:
        socket.setdefaulttimeout(prev_timeout)

    if not candidates and hours < 96:
        return fetch_top_alert_story(channel_id=channel_id, state_dir=state_dir, hours=96, feeds=feeds)

    if not candidates:
        raise RuntimeError(f"No unseen cyber/scam/tech alert stories found (dead_feeds={dead_feeds}).")

    candidates.sort(key=lambda s: s.rank_score, reverse=True)
    # Pick top candidate with enough usable text
    for cand in candidates[:5]:
        enriched = _enrich_summary(cand)
        if len((enriched.title + " " + enriched.article_excerpt).split()) >= 14:
            return enriched, dead_feeds

    raise RuntimeError("Top candidate stories lacked usable article text.")
