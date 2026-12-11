"""End-to-end orchestrator + CLI for OUT ALIVE Moving Cutout Crisis Rescue Engine."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from src.qa.audio_qa import run_audio_qa
from src.qa.image_qa import run_cutout_qa
from src.qa.runner import build_and_write_qa_report
from src.qa.story_qa import run_story_qa
from src.qa.video_qa import run_video_qa
from src.rescue.audio_engine import build_rescue_audio
from src.rescue.config import BRAND_NAME, OUTPUT_DIR, POSTED_PATH, WORK_DIR, ensure_dirs
from src.rescue.cutout_factory import prepare_all_cutouts, regenerate_cutout
from src.rescue.publisher_adapter import send_telegram_preview, send_telegram_text
from src.rescue.script_director import generate_rescue_script
from src.rescue.stage_renderer import render_rescue_video
from src.rescue.story_fetcher import fetch_rescue_story


def run_rescue_pipeline(
    *,
    dry_run: bool = True,
    topic: str | None = None,
    allow_cloudflare_cutouts: bool = True,
    work_dir: Path = WORK_DIR,
    output_dir: Path = OUTPUT_DIR,
    posted_path: Path = POSTED_PATH,
    extra_exclude: set[str] | None = None,
) -> int:
    """Execute the full OUT ALIVE Moving Cutout Choreography pipeline with 4-stage hard-blocking QA."""
    ensure_dirs(work_dir, output_dir)
    stages: dict[str, dict[str, Any]] = {}
    meta: dict[str, Any] = {
        "brand": BRAND_NAME,
        "dry_run": dry_run,
        "topic_override": topic or "",
    }
    report_path = output_dir / "qa_report.json"
    final_mp4 = output_dir / "final.mp4"
    contact_sheet = output_dir / "qa_contact_sheet.jpg"

    def _finalize_and_exit() -> int:
        report = build_and_write_qa_report(stages=stages, meta=meta, report_path=report_path)
        print(
            f"\n=== {BRAND_NAME} QA SUMMARY ===\n"
            f"  Passed  : {report['passed']} (score={report['score']}/100)\n"
            f"  Story   : {meta.get('story_title', 'N/A')} ({meta.get('story_id', 'N/A')})\n"
            f"  Duration: {meta.get('duration_sec', 'N/A')}s | Theme: {meta.get('crisis_theme', 'N/A')}\n"
            f"  Retries : {report['retries_total']}\n"
            f"  Report  : {report_path}"
        )
        return 0 if report["passed"] else 1

    # 1. Fetch verified Wikipedia story + optional CC-licensed real photo
    story = fetch_rescue_story(work_dir=work_dir, topic=topic, posted_path=posted_path, extra_exclude=extra_exclude)
    meta.update({
        "story_id": story.story_id,
        "story_title": story.title,
        "wikipedia_url": story.wikipedia_url,
        "has_real_photo": bool(story.real_photo_path),
        "photo_license": story.photo_license,
    })

    # 2. Generate documentary script & cutout choreography -> Stage 1 QA (1 corrective LLM retry)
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

    (work_dir / "script.json").write_text(
        json.dumps(script_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    stages["story_qa"] = s1
    meta["crisis_theme"] = script_data.get("crisis_theme", "")
    meta["headline_title"] = script_data.get("headline_title", "")
    if not s1["passed"]:
        print(f"[main] BLOCKED at Stage 1 (story_qa): {s1['errors']}")
        return _finalize_and_exit()

    # 3. Resolve local SVG cutouts & generate on-demand FLUX white-knockout cutouts -> Stage 2 QA
    prep = prepare_all_cutouts(script_data, work_dir, allow_cloudflare=allow_cloudflare_cutouts)
    s2 = run_cutout_qa(
        script_data,
        work_dir,
        regenerate_fn=regenerate_cutout if allow_cloudflare_cutouts else None,
    )
    if prep["substitutions"]:
        s2.setdefault("warnings", []).extend(
            f"Mapped '{x['requested']}' -> local SVG '{x['fallback']}'" for x in prep["substitutions"]
        )
    # Persist any fallback asset_id substitutions to work/script.json
    (work_dir / "script.json").write_text(
        json.dumps(script_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    stages["image_qa"] = s2
    if not s2["passed"]:
        print(f"[main] BLOCKED at Stage 2 (image_qa): {s2['errors']}")
        return _finalize_and_exit()

    # 4. Synthesize per-beat Edge-TTS, synced .ass captions, beat-synced cutout SFX -> Stage 3 QA
    timeline = build_rescue_audio(script_data, work_dir)
    s3 = run_audio_qa(
        work_dir / "audio_mix.m4a",
        work_dir / "captions.ass",
        spoken_duration=float(timeline["spoken_duration"]),
        timeline_data=timeline,
        expected_story_beats=len(script_data["beats"]),
    )
    stages["audio_qa"] = s3
    meta["duration_sec"] = timeline["total_duration"]
    if not s3["passed"]:
        print(f"[main] BLOCKED at Stage 3 (audio_qa): {s3['errors']}")
        return _finalize_and_exit()

    # 5. Render deterministic 24fps Playwright cutout stage + FFmpeg burn-in -> Stage 4 QA + intra-beat motion
    render_rescue_video(
        script_data=script_data,
        timeline=timeline,
        work_dir=work_dir,
        output_mp4=final_mp4,
        real_photo_path=story.real_photo_path,
        photo_credit=story.photo_credit,
    )
    s4 = run_video_qa(
        final_mp4,
        contact_sheet,
        timeline=timeline,
        layout_telemetry_path=work_dir / "layout_telemetry.json",
    )
    stages["video_qa"] = s4
    if s4.get("metrics", {}).get("duration_sec"):
        meta["duration_sec"] = s4["metrics"]["duration_sec"]

    rc = _finalize_and_exit()
    if rc == 0:
        mode = "DRY RUN" if dry_run else "AUTO-PUBLISHING"
        send_telegram_preview(
            final_mp4,
            f"[{mode} • {BRAND_NAME}] {script_data['headline_title']}\n"
            f"{script_data['location']} ({script_data['year']}) | {meta.get('duration_sec')}s | QA PASS",
        )
    return rc


def run_autopilot(*, dry_run: bool, topic: str | None, allow_cloudflare_cutouts: bool, work_dir: Path,
                  output_dir: Path, max_stories: int = 3) -> int:
    """Hands-free mode: if a story fails any QA gate, move on to the next unposted story (up to max_stories)."""
    tried: set[str] = set()
    errors: list[str] = []
    attempts = 1 if topic else max(1, max_stories)
    for attempt in range(attempts):
        (output_dir / "qa_report.json").unlink(missing_ok=True)
        try:
            rc = run_rescue_pipeline(dry_run=dry_run, topic=topic, allow_cloudflare_cutouts=allow_cloudflare_cutouts,
                                     work_dir=work_dir, output_dir=output_dir, extra_exclude=tried)
        except Exception as exc:
            rc = 1
            print(f"[main] Attempt {attempt + 1} crashed: {exc}")
            traceback.print_exc()
            errors.append(f"attempt {attempt + 1}: crashed: {str(exc)[:300]}")
        report_p = output_dir / "qa_report.json"
        story_id, title = "", ""
        if report_p.is_file():
            rep = json.loads(report_p.read_text(encoding="utf-8"))
            story_id = str((rep.get("meta") or {}).get("story_id") or "")
            title = str((rep.get("meta") or {}).get("story_title") or "")
            if rc != 0:
                errs = [e for st in (rep.get("stages") or {}).values() for e in (st.get("errors") or [])]
                errors.append(f"attempt {attempt + 1} ({title or story_id}): " + "; ".join(errs)[:400])
        if rc == 0:
            return 0
        if story_id:
            tried.add(story_id)
        if not topic:
            print(f"[main] Autopilot: '{title or story_id}' blocked by QA -> trying the next unposted story...")
    run_url = ""
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    send_telegram_text(f"[{BRAND_NAME}] Render blocked after {attempts} attempt(s).\n" + "\n".join(errors)[:3000]
                       + (f"\n{run_url}" if run_url else ""))
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description=f"{BRAND_NAME} Automated Crisis Rescue Engine")
    parser.add_argument("--dry-run", action="store_true", help="Render & run full QA without social publishing")
    parser.add_argument("--topic", default="", help="Optional Wikipedia title or URL override")
    parser.add_argument("--no-cloudflare", action="store_true", help="Use only local SVG cutout kit (skip FLUX)")
    parser.add_argument("--work-dir", type=Path, default=WORK_DIR)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    rc = run_autopilot(
        dry_run=args.dry_run,
        topic=args.topic.strip() or None,
        allow_cloudflare_cutouts=not args.no_cloudflare,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        max_stories=int(os.environ.get("AUTOPILOT_MAX_STORIES", "3") or 3),
    )
    sys.exit(rc)


if __name__ == "__main__":
    main()
