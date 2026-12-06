"""3-Edition Daily Niche Architecture: Morning AI & Tech Pulse, Afternoon Wallet & Scam Alert, Evening Weird Science & Space."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Literal

EditionId = Literal["morning", "afternoon", "evening"]

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class EditionSpec:
    id: EditionId
    title: str
    short_badge: str
    primary_color: str
    secondary_color: str
    tts_rate: str
    min_words: int
    max_words: int
    target_min_sec: float
    target_max_sec: float
    editorial_focus: str
    default_hook: str
    signoff_text: str
    default_stories: int = 3
    max_stories: int = 3
    target_ist_time: str = "08:00"
    hook_close: str = ""
    rss_feeds: tuple[tuple[str, str], ...] = ()
    impact_terms: tuple[str, ...] = ()
    skip_local_penalty: bool = False
    hashtags: tuple[str, ...] = ()


EDITIONS: dict[EditionId, EditionSpec] = {
    "morning": EditionSpec(
        id="morning",
        title="News246 AI & Tech Pulse",
        short_badge="AI & TECH PULSE",
        primary_color="#2563EB",    # Electric Blue
        secondary_color="#06B6D4",  # Tech Cyan
        tts_rate="+12%",
        min_words=136,
        max_words=164,
        target_min_sec=44.0,
        target_max_sec=56.0,
        editorial_focus=(
            "Top 3 overnight AI, robotics, and big-tech shockwaves led with exact numbers, "
            "product launches, and what actually changes for everyday users today."
        ),
        default_hook="Major overnight shifts across AI, chips, and big tech—here's your AI & Tech Pulse.",
        signoff_text="Which tech shift hits you first? Follow News246—Wallet & Scam Alert drops this afternoon.",
        default_stories=3,
        max_stories=3,
        target_ist_time="08:00",
        hook_close="here's your AI & Tech Pulse.",
        rss_feeds=(
            ("The Verge", "https://www.theverge.com/rss/index.xml"),
            ("TechCrunch", "https://techcrunch.com/feed/"),
            ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
            ("Wired", "https://www.wired.com/feed/rss"),
            ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
            ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ),
        impact_terms=(
            "ai ", "artificial intelligence", "openai", "chatgpt", "gemini", "claude", "anthropic",
            "google", "apple", "nvidia", "meta", "microsoft", "tesla", "spacex", "robot", "humanoid",
            "chip", "gpu", "model", "launch", "outage", "ban", "lawsuit", "billion", "breakthrough",
            "iphone", "android", "quantum", "autonomous", "open source",
        ),
        skip_local_penalty=True,
        hashtags=("#AINews", "#TechNews", "#FutureTech", "#News246", "#Shorts"),
    ),
    "afternoon": EditionSpec(
        id="afternoon",
        title="News246 Wallet & Scam Alert",
        short_badge="WALLET & SCAM ALERT",
        primary_color="#D97706",    # Alert Amber
        secondary_color="#334155",  # Broadcast Slate
        tts_rate="+14%",
        min_words=130,
        max_words=154,
        target_min_sec=42.0,
        target_max_sec=52.0,
        editorial_focus=(
            "3 urgent consumer, money, and cyber-scam alerts: product recalls, hidden fee traps, "
            "viral phishing/data breaches, and price or market shifts hitting everyday wallets."
        ),
        default_hook="Urgent alerts hitting your wallet, inbox, and bank account—here's your Wallet & Scam Alert.",
        signoff_text="Send this to someone who needs the warning. Follow News246—Weird Science & Space drops tonight.",
        default_stories=3,
        max_stories=3,
        target_ist_time="15:00",
        hook_close="here's your Wallet & Scam Alert.",
        rss_feeds=(
            ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
            ("Guardian Money", "https://www.theguardian.com/money/rss"),
            ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews"),
            ("BleepingComputer", "https://www.bleepingcomputer.com/feed/"),
            ("CNBC Personal Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=21324812"),
            ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114"),
        ),
        impact_terms=(
            "scam", "fraud", "recall", "warning", "breach", "hack", "phishing", "ransomware", "malware",
            "bank", "fee", "price", "inflation", "interest rate", "credit", "refund", "payout",
            "settlement", "tariff", "crypto", "layoff", "alert", "consumers", "password", "zero-day",
            "million", "billion", "fine", "fined",
        ),
        skip_local_penalty=True,
        hashtags=("#ScamAlert", "#MoneyNews", "#PersonalFinance", "#News246", "#Shorts"),
    ),
    "evening": EditionSpec(
        id="evening",
        title="News246 Weird Science & Space",
        short_badge="SCIENCE & SPACE",
        primary_color="#7C3AED",    # Cosmic Violet
        secondary_color="#1E3A8A",  # Deep Space Navy
        tts_rate="+12%",
        min_words=142,
        max_words=184,
        target_min_sec=48.0,
        target_max_sec=65.0,
        editorial_focus=(
            "Tonight's 3 to 5 jaw-dropping space, deep-sea, archaeology, and weird-science "
            "discoveries backed by exact measurements, spacecraft/missions, and real scientific stakes."
        ),
        default_hook="Wild new discoveries from deep space, ancient Earth, and cutting-edge science—here's Weird Science & Space.",
        signoff_text="Which discovery blew your mind? Follow News246—AI & Tech Pulse drops tomorrow morning.",
        default_stories=4,
        max_stories=5,
        target_ist_time="19:00",
        hook_close="here's Weird Science & Space.",
        rss_feeds=(
            ("Space.com", "https://www.space.com/feeds/all"),
            ("Live Science", "https://www.livescience.com/feeds/all"),
            ("NASA Breaking", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
            ("Phys.org", "https://phys.org/rss-feed/"),
            ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
            ("ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml"),
        ),
        impact_terms=(
            "nasa", "space", "mars", "moon", "planet", "exoplanet", "black hole", "galaxy", "telescope",
            "jwst", "webb", "asteroid", "comet", "ocean", "deep sea", "species", "fossil", "ancient",
            "dna", "brain", "cancer", "breakthrough", "discovered", "scientists", "quantum", "earth",
            "volcano", "record", "mystery", "experiment",
        ),
        skip_local_penalty=True,
        hashtags=("#SpaceNews", "#ScienceNews", "#WeirdScience", "#News246", "#Shorts"),
    ),
}


def edition_word_budget(edition: EditionSpec | None, story_count: int) -> tuple[int, int]:
    """Return target ``(min_words, max_words)`` tuned to hit 44-56s for 3 stories and 52-65s for 4-5 stories at 1.12x."""
    n = max(3, min(5, int(story_count)))
    if n == 5:
        return (156, 188)
    if n == 4:
        return (148, 178)
    if edition is not None:
        return (edition.min_words, min(edition.max_words, 166))
    return (136, 166)


def edition_hook_for_count(edition: EditionSpec | None, story_count: int) -> str:
    """Return a crisp high-energy fallback opening line matching *story_count* (prefer story-specific blitz hooks)."""
    n = max(3, min(5, int(story_count)))
    if edition is None:
        return f"{n} major breaking developments right now."
    if edition.id == "morning":
        return f"{n} overnight breakthroughs in AI, chips, and big tech—here's your AI & Tech Pulse."
    if edition.id == "afternoon":
        return f"{n} urgent money, recall, and scam alerts right now—here's your Wallet & Scam Alert."
    return f"{n} wild new discoveries across space and science—here's Weird Science & Space."


def resolve_edition(edition: str | None = None, *, now_utc: dt.datetime | None = None) -> EditionSpec:
    """Resolve explicit edition name or infer from current IST hour when ``edition in (None, '', 'auto')``."""
    raw = str(edition or "auto").strip().lower()
    if raw in EDITIONS:
        return EDITIONS[raw]  # type: ignore[index]
    cur = now_utc or dt.datetime.now(dt.UTC)
    if cur.tzinfo is None:
        cur = cur.replace(tzinfo=dt.UTC)
    ist_hour = cur.astimezone(_IST).hour
    if ist_hour < 12:
        return EDITIONS["morning"]
    if ist_hour < 17:
        return EDITIONS["afternoon"]
    return EDITIONS["evening"]
