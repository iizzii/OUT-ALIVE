"""GitHub-side preview render: fixture script -> persistent world frames, contact sheet, storyboard & QA report.

Runs WITHOUT Gemini / TTS so every engine change can be visually verified on GitHub Actions:

    python scripts/preview_render.py --fixture tests/fixtures/tham_luang.json --out output/preview_tham_luang --mp4
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from src.qa.story_qa import run_story_qa  # noqa: E402
from src.qa.video_qa import (  # noqa: E402
    SAMPLE_FRACS,
    analyze_frames_and_build_contact_sheet,
    audit_intra_beat_stage_motion,
    audit_layout_telemetry,
    audit_stage_template_clean,
)
from src.rescue.config import BEAT_PAUSE_SEC, PRE_AFTERMATH_PAUSE_SEC, STAGE_TEMPLATE_PATH, TAIL_PAD_SEC  # noqa: E402
from src.rescue.script_director import normalize_and_validate  # noqa: E402
from src.rescue.stage_renderer import build_stage_payload, capture_stage_frames, summarize_layout_telemetry  # noqa: E402
from src.rescue.story_fetcher import RescueStory  # noqa: E402

SEC_PER_WORD = 0.355  # edge-tts AndrewNeural at +10%


def synthetic_timeline(script: dict[str, Any]) -> dict[str, Any]:
    """Approximate audio_engine timeline.json (same structure) from narration word counts."""
    beats: list[dict[str, Any]] = []
    cursor = 0.0
    n = len(script["beats"])
    for i, beat in enumerate(script["beats"]):
        dur = max(4.5, len(beat["narration"].split()) * SEC_PER_WORD)
        pause = PRE_AFTERMATH_PAUSE_SEC if i == n - 1 else BEAT_PAUSE_SEC
        beats.append({"beat_index": i, "role": beat["role"], "start": round(cursor, 3),
                      "end": round(cursor + dur + pause, 3), "speech_end": round(cursor + dur, 3),
                      "duration": round(dur, 3)})
        cursor += dur + pause
    am_dur = max(4.5, len(script["aftermath_beat"]["narration"].split()) * SEC_PER_WORD)
    return {
        "spoken_duration": round(cursor + am_dur, 3),
        "tail_pad_sec": TAIL_PAD_SEC,
        "total_duration": round(cursor + am_dur + TAIL_PAD_SEC, 3),
        "beats": beats,
        "aftermath": {"start": round(cursor, 3), "end": round(cursor + am_dur, 3), "duration": round(am_dur, 3)},
    }


def _nearest(frames: dict[float, Image.Image], t: float) -> Image.Image:
    key = min(frames, key=lambda k: abs(k - t))
    return frames[key]


def build_storyboard(frames: dict[float, Image.Image], timeline: dict[str, Any], out_path: Path) -> None:
    """5 beats x 3 moments (15% / 50% / 85%) + aftermath, labelled, to eyeball continuity across beats."""
    cell_w, cell_h, pad = 270, 480, 10
    rows = len(timeline["beats"]) + 1
    sheet = Image.new("RGB", (3 * cell_w + 4 * pad, rows * (cell_h + pad) + pad), (8, 11, 16))
    draw = ImageDraw.Draw(sheet)
    for r, tb in enumerate(timeline["beats"]):
        for c, frac in enumerate((0.15, 0.5, 0.85)):
            t = tb["start"] + frac * (tb["end"] - tb["start"])
            tile = _nearest(frames, t).resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            x, y = pad + c * (cell_w + pad), pad + r * (cell_h + pad)
            sheet.paste(tile, (x, y))
            draw.rectangle([x + 6, y + 6, x + 150, y + 28], fill=(5, 8, 12))
            draw.text((x + 12, y + 10), f"B{r} {tb['role']} {int(frac * 100)}%", fill=(245, 166, 35))
    am = timeline["aftermath"]
    for c, frac in enumerate((0.1, 0.5, 0.9)):
        t = am["start"] + frac * am["duration"]
        tile = _nearest(frames, t).resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        x, y = pad + c * (cell_w + pad), pad + (rows - 1) * (cell_h + pad)
        sheet.paste(tile, (x, y))
        draw.text((x + 12, y + 10), f"AFTERMATH {int(frac * 100)}%", fill=(245, 166, 35))
    sheet.save(out_path, format="JPEG", quality=86)


def main() -> int:
    ap = argparse.ArgumentParser(description="OUT ALIVE persistent-world preview render (no LLM/TTS)")
    ap.add_argument("--fixture", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fps", type=int, default=8, help="Frame grid / preview MP4 fps")
    ap.add_argument("--mp4", action="store_true", help="Also encode a silent preview MP4")
    ap.add_argument("--strict", action="store_true", help="Exit 1 when any QA gate fails")
    args = ap.parse_args()

    data = json.loads(args.fixture.read_text(encoding="utf-8"))
    story = RescueStory(**data["story"])
    script = normalize_and_validate(data["script"], story)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    story_res = run_story_qa(json.loads(json.dumps(script)), story.extract, allow_posted=True)
    timeline = synthetic_timeline(script)
    (args.out / "timeline.json").write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")

    total = timeline["total_duration"]
    grid = [round(i / args.fps, 4) for i in range(int(total * args.fps))]
    sample_ts = [max(0.1, min(total - 0.1, total * f)) for f in SAMPLE_FRACS]
    pair_ts: list[tuple[int, float, float]] = []
    for tb in timeline["beats"]:
        dur = tb["end"] - tb["start"]
        pair_ts.append((tb["beat_index"], tb["start"] + 0.15 * dur, tb["start"] + 0.80 * dur))
    extra = sample_ts + [t for _, a, b in pair_ts for t in (a, b)]
    times = sorted(set(grid + [round(t, 4) for t in extra]))

    payload = build_stage_payload(script_data=script, timeline=timeline, work_dir=args.out)
    raw_frames, samples = capture_stage_frames(payload, times, jpeg_quality=88)
    frames = {t: Image.open(io.BytesIO(b)).convert("RGB") for t, b in raw_frames}

    sheet_path = args.out / "qa_contact_sheet.jpg"
    sheet_res = analyze_frames_and_build_contact_sheet([(t, _nearest(frames, t)) for t in sample_ts], sheet_path)
    motion_res = audit_intra_beat_stage_motion([(b, _nearest(frames, a), _nearest(frames, c)) for b, a, c in pair_ts])
    tel = summarize_layout_telemetry([s for s in samples if s["t"] in set(grid)])
    (args.out / "layout_telemetry.json").write_text(json.dumps(tel, indent=2) + "\n", encoding="utf-8")
    tel_res = audit_layout_telemetry(tel, expected_beats=len(timeline["beats"]))
    template_errs = audit_stage_template_clean(STAGE_TEMPLATE_PATH)
    build_storyboard(frames, timeline, args.out / "storyboard.jpg")
    for tb in timeline["beats"]:
        mid = tb["start"] + 0.6 * (tb["end"] - tb["start"])
        _nearest(frames, mid).save(args.out / f"beat_{tb['beat_index']}.jpg", quality=90)

    if args.mp4 and shutil.which("ffmpeg"):
        mp4_path = args.out / "preview_silent.mp4"
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate",
             str(args.fps), "-i", "-", "-vf", "scale=540:960,format=yuv420p", "-c:v", "libx264", "-preset", "fast",
             "-crf", "24", "-movflags", "+faststart", str(mp4_path)],
            stdin=subprocess.PIPE,
        )
        assert proc.stdin is not None
        grid_set = set(grid)
        for t, b in raw_frames:
            if t in grid_set:
                proc.stdin.write(b)
        proc.stdin.close()
        proc.wait(timeout=300)

    report = {
        "fixture": str(args.fixture),
        "world_type": script["world_type"],
        "story_qa": {"passed": story_res["passed"], "errors": story_res["errors"]},
        "contact_sheet": {"passed": sheet_res["passed"], "errors": sheet_res["errors"]},
        "intra_beat_motion": motion_res,
        "stage_telemetry": tel_res,
        "template_clean": {"passed": not template_errs, "errors": template_errs},
        "frames_rendered": len(raw_frames),
    }
    (args.out / "preview_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    ok = all([story_res["passed"], sheet_res["passed"], motion_res["passed"], tel_res["passed"], not template_errs])
    print(json.dumps({k: (v if k in ("world_type", "frames_rendered") else v.get("passed") if isinstance(v, dict) else v)
                      for k, v in report.items()}, indent=2))
    if not ok:
        print("PREVIEW QA ERRORS:")
        for section in ("story_qa", "contact_sheet", "intra_beat_motion", "stage_telemetry", "template_clean"):
            for err in report[section].get("errors", []):
                print(f"  [{section}] {err}")
    return 0 if (ok or not args.strict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
