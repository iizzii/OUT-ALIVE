"""Deterministic unit tests for OUT ALIVE Moving Cutout Choreography & 4-Stage QA modules."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.qa.audio_qa import run_audio_qa
from src.qa.image_qa import inspect_cutout_png, run_cutout_qa
from src.qa.runner import build_and_write_qa_report
from src.qa.story_qa import run_story_qa
from src.qa.video_qa import run_video_qa
from src.rescue.cutout_factory import white_knockout_to_rgba


# ---------------------------------------------------------------------------
# Synthetic fixtures
# ---------------------------------------------------------------------------

def _valid_extract() -> str:
    return (
        "The 2023 Uttarakhand tunnel rescue took place after a section of the Silkyara Bend–Barkot tunnel "
        "collapsed in Uttarkashi, India on 12 November 2023, trapping 41 construction workers behind 60 meters "
        "of rock debris. Heavy auger drilling machines jammed on steel rebar before rat-hole miners excavated "
        "the final stretch by hand, pulling all 41 workers out alive after 17 days."
    )


def _valid_cutout_script() -> dict[str, Any]:
    return {
        "story_id": "wiki_75314833_uttarakhand",
        "wikipedia_url": "https://en.wikipedia.org/wiki/Uttarakhand_tunnel_rescue",
        "headline_title": "41 Workers Sealed Behind 200ft Rock",
        "location": "Uttarkashi, India",
        "year": "2023",
        "crisis_theme": "underground_shaft",
        "accent_color": "#F5A623",
        "status_label": "TUNNEL COLLAPSE",
        "source_label": "Source: Wikipedia Archive",
        "beats": [
            {
                "beat_index": 0,
                "role": "hook",
                "narration": "Forty-one workers were sealed behind two hundred feet of collapsed mountain rock while oxygen slowly dropped inside the dark tunnel.",
                "status_label": "TUNNEL COLLAPSE",
                "stage_backdrop": "tunnel_cross_section",
                "weather_fx": "debris",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 200,
                    "ruler_unit": "FT",
                    "callout_label": "200-FOOT DEBRIS WALL",
                    "callout_subtext": "41 WORKERS TRAPPED",
                    "target_ring_xy": [0.48, 0.52],
                },
                "cutouts": [
                    {
                        "asset_id": "worker_crouching",
                        "custom_prompt": "",
                        "role": "victim",
                        "tint": "amber",
                        "start_xy": [0.74, 0.56],
                        "end_xy": [0.74, 0.56],
                        "scale": 0.9,
                        "flip_x": False,
                        "motion_verb": "huddle_shake",
                        "trigger_p": 0.15,
                        "sfx_cue": "none",
                    },
                    {
                        "asset_id": "rock_debris_pile",
                        "custom_prompt": "",
                        "role": "hazard",
                        "tint": "dark",
                        "start_xy": [0.45, 0.24],
                        "end_xy": [0.45, 0.56],
                        "scale": 1.3,
                        "flip_x": False,
                        "motion_verb": "drop_collapse",
                        "trigger_p": 0.22,
                        "sfx_cue": "impact_boom",
                    },
                ],
            },
            {
                "beat_index": 1,
                "role": "obstacle",
                "narration": "In United States and Indian engineers flew in a heavy auger drill, but twisted steel rebar snapped its blades halfway through.",
                "status_label": "AUGER JAMMED",
                "stage_backdrop": "tunnel_cross_section",
                "weather_fx": "dust",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 60,
                    "ruler_unit": "M",
                    "callout_label": "STEEL REBAR MESH",
                    "callout_subtext": "AUGER BLADES SNAPPED",
                    "target_ring_xy": [0.56, 0.52],
                },
                "cutouts": [
                    {
                        "asset_id": "auger_drill",
                        "custom_prompt": "",
                        "role": "hero_prop",
                        "tint": "white",
                        "start_xy": [0.22, 0.54],
                        "end_xy": [0.52, 0.54],
                        "scale": 1.05,
                        "flip_x": False,
                        "motion_verb": "drill_advance_and_jam",
                        "trigger_p": 0.20,
                        "sfx_cue": "metal_jam",
                    },
                    {
                        "asset_id": "steel_rebar",
                        "custom_prompt": "",
                        "role": "hazard",
                        "tint": "crimson",
                        "start_xy": [0.64, 0.54],
                        "end_xy": [0.64, 0.54],
                        "scale": 1.0,
                        "flip_x": False,
                        "motion_verb": "static_anchor",
                        "trigger_p": 0.0,
                        "sfx_cue": "none",
                    },
                ],
            },
            {
                "beat_index": 2,
                "role": "obstacle",
                "narration": "Crews in Uttarkashi drilled a narrow six-inch food pipeline to deliver hot meals while preparing a backup vertical shaft from above.",
                "status_label": "SUPPLY PIPE LINKED",
                "stage_backdrop": "shaft_vertical",
                "weather_fx": "dust",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "time_elapsed",
                    "ruler_max_value": 17,
                    "ruler_unit": "DAYS",
                    "callout_label": "6-INCH LIFELINE",
                    "callout_subtext": "FOOD & OXYGEN FLOW",
                    "target_ring_xy": [0.50, 0.48],
                },
                "cutouts": [
                    {
                        "asset_id": "drill_rig_vertical",
                        "custom_prompt": "",
                        "role": "hero_prop",
                        "tint": "steel",
                        "start_xy": [0.50, 0.30],
                        "end_xy": [0.50, 0.30],
                        "scale": 1.0,
                        "flip_x": False,
                        "motion_verb": "static_anchor",
                        "trigger_p": 0.0,
                        "sfx_cue": "drill_rumble",
                    },
                    {
                        "asset_id": "rescuer_rappelling",
                        "custom_prompt": "",
                        "role": "rescuer",
                        "tint": "amber",
                        "start_xy": [0.50, 0.34],
                        "end_xy": [0.50, 0.58],
                        "scale": 0.9,
                        "flip_x": False,
                        "motion_verb": "descend_vertical",
                        "trigger_p": 0.15,
                        "sfx_cue": "none",
                    },
                ],
            },
            {
                "beat_index": 3,
                "role": "climax",
                "narration": "Finally, rat-hole miners crawled through a cramped steel escape pipe, clearing the final rock wall by hand until light broke through.",
                "status_label": "BREAKTHROUGH",
                "stage_backdrop": "tunnel_cross_section",
                "weather_fx": "sonar_only",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "count_gauge",
                    "ruler_max_value": 41,
                    "ruler_unit": "MEN",
                    "callout_label": "MANUAL EXCAVATION",
                    "callout_subtext": "FINAL ROCK CLEARED",
                    "target_ring_xy": [0.60, 0.54],
                },
                "cutouts": [
                    {
                        "asset_id": "steel_pipe",
                        "custom_prompt": "",
                        "role": "background_prop",
                        "tint": "steel",
                        "start_xy": [0.46, 0.55],
                        "end_xy": [0.46, 0.55],
                        "scale": 1.35,
                        "flip_x": False,
                        "motion_verb": "static_anchor",
                        "trigger_p": 0.0,
                        "sfx_cue": "none",
                    },
                    {
                        "asset_id": "miner_crawling",
                        "custom_prompt": "",
                        "role": "rescuer",
                        "tint": "amber",
                        "start_xy": [0.30, 0.55],
                        "end_xy": [0.68, 0.55],
                        "scale": 0.95,
                        "flip_x": False,
                        "motion_verb": "crawl_forward",
                        "trigger_p": 0.10,
                        "sfx_cue": "none",
                    },
                ],
            },
        ],
        "aftermath_beat": {
            "narration": "After seventeen days trapped underground in India, all forty-one workers were wheeled through the rescue pipe into waiting ambulances alive.",
            "hero_or_event_name": "Silkyara 41 Workers",
            "date_location": "NOVEMBER 2023 • UTTARKASHI, INDIA",
            "stat_badge": "41 SAVED • 17 DAYS",
            "aftermath_summary": "All 41 workers extracted alive from the Silkyara tunnel after 17 days.",
        },
        "publish_meta": {
            "yt_title": "41 Workers Trapped Behind 200 Feet of Rock #Shorts",
            "yt_description": "Factual recap. https://en.wikipedia.org/wiki/Uttarakhand_tunnel_rescue #OutAlive #Shorts",
            "ig_caption": "41 workers sealed underground. #OutAlive #SurvivalStories #RealRescue #Tunnel #Shorts",
        },
    }


def _make_valid_black_on_white_jpeg_bytes() -> bytes:
    """Synthetic pure-black silhouette centered on pure-white background (~65% transparent after knockout)."""
    arr = np.full((256, 256, 3), 255, dtype=np.uint8)
    arr[64:192, 64:192] = 0  # centered solid black silhouette (25% of area -> 75% white)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _write_ass(
    path: Path,
    *,
    margin_l: int = 110,
    margin_r: int = 110,
    margin_v: int = 440,
    lines: list[tuple[str, str, str]] | None = None,
) -> Path:
    events = lines or [
        ("0:00:00.00", "0:00:10.00", "{\\c&H0023A6F5&}FORTY-ONE{\\c&H00FFFFFF&} WORKERS"),
        ("0:00:10.00", "0:00:20.00", "SEALED BEHIND"),
        ("0:00:20.00", "0:00:30.00", "COLLAPSED ROCK"),
        ("0:00:30.00", "0:00:38.50", "PULLED OUT ALIVE"),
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
# Stage 1: story_qa tests (date-opener, ruler whitelist, dynamic status, choreography)
# ---------------------------------------------------------------------------

def test_story_qa_passes_valid_cutout_choreography_and_autofixes_grammar(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_cutout_script()
    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is True, res["errors"]
    assert res["unique_statuses"] == 4
    assert res["auto_fixes"] >= 1
    assert "In the United States" in script["beats"][1]["narration"]


def test_story_qa_rejects_date_opener_and_invalid_nh_ruler_unit(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_cutout_script()
    script["beats"][0]["narration"] = (
        "On November 12, 2023, forty-one workers were trapped inside a collapsed highway tunnel in Uttarkashi."
    )
    script["beats"][0]["hud_overlay"]["ruler_unit"] = "NH"

    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "date/year/time" in joined
    assert "invalid ruler_unit 'nh'" in joined


def test_story_qa_rejects_frozen_status_and_static_only_cutouts(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_cutout_script()
    for b in script["beats"]:
        b["status_label"] = "ACTIVE EXTRACTION"
    for co in script["beats"][1]["cutouts"]:
        co["motion_verb"] = "static_anchor"
    script["beats"][2]["cutouts"][0]["start_xy"] = [0.02, 0.95]  # out of safe bounds

    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "dynamic status gate" in joined
    assert "zero moving cutouts" in joined
    assert "out of safe bounds" in joined


# ---------------------------------------------------------------------------
# Stage 2: image_qa cutout white-knockout & alpha gate tests
# ---------------------------------------------------------------------------

def test_white_knockout_and_cutout_alpha_gate(tmp_path: Path) -> None:
    rgba = white_knockout_to_rgba(_make_valid_black_on_white_jpeg_bytes())
    good_png = tmp_path / "capsule.png"
    rgba.save(good_png, format="PNG")
    # Pad canvas so transparent border is clearly > 20%
    canvas = Image.new("RGBA", (256, 256), (255, 255, 255, 0))
    canvas.paste(rgba, (60, 60))
    canvas.save(good_png, format="PNG")

    res_ok = inspect_cutout_png(good_png)
    assert res_ok["passed"] is True, res_ok["errors"]
    assert 0.20 <= res_ok["metrics"]["transparent_ratio"] <= 0.92

    # Opaque white box (0% transparent) must FAIL
    opaque_png = tmp_path / "opaque.png"
    Image.new("RGBA", (256, 256), (255, 255, 255, 255)).save(opaque_png, format="PNG")
    assert inspect_cutout_png(opaque_png)["passed"] is False

    # Completely blank PNG (100% transparent) must FAIL
    blank_png = tmp_path / "blank.png"
    Image.new("RGBA", (256, 256), (255, 255, 255, 0)).save(blank_png, format="PNG")
    assert inspect_cutout_png(blank_png)["passed"] is False


def test_run_cutout_qa_retries_and_falls_back_to_local_svg(tmp_path: Path) -> None:
    script = _valid_cutout_script()
    # Add a custom non-core asset whose generated PNG is broken (opaque white box)
    script["beats"][0]["cutouts"][1]["asset_id"] = "mining_rescue_capsule"
    script["beats"][0]["cutouts"][1]["custom_prompt"] = "yellow mining rescue capsule"
    (tmp_path / "cutouts").mkdir(parents=True, exist_ok=True)
    bad_png = tmp_path / "cutouts" / "mining_rescue_capsule.png"
    Image.new("RGBA", (256, 256), (255, 255, 255, 255)).save(bad_png, format="PNG")

    def regen_still_bad(aid: str, _prompt: str, wd: Path, **_kw: Any) -> Path:
        p = wd / "cutouts" / f"{aid}.png"
        Image.new("RGBA", (256, 256), (255, 255, 255, 255)).save(p, format="PNG")
        return p

    res = run_cutout_qa(script, tmp_path, regenerate_fn=regen_still_bad)
    assert res["passed"] is True, res["errors"]
    assert res["retries_used"] == 1
    # Must gracefully map capsule -> steel_pipe local cutout and delete broken PNG
    assert script["beats"][0]["cutouts"][1]["asset_id"] == "steel_pipe"
    assert not bad_png.exists()


def test_all_52_bespoke_png_cutouts_pass_alpha_and_border_qa() -> None:
    from src.rescue.config import CORE_CUTOUT_IDS, CUTOUTS_DIR

    assert len(CORE_CUTOUT_IDS) == 52
    for aid in CORE_CUTOUT_IDS:
        png_p = CUTOUTS_DIR / f"{aid}.png"
        assert png_p.is_file(), f"Missing bespoke cutout PNG: {png_p}"
        res = inspect_cutout_png(png_p, require_clean_border=True)
        assert res["passed"] is True, f"{aid} failed cutout QA: {res['errors']}"


# ---------------------------------------------------------------------------
# Stage 3: audio_qa + timeline sync tests
# ---------------------------------------------------------------------------

def test_audio_qa_verifies_timeline_sync_and_captions(tmp_path: Path) -> None:
    audio_file = tmp_path / "audio_mix.m4a"
    audio_file.write_bytes(b"synthetic-m4a")
    ass_ok = _write_ass(tmp_path / "ok.ass")
    good_tl = {
        "beats": [
            {"beat_index": 0, "start": 0.0, "end": 8.0},
            {"beat_index": 1, "start": 8.0, "end": 17.0},
            {"beat_index": 2, "start": 17.0, "end": 25.0},
            {"beat_index": 3, "start": 25.0, "end": 33.5},
        ],
        "aftermath": {"start": 33.5, "end": 40.0},
    }

    res_ok = run_audio_qa(
        audio_file,
        ass_ok,
        spoken_duration=40.0,
        timeline_data=good_tl,
        expected_story_beats=4,
        duration_override=41.8,
        volume_override=(-15.4, -1.6),
    )
    assert res_ok["passed"] is True, res_ok["errors"]

    # Wrong beat count + overlapping aftermath must fail
    bad_tl = {"beats": [{"beat_index": 0, "start": 0.0, "end": 20.0}], "aftermath": {"start": 15.0, "end": 25.0}}
    res_bad = run_audio_qa(
        audio_file,
        ass_ok,
        spoken_duration=40.0,
        timeline_data=bad_tl,
        expected_story_beats=4,
        duration_override=41.8,
        volume_override=(-15.4, -1.6),
    )
    assert res_bad["passed"] is False
    assert any("timeline beat count" in e.lower() for e in res_bad["errors"])


# ---------------------------------------------------------------------------
# Stage 4: video_qa intra-beat stage motion + runner tests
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
        "audio": {"codec_name": "aac", "sample_rate": "48000"},
    }


def _make_stage_frame(seed: int, band_x: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = rng.integers(18, 55, (640, 360, 3), dtype=np.uint8)
    arr[200:340, band_x : band_x + 90] = (240, 170, 45)
    return Image.fromarray(arr, mode="RGB")


def test_video_qa_passes_moving_stage_and_blocks_frozen_intra_beat_stage(tmp_path: Path) -> None:
    mp4 = tmp_path / "final.mp4"
    mp4.write_bytes(b"0" * 1024)
    sheet = tmp_path / "qa_contact_sheet.jpg"

    moving_samples = [(2.0 + i * 7.0, _make_stage_frame(10 + i, 40 + i * 35)) for i in range(6)]
    moving_pairs = [
        (i, _make_stage_frame(100 + i, 55), _make_stage_frame(100 + i, 185))
        for i in range(4)
    ]
    res_ok = run_video_qa(
        mp4,
        sheet,
        probe_override=_valid_probe(),
        volume_override=(-15.2, -1.5),
        tail_volume_override=-36.0,
        frames_override=moving_samples,
        intra_beat_pairs_override=moving_pairs,
    )
    assert res_ok["passed"] is True, res_ok["errors"]
    assert res_ok["metrics"]["intra_beat_motion"]["frozen_beats"] == 0
    assert sheet.is_file()

    # Now freeze 3 beats inside the central stage -> must FAIL intra-beat motion gate!
    frozen_frame = _make_stage_frame(77, 110)
    frozen_pairs = [
        (0, frozen_frame.copy(), frozen_frame.copy()),
        (1, frozen_frame.copy(), frozen_frame.copy()),
        (2, frozen_frame.copy(), frozen_frame.copy()),
        (3, _make_stage_frame(88, 60), _make_stage_frame(88, 190)),
    ]
    res_frozen = run_video_qa(
        mp4,
        sheet,
        probe_override=_valid_probe(),
        volume_override=(-15.2, -1.5),
        tail_volume_override=-36.0,
        frames_override=moving_samples,
        intra_beat_pairs_override=frozen_pairs,
    )
    assert res_frozen["passed"] is False
    assert any("intra-beat stage-motion" in e.lower() for e in res_frozen["errors"])


def test_qa_runner_writes_out_alive_scorecard(tmp_path: Path, monkeypatch: Any) -> None:
    summary_md = tmp_path / "summary.md"
    report_json = tmp_path / "qa_report.json"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_md))

    stages = {
        "story_qa": {"stage": "story_qa", "passed": True, "errors": []},
        "image_qa": {"stage": "image_qa", "passed": True, "retries_used": 0, "errors": []},
        "audio_qa": {"stage": "audio_qa", "passed": True, "errors": []},
        "video_qa": {"stage": "video_qa", "passed": True, "errors": []},
    }
    report = build_and_write_qa_report(
        stages=stages,
        meta={
            "story_id": "wiki_75314833_uttarakhand",
            "story_title": "Uttarakhand tunnel rescue",
            "duration_sec": 43.2,
            "crisis_theme": "underground_shaft",
            "has_real_photo": True,
        },
        report_path=report_json,
    )
    assert report["passed"] is True
    assert report["score"] == 100
    md = summary_md.read_text(encoding="utf-8")
    assert "OUT ALIVE" in md
    assert "PASSED" in md
