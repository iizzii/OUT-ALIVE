"""Pre-publish and post-publish viral optimization for YouTube Shorts & Instagram Reels."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import requests

GRAPH_BASE = "https://graph.facebook.com/v21.0"


@dataclass
class ViralPackage:
    yt_title: str
    yt_description: str
    yt_tags: list[str]
    ig_caption: str
    ig_first_comment: str
    yt_first_comment: str


def build_viral_package(
    headline: str,
    summary: str,
    source_name: str,
    source_url: str,
    image_credit: str,
    hashtags: list[str],
    keywords: list[str] | None = None,
) -> ViralPackage:
    """Build platform-native metadata + engagement prompts for YouTube & Instagram."""
    clean_hl = headline.strip()[:60]
    kw = [k.strip() for k in (keywords or []) if k.strip()][:5]
    tags = list(dict.fromkeys([h.lstrip("#") for h in hashtags] + kw))[:12]

    yt_desc = (
        f"{summary.strip()}\n\n"
        f"Source: {source_name} ({source_url})\n"
        f"Image: {image_credit}\n\n"
        f"AI-generated script, voice, and anchor from the listed source.\n"
        + " ".join(hashtags[:5])
    )

    ig_tags = " ".join(hashtags[:10])
    ig_caption = (
        f"{clean_hl}\n\n"
        f"What's your take on this? Drop it below 👇\n\n"
        f"{ig_tags}"
    )

    first_comment = (
        f"Full reporting via {source_name}: {source_url}\n"
        f"How do you think this plays out?"
    )

    return ViralPackage(
        yt_title=clean_hl,
        yt_description=yt_desc,
        yt_tags=tags,
        ig_caption=ig_caption,
        ig_first_comment=first_comment,
        yt_first_comment=first_comment,
    )


def post_ig_first_comment(media_id: str, comment_text: str) -> dict[str, Any]:
    """Post an engagement/source comment immediately after Instagram Reel publish."""
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token or not media_id:
        return {"status": "skipped", "reason": "missing token or media_id"}
    r = requests.post(
        f"{GRAPH_BASE}/{media_id}/comments",
        data={"message": comment_text[:2200], "access_token": token},
        timeout=20,
    )
    if r.ok:
        return {"status": "posted", "comment_id": r.json().get("id")}
    return {"status": "failed", "code": r.status_code, "body": r.text[:200]}
