"""Stage 3 acceptance test: script schema, high-risk guard, and verifier."""

from datetime import datetime, timezone

from src.config import ChannelConfig, ChannelSecretsConfig, RSSFeedConfig
from src.news.fetcher import NewsStory, SourceRef
from src.script import writer


def _dummy_channel(lang: str = "en") -> ChannelConfig:
    return ChannelConfig(
        id="global" if lang == "en" else "india",
        name="News246 Global" if lang == "en" else "News247 India",
        language=lang,
        focus="World news",
        anchor_name="nova" if lang == "en" else "simha",
        voice="en-US-AndrewNeural" if lang == "en" else "hi-IN-MadhurNeural",
        voice_fallback="en-GB-RyanNeural",
        accent_color="#3B82F6",
        category_id=25,
        posting_times_ist=["09:30"],
        secrets=ChannelSecretsConfig(
            client_id="YT_GLOBAL_CLIENT_ID",
            client_secret="YT_GLOBAL_CLIENT_SECRET",
            refresh_token="YT_GLOBAL_REFRESH_TOKEN",
        ),
        rss_feeds=[RSSFeedConfig(name="BBC World", url="https://feeds.bbci.co.uk/news/world/rss.xml")],
    )


def test_write_and_verify_skips_single_source_high_risk(monkeypatch) -> None:
    story = NewsStory(
        id="abc123",
        headline="Major market crash",
        sources=[SourceRef(name="BBC World", url="https://bbc.co.uk/1")],
        published_at=datetime.now(timezone.utc),
        summary="Markets fell.",
        full_text="Markets fell 5% today according to BBC World.",
    )

    def fake_llm(prompt: str, model: str = "gemini-2.5-flash") -> dict:
        return {
            "headline": "Major market crash",
            "spoken_script": "Markets fell sharply today according to BBC World. This is News246 Global.",
            "on_screen_keywords": ["markets"],
            "entities": [{"name": "BBC World", "type": "organization"}],
            "image_queries": ["stock market"],
            "sources": [{"name": "BBC World", "url": "https://bbc.co.uk/1"}],
            "risk_level": "high",
        }

    monkeypatch.setattr(writer, "_call_gemini_json", fake_llm)
    script, ver = writer.write_and_verify(story, _dummy_channel("en"))
    assert script is None
    assert ver is None


def test_write_and_verify_passes_supported(monkeypatch) -> None:
    story = NewsStory(
        id="def456",
        headline="New solar plant opens",
        sources=[SourceRef(name="BBC World", url="https://bbc.co.uk/2")],
        published_at=datetime.now(timezone.utc),
        summary="A solar plant opened.",
        full_text="A 500MW solar plant opened in Spain today according to BBC World.",
    )
    calls = {"n": 0}

    def fake_llm(prompt: str, model: str = "gemini-2.5-flash") -> dict:
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "headline": "New solar plant opens",
                "spoken_script": "A 500MW solar plant opened in Spain today according to BBC World. This is News246 Global.",
                "on_screen_keywords": ["solar", "Spain"],
                "entities": [{"name": "Spain", "type": "place"}],
                "image_queries": ["solar power plant"],
                "sources": [{"name": "BBC World", "url": "https://bbc.co.uk/2"}],
                "risk_level": "low",
            }
        return {"claims": [{"claim": "500MW solar plant opened in Spain", "status": "supported"}]}

    monkeypatch.setattr(writer, "_call_gemini_json", fake_llm)
    script, ver = writer.write_and_verify(story, _dummy_channel("en"))
    assert script is not None
    assert ver is not None and ver.all_supported


def test_call_gemini_json_failover_on_503_and_code_fences(monkeypatch) -> None:
    """When primary model returns 503 UNAVAILABLE, _call_gemini_json fails over to fallback model."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    attempted_models: list[str] = []

    class FakeModels:
        def generate_content(self, *, model: str, contents: str, config: object) -> object:
            attempted_models.append(model)
            if model == "gemini-3.8-flash":
                raise RuntimeError("503 UNAVAILABLE: high demand")
            return SimpleNamespace(text='```json\n{"ok": true, "model": "' + model + '"}\n```')

    fake_client = MagicMock()
    fake_client.models = FakeModels()
    fake_genai = MagicMock()
    fake_genai.Client.return_value = fake_client

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    monkeypatch.delenv("G_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY1", raising=False)
    monkeypatch.setattr(writer.time, "sleep", lambda _s: None)
    import google

    monkeypatch.setattr(google, "genai", fake_genai, raising=False)
    import sys

    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", MagicMock())

    writer._DEGRADED_MODELS.clear()
    out = writer._call_gemini_json("hello", model="gemini-3.8-flash")
    assert out["ok"] is True
    assert out["model"] == "gemini-3.5-flash-lite"
    assert attempted_models.count("gemini-3.8-flash") == 2
    assert "gemini-3.8-flash" in writer._DEGRADED_MODELS
    writer._DEGRADED_MODELS.clear()


def test_run_daily_ist_schedule_guard(tmp_path) -> None:
    """Schedule guard matches IST posting window and enforces shorts_per_day cap."""
    from datetime import UTC

    from src.run_daily import _is_due_for_schedule
    from src.state.store import ChannelState

    ch = _dummy_channel("en")  # posting_times_ist=["09:30"], shorts_per_day=3
    st = ChannelState("global", state_dir=tmp_path)

    # 04:05 UTC == 09:35 IST -> within +/-20m of 09:30 IST
    due, reason = _is_due_for_schedule(ch, st, now_utc=datetime(2026, 11, 29, 4, 5, tzinfo=UTC))
    assert due is True
    assert "09:30" in reason

    # 07:00 UTC == 12:30 IST -> outside window
    due2, _ = _is_due_for_schedule(ch, st, now_utc=datetime(2026, 11, 29, 7, 0, tzinfo=UTC))
    assert due2 is False

    # Already published 10 min ago -> cooldown blocks
    st.data["stories"].append({"published_at": "2026-11-29T03:55:00+00:00"})
    due3, reason3 = _is_due_for_schedule(ch, st, now_utc=datetime(2026, 11, 29, 4, 5, tzinfo=UTC))
    assert due3 is False
    assert "cooldown" in reason3


def test_three_daily_ist_slots_and_edition_lock(tmp_path) -> None:
    """8:00 AM / 3:00 PM / 7:00 PM IST early-render + catch-up slots fire once per edition with exact IST targets."""
    from datetime import UTC

    from src.editions import resolve_edition
    from src.run_daily import _is_due_for_schedule, _resolve_target_utc_for_ist
    from src.state.store import ChannelState

    ch = _dummy_channel("en")
    ch.posting_times_ist = ["08:00", "11:30", "14:30", "17:30", "20:30", "23:00"]
    st = ChannelState("global", state_dir=tmp_path)

    # 01:43 UTC == 07:13 IST (47 min before 08:00 IST ai_tech slot) -> due + wait target resolves to 02:30 UTC
    t_early_am = datetime(2026, 11, 30, 1, 43, tzinfo=UTC)
    assert resolve_edition("auto", now_utc=t_early_am).id == "ai_tech"
    due_am, reason_am = _is_due_for_schedule(ch, st, now_utc=t_early_am, edition_id="ai_tech")
    assert due_am is True and "08:00" in reason_am
    tgt_am = _resolve_target_utc_for_ist("08:00", now_utc=t_early_am)
    assert tgt_am == datetime(2026, 11, 30, 2, 30, tzinfo=UTC)

    # Mark ai_tech published -> 07:47 IST backup cron MUST skip immediately
    st.data.setdefault("published_editions", {})["2026-11-30"] = ["ai_tech"]
    t_backup_am = datetime(2026, 11, 30, 2, 17, tzinfo=UTC)
    due_dup, reason_dup = _is_due_for_schedule(ch, st, now_utc=t_backup_am, edition_id="ai_tech")
    assert due_dup is False and "already published" in reason_dup

    # 08:13 UTC == 13:43 IST -> Wallet & Scam Alert (14:30 IST = 09:00 UTC) is due!
    t_early_pm = datetime(2026, 11, 30, 8, 13, tzinfo=UTC)
    assert resolve_edition("auto", now_utc=t_early_pm).id == "wallet_scam"
    due_pm, reason_pm = _is_due_for_schedule(ch, st, now_utc=t_early_pm, edition_id="wallet_scam")
    assert due_pm is True and "14:30" in reason_pm
    assert _resolve_target_utc_for_ist("14:30", now_utc=t_early_pm) == datetime(2026, 11, 30, 9, 0, tzinfo=UTC)

    # 16:43 UTC == 22:13 IST -> Space News (23:00 IST = 17:30 UTC) is due!
    t_early_eve = datetime(2026, 11, 30, 16, 43, tzinfo=UTC)
    assert resolve_edition("auto", now_utc=t_early_eve).id == "space"
    due_eve, reason_eve = _is_due_for_schedule(ch, st, now_utc=t_early_eve, edition_id="space")
    assert due_eve is True and "23:00" in reason_eve
    assert _resolve_target_utc_for_ist("23:00", now_utc=t_early_eve) == datetime(2026, 11, 30, 17, 30, tzinfo=UTC)

