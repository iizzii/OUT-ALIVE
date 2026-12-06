"""P0-P2 tests: Broadcast Newsroom Studio, matched canine viseme desk rig, locked single TTS voice, country/flag fixes, verified editorial imagery, dynamic 3-5 stories, and strict Pre-Export QA."""

from __future__ import annotations

import copy
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from PIL import Image

from src.config import ChannelConfig, ChannelSecretsConfig, RSSFeedConfig
from src.editions import EDITIONS, edition_hook_for_count, edition_word_budget, resolve_edition
from src.geo.countries import (
    REGION_COLORS,
    infer_region_and_countries,
    is_minor_local_story,
    render_flag_icon,
    validate_country_region,
)
from src.geo.map_renderer import (
    render_country_backdrop_map,
    render_country_viewport_map,
    render_newsroom_studio_backdrop,
)
from src.images.sourcer import (
    _REJECTED_URL_RE,
    VerifiedStoryVisual,
    _is_likely_logo_or_flat_graphic,
    source_verified_story_visual,
    verify_image_relevance,
)
from src.news.fetcher import (
    NewsStory,
    SourceRef,
    _extract_article_main_images,
    _upgrade_wire_photo_url,
    select_diverse_briefing_stories,
)
from src.qa.briefing_qa import validate_briefing_export
from src.render.news_composer import (
    LOWER_SAFE_RIGHT,
    SAFE_BOTTOM,
    SAFE_LEFT,
    SAFE_TOP,
    _ffmpeg,
    compose_briefing_short,
)
from src.run_daily import _resolve_target_story_count
from src.script import writer
from src.script.writer import BriefingScript, BriefingStory, SourceItem
from src.state.store import PublishedHistoryStore
from src.voice import tts
from src.voice.tts import (
    SAMPLE_RATE,
    WordTiming,
    _write_wav_stereo_f32,
    build_broadcast_audio_mix,
    sanitize_for_tts,
    synthesize_briefing_segments_locked,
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
        max_duration_sec=65.0,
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
    # Modulate amplitude across quiet, mid, and peak bursts so lip-sync triggers all 5 canine visemes naturally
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
    img_arr = np.clip(
        np.concatenate(
            [
                y_grad * 0.7 + noise[:, :, :1],
                x_grad * 0.7 + noise[:, :, 1:2],
                (y_grad + x_grad) * 0.35 + noise[:, :, 2:3],
            ],
            axis=2,
        ),
        0,
        255,
    ).astype(np.uint8)
    Image.fromarray(img_arr, mode="RGB").save(path, format="JPEG", quality=92)
    return path


def test_country_region_mapping_falklands_pronoun_fix_and_local_filter() -> None:
    # Australia & New Zealand MUST map to OCEANIA, never ASIA
    reg_au, c_au = infer_region_and_countries("Victoria state opposition debates Melbourne infrastructure")
    assert reg_au == "OCEANIA"
    assert c_au == ["AU"]
    assert validate_country_region("AU", "OCEANIA") is True
    assert validate_country_region("AU", "ASIA") is False

    reg_nz, c_nz = infer_region_and_countries("New Zealand central bank cuts rates in Wellington")
    assert reg_nz == "OCEANIA"
    assert c_nz == ["NZ"]

    # Case-sensitive US fix: English pronoun "us" MUST NEVER hallucinate United States flag!
    # Falklands dispute MUST map strictly to AR + GB (AMERICAS)
    reg_fk, c_fk = infer_region_and_countries(
        "Argentina's Milei threatens Falklands oil drilling company",
        "Officials told us the islanders rejected claims from Buenos Aires.",
    )
    assert reg_fk == "AMERICAS"
    assert c_fk == ["AR", "GB"]
    assert "US" not in c_fk

    # Bilateral headline-first actor lock: Pakistan + Saudi Arabia MUST preserve BOTH PK and SA!
    reg_bi, c_bi = infer_region_and_countries(
        "Pakistan to send troops to Saudi Arabia after Houthi attacks",
        "Yemen rebels launched drone strikes toward Riyadh.",
    )
    assert reg_bi == "MIDDLE EAST"
    assert c_bi == ["PK", "SA"]

    # Domestic state/party strategy columns MUST be rejected even when mentioning prime minister/election
    assert is_minor_local_story(
        "Angus Taylor urged to copy Victorian Liberals' playbook to defeat federal Labor",
        "Party strategists urge opposition leader to challenge the prime minister at the next general election.",
        source_count=1,
    ) is True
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


def test_editions_dynamic_story_counts_and_cross_edition_same_day_dedupe(tmp_path: Path) -> None:
    assert resolve_edition("ai_tech").title == "AI & Tech Pulse"
    assert resolve_edition("ocean").title == "Deep Blue Dispatch"
    assert resolve_edition("wallet_scam").title == "Wallet & Scam Alert"
    assert resolve_edition("wildlife").title == "Wildlife Watch"
    assert resolve_edition("weird_science").title == "Weird Science"
    assert resolve_edition("space").title == "Space News"
    # Legacy aliases still resolve cleanly
    assert resolve_edition("morning").id == "ai_tech"
    assert resolve_edition("afternoon").id == "wallet_scam"
    assert resolve_edition("evening").id == "space"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 2, 30, tzinfo=UTC)).id == "ai_tech"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 6, 0, tzinfo=UTC)).id == "ocean"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 9, 0, tzinfo=UTC)).id == "wallet_scam"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 12, 0, tzinfo=UTC)).id == "wildlife"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 15, 0, tzinfo=UTC)).id == "weird_science"
    assert resolve_edition("auto", now_utc=datetime(2026, 11, 29, 17, 30, tzinfo=UTC)).id == "space"

    # Dynamic story scaling, tempo & word budgets
    assert edition_word_budget(EDITIONS["space"], 4) == (148, 178)
    assert edition_word_budget(EDITIONS["space"], 5) == (156, 188)
    assert "4 jaw-dropping" in edition_hook_for_count(EDITIONS["space"], 4)
    assert "5 jaw-dropping" in edition_hook_for_count(EDITIONS["space"], 5)
    assert EDITIONS["ai_tech"].tts_rate == "+12%"
    assert EDITIONS["wallet_scam"].tts_rate == "+14%"

    now = datetime.now(UTC)
    high_impact_pool = [
        NewsStory(f"s_{i}", f"Major international treaty signed in nation {i}", [SourceRef("BBC", f"https://bbc.co.uk/{i}")], now, "Global summit concludes.", rank_score=14.0 - i * 0.2, region="EUROPE", countries=["ES"])
        for i in range(5)
    ]
    assert _resolve_target_story_count("auto", EDITIONS["ai_tech"], high_impact_pool) == 3
    assert _resolve_target_story_count("auto", EDITIONS["wallet_scam"], high_impact_pool) == 3
    assert _resolve_target_story_count("auto", EDITIONS["space"], high_impact_pool) == 4
    assert _resolve_target_story_count("auto", EDITIONS["space"], high_impact_pool[:4]) == 4
    assert _resolve_target_story_count("4", EDITIONS["ai_tech"], high_impact_pool) == 4

    hist = PublishedHistoryStore(tmp_path / "published_history.json")
    hist.record_edition_stories(
        channel_id="global",
        edition="morning",
        date_ist="2026-11-29",
        stories=[{
            "story_id": "s_morning_1",
            "headline": "Pakistan deploys troops to Saudi Arabia",
            "summary": "Defense deployment announced after Houthi attacks in Riyadh.",
            "countries": ["PK", "SA"],
            "region": "MIDDLE EAST",
        }],
    )

    stories = [
        NewsStory("s_dup", "Pakistan sends troops to Saudi Arabia amid Houthi attacks", [SourceRef("BBC", "https://bbc.co.uk/1")], now, "Riyadh defense deployment.", rank_score=15.0, region="MIDDLE EAST", countries=["PK", "SA"]),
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


def test_generate_briefing_script_enforces_oceania_bilateral_and_5_stories(monkeypatch) -> None:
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
            countries=["PK", "SA"],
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
        NewsStory(
            id="s4",
            headline="Argentina's Milei threatens Falklands oil drilling firm",
            sources=[SourceRef("BBC World", "https://bbc.co.uk/4")],
            published_at=now,
            summary="Buenos Aires warns offshore developers near the disputed islands.",
            full_text="Argentina threatened legal penalties over offshore Falklands drilling.",
            region="AMERICAS",
            countries=["AR", "GB"],
        ),
    ]

    def fake_llm(prompt: str, model: str = "gemini-3.5-flash-lite") -> dict:
        return {
            "hook_text": "According to NPR, four big events happened today.",
            "stories": [
                {
                    "story_id": "s1",
                    "region_tag": "MIDDLE EAST",
                    "short_headline": "Pakistan Troops Deploy To Saudi Arabia",
                    "data_callout": "TROOPS DEPLOYED",
                    "visual_entities": ["Riyadh", "Saudi Arabia"],
                    "visual_prompt_or_map_focus": "Riyadh Saudi Arabia",
                    "tone": "serious",
                    "narration_text": "Pakistan is sending troops to Saudi Arabia to reinforce defenses after Houthi attacks, tightening Gulf security.",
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
                    "narration_text": "Canberra officials finalized a landmark regional energy pact with Pacific neighbors, accelerating clean power across Oceania.",
                },
                {
                    "story_id": "s3",
                    "region_tag": "EUROPE",
                    "short_headline": "Spain Votes In Decisive National Election",
                    "data_callout": "68% TURNOUT",
                    "visual_entities": ["Madrid", "Cortes Generales"],
                    "visual_prompt_or_map_focus": "Madrid parliament",
                    "tone": "alert",
                    "narration_text": "Voters in Madrid headed to the polls in a high-stakes national election set to shape EU fiscal policy.",
                },
                {
                    "story_id": "s4",
                    "region_tag": "AMERICAS",
                    "short_headline": "Argentina Warns Falklands Oil Drilling Firm",
                    "data_callout": "FALKLANDS CLASH",
                    "visual_entities": ["Javier Milei", "Buenos Aires"],
                    "visual_prompt_or_map_focus": "Javier Milei Argentina",
                    "tone": "serious",
                    "narration_text": "Argentina's Javier Milei warned offshore drillers near the Falklands, reigniting diplomatic tensions with Britain.",
                },
            ],
            "signoff_text": "ignored",
        }

    monkeypatch.setattr(writer, "_call_gemini_json", fake_llm)
    briefing = writer.generate_briefing_script(
        stories, _global_channel(), edition=EDITIONS["space"], target_stories=4
    )

    assert briefing.edition == "evening"
    assert len(briefing.stories) == 4
    assert not briefing.hook_text.lower().startswith("according to")
    assert briefing.stories[0].data_callout != "TROOPS DEPLOYED"
    assert briefing.stories[0].region_tag == "MIDDLE EAST"
    assert briefing.stories[0].countries == ["PK", "SA"]
    assert briefing.stories[1].region_tag == "OCEANIA"
    assert "Australia" in briefing.stories[1].narration_text.split(".")[0]
    assert "Spain" in briefing.stories[2].narration_text.split(".")[0]
    assert briefing.stories[3].countries == ["AR", "GB"]
    assert briefing.signoff_text == EDITIONS["space"].signoff_text


def test_verified_imagery_gate_share_card_filter_and_studio_maps(tmp_path: Path) -> None:
    # Branded publisher social share cards MUST be rejected by URL filter
    guardian_share_card = (
        "https://i.guim.co.uk/img/media/abc/0_0_2000_1200/master/2000.jpg"
        "?width=1200&height=630&overlay-align=bottom%2Cleft&overlay-width=100p&overlay-base64=abc"
    )
    guardian_clean_photo = (
        "https://i.guim.co.uk/img/media/abc/0_0_2000_1200/master/2000.jpg?width=1200&quality=85"
    )
    assert _REJECTED_URL_RE.search(guardian_share_card) is not None
    assert _REJECTED_URL_RE.search(guardian_clean_photo) is None

    # BBC RSS 240px thumbnails upgrade cleanly to crisp 1024px HD wire photos
    assert (
        _upgrade_wire_photo_url("https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/1234/live/photo.jpg")
        == "https://ichef.bbci.co.uk/ace/standard/1024/cpsprodpb/1234/live/photo.jpg"
    )

    # Schema.org JSON-LD and <picture><source srcset> hero photos are extracted ahead of og:image
    sample_html = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"NewsArticle","image":{"url":"https://ichef.bbci.co.uk/news/240/cpsprodpb/hero.jpg","width":1024}}'
        "</script></head><body><article><picture>"
        '<source srcset="https://cdn.example.com/small.jpg 400w, https://cdn.example.com/lead.jpg 1200w">'
        "</picture></article></body></html>"
    )
    extracted = _extract_article_main_images(sample_html, "https://bbc.co.uk/news/1", "BBC World", "Lead photo")
    extracted_urls = [c.url for c in extracted]
    assert "https://ichef.bbci.co.uk/news/1024/cpsprodpb/hero.jpg" in extracted_urls
    assert "https://cdn.example.com/lead.jpg" in extracted_urls

    # Solid flat logo banner MUST be rejected by anti-logo entropy gate
    logo_im = Image.new("RGB", (1000, 560), (20, 40, 120))
    is_logo, _reason = _is_likely_logo_or_flat_graphic(logo_im)
    assert is_logo is True

    # Textured photo passes anti-logo entropy gate AND caption mentioning "cultural icon" is NOT falsely rejected
    photo_p = _make_textured_photo(tmp_path / "real_photo.jpg")
    with Image.open(photo_p) as im:
        is_logo2, _ = _is_likely_logo_or_flat_graphic(im)
        assert is_logo2 is False
    ok_rel, is_logo_rel, _ = verify_image_relevance(
        photo_p,
        tier=1,
        headline="Music icon remembered globally",
        countries=["US"],
        entities=["Mike Love"],
        alt_text="American cultural icon on stage",
        source_url="https://ichef.bbci.co.uk/news/1024/cpsprodpb/stage.jpg",
        use_vision_gate=False,
    )
    assert ok_rel is True
    assert is_logo_rel is False

    # Studio newsroom backdrop renders cleanly without crashing
    studio_bg = render_newsroom_studio_backdrop(
        primary_hex="#DC2626",
        secondary_hex="#1E3A8A",
        out_path=tmp_path / "studio_bg.jpg",
        highlight_iso2s=["PK", "SA", "AR", "GB"],
    )
    assert studio_bg.exists()
    with Image.open(studio_bg) as sbg:
        assert sbg.size == (1080, 1920)

    # Safe fallback uses real Natural Earth vector map, never unverified photos
    vis = source_verified_story_visual(
        headline="Pakistan troops deploy to Saudi Arabia",
        countries=["PK", "SA"],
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
    for iso in ("SA", "PK", "AU", "ES", "AR", "GB", "US", "JP", "IN", "GLOBAL"):
        flag = render_flag_icon(iso, width=44, height=30)
        assert flag.size == (44, 30)


def test_sanitize_for_tts_pronunciation_and_single_voice_lock(tmp_path: Path, monkeypatch) -> None:
    raw = "Javier Milei, Kyiv, and NATO discussed a $1.7B EU pact on News246."
    clean = sanitize_for_tts(raw, language="en")
    assert "Hah-vee-air Mee-lay" in clean
    assert "Keev" in clean
    assert "Nay-toe" in clean
    assert "1.7 billion dollars" in clean
    assert "E U" in clean
    assert "News two-four-six" in clean

    # Verify hard single-voice lock: if primary fails mid-briefing, ALL segments re-render in fallback voice (zero mixing!)
    calls: list[tuple[str, str]] = []

    def fake_seg(
        display_text: str,
        voice: str,
        out_wav: Path,
        *,
        language: str = "en",
        rate: str = "+6%",
        max_silence_sec: float = 0.25,
        max_retries: int = 4,
    ) -> tuple[Path, float, list[WordTiming]]:
        calls.append((out_wav.stem, voice))
        if voice == "en-US-AndrewNeural" and out_wav.stem == "seg_story_1":
            raise RuntimeError("Simulated mid-briefing edge-tts outage")
        wav_p, words = _make_synth_speech_wav(out_wav, 1.0, 220.0)
        return wav_p, 1.0, words

    monkeypatch.setattr(tts, "synthesize_briefing_segment", fake_seg)
    built, locked_voice = synthesize_briefing_segments_locked(
        [("hook", "Intro"), ("story_0", "Story one"), ("story_1", "Story two"), ("signoff", "Outro")],
        primary_voice="en-US-AndrewNeural",
        fallback_voice="en-GB-RyanNeural",
        work_dir=tmp_path / "locked_tts",
    )
    assert locked_voice == "en-GB-RyanNeural"
    assert len(built) == 4
    # Final 4 calls must ALL be the single locked fallback voice
    assert [v for _, v in calls[-4:]] == ["en-GB-RyanNeural"] * 4


def test_compose_prime_time_studio_4_story_with_canine_anchor_and_all_qa_gates(tmp_path: Path) -> None:
    edition = EDITIONS["space"]
    briefing = BriefingScript(
        edition="evening",
        hook_text="Pakistan troops bolster Riyadh, Milei warns Falklands oil drillers, and Australia seals a $2.4B Pacific grid deal—here's Prime Time.",
        stories=[
            BriefingStory(
                story_id="st_me",
                region_tag="MIDDLE EAST",
                countries=["PK", "SA"],
                accent_color=REGION_COLORS["MIDDLE EAST"],
                short_headline="Pakistan Troops Deploy To Saudi Arabia",
                data_callout="MAKKAH PACT",
                source_badge="Source: NPR / France 24",
                visual_prompt_or_map_focus="Riyadh",
                visual_entities=["Riyadh", "Saudi Arabia"],
                tone="serious",
                narration_text="Pakistan is deploying troops to Saudi Arabia after Houthi attacks, deepening Gulf security ties.",
                sources=[SourceItem(name="NPR World", url="https://npr.org/1")],
            ),
            BriefingStory(
                story_id="st_am",
                region_tag="AMERICAS",
                countries=["AR", "GB"],
                accent_color=REGION_COLORS["AMERICAS"],
                short_headline="Argentina Warns Falklands Drilling Firm",
                data_callout="$1.7B OIL CLASH",
                source_badge="Source: BBC World",
                visual_prompt_or_map_focus="Buenos Aires",
                visual_entities=["Javier Milei", "Falkland Islands"],
                tone="serious",
                narration_text="Argentina's Javier Milei warned offshore oil drillers near the Falklands, reigniting tensions with Britain.",
                sources=[SourceItem(name="BBC World", url="https://bbc.co.uk/2")],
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
                narration_text="In Australia, leaders signed a multi-billion Pacific clean energy pact in Canberra to speed regional transition.",
                sources=[SourceItem(name="The Guardian", url="https://theguardian.com/3")],
            ),
            BriefingStory(
                story_id="st_eu",
                region_tag="EUROPE",
                countries=["ES"],
                accent_color=REGION_COLORS["EUROPE"],
                short_headline="Spain Votes In Decisive National Election",
                data_callout="68% TURNOUT",
                source_badge="Source: Al Jazeera",
                visual_prompt_or_map_focus="Madrid",
                visual_entities=["Madrid", "Spain"],
                tone="alert",
                narration_text="In Spain, voters turned out across Madrid for a decisive national election shaping European Union fiscal policy.",
                sources=[SourceItem(name="Al Jazeera", url="https://aljazeera.com/4")],
            ),
        ],
        signoff_text=edition.signoff_text,
    )

    # 2 verified editorial photos + 2 verified Natural Earth country map visuals
    photo_1 = _make_textured_photo(tmp_path / "story0_wire.jpg")
    photo_2 = _make_textured_photo(tmp_path / "story1_wire.jpg", size=(960, 540))
    story_visuals = [
        VerifiedStoryVisual(
            status="verified_tier1",
            backdrop_map_path=render_country_backdrop_map(["PK", "SA"], REGION_COLORS["MIDDLE EAST"], tmp_path / "b0.jpg"),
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
            status="verified_tier1",
            backdrop_map_path=render_country_backdrop_map(["AR", "GB"], REGION_COLORS["AMERICAS"], tmp_path / "b1.jpg"),
            viewport_path=photo_2,
            attribution="Photo: BBC World",
            source_url="https://bbc.co.uk/img.jpg",
            width=960,
            height=540,
            relevance_verified=True,
            is_logo_or_graphic=False,
            verification_reason="tier1 verified wire photo",
        ),
        VerifiedStoryVisual(
            status="verified_map",
            backdrop_map_path=render_country_backdrop_map(["AU"], REGION_COLORS["OCEANIA"], tmp_path / "b2.jpg"),
            viewport_path=render_country_viewport_map(["AU"], REGION_COLORS["OCEANIA"], tmp_path / "v2.jpg"),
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
            backdrop_map_path=render_country_backdrop_map(["ES"], REGION_COLORS["EUROPE"], tmp_path / "b3.jpg"),
            viewport_path=render_country_viewport_map(["ES"], REGION_COLORS["EUROPE"], tmp_path / "v3.jpg"),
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
        _make_synth_speech_wav(tmp_path / "s0.wav", 1.6, 220.0),
        _make_synth_speech_wav(tmp_path / "s1.wav", 2.4, 260.0),
        _make_synth_speech_wav(tmp_path / "s2.wav", 2.4, 285.0),
        _make_synth_speech_wav(tmp_path / "s3.wav", 2.4, 310.0),
        _make_synth_speech_wav(tmp_path / "s4.wav", 2.4, 340.0),
        _make_synth_speech_wav(tmp_path / "s5.wav", 1.6, 240.0),
    ]
    master_wav, seg_bounds, word_timings, audio_dur = build_broadcast_audio_mix(
        segment_wavs=seg_wavs,
        out_wav=tmp_path / "master.wav",
    )
    assert master_wav.exists()
    assert master_wav.with_suffix(".music.wav").exists()
    assert len(seg_bounds) == 6
    assert audio_dur > 13.0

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
        locked_voice_id="en-US-AndrewNeural",
        narration_rate="+12%",
        out_mp4=tmp_path / "prime_time_4story.mp4",
        work_dir=tmp_path / "work",
        date_label="NOV 29 • 4 STORIES",
    )
    assert out_mp4.exists()
    assert manifest["layout_mode"] == "broadcast_newsroom_studio_v2"
    assert manifest["locked_voice_id"] == "en-US-AndrewNeural"

    # Positive QA check: ALL 14 gates (P0-P4) MUST PASS!
    hist = PublishedHistoryStore(tmp_path / "hist.json")
    report = validate_briefing_export(
        briefing=briefing,
        layout_manifest=manifest,
        video_path=out_mp4,
        min_duration_sec=10.0,
        max_duration_sec=28.0,
        max_static_sec=4.0,
        min_stories=4,
        history_store=hist,
        channel_id="global",
        date_ist="2026-11-29",
    )
    assert report.passed, report.format_summary()
    assert report.metrics["story_count"] == 4
    assert report.metrics["locked_voice_id"] == "en-US-AndrewNeural"
    assert report.metrics["overlapping_caption_pairs"] == 0
    assert report.metrics["music_rel_dialogue_db"] >= -26.0
    assert report.metrics["max_internal_silence_sec"] <= 0.30
    assert report.metrics["max_transition_silence_sec"] <= 0.45
    assert report.metrics["mascot_unique_visemes"] >= 3
    assert report.metrics["mascot_roi_mean_diff"] >= 0.40
    assert report.metrics["happy_viseme_on_serious_frames"] == 0
    assert report.metrics["serious_composed_frames"] > 0
    assert report.metrics["breathing_enabled"] is True
    assert report.metrics["head_tilt_deg_max"] > 0.0
    assert report.metrics["unified_body_rig"] is True
    assert report.metrics["desk_brand_preserved"] is True
    assert manifest["mascot"]["speech_gated_on_dry_vocals"] is True
    assert manifest["mascot"]["silent_frames"] > 0
    assert manifest["mascot"]["silent_mouth_open_frames"] == 0
    assert "matched_6_sprite_canine_viseme" in report.metrics["mascot_animation_method"]
    assert any(el["role"] == "trust_ticker" for el in manifest["segments"][1]["elements"])
    assert len(manifest["segments"][0]["visual_beats"]) >= 3
    for s_idx in range(4):
        s_beats = report.metrics["story_visual_beats"][f"story_{s_idx}"]
        assert len(s_beats) == 2
        assert all(b["duration_sec"] <= 8.0 for b in s_beats)

    # Negative QA 1: Wrong country continent (AU -> ASIA) MUST FAIL
    bad_geo_briefing = briefing.model_copy(deep=True)
    bad_geo_briefing.stories[2].region_tag = "ASIA"
    rep_geo = validate_briefing_export(
        briefing=bad_geo_briefing, layout_manifest=manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_geo.passed
    assert any("country_region_accuracy" in f for f in rep_geo.failures)

    # Negative QA 2: Unverified / logo / low-res image MUST FAIL
    bad_img_manifest = copy.deepcopy(manifest)
    bad_img_manifest["story_visual_audits"][0]["width"] = 400
    bad_img_manifest["story_visual_audits"][0]["is_logo_or_graphic"] = True
    rep_img = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_img_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_img.passed
    assert any("verified_event_imagery" in f for f in rep_img.failures)

    # Negative QA 3: Lower-right breach (> LOWER_SAFE_RIGHT) & overlapping anchor face MUST FAIL
    bad_overlap = copy.deepcopy(manifest)
    for el in bad_overlap["segments"][1]["elements"]:
        if el["role"] == "caption_zone":
            el["bbox"] = [440, 1280, LOWER_SAFE_RIGHT + 40, SAFE_BOTTOM + 20]
    rep_ov = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_overlap, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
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
        min_duration_sec=10.0,
        max_duration_sec=28.0,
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
        "text": "4 STORIES • 60 SECONDS",
        "source_text": "4 STORIES • 60 SECONDS",
        "bbox": [SAFE_LEFT + 20, SAFE_TOP + 20, 400, 290],
    })
    rep_claim = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_claim, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_claim.passed
    assert any("text_integrity_and_debug_clean" in f for f in rep_claim.failures)

    # Negative QA 7: Mixed TTS voices MUST FAIL single_locked_voice
    bad_voice = copy.deepcopy(manifest)
    bad_voice["locked_voice_id"] = "en-US-AndrewNeural,en-GB-RyanNeural"
    rep_voice = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_voice, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_voice.passed
    assert any("single_locked_voice" in f for f in rep_voice.failures)

    # Negative QA 8: Mouth opening during non-speaking music/pauses MUST FAIL mascot_animation_live
    bad_silent_mouth = copy.deepcopy(manifest)
    bad_silent_mouth["mascot"]["silent_mouth_open_frames"] = 12
    rep_silent = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_silent_mouth, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_silent.passed
    assert any("mascot_animation_live" in f for f in rep_silent.failures)

    # Negative QA 9 (Phase 4 #1): Overlapping ASS captions MUST FAIL no_overlapping_captions
    bad_ass = tmp_path / "overlapping.ass"
    bad_ass.write_text(
        "[Events]\n"
        "Dialogue: 0,0:00:48.00,0:00:48.50,Kinetic,,0,0,0,,Dispatch.\n"
        "Dialogue: 0,0:00:48.30,0:00:49.00,Kinetic,,0,0,0,,Catch Afternoon Bites next.\n",
        encoding="utf-8",
    )
    bad_cap_manifest = copy.deepcopy(manifest)
    bad_cap_manifest["ass_captions"]["path"] = str(bad_ass)
    rep_cap = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_cap_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_cap.passed
    assert any("no_overlapping_captions" in f for f in rep_cap.failures)

    # Negative QA 10 (Phase 4 #2): Leaked internal string 'Verified Wire & Commons' MUST FAIL text_integrity_and_debug_clean
    bad_dev_manifest = copy.deepcopy(manifest)
    bad_dev_manifest["segments"][0]["elements"].append({
        "role": "photo_credit",
        "text": "Photos: Verified Wire & Commons",
        "source_text": "Photos: Verified Wire & Commons",
        "bbox": [650, 780, 1016, 808],
    })
    rep_dev = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_dev_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_dev.passed
    assert any("text_integrity_and_debug_clean" in f for f in rep_dev.failures)

    # Negative QA 11 (Phase 1 #3 / Phase 3 #8): Sleepy hook, generic callout, or vague filler MUST FAIL
    bad_copy_briefing = briefing.model_copy(deep=True)
    bad_copy_briefing.hook_text = "Morning Dispatch—three overnight shifts shaping the world today."
    bad_copy_briefing.stories[0].data_callout = "TROOPS DEPLOYED"
    bad_copy_briefing.stories[1].narration_text = "Officials discussed sensitive technology timetables behind closed doors."
    rep_copy = validate_briefing_export(
        briefing=bad_copy_briefing, layout_manifest=manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_copy.passed
    assert any("text_integrity_and_debug_clean" in f for f in rep_copy.failures)

    # Negative QA 12 (Phase 4 #3 & #4): Excess silence or inaudible music bed (<-26 dB) MUST FAIL audio_pacing_and_music_bed
    bad_audio_manifest = copy.deepcopy(manifest)
    bad_audio_manifest["audio_metrics"]["max_internal_silence_sec"] = 0.42
    bad_audio_manifest["audio_metrics"]["music_rel_dialogue_db"] = -31.5
    rep_aud = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_audio_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_aud.passed
    assert any("audio_pacing_and_music_bed" in f for f in rep_aud.failures)

    # Negative QA 13 (Phase 4 #5): Story monitor stuck on single beat > 8.0s MUST FAIL two_beat_story_visuals
    bad_beats_manifest = copy.deepcopy(manifest)
    bad_beats_manifest["segments"][1]["visual_beats"] = [
        {"beat": 1, "kind": "verified_photo", "duration_sec": 11.4}
    ]
    rep_beats = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_beats_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_beats.passed
    assert any("two_beat_story_visuals" in f for f in rep_beats.failures)

    # Negative QA 14 (Phase 4 #6): Happy/tongue-out visemes on tone='serious' story MUST FAIL canine_mood_and_branding_discipline
    bad_mood_manifest = copy.deepcopy(manifest)
    bad_mood_manifest["mascot"]["happy_viseme_on_serious_frames"] = 18
    rep_mood = validate_briefing_export(
        briefing=briefing, layout_manifest=bad_mood_manifest, video_path=out_mp4, min_duration_sec=10.0, max_duration_sec=28.0
    )
    assert not rep_mood.passed
    assert any("canine_mood_and_branding_discipline" in f for f in rep_mood.failures)


def test_canine_alignment_fur_preservation_and_stationary_studio_ui(tmp_path: Path) -> None:
    """Verify ECC sprite alignment (no sign inversion), tan Shiba fur untouched on serious mode, and stationary studio UI lines."""
    import cv2
    import numpy as np

    from src.geo.map_renderer import render_newsroom_studio_backdrop
    from src.render.mascot_anchor import (
        ANCHOR_H,
        ANCHOR_W,
        _align_sprite_to_base,
        _suppress_pink_tongue_photoreal,
        render_studio_anchor_desk,
    )
    from src.voice.tts import WordTiming

    # 1. Subpixel ECC sprite alignment MUST recover a known (+6, +4) pixel shift instead of doubling it
    base = np.full((ANCHOR_H, ANCHOR_W, 3), 24, dtype=np.uint8)
    cv2.rectangle(base, (440, 220), (520, 290), (220, 190, 140), 4)
    cv2.rectangle(base, (560, 220), (640, 290), (220, 190, 140), 4)
    cv2.line(base, (520, 255), (560, 255), (255, 255, 255), 3)
    cv2.circle(base, (540, 315), 14, (10, 10, 10), -1)

    shifted = np.roll(np.roll(base, 6, axis=1), 4, axis=0)
    aligned = _align_sprite_to_base(base, shifted)
    err_before = float(np.mean(np.abs(base[210:330, 430:650].astype(np.float32) - shifted[210:330, 430:650].astype(np.float32))))
    err_after = float(np.mean(np.abs(base[210:330, 430:650].astype(np.float32) - aligned[210:330, 430:650].astype(np.float32))))
    assert err_after < err_before * 0.15

    # 2. Pink-tongue suppressor MUST leave golden-tan Shiba fur untouched while softening bright pink tongue pixels
    synth = np.full((ANCHOR_H, ANCHOR_W, 3), 30, dtype=np.uint8)
    # Golden/tan Shiba muzzle fur inside cavity_roi
    synth[360:400, 510:560] = (215, 160, 105)
    # Bright pink canine tongue inside cavity_roi
    synth[400:420, 520:555] = (232, 116, 138)
    out = _suppress_pink_tongue_photoreal(synth)
    assert np.array_equal(out[365:395, 515:555], synth[365:395, 515:555])
    assert float(np.mean(out[404:416, 524:550, 0])) < 140.0

    # 3. Studio UI lines around the anchor (vertical LED bars + horizontal glow line) MUST stay stationary across frames!
    backdrop = render_newsroom_studio_backdrop(
        primary_hex="#2563EB",
        secondary_hex="#F59E0B",
        out_path=tmp_path / "studio_bg.jpg",
    )
    wav, _ = _make_synth_speech_wav(tmp_path / "speech.wav", 1.8, 250.0)
    words = [WordTiming(text="Breaking", start_sec=0.2, end_sec=0.7), WordTiming(text="world", start_sec=0.9, end_sec=1.5)]
    desk_mp4, tele = render_studio_anchor_desk(
        audio_wav=wav,
        studio_backdrop_path=backdrop,
        total_dur=1.8,
        segment_bounds=[(0.0, 0.9), (0.9, 1.8)],
        segment_moods=["serious", "alert"],
        segment_accents=["#2563EB", "#DC2626"],
        word_timings=words,
        out_mp4=tmp_path / "desk.mp4",
    )
    assert tele["stationary_studio_bg"] is True
    assert tele["desk_brand_preserved"] is True

    cap = cv2.VideoCapture(str(desk_mp4))
    frames = []
    try:
        for fi in (4, 24, 42):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            assert ok
            frames.append(fr.astype(np.float32))
    finally:
        cap.release()

    # Left vertical LED bar (x=0..180, y=0..480), right vertical LED bar (x=900..1080), & top horizontal glow bar (y=20..44)
    for f_other in frames[1:]:
        left_diff = float(np.mean(np.abs(frames[0][:480, :180] - f_other[:480, :180])))
        right_diff = float(np.mean(np.abs(frames[0][:480, 900:] - f_other[:480, 900:])))
        horiz_diff = float(np.mean(np.abs(frames[0][20:44, :] - f_other[20:44, :])))
        assert left_diff < 1.2, f"Left studio UI lines moved (diff={left_diff})"
        assert right_diff < 1.2, f"Right studio UI lines moved (diff={right_diff})"
        assert horiz_diff < 1.2, f"Horizontal studio glow bar moved (diff={horiz_diff})"

    # Right & left upper desk/props above desk_split_y=567 MUST stay intact (no chopped horizontal shelf!) & stationary
    split_y = int(ANCHOR_H * 0.70)
    right_seam = float(np.mean(np.abs(frames[1][split_y - 3 : split_y, 720:1040] - frames[1][split_y : split_y + 3, 720:1040])))
    right_props_motion = float(np.mean(np.abs(frames[0][400:split_y, 740:1040] - frames[2][400:split_y, 740:1040])))
    assert right_seam < 18.0, f"Right side chopped across desk_split_y (seam_diff={right_seam})"
    assert right_props_motion < 1.2, f"Right side desk/props wobbled (diff={right_props_motion})"

