"""P0/P1/P2 tests: Global News Briefing editorial engine, broadcast audio mix, 3-zone motion renderer, and Pre-Export QA gate."""

from __future__ import annotations

import copy
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from src.config import ChannelConfig, ChannelSecretsConfig, RSSFeedConfig
from src.images.sourcer import generate_region_map_visual
from src.news.fetcher import (
    REGION_COLORS,
    NewsStory,
    SourceRef,
    infer_region,
    select_diverse_briefing_stories,
)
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
        posting_times_ist=["09:00", "17:00", "22:00"],
        enable_mascot=False,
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
    env = 0.55 + 0.45 * np.sin(2.0 * np.pi * 3.5 * t)
    sig = (0.28 * np.sin(2.0 * np.pi * freq * t) * env).astype(np.float32)
    stereo = np.column_stack([sig, sig])
    _write_wav_stereo_f32(stereo, path, sr=SAMPLE_RATE)
    words = ["Global", "briefing", "update", "report", "today"]
    step = dur_sec / len(words)
    timings = [
        WordTiming(text=w, start_sec=round(i * step, 3), end_sec=round((i + 1) * step, 3))
        for i, w in enumerate(words)
    ]
    return path, timings


def test_select_diverse_briefing_stories_prefers_distinct_regions() -> None:
    now = datetime.now(UTC)
    s_eu1 = NewsStory(
        id="eu1",
        headline="NATO summit approves new defense pact in Brussels",
        sources=[SourceRef("BBC World", "https://bbc.co.uk/eu1")],
        published_at=now,
        summary="European leaders signed a security agreement.",
        rank_score=9.5,
        region=infer_region("NATO summit approves new defense pact in Brussels"),
    )
    s_eu2 = NewsStory(
        id="eu2",
        headline="NATO leaders agree Brussels defense deal",
        sources=[SourceRef("DW World", "https://dw.com/eu2")],
        published_at=now,
        summary="European leaders signed a security agreement in Brussels.",
        rank_score=9.2,
        region=infer_region("NATO leaders agree Brussels defense deal"),
    )
    s_asia = NewsStory(
        id="asia1",
        headline="Tokyo and Beijing resume semiconductor trade talks",
        sources=[SourceRef("Al Jazeera", "https://aljazeera.com/asia1")],
        published_at=now,
        summary="Asian trade officials meet on chip exports.",
        rank_score=8.8,
        region=infer_region("Tokyo and Beijing resume semiconductor trade talks"),
    )
    s_amer = NewsStory(
        id="amer1",
        headline="UN tribunal hears Falkland Islands offshore drilling dispute",
        sources=[SourceRef("The Guardian", "https://theguardian.com/amer1")],
        published_at=now,
        summary="Argentina and UK present arguments over offshore oil.",
        rank_score=8.1,
        region=infer_region("UN tribunal hears Falkland Islands offshore drilling dispute"),
    )
    selected = select_diverse_briefing_stories([s_eu1, s_eu2, s_asia, s_amer], count=3)
    assert len(selected) == 3
    assert {s.region for s in selected} == {"EUROPE", "ASIA", "AMERICAS"}
    assert "eu2" not in {s.id for s in selected}


def test_generate_briefing_script_enforces_clean_rules(monkeypatch) -> None:
    now = datetime.now(UTC)
    stories = [
        NewsStory(
            id="s1",
            headline="Ukraine reports heavy overnight drone wave across Kyiv energy grid",
            sources=[SourceRef("BBC World", "https://bbc.co.uk/1")],
            published_at=now,
            summary="Over 1,000 drones launched in a single night targeting substations.",
            full_text="Ukraine officials reported over 1,000 drones launched overnight at power substations.",
            region="EUROPE",
        ),
        NewsStory(
            id="s2",
            headline="Beijing and Tokyo reopen high-level chip supply negotiations",
            sources=[SourceRef("Al Jazeera", "https://aljazeera.com/2")],
            published_at=now,
            summary="Trade talks resume on semiconductor export controls.",
            full_text="Japan and China reopened semiconductor export talks to stabilize supply chains.",
            region="ASIA",
        ),
        NewsStory(
            id="s3",
            headline="UN body votes 18-3 to review offshore drilling near Falkland Islands",
            sources=[SourceRef("The Guardian", "https://theguardian.com/3")],
            published_at=now,
            summary="Diplomats backed an 18-3 review over Atlantic drilling leases.",
            full_text="A UN committee voted 18-3 to examine offshore drilling licenses near the Falkland Islands.",
            region="AMERICAS",
        ),
    ]

    def fake_llm(prompt: str, model: str = "gemini-3.5-flash-lite") -> dict:
        return {
            "hook_text": "According to BBC, three major news stories happened today.",
            "stories": [
                {
                    "story_id": "s1",
                    "region_tag": "EUROPE",
                    "short_headline": "Kyiv Grid Hit By Massive Overnight Drone Barrage Generated Data Card",
                    "data_callout": "1,000+ DRONES",
                    "visual_prompt_or_map_focus": "Kyiv power grid skyline",
                    "narration_text": "Over one thousand drones targeted Ukraine power substations overnight. European grid operators warn regional electricity reserves face acute strain.",
                },
                {
                    "story_id": "s2",
                    "region_tag": "ASIA",
                    "short_headline": "Tokyo And Beijing Reopen Chip Supply Talks",
                    "data_callout": "$1.7B CHIP TRADE",
                    "visual_prompt_or_map_focus": "Tokyo semiconductor factory",
                    "narration_text": "Trade envoys from Japan and China reopened high-level talks on semiconductor export rules. Global electronics makers are watching closely for relief from supply bottlenecks.",
                },
                {
                    "story_id": "s3",
                    "region_tag": "AMERICAS",
                    "short_headline": "UN Committee Votes On Atlantic Oil Drilling",
                    "data_callout": "18-3 UN VOTE",
                    "visual_prompt_or_map_focus": "Falkland Islands coastline",
                    "narration_text": "A United Nations panel voted eighteen to three to review offshore drilling licenses near the Falkland Islands. The dispute tests maritime sovereignty rules across the South Atlantic.",
                },
            ],
            "signoff_text": "ignored by strict signoff enforcement",
        }

    monkeypatch.setattr(writer, "_call_gemini_json", fake_llm)
    briefing = writer.generate_briefing_script(stories, _global_channel(), target_stories=3)

    assert len(briefing.stories) == 3
    # Banned "According to" opening must be replaced cleanly
    assert not briefing.hook_text.lower().startswith("according to")
    # Forbidden debug phrase must be stripped cleanly
    assert "generated data card" not in briefing.stories[0].short_headline.lower()
    # Branded sign-off must match spec
    assert briefing.signoff_text == "That's your News246 Global Briefing. Follow for tomorrow's update."


def test_sanitize_for_tts_pronunciation_and_currency() -> None:
    raw = "Kyiv and NATO discussed a $1.7B package with EU leaders on News246."
    clean = sanitize_for_tts(raw, language="en")
    assert "Keev" in clean
    assert "Nay-toe" in clean
    assert "1.7 billion dollars" in clean
    assert "E U" in clean
    assert "News 2 4 6" in clean


def test_compose_briefing_and_qa_passes_and_catches_regressions(tmp_path: Path) -> None:
    briefing = BriefingScript(
        hook_text="Three major global shifts just reshaped energy, trade, and security.",
        stories=[
            BriefingStory(
                story_id="st_eu",
                region_tag="EUROPE",
                accent_color=REGION_COLORS["EUROPE"],
                short_headline="Kyiv Energy Grid Hit By Drone Wave",
                data_callout="1,000+ DRONES",
                source_badge="Source: BBC World / DW",
                visual_prompt_or_map_focus="Kyiv skyline",
                narration_text="Over one thousand drones struck power facilities across Ukraine overnight. European energy markets face renewed volatility ahead of peak winter demand.",
                sources=[SourceItem(name="BBC World", url="https://bbc.co.uk/1")],
            ),
            BriefingStory(
                story_id="st_asia",
                region_tag="ASIA",
                accent_color=REGION_COLORS["ASIA"],
                short_headline="Tokyo And Beijing Resume Chip Trade Talks",
                data_callout="$1.7B CHIP DEAL",
                source_badge="Source: Al Jazeera",
                visual_prompt_or_map_focus="Tokyo trade ministry",
                narration_text="Japan and China reopened high-level negotiations on semiconductor export controls. Manufacturers across Asia hope the talks ease hardware bottlenecks.",
                sources=[SourceItem(name="Al Jazeera", url="https://aljazeera.com/2")],
            ),
            BriefingStory(
                story_id="st_amer",
                region_tag="AMERICAS",
                accent_color=REGION_COLORS["AMERICAS"],
                short_headline="UN Panel Reviews Atlantic Offshore Oil Leases",
                data_callout="18-3 UN VOTE",
                source_badge="Source: The Guardian",
                visual_prompt_or_map_focus="South Atlantic coast",
                narration_text="A United Nations committee voted eighteen to three to inspect offshore drilling permits in the South Atlantic. The ruling raises fresh diplomatic tension over maritime energy rights.",
                sources=[SourceItem(name="The Guardian", url="https://theguardian.com/3")],
            ),
        ],
        signoff_text="That's your News246 Global Briefing. Follow for tomorrow's update.",
    )

    bg_images = [
        generate_region_map_visual("GLOBAL", "#3B82F6", tmp_path / "bg0.jpg").path,
        generate_region_map_visual("EUROPE", REGION_COLORS["EUROPE"], tmp_path / "bg1.jpg").path,
        generate_region_map_visual("ASIA", REGION_COLORS["ASIA"], tmp_path / "bg2.jpg").path,
        generate_region_map_visual("AMERICAS", REGION_COLORS["AMERICAS"], tmp_path / "bg3.jpg").path,
        generate_region_map_visual("GLOBAL", "#3B82F6", tmp_path / "bg4.jpg").path,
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
    assert audio_dur > 10.0

    out_mp4, manifest = compose_briefing_short(
        briefing=briefing,
        segment_bounds=seg_bounds,
        word_timings=word_timings,
        bg_images=bg_images,
        master_audio_wav=master_wav,
        channel_name="News246 Global",
        accent_hex="#3B82F6",
        out_mp4=tmp_path / "briefing.mp4",
        work_dir=tmp_path / "work",
        date_label="NOV 29 • GLOBAL BRIEFING",
    )
    assert out_mp4.exists()
    assert out_mp4.with_suffix(".layout_manifest.json").exists()

    # Positive QA validation (using scaled window for fast unit render)
    report = validate_briefing_export(
        briefing=briefing,
        layout_manifest=manifest,
        video_path=out_mp4,
        min_duration_sec=8.0,
        max_duration_sec=22.0,
        max_static_sec=4.0,
        min_stories=3,
    )
    assert report.passed, report.format_summary()
    assert report.metrics["width"] == 1080
    assert report.metrics["height"] == 1920
    assert report.metrics["story_count"] == 3
    assert report.metrics["max_static_span_sec"] <= 4.0

    # Negative QA check 1: Out-of-safe-zone bounding box must FAIL
    bad_safe = copy.deepcopy(manifest)
    bad_safe["segments"][1]["elements"].append({
        "role": "bad_widget",
        "text": "Overflow",
        "source_text": "Overflow",
        "bbox": [SAFE_LEFT - 20, SAFE_TOP - 40, SAFE_RIGHT + 80, SAFE_BOTTOM + 90],
    })
    rep_safe = validate_briefing_export(
        briefing=briefing,
        layout_manifest=bad_safe,
        video_path=out_mp4,
        min_duration_sec=8.0,
        max_duration_sec=22.0,
    )
    assert not rep_safe.passed
    assert any("safe_zone_compliance" in f for f in rep_safe.failures)

    # Negative QA check 2: Debug placeholder text & duplicate headline must FAIL
    bad_txt = copy.deepcopy(manifest)
    bad_txt["segments"][1]["elements"].append({
        "role": "debug_credit",
        "text": "Image: Generated Data Card",
        "source_text": "Image: Generated Data Card",
        "bbox": [80, 420, 400, 460],
    })
    bad_txt["segments"][1]["elements"].append({
        "role": "dup_headline",
        "text": briefing.stories[0].short_headline,
        "source_text": briefing.stories[0].short_headline,
        "bbox": [80, 480, 600, 520],
    })
    rep_txt = validate_briefing_export(
        briefing=briefing,
        layout_manifest=bad_txt,
        video_path=out_mp4,
        min_duration_sec=8.0,
        max_duration_sec=22.0,
    )
    assert not rep_txt.passed
    assert any("text_integrity_and_debug_clean" in f for f in rep_txt.failures)
    assert any("no_duplicate_simultaneous_text" in f for f in rep_txt.failures)

    # Negative QA check 3: Truly static 6s video (> 4s frozen) must FAIL continuous_visual_motion
    static_mp4 = tmp_path / "frozen.mp4"
    subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-loop", "1", "-framerate", "30", "-t", "6.0", "-i", str(bg_images[0]),
            "-vf", "scale=1080:1920,format=yuv420p",
            "-c:v", "libx264", "-preset", "ultrafast", "-r", "30",
            str(static_mp4),
        ],
        check=True,
    )
    rep_static = validate_briefing_export(
        briefing=briefing,
        layout_manifest=manifest,
        video_path=static_mp4,
        min_duration_sec=4.0,
        max_duration_sec=10.0,
        max_static_sec=4.0,
    )
    assert not rep_static.passed
    assert any("continuous_visual_motion" in f for f in rep_static.failures)
