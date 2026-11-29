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


EDITIONS: dict[EditionId, EditionSpec] = {
    "morning": EditionSpec(
        id="morning",
        title="News246 Morning Dispatch",
        short_badge="MORNING DISPATCH",
        primary_color="#2563EB",    # Dawn Blue
        secondary_color="#F59E0B",  # Dawn Gold
        tts_rate="+6%",
        min_words=130,
        max_words=156,
        target_min_sec=45.0,
        target_max_sec=56.0,
        editorial_focus="Top 3 overnight global shifts to start the day with clarity and global context.",
        default_hook="Morning Dispatch—3 overnight shifts shaping the world today.",
        signoff_text="That's your News246 Morning Dispatch. Catch Afternoon Bites next.",
        default_stories=3,
        max_stories=3,
    ),
    "afternoon": EditionSpec(
        id="afternoon",
        title="News246 Afternoon Bites",
        short_badge="AFTERNOON BITES",
        primary_color="#D97706",    # Crisp Amber
        secondary_color="#334155",  # Broadcast Slate
        tts_rate="+9%",
        min_words=122,
        max_words=146,
        target_min_sec=44.0,
        target_max_sec=52.0,
        editorial_focus="3 fast-moving midday global updates delivered at high tempo with zero fluff.",
        default_hook="Afternoon Bites—3 fast-moving global updates right now.",
        signoff_text="Those are your Afternoon Bites. See you tonight on Prime Time.",
        default_stories=3,
        max_stories=3,
    ),
    "evening": EditionSpec(
        id="evening",
        title="News246 Prime Time",
        short_badge="PRIME TIME",
        primary_color="#DC2626",    # Broadcast Crimson
        secondary_color="#1E3A8A",  # Broadcast Navy
        tts_rate="+6%",
        min_words=134,
        max_words=178,
        target_min_sec=50.0,
        target_max_sec=65.0,
        editorial_focus="Flagship evening wrap of today's 3 to 5 biggest global stories, each with sharp 'why it matters' stakes.",
        default_hook="News246 Prime Time—the 4 biggest stories that defined today.",
        signoff_text="That's News246 Prime Time. Follow for tomorrow's Morning Dispatch.",
        default_stories=4,
        max_stories=5,
    ),
}


def edition_word_budget(edition: EditionSpec | None, story_count: int) -> tuple[int, int]:
    """Return target ``(min_words, max_words)`` tuned to hit 48-56s for 3 stories and 55-65s for 4-5 stories."""
    n = max(3, min(5, int(story_count)))
    if n == 5:
        return (150, 180)
    if n == 4:
        return (142, 172)
    if edition is not None:
        return (edition.min_words, min(edition.max_words, 158))
    return (130, 158)


def edition_hook_for_count(edition: EditionSpec | None, story_count: int) -> str:
    """Return a crisp, accurate edition opening hook matching the exact story count *story_count*."""
    n = max(3, min(5, int(story_count)))
    if edition is None:
        return f"{n} major global shifts just reshaped energy, trade, and security."
    if edition.id == "morning":
        return f"Morning Dispatch—{n} overnight shifts shaping the world today."
    if edition.id == "afternoon":
        return f"Afternoon Bites—{n} fast-moving global updates right now."
    return f"News246 Prime Time—the {n} biggest stories that defined today."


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
    if ist_hour < 18:
        return EDITIONS["afternoon"]
    return EDITIONS["evening"]
