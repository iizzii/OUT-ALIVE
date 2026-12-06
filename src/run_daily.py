"""Stage 7/8: End-to-end 3-Edition Global News Briefing runner (Morning Dispatch / Afternoon Bites / Prime Time)."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import os
import time
from pathlib import Path
from typing import Any

from src.config import ChannelConfig, load_all_channels
from src.editions import EditionSpec, edition_word_budget, resolve_edition
from src.geo.countries import is_minor_local_story
from src.images.sourcer import VerifiedStoryVisual, source_verified_story_visual
from src.news.fetcher import NewsStory, fetch_and_rank, select_diverse_briefing_stories
from src.publish.instagram import publish_instagram_reel_file
from src.publish.viral_optimizer import (
    build_briefing_viral_package,
    post_ig_first_comment,
    post_yt_first_comment,
    rank_stories_for_virality,
    render_viral_cover_image,
    score_story_virality,
)
from src.qa.briefing_qa import BriefingQAReport, validate_briefing_export
from src.render.news_composer import compose_briefing_short
from src.script.writer import BriefingScript, write_and_verify_briefing
from src.state.store import ChannelState, PublishedHistoryStore
from src.voice.tts import (
    WordTiming,
    build_broadcast_audio_mix,
    synthesize_briefing_segments_locked,
)

_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _edition_for_slot_hhmm(slot: str) -> str:
    hh = int(slot.split(":", 1)[0])
    if hh < 10:
        return "ai_tech"
    if hh < 13:
        return "ocean"
    if hh < 16:
        return "wallet_scam"
    if hh < 19:
        return "wildlife"
    if hh < 22:
        return "weird_science"
    return "space"


def _resolve_target_utc_for_ist(
    target_hhmm: str,
    *,
    now_utc: dt.datetime | None = None,
    max_wait_minutes: int = 65,
) -> dt.datetime | None:
    """Convert an IST ``HH:MM`` slot on today's IST date to UTC if it lies within ``(0, max_wait_minutes]`` ahead."""
    raw = str(target_hhmm or "").strip()
    if ":" not in raw:
        return None
    try:
        hh_s, mm_s = raw.split(":", 1)
        hh, mm = int(hh_s), int(mm_s)
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None
    except ValueError:
        return None

    cur_utc = now_utc or dt.datetime.now(dt.UTC)
    if cur_utc.tzinfo is None:
        cur_utc = cur_utc.replace(tzinfo=dt.UTC)
    cur_ist = cur_utc.astimezone(_IST)
    target_ist = cur_ist.replace(hour=hh, minute=mm, second=0, microsecond=0)
    target_utc = target_ist.astimezone(dt.UTC)
    wait_sec = (target_utc - cur_utc).total_seconds()
    if 0.0 < wait_sec <= max_wait_minutes * 60.0:
        return target_utc
    return None


def _wait_until_utc(
    target_utc: dt.datetime | None,
    *,
    lead_seconds: float = 0.0,
    label: str = "publish",
) -> None:
    """Sleep cleanly in heartbeated intervals until ``target_utc - lead_seconds`` (no-op if already reached)."""
    if target_utc is None:
        return
    wake_utc = target_utc - dt.timedelta(seconds=max(0.0, lead_seconds))
    rem = (wake_utc - dt.datetime.now(dt.UTC)).total_seconds()
    if rem <= 1.0:
        return
    target_ist_s = target_utc.astimezone(_IST).strftime("%H:%M:%S IST")
    print(f"[schedule-gate] Holding {label} for {rem / 60.0:.1f} min -> target {target_ist_s} (lead={lead_seconds:.0f}s)...")
    while True:
        rem = (wake_utc - dt.datetime.now(dt.UTC)).total_seconds()
        if rem <= 0.5:
            break
        chunk = min(60.0, rem)
        time.sleep(chunk)
        rem_after = (wake_utc - dt.datetime.now(dt.UTC)).total_seconds()
        if rem_after > 30.0 and int(rem_after) % 300 < 60:
            print(f"[schedule-gate] {rem_after / 60.0:.1f} min remaining until {target_ist_s}...")


def _is_due_for_schedule(
    ch: ChannelConfig,
    state: ChannelState,
    *,
    now_utc: dt.datetime | None = None,
    window_minutes: int | None = None,
    early_window_minutes: int = 55,
    late_window_minutes: int = 90,
    min_gap_minutes: int = 90,
    edition_id: str | None = None,
) -> tuple[bool, str]:
    """Return ``(due, reason)`` based on IST posting_times_ist, per-edition daily lock, cap, and cooldown."""
    cur_utc = now_utc or dt.datetime.now(dt.UTC)
    if cur_utc.tzinfo is None:
        cur_utc = cur_utc.replace(tzinfo=dt.UTC)
    cur_ist = cur_utc.astimezone(_IST)
    today_ist = cur_ist.date()
    today_str = today_ist.isoformat()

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

    published_editions_today = {
        str(e).strip().lower()
        for e in (state.data.get("published_editions") or {}).get(today_str, [])
        if str(e).strip()
    }
    early_w = window_minutes if window_minutes is not None else early_window_minutes
    late_w = window_minutes if window_minutes is not None else late_window_minutes

    cur_mins = cur_ist.hour * 60 + cur_ist.minute
    for slot in ch.posting_times_ist:
        if ":" not in slot:
            continue
        hh_s, mm_s = slot.split(":", 1)
        slot_mins = int(hh_s) * 60 + int(mm_s)
        delta = (cur_mins - slot_mins + 720) % 1440 - 720
        if -early_w <= delta <= late_w:
            slot_ed = edition_id or _edition_for_slot_hhmm(slot)
            if slot_ed in published_editions_today:
                return False, f"edition '{slot_ed}' (slot {slot} IST) already published today ({today_str})"
            return True, f"matched IST slot {slot} ({slot_ed})"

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


def _source_verified_briefing_visuals(
    briefing: BriefingScript,
    selected_stories: list[NewsStory],
    work_dir: Path,
) -> list[VerifiedStoryVisual]:
    """Source verified Tier-1 wire photos -> Tier-2 entity-locked Wikimedia -> safe Natural Earth vector map per story."""
    by_id = {s.id: s for s in selected_stories}
    visuals: list[VerifiedStoryVisual] = []
    for idx, bst in enumerate(briefing.stories):
        src_story = by_id.get(bst.story_id) or (selected_stories[idx] if idx < len(selected_stories) else None)
        candidates = list(src_story.image_candidates) if src_story else []
        vis = source_verified_story_visual(
            headline=bst.short_headline,
            countries=bst.countries,
            accent_hex=bst.accent_color,
            visual_entities=bst.visual_entities,
            article_candidates=candidates,
            work_dir=work_dir / f"story_{idx}_vis",
            use_vision_gate=True,
            allow_network=True,
        )
        print(
            f"  Visual {idx + 1} [{bst.region_tag} {'+'.join(bst.countries) or 'GLOBAL'}]: "
            f"status={vis.status} ({vis.width}x{vis.height}) | {vis.attribution} | "
            f"check='{vis.verification_reason}' (rejected={len(vis.rejected_candidates)})"
        )
        visuals.append(vis)
    return visuals


def _resolve_target_story_count(
    stories_arg: str,
    edition_spec: EditionSpec,
    ranked_stories: list[NewsStory],
) -> int:
    """Resolve explicit 3/4/5 story override or dynamically scale Prime Time 3-5 based on high-impact global news."""
    raw = str(stories_arg or "auto").strip().lower()
    if raw in ("3", "4", "5"):
        return int(raw)
    if edition_spec.max_stories <= edition_spec.default_stories:
        return edition_spec.default_stories
    high_impact = [
        st
        for st in ranked_stories
        if st.rank_score >= 12.0 and not is_minor_local_story(st.headline, st.summary, source_count=len(st.sources))
    ]
    if len(high_impact) >= 5:
        return min(5, edition_spec.max_stories)
    if len(high_impact) >= 4:
        return min(4, edition_spec.max_stories)
    return max(3, min(edition_spec.default_stories, len(ranked_stories)))


def _build_briefing_audio(
    briefing: BriefingScript,
    ch: ChannelConfig,
    work_dir: Path,
    *,
    rate: str = "+12%",
) -> tuple[Path, list[tuple[float, float]], list[WordTiming], float, str]:
    """Synthesize hook + stories + signoff segments with ONE hard-locked voice and mix -14 LUFS master WAV."""
    texts = [
        ("hook", briefing.hook_text),
        *((f"story_{i}", st.narration_text) for i, st in enumerate(briefing.stories)),
        ("signoff", briefing.signoff_text),
    ]
    segment_wavs, locked_voice_id = synthesize_briefing_segments_locked(
        texts,
        primary_voice=ch.voice,
        fallback_voice=ch.voice_fallback,
        work_dir=work_dir,
        language=ch.language,
        rate=rate,
        max_silence_sec=0.12,
    )
    master_wav, seg_bounds, word_timings, audio_dur = build_broadcast_audio_mix(
        segment_wavs=segment_wavs,
        out_wav=work_dir / "briefing_master.wav",
    )
    return master_wav, seg_bounds, word_timings, audio_dur, locked_voice_id


def run_channel_daily(
    channel_id: str,
    dry_run: bool = True,
    privacy: str = "private",
    *,
    edition: str = "auto",
    stories_arg: str = "auto",
    respect_schedule: bool = False,
    publish_target: str = "all_socials",
    wait_ist: str = "",
) -> int:
    channels = load_all_channels(Path("config/channels"))
    if channel_id not in channels:
        raise ValueError(f"Unknown channel '{channel_id}'. Valid channels: {sorted(channels)}")

    ch = channels[channel_id]
    state = ChannelState(ch.id)
    history = PublishedHistoryStore(Path("state/published_history.json"))
    now_utc = dt.datetime.now(dt.UTC)
    edition_spec: EditionSpec = resolve_edition(edition, now_utc=now_utc)
    today_ist = history.today_ist(now_utc)

    if state.data.get("paused"):
        print(f"[{ch.id}] Channel is paused (circuit breaker). Skipping.")
        return 0

    if respect_schedule:
        due, reason = _is_due_for_schedule(ch, state, now_utc=now_utc, edition_id=edition_spec.id)
        if not due:
            print(f"[{ch.id}] Schedule skip: {reason}")
            return 0
        print(f"[{ch.id}] Schedule active: {reason}")

    print(
        f"[{ch.id}] Starting edition='{edition_spec.id}' ({edition_spec.title}) | "
        f"stories={stories_arg} | date_ist={today_ist} | mascot={ch.enable_mascot} | "
        f"target_ist={edition_spec.target_ist_time} | publish_target={publish_target}"
    )

    stories, dead = fetch_and_rank(ch, hours=24, limit=22, seen_ids=state.seen_ids, edition=edition_spec)
    if dead:
        print(f"[{ch.id}] Dead feeds: {dead}")
    if len(stories) < 7:
        print(f"[{ch.id}] Expanding fetch to 48h window for clean story diversity...")
        stories, _ = fetch_and_rank(ch, hours=48, limit=24, seen_ids=state.seen_ids, edition=edition_spec)
    if len(stories) < 5:
        stories, _ = fetch_and_rank(ch, hours=48, limit=24, seen_ids=None, edition=edition_spec)
    if len(stories) < 3:
        print(f"[{ch.id}] Insufficient stories found ({len(stories)} < 3).")
        state.record_failure()
        return 1

    target_n = _resolve_target_story_count(stories_arg, edition_spec, stories)
    selected_stories = select_diverse_briefing_stories(
        stories,
        count=target_n,
        history_store=history,
        channel_id=ch.id,
        edition=edition_spec.id,
        date_ist=today_ist,
        skip_local_penalty=bool(edition_spec.skip_local_penalty and ch.id == "global"),
    )
    if len(selected_stories) < 3:
        print(f"[{ch.id}] Insufficient non-duplicate stories for {edition_spec.id} ({len(selected_stories)} < 3).")
        state.record_failure()
        return 1

    selected_stories = rank_stories_for_virality(selected_stories)
    print(f"[{ch.id}] Selected & virality-ordered {len(selected_stories)}/{target_n} diverse stories (Slot 1 = highest hook pull):")
    for idx, st in enumerate(selected_stories, 1):
        srcs = ", ".join(s.name for s in st.sources[:2])
        v_score, v_tags = score_story_virality(st)
        print(
            f"  {idx}. [{st.region} | {'+'.join(st.countries) or 'GLOBAL'}] {st.headline} "
            f"(viral={v_score:.1f} [{', '.join(v_tags)}], sources: {srcs}, tier1_imgs={len(st.image_candidates)})"
        )

    prev_hooks = [str(s.get("headline") or "") for s in state.data.get("stories", [])[-5:] if s.get("headline")]
    run_slug = f"{edition_spec.id}_{now_utc.strftime('%Y%m%d_%H%M%S')}"
    out_dir = Path("output") / ch.id
    out_dir.mkdir(parents=True, exist_ok=True)

    min_w, max_w = edition_word_budget(edition_spec, len(selected_stories))
    max_dur_cap = max(ch.max_duration_sec, edition_spec.target_max_sec)
    if len(selected_stories) >= 4:
        max_dur_cap = max(max_dur_cap, 66.0)

    qa_feedback = ""
    briefing: BriefingScript | None = None
    qa_report: BriefingQAReport | None = None
    out_mp4 = out_dir / f"{run_slug}.mp4"
    story_visuals: list[VerifiedStoryVisual] = []
    last_seg_bounds: list[tuple[float, float]] = []
    last_layout_manifest: dict[str, Any] = {}
    locked_voice_id = ""
    used_rate = edition_spec.tts_rate

    for qa_attempt in range(2):
        work_dir = out_dir / f"{run_slug}_work_{qa_attempt}"
        work_dir.mkdir(parents=True, exist_ok=True)
        print(
            f"[{ch.id}] {edition_spec.title} production attempt {qa_attempt + 1}/2 "
            f"(target={len(selected_stories)} stories, words={min_w}-{max_w}, window={ch.min_duration_sec:.0f}-{max_dur_cap:.0f}s)..."
        )
        briefing, _ver = write_and_verify_briefing(
            selected_stories,
            ch,
            edition=edition_spec,
            previous_hooks=prev_hooks,
            target_stories=len(selected_stories),
            extra_feedback=qa_feedback,
        )
        if briefing is None:
            print(f"[{ch.id}] Briefing script failed verification on attempt {qa_attempt + 1}.")
            qa_feedback = (
                f"Ensure every claim is supported by the source excerpts and keep total word count "
                f"strictly between {min_w} and {max_w} words."
            )
            continue

        print(
            f"[{ch.id}] Verified {len(briefing.stories)}-story {edition_spec.short_badge} "
            f"({briefing.total_word_count} words): hook='{briefing.hook_text}'"
        )
        for idx, bst in enumerate(briefing.stories, 1):
            print(
                f"  Story {idx}: [{bst.region_tag} {'+'.join(bst.countries) or 'GLOBAL'} | tone={bst.tone}] "
                f"{bst.short_headline} | callout='{bst.data_callout}' | entities={bst.visual_entities}"
            )

        print(f"[{ch.id}] Sourcing verified authentic event imagery & Natural Earth country maps...")
        story_visuals = _source_verified_briefing_visuals(briefing, selected_stories, work_dir)

        base_rate = "+14%" if len(briefing.stories) >= 5 else edition_spec.tts_rate
        used_rate = base_rate
        print(
            f"[{ch.id}] Synthesizing single-voice locked broadcast narration (primary={ch.voice}, rate={base_rate}) "
            "+ TV news pulse (-19.5dB under dialogue, -14dB transition swells) & -14 LUFS..."
        )
        master_wav, seg_bounds, word_timings, audio_dur, locked_voice_id = _build_briefing_audio(
            briefing, ch, work_dir, rate=base_rate
        )
        print(f"[{ch.id}] Locked TTS voice across all {len(seg_bounds)} segments: {locked_voice_id} ({audio_dur:.2f}s)")

        if audio_dur > max_dur_cap and audio_dur <= max_dur_cap + 8.5:
            fast_rate = "+16%" if len(briefing.stories) >= 5 else "+15%"
            used_rate = fast_rate
            print(f"[{ch.id}] Audio ran {audio_dur:.2f}s (> {max_dur_cap:.0f}s); tightening cadence to {fast_rate}...")
            master_wav, seg_bounds, word_timings, audio_dur, locked_voice_id = _build_briefing_audio(
                briefing, ch, work_dir, rate=fast_rate
            )
            print(f"[{ch.id}] Re-locked TTS voice at {fast_rate}: {locked_voice_id} ({audio_dur:.2f}s)")

        print(
            f"[{ch.id}] Composing 1080x1920 30fps Broadcast Newsroom Studio briefing ({audio_dur:.2f}s) "
            f"with animated studio canine anchor={ch.enable_mascot}..."
        )
        out_mp4, layout_manifest = compose_briefing_short(
            briefing=briefing,
            segment_bounds=seg_bounds,
            word_timings=word_timings,
            story_visuals=story_visuals,
            master_audio_wav=master_wav,
            channel_name=ch.name,
            accent_hex=edition_spec.primary_color,
            edition=edition_spec,
            enable_mascot=ch.enable_mascot,
            locked_voice_id=locked_voice_id,
            narration_rate=used_rate,
            out_mp4=out_dir / f"{run_slug}.mp4",
            work_dir=work_dir,
            date_label=now_utc.strftime(f"%b %d • %H:%M UTC • {len(briefing.stories)} STORIES"),
        )
        last_seg_bounds = seg_bounds
        last_layout_manifest = layout_manifest

        qa_report = validate_briefing_export(
            briefing=briefing,
            layout_manifest=layout_manifest,
            video_path=out_mp4,
            min_duration_sec=ch.min_duration_sec,
            max_duration_sec=max_dur_cap,
            max_static_sec=4.0,
            min_stories=3,
            history_store=history,
            channel_id=ch.id,
            date_ist=today_ist,
        )
        qa_path = qa_report.save(out_mp4.with_suffix(".qa_report.json"))
        print(qa_report.format_summary())
        print(f"[{ch.id}] Saved QA report: {qa_path}")

        if qa_report.passed:
            break

        qa_feedback = (
            "Previous render failed automated QA: "
            + " | ".join(qa_report.failures)
            + f". Keep total words strictly between {min_w} and {max_w}."
        )
        print(f"[{ch.id}] QA gate FAILED on attempt {qa_attempt + 1}; retrying with feedback...")

    if briefing is None or qa_report is None or not qa_report.passed:
        print(f"[{ch.id}] Aborting export: briefing failed automated Pre-Export QA validation.")
        state.record_failure()
        return 1

    # Build extreme Shorts/Reels Viral Growth + Editorial Trust Package & 1:1-grid-safe Cover Frame
    viral_pkg = build_briefing_viral_package(
        briefing=briefing,
        segment_bounds=last_seg_bounds,
        story_visuals=story_visuals,
        edition=edition_spec,
        base_hashtags=list(edition_spec.hashtags) if (edition_spec.hashtags and ch.id == "global") else list(ch.hashtags),
        audio_metrics=last_layout_manifest.get("audio_metrics"),
        use_llm_titles=True,
    )
    cover_jpg = out_dir / f"{run_slug}_cover.jpg"
    if story_visuals and story_visuals[0].viewport_path.exists():
        render_viral_cover_image(
            lead_photo=story_visuals[0].viewport_path,
            briefing=briefing,
            edition=edition_spec,
            out_jpg=cover_jpg,
        )
        viral_pkg.cover_image_path = str(cover_jpg)
    viral_json_path = viral_pkg.save(out_mp4.with_suffix(".viral_package.json"))

    photo_count = sum(1 for v in story_visuals if v.status in ("verified_tier1", "verified_tier2"))
    map_count = sum(1 for v in story_visuals if v.status == "verified_map")
    qm = qa_report.metrics
    story_beats_map = qm.get("story_visual_beats") or {}
    print(f"\n[{ch.id}] === BROADCAST PRODUCTION SUMMARY ===")
    print(f"  Edition         : {edition_spec.title} ({len(briefing.stories)} stories)")
    print(f"  Hook Text       : {briefing.hook_text}")
    print(f"  Final Runtime   : {qm.get('duration_sec')}s")
    print(f"  Locked Voice ID : {locked_voice_id} (rate={used_rate})")
    print(f"  Caption Overlaps: {qm.get('overlapping_caption_pairs', 0)}")
    print(
        f"  Audio Mix       : dialogue={qm.get('dialogue_rms_db')} dB | music={qm.get('music_rms_db')} dB "
        f"({qm.get('music_rel_dialogue_db')} dB rel dialogue) | "
        f"max_silences(internal/transition)={qm.get('max_internal_silence_sec')}s / {qm.get('max_transition_silence_sec')}s"
    )
    print(
        f"  Canine Anchor   : {qm.get('mascot_animation_method')} "
        f"(visemes={qm.get('mascot_unique_visemes')}, serious_frames={qm.get('serious_composed_frames')}, "
        f"welcoming_frames={qm.get('welcoming_frames')}, happy_on_serious={qm.get('happy_viseme_on_serious_frames')}, "
        f"unified_body_rig={qm.get('unified_body_rig')}, studio_desk_news246={qm.get('desk_brand_preserved')}, "
        f"breathing={qm.get('breathing_enabled')}, tilt_max={qm.get('head_tilt_deg_max')}deg, "
        f"roi_diff={qm.get('mascot_roi_mean_diff')})"
    )
    print(f"  Visual Mix      : {photo_count} verified real photos / {map_count} Natural Earth maps")
    for idx, (st, vis) in enumerate(zip(briefing.stories, story_visuals, strict=True), 1):
        beats = story_beats_map.get(f"story_{idx - 1}") or []
        beat_str = " -> ".join(
            f"Beat {b.get('beat')}: {b.get('duration_sec')}s ({b.get('kind')})" for b in beats
        )
        print(
            f"  Story {idx}         : [{st.tone}] {'+'.join(st.countries) or 'GLOBAL'} ({st.region_tag}) | "
            f"{st.short_headline} | callout='{st.data_callout}' | {vis.status} ({vis.attribution}) | {beat_str}"
        )
    print(f"  Virality Score  : {viral_pkg.virality_score}/100 ({viral_pkg.score_breakdown})")
    print(f"  Viral YT Title  : {viral_pkg.yt_title}")
    print(f"  IG Hashtags     : {' '.join(viral_pkg.ig_hashtags)}")
    print(f"  Viral Package   : {viral_json_path}")
    print(f"  Cover Thumbnail : {viral_pkg.cover_image_path or 'n/a'}")
    print(f"  Output MP4      : {out_mp4}\n")

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot_token and chat_id:
        import requests

        story_lines = "\n".join(
            f"{i}. [{s.region_tag} {'+'.join(s.countries) or 'GLOBAL'}] {s.short_headline} ({s.data_callout})"
            for i, s in enumerate(briefing.stories, 1)
        )
        tg_caption = (
            f"{edition_spec.title} — {qa_report.metrics.get('duration_sec')}s (QA PASS | Viral {viral_pkg.virality_score}/100)\n"
            f"Title: {viral_pkg.yt_title}\n"
            f"Voice: {locked_voice_id} ({used_rate}) | Photos: {photo_count}/{len(story_visuals)}\n\n"
            f"{story_lines}\n\n"
            f"IG Tags: {' '.join(viral_pkg.ig_hashtags[:6])}"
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

    if dry_run or publish_target == "telegram_only":
        print(f"[{ch.id}] Dry run / telegram_only enabled — skipping YouTube/Instagram upload & state persistence.")
        return 0

    # Resolve optional exact IST release gate (e.g. render 45m early -> release right on 08:00 / 15:00 / 19:00 IST!)
    raw_wait = str(wait_ist or "").strip().lower()
    effective_wait_hhmm = edition_spec.target_ist_time if raw_wait == "auto" else raw_wait
    target_utc = _resolve_target_utc_for_ist(effective_wait_hhmm) if effective_wait_hhmm else None

    do_yt = publish_target in ("all_socials", "youtube_only")
    do_ig = publish_target in ("all_socials", "instagram_only")

    thumb_path = cover_jpg if cover_jpg.exists() else (story_visuals[0].viewport_path if story_visuals else out_mp4)
    yt_res: dict[str, Any] = {}
    ig_res: dict[str, Any] = {}

    # Hold until exact IST slot (waking 90s early if IG container pre-staging is needed so publish lands on the dot!)
    if target_utc is not None:
        _wait_until_utc(target_utc, lead_seconds=90.0 if do_ig else 15.0, label=f"{ch.id}/{edition_spec.id}")

    if do_ig:
        ig_res = publish_instagram_reel_file(
            video_path=out_mp4,
            caption=viral_pkg.ig_caption,
            cover_path=cover_jpg if cover_jpg.exists() else None,
            wait_until_utc=target_utc,
        )
        print(f"[{ch.id}] Instagram Reels publish result: {ig_res}")
        if ig_res.get("media_id"):
            ig_cmt = post_ig_first_comment(str(ig_res["media_id"]), viral_pkg.ig_first_comment)
            print(f"[{ch.id}] Instagram first comment result: {ig_cmt}")

    if do_yt:
        if target_utc is not None:
            _wait_until_utc(target_utc, lead_seconds=10.0, label=f"{ch.id}/{edition_spec.id} YouTube")
        meta = {
            "title": f"{viral_pkg.yt_title} #Shorts"[:95],
            "description": viral_pkg.yt_description,
            "hashtags": list(viral_pkg.yt_hashtags),
            "tags": list(viral_pkg.yt_tags),
        }
        yt_res = _publish_youtube_for_channel(ch, out_mp4, thumb_path, meta, privacy)
        print(f"[{ch.id}] YouTube upload result: {yt_res}")
        if yt_res.get("video_id"):
            yt_cmt = post_yt_first_comment(str(yt_res["video_id"]), viral_pkg.yt_first_comment)
            print(f"[{ch.id}] YouTube first comment result: {yt_cmt}")

    yt_vid_id = str(yt_res.get("video_id") or "")
    ig_media_id = str(ig_res.get("media_id") or "")
    if yt_vid_id or ig_media_id:
        pub_id = yt_vid_id or f"ig:{ig_media_id}"
        state.record_success(run_slug, pub_id, briefing.hook_text)
        pub_ed_map = state.data.setdefault("published_editions", {})
        day_list = pub_ed_map.setdefault(today_ist, [])
        if edition_spec.id not in day_list:
            day_list.append(edition_spec.id)
        for st in briefing.stories:
            if st.story_id not in state.data["published_ids"]:
                state.data["published_ids"].append(st.story_id)
        state.save()
        history.record_edition_stories(
            channel_id=ch.id,
            edition=edition_spec.id,
            date_ist=today_ist,
            stories=[
                {
                    "story_id": st.story_id,
                    "headline": st.short_headline,
                    "summary": st.narration_text,
                    "countries": st.countries,
                    "region": st.region_tag,
                    "is_update": st.is_update,
                }
                for st in briefing.stories
            ],
        )
        if bot_token and chat_id:
            import requests

            pub_ist_now = dt.datetime.now(dt.UTC).astimezone(_IST).strftime("%I:%M %p IST")
            lines = [f"LIVE PUBLISHED ({edition_spec.title} • {pub_ist_now})"]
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
                print(f"[{ch.id}] Telegram publish notice warning: {str(exc).replace(bot_token, '[REDACTED]')}")
        return 0

    print(f"[{ch.id}] ERROR: Live publish failed on all targets (yt={yt_res}, ig={ig_res}).")
    if bot_token and chat_id:
        import requests

        with contextlib.suppress(Exception):
            requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": (
                        f"PUBLISH WARNING ({edition_spec.title}): YT={yt_res.get('status', yt_res.get('error', 'failed'))} | "
                        f"IG={ig_res.get('status', ig_res.get('error', 'failed'))}"
                    )[:900],
                },
                timeout=20,
            )
    return 1


def run_channels(
    channel_arg: str,
    *,
    dry_run: bool = True,
    privacy: str = "private",
    edition: str = "auto",
    stories_arg: str = "auto",
    respect_schedule: bool = False,
    publish_target: str = "all_socials",
    wait_ist: str = "",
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
                edition=edition,
                stories_arg=stories_arg,
                respect_schedule=respect_schedule,
                publish_target=publish_target,
                wait_ist=wait_ist,
            )
            if rc != 0:
                worst_rc = rc
        return worst_rc
    return run_channel_daily(
        channel_arg.strip(),
        dry_run=dry_run,
        privacy=privacy,
        edition=edition,
        stories_arg=stories_arg,
        respect_schedule=respect_schedule,
        publish_target=publish_target,
        wait_ist=wait_ist,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run daily 3-edition News246 Global Briefing pipeline.")
    parser.add_argument("--channel", default="global")
    parser.add_argument(
        "--edition",
        default="auto",
        choices=["auto", "ai_tech", "ocean", "wallet_scam", "wildlife", "weird_science", "space", "morning", "afternoon", "evening"],
    )
    parser.add_argument("--stories", default="auto", choices=["auto", "3", "4", "5"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--respect-schedule", action="store_true")
    parser.add_argument("--privacy", default="private", choices=["private", "public", "unlisted"])
    parser.add_argument(
        "--publish-target",
        default="all_socials",
        choices=["all_socials", "youtube_only", "instagram_only", "telegram_only"],
    )
    parser.add_argument("--wait-ist", default="", help="Optional HH:MM IST release gate or 'auto' for edition slot")
    args = parser.parse_args()
    raise SystemExit(
        run_channels(
            args.channel,
            dry_run=args.dry_run,
            privacy=args.privacy,
            edition=args.edition,
            stories_arg=args.stories,
            respect_schedule=args.respect_schedule,
            publish_target=args.publish_target,
            wait_ist=args.wait_ist,
        )
    )


if __name__ == "__main__":
    main()
