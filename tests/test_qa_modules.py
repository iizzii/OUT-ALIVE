"""Deterministic unit tests for all 4 NEWS246 Crisis Rescue QA stages and runner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.qa.audio_qa import run_audio_qa
from src.qa.image_qa import inspect_single_image, run_image_qa
from src.qa.runner import build_and_write_qa_report
from src.qa.story_qa import run_story_qa
from src.qa.video_qa import run_video_qa


# ---------------------------------------------------------------------------
# Helpers & synthetic fixtures
# ---------------------------------------------------------------------------

def _valid_extract() -> str:
    return (
        "The 2010 Copiapó mining accident occurred on August 5, 2010, at the San José copper-gold mine "
        "in the Atacama Desert near Copiapó, Chile. Thirty-three miners were trapped 700 meters underground "
        "for 69 days after a massive rock collapse sealed the main ramp. Rescue engineers drilled a narrow "
        "borehole to reach the refuge chamber and lowered the Fenix 2 rescue capsule to extract every miner alive."
    )


def _valid_script() -> dict[str, Any]:
    return {
        "story_id": "wiki_283940_copiapo",
        "wikipedia_url": "https://en.wikipedia.org/wiki/2010_Copiap%C3%B3_mining_accident",
        "headline_title": "33 Miners Trapped 2300 Feet Deep",
        "location": "Atacama, Chile",
        "year": "2010",
        "crisis_theme": "underground_shaft",
        "accent_color": "#F5A623",
        "status_label": "ACTIVE EXTRACTION",
        "source_label": "Source: Wikipedia Archive",
        "beats": [
            {
                "beat_index": 0,
                "role": "hook",
                "narration": "In August 2010, seven hundred thousand tons of rock sealed thirty-three miners two thousand three hundred feet beneath the Atacama Desert.",
                "scene_description": "Cross-section dark silhouette of deep collapsed vertical mine shaft with tiny amber headlamp beams below solid dark rock strata",
                "camera_motion": "pan_down",
                "weather_fx": "dust",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 2300,
                    "ruler_unit": "FT",
                    "callout_label": "COLLAPSED MAIN RAMP",
                    "callout_subtext": "ZERO EXIT ROUTE",
                    "target_ring_xy": [0.5, 0.55],
                },
            },
            {
                "beat_index": 1,
                "role": "obstacle",
                "narration": "For seventeen days, surface crews in Chile had zero radio contact while temperatures inside the dark refuge climbed past ninety degrees.",
                "scene_description": "Dim underground chamber silhouette with huddled black figures illuminated by a single narrow fading flashlight cone in dark charcoal slate",
                "camera_motion": "zoom_in",
                "weather_fx": "dust",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "time_elapsed",
                    "ruler_max_value": 17,
                    "ruler_unit": "DAYS",
                    "callout_label": "NO RADIO CONTACT",
                    "callout_subtext": "90F REFUGE HEAT",
                    "target_ring_xy": [0.5, 0.48],
                },
            },
            {
                "beat_index": 2,
                "role": "obstacle",
                "narration": "Standard drill bits snapped off course against fractured granite, forcing engineers to guide a narrow probe straight through half a mile of stone.",
                "scene_description": "Dark tactical side-view silhouette of surface drilling rig silhouette sending a thin glowing amber beam vertically through dark layered rock",
                "camera_motion": "micro_shake",
                "weather_fx": "dust",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 700,
                    "ruler_unit": "M",
                    "callout_label": "FRACTURED GRANITE",
                    "callout_subtext": "DRILL BIT DEFLECTION",
                    "target_ring_xy": [0.48, 0.52],
                },
            },
            {
                "beat_index": 3,
                "role": "climax",
                "narration": "After sixty-nine days underground, engineers lowered a twenty-one-inch steel capsule called Fenix Two down a freshly cased rescue shaft.",
                "scene_description": "Vertical cross-section dark silhouette of a narrow cylindrical rescue capsule rising along a lit cable inside a dark bore shaft",
                "camera_motion": "pan_up",
                "weather_fx": "sonar_only",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 2300,
                    "ruler_unit": "FT",
                    "callout_label": "FENIX TWO CAPSULE",
                    "callout_subtext": "21-INCH STEEL TUBE",
                    "target_ring_xy": [0.5, 0.44],
                },
            },
        ],
        "aftermath_beat": {
            "narration": "Over twenty-two hours in October 2010, every single one of the thirty-three Chilean miners reached the surface alive in Copiapo.",
            "hero_or_event_name": "San Jose 33 Miners",
            "date_location": "OCTOBER 2010 • ATACAMA, CHILE",
            "stat_badge": "69 DAYS UNDERGROUND",
            "aftermath_summary": "All 33 miners extracted alive through a 21-inch borehole after 69 days trapped.",
        },
        "publish_meta": {
            "yt_title": "How 33 Miners Survived 2300 Feet Underground #Shorts",
            "yt_description": "Factual recap of the 2010 Copiapo mine rescue. https://en.wikipedia.org/wiki/2010_Copiap%C3%B3_mining_accident",
            "ig_caption": "69 days underground. #Rescue #Survival #Chile #TrueStory #NEWS246",
        },
    }


def _make_dark_tactical_jpeg(path: Path, seed: int = 1) -> Path:
    rng = np.random.default_rng(seed)
    # Dark charcoal gradient + textured silhouette contrast (mean ~58, std ~36, entropy > 6.5, size > 40KB)
    y = np.linspace(15, 95, 640, dtype=np.float32)[:, None]
    x = np.linspace(10, 80, 640, dtype=np.float32)[None, :]
    noise = rng.normal(0, 22, (640, 640)).astype(np.float32)
    base = np.clip(0.55 * y + 0.35 * x + noise, 0, 220)
    # Add dark silhouette block + bright amber rim accent
    base[220:520, 260:380] = np.clip(rng.normal(16, 4, (300, 120)), 0, 40)
    r = np.clip(base * 1.15, 0, 230).astype(np.uint8)
    g = np.clip(base * 0.92, 0, 210).astype(np.uint8)
    b = np.clip(base * 0.78, 0, 190).astype(np.uint8)
    rgb = np.stack([r, g, b], axis=-1)
    Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=92)
    return path


def _make_solid_jpeg(path: Path, value: int, size: tuple[int, int] = (640, 640)) -> Path:
    arr = np.full((size[1], size[0], 3), value, dtype=np.uint8)
    Image.fromarray(arr, mode="RGB").save(path, format="JPEG", quality=95)
    return path


def _write_ass(
    path: Path,
    *,
    margin_l: int = 110,
    margin_r: int = 110,
    margin_v: int = 440,
    lines: list[tuple[str, str, str]] | None = None,
) -> Path:
    events = lines or [
        ("0:00:00.00", "0:00:10.00", "{\\c&H0023A6F5&}SEVEN HUNDRED{\\c&H00FFFFFF&} TONS"),
        ("0:00:10.00", "0:00:20.00", "SEALED MINERS"),
        ("0:00:20.00", "0:00:30.00", "BENEATH CHILE"),
        ("0:00:30.00", "0:00:38.50", "ALL THIRTY-THREE"),
    ]
    body = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: RescueCap,DejaVu Sans,56,&H00FFFFFF&,&H0023A6F5&,&H00000000&,&H90000000&,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,{margin_l},{margin_r},{margin_v},1",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for st, en, txt in events:
        body.append(f"Dialogue: 0,{st},{en},RescueCap,,0,0,0,,{txt}")
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Stage 1: story_qa tests
# ---------------------------------------------------------------------------

def test_story_qa_pass_and_grammar_autofix(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_script()
    script["beats"][1]["narration"] = (
        "In United States crews sent specialized drill rigs to Chile while temperatures inside the dark refuge climbed past ninety degrees."
    )
    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is True, res["errors"]
    assert res["auto_fixes"] >= 1
    assert "In the United States" in script["beats"][1]["narration"]


def test_story_qa_blocks_cliche_duplicate_and_prompt_leak(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": [{"story_id": "wiki_283940_copiapo"}]}), encoding="utf-8")
    script = _valid_script()
    script["aftermath_beat"]["narration"] = (
        "All thirty-three Chilean miners survived in Copiapo proving that you should never give up when things get hard."
    )
    script["beats"][0]["scene_description"] = "Dark shaft with a bright red arrow and depth ruler painted on the wall."
    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "duplicate" in joined
    assert "cliché" in joined
    assert "forbidden text/hud" in joined


def test_story_qa_blocks_ungrounded_year(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_script()
    script["year"] = "1999"
    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    assert any("year '1999'" in e for e in res["errors"])


# ---------------------------------------------------------------------------
# Stage 2: image_qa tests
# ---------------------------------------------------------------------------

def test_image_qa_pass_and_reject_bright_or_flat(tmp_path: Path) -> None:
    good = _make_dark_tactical_jpeg(tmp_path / "good.jpg", seed=7)
    res_good = inspect_single_image(good)
    assert res_good["passed"] is True, res_good["errors"]

    whiteout = _make_solid_jpeg(tmp_path / "white.jpg", value=250)
    res_white = inspect_single_image(whiteout)
    assert res_white["passed"] is False

    pitch_black = _make_solid_jpeg(tmp_path / "black.jpg", value=3)
    res_black = inspect_single_image(pitch_black)
    assert res_black["passed"] is False


def test_image_qa_auto_heal_recovers_and_blocks_after_max_retries(tmp_path: Path) -> None:
    script = _valid_script()
    for i in range(4):
        _make_dark_tactical_jpeg(tmp_path / f"beat_{i}.jpg", seed=i + 10)
    # Break beat 1 with a bright solid frame
    _make_solid_jpeg(tmp_path / "beat_1.jpg", value=245)

    def heal_ok(beat_idx: int, _beat: dict[str, Any], work_dir: Path, _hint: str) -> Path:
        return _make_dark_tactical_jpeg(work_dir / f"beat_{beat_idx}.jpg", seed=99)

    res_healed = run_image_qa(script, tmp_path, regenerate_fn=heal_ok, enable_vision=False, max_retries=2)
    assert res_healed["passed"] is True, res_healed["errors"]
    assert res_healed["retries_used"] == 1

    # Now verify hard failure after 2 retries if regen still produces bad frames
    _make_solid_jpeg(tmp_path / "beat_2.jpg", value=245)

    def heal_fail(beat_idx: int, _beat: dict[str, Any], work_dir: Path, _hint: str) -> Path:
        return _make_solid_jpeg(work_dir / f"beat_{beat_idx}.jpg", value=248)

    res_blocked = run_image_qa(script, tmp_path, regenerate_fn=heal_fail, enable_vision=False, max_retries=2)
    assert res_blocked["passed"] is False
    assert res_blocked["retries_used"] == 2


# ---------------------------------------------------------------------------
# Stage 3: audio_qa tests
# ---------------------------------------------------------------------------

def test_audio_qa_pass_and_fail_cases(tmp_path: Path) -> None:
    audio_file = tmp_path / "audio_mix.m4a"
    audio_file.write_bytes(b"synthetic-m4a")
    ass_ok = _write_ass(tmp_path / "ok.ass")

    res_ok = run_audio_qa(
        audio_file,
        ass_ok,
        spoken_duration=40.0,
        duration_override=41.8,
        volume_override=(-15.4, -1.6),
    )
    assert res_ok["passed"] is True, res_ok["errors"]

    # Unsafe margin + overly long caption line + overlapping timestamps + clipping audio
    ass_bad = _write_ass(
        tmp_path / "bad.ass",
        margin_l=40,
        margin_v=200,
        lines=[
            ("0:00:00.00", "0:00:10.00", "THIS LINE IS DEFINITELY WAY TOO LONG FOR MOBILE"),
            ("0:00:08.00", "0:00:15.00", "OVERLAP"),
        ],
    )
    res_bad = run_audio_qa(
        audio_file,
        ass_bad,
        spoken_duration=40.0,
        duration_override=24.0,
        volume_override=(-34.0, 0.0),
    )
    assert res_bad["passed"] is False
    joined = " | ".join(res_bad["errors"]).lower()
    assert "duration" in joined
    assert "quiet" in joined
    assert "clipping" in joined
    assert "marginl" in joined
    assert "overlapping" in joined
    assert "22 chars" in joined


# ---------------------------------------------------------------------------
# Stage 4: video_qa + runner tests
# ---------------------------------------------------------------------------

def _valid_probe() -> dict[str, Any]:
    return {
        "duration_sec": 44.5,
        "size_bytes": 7_500_000,
        "video": {
            "width": 1080,
            "height": 1920,
            "codec_name": "h264",
            "pix_fmt": "yuv420p",
            "avg_frame_rate": "24/1",
        },
        "audio": {
            "codec_name": "aac",
            "sample_rate": "48000",
        },
    }


def _make_moving_frames(tmp_path: Path) -> list[tuple[float, Image.Image]]:
    frames: list[tuple[float, Image.Image]] = []
    for i in range(6):
        p = _make_dark_tactical_jpeg(tmp_path / f"f_{i}.jpg", seed=100 + i * 7)
        with Image.open(p) as im:
            # Shift bright band across frames to guarantee motion MAD >> 1.5
            arr = np.asarray(im.convert("RGB")).copy()
            band = 60 + i * 80
            arr[band : band + 90, 120:520] = (230, 160, 45)
            frames.append((2.0 + i * 7.0, Image.fromarray(arr, mode="RGB")))
    return frames


def test_video_qa_pass_and_contact_sheet(tmp_path: Path) -> None:
    mp4 = tmp_path / "final.mp4"
    mp4.write_bytes(b"0" * 1024)
    sheet = tmp_path / "qa_contact_sheet.jpg"

    res = run_video_qa(
        mp4,
        sheet,
        probe_override=_valid_probe(),
        volume_override=(-15.2, -1.5),
        tail_volume_override=-36.0,
        frames_override=_make_moving_frames(tmp_path),
    )
    assert res["passed"] is True, res["errors"]
    assert sheet.is_file() and sheet.stat().st_size > 10_000


def test_video_qa_blocks_frozen_black_and_bad_probe(tmp_path: Path) -> None:
    mp4 = tmp_path / "final.mp4"
    mp4.write_bytes(b"0" * 1024)
    sheet = tmp_path / "qa_contact_sheet.jpg"

    # Identical frozen dark frames + one solid black frame
    base_img = Image.open(_make_dark_tactical_jpeg(tmp_path / "base.jpg", seed=5)).convert("RGB")
    black_img = Image.fromarray(np.zeros((640, 640, 3), dtype=np.uint8), mode="RGB")
    frozen_frames = [
        (2.0, base_img.copy()),
        (9.0, base_img.copy()),
        (16.0, base_img.copy()),
        (23.0, base_img.copy()),
        (30.0, base_img.copy()),
        (37.0, black_img),
    ]
    bad_probe = _valid_probe()
    bad_probe["video"]["width"] = 720
    bad_probe["duration_sec"] = 63.0

    res = run_video_qa(
        mp4,
        sheet,
        probe_override=bad_probe,
        volume_override=(-15.0, -1.5),
        tail_volume_override=-15.2,
        frames_override=frozen_frames,
    )
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "1080x1920" in joined
    assert "duration" in joined
    assert "abrupt ending" in joined
    assert "solid black" in joined
    assert "frozen animation" in joined


def test_qa_runner_writes_report_and_github_summary(tmp_path: Path, monkeypatch: Any) -> None:
    summary_md = tmp_path / "summary.md"
    report_json = tmp_path / "qa_report.json"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_md))

    stages = {
        "story_qa": {"stage": "story_qa", "passed": True, "errors": []},
        "image_qa": {"stage": "image_qa", "passed": True, "retries_used": 1, "errors": []},
        "audio_qa": {"stage": "audio_qa", "passed": True, "errors": []},
        "video_qa": {"stage": "video_qa", "passed": True, "errors": []},
    }
    report = build_and_write_qa_report(
        stages=stages,
        meta={
            "story_id": "wiki_283940_copiapo",
            "story_title": "2010 Copiapo mining accident",
            "duration_sec": 44.5,
            "crisis_theme": "underground_shaft",
            "has_real_photo": True,
        },
        report_path=report_json,
    )
    assert report["passed"] is True
    assert report["score"] == 98
    assert report_json.is_file()
    md = summary_md.read_text(encoding="utf-8")
    assert "NEWS246 Crisis Rescue QA Scorecard" in md
    assert "PASSED" in md
