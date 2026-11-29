"""P0-P3 tests: Geography/Oceania, local-story filter, verified imagery gate, real Natural Earth maps/flags, animated mascot anchor, 3 daily editions, and strict Pre-Export QA."""

from __future__ import annotations

import copy
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from PIL import Image

from src.config import ChannelConfig, ChannelSecretsConfig, RSSFeedConfig
from src.editions import EDITIONS, resolve_edition
from src.geo.countries import (
    REGION_COLORS,
    infer_region_and_countries,
    is_minor_local_story,
    render_flag_icon,
    validate_country_region,
)
from src.geo.map_renderer import render_country_backdrop_map, render_country_viewport_map
from src.images.sourcer import (
    VerifiedStoryVisual,
    _is_likely_logo_or_flat_graphic,
    source_verified_story_visual,
)
from src.news.fetcher import NewsStory, SourceRef, select_diverse_briefing_stories
from src.qa.briefing_qa import validate_briefing_export
from src.render.news_composer import (
    SAFE_BOTTOM,
    SAFE_LEFT,
    SAFE_RIGHT,
    SAFE_TOP,
    _ffmpeg,
    compose_briefing_short,
)
from src.script import writer
from src.script.writer import BriefingScript, BriefingStory, SourceItem
from src.state.store import PublishedHistoryStore
from src.voice.tts import (
    SAMPLE_RATE,
    WordTiming,
    _write_wav_stereo_f32,
    build_broadcast_audio_mix,
    sanitize_for_tts,
)


def _global_channel() -> ChannelConfig:
    return ChannelConfig(
        id="global",
        name="News246 Global",
        language="en",
        focus="World news",
        anchor_name="nova",
        voice="en-US-AndrewNeural",
        voice_fallback="en-GB-RyanNeural",
        accent_color="#3B82F6",
        category_id=25,
        posting_times_ist=["09:00", "15:00", "21:00"],
        enable_mascot=True,
        stories_per_briefing=3,
        min_duration_sec=35.0,
        max_duration_sec=60.0,
        secrets=ChannelSecretsConfig(
            client_id="YT_GLOBAL_CLIENT_ID",
            client_secret="YT_GLOBAL_CLIENT_SECRET",
            refresh_token="YT_GLOBAL_REFRESH_TOKEN",
        ),
        rss_feeds=[RSSFeedConfig(name="BBC World", url="https://feeds.bbci.co.uk/news/world/rss.xml")],
    )


def _make_synth_speech_wav(path: Path, dur_sec: float, freq: float = 220.0) -> tuple[Path, list[WordTiming]]:
    n = int(round(dur_sec * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / float(SAMPLE_RATE)
    # Modulate amplitude across quiet, mid, and peak bursts so lip-sync triggers all 5 visemes naturally
    env = (0.12 + 0.88 * np.abs(np.sin(2.0 * np.pi * 2.7 * t))).astype(np.float32)
    sig = (0.34 * np.sin(2.0 * np.pi * freq * t) * env).astype(np.float32)
    stereo = np.column_stack([sig, sig])
    _write_wav_stereo_f32(stereo, path, sr=SAMPLE_RATE)
    words = ["Global", "world", "troops", "outlook", "today", "report"]
    step = dur_sec / len(words)
    timings = [
        WordTiming(text=w, start_sec=round(i * step, 3), end_sec=round((i + 1) * step, 3))
        for i, w in enumerate(words)
    ]
    return path, timings


def _make_textured_photo(path: Path, size: tuple[int, int] = (1280, 720)) -> Path:
    rng = np.random.default_rng(42)
    w, h = size
    y_grad = np.linspace(25, 220, h, dtype=np.float32)[:, None, None]
    x_grad = np.linspace(30, 200, w, dtype=np.float32)[None, :, None]
    noise = rng.integers(0, 65, size=(h, w, 3), dtype=np.uint8).astype(np.float32)
    img_arr = np.clip(np.concatenate([y_grad * 0.7 + noise[:, :, :1], x_grad * 0.7 + noise[:, :, 1:2], (y_grad + x_grad) * 0.35 + noise[:, :, 2:3]], axis=2), 0, 255).astype(np.uint8)
    Image.fromarray(img_arr, mode="RGB").save(path, format="JPEG", quality=92)
    return path


def test_country_region_mapping_and_local_filter() -> None:
    # Australia & New Zealand MUST map to OCEANIA, never ASIA
    reg_au, c_au = infer_region_and_countries("Victoria state opposition debates Melbourne infrastructure")
    assert reg_au == "OCEANIA"
    assert c_au == ["AU"]
    assert validate_country_region("AU", "OCEANIA") is True
    assert validate_country_region("AU", "ASIA") is False

    reg_nz, c_nz = infer_region_and_countries("New Zealand central bank cuts rates in Wellington")
    assert reg_nz == "OCEANIA"
    assert c_nz == ["NZ"]

    # Bilateral Middle East + Asia theater mapping
    reg_bi, c_bi = infer_region_and_countries("Pakistan to send troops to Saudi Arabia after Houthi attacks")
    assert reg_bi == "MIDDLE EAST"
    assert c_bi == ["SA", "PK"]

    # Local sub-national politics filter rejects parochial state party stories, keeps international news
    assert is_minor_local_story(
        "With Victoria entering uncharted territory, are Greens ready to be opposition?",
        "Victorian Labor debates state opposition strategy in Melbourne.",
        source_count=1,
    ) is True
    assert is_minor_local_story(
        "Pakistan to send troops to Saudi Arabia following Houthi attacks",
        "Bilateral defense deployment announced in Riyadh.",
        source_count=2,
    ) is False


def test_editions_and_cross_edition_same_day_dedupe(tmp_path: Path) -> None:
    assert resolve_edition("morning").title == "News246 Morning Dispatch"
    assert resolve_edition("afternoon").title == "News246 Afternoon Bites"
    assert resolve_edition("evening").title == "News246 Prime Time"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 3, 30, tzinfo=UTC)).id == "morning"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 9, 30, tzinfo=UTC)).id == "afternoon"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 15, 30, tzinfo=UTC)).id == "evening"

    hist = PublishedHistoryStore(tmp_path / "published_history.json")
    hist.record_edition_stories(
        channel_id="global",
        edition="morning",
        date_ist="2026-11-29",
        stories=[{
            "story_id": "s_morning_1",
            "headline": "Pakistan deploys troops to Saudi Arabia",
            "summary": "Defense deployment announced after Houthi attacks in Riyadh.",
            "countries": ["SA", "PK"],
            "region": "MIDDLE EAST",
        }],
    )

    now = datetime.now(UTC)
    stories = [
        NewsStory("s_dup", "Pakistan sends troops to Saudi Arabia amid Houthi attacks", [SourceRef("BBC", "https://bbc.co.uk/1")], now, "Riyadh defense deployment.", rank_score=15.0, region="MIDDLE EAST", countries=["SA", "PK"]),
        NewsStory("s_eu", "Spain votes in high stakes general election in Madrid", [SourceRef("Al Jazeera", "https://aljazeera.com/2")], now, "Spanish voters cast ballots.", rank_score=11.0, region="EUROPE", countries=["ES"]),
        NewsStory("s_oc", "Australia signs Pacific submarine security treaty with Canberra", [SourceRef("Reuters", "https://reuters.com/3")], now, "Defense accord announced.", rank_score=10.5, region="OCEANIA", countries=["AU"]),
        NewsStory("s_am", "Brazil central bank raises benchmark interest rate in Brasilia", [SourceRef("NPR", "https://npr.org/4")], now, "Inflation pressures mount.", rank_score=9.5, region="AMERICAS", countries=["BR"]),
    ]
    picked = select_diverse_briefing_stories(
        stories, count=3, history_store=hist, channel_id="global", edition="evening", date_ist="2026-11-29"
    )
    assert len(picked) == 3
    assert "s_dup" not in {s.id for s in picked}
    assert {s.region for s in picked} == {"EUROPE", "OCEANIA", "AMERICAS"}


def test_generate_briefing_script_enforces_oceania_country_context_and_edition_signoff(monkeypatch) -> None:
    now = datetime.now(UTC)
    stories = [
        NewsStory(
            id="s1",
            headline="Pakistan deploys troops to Saudi Arabia after Houthi attacks",
            sources=[SourceRef("NPR World", "https://npr.org/1")],
            published_at=now,
            summary="Defense pact boosts Riyadh security.",
            full_text="Pakistan agreed to deploy troops to Saudi Arabia following Houthi attacks.",
            region="MIDDLE EAST",
            countries=["SA", "PK"],
        ),
        NewsStory(
            id="s2",
            headline="Australia signs major Pacific clean energy trade accord in Canberra",
            sources=[SourceRef("The Guardian", "https://theguardian.com/2")],
            published_at=now,
            summary="Canberra and Pacific partners finalize regional energy grid deal.",
            full_text="Canberra lawmakers approved a bilateral Pacific energy trade deal.",
            region="OCEANIA",
            countries=["AU"],
        ),
        NewsStory(
            id="s3",
            headline="Spain holds decisive national parliamentary election in Madrid",
            sources=[SourceRef("Al Jazeera", "https://aljazeera.com/3")],
            published_at=now,
            summary="Voters in Madrid turn out in record numbers.",
            full_text="Voters across Spain turned out in high numbers for the general election.",
            region="EUROPE",
            countries=["ES"],
        ),
    ]

    def fake_llm(prompt: str, model: str = "gemini-3.5-flash-lite") -> dict:
        return {
            "hook_text": "According to NPR, three big events happened today.",
            "stories": [
                {
                    "story_id": "s1",
                    "region_tag": "MIDDLE EAST",
                    "short_headline": "Pakistan Troops Deploy To Saudi Arabia",
                    "data_callout": "DEFENSE PACT",
                    "visual_entities": ["Riyadh", "Saudi Arabia"],
                    "visual_prompt_or_map_focus": "Riyadh Saudi Arabia",
                    "tone": "serious",
                    "narration_text": "Pakistan is sending troops to Saudi Arabia to reinforce defenses after Houthi attacks. The deployment tightens Gulf security ties across the Middle East.",
                },
                {
                    "story_id": "s2",
                    "region_tag": "ASIA",  # Deliberately wrong LLM continent -> must be overridden to OCEANIA!
                    "short_headline": "Pacific Clean Energy Trade Accord Signed",
                    "data_callout": "$2.4B GRID DEAL",
                    "visual_entities": ["Canberra", "Parliament House, Canberra"],
                    "visual_prompt_or_map_focus": "Canberra parliament",
                    "tone": "confident",
                    # Deliberately omits "Australia" in Sentence 1 -> must be auto-grounded!
                    "narration_text": "Canberra officials finalized a landmark regional energy pact with Pacific neighbors. The agreement accelerates clean power investment across Oceania.",
                },
                {
                    "story_id": "s3",
                    "region_tag": "EUROPE",
                    "short_headline": "Spain Votes In Decisive National Election",
                    "data_callout": "RECORD TURNOUT",
                    "visual_entities": ["Madrid", "Cortes Generales"],
                    "visual_prompt_or_map_focus": "Madrid parliament",
                    "tone": "alert",
                    "narration_text": "Voters in Madrid headed to the polls in a high-stakes national election. The outcome will shape economic and European Union policy for years.",
                },
            ],
            "signoff_text": "ignored",
        }

    monkeypatch.setattr(writer, "_call_gemini_json", fake_llm)
    briefing = writer.generate_briefing_script(
        stories, _global_channel(), edition=EDITIONS["evening"], target_stories=3
    )

    assert briefing.edition == "evening"
    assert not briefing.hook_text.lower().startswith("according to")
    assert briefing.stories[1].region_tag == "OCEANIA"
    assert "Australia" in briefing.stories[1].narration_text.split(".")[0]
    assert "Spain" in briefing.stories[2].narration_text.split(".")[0]
    assert briefing.signoff_text == EDITIONS["evening"].signoff_text


def test_verified_imagery_gate_and_real_maps_and_flags(tmp_path: Path) -> None:
    # Solid flat logo banner MUST be rejected by anti-logo entropy gate
    logo_im = Image.new("RGB", (1000, 560), (20, 40, 120))
    is_logo, _reason = _is_likely_logo_or_flat_graphic(logo_im)
    assert is_logo is True

    # Textured photo passes anti-logo entropy gate
    photo_p = _make_textured_photo(tmp_path / "real_photo.jpg")
    with Image.open(photo_p) as im:
        is_logo2, _ = _is_likely_logo_or_flat_graphic(im)
        assert is_logo2 is False

    # Safe fallback uses real Natural Earth vector map, never unverified photos
    vis = source_verified_story_visual(
        headline="Pakistan troops deploy to Saudi Arabia",
        countries=["SA", "PK"],
        accent_hex=REGION_COLORS["MIDDLE EAST"],
        visual_entities=["Riyadh"],
        article_candidates=[],
        work_dir=tmp_path / "vis",
        allow_network=False,
    )
    assert vis.status == "verified_map"
    assert vis.backdrop_map_path.exists()
    assert vis.viewport_path.exists()
    assert vis.relevance_verified is True
    assert vis.is_logo_or_graphic is False

    # Vector flags render cleanly for all tested countries
    for iso in ("SA", "PK", "AU", "ES", "US", "GB", "JP", "IN", "GLOBAL"):
        flag = render_flag_icon(iso, width=44, height=30)
        assert flag.size == (44, 30)


def test_sanitize_for_tts_pronunciation_and_currency() -> None:
    raw = "Kyiv and NATO discussed a $1.7B package with EU leaders on News246."
    clean = sanitize_for_tts(raw, language="en")
    assert "Keev" in clean
    assert "Nay-toe" in clean
    assert "1.7 billion dollars" in clean
    assert "E U" in clean
    assert "News 2 4 6" in clean


def test_compose_prime_time_with_animated_mascot_and_all_qa_gates(tmp_path: Path) -> None:
    edition = EDITIONS["evening"]
    briefing = BriefingScript(
        edition="evening",
        hook_text="News246 Prime Time—the three biggest stories that defined today.",
        stories=[
            BriefingStory(
                story_id="st_me",
                region_tag="MIDDLE EAST",
                countries=["SA", "PK"],
                accent_color=REGION_COLORS["MIDDLE EAST"],
                short_headline="Pakistan Troops Deploy To Saudi Arabia",
                data_callout="DEFENSE PACT",
                source_badge="Source: NPR / France 24",
                visual_prompt_or_map_focus="Riyadh",
                visual_entities=["Riyadh", "Saudi Arabia"],
                tone="serious",
                narration_text="Pakistan is deploying troops to Saudi Arabia after Houthi attacks threatened key border sites. The move deepens bilateral defense ties across the Gulf.",
                sources=[SourceItem(name="NPR World", url="https://npr.org/1")],
            ),
            BriefingStory(
                story_id="st_oc",
                region_tag="OCEANIA",
                countries=["AU"],
                accent_color=REGION_COLORS["OCEANIA"],
                short_headline="Australia Signs Pacific Clean Energy Accord",
                data_callout="$2.4B GRID DEAL",
                source_badge="Source: The Guardian",
                visual_prompt_or_map_focus="Canberra",
                visual_entities=["Canberra", "Australia"],
                tone="confident",
                narration_text="In Australia, leaders signed a multi-billion Pacific clean energy grid agreement in Canberra. Regional nations expect faster power transition across Oceania.",
                sources=[SourceItem(name="The Guardian", url="https://theguardian.com/2")],
            ),
            BriefingStory(
                story_id="st_eu",
                region_tag="EUROPE",
                countries=["ES"],
                accent_color=REGION_COLORS["EUROPE"],
                short_headline="Spain Votes In Decisive National Election",
                data_callout="RECORD TURNOUT",
                source_badge="Source: Al Jazeera",
                visual_prompt_or_map_focus="Madrid",
                visual_entities=["Madrid", "Spain"],
                tone="alert",
                narration_text="In Spain, voters turned out in huge numbers across Madrid for a decisive national election. Results will set European Union fiscal direction for years.",
                sources=[SourceItem(name="Al Jazeera", url="https://aljazeera.com/3")],
            ),
        ],
        signoff_text=edition.signoff_text,
    )

    # 1 verified Tier-1 photo + 2 verified Natural Earth country map visuals
    photo_1 = _make_textured_photo(tmp_path / "story0_wire.jpg")
    story_visuals = [
        VerifiedStoryVisual(
            status="verified_tier1",
            backdrop_map_path=render_country_backdrop_map(["SA", "PK"], REGION_COLORS["MIDDLE EAST"], tmp_path / "b0.jpg"),
            viewport_path=photo_1,
            attribution="Photo: NPR World",
            source_url="https://npr.org/img.jpg",
            width=1280,
            height=720,
            relevance_verified=True,
            is_logo_or_graphic=False,
            verification_reason="tier1 verified wire lead photo",
        ),
        VerifiedStoryVisual(
            status="verified_map",
            backdrop_map_path=render_country_backdrop_map(["AU"], REGION_COLORS["OCEANIA"], tmp_path / "b1.jpg"),
            viewport_path=render_country_viewport_map(["AU"], REGION_COLORS["OCEANIA"], tmp_path / "v1.jpg"),
            attribution="Map: Natural Earth",
            source_url="map://natural_earth_110m",
            width=1064,
            height=600,
            relevance_verified=True,
            is_logo_or_graphic=False,
            verification_reason="safe vector map fallback",
        ),
        VerifiedStoryVisual(
            status="verified_map",
            backdrop_map_path=render_country_backdrop_map(["ES"], REGION_COLORS["EUROPE"], tmp_path / "b2.jpg"),
            viewport_path=render_country_viewport_map(["ES"], REGION_COLORS["EUROPE"], tmp_path / "v2.jpg"),
            attribution="Map: Natural Earth",
            source_url="map://natural_earth_110m",
            width=1064,
            height=600,
            relevance_verified=True,
            is_logo_or_graphic=False,
            verification_reason="safe vector map fallback",
        ),
    ]

    seg_wavs = [
        _make_synth_speech_wav(tmp_path / "s0.wav", 1.8, 220.0),
        _make_synth_speech_wav(tmp_path / "s1.wav", 2.8, 260.0),
        _make_synth_speech_wav(tmp_path / "s2.wav", 2.8, 300.0),
        _make_synth_speech_wav(tmp_path / "s3.wav", 2.8, 340.0),
        _make_synth_speech_wav(tmp_path / "s4.wav", 1.8, 240.0),
    ]
    master_wav, seg_bounds, word_timings, audio_dur = build_broadcast_audio_mix(
        segment_wavs=seg_wavs,
        out_wav=tmp_path / "master.wav",
    )
    assert master_wav.exists()
    assert len(seg_bounds) == 5
    assert audio_dur > 11.0

    out_mp4, manifest = compose_briefing_short(
        briefing=briefing,
        segment_bounds=seg_bounds,
        word_timings=word_timings,
        story_visuals=story_visuals,
        master_audio_wav=master_wav,
        channel_name="News246 Global",
        accent_hex=edition.primary_color,
        edition=edition,
        enable_mascot=True,
        out_mp4=tmp_path / "prime_time.mp4",
        work_dir=tmp_path / "work",
        date_label="NOV 29 • PRIME TIME",
    )
    assert out_mp4.exists()

    # Positive QA check: ALL 9 gates MUST PASS!
    hist = PublishedHistoryStore(tmp_path / "hist.json")
    report = validate_briefing_export(
        briefing=briefing,
        layout_manifest=manifest,
        video_path=out_mp4,
        min_duration_sec=8.0,
        max_duration_sec=24.0,
        max_static_sec=4.0,
        min_stories=3,
        history_store=hist,
        channel_id="global",
        date_ist="2026-11-29",
    )
    assert report.passed, report.format_summary()
    assert report.metrics["mascot_unique_visemes"] >= 3
    assert report.metrics["mascot_roi_mean_diff"] >= 0.40

    # Negative QA 1: Wrong country continent (AU -> ASIA) MUST FAIL
    bad_geo_briefing = briefing.model_copy(deep=True)
    bad_geo_briefing.stories[1].region_tag = "ASIA"
    rep_geo = validate_briefing_export(
        briefing=bad_geo_briefing, layout_manifest=manifest, video_path=out_mp4, min_duration_sec=8.0, max_duration_sec=24.0
    )
    assert not rep_geo.passed
    assert any("country_region_accuracy" in f for f in rep_geo.failures)

    # Negative QA 2: Unverified / logo / low-res image MUST FAIL
    bad_img_manifest = copy.deepcopy(manifest)
    bad_img_manifest["story_visual_audits"][0]["width"] = 400
    bad_img_manifest["story_visual_audits"][0]["is_logo_or_graphic"] = True
    rep_img = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_img_manifest, video_path=out_mp4, min_duration_sec=8.0, max_duration_sec=24.0
    )
    assert not rep_img.passed
    assert any("verified_event_imagery" in f for f in rep_img.failures)

    # Negative QA 3: Overlapping mascot & captions + safe-zone breach MUST FAIL
    bad_overlap = copy.deepcopy(manifest)
    for el in bad_overlap["segments"][1]["elements"]:
        if el["role"] == "caption_zone":
            el["bbox"] = [200, 1200, SAFE_RIGHT + 40, SAFE_BOTTOM + 20]  # overlaps mascot [64..334] AND breaches safe box!
    rep_ov = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_overlap, video_path=out_mp4, min_duration_sec=8.0, max_duration_sec=24.0
    )
    assert not rep_ov.passed
    assert any("safe_zone_and_no_overlap" in f for f in rep_ov.failures)

    # Negative QA 4: Frozen mascot video MUST FAIL mascot_animation_live & continuous_visual_motion
    static_mp4 = tmp_path / "frozen.mp4"
    subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-loop", "1", "-framerate", "30", "-t", "6.0", "-i", str(photo_1),
            "-vf", "scale=1080:1920,format=yuv420p",
            "-c:v", "libx264", "-preset", "ultrafast", "-r", "30",
            str(static_mp4),
        ],
        check=True,
    )
    rep_static = validate_briefing_export(
        briefing=briefing, layout_manifest=manifest, video_path=static_mp4, min_duration_sec=4.0, max_duration_sec=10.0
    )
    assert not rep_static.passed
    assert any("mascot_animation_live" in f for f in rep_static.failures)
    assert any("continuous_visual_motion" in f for f in rep_static.failures)

    # Negative QA 5: Same-day duplicate across editions MUST FAIL
    hist.record_edition_stories(
        channel_id="global",
        edition="morning",
        date_ist="2026-11-29",
        stories=[{"story_id": "st_eu", "headline": "Spain Votes In Decisive National Election"}],
    )
    rep_dup = validate_briefing_export(
        briefing=briefing,
        layout_manifest=manifest,
        video_path=out_mp4,
        min_duration_sec=8.0,
        max_duration_sec=24.0,
        history_store=hist,
        channel_id="global",
        date_ist="2026-11-29",
    )
    assert not rep_dup.passed
    assert any("same_day_edition_dedupe" in f for f in rep_dup.failures)

    # Negative QA 6: Hardcoded inaccurate "60 SECONDS" claim MUST FAIL
    bad_claim = copy.deepcopy(manifest)
    bad_claim["segments"][0]["elements"].append({
        "role": "bad_pill",
        "text": "3 STORIES • 60 SECONDS",
        "source_text": "3 STORIES • 60 SECONDS",
        "bbox": [SAFE_LEFT + 20, SAFE_TOP + 20, 400, 290],
    })
    rep_claim = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_claim, video_path=out_mp4, min_duration_sec=8.0, max_duration_sec=24.0
    )
    assert not rep_claim.passed
    assert any("text_integrity_and_debug_clean" in f for f in rep_claim.failures)
