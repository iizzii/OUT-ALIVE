"""Unit tests for pre/post-publish viral optimization."""

from src.publish.viral_optimizer import build_viral_package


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
