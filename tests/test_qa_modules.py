"""Deterministic unit tests for OUT ALIVE Semantic Cutaway Staging, Crowd Engine & 4-Stage QA."""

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
from src.rescue.config import CORE_CUTOUT_IDS, CUTOUTS_DIR, word_safe_truncate
from src.rescue.cutout_factory import white_knockout_to_rgba


def _valid_extract() -> str:
    return (
        "The Tham Luang cave rescue occurred in Chiang Rai, Thailand in June and July 2018 when 12 boys "
        "of the Wild Boars football team and their assistant coach were trapped deep inside Tham Luang "
        "Nang Non cave by sudden monsoon floodwaters. British cave divers Rick Stanton and John Volanthen "
        "discovered all 13 alive on a dry rock ledge after nine days, and international divers extracted "
        "every boy out through flooded subterranean passages after 18 days."
    )


def _valid_5beat_script() -> dict[str, Any]:
    return {
        "story_id": "wiki_57795660_tham_luang",
        "wikipedia_url": "https://en.wikipedia.org/wiki/Tham_Luang_cave_rescue",
        "headline_title": "12 Boys Trapped Miles Inside Flooded Cave",
        "location": "Chiang Rai, Thailand",
        "year": "2018",
        "crisis_theme": "storm_water",
        "accent_color": "#00D4FF",
        "status_label": "MONSOON FLOODING",
        "source_label": "Source: Wikipedia Archive",
        "beats": [
            {
                "beat_index": 0,
                "role": "hook",
                "narration": "Twelve boys and their coach walked two miles into a dark Thai cave before monsoon water surged behind them.",
                "status_label": "MONSOON FLOODING",
                "stage_backdrop": "cave_underwater",
                "environment": {
                    "water_level_start": 0.10,
                    "water_level_end": 0.55,
                    "visibility_mode": "storm_heavy",
                    "blocked_exit": False,
                },
                "weather_fx": "rain",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "count_gauge",
                    "ruler_max_value": 12,
                    "ruler_unit": "KIDS",
                    "callout_label": "MONSOON SURGE",
                    "callout_subtext": "EXIT FLOODING FAST",
                    "target_ring_xy": [0.76, 0.48],
                },
                "cutouts": [
                    {
                        "asset_id": "child_trapped",
                        "role": "victim",
                        "zone": "elevated_ledge",
                        "horizontal_slot": "right",
                        "target_slot": "right",
                        "count": 12,
                        "formation": "huddle_cluster",
                        "color_variety": True,
                        "scale": 0.85,
                        "flip_x": False,
                        "motion_verb": "walk_in",
                        "trigger_p": 0.10,
                        "sfx_cue": "water_surge",
                    },
                    {
                        "asset_id": "mountain_ridge",
                        "role": "surface_prop",
                        "zone": "surface_ground",
                        "horizontal_slot": "center",
                        "target_slot": "center",
                        "count": 1,
                        "formation": "single",
                        "color_variety": False,
                        "scale": 1.0,
                        "flip_x": False,
                        "motion_verb": "static_anchor",
                        "trigger_p": 0.0,
                        "sfx_cue": "none",
                    },
                ],
            },
            {
                "beat_index": 1,
                "role": "escalation",
                "narration": "Rising floodwater sealed every exit completely, forcing the twelve boys onto a narrow dry rock ledge in pitch darkness.",
                "status_label": "EXIT SEALED",
                "stage_backdrop": "cave_underwater",
                "environment": {
                    "water_level_start": 0.55,
                    "water_level_end": 0.92,
                    "visibility_mode": "dark_headlamp",
                    "blocked_exit": True,
                },
                "weather_fx": "rain",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "time_elapsed",
                    "ruler_max_value": 9,
                    "ruler_unit": "DAYS",
                    "callout_label": "ZERO EXIT ROUTE",
                    "callout_subtext": "9 DAYS NO CONTACT",
                    "target_ring_xy": [0.78, 0.48],
                },
                "cutouts": [
                    {
                        "asset_id": "child_trapped",
                        "role": "victim",
                        "zone": "elevated_ledge",
                        "horizontal_slot": "right",
                        "target_slot": "right",
                        "count": 12,
                        "formation": "huddle_cluster",
                        "color_variety": True,
                        "scale": 0.85,
                        "flip_x": False,
                        "motion_verb": "huddle_shake",
                        "trigger_p": 0.15,
                        "sfx_cue": "water_surge",
                    },
                    {
                        "asset_id": "water_pump_hose",
                        "role": "surface_prop",
                        "zone": "surface_ground",
                        "horizontal_slot": "left",
                        "target_slot": "left",
                        "count": 1,
                        "formation": "single",
                        "color_variety": False,
                        "scale": 0.9,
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
                "narration": "In United States and Thai crews pumped millions of liters, but oxygen inside the cramped chamber dropped toward fifteen percent.",
                "status_label": "OXYGEN DROPPING",
                "stage_backdrop": "cave_underwater",
                "environment": {
                    "water_level_start": 0.92,
                    "water_level_end": 0.96,
                    "visibility_mode": "dark_headlamp",
                    "blocked_exit": True,
                },
                "weather_fx": "sonar_only",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "count_gauge",
                    "ruler_max_value": 15,
                    "ruler_unit": "O2%",
                    "callout_label": "OXYGEN CRITICAL",
                    "callout_subtext": "15% BREATHABLE AIR",
                    "target_ring_xy": [0.76, 0.48],
                },
                "cutouts": [
                    {
                        "asset_id": "child_trapped",
                        "role": "victim",
                        "zone": "elevated_ledge",
                        "horizontal_slot": "right",
                        "target_slot": "right",
                        "count": 12,
                        "formation": "huddle_cluster",
                        "color_variety": True,
                        "scale": 0.85,
                        "flip_x": False,
                        "motion_verb": "huddle_shake",
                        "trigger_p": 0.10,
                        "sfx_cue": "none",
                    },
                    {
                        "asset_id": "ambulance",
                        "role": "surface_prop",
                        "zone": "surface_ground",
                        "horizontal_slot": "left",
                        "target_slot": "center_left",
                        "count": 1,
                        "formation": "single",
                        "color_variety": False,
                        "scale": 0.85,
                        "flip_x": False,
                        "motion_verb": "roll_in_left",
                        "trigger_p": 0.20,
                        "sfx_cue": "siren_pass",
                    },
                ],
            },
            {
                "beat_index": 3,
                "role": "breakthrough",
                "narration": "After nine days, two British divers fought zero-visibility currents and surfaced directly beside the twelve boys alive.",
                "status_label": "DIVERS MAKE CONTACT",
                "stage_backdrop": "cave_underwater",
                "environment": {
                    "water_level_start": 0.92,
                    "water_level_end": 0.88,
                    "visibility_mode": "dark_headlamp",
                    "blocked_exit": True,
                },
                "weather_fx": "sonar_only",
                "siren_glow": False,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "depth_vertical",
                    "ruler_max_value": 4,
                    "ruler_unit": "KM",
                    "callout_label": "ALL 13 FOUND ALIVE",
                    "callout_subtext": "4 KM INSIDE CAVE",
                    "target_ring_xy": [0.55, 0.56],
                },
                "cutouts": [
                    {
                        "asset_id": "child_trapped",
                        "role": "victim",
                        "zone": "elevated_ledge",
                        "horizontal_slot": "right",
                        "target_slot": "right",
                        "count": 12,
                        "formation": "huddle_cluster",
                        "color_variety": True,
                        "scale": 0.85,
                        "flip_x": False,
                        "motion_verb": "huddle_shake",
                        "trigger_p": 0.0,
                        "sfx_cue": "none",
                    },
                    {
                        "asset_id": "diver_swimming",
                        "role": "rescuer",
                        "zone": "submerged_passage",
                        "horizontal_slot": "left",
                        "target_slot": "center_right",
                        "count": 2,
                        "formation": "pair_tandem",
                        "color_variety": False,
                        "scale": 0.95,
                        "flip_x": False,
                        "motion_verb": "swim_approach",
                        "trigger_p": 0.15,
                        "sfx_cue": "water_surge",
                    },
                ],
            },
            {
                "beat_index": 4,
                "role": "extraction",
                "narration": "Over three days, divers guided each sedated boy in a full-face mask through flooded rock squeezes back to daylight.",
                "status_label": "UNDERWATER EXTRACTION",
                "stage_backdrop": "cave_underwater",
                "environment": {
                    "water_level_start": 0.88,
                    "water_level_end": 0.72,
                    "visibility_mode": "dark_headlamp",
                    "blocked_exit": False,
                },
                "weather_fx": "rain",
                "siren_glow": True,
                "hud_overlay": {
                    "enabled": True,
                    "ruler_mode": "time_elapsed",
                    "ruler_max_value": 18,
                    "ruler_unit": "DAYS",
                    "callout_label": "DIVE EXTRACTION",
                    "callout_subtext": "FULL-FACE MASKS USED",
                    "target_ring_xy": [0.38, 0.56],
                },
                "cutouts": [
                    {
                        "asset_id": "diver_swimming",
                        "role": "rescuer",
                        "zone": "submerged_passage",
                        "horizontal_slot": "center_right",
                        "target_slot": "left",
                        "count": 2,
                        "formation": "pair_tandem",
                        "color_variety": False,
                        "scale": 0.95,
                        "flip_x": True,
                        "motion_verb": "extract_out",
                        "trigger_p": 0.10,
                        "sfx_cue": "water_surge",
                    },
                    {
                        "asset_id": "stretcher_team",
                        "role": "rescuer",
                        "zone": "surface_ground",
                        "horizontal_slot": "center_left",
                        "target_slot": "left",
                        "count": 1,
                        "formation": "single",
                        "color_variety": False,
                        "scale": 0.9,
                        "flip_x": True,
                        "motion_verb": "walk_in",
                        "trigger_p": 0.25,
                        "sfx_cue": "none",
                    },
                ],
            },
        ],
        "aftermath_beat": {
            "narration": "After eighteen days inside Tham Luang in Thailand, all twelve boys and their coach emerged alive.",
            "hero_or_event_name": "Wild Boars Team (13)",
            "date_location": "JULY 2018 • CHIANG RAI, THAILAND",
            "stat_badge": "ALL 13 SAVED • 18 DAYS",
            "aftermath_summary": "All 12 boys and their coach were extracted alive from Tham Luang cave after 18 days.",
        },
        "publish_meta": {
            "yt_title": "How 12 Boys Escaped a Flooded Thai Cave #Shorts",
            "yt_description": "Factual recap. https://en.wikipedia.org/wiki/Tham_Luang_cave_rescue #OutAlive #Shorts",
            "ig_caption": "12 boys trapped miles underground. #OutAlive #SurvivalStories #RealRescue #Cave #Shorts",
        },
    }


def _make_valid_black_on_white_jpeg_bytes() -> bytes:
    arr = np.full((256, 256, 3), 255, dtype=np.uint8)
    arr[64:192, 64:192] = 0
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _write_ass(
    path: Path,
    *,
    margin_l: int = 110,
    margin_r: int = 110,
    margin_v: int = 420,
    lines: list[tuple[str, str, str]] | None = None,
) -> Path:
    events = lines or [
        ("0:00:00.00", "0:00:10.00", "{\\c&H00FFD400&}TWELVE{\\c&H00FFFFFF&} BOYS"),
        ("0:00:10.00", "0:00:20.00", "SEALED INSIDE"),
        ("0:00:20.00", "0:00:30.00", "FLOODED CAVE"),
        ("0:00:30.00", "0:00:39.00", "PULLED OUT ALIVE"),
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
        f"Style: RescueCap,DejaVu Sans,56,&H00FFFFFF&,&H00FFD400&,&H00000000&,&H90000000&,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,{margin_l},{margin_r},{margin_v},1",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for st, en, txt in events:
        body.append(f"Dialogue: 0,{st},{en},RescueCap,,0,0,0,,{txt}")
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Stage 1: story_qa & word_safe_truncate tests
# ---------------------------------------------------------------------------

def test_word_safe_truncate_never_chops_mid_word() -> None:
    src = "All 12 boys escaped massive monsoon floodwaters after eighteen days trapped."
    out = word_safe_truncate(src, 45)
    assert len(out) <= 45
    assert not out.endswith("floodwate")
    assert out == "All 12 boys escaped massive monsoon"


def test_story_qa_passes_valid_5beat_crowd_script_and_autofixes_grammar(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_5beat_script()
    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is True, res["errors"]
    assert res["unique_statuses"] == 5
    assert res["auto_fixes"] >= 1
    assert "In the United States" in script["beats"][2]["narration"]


def test_story_qa_blocks_group_count_mismatch_unit_mismatch_truncation_and_bad_zone(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_5beat_script()

    # 1. Group count mismatch: Beat 0 mentions "Twelve boys" but count=1
    script["beats"][0]["cutouts"][0]["count"] = 1
    # 2. Unit consistency mismatch: Beat 0 says "boys" with ruler_unit="MEN"
    script["beats"][0]["hud_overlay"]["ruler_unit"] = "MEN"
    # 3. Zone sanity failure: water_pump_hose placed in submerged_passage
    script["beats"][1]["cutouts"][1]["zone"] = "submerged_passage"
    # 4. Mid-word truncation bug ("floodwate")
    script["aftermath_beat"]["aftermath_summary"] = "All 13 survived rising cave floodwate"

    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "group count fidelity" in joined
    assert "unit mismatch" in joined
    assert "zone sanity failed" in joined
    assert "truncated mid-word" in joined


def test_story_qa_rejects_date_opener_and_invalid_nh_ruler_unit(tmp_path: Path) -> None:
    posted = tmp_path / "posted.json"
    posted.write_text(json.dumps({"posted": []}), encoding="utf-8")
    script = _valid_5beat_script()
    script["beats"][0]["narration"] = (
        "On June 23, 2018, twelve boys walked into a cave in Chiang Rai before floodwaters trapped them."
    )
    script["beats"][0]["hud_overlay"]["ruler_unit"] = "NH"

    res = run_story_qa(script, _valid_extract(), posted_path=posted)
    assert res["passed"] is False
    joined = " | ".join(res["errors"]).lower()
    assert "date/year/time" in joined
    assert "invalid ruler_unit 'nh'" in joined


# ---------------------------------------------------------------------------
# Stage 2: image_qa cutout alpha & 52-PNG library tests
# ---------------------------------------------------------------------------

def test_white_knockout_and_cutout_alpha_gate(tmp_path: Path) -> None:
    rgba = white_knockout_to_rgba(_make_valid_black_on_white_jpeg_bytes())
    good_png = tmp_path / "capsule.png"
    canvas = Image.new("RGBA", (256, 256), (255, 255, 255, 0))
    canvas.paste(rgba, (60, 60))
    canvas.save(good_png, format="PNG")

    res_ok = inspect_cutout_png(good_png)
    assert res_ok["passed"] is True, res_ok["errors"]

    opaque_png = tmp_path / "opaque.png"
    Image.new("RGBA", (256, 256), (255, 255, 255, 255)).save(opaque_png, format="PNG")
    assert inspect_cutout_png(opaque_png)["passed"] is False


def test_run_cutout_qa_retries_and_falls_back_to_local_asset(tmp_path: Path) -> None:
    script = _valid_5beat_script()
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
    assert script["beats"][0]["cutouts"][1]["asset_id"] == "steel_pipe"
    assert not bad_png.exists()


def test_all_92_bespoke_png_cutouts_pass_alpha_and_border_qa() -> None:
    from src.rescue.cutout_factory import CUTOUT_CATALOG

    assert len(CORE_CUTOUT_IDS) == 92
    catalog_ids = {aid for items in CUTOUT_CATALOG.values() for aid in items}
    assert catalog_ids == set(CORE_CUTOUT_IDS)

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
            {"beat_index": 0, "start": 0.0, "end": 7.0},
            {"beat_index": 1, "start": 7.0, "end": 14.0},
            {"beat_index": 2, "start": 14.0, "end": 21.0},
            {"beat_index": 3, "start": 21.0, "end": 28.0},
            {"beat_index": 4, "start": 28.0, "end": 35.0},
        ],
        "aftermath": {"start": 35.0, "end": 41.0},
    }

    res_ok = run_audio_qa(
        audio_file,
        ass_ok,
        spoken_duration=41.0,
        timeline_data=good_tl,
        expected_story_beats=5,
        duration_override=42.8,
        volume_override=(-15.4, -1.6),
    )
    assert res_ok["passed"] is True, res_ok["errors"]


# ---------------------------------------------------------------------------
# Stage 4: video_qa intra-beat motion, stage fill/contrast & HUD non-occlusion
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
    arr = rng.integers(24, 62, (640, 360, 3), dtype=np.uint8)
    arr[200:360, band_x : band_x + 90] = (240, 170, 45)
    return Image.fromarray(arr, mode="RGB")


def test_video_qa_checks_stage_motion_fill_and_hud_non_occlusion(tmp_path: Path) -> None:
    mp4 = tmp_path / "final.mp4"
    mp4.write_bytes(b"0" * 1024)
    sheet = tmp_path / "qa_contact_sheet.jpg"

    moving_samples = [(2.0 + i * 7.0, _make_stage_frame(10 + i, 40 + i * 35)) for i in range(6)]
    moving_pairs = [(i, _make_stage_frame(100 + i, 55), _make_stage_frame(100 + i, 185)) for i in range(5)]

    res_ok = run_video_qa(
        mp4,
        sheet,
        probe_override=_valid_probe(),
        volume_override=(-15.2, -1.5),
        tail_volume_override=-36.0,
        frames_override=moving_samples,
        intra_beat_pairs_override=moving_pairs,
        layout_telemetry_override={"sampled_frames": 60, "hud_occluded_count": 0},
    )
    assert res_ok["passed"] is True, res_ok["errors"]
    assert res_ok["metrics"]["hud_layout"]["hud_occluded_count"] == 0

    # HUD occlusion + mostly empty dark void stage must FAIL
    void_a = Image.fromarray(np.full((640, 360, 3), 5, dtype=np.uint8), mode="RGB")
    void_b = Image.fromarray(np.full((640, 360, 3), 8, dtype=np.uint8), mode="RGB")
    bad_pairs = [(i, void_a, void_b) for i in range(5)]
    res_bad = run_video_qa(
        mp4,
        sheet,
        probe_override=_valid_probe(),
        volume_override=(-15.2, -1.5),
        tail_volume_override=-36.0,
        frames_override=moving_samples,
        intra_beat_pairs_override=bad_pairs,
        layout_telemetry_override={"sampled_frames": 60, "hud_occluded_count": 4},
    )
    assert res_bad["passed"] is False
    joined = " | ".join(res_bad["errors"]).lower()
    assert "hud non-occlusion" in joined
    assert "stage fill & contrast" in joined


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
            "story_id": "wiki_57795660_tham_luang",
            "story_title": "Tham Luang cave rescue",
            "duration_sec": 44.5,
            "crisis_theme": "storm_water",
            "has_real_photo": True,
        },
        report_path=report_json,
    )
    assert report["passed"] is True
    assert report["score"] == 100
    assert "OUT ALIVE" in summary_md.read_text(encoding="utf-8")
