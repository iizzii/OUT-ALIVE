"""6-Edition Daily Niche Architecture with dedicated studio mascots, desk plaques, and verified RSS feeds."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Literal

EditionId = Literal["ai_tech", "ocean", "wallet_scam", "wildlife", "weird_science", "space"]

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Backward-compatible aliases for legacy 3-slot triggers/tests
_EDITION_ALIASES: dict[str, EditionId] = {
    "morning": "ai_tech",
    "afternoon": "wallet_scam",
    "evening": "space",
    "tech": "ai_tech",
    "ai": "ai_tech",
    "underwater": "ocean",
    "sea": "ocean",
    "wallet": "wallet_scam",
    "scam": "wallet_scam",
    "science": "weird_science",
}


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
    mascot_dir: str = "studio"
    desk_label: str = ""
    rss_feeds: tuple[tuple[str, str], ...] = ()
    impact_terms: tuple[str, ...] = ()
    skip_local_penalty: bool = False
    hashtags: tuple[str, ...] = ()


EDITIONS: dict[EditionId, EditionSpec] = {
    "ai_tech": EditionSpec(
        id="ai_tech",
        title="AI & Tech Pulse",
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
        signoff_text="Which tech shift hits you first? Follow for Deep Blue Dispatch next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="08:00",
        hook_close="here's your AI & Tech Pulse.",
        mascot_dir="owl",
        desk_label="AI & TECH PULSE",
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
        hashtags=("#AINews", "#TechNews", "#FutureTech", "#AIAndTechPulse", "#Shorts"),
    ),
    "ocean": EditionSpec(
        id="ocean",
        title="Deep Blue Dispatch",
        short_badge="DEEP BLUE DISPATCH",
        primary_color="#0284C7",    # Ocean Cerulean
        secondary_color="#0F766E",  # Abyssal Teal
        tts_rate="+12%",
        min_words=134,
        max_words=160,
        target_min_sec=43.0,
        target_max_sec=55.0,
        editorial_focus=(
            "3 fascinating underwater and ocean stories: newly discovered deep-sea creatures, "
            "coral reef breakthroughs, shipwreck finds, and major marine science updates."
        ),
        default_hook="Hidden discoveries from the deep ocean and marine science—here's Deep Blue Dispatch.",
        signoff_text="What lurks deepest fascinates us most. Follow for Wallet & Scam Alert next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="11:30",
        hook_close="here's Deep Blue Dispatch.",
        mascot_dir="ocean",
        desk_label="DEEP BLUE DISPATCH",
        rss_feeds=(
            ("Oceanographic", "https://oceanographicmagazine.com/feed/"),
            ("Mongabay Oceans", "https://news.mongabay.com/feed/?post_type=post&topic=oceans"),
            ("Phys.org Marine", "https://phys.org/rss-feed/earth-news/oceanography/"),
            ("ScienceDaily Oceans", "https://www.sciencedaily.com/rss/earth_climate/oceanography.xml"),
            ("Live Science", "https://www.livescience.com/feeds/all"),
        ),
        impact_terms=(
            "ocean", "deep sea", "marine", "whale", "shark", "octopus", "squid", "coral", "reef",
            "shipwreck", "submarine", "trench", "arctic", "antarctic", "seafloor", "jellyfish",
            "dolphin", "turtle", "species", "discovered", "underwater", "abyss", "tsunami", "current",
        ),
        skip_local_penalty=True,
        hashtags=("#OceanNews", "#DeepSea", "#MarineLife", "#DeepBlueDispatch", "#Shorts"),
    ),
    "wallet_scam": EditionSpec(
        id="wallet_scam",
        title="Wallet & Scam Alert",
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
        signoff_text="Send this to someone who needs the warning. Follow for Wildlife Watch next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="14:30",
        hook_close="here's your Wallet & Scam Alert.",
        mascot_dir="studio",
        desk_label="WALLET & SCAM ALERT",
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
        hashtags=("#ScamAlert", "#MoneyNews", "#PersonalFinance", "#WalletAndScamAlert", "#Shorts"),
    ),
    "wildlife": EditionSpec(
        id="wildlife",
        title="Wildlife Watch",
        short_badge="WILDLIFE WATCH",
        primary_color="#15803D",    # Savanna Emerald
        secondary_color="#92400E",  # Earth Ochre
        tts_rate="+12%",
        min_words=134,
        max_words=160,
        target_min_sec=43.0,
        target_max_sec=55.0,
        editorial_focus=(
            "3 compelling wildlife and nature updates: rare animal sightings, endangered species comebacks, "
            "surprising animal behavior studies, and major conservation wins or threats."
        ),
        default_hook="Rare wildlife sightings and surprising animal breakthroughs—here's Wildlife Watch.",
        signoff_text="Which creature surprised you most? Follow for Weird Science next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="17:30",
        hook_close="here's Wildlife Watch.",
        mascot_dir="elephant",
        desk_label="WILDLIFE WATCH",
        rss_feeds=(
            ("Mongabay Wildlife", "https://news.mongabay.com/feed/?post_type=post&topic=animals"),
            ("Guardian Wildlife", "https://www.theguardian.com/environment/wildlife/rss"),
            ("Earth.com", "https://www.earth.com/feed/"),
            ("Phys.org Ecology", "https://phys.org/rss-feed/biology-news/ecology/"),
            ("ScienceDaily Animals", "https://www.sciencedaily.com/rss/plants_animals/zoology.xml"),
            ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
        ),
        impact_terms=(
            "wildlife", "animal", "elephant", "tiger", "lion", "wolf", "bear", "bird", "ape", "gorilla",
            "endangered", "extinct", "species", "habitat", "migration", "conservation", "sanctuary",
            "forest", "amazon", "savanna", "predator", "rare", "spotted", "rescued", "population",
        ),
        skip_local_penalty=True,
        hashtags=("#WildlifeNews", "#NatureNews", "#Animals", "#WildlifeWatch", "#Shorts"),
    ),
    "weird_science": EditionSpec(
        id="weird_science",
        title="Weird Science",
        short_badge="WEIRD SCIENCE",
        primary_color="#EC4899",    # Axolotl Magenta
        secondary_color="#6D28D9",  # Lab Violet
        tts_rate="+12%",
        min_words=136,
        max_words=164,
        target_min_sec=44.0,
        target_max_sec=56.0,
        editorial_focus=(
            "3 mind-bending weird-science, biology, archaeology, and medical breakthroughs backed "
            "by exact measurements, lab findings, and surprising human or natural implications."
        ),
        default_hook="Mind-bending lab discoveries, ancient mysteries, and bizarre biology—here's Weird Science.",
        signoff_text="Which discovery sounds unreal? Follow for Space News tonight.",
        default_stories=3,
        max_stories=3,
        target_ist_time="20:30",
        hook_close="here's Weird Science.",
        mascot_dir="axolotl",
        desk_label="WEIRD SCIENCE",
        rss_feeds=(
            ("Live Science", "https://www.livescience.com/feeds/all"),
            ("ScienceDaily Top", "https://www.sciencedaily.com/rss/top/science.xml"),
            ("Phys.org Science", "https://phys.org/rss-feed/"),
            ("Earth.com", "https://www.earth.com/feed/"),
            ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
        ),
        impact_terms=(
            "weird", "bizarre", "mystery", "ancient", "fossil", "archaeology", "dna", "gene", "brain",
            "cancer", "cell", "regeneration", "quantum", "experiment", "breakthrough", "discovered",
            "scientists", "study", "human", "virus", "bacteria", "mummy", "pyramid", "volcano",
        ),
        skip_local_penalty=True,
        hashtags=("#WeirdScience", "#ScienceNews", "#DidYouKnow", "#ScienceFacts", "#Shorts"),
    ),
    "space": EditionSpec(
        id="space",
        title="Space News",
        short_badge="SPACE NEWS",
        primary_color="#7C3AED",    # Cosmic Violet
        secondary_color="#1E3A8A",  # Deep Space Navy
        tts_rate="+12%",
        min_words=138,
        max_words=166,
        target_min_sec=44.0,
        target_max_sec=56.0,
        editorial_focus=(
            "Tonight's 3 to 4 biggest space exploration, NASA/SpaceX launch, asteroid, and James Webb "
            "telescope discoveries backed by exact distances, spacecraft names, and cosmic stakes."
        ),
        default_hook="New shocks from NASA, deep space telescopes, and orbital missions—here's Space News.",
        signoff_text="Ready for what's out there? Follow for AI & Tech Pulse tomorrow morning.",
        default_stories=3,
        max_stories=4,
        target_ist_time="23:00",
        hook_close="here's Space News.",
        mascot_dir="chimp",
        desk_label="SPACE NEWS",
        rss_feeds=(
            ("Space.com", "https://www.space.com/feeds/all"),
            ("NASA Breaking", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
            ("Phys.org Space", "https://phys.org/rss-feed/space-news/"),
            ("ScienceDaily Space", "https://www.sciencedaily.com/rss/space_time.xml"),
            ("Live Science", "https://www.livescience.com/feeds/all"),
        ),
        impact_terms=(
            "nasa", "spacex", "starship", "rocket", "launch", "mars", "moon", "artemis", "planet",
            "exoplanet", "black hole", "galaxy", "telescope", "jwst", "webb", "asteroid", "comet",
            "solar", "astronaut", "iss", "orbit", "satellite", "nebula", "supernova", "universe",
        ),
        skip_local_penalty=True,
        hashtags=("#SpaceNews", "#NASA", "#Astronomy", "#Universe", "#Shorts"),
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
    close = edition.hook_close or f"here's {edition.title}."
    if edition.id == "ai_tech":
        return f"{n} overnight breakthroughs in AI, chips, and big tech—{close}"
    if edition.id == "ocean":
        return f"{n} hidden discoveries from the deep ocean—{close}"
    if edition.id == "wallet_scam":
        return f"{n} urgent money, recall, and scam alerts right now—{close}"
    if edition.id == "wildlife":
        return f"{n} wild animal sightings and nature breakthroughs—{close}"
    if edition.id == "weird_science":
        return f"{n} bizarre new discoveries shaking up science—{close}"
    return f"{n} jaw-dropping new space and NASA updates—{close}"


def resolve_edition(edition: str | None = None, *, now_utc: dt.datetime | None = None) -> EditionSpec:
    """Resolve explicit edition name (or legacy alias) or infer from current IST hour when ``edition in (None, '', 'auto')``."""
    raw = str(edition or "auto").strip().lower()
    if raw in EDITIONS:
        return EDITIONS[raw]  # type: ignore[index]
    if raw in _EDITION_ALIASES:
        return EDITIONS[_EDITION_ALIASES[raw]]
    cur = now_utc or dt.datetime.now(dt.UTC)
    if cur.tzinfo is None:
        cur = cur.replace(tzinfo=dt.UTC)
    ist_hour = cur.astimezone(_IST).hour
    if ist_hour < 10:
        return EDITIONS["ai_tech"]
    if ist_hour < 13:
        return EDITIONS["ocean"]
    if ist_hour < 16:
        return EDITIONS["wallet_scam"]
    if ist_hour < 19:
        return EDITIONS["wildlife"]
    if ist_hour < 22:
        return EDITIONS["weird_science"]
    return EDITIONS["space"]
