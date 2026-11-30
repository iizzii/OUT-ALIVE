"""Publish an already-rendered & QA-approved News246 briefing artifact to YouTube Shorts + Instagram Reels."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

from src.config import load_all_channels
from src.publish.instagram import publish_instagram_reel_file
from src.publish.viral_optimizer import post_ig_first_comment, post_yt_first_comment
from src.run_daily import (
    _IST,
    _publish_youtube_for_channel,
    _resolve_target_utc_for_ist,
    _wait_until_utc,
)
from src.state.store import ChannelState, PublishedHistoryStore


def _find_first(root: Path, pattern: str) -> Path | None:
    matches = sorted(root.rglob(pattern))
    return matches[0] if matches else None


def publish_rendered_artifact(
    artifact_dir: Path,
    *,
    channel_id: str = "global",
    publish_target: str = "all_socials",
    privacy: str = "public",
    wait_ist: str = "",
) -> int:
    """Publish a pre-rendered ``.mp4`` + ``.viral_package.json`` + ``_cover.jpg`` artifact with optional exact IST release gate."""
    mp4 = _find_first(artifact_dir, "*.mp4")
    if mp4 is None:
        raise FileNotFoundError(f"No .mp4 found under {artifact_dir}")
    viral_json = _find_first(artifact_dir, "*.viral_package.json")
    cover_jpg = _find_first(artifact_dir, "*_cover.jpg")

    viral_data: dict[str, Any] = {}
    if viral_json and viral_json.exists():
        viral_data = json.loads(viral_json.read_text(encoding="utf-8"))

    channels = load_all_channels(Path("config/channels"))
    ch = channels[channel_id]
    state = ChannelState(ch.id)
    history = PublishedHistoryStore(Path("state/published_history.json"))
    now_utc = dt.datetime.now(dt.UTC)
    today_ist = history.today_ist(now_utc)

    edition_id = str(viral_data.get("edition_id") or mp4.stem.split("_")[0] or "morning")
    yt_title = str(viral_data.get("yt_title") or f"{ch.name} Briefing")
    yt_description = str(viral_data.get("yt_description") or f"{ch.name} global news briefing.")
    yt_hashtags = list(viral_data.get("yt_hashtags") or ch.hashtags)
    yt_tags = list(viral_data.get("yt_tags") or [h.lstrip("#") for h in yt_hashtags])
    yt_first_comment = str(viral_data.get("yt_first_comment") or "")
    ig_caption = str(viral_data.get("ig_caption") or yt_description[:2000])
    ig_first_comment = str(viral_data.get("ig_first_comment") or "")

    target_utc = _resolve_target_utc_for_ist(wait_ist) if wait_ist.strip() else None
    do_yt = publish_target in ("all_socials", "youtube_only")
    do_ig = publish_target in ("all_socials", "instagram_only")

    if target_utc is not None:
        _wait_until_utc(target_utc, lead_seconds=90.0 if do_ig else 15.0, label=f"artifact/{edition_id}")

    ig_res: dict[str, Any] = {}
    yt_res: dict[str, Any] = {}

    if do_ig:
        ig_res = publish_instagram_reel_file(
            video_path=mp4,
            caption=ig_caption,
            cover_path=cover_jpg,
            wait_until_utc=target_utc,
        )
        print(f"[{ch.id}] Instagram Reels publish result: {ig_res}")
        if ig_res.get("media_id") and ig_first_comment:
            ig_cmt = post_ig_first_comment(str(ig_res["media_id"]), ig_first_comment)
            print(f"[{ch.id}] Instagram first comment result: {ig_cmt}")

    if do_yt:
        if target_utc is not None:
            _wait_until_utc(target_utc, lead_seconds=10.0, label=f"artifact/{edition_id} YouTube")
        meta = {
            "title": f"{yt_title} #Shorts"[:95],
            "description": yt_description,
            "hashtags": yt_hashtags,
            "tags": yt_tags,
        }
        thumb = cover_jpg if (cover_jpg and cover_jpg.exists()) else mp4
        yt_res = _publish_youtube_for_channel(ch, mp4, thumb, meta, privacy)
        print(f"[{ch.id}] YouTube upload result: {yt_res}")
        if yt_res.get("video_id") and yt_first_comment:
            yt_cmt = post_yt_first_comment(str(yt_res["video_id"]), yt_first_comment)
            print(f"[{ch.id}] YouTube first comment result: {yt_cmt}")

    yt_vid_id = str(yt_res.get("video_id") or "")
    ig_media_id = str(ig_res.get("media_id") or "")
    if yt_vid_id or ig_media_id:
        pub_id = yt_vid_id or f"ig:{ig_media_id}"
        state.record_success(mp4.stem, pub_id, yt_title)
        pub_ed_map = state.data.setdefault("published_editions", {})
        day_list = pub_ed_map.setdefault(today_ist, [])
        if edition_id not in day_list:
            day_list.append(edition_id)
        state.save()

        bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if bot_token and chat_id:
            import requests

            pub_ist_now = dt.datetime.now(dt.UTC).astimezone(_IST).strftime("%I:%M %p IST")
            lines = [f"LIVE PUBLISHED ({ch.name} • {edition_id.upper()} • {pub_ist_now})"]
            if yt_vid_id:
                lines.append(f"YouTube ({yt_res.get('privacy', privacy)}): https://youtube.com/shorts/{yt_vid_id}")
            if ig_media_id:
                lines.append(f"Instagram Reel ID: {ig_media_id}")
            try:
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    json={"chat_id": chat_id, "text": "\n".join(lines)},
                    timeout=30,
                )
            except Exception as exc:
                print(f"[{ch.id}] Telegram notice warning: {str(exc).replace(bot_token, '[REDACTED]')}")
        return 0

    print(f"[{ch.id}] No platform publish succeeded (yt={yt_res}, ig={ig_res}).")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish pre-rendered News246 briefing artifact.")
    parser.add_argument("--artifact-dir", required=True)
    parser.add_argument("--channel", default="global")
    parser.add_argument(
        "--publish-target",
        default="all_socials",
        choices=["all_socials", "youtube_only", "instagram_only"],
    )
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    parser.add_argument("--wait-ist", default="", help="Optional exact HH:MM IST release gate (leave blank for immediate)")
    args = parser.parse_args()
    raise SystemExit(
        publish_rendered_artifact(
            Path(args.artifact_dir),
            channel_id=args.channel,
            publish_target=args.publish_target,
            privacy=args.privacy,
            wait_ist=args.wait_ist,
        )
    )


if __name__ == "__main__":
    main()
