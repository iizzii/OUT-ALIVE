"""Unit tests for the NEWS246 single-story 9:16 Cyber, Scams & Tech Alerts pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.audio import WordTiming, build_synced_ass, chunk_words, locate_highlight_timestamp
from src.capture import OUT_CARD_H, OUT_CARD_W, capture_article_cards
from src.scraper import AlertStory, infer_company_domain
from src.script_gen import AlertScript, validate_and_repair_script


def _sample_story() -> AlertStory:
    return AlertStory(
        story_id="abc123456789",
        title="Google patches actively exploited Chrome zero-day vulnerability",
        url="https://example.invalid/chrome-zero-day",
        source_name="BleepingComputer",
        published_at="2026-12-07T10:00:00+00:00",
        summary=(
            "Google released an emergency Chrome update fixing a high-severity zero-day flaw "
            "actively exploited by attackers to hijack browser sessions."
        ),
        company_domain="google.com",
        rank_score=24.5,
        article_excerpt=(
            "Google released an emergency Chrome update fixing a high-severity zero-day flaw "
            "actively exploited by attackers to hijack browser sessions across Windows, macOS, and Linux."
        ),
    )


def test_infer_company_domain_identifies_major_brands() -> None:
    assert infer_company_domain("Apple rushes emergency iPhone update", "iOS flaw", "https://bleepingcomputer.com/a") == "apple.com"
    assert infer_company_domain("Fake PayPal invoice scam spreads", "phishing email", "https://thehackernews.com/b") == "paypal.com"


def test_script_qa_repairs_grammar_and_rejects_abstract_pixabay_queries() -> None:
    story = _sample_story()
    raw = AlertScript(
        hook="In United States, millions of Chrome users face an active browser hijack right now.",
        mechanism=(
            "Attackers use a newly uncovered Chrome zero-day flaw to execute silent code the moment you visit a rigged webpage. "
            "Once inside, the exploit steals active session cookies and saved login tokens without asking for a password, "
            "giving criminals instant access to personal email and banking accounts."
        ),
        action=(
            "Open Chrome settings, click About Chrome, and restart to install the emergency patch today. "
            "Follow NEWS246 for daily security alerts."
        ),
        lower_third_headline="This headline is definitely far too long for a forty two char lower third bar",
        highlight_phrase="actively exploited Chrome zero-day vulnerability",
        alert_badge="PATCH NOW",
        pixabay_queries=["cybersecurity", "regulation", "typing laptop", "economy"],
    )
    fixed = validate_and_repair_script(raw, story)
    assert "In the United States" in fixed.hook
    assert len(fixed.lower_third_headline) <= 42
    assert 65 <= fixed.word_count <= 110
    assert len(fixed.pixabay_queries) == 4
    assert len(fixed.key_takeaways) == 3
    assert all(len(t.split()) <= 5 for t in fixed.key_takeaways)
    for q in fixed.pixabay_queries:
        low = q.lower()
        assert "cybersecurity" not in low
        assert "regulation" not in low
        assert "economy" not in low
        assert len(q.split()) >= 2


def test_editorial_fallback_card_and_yellow_highlight_png(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import src.capture as cap

    story = _sample_story()
    monkeypatch.setattr(cap, "_capture_live_article_playwright", lambda _s: (None, None, "mock_blocked"))
    monkeypatch.setattr(cap, "fetch_company_logo", lambda _d, _p: None)

    bundle = capture_article_cards(story, "actively exploited Chrome zero-day", tmp_path)
    assert bundle.used_fallback_card is True
    assert bundle.base_card_png.exists()
    assert bundle.highlighted_card_png.exists()

    from PIL import Image

    with Image.open(bundle.base_card_png) as b_im, Image.open(bundle.highlighted_card_png) as h_im:
        assert b_im.size == (OUT_CARD_W, OUT_CARD_H)
        assert h_im.size == (OUT_CARD_W, OUT_CARD_H)
        assert b_im.tobytes() != h_im.tobytes()


def test_synced_ass_mobile_safe_zone_and_highlight_timestamp(tmp_path: Path) -> None:
    timings = [
        WordTiming("Watch", 0.0, 0.3),
        WordTiming("out", 0.3, 0.6),
        WordTiming("Chrome", 5.4, 5.8),
        WordTiming("zero-day", 5.8, 6.3),
        WordTiming("flaw", 6.3, 6.7),
        WordTiming("now.", 6.7, 7.0),
    ]
    ass_file = build_synced_ass(timings, tmp_path / "captions.ass")
    text = ass_file.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in text
    assert "PlayResY: 1920" in text
    assert ",110,110,470,1" in text
    assert "Dialogue: 0," in text
    assert locate_highlight_timestamp(timings, "Chrome zero-day flaw", hook_word_count=2) == 5.4


def test_caption_chunks_never_exceed_edge_safe_width() -> None:
    words = ["The", "UNAUTHENTICATED", "attacker", "exploits", "a", "VULNERABILITY", "in", "Exchange", "Server", "THREAT"]
    timings = [WordTiming(w, i * 0.4, i * 0.4 + 0.35) for i, w in enumerate(words)]
    for chunk in chunk_words(timings):
        chars = sum(len(x.text) for x in chunk) + len(chunk) - 1
        assert chars <= 17 or len(chunk) == 1
        if any(len(x.text) >= 10 for x in chunk):
            assert len(chunk) <= 2
