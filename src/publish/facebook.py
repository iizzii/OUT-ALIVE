"""Optional Facebook Page Reels uploader via Meta Graph API (skips gracefully when unconfigured)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests

GRAPH_BASE = "https://graph.facebook.com/v21.0"


def publish_facebook_reel_file(
    video_path: Path,
    description: str,
) -> dict[str, Any]:
    """Upload a 9:16 MP4 Reel to a Facebook Page using FACEBOOK_PAGE_ID + FACEBOOK_ACCESS_TOKEN."""
    page_id = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
    token = (
        os.environ.get("FACEBOOK_ACCESS_TOKEN", "").strip()
        or os.environ.get("IG_ACCESS_TOKEN", "").strip()
    )
    if not page_id or not token:
        return {"status": "skipped", "reason": "FACEBOOK_PAGE_ID or token not set"}
    if not video_path.exists():
        return {"status": "error", "error": f"video missing: {video_path}"}

    try:
        # Step 1: Initialize Reels upload session
        init_r = requests.post(
            f"{GRAPH_BASE}/{page_id}/video_reels",
            data={"upload_phase": "start", "access_token": token},
            timeout=30,
        )
        init_data = init_r.json()
        if init_r.status_code != 200 or not init_data.get("video_id"):
            return {"status": "error", "stage": "start", "response": init_data}

        video_id = str(init_data["video_id"])
        upload_url = str(init_data.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{video_id}")
        file_bytes = video_path.read_bytes()

        # Step 2: Upload binary MP4 payload
        up_r = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(len(file_bytes)),
                "Content-Type": "application/octet-stream",
            },
            data=file_bytes,
            timeout=180,
        )
        if up_r.status_code not in (200, 201):
            return {"status": "error", "stage": "upload", "code": up_r.status_code, "body": up_r.text[:300]}

        # Step 3: Finalize and publish
        fin_r = requests.post(
            f"{GRAPH_BASE}/{page_id}/video_reels",
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": description[:2000],
                "access_token": token,
            },
            timeout=60,
        )
        fin_data = fin_r.json()
        if fin_r.status_code != 200 or not fin_data.get("success", True):
            return {"status": "error", "stage": "finish", "response": fin_data}
        return {"status": "published", "video_id": video_id, "url": f"https://www.facebook.com/reel/{video_id}"}
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:300]}
