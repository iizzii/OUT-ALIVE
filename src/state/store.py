"""Stage 5+: Persistent JSON state store per channel + same-day cross-edition published history."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_IST = timezone(timedelta(hours=5, minutes=30))


def _topic_tokens(text: str) -> list[str]:
    stop = {
        "the", "and", "for", "that", "with", "from", "this", "after", "over", "into",
        "says", "said", "will", "amid", "new", "more", "about", "what", "when", "they",
        "have", "been", "were", "their", "global", "world", "news", "today", "update",
    }
    toks = [t for t in re.findall(r"[a-z0-9\u0900-\u097f]{3,}", str(text or "").lower()) if t not in stop]
    return sorted(set(toks))


def _token_jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class ChannelState:
    def __init__(self, channel_id: str, state_dir: Path = Path("state")) -> None:
        self.channel_id = channel_id
        self.path = state_dir / f"{channel_id}.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {
            "channel_id": self.channel_id,
            "published_ids": [],
            "consecutive_failures": 0,
            "paused": False,
            "stories": [],
        }

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    @property
    def seen_ids(self) -> set[str]:
        return set(self.data.get("published_ids", []))

    def record_success(self, story_id: str, video_id: str, headline: str) -> None:
        if story_id not in self.data["published_ids"]:
            self.data["published_ids"].append(story_id)
        self.data["consecutive_failures"] = 0
        self.data["stories"].append({
            "story_id": story_id,
            "video_id": video_id,
            "headline": headline,
            "published_at": datetime.now(UTC).isoformat(),
        })
        self.save()

    def record_failure(self) -> bool:
        """Increment failure count; return True if circuit breaker tripped (>=3)."""
        self.data["consecutive_failures"] = int(self.data.get("consecutive_failures", 0)) + 1
        if self.data["consecutive_failures"] >= 3:
            self.data["paused"] = True
        self.save()
        return bool(self.data["paused"])


class PublishedHistoryStore:
    """Cross-edition daily story log (`published_history.json`) preventing same-day repeats across Morning/Afternoon/Evening."""

    def __init__(self, path: Path = Path("state/published_history.json")) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.entries: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [e for e in raw if isinstance(e, dict)]
            if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
                return [e for e in raw["entries"] if isinstance(e, dict)]
        except Exception:
            return []
        return []

    def save(self) -> None:
        # Retain last 400 entries (~45 days of 3-edition runs)
        payload = {"entries": self.entries[-400:]}
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def today_ist(now_utc: datetime | None = None) -> str:
        cur = now_utc or datetime.now(UTC)
        if cur.tzinfo is None:
            cur = cur.replace(tzinfo=UTC)
        return cur.astimezone(_IST).date().isoformat()

    def same_day_entries(
        self,
        *,
        channel_id: str,
        date_ist: str | None = None,
        exclude_edition: str | None = None,
    ) -> list[dict[str, Any]]:
        day = date_ist or self.today_ist()
        out: list[dict[str, Any]] = []
        for e in self.entries:
            if e.get("channel_id") != channel_id:
                continue
            if e.get("date_ist") != day:
                continue
            if exclude_edition and e.get("edition") == exclude_edition:
                continue
            out.append(e)
        return out

    def find_same_day_duplicate(
        self,
        *,
        channel_id: str,
        story_id: str,
        headline: str,
        summary: str = "",
        date_ist: str | None = None,
        exclude_edition: str | None = None,
        similarity_threshold: float = 0.35,
    ) -> dict[str, Any] | None:
        """Return matching earlier same-day entry if *story_id* or topic overlaps significantly."""
        cand_tokens = set(_topic_tokens(f"{headline} {summary[:140]}"))
        for entry in self.same_day_entries(
            channel_id=channel_id,
            date_ist=date_ist,
            exclude_edition=exclude_edition,
        ):
            if entry.get("story_id") == story_id:
                return entry
            prev_tokens = set(entry.get("topic_tokens") or _topic_tokens(str(entry.get("headline") or "")))
            if _token_jaccard(cand_tokens, prev_tokens) >= similarity_threshold:
                return entry
        return None

    def record_edition_stories(
        self,
        *,
        channel_id: str,
        edition: str,
        stories: list[dict[str, Any]],
        date_ist: str | None = None,
    ) -> None:
        day = date_ist or self.today_ist()
        ts = datetime.now(UTC).isoformat()
        for st in stories:
            headline = str(st.get("headline") or "")
            summary = str(st.get("summary") or "")
            self.entries.append({
                "date_ist": day,
                "channel_id": channel_id,
                "edition": edition,
                "story_id": str(st.get("story_id") or ""),
                "headline": headline,
                "countries": list(st.get("countries") or []),
                "region": str(st.get("region") or "GLOBAL"),
                "topic_tokens": _topic_tokens(f"{headline} {summary[:140]}"),
                "is_update": bool(st.get("is_update", False)),
                "published_at": ts,
            })
        self.save()
