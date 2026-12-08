"""YouTube Data API v3 refresh-token OAuth uploader (extracted intact from NEWS246)."""

from __future__ import annotations

import datetime as dt
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def publish_youtube_video(
    final_mp4: Path,
    thumb_jpg: Path,
    meta: dict[str, Any],
    privacy: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Upload video to YouTube Data API v3 using refresh-token OAuth."""
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not all([cid, csec, rtok]):
        return {"status": "skipped", "reason": "YouTube OAuth secrets missing"}

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
    )
    yt = build("youtube", "v3", credentials=creds)
    expected_cid = os.environ.get("YT_EXPECTED_CHANNEL_ID", "").strip()
    try:
        ch_resp = yt.channels().list(part="snippet", mine=True).execute()
        items = ch_resp.get("items") or []
        if items:
            actual_cid = str(items[0].get("id") or "")
            actual_title = str(items[0].get("snippet", {}).get("title") or "")
            log.info("Authenticated YouTube channel: '%s' (id=%s)", actual_title, actual_cid)
            if expected_cid and actual_cid != expected_cid:
                raise RuntimeError(
                    f"YouTube channel mismatch! Authenticated as '{actual_title}' ({actual_cid}), "
                    f"expected YT_EXPECTED_CHANNEL_ID='{expected_cid}'. Aborting upload."
                )
    except RuntimeError:
        raise
    except Exception as exc:
        if expected_cid:
            raise RuntimeError(
                f"Cannot verify YT_EXPECTED_CHANNEL_ID='{expected_cid}' (token likely missing youtube.readonly/force-ssl scope): {exc}"
            ) from exc
        log.warning("Skipping YouTube channel identity pre-check (insufficient read scope): %s", exc)

    yt_cfg = config.get("publishing", {}).get("youtube", {})
    raw_tags = meta.get("hashtags") or meta.get("tags") or []
    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"][:5000],
            "tags": [str(t).lstrip("#") for t in raw_tags if str(t).strip()],
            "categoryId": str(yt_cfg.get("category_id", "25")),
        },
        "status": {
            "privacyStatus": privacy,
            "containsSyntheticMedia": True,
        },
    }
    media = MediaFileUpload(str(final_mp4), mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = req.execute()
    vid_id = resp.get("id")
    actual_privacy = resp.get("status", {}).get("privacyStatus", privacy)
    if privacy == "public" and actual_privacy != "public":
        log.warning(
            "YouTube forced upload %s to '%s' (unverified API project restriction).",
            vid_id,
            actual_privacy,
        )

    if vid_id and thumb_jpg.exists() and thumb_jpg.stat().st_size > 0:
        try:
            yt.thumbnails().set(
                videoId=vid_id,
                media_body=MediaFileUpload(str(thumb_jpg), mimetype="image/jpeg"),
            ).execute()
        except Exception as exc:
            log.warning("Thumbnail upload failed: %s", exc)

    return {
        "status": "uploaded",
        "video_id": vid_id,
        "privacy": actual_privacy,
        "requested_privacy": privacy,
        "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
