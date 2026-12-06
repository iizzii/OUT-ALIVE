"""Unit tests for pre/post-publish algorithmic viral optimization & cover generation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from src.editions import EDITIONS
from src.geo.countries import REGION_COLORS
from src.news.fetcher import NewsStory, SourceRef
from src.publish.viral_optimizer import (
    build_briefing_viral_package,
    build_viral_package,
    rank_stories_for_virality,
    render_viral_cover_image,
    score_viral_title,
)
from src.script.writer import BriefingScript, BriefingStory, SourceItem


def test_build_viral_package_bounds_and_engagement() -> None:
    pkg = build_viral_package(
        headline="Global summit reaches historic clean energy agreement",
        summary="Leaders from 40 nations signed a binding grid pact today.",
        source_name="BBC World",
        source_url="https://bbc.co.uk/news/1",
        image_credit="Wikimedia Commons (CC BY)",
        hashtags=["#WorldNews", "#GlobalNews", "#News246", "#Shorts"],
        keywords=["clean energy", "summit"],
    )
    assert len(pkg.yt_title) <= 60
    assert "BBC World" in pkg.yt_description
    assert "What's your take" in pkg.ig_caption
    assert "https://bbc.co.uk/news/1" in pkg.ig_first_comment
    assert "clean energy" in pkg.yt_tags


def test_rank_stories_for_virality_and_ab_title_scoring(tmp_path: Path) -> None:
    now = datetime.now(UTC)
    mild_story = NewsStory(
        id="mild",
        headline="Regional cultural museum opens new wing in Lisbon",
        sources=[SourceRef("Local Wire", "https://example.com/mild")],
        published_at=now,
        summary="Visitors tour restored exhibits.",
        rank_score=8.0,
        region="EUROPE",
        countries=["PT"],
    )
    explosive_story = NewsStory(
        id="hot",
        headline="Saudi ports hit by 1,000+ drone strikes as oil prices surge 8%",
        sources=[
            SourceRef("BBC World", "https://bbc.co.uk/hot"),
            SourceRef("Reuters", "https://reuters.com/hot"),
        ],
        published_at=now,
        summary="Global energy shipping routes face immediate crisis after overnight attacks.",
        rank_score=11.0,
        region="MIDDLE EAST",
        countries=["SA", "YE"],
    )
    tech_story = NewsStory(
        id="tech",
        headline="US lawmakers grill Nvidia over $2.4B China AI chip exports",
        sources=[SourceRef("NPR World", "https://npr.org/tech")],
        published_at=now,
        summary="Semiconductor export bans tighten across global supply chains.",
        rank_score=10.5,
        region="AMERICAS",
        countries=["US", "CN"],
    )

    ordered = rank_stories_for_virality([mild_story, explosive_story, tech_story])
    assert ordered[0].id == "hot"  # Slot 1 MUST be the highest viral thumb-stop story!
    assert ordered[-1].id == "tech"  # Strong debate closer placed last!

    briefing = BriefingScript(
        edition="morning",
        hook_text="Saudi ports take drone strikes, Nvidia faces $2.4B AI chip grilling, and Estonia seals its Russian border—here's Morning Dispatch.",
        stories=[
            BriefingStory(
                story_id="hot",
                region_tag="MIDDLE EAST",
                countries=["SA", "YE"],
                accent_color=REGION_COLORS["MIDDLE EAST"],
                short_headline="Saudi Ports Hit by Drone Strikes",
                data_callout="JEDDAH PORT ATTACK",
                source_badge="Source: BBC / Reuters",
                visual_prompt_or_map_focus="Jeddah",
                visual_entities=["Jeddah", "Saudi Arabia"],
                tone="serious",
                narration_text="Saudi ports in Jeddah faced overnight drone strikes, disrupting Red Sea oil shipments.",
                sources=[
                    SourceItem(name="BBC World", url="https://bbc.co.uk/hot"),
                    SourceItem(name="Reuters", url="https://reuters.com/hot"),
                ],
            ),
            BriefingStory(
                story_id="eu",
                region_tag="EUROPE",
                countries=["EE", "RU"],
                accent_color=REGION_COLORS["EUROPE"],
                short_headline="Estonia Shuts Russian Border Crossings",
                data_callout="6-MONTH BORDER SHUT",
                source_badge="Source: France 24",
                visual_prompt_or_map_focus="Narva",
                visual_entities=["Estonia", "Russia"],
                tone="serious",
                narration_text="Estonia closed key border crossings with Russia for six months over security risks.",
                sources=[SourceItem(name="France 24", url="https://france24.com/eu")],
            ),
            BriefingStory(
                story_id="tech",
                region_tag="AMERICAS",
                countries=["US", "CN"],
                accent_color=REGION_COLORS["AMERICAS"],
                short_headline="US Grills Nvidia on China AI Chips",
                data_callout="$2.4B CHIP PROBE",
                source_badge="Source: NPR World",
                visual_prompt_or_map_focus="Washington",
                visual_entities=["Nvidia", "China"],
                tone="alert",
                narration_text="US lawmakers questioned Nvidia executives over $2.4 billion in China AI chip shipments.",
                sources=[SourceItem(name="NPR World", url="https://npr.org/tech")],
            ),
        ],
        signoff_text=EDITIONS["ai_tech"].signoff_text,
    )

    good_score = score_viral_title("Saudi Ports Hit by Drone Strikes + 2 Global Shifts", briefing.stories)
    spam_score = score_viral_title("SHOCKING!! YOU WON'T BELIEVE WHAT HAPPENED TODAY!!!", briefing.stories)
    assert good_score > spam_score + 30.0

    pkg = build_briefing_viral_package(
        briefing=briefing,
        segment_bounds=[(0.0, 3.5), (3.5, 16.0), (16.0, 28.5), (28.5, 41.0), (41.0, 44.5)],
        edition=EDITIONS["ai_tech"],
        base_hashtags=["#WorldNews", "#GlobalNews", "#News246", "#fyp", "#viral"],
        audio_metrics={"music_rel_dialogue_db": -18.7, "max_internal_silence_sec": 0.12},
        use_llm_titles=False,
    )
    assert len(pkg.yt_title) <= 68
    assert pkg.virality_score >= 85
    assert "0:03" in pkg.yt_description
    assert "https://bbc.co.uk/hot" in pkg.yt_description
    assert "https://reuters.com/hot" in pkg.yt_first_comment
    assert "1 (Jeddah Port Attack)" in pkg.debate_question
    assert "Save this 44s brief" in pkg.ig_caption
    assert "#fyp" not in [h.lower() for h in pkg.ig_hashtags]
    assert "#viral" not in [h.lower() for h in pkg.ig_hashtags]
    assert "#Shorts" not in pkg.ig_hashtags

    lead_img = tmp_path / "lead.jpg"
    Image.new("RGB", (1280, 720), (24, 48, 86)).save(lead_img, format="JPEG")
    cover = render_viral_cover_image(
        lead_photo=lead_img,
        briefing=briefing,
        edition=EDITIONS["ai_tech"],
        out_jpg=tmp_path / "cover.jpg",
    )
    assert cover.exists()
    with Image.open(cover) as im:
        assert im.size == (1080, 1920)
