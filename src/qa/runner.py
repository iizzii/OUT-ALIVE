"""Aggregates 4-stage QA results into output/qa_report.json and writes $GITHUB_STEP_SUMMARY."""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

from src.rescue.config import BRAND_NAME


def compute_score(stages: dict[str, dict[str, Any]]) -> int:
    """Compute a 0-100 quality score across the 4 QA stages (25 points each, small penalty per retry/warning)."""
    score = 0
    for key in ("story_qa", "image_qa", "audio_qa", "video_qa"):
        st = stages.get(key)
        if not st:
            continue
        if st.get("passed"):
            pts = 25
            pts -= min(5, int(st.get("retries_used", 0)) * 2)
            pts -= min(3, len(st.get("warnings") or []))
            score += max(0, pts)
    return max(0, min(100, score))


def build_and_write_qa_report(
    *,
    stages: dict[str, dict[str, Any]],
    meta: dict[str, Any],
    report_path: Path,
) -> dict[str, Any]:
    """Write output/qa_report.json and append a Markdown scorecard to $GITHUB_STEP_SUMMARY."""
    required = ("story_qa", "image_qa", "audio_qa", "video_qa")
    all_passed = all(bool((stages.get(k) or {}).get("passed")) for k in required)
    total_retries = sum(int((stages.get(k) or {}).get("retries_used", 0)) for k in required)
    score = compute_score(stages)

    report = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "passed": all_passed,
        "score": score,
        "retries_total": total_retries,
        "meta": meta,
        "stages": stages,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_github_step_summary(report)
    return report


def _badge(stage_res: dict[str, Any] | None) -> str:
    if not stage_res:
        return "SKIPPED"
    return "PASS" if stage_res.get("passed") else "FAIL"


def _write_github_step_summary(report: dict[str, Any]) -> None:
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_file:
        return
    meta = report.get("meta") or {}
    stages = report.get("stages") or {}
    status_label = "PASSED" if report.get("passed") else "BLOCKED (FAILED QA)"

    lines = [
        f"## {BRAND_NAME} Crisis Rescue QA Scorecard — **{status_label}** ({report.get('score', 0)}/100)",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Story | {meta.get('story_title', 'N/A')} (`{meta.get('story_id', 'N/A')}`) |",
        f"| Duration | {meta.get('duration_sec', 'N/A')}s |",
        f"| Theme | `{meta.get('crisis_theme', 'N/A')}` |",
        f"| Real Photo? | {'Yes' if meta.get('has_real_photo') else 'No (Dossier Card)'} |",
        f"| Auto-Heal Retries | {report.get('retries_total', 0)} |",
        f"| Stage 1 — Story & Choreography QA | **{_badge(stages.get('story_qa'))}** |",
        f"| Stage 2 — Cutout & Alpha QA | **{_badge(stages.get('image_qa'))}** |",
        f"| Stage 3 — Audio, Captions & Sync QA | **{_badge(stages.get('audio_qa'))}** |",
        f"| Stage 4 — Video & Stage-Motion QA | **{_badge(stages.get('video_qa'))}** |",
        "",
    ]

    all_errors: list[str] = []
    for k in ("story_qa", "image_qa", "audio_qa", "video_qa"):
        for err in (stages.get(k) or {}).get("errors") or []:
            all_errors.append(f"- `{k}`: {err}")
    if all_errors:
        lines.append("### Blocking QA Errors")
        lines.extend(all_errors)
        lines.append("")

    Path(summary_file).parent.mkdir(parents=True, exist_ok=True)
    with Path(summary_file).open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
