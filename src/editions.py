"""3-Edition Daily Architecture: Morning Dispatch, Afternoon Bites, and Prime Time."""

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


EDITIONS: dict[EditionId, EditionSpec] = {
    "morning": EditionSpec(
        id="morning",
        title="News246 Morning Dispatch",
        short_badge="MORNING DISPATCH",
        primary_color="#2563EB",    # Dawn Blue
        secondary_color="#F59E0B",  # Dawn Gold
        tts_rate="+12%",
        min_words=136,
        max_words=164,
        target_min_sec=44.0,
        target_max_sec=56.0,
        editorial_focus="Top 3 overnight global shifts led with immediate concrete stakes and hard facts.",
        default_hook="Overnight flashpoints across defense, trade, and tech—here's your Morning Dispatch.",
        signoff_text="Which story hits hardest today? Follow News246—Afternoon Bites drops next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="08:00",
    ),
    "afternoon": EditionSpec(
        id="afternoon",
        title="News246 Afternoon Bites",
        short_badge="AFTERNOON BITES",
        primary_color="#D97706",    # Crisp Amber
        secondary_color="#334155",  # Broadcast Slate
        tts_rate="+14%",
        min_words=130,
        max_words=154,
        target_min_sec=42.0,
        target_max_sec=52.0,
        editorial_focus="3 fast-moving midday global updates delivered at high tempo with concrete numbers and zero fluff.",
        default_hook="Midday flashpoints moving markets, borders, and parliaments—here are your Afternoon Bites.",
        signoff_text="Which shift matters most? Follow News246—Prime Time is next.",
        default_stories=3,
        max_stories=3,
        target_ist_time="15:00",
    ),
    "evening": EditionSpec(
        id="evening",
        title="News246 Prime Time",
        short_badge="PRIME TIME",
        primary_color="#DC2626",    # Broadcast Crimson
        secondary_color="#1E3A8A",  # Broadcast Navy
        tts_rate="+12%",
        min_words=142,
        max_words=184,
        target_min_sec=48.0,
        target_max_sec=65.0,
        editorial_focus="Flagship evening wrap of today's 3 to 5 biggest global stories, each with sharp concrete stakes.",
        default_hook="Major shocks across diplomacy, energy, and security—here's News246 Prime Time.",
        signoff_text="Which story defines tomorrow? Follow News246 for Morning Dispatch.",
        default_stories=4,
        max_stories=5,
        target_ist_time="19:00",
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
        return f"{n} major global flashpoints across security, trade, and energy right now."
    if edition.id == "morning":
        return f"{n} overnight flashpoints across defense, trade, and tech—here's your Morning Dispatch."
    if edition.id == "afternoon":
        return f"{n} breaking midday shifts across borders and markets—here are your Afternoon Bites."
    return f"{n} major shocks across diplomacy, energy, and security—here's News246 Prime Time."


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
