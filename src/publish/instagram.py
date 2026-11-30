"""Instagram Reels publisher via Meta Graph API v21.0."""

from __future__ import annotations

import os
import time
from typing import Any

import requests

GRAPH_BASE = "https://graph.facebook.com/v21.0"


def publish_instagram_reel(video_url: str, caption: str) -> dict[str, Any]:
    """Publish a Reel to Instagram from a public HTTPS `video_url`."""
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not ig_user_id or not token:
        return {"status": "skipped", "reason": "IG_USER_ID or IG_ACCESS_TOKEN missing"}

    # 1. Create Reel media container
    r1 = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "access_token": token,
        },
        timeout=30,
    )
    r1.raise_for_status()
    creation_id = r1.json()["id"]

    # 2. Poll container status until FINISHED
    for _ in range(24):
        st = requests.get(
            f"{GRAPH_BASE}/{creation_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=15,
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            return {"status": "failed", "error": st}
        time.sleep(5)

    # 3. Publish Reel
    r2 = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    r2.raise_for_status()
    return {"status": "published", "media_id": r2.json().get("id")}
