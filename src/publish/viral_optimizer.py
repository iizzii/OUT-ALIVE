"""Pre-publish and post-publish algorithmic viral growth & editorial trust optimizer for YouTube Shorts & Instagram Reels."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests
from PIL import Image, ImageDraw, ImageFont

from src.geo.countries import get_country, render_flag_icon

if TYPE_CHECKING:
    from src.editions import EditionSpec
    from src.images.sourcer import VerifiedStoryVisual
    from src.news.fetcher import NewsStory
    from src.script.writer import BriefingScript, BriefingStory

GRAPH_BASE = "https://graph.facebook.com/v21.0"
YT_COMMENT_THREADS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"

_CONFLICT_URGENCY_RE = re.compile(
    r"\b(strike|strikes|missile|missiles|drone|drones|troops|border|ceasefire|nuclear|sanction|sanctions|"
    r"invasion|blockade|warns|warning|summit|crisis|naval|escalation|cyber|hostage|attack|attacks|war|shuts|seals)\b",
    flags=re.IGNORECASE,
)
_WALLET_TECH_RE = re.compile(
    r"\b(oil|tariff|tariffs|billion|trillion|inflation|central bank|rate cut|rates|nvidia|openai|ai chip|"
    r"semiconductor|supply chain|export ban|energy|port|ports|flights|market|markets|grid|trade|economy)\b",
    flags=re.IGNORECASE,
)
_POWER_ENTITY_RE = re.compile(
    r"\b(u\.?s\.?|united states|china|beijing|russia|moscow|india|saudi|riyadh|iran|tehran|israel|ukraine|kyiv|"
    r"nato|eu|european union|un|uk|britain|japan|korea|trump|xi|putin|modi|kim jong un|milei|opec|apple|nvidia|google)\b",
    flags=re.IGNORECASE,
)
_NUMBER_HOOK_RE = re.compile(r"(?:\$\d+(?:\.\d+)?[bmtk]?|\b\d{1,3}(?:,\d{3})+\+?|\b\d+(?:\.\d+)?%|\b\d+-(?:month|day|year|nation)\b)", flags=re.IGNORECASE)
_CLICKBAIT_SPAM_RE = re.compile(
    r"\b(you won't believe|shocking|mind blown|gone wrong|insane|unbelievable|wait till the end|watch till the end)\b|!{2,}",
    flags=re.IGNORECASE,
)


@dataclass
class ViralPackage:
    yt_title: str
    yt_description: str
    yt_tags: list[str]
    ig_caption: str
    ig_first_comment: str
    yt_first_comment: str


@dataclass
class BriefingViralPackage:
    edition_id: str
    yt_title: str
    title_candidates: list[dict[str, Any]]
    yt_description: str
    yt_tags: list[str]
    yt_hashtags: list[str]
    ig_caption: str
    ig_hashtags: list[str]
    yt_first_comment: str
    ig_first_comment: str
    debate_question: str
    virality_score: int
    score_breakdown: dict[str, int] = field(default_factory=dict)
    recommendations: list[str] = field(default_factory=list)
    cover_image_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return path


def _iso_to_flag_emoji(iso2: str) -> str:
    code = str(iso2 or "").strip().upper()
    if len(code) != 2 or not code.isalpha():
        return "🌍"
    return chr(0x1F1E6 + ord(code[0]) - ord("A")) + chr(0x1F1E6 + ord(code[1]) - ord("A"))


def _story_flags_emoji(countries: list[str]) -> str:
    flags = [_iso_to_flag_emoji(c) for c in countries[:2] if len(str(c)) == 2 and str(c).isalpha()]
    return "".join(flags) if flags else "🌍"


def _fmt_chapter_ts(sec: float) -> str:
    s = max(0, int(float(sec)))
    return f"{s // 60}:{s % 60:02d}"


def _clean_hashtag(raw: str) -> str:
    alnum = re.sub(r"[^A-Za-z0-9]", "", str(raw or "").strip())
    return f"#{alnum}" if len(alnum) >= 2 else ""


def _title_case_callout(callout: str) -> str:
    words = str(callout or "").strip().split()
    out: list[str] = []
    keep_upper = {"US", "UK", "EU", "UN", "AI", "NATO", "OPEC", "GDP", "IMF", "BRICS", "IDF", "CEO"}
    for w in words:
        stripped = re.sub(r"[^A-Za-z]", "", w).upper()
        if stripped in keep_upper or any(ch.isdigit() for ch in w):
            out.append(w.upper())
        else:
            out.append(w.capitalize())
    return " ".join(out)


def _trim_mobile_title(title: str, max_len: int = 68) -> str:
    clean = " ".join(str(title or "").strip().split())
    if len(clean) <= max_len:
        return clean
    words = clean.split()
    kept: list[str] = []
    for w in words:
        cand = " ".join([*kept, w])
        if kept and len(cand) > max_len:
            break
        kept.append(w)
    res = " ".join(kept).rstrip("—–-:|,")
    return res[:max_len].strip()


def score_story_virality(story: NewsStory) -> tuple[float, list[str]]:
    """Score a candidate NewsStory on 6 short-form algorithmic retention & shareability signals."""
    text = f"{story.headline} {story.summary}"
    score = float(story.rank_score)
    reasons: list[str] = []

    urgency_hits = len(_CONFLICT_URGENCY_RE.findall(text))
    if urgency_hits:
        pts = min(18.0, 7.0 + urgency_hits * 3.5)
        score += pts
        reasons.append(f"urgency+{pts:.0f}")

    wallet_hits = len(_WALLET_TECH_RE.findall(text))
    if wallet_hits:
        pts = min(16.0, 6.0 + wallet_hits * 3.5)
        score += pts
        reasons.append(f"stakes+{pts:.0f}")

    entity_hits = len({m.group(0).lower() for m in _POWER_ENTITY_RE.finditer(text)})
    if entity_hits:
        pts = min(14.0, entity_hits * 4.5)
        score += pts
        reasons.append(f"entities+{pts:.0f}")

    num_hits = len(_NUMBER_HOOK_RE.findall(text))
    if num_hits:
        pts = min(10.0, num_hits * 5.0)
        score += pts
        reasons.append(f"numbers+{pts:.0f}")

    if len(story.sources) >= 2:
        pts = min(10.0, 6.0 + (len(story.sources) - 2) * 2.0)
        score += pts
        reasons.append(f"corroborated+{pts:.0f}")

    if getattr(story, "image_candidates", None):
        score += 6.0
        reasons.append("wire_photo+6")

    return round(score, 2), reasons


def rank_stories_for_virality(stories: list[NewsStory]) -> list[NewsStory]:
    """Order selected briefing stories so the highest thumb-stopping story ALWAYS leads Slot 1 and a debate-worthy closer finishes."""
    if len(stories) <= 1:
        return list(stories)

    scored = [(score_story_virality(st)[0], idx, st) for idx, st in enumerate(stories)]
    scored.sort(key=lambda x: (-x[0], x[1]))

    # Slot 1: #1 highest viral-score story (maximum 0-3s hook retention!)
    # Final slot: 2nd highest viral-score story (strong closer right before comment debate CTA) when >= 3 stories
    ordered_raw = [x[2] for x in scored]
    if len(ordered_raw) >= 3:
        lead = ordered_raw[0]
        closer = ordered_raw[1]
        middle = ordered_raw[2:]
        return [lead, *middle, closer]
    return ordered_raw


def score_viral_title(title: str, stories: list[BriefingStory]) -> float:
    """Deterministically score a Shorts/Reels title (0-100) for mobile CTR, curiosity gap, entity pull, and editorial credibility."""
    clean = " ".join(str(title or "").strip().split())
    if not clean:
        return 0.0

    score = 35.0
    n_chars = len(clean)
    # Mobile Shorts/Reels non-truncation sweet spot: 36..64 chars
    if 36 <= n_chars <= 64:
        score += 22.0
    elif 26 <= n_chars <= 68:
        score += 14.0
    elif n_chars <= 78:
        score += 4.0
    else:
        score -= 15.0

    if _CONFLICT_URGENCY_RE.search(clean) or _WALLET_TECH_RE.search(clean):
        score += 12.0
    if _POWER_ENTITY_RE.search(clean):
        score += 12.0
    if _NUMBER_HOOK_RE.search(clean) or re.search(r"\b[2-5]\b", clean):
        score += 10.0

    # Multi-story curiosity / bundle cue (+2 More, |, —, :)
    if any(tok in clean for tok in ("+", "|", "—", ":")):
        score += 6.0

    # Ensure lead story relevance (at least 2 content words shared with story headlines/callouts)
    story_vocab = {
        w
        for st in stories
        for w in re.findall(r"[a-z]{3,}", f"{st.short_headline} {st.data_callout}".lower())
    }
    title_vocab = set(re.findall(r"[a-z]{3,}", clean.lower()))
    overlap = len(story_vocab & title_vocab)
    score += min(10.0, overlap * 3.0)

    # Penalize spammy clickbait, ALL-CAPS shouting, or ellipsis clipping
    if _CLICKBAIT_SPAM_RE.search(clean):
        score -= 35.0
    alpha_chars = [c for c in clean if c.isalpha()]
    if alpha_chars and sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars) > 0.65:
        score -= 15.0
    if clean.endswith(("...", "…")):
        score -= 12.0

    return round(max(0.0, min(100.0, score)), 1)


def _generate_llm_title_candidates(briefing: BriefingScript, edition_title: str) -> list[str]:
    """Optional Gemini A/B title copywriter generating 3 factual, high-CTR Shorts titles (never clickbait lies)."""
    if not (os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("G_API_KEY", "").strip()):
        return []
    try:
        from src.script.writer import _call_gemini_json

        bullets = "\n".join(
            f"- {st.short_headline} (callout: {st.data_callout}, countries: {'+'.join(st.countries) or st.region_tag})"
            for st in briefing.stories
        )
        prompt = f"""You are a senior YouTube Shorts & Instagram Reels growth editor for a credible international news desk ({edition_title}).
Write 3 competing high-CTR YouTube Shorts titles for today's {len(briefing.stories)}-story global briefing.

STORIES:
{bullets}

STRICT RULES:
1. Each title MUST be 40-64 characters (never truncated on mobile).
2. Lead with the #1 highest-stakes concrete event + entity/number, then tease the remaining stories (e.g. "+ 2 Global Shifts").
3. Maintain BBC/Bloomberg editorial credibility — ZERO clickbait lies, ZERO "SHOCKING", ZERO ALL-CAPS shouting, ZERO hashtags.
4. Return ONLY valid JSON: {{"titles": ["title 1", "title 2", "title 3"]}}"""
        data = _call_gemini_json(prompt)
        raw_titles = data.get("titles") or []
        return [_trim_mobile_title(str(t), max_len=68) for t in raw_titles if isinstance(t, str) and len(t.strip()) >= 18][:3]
    except Exception:
        return []


def generate_ab_viral_titles(
    briefing: BriefingScript,
    *,
    edition_title: str = "News246 Global",
    use_llm: bool = False,
) -> tuple[str, list[dict[str, Any]]]:
    """Generate deterministic + optional LLM A/B title candidates, score them, and return ``(best_title, ranked_list)``."""
    stories = briefing.stories
    if not stories:
        fallback = _trim_mobile_title(f"{edition_title} Global Briefing", max_len=68)
        return fallback, [{"title": fallback, "score": 50.0, "source": "fallback"}]

    lead = stories[0]
    n = len(stories)
    extra = max(1, n - 1)
    lead_hl = lead.short_headline.strip().rstrip(".")
    lead_call = _title_case_callout(lead.data_callout)
    sec_call = _title_case_callout(stories[1].data_callout) if n >= 2 else ""

    raw_candidates: list[tuple[str, str]] = [
        ("bundle_lead", _trim_mobile_title(f"{lead_hl} + {extra} Global Shifts", 66)),
        ("callout_punch", _trim_mobile_title(f"{lead_call}: {lead_hl} (+{extra})", 66)),
        ("dual_tension", _trim_mobile_title(f"{lead_hl} | {sec_call}" if sec_call else f"{lead_hl} | World Brief", 66)),
        ("stakes_why", _trim_mobile_title(f"{lead_hl} — {n} Major Shifts Today", 66)),
    ]
    if use_llm:
        for idx_l, llm_t in enumerate(_generate_llm_title_candidates(briefing, edition_title), 1):
            raw_candidates.append((f"llm_ab_{idx_l}", llm_t))

    seen: set[str] = set()
    scored: list[dict[str, Any]] = []
    for src_kind, cand in raw_candidates:
        key = cand.lower().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        scored.append({"title": cand, "score": score_viral_title(cand, stories), "source": src_kind})

    scored.sort(key=lambda x: -float(x["score"]))
    best = str(scored[0]["title"]) if scored else _trim_mobile_title(lead_hl, 66)
    return best, scored


def _build_dynamic_hashtags(briefing: BriefingScript, base_hashtags: list[str]) -> tuple[list[str], list[str]]:
    """Build laser-targeted SEO hashtags (4 YT hashtags, 7 IG entity+niche hashtags; zero spam tags)."""
    base_clean = [h if h.startswith("#") else f"#{h}" for h in base_hashtags if str(h).strip()]
    spam = {"#fyp", "#foryou", "#foryoupage", "#viral", "#trending", "#explorepage", "#reelsviral"}
    base_filtered = [h for h in base_clean if h.lower() not in spam]

    entity_tags: list[str] = []
    for st in briefing.stories:
        for iso in st.countries[:2]:
            c = get_country(iso)
            if c is not None:
                ht = _clean_hashtag(c.name)
                if ht and ht not in entity_tags:
                    entity_tags.append(ht)
        for ent in st.visual_entities[:1]:
            if 1 <= len(ent.split()) <= 2:
                ht = _clean_hashtag(ent)
                if ht and len(ht) <= 18 and ht not in entity_tags:
                    entity_tags.append(ht)

    yt_core = ["#Shorts", "#WorldNews", "#Geopolitics", "#News246"]
    yt_tags_h = list(dict.fromkeys([*yt_core, *base_filtered]))[:5]

    ig_core = ["#WorldNews", "#Geopolitics", "#GlobalNews", "#News246"]
    ig_tags_h = list(dict.fromkeys([*ig_core, *entity_tags[:4], *base_filtered]))
    ig_tags_h = [h for h in ig_tags_h if h.lower() != "#shorts"][:8]
    return yt_tags_h, ig_tags_h


def _build_debate_prompt(briefing: BriefingScript) -> str:
    """Create a concrete 1/2/3 story-specific analytical debate prompt (high comment velocity, zero spam)."""
    options = [
        f"{idx} ({_title_case_callout(st.data_callout)})"
        for idx, st in enumerate(briefing.stories, 1)
    ]
    if len(options) >= 2:
        joined = ", ".join(options[:-1]) + f", or {options[-1]}"
    elif options:
        joined = options[0]
    else:
        joined = "1, 2, or 3"
    return (
        "Which of today's global shifts carries the biggest real-world impact?\n"
        f"Comment {joined} — and tell us why 👇"
    )


def build_briefing_viral_package(
    *,
    briefing: BriefingScript,
    segment_bounds: list[tuple[float, float]],
    story_visuals: list[VerifiedStoryVisual] | None = None,
    edition: EditionSpec | None = None,
    base_hashtags: list[str] | None = None,
    audio_metrics: dict[str, Any] | None = None,
    use_llm_titles: bool = False,
) -> BriefingViralPackage:
    """Build full multi-story YouTube Shorts & Instagram Reels viral growth + editorial trust package."""
    ed_id = edition.id if edition else briefing.edition
    ed_title = edition.title if edition else "News246 Global Briefing"
    total_sec = int(round(segment_bounds[-1][1])) if segment_bounds else 45
    n = len(briefing.stories)

    best_title, title_candidates = generate_ab_viral_titles(
        briefing,
        edition_title=ed_title,
        use_llm=use_llm_titles,
    )
    yt_hashtags, ig_hashtags = _build_dynamic_hashtags(briefing, base_hashtags or ["#WorldNews", "#GlobalNews", "#News246"])
    debate_q = _build_debate_prompt(briefing)

    # Build exact chapter timestamps + verified wire source ledger
    chapter_lines = [f"0:00 Headlines — {ed_title}"]
    source_ledger_lines: list[str] = []
    ig_story_lines: list[str] = []
    seo_keywords: list[str] = ["world news", "global news", "geopolitics", "daily news briefing", "news246", ed_title.lower()]

    for idx, st in enumerate(briefing.stories):
        seg_pos = idx + 1
        ts = _fmt_chapter_ts(segment_bounds[seg_pos][0]) if seg_pos < len(segment_bounds) else f"0:{3 + idx * 12:02d}"
        flags = _story_flags_emoji(st.countries)
        call_tc = _title_case_callout(st.data_callout)
        chapter_lines.append(f"{ts} {st.short_headline} ({call_tc})")

        wire_names = ", ".join(dict.fromkeys(s.name for s in st.sources[:2])) or st.source_badge.replace("Source:", "").strip()
        src_urls = " | ".join(f"{s.name}: {s.url}" for s in st.sources[:2])
        source_ledger_lines.append(f"{idx + 1}. {flags} [{st.region_tag}] {st.short_headline}\n   Sources: {src_urls or wire_names}")
        ig_story_lines.append(f"{flags} {ts} — {st.short_headline} ({st.data_callout})\n└ Via {wire_names}")

        for iso in st.countries[:2]:
            c = get_country(iso)
            if c is not None:
                seo_keywords.append(c.name.lower())
        for ent in st.visual_entities[:2]:
            if ent.strip():
                seo_keywords.append(ent.strip().lower())
        seo_keywords.append(st.region_tag.lower())

    if len(segment_bounds) >= n + 2:
        chapter_lines.append(f"{_fmt_chapter_ts(segment_bounds[-1][0])} Vote & Next Edition")

    visual_credits = ""
    if story_visuals:
        credits_clean = list(dict.fromkeys(v.attribution for v in story_visuals if v.attribution))
        visual_credits = " | ".join(credits_clean)

    # YouTube Shorts SEO Description (high-intent search top lines + chapters + full verified source ledger)
    top_seo_summary = f"{briefing.hook_text} {n} verified global stories in {total_sec} seconds on {ed_title}."
    yt_description = (
        f"{top_seo_summary}\n\n"
        f"{debate_q}\n\n"
        "TIMESTAMPS:\n"
        + "\n".join(chapter_lines)
        + "\n\nVERIFIED PRIMARY WIRE SOURCES:\n"
        + "\n".join(source_ledger_lines)
        + (f"\n\nVisual Credits: {visual_credits}" if visual_credits else "")
        + "\n\nNews246 Global Desk delivers 3 rapid, fact-checked international wire briefings daily "
        "(AI & Tech Pulse • Deep Blue Dispatch • Wallet & Scam Alert • Wildlife Watch • Weird Science • Space News). Every claim is grounded in the cited primary reports above.\n\n"
        + " ".join(yt_hashtags)
    )

    yt_tags = list(dict.fromkeys([*(h.lstrip("#") for h in yt_hashtags), *seo_keywords]))[:15]

    # Instagram Reels Caption (engineered for Watch-Time-While-Reading + Sends-per-Reach + Saves + 1/2/3 Comments)
    ig_lead_line = _trim_mobile_title(
        f"{_story_flags_emoji(briefing.stories[0].countries)} {briefing.stories[0].short_headline} — {n} global shifts in {total_sec}s:",
        max_len=95,
    )
    ig_caption = (
        f"{ig_lead_line}\n\n"
        + "\n".join(ig_story_lines)
        + f"\n\n{debate_q}\n\n"
        f"Save this {total_sec}s brief & send it to a friend who skips 20-minute news shows.\n"
        "Full primary wire source links pinned in the first comment.\n\n"
        + " ".join(ig_hashtags)
    )[:2190]

    # First pinned comment for BOTH YouTube & Instagram (drives instant trust + comment velocity!)
    compact_links = "\n".join(
        f"{i + 1}. {st.short_headline} — " + ", ".join(f"{s.name}: {s.url}" for s in st.sources[:2])
        for i, st in enumerate(briefing.stories)
    )
    first_comment = (
        f"{debate_q}\n\n"
        "Verified primary wire reporting for today's briefing:\n"
        f"{compact_links}"
    )[:1800]

    # 6-Dimension Algorithmic Virality Readiness Scorecard (0-100)
    hook_pts = 20 if (10 <= len(briefing.hook_text.split()) <= 26 and _POWER_ENTITY_RE.search(briefing.hook_text)) else 15
    dur_ok = 38 <= total_sec <= 58
    am = audio_metrics or {}
    music_ok = float(am.get("music_rel_dialogue_db", -19.0)) >= -24.0
    sil_ok = float(am.get("max_internal_silence_sec", 0.12)) <= 0.25
    pacing_pts = (10 if dur_ok else 6) + (5 if music_ok else 2) + (5 if sil_ok else 2)
    top_title_score = float(title_candidates[0]["score"]) if title_candidates else 65.0
    title_pts = int(round(min(15.0, top_title_score * 0.15)))
    comment_share_pts = 15  # 1/2/3 numbered story debate + share/save prompt + spoken comment signoff
    photo_n = sum(1 for v in (story_visuals or []) if v.status in ("verified_tier1", "verified_tier2"))
    cited_n = sum(1 for st in briefing.stories if st.sources)
    trust_pts = min(15, 7 + (4 if cited_n == n else 2) + (4 if photo_n == n else 2))
    seo_pts = min(15, 7 + (4 if len(yt_tags) >= 10 else 2) + (4 if 5 <= len(ig_hashtags) <= 8 else 2))

    breakdown = {
        "hook_punch": hook_pts,
        "pacing_retention": pacing_pts,
        "title_ctr": title_pts,
        "comment_share_triggers": comment_share_pts,
        "trust_authority": trust_pts,
        "platform_seo": seo_pts,
    }
    total_score = min(100, sum(breakdown.values()))
    recs: list[str] = []
    if not dur_ok:
        recs.append(f"Keep runtime inside 38-58s sweet spot (currently {total_sec}s) for maximum Shorts/Reels completion rate.")
    if photo_n < n:
        recs.append(f"{n - photo_n} story used map fallback; real press photos lift thumb-stop rate.")
    if top_title_score < 80.0:
        recs.append("Lead with an explicit number or rival entity pair in the title to push CTR higher.")

    return BriefingViralPackage(
        edition_id=ed_id,
        yt_title=best_title,
        title_candidates=title_candidates,
        yt_description=yt_description,
        yt_tags=yt_tags,
        yt_hashtags=yt_hashtags,
        ig_caption=ig_caption,
        ig_hashtags=ig_hashtags,
        yt_first_comment=first_comment,
        ig_first_comment=first_comment,
        debate_question=debate_q,
        virality_score=total_score,
        score_breakdown=breakdown,
        recommendations=recs,
    )


def _load_cover_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ):
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _hex_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "#DC2626").strip().lstrip("#")
    if len(s) != 6:
        return (220, 38, 38)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def render_viral_cover_image(
    *,
    lead_photo: Path,
    briefing: BriefingScript,
    edition: EditionSpec | None,
    out_jpg: Path,
) -> Path:
    """Render a 1080x1920 high-CTR Reels/Shorts cover with hero title & trust badge centered inside IG's 1:1 grid safe box (y=420..1500)."""
    w, h = 1080, 1920
    accent = _hex_rgb(edition.primary_color if edition else "#DC2626")
    ed_badge = edition.short_badge if edition else "GLOBAL BRIEFING"
    lead = briefing.stories[0]

    # Full-bleed lead press photo cropped cleanly
    with Image.open(lead_photo) as im:
        src = im.convert("RGB")
        sw, sh = src.size
        scale = max(w / float(max(1, sw)), h / float(max(1, sh)))
        nw, nh = max(w, int(round(sw * scale))), max(h, int(round(sh * scale)))
        src = src.resize((nw, nh), Image.Resampling.LANCZOS)
        x0 = max(0, (nw - w) // 2)
        y0 = max(0, int((nh - h) * 0.25))
        canvas = src.crop((x0, y0, x0 + w, y0 + h)).convert("RGBA")

    # Dramatic high-contrast dark broadcast studio scrim so center 1:1 grid headline pops at thumbnail size!
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)
    for y in range(0, h, 4):
        fy = y / float(h)
        alpha = int(168 + 44 * (1.0 - abs(fy - 0.56) / 0.30)) if 0.26 <= fy <= 0.78 else 185
        sdraw.rectangle([0, y, w, min(h, y + 4)], fill=(7, 12, 24, min(230, alpha)))
    canvas = Image.alpha_composite(canvas, scrim)
    draw = ImageDraw.Draw(canvas)

    # Top-of-grid masthead pill inside 1:1 IG profile square (y=468..524)
    draw.rounded_rectangle([72, 468, 1008, 526], radius=12, fill=(10, 16, 30, 236), outline=(*accent, 235), width=2)
    draw.rectangle([74, 476, 84, 518], fill=(*accent, 255))
    f_mast = _load_cover_font(28)
    f_sub = _load_cover_font(20)
    draw.text((102, 480), f"NEWS246  •  {ed_badge}", fill=(255, 255, 255, 255), font=f_mast)
    draw.ellipse([758, 491, 770, 503], fill=(52, 211, 153, 255))
    draw.text((780, 485), "FACT-CHECKED", fill=(190, 238, 216, 255), font=f_sub)

    # Bilateral flags + Concrete Data Callout Pill (y=568..636)
    cx = 76
    for iso in (lead.countries[:2] or ["GLOBAL"]):
        fim = render_flag_icon(iso, width=56, height=38)
        canvas.paste(fim, (cx, 578), fim)
        cx += 66
    call_txt = lead.data_callout.upper()
    f_call = _load_cover_font(34)
    cbb = draw.textbbox((0, 0), call_txt, font=f_call)
    cw, ch = int(cbb[2] - cbb[0]), int(cbb[3] - cbb[1])
    draw.rounded_rectangle([cx + 6, 568, min(1008, cx + 44 + cw), 628], radius=10, fill=(*accent, 245))
    draw.text((cx + 24, 568 + (60 - ch) // 2 - 2), call_txt, fill=(255, 255, 255, 255), font=f_call)

    # Giant High-CTR Lead Headline centered cleanly inside 1:1 grid (y=676..1180)
    words = lead.short_headline.upper().split()
    f_big = _load_cover_font(74)
    lines: list[str] = []
    cur = ""
    for w_tok in words:
        cand = f"{cur} {w_tok}".strip() if cur else w_tok
        bb = draw.textbbox((0, 0), cand, font=f_big)
        if cur and (bb[2] - bb[0]) > 920:
            lines.append(cur)
            cur = w_tok
        else:
            cur = cand
    if cur:
        lines.append(cur)
    lines = lines[:3]

    ty = 696
    for ln in lines:
        draw.text((78, ty + 5), ln, fill=(0, 0, 0, 200), font=f_big)
        draw.text((74, ty), ln, fill=(255, 255, 255, 255), font=f_big)
        ty += 92

    # Tease remaining stories + verified wire trust footer inside 1:1 safe square (y=1330..1444)
    other_calls = "  •  ".join(st.data_callout.upper() for st in briefing.stories[1:3])
    if other_calls:
        f_tease = _load_cover_font(30)
        draw.text((76, 1265), f"+ ALSO: {other_calls}"[:48], fill=(56, 217, 255, 255), font=f_tease)

    wires = " • ".join(dict.fromkeys(s.name.upper() for st in briefing.stories for s in st.sources[:1]))[:52]
    draw.rounded_rectangle([72, 1344, 1008, 1412], radius=10, fill=(10, 16, 30, 232), outline=(140, 175, 215, 95), width=2)
    f_foot = _load_cover_font(22)
    draw.text(
        (96, 1364),
        f"{len(briefing.stories)} STORIES IN 45s  |  SOURCES: {wires or 'INTERNATIONAL WIRES'}",
        fill=(216, 232, 248, 245),
        font=f_foot,
    )

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_jpg, format="JPEG", quality=92)
    return out_jpg


def build_viral_package(
    headline: str,
    summary: str,
    source_name: str,
    source_url: str,
    image_credit: str,
    hashtags: list[str],
    keywords: list[str] | None = None,
) -> ViralPackage:
    """Backward-compatible single-story metadata + engagement package builder for YouTube & Instagram."""
    clean_hl = _trim_mobile_title(headline, max_len=60)
    kw = [k.strip() for k in (keywords or []) if k.strip()][:6]
    tags = list(dict.fromkeys([h.lstrip("#") for h in hashtags] + kw))[:12]

    yt_desc = (
        f"{summary.strip()}\n\n"
        f"Verified Primary Source: {source_name} ({source_url})\n"
        f"Visual Credit: {image_credit}\n\n"
        "News246 Global Desk — Rapid fact-checked briefings grounded in cited primary wire reporting.\n"
        + " ".join(hashtags[:5])
    )

    ig_tags = " ".join([h for h in hashtags if h.lower() != "#shorts"][:8])
    ig_caption = (
        f"{clean_hl}\n\n"
        f"{summary.strip()}\n"
        f"└ Via {source_name}\n\n"
        "What's your take on this? Drop your view below 👇\n"
        "Save & share with someone who wants fast, sourced world news.\n\n"
        f"{ig_tags}"
    )

    first_comment = (
        f"Full primary reporting via {source_name}: {source_url}\n"
        "How do you see this playing out next?"
    )

    return ViralPackage(
        yt_title=clean_hl,
        yt_description=yt_desc,
        yt_tags=tags,
        ig_caption=ig_caption,
        ig_first_comment=first_comment,
        yt_first_comment=first_comment,
    )


def post_ig_first_comment(media_id: str, comment_text: str) -> dict[str, Any]:
    """Post an engagement/source comment immediately after Instagram Reel publish."""
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token or not media_id:
        return {"status": "skipped", "reason": "missing token or media_id"}
    host_override = os.environ.get("IG_API_HOST", "").strip().lower()
    if host_override in ("graph.facebook.com", "graph.instagram.com"):
        base = f"https://{host_override}/v21.0"
    elif token.startswith("IG"):
        base = "https://graph.instagram.com/v21.0"
    else:
        base = GRAPH_BASE
    r = requests.post(
        f"{base}/{media_id}/comments",
        data={"message": comment_text[:2200], "access_token": token},
        timeout=20,
    )
    if r.ok:
        return {"status": "posted", "comment_id": r.json().get("id")}
    return {"status": "failed", "code": r.status_code, "body": r.text[:200]}


def post_yt_first_comment(video_id: str, comment_text: str) -> dict[str, Any]:
    """Post a verified-sources + 1/2/3 debate first comment immediately after YouTube Short upload."""
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (video_id and client_id and client_secret and refresh_token):
        return {"status": "skipped", "reason": "missing video_id or YT OAuth credentials"}

    tok_resp = requests.post(
        YT_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if not tok_resp.ok:
        return {"status": "failed", "stage": "token", "code": tok_resp.status_code}
    access_token = str(tok_resp.json().get("access_token") or "").strip()
    if not access_token:
        return {"status": "failed", "stage": "token", "reason": "empty access_token"}

    r = requests.post(
        YT_COMMENT_THREADS_URL,
        params={"part": "snippet"},
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json={
            "snippet": {
                "videoId": video_id,
                "topLevelComment": {"snippet": {"textOriginal": comment_text[:1800]}},
            }
        },
        timeout=20,
    )
    if r.ok:
        return {"status": "posted", "comment_id": r.json().get("id")}
    return {"status": "failed", "stage": "comment", "code": r.status_code, "body": r.text[:200]}
