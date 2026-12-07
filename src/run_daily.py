"""NEWS246 Single-Story Full-Bleed 9:16 Cyber, Scams & Tech Alerts Daily Runner."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from src.audio import build_broadcast_audio
from src.broll import fetch_broll_clips
from src.capture import capture_article_cards
from src.config import ChannelConfig, load_all_channels
from src.publish.facebook import publish_facebook_reel_file
from src.publish.instagram import publish_instagram_reel_file
from src.render import render_broadcast_short
from src.scraper import fetch_top_alert_story
from src.script_gen import generate_alert_script
from src.state.store import ChannelState, PublishedHistoryStore

log = logging.getLogger(__name__)
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _publish_youtube_for_channel(
    ch: ChannelConfig,
    out_mp4: Path,
    thumb_jpg: Path,
    meta: dict[str, Any],
    privacy: str,
) -> dict[str, Any]:
    """Publish to YouTube using per-channel secret env vars when present, else default YT_* vars."""
    from pipeline.publisher import _publish_youtube

    env_overrides = {
        "YT_CLIENT_ID": os.environ.get(ch.secrets.client_id, "").strip(),
        "YT_CLIENT_SECRET": os.environ.get(ch.secrets.client_secret, "").strip(),
        "YT_REFRESH_TOKEN": os.environ.get(ch.secrets.refresh_token, "").strip(),
    }
    saved: dict[str, str | None] = {}
    try:
        if all(env_overrides.values()):
            for k, v in env_overrides.items():
                saved[k] = os.environ.get(k)
                os.environ[k] = v
        return _publish_youtube(
            final_mp4=out_mp4,
            thumb_jpg=thumb_jpg,
            meta=meta,
            privacy=privacy,
            config={"publishing": {"youtube": {"category_id": str(ch.category_id)}}},
        )
    finally:
        for k, orig in saved.items():
            if orig is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = orig


def _send_telegram_video(mp4_path: Path, caption: str) -> None:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id or not mp4_path.exists():
        return
    import requests

    try:
        with mp4_path.open("rb") as fh:
            resp = requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendVideo",
                data={"chat_id": chat_id, "caption": caption[:1000], "supports_streaming": "true"},
                files={"video": (mp4_path.name, fh, "video/mp4")},
                timeout=120,
            )
        print(f"[telegram] sendVideo status={resp.status_code}")
    except Exception as exc:
        print(f"[telegram] preview upload warning: {str(exc).replace(bot_token, '[REDACTED]')}")


def _send_telegram_message(text: str) -> None:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id:
        return
    import requests

    with contextlib.suppress(Exception):
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:3800]},
            timeout=25,
        )


def _build_social_metadata(story_dict: dict[str, Any], script_dict: dict[str, Any]) -> dict[str, Any]:
    badge = str(script_dict["alert_badge"]).upper()
    headline = str(script_dict["lower_third_headline"])
    title = f"{badge}: {headline} #Shorts"[:95]
    hashtags = ["#CyberSecurity", "#ScamAlert", "#TechNews", "#NEWS246", "#Shorts"]
    description = (
        f"{script_dict['hook']}\n\n"
        f"{script_dict['mechanism']}\n\n"
        f"{script_dict['action']}\n\n"
        f"Source: {story_dict['source_name']} ({story_dict['url']})\n\n"
        + " ".join(hashtags)
    )
    ig_caption = (
        f"{badge}: {headline}\n\n"
        f"{script_dict['hook']} {script_dict['action']}\n\n"
        f"Source: {story_dict['source_name']}\n"
        "#CyberSecurity #ScamAlert #TechAlerts #InfoSec #NEWS246"
    )
    return {
        "title": title,
        "description": description,
        "ig_caption": ig_caption,
        "hashtags": hashtags,
        "tags": ["cybersecurity", "scam alert", "tech news", "data breach", "security alert", "news246", "shorts"],
    }


def run_single_alert_pipeline(
    *,
    channel_id: str = "global",
    dry_run: bool = True,
    publish_target: str = "all_socials",
    privacy: str = "public",
    state_dir: Path = Path("state"),
    output_root: Path = Path("output/cyber_alerts"),
) -> int:
    """Execute end-to-end single-story 9:16 Cyber, Scams & Tech Alerts pipeline."""
    channels = load_all_channels(Path("config/channels"))
    ch = channels.get(channel_id) or next(iter(channels.values()))

    now_utc = dt.datetime.now(dt.UTC)
    today_ist = PublishedHistoryStore.today_ist(now_utc)
    run_slug = f"alert_{now_utc.strftime('%Y%m%d_%H%M%S')}"
    out_dir = output_root
    work_dir = out_dir / f".work_{run_slug}"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    state = ChannelState(ch.id, state_dir=state_dir)
    history = PublishedHistoryStore(state_dir / "published_history.json")

    try:
        # 1. Single-story Cyber/Scams/Tech scraper + history dedupe
        story, dead_feeds = fetch_top_alert_story(channel_id=ch.id, state_dir=state_dir)
        print(f"[1/6 scraper] Selected story ({story.source_name}, score={story.rank_score:.1f}): {story.title}")
        if dead_feeds:
            print(f"[1/6 scraper] Skipped unreachable feeds: {len(dead_feeds)}")

        # 2. Broadcast script generation + deterministic QA
        script = generate_alert_script(story)
        print(
            f"[2/6 script] QA PASS | words={script.word_count} | badge='{script.alert_badge}' | "
            f"lower_third='{script.lower_third_headline}' ({len(script.lower_third_headline)} chars) | "
            f"pixabay={script.pixabay_queries}"
        )

        # 3. Playwright article capture + yellow highlight card + logo
        capture = capture_article_cards(story, script.highlight_phrase, work_dir / "capture")
        print(
            f"[3/6 capture] fallback={capture.used_fallback_card} | logo={'yes' if capture.logo_png else 'no'} | "
            f"note={capture.capture_note}"
        )

        # 4. Pixabay Video API B-roll fetch + 9:16 30fps normalization
        broll_clips = fetch_broll_clips(script.pixabay_queries, work_dir / "broll", target_count=4)
        print(f"[4/6 broll] Prepared {len(broll_clips)} full-bleed 1080x1920 30fps clips")

        # 5. edge-tts voiceover + synced safe-zone .ass captions + ducked music & SFX + 1.5s tail
        audio = build_broadcast_audio(
            full_text=script.full_narration,
            highlight_phrase=script.highlight_phrase,
            hook_text=script.hook,
            work_dir=work_dir / "audio",
        )
        print(
            f"[5/6 audio] speech={audio.speech_duration_sec:.2f}s | total={audio.total_duration_sec:.2f}s "
            f"(+1.5s tail) | highlight_at={audio.highlight_start_sec:.2f}s | bed={audio.bed_used}"
        )

        # 6. Full-bleed 9:16 3-element FFmpeg compositor + ffprobe verification
        out_mp4 = out_dir / f"{run_slug}.mp4"
        final_mp4, probe = render_broadcast_short(
            story=story,
            script=script,
            capture=capture,
            broll_clips=broll_clips,
            audio=audio,
            out_mp4=out_mp4,
            work_dir=work_dir / "render",
        )

        # Persist script + QA artifact JSONs alongside final MP4
        payload = {
            "run_slug": run_slug,
            "date_ist": today_ist,
            "story": story.to_dict(),
            "script": {
                **script.model_dump(),
                "full_narration": script.full_narration,
                "word_count": script.word_count,
            },
            "capture": {
                "used_fallback_card": capture.used_fallback_card,
                "has_logo": capture.logo_png is not None,
                "note": capture.capture_note,
            },
            "audio": {
                "speech_duration_sec": round(audio.speech_duration_sec, 2),
                "total_duration_sec": round(audio.total_duration_sec, 2),
                "highlight_start_sec": audio.highlight_start_sec,
                "bed_used": audio.bed_used,
            },
            "ffprobe": probe,
        }
        script_json = out_dir / f"{run_slug}.script.json"
        script_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        print("\n=== NEWS246 SINGLE-STORY QA SUMMARY ===")
        print(f"  Video      : {final_mp4} ({probe['width']}x{probe['height']}, {probe['duration_sec']}s, {probe['size_bytes'] / 1e6:.2f} MB)")
        print(f"  Script JSON: {script_json}")
        print(f"  Story      : [{story.source_name}] {story.title}")
        print(f"  Badge/L3   : {script.alert_badge} | {script.lower_third_headline}")
        print(f"  Words      : {script.word_count} words | Dry-Run: {dry_run}")

        meta = _build_social_metadata(story.to_dict(), script.model_dump())

        if dry_run or publish_target == "telegram_only":
            _send_telegram_video(
                final_mp4,
                f"[DRY RUN] {script.alert_badge}: {script.lower_third_headline}\nSource: {story.source_name} | {probe['duration_sec']}s",
            )
            return 0

        # Live upload to YouTube, Instagram, and Facebook (reusing existing auth & secrets)
        do_yt = publish_target in ("all_socials", "youtube_only")
        do_ig = publish_target in ("all_socials", "instagram_only")
        do_fb = publish_target in ("all_socials", "facebook_only")

        yt_res: dict[str, Any] = {}
        ig_res: dict[str, Any] = {}
        fb_res: dict[str, Any] = {}

        if do_yt:
            yt_res = _publish_youtube_for_channel(ch, final_mp4, capture.highlighted_card_png, meta, privacy)
            print(f"[publish] YouTube result: {yt_res}")
        if do_ig:
            ig_res = publish_instagram_reel_file(video_path=final_mp4, caption=meta["ig_caption"])
            print(f"[publish] Instagram result: {ig_res}")
        if do_fb:
            fb_res = publish_facebook_reel_file(video_path=final_mp4, description=meta["ig_caption"])
            print(f"[publish] Facebook result: {fb_res}")

        yt_id = str(yt_res.get("video_id") or "")
        ig_id = str(ig_res.get("media_id") or "")
        fb_id = str(fb_res.get("video_id") or "")

        if yt_id or ig_id or fb_id:
            pub_id = yt_id or (f"ig:{ig_id}" if ig_id else f"fb:{fb_id}")
            state.record_success(story.story_id, pub_id, story.title)
            history.record_edition_stories(
                channel_id=ch.id,
                edition="cyber_alert",
                date_ist=today_ist,
                stories=[
                    {
                        "story_id": story.story_id,
                        "headline": story.title,
                        "summary": story.summary,
                        "url": story.url,
                        "source_name": story.source_name,
                    }
                ],
            )
            lines = [f"LIVE PUBLISHED (NEWS246 {script.alert_badge}) — {script.lower_third_headline}"]
            if yt_id:
                lines.append(f"YouTube: https://youtube.com/shorts/{yt_id}")
            if ig_id:
                lines.append(f"Instagram Reel ID: {ig_id}")
            if fb_id:
                lines.append(f"Facebook Reel: https://www.facebook.com/reel/{fb_id}")
            _send_telegram_message("\n".join(lines))
            return 0

        print(f"[publish] ERROR: All social uploads failed (yt={yt_res}, ig={ig_res}, fb={fb_res}).")
        state.record_failure()
        return 1
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="NEWS246 single-story 9:16 Cyber, Scams & Tech Alerts runner.")
    parser.add_argument("--channel", default="global")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--publish-target",
        default="all_socials",
        choices=["all_socials", "youtube_only", "instagram_only", "facebook_only", "telegram_only"],
    )
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    args = parser.parse_args()

    rc = run_single_alert_pipeline(
        channel_id=args.channel,
        dry_run=args.dry_run,
        publish_target=args.publish_target,
        privacy=args.privacy,
    )
    sys.exit(rc)


if __name__ == "__main__":
    main()
