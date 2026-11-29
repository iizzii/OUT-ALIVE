"""Stage 7/8: End-to-end daily 60s multi-story Global News Briefing runner with QA gate."""

from __future__ import annotations

import argparse
import datetime as dt
import os
from pathlib import Path
from typing import Any

from src.config import ChannelConfig, load_all_channels
from src.images.sourcer import generate_region_map_visual, search_wikimedia_commons
from src.news.fetcher import fetch_and_rank, select_diverse_briefing_stories
from src.qa.briefing_qa import BriefingQAReport, validate_briefing_export
from src.render.news_composer import compose_briefing_short
from src.script.writer import BriefingScript, write_and_verify_briefing
from src.state.store import ChannelState
from src.voice.tts import (
    WordTiming,
    build_broadcast_audio_mix,
    synthesize_briefing_segment,
)

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _is_due_for_schedule(
    ch: ChannelConfig,
    state: ChannelState,
    *,
    now_utc: dt.datetime | None = None,
    window_minutes: int = 20,
    min_gap_minutes: int = 90,
) -> tuple[bool, str]:
    """Return ``(due, reason)`` based on IST posting_times_ist, daily cap, and cooldown."""
    cur_utc = now_utc or dt.datetime.now(dt.UTC)
    if cur_utc.tzinfo is None:
        cur_utc = cur_utc.replace(tzinfo=dt.UTC)
    cur_ist = cur_utc.astimezone(_IST)
    today_ist = cur_ist.date()

    published_today = 0
    latest_pub: dt.datetime | None = None
    for entry in state.data.get("stories", []):
        ts_raw = entry.get("published_at")
        if not ts_raw:
            continue
        try:
            ts = dt.datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=dt.UTC)
            if ts.astimezone(_IST).date() == today_ist:
                published_today += 1
            if latest_pub is None or ts > latest_pub:
                latest_pub = ts
        except ValueError:
            continue

    if published_today >= ch.shorts_per_day:
        return False, f"daily cap reached ({published_today}/{ch.shorts_per_day} IST)"
    if latest_pub is not None and (cur_utc - latest_pub).total_seconds() < min_gap_minutes * 60:
        return False, f"cooldown active (last published < {min_gap_minutes}m ago)"

    cur_mins = cur_ist.hour * 60 + cur_ist.minute
    for slot in ch.posting_times_ist:
        if ":" not in slot:
            continue
        hh_s, mm_s = slot.split(":", 1)
        slot_mins = int(hh_s) * 60 + int(mm_s)
        diff = abs(cur_mins - slot_mins)
        diff = min(diff, 1440 - diff)
        if diff <= window_minutes:
            return True, f"matched IST slot {slot}"

    return False, f"outside IST posting windows {ch.posting_times_ist} (now={cur_ist.strftime('%H:%M')} IST)"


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


def _source_briefing_visuals(
    briefing: BriefingScript,
    ch: ChannelConfig,
    work_dir: Path,
) -> tuple[list[Path], list[str]]:
    """Source high-res Wikimedia photos or clean zero-text region radar maps for every segment."""
    bg_images: list[Path] = []
    credits: list[str] = []

    hook_map = generate_region_map_visual(
        region_tag="GLOBAL",
        accent_hex=ch.accent_color,
        out_path=work_dir / "bg_hook_global.jpg",
    )
    bg_images.append(hook_map.path)

    for idx, st in enumerate(briefing.stories):
        found = search_wikimedia_commons(st.visual_prompt_or_map_focus, limit=1)
        if not found:
            found = search_wikimedia_commons(st.short_headline, limit=1)
        if found:
            bg_images.append(found[0].path)
            credits.append(f"{st.region_tag}: {found[0].author} ({found[0].license_name})")
        else:
            reg_map = generate_region_map_visual(
                region_tag=st.region_tag,
                accent_hex=st.accent_color,
                out_path=work_dir / f"bg_story_{idx}_{st.region_tag.lower().replace(' ', '_')}.jpg",
            )
            bg_images.append(reg_map.path)
            credits.append(f"{st.region_tag}: Editorial Region Map")

    signoff_map = generate_region_map_visual(
        region_tag="GLOBAL",
        accent_hex=ch.accent_color,
        out_path=work_dir / "bg_signoff_global.jpg",
    )
    bg_images.append(signoff_map.path)
    return bg_images, credits


def _build_briefing_audio(
    briefing: BriefingScript,
    ch: ChannelConfig,
    work_dir: Path,
    *,
    rate: str = "+6%",
) -> tuple[Path, list[tuple[float, float]], list[WordTiming], float]:
    """Synthesize hook + stories + signoff segments and mix broadcast -14 LUFS master WAV."""
    texts = [
        ("hook", briefing.hook_text),
        *((f"story_{i}", st.narration_text) for i, st in enumerate(briefing.stories)),
        ("signoff", briefing.signoff_text),
    ]
    segment_wavs: list[tuple[Path, list[WordTiming]]] = []
    for seg_name, seg_text in texts:
        wav_p, _seg_dur, words = synthesize_briefing_segment(
            display_text=seg_text,
            voice=ch.voice,
            out_wav=work_dir / f"seg_{seg_name}.wav",
            fallback_voice=ch.voice_fallback,
            language=ch.language,
            rate=rate,
            max_silence_sec=0.25,
        )
        segment_wavs.append((wav_p, words))

    return build_broadcast_audio_mix(
        segment_wavs=segment_wavs,
        out_wav=work_dir / "briefing_master.wav",
    )


def run_channel_daily(
    channel_id: str,
    dry_run: bool = True,
    privacy: str = "private",
    *,
    respect_schedule: bool = False,
) -> int:
    channels = load_all_channels(Path("config/channels"))
    if channel_id not in channels:
        raise ValueError(f"Unknown channel '{channel_id}'. Valid channels: {sorted(channels)}")

    ch = channels[channel_id]
    state = ChannelState(ch.id)
    if state.data.get("paused"):
        print(f"[{ch.id}] Channel is paused (circuit breaker). Skipping.")
        return 0

    if respect_schedule:
        due, reason = _is_due_for_schedule(ch, state)
        if not due:
            print(f"[{ch.id}] Schedule skip: {reason}")
            return 0
        print(f"[{ch.id}] Schedule active: {reason}")

    target_n = ch.stories_per_briefing
    stories, dead = fetch_and_rank(ch, hours=24, limit=14, seen_ids=state.seen_ids)
    if dead:
        print(f"[{ch.id}] Dead feeds: {dead}")
    if len(stories) < target_n:
        print(f"[{ch.id}] Only {len(stories)} unseen 24h stories; expanding to 48h window...")
        stories, _ = fetch_and_rank(ch, hours=48, limit=14, seen_ids=state.seen_ids)
    if len(stories) < target_n:
        print(f"[{ch.id}] Expanding to include recent stories to fill {target_n}-story briefing...")
        stories, _ = fetch_and_rank(ch, hours=48, limit=14, seen_ids=None)
    if len(stories) < 3:
        print(f"[{ch.id}] Insufficient stories found ({len(stories)} < 3).")
        state.record_failure()
        return 1

    selected_stories = select_diverse_briefing_stories(stories, count=target_n)
    print(f"[{ch.id}] Selected {len(selected_stories)} geographically diverse stories:")
    for idx, st in enumerate(selected_stories, 1):
        srcs = ", ".join(s.name for s in st.sources[:2])
        print(f"  {idx}. [{st.region}] {st.headline} (sources: {srcs})")

    prev_hooks = [str(s.get("headline") or "") for s in state.data.get("stories", [])[-5:] if s.get("headline")]
    now_utc = dt.datetime.now(dt.UTC)
    run_slug = f"briefing_{now_utc.strftime('%Y%m%d_%H%M%S')}"
    out_dir = Path("output") / ch.id
    out_dir.mkdir(parents=True, exist_ok=True)

    qa_feedback = ""
    briefing: BriefingScript | None = None
    qa_report: BriefingQAReport | None = None
    out_mp4 = out_dir / f"{run_slug}.mp4"
    bg_images: list[Path] = []
    credits: list[str] = []

    for qa_attempt in range(2):
        work_dir = out_dir / f"{run_slug}_work_{qa_attempt}"
        work_dir.mkdir(parents=True, exist_ok=True)
        print(
            f"[{ch.id}] Briefing production attempt {qa_attempt + 1}/2 "
            f"(target={len(selected_stories)} stories, window={ch.min_duration_sec:.0f}-{ch.max_duration_sec:.0f}s)..."
        )
        briefing, _ver = write_and_verify_briefing(
            selected_stories,
            ch,
            previous_hooks=prev_hooks,
            target_stories=len(selected_stories),
            extra_feedback=qa_feedback,
        )
        if briefing is None:
            print(f"[{ch.id}] Briefing script failed fact-check verification on attempt {qa_attempt + 1}.")
            qa_feedback = "Ensure every claim is strictly supported by the provided source excerpts and keep total word count 135-155 words."
            continue

        print(
            f"[{ch.id}] Verified {len(briefing.stories)}-story briefing "
            f"({briefing.total_word_count} words): hook='{briefing.hook_text}'"
        )
        for idx, bst in enumerate(briefing.stories, 1):
            print(f"  Story {idx}: [{bst.region_tag}] {bst.short_headline} | callout='{bst.data_callout}' | {bst.source_badge}")

        bg_images, credits = _source_briefing_visuals(briefing, ch, work_dir)
        print(f"[{ch.id}] Synthesizing broadcast voiceover ({ch.voice}) + TV news opening theme & -14 LUFS mix...")
        master_wav, seg_bounds, word_timings, audio_dur = _build_briefing_audio(
            briefing, ch, work_dir, rate="+6%"
        )

        # If narration ran marginally over max_duration_sec, re-pace cleanly at +11% before full video render
        if audio_dur > ch.max_duration_sec and audio_dur <= ch.max_duration_sec + 6.0:
            print(f"[{ch.id}] Audio ran {audio_dur:.2f}s (> {ch.max_duration_sec:.0f}s); tightening cadence to +11%...")
            master_wav, seg_bounds, word_timings, audio_dur = _build_briefing_audio(
                briefing, ch, work_dir, rate="+11%"
            )

        print(f"[{ch.id}] Composing 1080x1920 30fps safe-zone motion briefing ({audio_dur:.2f}s)...")
        out_mp4, layout_manifest = compose_briefing_short(
            briefing=briefing,
            segment_bounds=seg_bounds,
            word_timings=word_timings,
            bg_images=bg_images,
            master_audio_wav=master_wav,
            channel_name=ch.name,
            accent_hex=ch.accent_color,
            out_mp4=out_dir / f"{run_slug}.mp4",
            work_dir=work_dir,
            date_label=now_utc.strftime("%b %d • GLOBAL BRIEFING"),
        )

        qa_report = validate_briefing_export(
            briefing=briefing,
            layout_manifest=layout_manifest,
            video_path=out_mp4,
            min_duration_sec=ch.min_duration_sec,
            max_duration_sec=ch.max_duration_sec,
            max_static_sec=4.0,
            min_stories=3,
        )
        qa_path = qa_report.save(out_mp4.with_suffix(".qa_report.json"))
        print(qa_report.format_summary())
        print(f"[{ch.id}] Saved QA report: {qa_path}")

        if qa_report.passed:
            break

        qa_feedback = (
            "Previous render failed automated QA: "
            + " | ".join(qa_report.failures)
            + ". Tighten total spoken script strictly to 132-148 words and ensure unique concise headlines and callouts."
        )
        print(f"[{ch.id}] QA gate FAILED on attempt {qa_attempt + 1}; retrying with feedback...")

    if briefing is None or qa_report is None or not qa_report.passed:
        print(f"[{ch.id}] Aborting export: briefing failed automated Pre-Export QA validation.")
        state.record_failure()
        return 1

    print(f"[{ch.id}] QA PASSED — Final Briefing Short ready: {out_mp4}")

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot_token and chat_id:
        import requests

        story_lines = "\n".join(
            f"{i}. [{s.region_tag}] {s.short_headline} ({s.data_callout})"
            for i, s in enumerate(briefing.stories, 1)
        )
        tg_caption = (
            f"{ch.name} — {qa_report.metrics.get('duration_sec')}s Global Briefing (QA PASS)\n\n"
            f"{story_lines}"
        )[:1024]
        try:
            with out_mp4.open("rb") as f:
                resp = requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendVideo",
                    data={"chat_id": chat_id, "caption": tg_caption},
                    files={"video": f},
                    timeout=120,
                )
            print(f"[{ch.id}] Telegram sendVideo status: {resp.status_code}")
        except Exception as exc:
            safe_err = str(exc).replace(bot_token, "[REDACTED]")
            print(f"[{ch.id}] Telegram sendVideo warning: {safe_err}")

    if dry_run:
        print(f"[{ch.id}] Dry run enabled — skipping YouTube upload.")
        return 0

    lead = briefing.stories[0]
    yt_title = f"{lead.short_headline} + {len(briefing.stories) - 1} Global Stories #Shorts"[:95]
    source_lines = "\n".join(
        f"• [{s.region_tag}] {s.short_headline} — "
        + ", ".join(f"{src.name} ({src.url})" for src in s.sources[:2])
        for s in briefing.stories
    )
    meta = {
        "title": yt_title,
        "description": (
            f"{ch.name} — 60-Second Global News Briefing\n\n"
            f"{source_lines}\n\n"
            f"Visuals: {' | '.join(credits)}\n\n"
            + " ".join(ch.hashtags)
        ),
        "hashtags": list(ch.hashtags),
        "tags": [h.lstrip("#") for h in ch.hashtags],
    }
    thumb_path = bg_images[1] if len(bg_images) > 1 else bg_images[0]
    res = _publish_youtube_for_channel(ch, out_mp4, thumb_path, meta, privacy)
    print(f"[{ch.id}] YouTube upload result: {res}")
    if res.get("video_id"):
        state.record_success(run_slug, res["video_id"], briefing.hook_text)
        for st in briefing.stories:
            if st.story_id not in state.data["published_ids"]:
                state.data["published_ids"].append(st.story_id)
        state.save()
    return 0


def run_channels(
    channel_arg: str,
    *,
    dry_run: bool = True,
    privacy: str = "private",
    respect_schedule: bool = False,
) -> int:
    """Run one channel or all configured channels when ``channel_arg == 'all'``."""
    if channel_arg.strip().lower() == "all":
        channels = load_all_channels(Path("config/channels"))
        worst_rc = 0
        for cid in sorted(channels):
            rc = run_channel_daily(
                cid,
                dry_run=dry_run,
                privacy=privacy,
                respect_schedule=respect_schedule,
            )
            if rc != 0:
                worst_rc = rc
        return worst_rc
    return run_channel_daily(
        channel_arg.strip(),
        dry_run=dry_run,
        privacy=privacy,
        respect_schedule=respect_schedule,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run daily 60s multi-story news briefing pipeline.")
    parser.add_argument("--channel", default="global")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--respect-schedule", action="store_true")
    parser.add_argument("--privacy", default="private", choices=["private", "public", "unlisted"])
    args = parser.parse_args()
    raise SystemExit(
        run_channels(
            args.channel,
            dry_run=args.dry_run,
            privacy=args.privacy,
            respect_schedule=args.respect_schedule,
        )
    )


if __name__ == "__main__":
    main()
