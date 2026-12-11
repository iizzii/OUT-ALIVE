"""Thin publisher adapter bridging NEWS246 Rescue outputs to existing YT/IG/FB uploaders + posted ledger."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

from src.publish.facebook import publish_facebook_reel_file
from src.publish.instagram import publish_instagram_reel_file
from src.publish.youtube import publish_youtube_video
from src.rescue.config import BRAND_NAME, OUTPUT_DIR, POSTED_PATH, WORK_DIR


def _build_youtube_meta(script_data: dict[str, Any]) -> dict[str, Any]:
    pm = script_data.get("publish_meta") or {}
    title = str(pm.get("yt_title") or f"{script_data.get('headline_title', BRAND_NAME)} #Shorts")[:95]
    if "#Shorts" not in title:
        title = f"{title[:86].rstrip()} #Shorts"
    desc = str(pm.get("yt_description") or "").strip()
    hashtags = ["#OutAlive", "#SurvivalStories", "#RealRescue", "#Shorts"]
    if "#OutAlive" not in desc:
        desc = f"{desc}\n\n{' '.join(hashtags)}".strip()
    return {
        "title": title,
        "description": desc,
        "hashtags": hashtags,
        "tags": ["out alive", "survival stories", "real rescue", "true story", "documentary", "shorts"],
    }


def _publish_youtube_safe(
    video_path: Path,
    thumb_path: Path,
    script_data: dict[str, Any],
    privacy: str = "public",
) -> dict[str, Any]:
    try:
        meta = _build_youtube_meta(script_data)
        return publish_youtube_video(
            final_mp4=video_path,
            thumb_jpg=thumb_path,
            meta=meta,
            privacy=privacy,
            config={"publishing": {"youtube": {"category_id": "25"}}},
        )
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:300]}


def _publish_instagram_safe(
    video_path: Path,
    caption: str,
    cover_path: Path | None = None,
) -> dict[str, Any]:
    try:
        return publish_instagram_reel_file(
            video_path=video_path,
            caption=caption,
            cover_path=cover_path if (cover_path and cover_path.is_file()) else None,
        )
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:300]}


def _publish_facebook_safe(video_path: Path, description: str) -> dict[str, Any]:
    try:
        return publish_facebook_reel_file(video_path=video_path, description=description)
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:300]}


def send_telegram_preview(video_path: Path, caption: str) -> dict[str, Any]:
    """Optional Telegram notification/preview (uses existing TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID)."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id or not video_path.is_file():
        return {"status": "skipped", "reason": "Telegram secrets or video missing"}
    import requests

    try:
        with video_path.open("rb") as fh:
            resp = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendVideo",
                data={"chat_id": chat_id, "caption": caption[:1000], "supports_streaming": "true"},
                files={"video": (video_path.name, fh, "video/mp4")},
                timeout=120,
            )
        print(f"[publisher_adapter] Telegram preview status={resp.status_code}")
        return {"status": "sent" if resp.ok else "error", "code": resp.status_code}
    except Exception as exc:
        safe = str(exc).replace(bot_token, "[REDACTED]")
        print(f"[publisher_adapter] Telegram preview warning: {safe[:240]}")
        return {"status": "error", "error": safe[:240]}


def send_telegram_text(text: str) -> dict[str, Any]:
    """Plain Telegram alert (pipeline blocked, publish results) so nobody has to open the IDE to know what happened."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id:
        return {"status": "skipped"}
    import requests

    try:
        resp = requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage",
                             data={"chat_id": chat_id, "text": text[:3900], "disable_web_page_preview": "true"}, timeout=30)
        return {"status": "sent" if resp.ok else "error", "code": resp.status_code}
    except Exception as exc:
        return {"status": "error", "error": str(exc).replace(bot_token, "[REDACTED]")[:200]}


def record_posted_rescue(
    script_data: dict[str, Any],
    publish_results: dict[str, Any],
    posted_path: Path = POSTED_PATH,
) -> None:
    """Append published story record with platform URLs/IDs into data/posted_rescues.json."""
    if posted_path.exists():
        try:
            ledger = json.loads(posted_path.read_text(encoding="utf-8"))
        except Exception:
            ledger = {"posted": []}
    else:
        ledger = {"posted": []}

    if not isinstance(ledger, dict) or not isinstance(ledger.get("posted"), list):
        ledger = {"posted": []}

    story_id = str(script_data.get("story_id") or "")
    existing_ids = {str(x.get("story_id") or "") for x in ledger["posted"] if isinstance(x, dict)}
    if story_id and story_id in existing_ids:
        return

    yt = publish_results.get("youtube") or {}
    ig = publish_results.get("instagram") or {}
    fb = publish_results.get("facebook") or {}

    record = {
        "story_id": story_id,
        "headline_title": script_data.get("headline_title", ""),
        "wikipedia_url": script_data.get("wikipedia_url", ""),
        "crisis_theme": script_data.get("crisis_theme", ""),
        "year": script_data.get("year", ""),
        "location": script_data.get("location", ""),
        "published_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "platforms": {
            "youtube_id": yt.get("video_id", ""),
            "youtube_url": f"https://youtube.com/shorts/{yt['video_id']}" if yt.get("video_id") else "",
            "instagram_id": ig.get("media_id", ""),
            "facebook_id": fb.get("video_id", ""),
            "facebook_url": fb.get("url", ""),
        },
    }
    ledger["posted"].append(record)
    posted_path.parent.mkdir(parents=True, exist_ok=True)
    posted_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[publisher_adapter] Recorded posted rescue '{story_id}' -> {posted_path}")


def publish_rescue_short(
    *,
    video_path: Path,
    script_path: Path,
    qa_report_path: Path,
    posted_path: Path = POSTED_PATH,
    privacy: str = "public",
    thumb_path: Path | None = None,
) -> dict[str, Any]:
    """Hard-gated publisher: refuses to publish unless output/qa_report.json has passed=true."""
    if not qa_report_path.is_file():
        raise RuntimeError(f"HARD BLOCK: QA report missing ({qa_report_path}). Refusing to publish.")
    qa_report = json.loads(qa_report_path.read_text(encoding="utf-8"))
    if not qa_report.get("passed"):
        raise RuntimeError(
            f"HARD BLOCK: QA report did not pass (score={qa_report.get('score')}). Refusing to publish."
        )
    if not video_path.is_file():
        raise FileNotFoundError(f"Missing final video: {video_path}")

    script_data = json.loads(script_path.read_text(encoding="utf-8"))
    pm = script_data.get("publish_meta") or {}
    ig_caption = str(pm.get("ig_caption") or pm.get("yt_description") or script_data.get("headline_title", ""))
    cover = thumb_path if (thumb_path and thumb_path.is_file()) else (video_path.parent / "qa_contact_sheet.jpg")

    yt_res = _publish_youtube_safe(video_path, cover, script_data, privacy=privacy)
    print(f"[publisher_adapter] YouTube   : {yt_res}")

    ig_res = _publish_instagram_safe(video_path, ig_caption, cover_path=None)
    print(f"[publisher_adapter] Instagram : {ig_res}")

    fb_res = _publish_facebook_safe(video_path, ig_caption)
    print(f"[publisher_adapter] Facebook  : {fb_res}")

    results = {"youtube": yt_res, "instagram": ig_res, "facebook": fb_res}
    any_published = bool(yt_res.get("video_id") or ig_res.get("media_id") or fb_res.get("video_id"))

    if any_published:
        record_posted_rescue(script_data, results, posted_path=posted_path)
    else:
        print("[publisher_adapter] WARNING: No social platform succeeded; skipping posted_rescues.json update.")

    yt_id = yt_res.get("video_id")
    lines = [f"[{BRAND_NAME}] {'Published' if any_published else 'Publish FAILED'}: {script_data.get('headline_title', '')}",
             f"YouTube: https://youtube.com/shorts/{yt_id}" if yt_id else f"YouTube: {yt_res.get('status') or yt_res.get('error', 'n/a')}",
             f"Instagram: {ig_res.get('media_id') or ig_res.get('status') or ig_res.get('error', 'n/a')}",
             f"Facebook: {fb_res.get('url') or fb_res.get('video_id') or fb_res.get('status') or fb_res.get('error', 'n/a')}"]
    send_telegram_text("\n".join(str(x) for x in lines))

    return {"any_published": any_published, "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="NEWS246 Rescue hard-gated social publisher adapter.")
    parser.add_argument("--video", type=Path, default=OUTPUT_DIR / "final.mp4")
    parser.add_argument("--script", type=Path, default=WORK_DIR / "script.json")
    parser.add_argument("--qa-report", type=Path, default=OUTPUT_DIR / "qa_report.json")
    parser.add_argument("--posted", type=Path, default=POSTED_PATH)
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    args = parser.parse_args()

    out = publish_rescue_short(
        video_path=args.video,
        script_path=args.script,
        qa_report_path=args.qa_report,
        posted_path=args.posted,
        privacy=args.privacy,
    )
    if not out["any_published"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
