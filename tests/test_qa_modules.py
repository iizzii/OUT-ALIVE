"""Deterministic unit tests for the OUT ALIVE Persistent World + Camera Engine and its 4-stage QA gates."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from src.qa.audio_qa import audit_caption_beat_boundaries, run_audio_qa
from src.qa.image_qa import run_cutout_qa
from src.qa.runner import build_and_write_qa_report
from src.qa.story_qa import extract_group_counts, run_story_qa
from src.qa.video_qa import (
    LEGACY_UI_TOKENS,
    audit_layout_telemetry,
    audit_stage_template_clean,
    flat_void_ratio,
    run_video_qa,
)
from src.rescue.audio_engine import WordEvent, _collect_cutout_sfx_events, chunk_words, mark_sentence_breaks, polish_tts_text
from src.rescue.config import (
    CAPTION_MARGIN_V,
    CUTOUTS_DIR,
    MOBILIZATION_ASSETS,
    PROCEDURAL_ASSET_IDS,
    PROP_ASSET_IDS,
    STAGE_TEMPLATE_PATH,
    WORLD_TYPES,
    word_safe_truncate,
)
from src.rescue.cutout_factory import prepare_all_cutouts
from src.rescue.script_director import _build_prompt, normalize_and_validate
from src.rescue.stage_renderer import summarize_layout_telemetry
from src.rescue.story_fetcher import RescueStory
from src.rescue.text_utils import extract_numbers, looks_midword_truncated, numbers_grounded
from src.rescue.world_layout import (
    WORLD_H,
    WORLD_LAYOUTS,
    WORLD_W,
    auto_frame,
    camera_contains,
    get_world_layout,
    physically_valid_zone,
    zone_point,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load_fixture(name: str) -> tuple[RescueStory, dict[str, Any]]:
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return RescueStory(**data["story"]), data["script"]


@pytest.fixture()
def tham() -> tuple[RescueStory, dict[str, Any]]:
    story, raw = _load_fixture("tham_luang.json")
    return story, normalize_and_validate(copy.deepcopy(raw), story)


@pytest.fixture()
def tunnel() -> tuple[RescueStory, dict[str, Any]]:
    story, raw = _load_fixture("uttarakhand_tunnel.json")
    return story, normalize_and_validate(copy.deepcopy(raw), story)


@pytest.fixture()
def airways() -> tuple[RescueStory, dict[str, Any]]:
    story, raw = _load_fixture("us_airways_1549.json")
    return story, normalize_and_validate(copy.deepcopy(raw), story)


@pytest.fixture()
def posted(tmp_path: Path) -> Path:
    p = tmp_path / "posted.json"
    p.write_text(json.dumps({"posted": []}), encoding="utf-8")
    return p


def _states(script: dict[str, Any], beat: int) -> dict[str, dict[str, Any]]:
    return {s["entity_id"]: s for s in script["beats"][beat]["entity_states"]}


# ---------------------------------------------------------------------------
# Word-safe text helpers
# ---------------------------------------------------------------------------
def test_word_safe_truncate_never_chops_mid_word() -> None:
    src = "All 12 boys escaped massive monsoon floodwaters after eighteen days trapped."
    out = word_safe_truncate(src, 45)
    assert out == "All 12 boys escaped massive monsoon"
    assert not out.endswith("floodwate")
    # A single over-long word is dropped instead of being sliced into a fragment
    assert word_safe_truncate("UNDERWATEREXTRACTIONCOMPLETE", 12) == ""
    # Never ends on a dangling connector
    assert word_safe_truncate("Divers guided the boys out of the flooded cave", 30) == "Divers guided the boys out"


def test_number_grounding_and_midword_detection() -> None:
    assert extract_numbers("forty-one workers, DAY 17 and 4 km") == {"41", "17", "4"}
    assert numbers_grounded("DAY 9", "found alive after nine days")
    assert numbers_grounded("DAY 1", "no numbers here")
    assert not numbers_grounded("DAY 40", "found alive after nine days")
    assert looks_midword_truncated("All 13 survived rising floodwate", max_limit=95)
    assert not looks_midword_truncated("All 13 survived the rising floodwater", max_limit=95)


# ---------------------------------------------------------------------------
# World templates & camera framing
# ---------------------------------------------------------------------------
def test_world_templates_are_grounded_and_consistent() -> None:
    assert set(WORLD_LAYOUTS) == set(WORLD_TYPES)
    for wt, layout in WORLD_LAYOUTS.items():
        for pid, path in layout["paths"].items():
            if path["type"] in ("ground", "air"):
                xs = [p[0] for p in path["pts"]]
                assert xs == sorted(xs), f"{wt}.{pid} path must be x-monotonic"
        for zone in layout["zones"]:
            x, y = zone_point(wt, zone)
            assert 0 <= x <= WORLD_W and 0 <= y <= WORLD_H, f"{wt}.{zone} outside world"
        for anc in layout["anchors"].values():
            assert len(anc["text"]) <= 20
        full = get_world_layout(wt)
        assert full["width"] == 2400 and full["height"] == 1220


def test_zone_physics_rules() -> None:
    assert not physically_valid_zone("cave_cutaway", "ambulance", "flooded_sump")
    assert not physically_valid_zone("cave_cutaway", "water_pump_hose", "dry_ledge")
    assert physically_valid_zone("cave_cutaway", "water_pump_hose", "surface_left")
    assert not physically_valid_zone("cave_cutaway", "diver_swimming", "surface_left")
    assert physically_valid_zone("cave_cutaway", "diver_swimming", "flooded_sump")
    assert not physically_valid_zone("water_aviation", "commuter_ferry", "sky_path")
    assert physically_valid_zone("water_aviation", "helicopter", "sky_path")


def test_auto_frame_fits_zones_inside_viewport() -> None:
    cam = auto_frame("cave_cutaway", ["surface_left", "flooded_sump"])
    assert 0.62 <= cam["zoom"] <= 1.35
    assert camera_contains(cam, zone_point("cave_cutaway", "flooded_sump"), margin=0)


# ---------------------------------------------------------------------------
# Script director normalization (persistent entities, continuity, camera)
# ---------------------------------------------------------------------------
def test_director_resolves_persistent_world_continuity(tham: tuple[RescueStory, dict[str, Any]]) -> None:
    _story, script = tham
    assert script["world_type"] == "cave_cutaway"
    assert script["world_arena"] == "cave_cutaway"
    assert len(script["beats"]) == 6
    assert [b["role"] for b in script["beats"]] == ["hook", "trap", "mobilization", "breakthrough", "dilemma", "extraction"]
    assert "status_label" not in script and all("hud_overlay" not in b for b in script["beats"])
    assert script["hook_overlay"] == ["12 BOYS TRAPPED", "4 KM UNDERGROUND"]
    # Survivors persist on screen in every beat (never wiped between beats)
    for b in range(6):
        assert _states(script, b)["boys"]["visible"] is True
    # Zero teleporting: divers arrive at the ledge FROM the sump where they were in the mobilization beat
    assert _states(script, 2)["divers"]["from_zone"] == "cave_entrance"
    assert _states(script, 3)["divers"]["from_zone"] == "flooded_sump"
    assert _states(script, 5)["boys"]["from_zone"] == "dry_ledge"
    # Water level continuity across beats + the sump is sealed to the ceiling from the trap beat onward
    for i in range(1, 6):
        assert script["beats"][i]["environment"]["water_level_start"] == script["beats"][i - 1]["environment"]["water_level_end"]
    assert script["beats"][0]["environment"]["water_level_end"] <= 0.12
    assert all(b["environment"]["water_level_end"] >= 0.66 for b in script["beats"][1:])
    # Camera resolved to world coordinates, long walk-in is tracked, mobilization is a wide surface shot
    assert script["beats"][0]["camera"]["track"] == "boys"
    assert script["beats"][2]["camera"]["track"] == ""
    assert script["beats"][2]["camera"]["zoom"] <= 0.9
    for beat in script["beats"]:
        cam = beat["camera"]
        assert 0.6 <= cam["zoom"] <= 2.6
        assert 0 <= cam["x"] <= WORLD_W
        assert beat["map_labels"] == []
    # Milestones are verified factual anchors
    assert [b["milestone"] for b in script["beats"]] == ["DAY 1", "4 KM DEEP", "10,000 RESCUERS", "DAY 9", "", "DAY 18 — RESCUED"]


def test_director_injects_living_surface_and_seals_hazard() -> None:
    story, raw = _load_fixture("tham_luang.json")
    raw = copy.deepcopy(raw)
    drop = {"pumps", "floodlight", "ambulance", "helicopter"}
    raw["entities"] = [e for e in raw["entities"] if e["id"] not in drop]
    for beat in raw["beats"]:
        beat["entity_states"] = [s for s in beat["entity_states"] if s["entity_id"] not in drop]
    raw["beats"][2]["camera"] = {"focus": ["flooded_sump"]}
    raw["beats"][1]["environment"]["water_level_end"] = 0.3
    raw.pop("hook_overlay")
    script = normalize_and_validate(raw, story)
    mob_assets = {e["asset_id"] for e in script["entities"] if e["id"] in
                  {s["entity_id"] for s in script["beats"][2]["entity_states"] if s["visible"]}}
    assert len(mob_assets & MOBILIZATION_ASSETS) >= 3
    assert "surface_left" in script["beats"][2]["camera"]["focus"]
    assert script["beats"][1]["environment"]["water_level_end"] >= 0.82
    assert script["hook_overlay"] and all(len(x) <= 24 for x in script["hook_overlay"])
    # Kit persists on the surface for the rest of the episode
    kit_ids = [e["id"] for e in script["entities"] if e["id"].startswith("base_")]
    assert kit_ids and all(_states(script, 5)[k]["visible"] for k in kit_ids)

    t_story, t_raw = _load_fixture("uttarakhand_tunnel.json")
    t_raw = copy.deepcopy(t_raw)
    t_raw["beats"][1]["environment"]["rubble_collapsed"] = False
    t_script = normalize_and_validate(t_raw, t_story)
    assert t_script["beats"][1]["environment"]["rubble_collapsed"] is True


def test_water_aviation_fixture_normalizes(airways: tuple[RescueStory, dict[str, Any]]) -> None:
    _story, script = airways
    assert script["world_type"] == "water_aviation"
    assert len(script["beats"]) == 6
    assert _states(script, 1)["plane_flying"]["from_zone"] == "sky_path"
    assert _states(script, 5)["passengers"]["zone"] == "water_left"
    assert _states(script, 5)["passengers"]["from_zone"] == "water_surface"
    assert _states(script, 5)["passengers"]["motion"] == "transfer_stream"
    assert _states(script, 3)["life_raft"]["visible"] is True
    assert _states(script, 5)["ambulance"]["zone"] == "shore_left"
    assert script["beats"][4]["environment"]["vessel_sink_end"] > script["beats"][4]["environment"]["vessel_sink_start"]
    assert script["beats"][3]["camera"]["shot"] == "MEDIUM_ACTION"
    assert script["beats"][4]["camera"]["shot"] == "TIGHT_DETAIL"
    assert script["beats"][4]["camera"]["zoom"] >= 2.0
    assert all(0.92 <= e["scale"] <= 1.08 for e in script["entities"])


def test_director_drops_ungrounded_milestone_and_fixes_bad_zones() -> None:
    story, raw = _load_fixture("tham_luang.json")
    raw = copy.deepcopy(raw)
    raw["beats"][2]["milestone"] = "DAY 40"
    raw["beats"][2]["entity_states"].append({"entity_id": "ambulance", "zone": "flooded_sump", "motion": "roll_in"})
    raw["beats"][2]["entity_states"] = [s for s in raw["beats"][2]["entity_states"] if s["entity_id"] != "ambulance" or s["zone"] == "flooded_sump"]
    script = normalize_and_validate(raw, story)
    assert script["beats"][2]["milestone"] == ""
    assert _states(script, 2)["ambulance"]["zone"] in ("surface_left", "surface_right")


def test_extraction_is_routed_back_toward_the_exit() -> None:
    story, raw = _load_fixture("tham_luang.json")
    raw = copy.deepcopy(raw)
    # LLM mistake: survivors "extracted" but left sitting on the deep ledge / divers swimming deeper
    raw["beats"][5]["entity_states"] = [
        {"entity_id": "boys", "zone": "dry_ledge", "motion": "idle_breathe"},
        {"entity_id": "coach", "zone": "dry_ledge", "motion": "idle_breathe"},
        {"entity_id": "divers", "zone": "dry_ledge", "motion": "swim_approach", "headlamp": True},
    ]
    script = normalize_and_validate(raw, story)
    st = _states(script, 5)
    assert st["boys"]["zone"] == "cave_entrance" and st["boys"]["from_zone"] == "dry_ledge"
    assert st["boys"]["motion"] == "swim_guide_out"
    assert st["divers"]["zone"] == "cave_entrance" and st["divers"]["from_zone"] == "dry_ledge"
    # Per-beat arena overrides from the LLM are discarded: one arena per episode
    assert all("stage_backdrop" not in b for b in script["beats"])


def test_puppet_and_prop_rigs_cover_unified_procedural_library() -> None:
    from src.rescue.config import PUPPET_ARCHETYPE_NAMES, PUPPET_ARCHETYPES

    puppet_js = (STAGE_TEMPLATE_PATH.parent / "puppet_rig.js").read_text(encoding="utf-8")
    prop_js = (STAGE_TEMPLATE_PATH.parent / "prop_rig.js").read_text(encoding="utf-8")
    stage_html = STAGE_TEMPLATE_PATH.read_text(encoding="utf-8")
    assert set(PUPPET_ARCHETYPES.values()) == set(PUPPET_ARCHETYPE_NAMES)
    for aid in PUPPET_ARCHETYPES:
        assert aid in PROCEDURAL_ASSET_IDS, aid
    for aid in PROP_ASSET_IDS:
        assert aid in PROCEDURAL_ASSET_IDS, aid
        assert f"{aid}:" in prop_js or f'"{aid}"' in prop_js, aid
    for name in PUPPET_ARCHETYPE_NAMES:
        assert f'"{name}"' in puppet_js
    for anim in ("walk", "run", "swim", "swim_guided", "huddle", "sit", "crawl", "dig", "wave", "climb", "stand",
                 "brace_cold", "help_other", "sit_raft", "step_board"):
        assert f'anim === "{anim}"' in puppet_js
    assert "hue-rotate" not in puppet_js
    assert '<script src="puppet_rig.js"></script>' in stage_html
    assert '<script src="prop_rig.js"></script>' in stage_html


def test_prompt_lists_world_templates_and_rules() -> None:
    story, _raw = _load_fixture("tham_luang.json")
    prompt = _build_prompt(story)
    for wt in WORLD_TYPES:
        assert wt in prompt
    assert "entity_states" in prompt and "milestone" in prompt
    assert "hook_overlay" in prompt and "mobilization" in prompt and "dilemma" in prompt
    for token in ("ruler", "callout", "status_label"):
        assert token not in prompt


# ---------------------------------------------------------------------------
# Stage 1: story_qa gates
# ---------------------------------------------------------------------------
def test_story_qa_passes_all_world_fixtures(
    tham: tuple[RescueStory, dict[str, Any]], tunnel: tuple[RescueStory, dict[str, Any]],
    airways: tuple[RescueStory, dict[str, Any]], posted: Path,
) -> None:
    for story, script in (tham, tunnel, airways):
        res = run_story_qa(script, story.extract, posted_path=posted)
        assert res["passed"] is True, (story.title, res["errors"])


def test_story_qa_rejects_date_opener_and_group_count_mismatch(
    tham: tuple[RescueStory, dict[str, Any]], posted: Path
) -> None:
    story, script = tham
    script["beats"][0]["narration"] = "On June 23, 2018, twelve boys walked into a cave in Chiang Rai before floodwaters trapped them."
    for ent in script["entities"]:
        if ent["id"] == "boys":
            ent["count"] = 1
    res = run_story_qa(script, story.extract, posted_path=posted)
    joined = " | ".join(res["errors"]).lower()
    assert res["passed"] is False
    assert "date/year/time" in joined
    assert "group count fidelity" in joined


def test_story_qa_group_count_requires_crowd_for_ten_plus(tunnel: tuple[RescueStory, dict[str, Any]], posted: Path) -> None:
    story, script = tunnel
    for ent in script["entities"]:
        if ent["id"] == "workers":
            ent["count"] = 3
    res = run_story_qa(script, story.extract, posted_path=posted)
    assert any("need >= 8" in e for e in res["errors"]), res["errors"]
    assert extract_group_counts("all forty-one workers") == [(41, "workers")]


def test_story_qa_zone_physics_continuity_and_word_safe(
    tham: tuple[RescueStory, dict[str, Any]], posted: Path
) -> None:
    story, script = tham
    _states(script, 2)["ambulance"]["zone"] = "flooded_sump"
    _states(script, 3)["divers"]["zone"] = "surface_left"
    for b in range(1, 6):
        _states(script, b)["boys"]["visible"] = False
        _states(script, b)["coach"]["visible"] = False
    script["aftermath_beat"]["aftermath_summary"] = "All 13 survived rising cave floodwate"
    script["beats"][1]["milestone"] = "UNDERWATER EVACUATI"
    res = run_story_qa(script, story.extract, posted_path=posted)
    joined = " | ".join(res["errors"]).lower()
    assert res["passed"] is False
    assert "water/shore physics gate failed: land vehicle 'ambulance' placed on underwater zone" in joined
    assert "(diver) placed on surface ground zone" in joined
    assert "entity continuity failed" in joined
    assert "truncated mid-word" in joined


def test_story_qa_living_surface_and_empty_beat_gates(
    tham: tuple[RescueStory, dict[str, Any]], posted: Path
) -> None:
    story, script = tham
    for ent in script["entities"]:
        if ent["asset_id"] in MOBILIZATION_ASSETS:
            ent["asset_id"] = "rock_debris_pile"
    script["beats"][3]["camera"] = {"focus": [], "x": 200.0, "y": 300.0, "zoom": 1.4, "track": ""}
    res = run_story_qa(script, story.extract, posted_path=posted)
    joined = " | ".join(res["errors"]).lower()
    assert "living surface gate failed" in joined
    assert "empty visual beat 3" in joined


# ---------------------------------------------------------------------------
# Stage 2: image_qa unified flat solid-color procedural asset gate (zero PNGs)
# ---------------------------------------------------------------------------
def test_story_qa_v4_water_shore_prop_fidelity_and_outro_fact_check(
    airways: tuple[RescueStory, dict[str, Any]], posted: Path
) -> None:
    story, script = airways
    bad = copy.deepcopy(script)
    _states(bad, 2)["ambulance"]["zone"] = "water_surface"
    _states(bad, 3)["life_raft"]["visible"] = False
    bad["beats"][4]["environment"]["vessel_sink_end"] = bad["beats"][4]["environment"]["vessel_sink_start"]
    bad["aftermath_beat"]["aftermath_summary"] = "All 155 survived without significant aircraft damage on the Hudson."
    res = run_story_qa(bad, story.extract, posted_path=posted)
    joined = " | ".join(res["errors"]).lower()
    assert res["passed"] is False
    assert "water/shore physics gate failed" in joined
    assert "mentions life raft" in joined
    assert "mentions sinking" in joined
    assert "outro fact-check gate failed" in joined

    # Normalization automatically scrubs contradicted no-damage claims
    raw_story, raw_script = _load_fixture("us_airways_1549.json")
    raw_script = copy.deepcopy(raw_script)
    raw_script["aftermath_beat"]["aftermath_summary"] = "All 155 survived without significant aircraft damage."
    cleaned = normalize_and_validate(raw_script, raw_story)
    assert "without significant aircraft damage" not in cleaned["aftermath_beat"]["aftermath_summary"].lower()
    assert polish_tts_text("thrown into immediate danger") == "thrown into an immediate danger"


def test_zero_legacy_pngs_and_unified_procedural_asset_gate(
    tham: tuple[RescueStory, dict[str, Any]],
    tunnel: tuple[RescueStory, dict[str, Any]],
    airways: tuple[RescueStory, dict[str, Any]],
    tmp_path: Path,
) -> None:
    # Zero legacy comic PNGs in repo assets/cutouts/
    if CUTOUTS_DIR.is_dir():
        assert list(CUTOUTS_DIR.glob("*.png")) == []

    for _story, script in (tham, tunnel, airways):
        res = run_cutout_qa(script, tmp_path)
        assert res["passed"] is True, res["errors"]
        assert all(c["source"] in ("puppet_rig", "prop_rig") for c in res["cutouts_checked"])

    # Unknown asset outside puppet_rig.js + prop_rig.js must fail
    bad_script = copy.deepcopy(tham[1])
    bad_script["entities"][3]["asset_id"] = "alien_spaceship_png"
    res_unknown = run_cutout_qa(bad_script, tmp_path)
    assert res_unknown["passed"] is False
    assert any("unknown asset_id" in e for e in res_unknown["errors"])

    # Legacy PNG present in cutouts_dir must fail
    legacy_dir = tmp_path / "legacy_cutouts"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(legacy_dir / "comic_plane.png", format="PNG")
    res_png = run_cutout_qa(tham[1], tmp_path, cutouts_dir=legacy_dir)
    assert res_png["passed"] is False
    assert any("legacy comic png" in e.lower() for e in res_png["errors"])


def test_prepare_all_cutouts_maps_unknown_to_procedural_never_flux(
    tham: tuple[RescueStory, dict[str, Any]], tmp_path: Path
) -> None:
    _story, script = tham
    script["entities"][3]["asset_id"] = "mining_rescue_capsule"
    script["entities"][3]["custom_prompt"] = "yellow mining rescue capsule"
    prep = prepare_all_cutouts(script, tmp_path, allow_cloudflare=True)
    assert prep["generated"] == []
    assert prep["substitutions"] and script["entities"][3]["asset_id"] == "rescue_capsule"
    assert run_cutout_qa(script, tmp_path)["passed"] is True


# ---------------------------------------------------------------------------
# Stage 3: audio_qa, captions geometry & timeline-locked SFX
# ---------------------------------------------------------------------------
def _write_ass(path: Path, *, margin_v: int = CAPTION_MARGIN_V, bleed: bool = False) -> Path:
    body = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: RescueCap,DejaVu Sans,56,&H00FFFFFF&,&H00FFD400&,&H00000000&,&H90000000&,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,100,100,{margin_v},1",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    lines = ["TWELVE BOYS", "SEALED INSIDE", "TEN THOUSAND", "FOUND ALIVE", "SEDATED", "PULLED OUT"]
    for i, txt in enumerate(lines):
        body.append(f"Dialogue: 0,0:00:{i * 7 + 0.2:05.2f},0:00:{i * 7 + 6.6:05.2f},RescueCap,,0,0,0,,{txt}")
    body.append("Dialogue: 0,0:00:42.20,0:00:47.60,RescueCap,,0,0,0,,ALL ALIVE")
    if bleed:
        body[-3] = "Dialogue: 0,0:00:34.60,0:00:35.60,RescueCap,,0,0,0,,SEDATED PULLED"
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


_ROLES6 = ["hook", "trap", "mobilization", "breakthrough", "dilemma", "extraction"]


def _timeline() -> dict[str, Any]:
    return {
        "beats": [{"beat_index": i, "role": r, "start": i * 7.0, "end": (i + 1) * 7.0} for i, r in enumerate(_ROLES6)],
        "aftermath": {"start": 42.0, "end": 48.0, "duration": 6.0},
        "spoken_duration": 48.0,
        "tail_pad_sec": 1.8,
    }


def test_audio_qa_verifies_timeline_sync_and_caption_band(tmp_path: Path) -> None:
    audio_file = tmp_path / "audio_mix.m4a"
    audio_file.write_bytes(b"synthetic-m4a")
    assert CAPTION_MARGIN_V == 360
    res = run_audio_qa(
        audio_file, _write_ass(tmp_path / "ok.ass"), spoken_duration=48.0, timeline_data=_timeline(),
        expected_story_beats=6, duration_override=49.8, volume_override=(-15.4, -1.6),
    )
    assert res["passed"] is True, res["errors"]
    too_long = run_audio_qa(
        audio_file, _write_ass(tmp_path / "ok2.ass"), spoken_duration=48.0, timeline_data=_timeline(),
        expected_story_beats=6, duration_override=59.4, volume_override=(-15.4, -1.6),
    )
    assert any("outside" in e for e in too_long["errors"])


def test_captions_never_bleed_across_beats_or_sentences(tmp_path: Path) -> None:
    bad = audit_caption_beat_boundaries(_write_ass(tmp_path / "bleed.ass", bleed=True), _timeline())
    assert bad and "bleeds across beat boundary" in bad[0]
    assert audit_caption_beat_boundaries(_write_ass(tmp_path / "clean.ass"), _timeline()) == []
    words = mark_sentence_breaks(
        "They walked in after practice. Heavy rain fell.",
        [WordEvent(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate(["They", "walked", "in", "after", "practice", "Heavy", "rain", "fell"])],
    )
    assert words[4].brk is True
    beat_two = [WordEvent("OUT", 5.0, 5.2, seg=0), WordEvent("SAFELY", 5.2, 5.5, seg=0), WordEvent("THE", 6.0, 6.1, seg=1)]
    for chunk in chunk_words(words) + chunk_words(beat_two):
        assert len({w.seg for w in chunk}) == 1
        assert all(not w.brk for w in chunk[:-1])


def test_sfx_events_follow_entity_states_and_world_events(tunnel: tuple[RescueStory, dict[str, Any]]) -> None:
    _story, script = tunnel
    events = _collect_cutout_sfx_events(script["beats"], _timeline()["beats"], script["entities"])
    cues = {(e["cue"], e["beat_index"]) for e in events}
    assert ("impact_boom", 1) in cues  # rubble collapse on screen in beat 1
    assert ("metal_jam", 4) in cues    # auger jams in the dilemma beat
    collapse = next(e for e in events if e["cue"] == "impact_boom")
    assert collapse["cue_ms"] == int(round((7.0 + 0.40 * 7.0) * 1000))


# ---------------------------------------------------------------------------
# Stage 4: video_qa (stage fill, motion, camera, clearance, clean template)
# ---------------------------------------------------------------------------
def _valid_probe() -> dict[str, Any]:
    return {
        "duration_sec": 44.5,
        "size_bytes": 7_500_000,
        "video": {"width": 1080, "height": 1920, "codec_name": "h264", "pix_fmt": "yuv420p", "avg_frame_rate": "24/1"},
        "audio": {"codec_name": "aac", "sample_rate": "48000"},
    }


def _make_stage_frame(seed: int, band_x: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = rng.integers(24, 62, (640, 360, 3), dtype=np.uint8)
    arr[200:360, band_x: band_x + 90] = (240, 170, 45)
    return Image.fromarray(arr, mode="RGB")


def _good_telemetry() -> dict[str, Any]:
    return {
        "sampled_frames": 160,
        "actor_overlap_count": 0,
        "legacy_ui_present": False,
        "beats": {str(i): {"camera_travel_px": 40.0 + i, "camera_zoom_delta": 0.03} for i in range(6)},
    }


def test_flat_void_ratio_distinguishes_textured_rock_from_empty_black() -> None:
    void = np.full((320, 320), 6.0, dtype=np.float32)
    rock = np.random.default_rng(3).normal(14.0, 6.0, (320, 320)).astype(np.float32)
    assert flat_void_ratio(void) > 0.95
    assert flat_void_ratio(rock) < 0.2


def test_video_qa_passes_clean_moving_world_and_blocks_regressions(tmp_path: Path) -> None:
    mp4 = tmp_path / "final.mp4"
    mp4.write_bytes(b"0" * 1024)
    sheet = tmp_path / "qa_contact_sheet.jpg"
    moving_samples = [(2.0 + i * 7.0, _make_stage_frame(10 + i, 40 + i * 35)) for i in range(6)]
    moving_pairs = [(i, _make_stage_frame(100 + i, 55), _make_stage_frame(100 + i, 185)) for i in range(6)]
    common = {
        "probe_override": _valid_probe(),
        "volume_override": (-15.2, -1.5),
        "tail_volume_override": -36.0,
        "frames_override": moving_samples,
        "timeline": _timeline(),
    }
    res_ok = run_video_qa(mp4, sheet, intra_beat_pairs_override=moving_pairs,
                          layout_telemetry_override=_good_telemetry(), **common)
    assert res_ok["passed"] is True, res_ok["errors"]
    assert sheet.is_file()

    void_a = Image.fromarray(np.full((640, 360, 3), 5, dtype=np.uint8), mode="RGB")
    void_b = Image.fromarray(np.full((640, 360, 3), 5, dtype=np.uint8), mode="RGB")
    bad_tel = _good_telemetry()
    bad_tel["actor_overlap_count"] = 4
    bad_tel["beats"]["2"] = {"camera_travel_px": 0.0, "camera_zoom_delta": 0.0}
    res_bad = run_video_qa(mp4, sheet, intra_beat_pairs_override=[(i, void_a, void_b) for i in range(6)],
                           layout_telemetry_override=bad_tel, **common)
    joined = " | ".join(res_bad["errors"]).lower()
    assert res_bad["passed"] is False
    assert "stage fill & contrast" in joined
    assert "intra-beat stage-motion" in joined
    assert "actor clearance" in joined
    assert "camera motion gate" in joined


def test_stage_template_has_zero_legacy_clutter(tmp_path: Path) -> None:
    assert audit_stage_template_clean(STAGE_TEMPLATE_PATH) == []
    text = STAGE_TEMPLATE_PATH.read_text(encoding="utf-8")
    for token in LEGACY_UI_TOKENS:
        assert token.lower() not in text.lower()
    for required in ("initStage", "seekTo", "worldLayout", "milestone", "brand-sub", "getLastFrameTelemetry",
                     "hook-l1", "am-cta", "drawPropFX", "ceilingAt", "sealed", "PropRig", "transfer_stream"):
        assert required in text
    legacy = tmp_path / "legacy.html"
    legacy.write_text('<div id="status-pill">STATUS: ACTIVE</div><svg class="ruler"></svg>', encoding="utf-8")
    assert audit_stage_template_clean(legacy)


def test_story_qa_arena_lock_and_integer_count_units(tham: tuple[RescueStory, dict[str, Any]], posted: Path) -> None:
    story, script = tham
    script["beats"][2]["stage_backdrop"] = "tunnel_cross_section"
    script["beats"][1]["milestone"] = "1.5 PEOPLE"
    res = run_story_qa(script, story.extract, posted_path=posted)
    joined = " | ".join(res["errors"]).lower()
    assert "arena lock failed" in joined
    assert "integer count-unit gate failed" in joined
    script2 = copy.deepcopy(tham[1])
    script2["world_arena"] = "tunnel_collapse"
    assert any("arena lock" in e.lower() for e in run_story_qa(script2, story.extract, posted_path=posted)["errors"])


def test_layout_telemetry_blocks_arena_switch_and_frozen_puppets() -> None:
    tel = _good_telemetry()
    tel["arenas"] = ["cave_cutaway", "tunnel_collapse"]
    tel["beats"]["1"]["puppet_entities"] = ["boys"]
    tel["beats"]["1"]["joint_motion_deg"] = 0.4
    res = audit_layout_telemetry(tel, expected_beats=5)
    joined = " | ".join(res["errors"]).lower()
    assert "arena consistency" in joined
    assert "joint animation sanity" in joined
    good = _good_telemetry()
    good["arenas"] = ["cave_cutaway"]
    good["beats"]["1"]["puppet_entities"] = ["boys"]
    good["beats"]["1"]["joint_motion_deg"] = 24.0
    assert audit_layout_telemetry(good, expected_beats=5)["passed"] is True


def test_layout_telemetry_v4_scale_ratio_deck_and_shore_gates() -> None:
    bad = _good_telemetry()
    bad["has_legacy_png"] = True
    bad["deck_violations"] = 2
    bad["land_vehicle_on_water"] = 1
    bad["scale_metrics"] = {
        "human_px_max": 180.0,
        "airliner_tail_px": 240.0,
        "ferry_height_px": 140.0,
        "cave_ceiling_px": 210.0,
    }
    res = audit_layout_telemetry(bad, expected_beats=6)
    joined = " | ".join(res["errors"]).lower()
    assert res["passed"] is False
    assert "legacy comic png" in joined
    assert "above vessel roof" in joined
    assert "land vehicle rendered on open water" in joined
    assert "airliner_tail_height" in joined
    assert "commuter_ferry_height" in joined
    assert "cave_ceiling_height" in joined

    good = _good_telemetry()
    good["has_legacy_png"] = False
    good["deck_violations"] = 0
    good["land_vehicle_on_water"] = 0
    good["scale_metrics"] = {
        "human_px_max": 37.0,
        "airliner_tail_px": 241.5,
        "ferry_height_px": 136.5,
        "cave_ceiling_px": 214.0,
    }
    assert audit_layout_telemetry(good, expected_beats=6)["passed"] is True


def test_layout_telemetry_requires_hazard_seal_in_cave() -> None:
    tel = _good_telemetry()
    tel["arenas"] = ["cave_cutaway"]
    tel["sealed_beats"] = []
    for info in tel["beats"].values():
        info["water_max"] = 0.4
    assert any("hazard seal gate" in e.lower() for e in audit_layout_telemetry(tel)["errors"])
    tel["sealed_beats"] = ["1"]
    assert audit_layout_telemetry(tel)["passed"] is True


def test_layout_telemetry_summary_feeds_camera_gate() -> None:
    samples = []
    for b in range(5):
        for k in range(4):
            samples.append({"beatIndex": b, "camera": {"x": 1000 + k * 20 * (b + 1), "y": 600, "zoom": 1.0 + k * 0.01},
                            "visibleEntities": ["boys"], "waterLevel": 0.1 * k, "actorOverlap": False, "sealed": b == 1 and k == 3,
                            "arena": "cave_cutaway", "puppets": {"boys": {"anim": "walk", "angles": [10.0 * k, 5.0, 0, 0, 0, 0]}}})
    summary = summarize_layout_telemetry(samples)
    assert summary["arenas"] == ["cave_cutaway"]
    assert summary["beats"]["0"]["joint_motion_deg"] == 30.0
    assert summary["actor_overlap_count"] == 0
    assert set(summary["beats"]) == {"0", "1", "2", "3", "4"}
    assert summary["sealed_beats"] == ["1"]
    assert audit_layout_telemetry(summary, expected_beats=5)["passed"] is True


def test_story_cache_roundtrip_keeps_renders_offline(tmp_path: Path, monkeypatch: Any) -> None:
    from src.rescue.story_fetcher import load_cached_story, save_story_cache

    story, _raw = _load_fixture("us_airways_1549.json")
    photo = tmp_path / "src.jpg"
    Image.new("RGB", (1600, 900), (40, 80, 120)).save(photo, format="JPEG")
    story.real_photo_path = str(photo)
    monkeypatch.delenv("STORY_CACHE_WRITE", raising=False)
    assert save_story_cache(story.title, story, cache_dir=tmp_path / "cache") is None  # writes only when enabled
    monkeypatch.setenv("STORY_CACHE_WRITE", "1")
    d = save_story_cache(story.title, story, cache_dir=tmp_path / "cache")
    assert d is not None and (d / "story.json").is_file() and (d / "photo.jpg").is_file()
    with Image.open(d / "photo.jpg") as im:
        assert im.width == 1280
    loaded = load_cached_story(story.title, tmp_path / "work", cache_dir=tmp_path / "cache")
    assert loaded is not None and loaded.story_id == story.story_id and loaded.extract == story.extract
    assert loaded.real_photo_path and Path(loaded.real_photo_path).is_file()
    assert load_cached_story("Unknown story", tmp_path / "work", cache_dir=tmp_path / "cache") is None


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
        meta={"story_id": "wiki_57795660_tham_luang", "story_title": "Tham Luang cave rescue", "duration_sec": 44.5,
              "crisis_theme": "storm_water", "has_real_photo": True},
        report_path=report_json,
    )
    assert report["passed"] is True
    assert report["score"] == 100
    assert "OUT ALIVE" in summary_md.read_text(encoding="utf-8")
