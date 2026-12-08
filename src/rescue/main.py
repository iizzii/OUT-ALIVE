"""End-to-end orchestrator + CLI for NEWS246 Automated Crisis Rescue Engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.qa.audio_qa import run_audio_qa
from src.qa.image_qa import run_image_qa
from src.qa.runner import build_and_write_qa_report
from src.qa.story_qa import run_story_qa
from src.qa.video_qa import run_video_qa
from src.rescue.art_generator import generate_all_beats, regenerate_beat
from src.rescue.audio_engine import build_rescue_audio
from src.rescue.config import OUTPUT_DIR, POSTED_PATH, WORK_DIR, ensure_dirs
from src.rescue.publisher_adapter import send_telegram_preview
from src.rescue.script_director import generate_rescue_script
from src.rescue.stage_renderer import render_rescue_video
from src.rescue.story_fetcher import fetch_rescue_story


def run_rescue_pipeline(
    *,
    dry_run: bool = True,
    topic: str | None = None,
    art_provider: str = "cloudflare",
    work_dir: Path = WORK_DIR,
    output_dir: Path = OUTPUT_DIR,
    posted_path: Path = POSTED_PATH,
    skip_vision_qa: bool = False,
) -> int:
    """Execute the full Crisis Rescue pipeline with 4-stage hard-blocking QA."""
    ensure_dirs(work_dir, output_dir)
    stages: dict[str, dict[str, Any]] = {}
    meta: dict[str, Any] = {
        "dry_run": dry_run,
        "topic_override": topic or "",
    }
    report_path = output_dir / "qa_report.json"
    final_mp4 = output_dir / "final.mp4"
    contact_sheet = output_dir / "qa_contact_sheet.jpg"

    def _finalize_and_exit() -> int:
        report = build_and_write_qa_report(stages=stages, meta=meta, report_path=report_path)
        print(
            f"\n=== NEWS246 RESCUE QA SUMMARY ===\n"
            f"  Passed  : {report['passed']} (score={report['score']}/100)\n"
            f"  Story   : {meta.get('story_title', 'N/A')} ({meta.get('story_id', 'N/A')})\n"
            f"  Duration: {meta.get('duration_sec', 'N/A')}s | Theme: {meta.get('crisis_theme', 'N/A')}\n"
            f"  Retries : {report['retries_total']}\n"
            f"  Report  : {report_path}"
        )
        return 0 if report["passed"] else 1

    # 1. Fetch verified Wikipedia story + optional CC-licensed real photo
    story = fetch_rescue_story(work_dir=work_dir, topic=topic, posted_path=posted_path)
    meta.update({
        "story_id": story.story_id,
        "story_title": story.title,
        "wikipedia_url": story.wikipedia_url,
        "has_real_photo": bool(story.real_photo_path),
        "photo_license": story.photo_license,
    })

    # 2. Generate documentary script & HUD telemetry -> Stage 1 QA (1 corrective LLM retry if needed)
    allow_posted = bool(topic and topic.strip())
    script_data = generate_rescue_script(story, work_dir)
    s1 = run_story_qa(script_data, story.extract, posted_path=posted_path, allow_posted=allow_posted)
    if not s1["passed"]:
        print(f"[main] Stage 1 story_qa failed ({s1['errors']}) -> retrying LLM director once with feedback...")
        script_data = generate_rescue_script(story, work_dir, qa_feedback="; ".join(s1["errors"]))
        s1 = run_story_qa(script_data, story.extract, posted_path=posted_path, allow_posted=allow_posted)
        s1["retries_used"] = 1
    else:
        s1["retries_used"] = 0

    # Persist any auto-fixed grammar changes back to work/script.json
    (work_dir / "script.json").write_text(
        json.dumps(script_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    stages["story_qa"] = s1
    meta["crisis_theme"] = script_data.get("crisis_theme", "")
    meta["headline_title"] = script_data.get("headline_title", "")
    if not s1["passed"]:
        print(f"[main] BLOCKED at Stage 1 (story_qa): {s1['errors']}")
        return _finalize_and_exit()

    # 3. Generate Dark Tactical Silhouette beats -> Stage 2 QA (+ auto-heal up to 2 retries/beat)
    generate_all_beats(script_data, work_dir, art_provider=art_provider)
    accent_hex = str(script_data.get("accent_color") or "#F5A623")

    def _regen(idx: int, beat: dict[str, Any], wd: Path, hint: str) -> Path:
        return regenerate_beat(idx, beat, wd, hint, art_provider=art_provider, accent_hex=accent_hex)

    s2 = run_image_qa(
        script_data,
        work_dir,
        regenerate_fn=_regen,
        enable_vision=(not skip_vision_qa) and (art_provider == "cloudflare"),
        max_retries=2,
    )
    stages["image_qa"] = s2
    if not s2["passed"]:
        print(f"[main] BLOCKED at Stage 2 (image_qa): {s2['errors']}")
        return _finalize_and_exit()

    # 4. Synthesize per-beat Edge-TTS, captions.ass, audio_mix.m4a -> Stage 3 QA
    timeline = build_rescue_audio(script_data, work_dir)
    s3 = run_audio_qa(
        work_dir / "audio_mix.m4a",
        work_dir / "captions.ass",
        spoken_duration=float(timeline["spoken_duration"]),
    )
    stages["audio_qa"] = s3
    meta["duration_sec"] = timeline["total_duration"]
    if not s3["passed"]:
        print(f"[main] BLOCKED at Stage 3 (audio_qa): {s3['errors']}")
        return _finalize_and_exit()

    # 5. Render deterministic 24fps Playwright stage + FFmpeg burn-in -> Stage 4 QA + contact sheet
    render_rescue_video(
        script_data=script_data,
        timeline=timeline,
        work_dir=work_dir,
        output_mp4=final_mp4,
        real_photo_path=story.real_photo_path,
        photo_credit=story.photo_credit,
    )
    s4 = run_video_qa(final_mp4, contact_sheet)
    stages["video_qa"] = s4
    if s4.get("metrics", {}).get("duration_sec"):
        meta["duration_sec"] = s4["metrics"]["duration_sec"]

    rc = _finalize_and_exit()
    if rc == 0 and dry_run:
        send_telegram_preview(
            final_mp4,
            f"[DRY RUN • NEWS246 RESCUE] {script_data['headline_title']}\n"
            f"{script_data['location']} ({script_data['year']}) | {meta.get('duration_sec')}s | QA PASS",
        )
    return rc


def main() -> None:
    parser = argparse.ArgumentParser(description="NEWS246 Automated Crisis Rescue Engine")
    parser.add_argument("--dry-run", action="store_true", help="Render & run full QA without social publishing")
    parser.add_argument("--topic", default="", help="Optional Wikipedia title or URL override")
    parser.add_argument(
        "--art-provider",
        default="cloudflare",
        choices=["cloudflare", "procedural"],
        help="Beat illustration provider (cloudflare FLUX for production; procedural tactical silhouettes for preview without CF secrets)",
    )
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--skip-vision-qa", action="store_true", help="Skip optional Gemini Vision beat audit")
    args = parser.parse_args()

    rc = run_rescue_pipeline(
        dry_run=args.dry_run,
        topic=args.topic.strip() or None,
        art_provider=args.art_provider,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        skip_vision_qa=args.skip_vision_qa,
    )
    sys.exit(rc)


if __name__ == "__main__":
    main()
