"""Stage 3: News script writer and separate fact-check verifier."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.config import ChannelConfig
from src.editions import EditionId, EditionSpec, edition_hook_for_count, edition_word_budget
from src.geo.countries import (
    REGION_COLORS,
    RegionTag,
    get_country,
    infer_region_and_countries,
    validate_country_region,
)
from src.news.fetcher import NewsStory

log = logging.getLogger(__name__)

_DEFAULT_MODEL = "gemini-3.5-flash-lite"
_DEFAULT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
)
_DEGRADED_MODELS: set[str] = set()
_VALID_ENTITY_TYPES: frozenset[str] = frozenset({"person", "organization", "place", "product"})
_VALID_REGIONS: frozenset[str] = frozenset(REGION_COLORS.keys())
_VALID_TONES: frozenset[str] = frozenset({"serious", "alert", "confident"})

BANNED_OPENING_PREFIXES: tuple[str, ...] = (
    "according to",
    "today in the news",
    "welcome to news246",
    "welcome to ",
    "i'm your news",
    "im your news",
    "hello and welcome",
    "in today's news",
    "morning dispatch—three overnight shifts",
    "morning dispatch—3 overnight shifts",
    "afternoon bites—three fast-moving",
    "afternoon bites—3 fast-moving",
    "news246 prime time—the",
)

BANNED_HOOK_PATTERNS: tuple[str, ...] = (
    "overnight shifts shaping",
    "fast-moving global updates right now",
    "biggest stories that defined today",
    "today's top 3 global stories",
    "today's top 4 global stories",
    "today's top 5 global stories",
    "here are three stories",
    "three stories shaping the world",
)

BANNED_GENERIC_CALLOUTS: frozenset[str] = frozenset(
    {
        "TROOPS DEPLOYED",
        "HOUSE HEARING",
        "SENATE HEARING",
        "COURT HEARING",
        "NEW UPDATE",
        "GLOBAL UPDATE",
        "LATEST UPDATE",
        "BREAKING NEWS",
        "MAJOR SHIFT",
        "KEY MEETING",
        "OFFICIAL STATEMENT",
        "PRESS BRIEFING",
        "EMERGENCY TALKS",
        "TOP STORY",
        "WORLD UPDATE",
    }
)

BANNED_VAGUE_FILLER_PHRASES: tuple[str, ...] = (
    "sensitive technology timetables",
    "research secrets",
    "various measures",
    "certain officials",
    "broader implications remain to be seen",
    "amid ongoing developments",
    "multiple factors are at play",
    "an important step forward",
)

FORBIDDEN_DEBUG_STRINGS: tuple[str, ...] = (
    "verified wire",
    "generated data card",
    "image: generated",
    "commons",
    "placeholder",
    "lorem ipsum",
    "todo",
    "ai anchor",
)


class ScriptEntity(BaseModel):
    name: str
    type: Literal["person", "organization", "place", "product"]


class SourceItem(BaseModel):
    name: str
    url: str


class NewsScript(BaseModel):
    headline: str = Field(..., max_length=60)
    spoken_script: str
    on_screen_keywords: list[str] = Field(default_factory=list)
    entities: list[ScriptEntity] = Field(default_factory=list)
    image_queries: list[str] = Field(default_factory=list)
    sources: list[SourceItem] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"


class BriefingStory(BaseModel):
    """Structured per-story editorial payload for the 60s Global News Briefing."""

    story_id: str
    region_tag: RegionTag
    countries: list[str] = Field(default_factory=list)
    accent_color: str
    short_headline: str
    data_callout: str
    source_badge: str
    visual_prompt_or_map_focus: str
    visual_entities: list[str] = Field(default_factory=list)
    tone: Literal["serious", "alert", "confident"] = "alert"
    is_update: bool = False
    narration_text: str
    sources: list[SourceItem] = Field(default_factory=list)


class BriefingScript(BaseModel):
    """Complete 3-5 story 48-65s Global News Briefing script."""

    edition: EditionId = "evening"
    hook_text: str
    stories: list[BriefingStory] = Field(..., min_length=3, max_length=5)
    signoff_text: str

    @property
    def full_spoken_script(self) -> str:
        parts = [self.hook_text.strip(), *(s.narration_text.strip() for s in self.stories), self.signoff_text.strip()]
        return " ".join(p for p in parts if p)

    @property
    def total_word_count(self) -> int:
        return len(self.full_spoken_script.split())


class ClaimCheck(BaseModel):
    claim: str
    status: Literal["supported", "unsupported"]


class VerificationResult(BaseModel):
    claims: list[ClaimCheck] = Field(default_factory=list)

    @property
    def all_supported(self) -> bool:
        return bool(self.claims) and all(c.status == "supported" for c in self.claims)


def _truncate_words_clean(text: str, max_words: int = 8, max_chars: int = 58) -> str:
    """Shorten text strictly on whole-word boundaries (NEVER mid-word clipping)."""
    clean = " ".join(str(text or "").strip().split())
    if not clean:
        return ""
    words = clean.split()
    kept: list[str] = []
    for w in words[:max_words]:
        cand = " ".join([*kept, w])
        if kept and len(cand) > max_chars:
            break
        kept.append(w)
    trailing_weak = {"the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "at", "by", "with"}
    while len(kept) > 3 and kept[-1].rstrip(",:;-").lower() in trailing_weak:
        kept.pop()
    return " ".join(kept).rstrip(",:;- ")


def _clean_source_badge(sources: list[SourceItem]) -> str:
    names: list[str] = []
    for s in sources:
        nm = " ".join(str(s.name or "").strip().split())
        if nm and nm not in names:
            names.append(nm)
    if not names:
        return "Source: Global Wire"
    return "Source: " + " / ".join(names[:2])


def _enforce_no_weak_opening(text: str, fallback_hook: str) -> str:
    cleaned = " ".join(str(text or "").strip().split())
    low = cleaned.lower()
    if not cleaned or any(low.startswith(p) for p in BANNED_OPENING_PREFIXES):
        return fallback_hook
    return cleaned


def _strip_forbidden_debug(text: str) -> str:
    out = " ".join(str(text or "").strip().split())
    for bad in FORBIDDEN_DEBUG_STRINGS:
        out = re.sub(rf"\b{re.escape(bad)}\b", "", out, flags=re.IGNORECASE).strip()
    return " ".join(out.split())


def _parse_json_payload(raw_text: str) -> dict[str, Any]:
    """Strip optional markdown code fences and parse JSON object."""
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from Gemini, got {type(parsed).__name__}")
    return parsed


def _collect_gemini_api_keys() -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    for env_name in ("GEMINI_API_KEY", "G_API_KEY", "GEMINI_API_KEY1"):
        val = os.environ.get(env_name, "").strip()
        if val and all(val != existing for _, existing in keys):
            keys.append((env_name, val))
    return keys


def _call_gemini_json(prompt: str, model: str = _DEFAULT_MODEL) -> dict[str, Any]:
    """Call Gemini with automatic 503/429 backoff, per-run degraded-model demotion, and multi-model failover."""
    api_keys = _collect_gemini_api_keys()
    if not api_keys:
        raise RuntimeError("GEMINI_API_KEY (or G_API_KEY) is not set")

    from google import genai
    from google.genai import types

    deduped: list[str] = []
    for candidate in (model, *_DEFAULT_FALLBACK_MODELS):
        name = str(candidate or "").strip()
        if name and name not in deduped:
            deduped.append(name)
    models_to_try = [m for m in deduped if m not in _DEGRADED_MODELS] + [
        m for m in deduped if m in _DEGRADED_MODELS
    ]

    last_exc: Exception | None = None
    for key_label, api_key in api_keys:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=25_000))
        for model_name in models_to_try:
            for attempt in range(2):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type="application/json"),
                    )
                    raw_text = (resp.text or "").strip()
                    if not raw_text:
                        raise ValueError(f"Empty response text from {model_name}")
                    _DEGRADED_MODELS.discard(model_name)
                    return _parse_json_payload(raw_text)
                except Exception as exc:
                    last_exc = exc
                    err_str = str(exc)
                    log.warning(
                        "Gemini call failed (key=%s, model=%s, attempt=%d/2): %s",
                        key_label,
                        model_name,
                        attempt + 1,
                        err_str[:220],
                    )
                    if "404" in err_str or "NOT_FOUND" in err_str:
                        _DEGRADED_MODELS.add(model_name)
                        break
                    if attempt == 0:
                        time.sleep(1.5)
                    else:
                        _DEGRADED_MODELS.add(model_name)

    raise RuntimeError(f"All Gemini models failed: {last_exc}") from last_exc


def generate_script(
    story: NewsStory,
    channel: ChannelConfig,
    previous_hooks: list[str] | None = None,
    model: str = _DEFAULT_MODEL,
) -> NewsScript:
    """Generate a 45-60s neutral newsroom script JSON from `story.full_text`."""
    lang_note = (
        "Write spoken_script natively in Devanagari Hindi (plain spoken newsroom Hindi, 100-130 words). "
        "Expand abbreviations and symbols so TTS reads them naturally."
        if channel.language == "hi"
        else "Write spoken_script in English (110-140 words)."
    )
    hooks_note = (
        f"Do NOT open like any of these previous hooks: {previous_hooks}"
        if previous_hooks
        else ""
    )
    prompt = f"""You are a neutral, professional newsreader for {channel.name}.
Use ONLY facts found in the SOURCE TEXT below. Never add facts from memory.
Attribute claims ("according to {story.sources[0].name}", "officials said").
Structure: 1-sentence hook, 2-3 sentences on what happened, 1-2 sentences on why it matters, short sign-off with "{channel.name}".
{lang_note}
{hooks_note}

Return JSON matching:
{{
  "headline": "<=60 chars banner headline",
  "spoken_script": "...",
  "on_screen_keywords": ["..."],
  "entities": [{{"name": "...", "type": "person|organization|place|product"}}],
  "image_queries": ["..."],
  "sources": [{{"name": "{story.sources[0].name}", "url": "{story.sources[0].url}"}}],
  "risk_level": "low|medium|high"
}}

HEADLINE: {story.headline}
SOURCE TEXT:
{story.full_text[:6000]}
"""
    data = dict(_call_gemini_json(prompt, model=model))
    data["headline"] = _truncate_words_clean(str(data.get("headline") or story.headline), max_words=10, max_chars=60)
    risk = str(data.get("risk_level") or "low").strip().lower()
    data["risk_level"] = risk if risk in ("low", "medium", "high") else "low"

    clean_entities: list[dict[str, str]] = []
    for ent in data.get("entities") or []:
        if isinstance(ent, dict) and str(ent.get("name") or "").strip():
            etype = str(ent.get("type") or "organization").strip().lower()
            clean_entities.append({
                "name": str(ent["name"]).strip(),
                "type": etype if etype in _VALID_ENTITY_TYPES else "organization",
            })
    data["entities"] = clean_entities

    raw_sources = data.get("sources") or []
    clean_sources = [
        {"name": str(s["name"]).strip(), "url": str(s["url"]).strip()}
        for s in raw_sources
        if isinstance(s, dict) and s.get("name") and s.get("url")
    ]
    if not clean_sources:
        clean_sources = [{"name": s.name, "url": s.url} for s in story.sources]
    data["sources"] = clean_sources

    return NewsScript.model_validate(data)


def verify_script(script: NewsScript, story: NewsStory, model: str = _DEFAULT_MODEL) -> VerificationResult:
    """Second LLM pass: verify every claim in `spoken_script` against `story.full_text`."""
    prompt = f"""Compare the SPOKEN SCRIPT against the SOURCE TEXT.
List every factual claim in the script and mark it "supported" ONLY if it is directly supported by the SOURCE TEXT, otherwise "unsupported".
Return JSON: {{"claims": [{{"claim": "...", "status": "supported|unsupported"}}]}}

SPOKEN SCRIPT:
{script.spoken_script}

SOURCE TEXT:
{story.full_text[:6000]}
"""
    data = dict(_call_gemini_json(prompt, model=model))
    clean_claims: list[dict[str, str]] = []
    for item in data.get("claims") or []:
        if isinstance(item, dict) and str(item.get("claim") or "").strip():
            st = str(item.get("status") or "unsupported").strip().lower()
            clean_claims.append({
                "claim": str(item["claim"]).strip(),
                "status": "supported" if st == "supported" else "unsupported",
            })
    data["claims"] = clean_claims
    return VerificationResult.model_validate(data)


def write_and_verify(
    story: NewsStory,
    channel: ChannelConfig,
    previous_hooks: list[str] | None = None,
    model: str = _DEFAULT_MODEL,
) -> tuple[NewsScript | None, VerificationResult | None]:
    """Generate script, enforce high-risk multi-source rule, and verify (1 rewrite max)."""
    script = generate_script(story, channel, previous_hooks=previous_hooks, model=model)
    if script.risk_level == "high" and len(story.sources) < 2:
        return None, None
    ver = verify_script(script, story, model=model)
    if ver.all_supported:
        return script, ver
    # Rewrite once
    script = generate_script(story, channel, previous_hooks=previous_hooks, model=model)
    if script.risk_level == "high" and len(story.sources) < 2:
        return None, None
    ver = verify_script(script, story, model=model)
    if ver.all_supported:
        return script, ver
    return None, ver


def _default_signoff(channel: ChannelConfig, edition: EditionSpec | None = None) -> str:
    if channel.language == "hi":
        return f"यह था आपका {channel.name} ब्रीफिंग। कल के अपडेट के लिए फॉलो करें।"
    if edition is not None:
        return edition.signoff_text
    return f"That's your {channel.name} Briefing. Follow for tomorrow's update."


def _infer_story_tone(text: str) -> Literal["serious", "alert", "confident"]:
    low = f" {str(text or '').lower()} "
    serious_terms = (
        "war", "attack", "attacks", "killed", "dead", "casualties", "strike", "strikes",
        "missile", "drones", "troops", "military", "conflict", "crisis", "earthquake",
        "disaster", "famine", "terror", "hostage", "ceasefire", "nuclear", "sanctions",
    )
    if any(t in low for t in serious_terms):
        return "serious"
    confident_terms = ("breakthrough", "milestone", "record growth", "treaty signed", "peace deal", "space mission")
    if any(t in low for t in confident_terms):
        return "confident"
    return "alert"


def _ensure_country_context_in_sentence_1(narration: str, countries: list[str], language: str = "en") -> str:
    """Guarantee global viewers hear the sovereign country name in Sentence 1 whenever a city/state/party is discussed."""
    clean = " ".join(str(narration or "").strip().split())
    if not clean or not countries or language != "en":
        return clean
    primary = get_country(countries[0])
    if primary is None:
        return clean
    # Extract first sentence
    parts = re.split(r"(?<=[.!?])\s+", clean, maxsplit=1)
    first_sent = parts[0]
    first_low = first_sent.lower()
    # Check if primary country name or primary demonym already appears in Sentence 1
    names_to_check = [primary.name.lower()]
    if primary.iso2 == "US":
        names_to_check.extend(["u.s.", "united states", "american", "america"])
    elif primary.iso2 == "GB":
        names_to_check.extend(["uk", "britain", "british"])
    elif primary.iso2 == "AE":
        names_to_check.extend(["uae", "emirates"])
    else:
        # Only accept sovereign country name + primary demonym (NEVER city-only aliases like "madrid")
        names_to_check.extend(a for a in primary.aliases[:2] if len(a) >= 4)

    if any(re.search(rf"(?<![a-z]){re.escape(nm)}(?![a-z])", first_low) for nm in names_to_check):
        return clean

    # Prepend clean geographic grounding without mangling acronyms/proper nouns
    if len(first_sent) >= 2 and first_sent[0].isupper() and first_sent[1].islower():
        # Preserve proper nouns at start (check if second word is lowercase -> safe to keep or lowercase common determiners)
        first_word = first_sent.split()[0]
        if first_word in {"The", "A", "An", "Voters", "Lawmakers", "Officials", "Leaders", "Protesters", "Police", "Authorities"}:
            first_sent = first_word.lower() + first_sent[len(first_word) :]
    grounded = f"In {primary.name}, {first_sent}"
    return f"{grounded} {parts[1]}" if len(parts) > 1 else grounded


def _is_generic_callout(callout: str) -> bool:
    clean = " ".join(str(callout or "").strip().upper().split())
    if not clean:
        return True
    if clean in BANNED_GENERIC_CALLOUTS:
        return True
    return clean.endswith((" UPDATE", " NEWS", " HEARING", " BRIEFING", " STORY"))


def _rescue_concrete_callout(headline: str, summary: str, entities: list[str], region: str) -> str:
    """Derive a concrete figure, treaty/entity, or hard takeaway badge when the LLM returns a generic pill."""
    blob = f"{headline} {summary}"
    # 1. Look for concrete numeric stat + unit/noun (e.g. "$1.7B OIL", "1,000+ DRONES", "18-3 VOTE", "3 PANELS")
    num_m = re.search(
        r"(\$\d+(?:\.\d+)?\s*[BMKTbmkt]?|\d{1,3}(?:,\d{3})+\+?|\d+(?:\.\d+)?%|\b\d+\s*[-–]\s*\d+\b)\s+([A-Za-z][A-Za-z-]{2,12})",
        blob,
    )
    if num_m:
        cand = f"{num_m.group(1)} {num_m.group(2)}".upper()
        cand = _truncate_words_clean(cand, max_words=3, max_chars=20)
        if cand and not _is_generic_callout(cand):
            return cand
    # 2. Look for named pact/summit/entity + sharp action
    for ent in entities:
        e_clean = _truncate_words_clean(ent, max_words=2, max_chars=14).upper()
        if len(e_clean) >= 4 and e_clean not in {"GLOBAL", "WORLD"}:
            for kw in ("PACT", "STRIKES", "DRONES", "TARIFFS", "SANCTIONS", "DEAL", "PROBE", "VOTE", "CLASH", "GRILLED"):
                if kw.lower() in blob.lower():
                    cand = _truncate_words_clean(f"{e_clean} {kw}", max_words=3, max_chars=20)
                    if cand and not _is_generic_callout(cand):
                        return cand
            return _truncate_words_clean(f"{e_clean} FLASH", max_words=3, max_chars=20)
    return _truncate_words_clean(headline.upper(), max_words=3, max_chars=20) or f"{region} FLASH"


def _is_sleepy_hook(hook_text: str) -> bool:
    low = " ".join(str(hook_text or "").strip().lower().split())
    if not low:
        return True
    if any(low.startswith(p) for p in BANNED_OPENING_PREFIXES):
        return True
    return any(pat in low for pat in BANNED_HOOK_PATTERNS)


def _build_concrete_stakes_hook(stories: list[BriefingStory], edition: EditionSpec | None, language: str = "en") -> str:
    """Build a fast 1-sentence concrete stakes blitz hook naming all stories' actual headlines/stakes."""
    if language == "hi":
        return f"आज की {len(stories)} बड़ी खबरें जो दुनिया को प्रभावित कर रही हैं।"
    ed_label = edition.short_badge.title() if edition else "News246 Briefing"
    if edition and edition.hook_close:
        tail = edition.hook_close
    elif edition and edition.id == "morning":
        tail = "here's your AI & Tech Pulse."
    elif edition and edition.id == "afternoon":
        tail = "here's your Wallet & Scam Alert."
    elif edition and edition.id == "evening":
        tail = "here's Weird Science & Space."
    else:
        tail = f"here's your {ed_label}."

    snippets: list[str] = []
    for st in stories[:3]:
        snip = _truncate_words_clean(st.short_headline, max_words=5, max_chars=34).rstrip(".!?")
        if snip:
            snippets.append(snip)
    if len(snippets) >= 3:
        return f"{snippets[0]}, {snippets[1]}, and {snippets[2]}—{tail}"
    if len(snippets) == 2:
        return f"{snippets[0]} and {snippets[1]}—{tail}"
    return edition_hook_for_count(edition, len(stories))


def generate_briefing_script(
    stories: list[NewsStory],
    channel: ChannelConfig,
    *,
    edition: EditionSpec | None = None,
    previous_hooks: list[str] | None = None,
    target_stories: int = 3,
    extra_feedback: str = "",
    model: str = _DEFAULT_MODEL,
) -> BriefingScript:
    """Synthesize a crisp edition-branded 44-65s multi-story (3-5) editorial briefing with stakes-first hook & concrete copy."""
    selected = stories[: max(3, min(5, target_stories))]
    if len(selected) < 3:
        raise ValueError(f"Briefing requires at least 3 distinct stories, got {len(selected)}")

    story_blocks: list[str] = []
    for idx, st in enumerate(selected, 1):
        src_names = " / ".join(s.name for s in st.sources[:2])
        c_names = [c.name for iso in st.countries if (c := get_country(iso)) is not None]
        story_blocks.append(
            f"STORY {idx} (id={st.id}, region={st.region}, countries={', '.join(c_names) or 'Global'}, sources={src_names}):\n"
            f"Headline: {st.headline}\n"
            f"Source excerpt: {(st.full_text or st.summary)[:1400]}\n"
        )

    signoff = _default_signoff(channel, edition=edition)
    brand_title = edition.title if edition else channel.name
    min_w, max_w = edition_word_budget(edition, len(selected))
    edition_focus = edition.editorial_focus if edition else "Top global developments reshaping geopolitics, security, and markets."
    target_window = "52-64" if len(selected) >= 4 else "44-55"
    if len(selected) == 3:
        narration_style = (
            "EXACTLY **2 crisp sentences** (34 to 42 words) in plain, direct broadcast English:\n"
            "     * Sentence 1: Concrete facts from the source (exact numbers, named companies/agencies/products/missions, and key actors!).\n"
            "     * Sentence 2: Hard real-world stakes or viewer takeaway (ZERO vague filler like 'various measures' or 'research secrets'!)."
        )
    elif len(selected) == 4:
        narration_style = (
            "Tight **1 punchy factual headline sentence + 1 concrete 'why it matters' clause** (26 to 34 words total):\n"
            "     * Pull exact numbers, named companies/agencies/missions, and concrete stakes directly from the source — zero vague filler!"
        )
    else:
        narration_style = (
            "Ultra-tight **1 punchy factual headline sentence + 1 concrete 'why it matters' clause** (21 to 28 words total):\n"
            "     * Pull exact numbers, named companies/agencies/missions, and concrete stakes directly from the source — zero vague filler!"
        )

    lang_rule = (
        "Write hook_text, short_headline, data_callout, and narration_text in clear Devanagari Hindi "
        "(keep region_tag in English uppercase: MIDDLE EAST, EUROPE, ASIA, OCEANIA, AMERICAS, AFRICA, GLOBAL; "
        "keep visual_entities and visual_prompt_or_map_focus in English)."
        if channel.language == "hi"
        else "Write all copy in crisp, punchy international broadcast English."
    )
    hooks_rule = f"Avoid repeating these recent hooks: {previous_hooks[:4]}" if previous_hooks else ""
    feedback_block = f"\nCORRECTION FROM PREVIOUS PASS: {extra_feedback}\n" if extra_feedback else ""
    ed_close = (
        edition.hook_close
        if (edition and edition.hook_close)
        else (
            "here's your AI & Tech Pulse."
            if (edition and edition.id == "morning")
            else (
                "here's your Wallet & Scam Alert."
                if (edition and edition.id == "afternoon")
                else "here's Weird Science & Space."
            )
        )
    )

    prompt = f"""You are the senior executive producer for {brand_title}, writing a tight {target_window} second vertical news briefing covering {len(selected)} distinct high-interest stories.
EDITION FOCUS: {edition_focus}

STRICT EDITORIAL RULES:
1. TOTAL SPOKEN WORD COUNT (hook_text + all narration_text + signoff_text): MUST be **{min_w} to {max_w} words**!
2. hook_text (0:00-0:03.5): ONE rapid, high-stakes 1-sentence blitz (12 to 20 words) that IMMEDIATELY teases the sharpest concrete stakes from the actual stories, ending with "—{ed_close}"
   - Example formula: "OpenAI drops a new voice model, a viral bank scam drains thousands, and NASA spots a hidden ocean moon—{ed_close}"
   - STRICTLY BANNED OPENINGS: NEVER write generic table-of-contents lines like "three overnight shifts shaping the world today", "3 fast-moving updates", "the 4 biggest stories that defined today", "According to", "Welcome to", or "Today in the news"!
3. For EACH of the {len(selected)} stories below, synthesize an original summary grounded ONLY in the provided source excerpts (never invent numbers or facts!):
   - region_tag: MUST be accurately one of "MIDDLE EAST", "EUROPE", "ASIA", "OCEANIA", "AMERICAS", "AFRICA", "GLOBAL" (NOTE: Australia & New Zealand are ALWAYS "OCEANIA", NEVER "ASIA"!)
   - short_headline: punchy editorial headline, strictly **4 to 7 words** (complete words only, zero clipping!)
   - data_callout: ONE concrete figure, product/mission name, or hard takeaway badge <= 20 chars (e.g. "$4.2B FINE", "12M ACCOUNTS", "NEW JWST FIND", "200% FASTER").
     * STRICTLY BANNED GENERIC TAGS: NEVER use vague category labels like "NEW UPDATE", "BREAKING NEWS", "GLOBAL UPDATE", "TECH NEWS", or "MAJOR SHIFT"!
   - visual_entities: 2-3 exact named people, companies, products, spacecraft, or places from the story for strict photo verification (e.g. ["Nvidia", "Jensen Huang", "Blackwell GPU"])
   - visual_prompt_or_map_focus: 2-4 clean English keywords matching the primary entity/subject
   - tone: one of "serious" (scams, breaches, recalls, outages, crises), "alert" (warnings, price hikes, lawsuits, breaking launches), or "confident" (scientific discoveries, tech breakthroughs)
   - narration_text: {narration_style}
     * Never start narration_text with "According to".
     * NEVER use vague AI filler like "sensitive technology timetables", "research secrets", "various measures", or "certain officials" — cite exact figures, named agreements/committees, and concrete stakes from the source!
4. signoff_text: MUST be exactly: "{signoff}"
5. {lang_rule}
{hooks_rule}{feedback_block}

SOURCE STORIES:
{"".join(story_blocks)}

Return ONLY valid JSON:
{{
  "hook_text": "...",
  "stories": [
    {{
      "story_id": "{selected[0].id}",
      "region_tag": "{selected[0].region}",
      "short_headline": "...",
      "data_callout": "...",
      "visual_entities": ["...", "..."],
      "visual_prompt_or_map_focus": "...",
      "tone": "serious",
      "narration_text": "..."
    }}
  ],
  "signoff_text": "{signoff}"
}}"""

    raw = dict(_call_gemini_json(prompt, model=model))
    raw_stories = list(raw.get("stories") or [])

    built_stories: list[BriefingStory] = []
    for idx, src_story in enumerate(selected):
        item: dict[str, Any] = {}
        for cand in raw_stories:
            if isinstance(cand, dict) and str(cand.get("story_id") or "").strip() == src_story.id:
                item = cand
                break
        if not item and idx < len(raw_stories) and isinstance(raw_stories[idx], dict):
            item = raw_stories[idx]

        # Authoritative headline-first country-to-region reconciliation (NEVER allow AU->ASIA or pronoun 'us'->US!)
        auth_region, auth_countries = infer_region_and_countries(
            src_story.headline,
            f"{src_story.summary} {src_story.full_text[:400]}",
        )
        countries = list(src_story.countries or auth_countries)
        llm_reg = str(item.get("region_tag") or "").strip().upper()
        if countries:
            if any(validate_country_region(iso, auth_region) for iso in countries):
                region = auth_region
            elif src_story.region in _VALID_REGIONS and any(
                validate_country_region(iso, src_story.region) for iso in countries
            ):
                region = src_story.region  # type: ignore[assignment]
            else:
                primary_c = get_country(countries[0])
                region = primary_c.region if primary_c is not None else auth_region
        elif llm_reg in _VALID_REGIONS:
            region = llm_reg  # type: ignore[assignment]
        else:
            region = auth_region

        headline_raw = _strip_forbidden_debug(str(item.get("short_headline") or src_story.headline))
        short_headline = _truncate_words_clean(headline_raw, max_words=8, max_chars=52)
        if not short_headline:
            short_headline = _truncate_words_clean(src_story.headline, max_words=8, max_chars=52)

        raw_vis_ents = item.get("visual_entities") or []
        vis_entities = [
            _strip_forbidden_debug(str(e))
            for e in raw_vis_ents
            if isinstance(e, str) and len(str(e).strip()) >= 3
        ][:4]
        if not vis_entities:
            vis_entities = [c.name for iso in countries if (c := get_country(iso)) is not None]
        vis_query = _strip_forbidden_debug(str(item.get("visual_prompt_or_map_focus") or (vis_entities[0] if vis_entities else short_headline)))

        callout_raw = _strip_forbidden_debug(str(item.get("data_callout") or "")).upper()
        callout = _truncate_words_clean(callout_raw, max_words=3, max_chars=22)
        if _is_generic_callout(callout):
            callout = _rescue_concrete_callout(
                src_story.headline,
                f"{src_story.summary} {src_story.full_text[:500]}",
                vis_entities,
                region,
            )

        narr_raw = _strip_forbidden_debug(str(item.get("narration_text") or ""))
        narr_raw = _enforce_no_weak_opening(
            narr_raw,
            f"{short_headline} marks a major development in {region.title()}. Officials warn the shift carries wider international consequences.",
        )
        narr_raw = _ensure_country_context_in_sentence_1(narr_raw, countries, language=channel.language)

        raw_tone = str(item.get("tone") or "").strip().lower()
        inferred_tone = _infer_story_tone(f"{short_headline} {narr_raw}")
        # Never allow a war/strike/casualty story to be downgraded to 'confident'
        if inferred_tone == "serious":
            tone: Literal["serious", "alert", "confident"] = "serious"
        elif raw_tone in _VALID_TONES:
            tone = raw_tone  # type: ignore[assignment]
        else:
            tone = inferred_tone

        src_items = [SourceItem(name=s.name, url=s.url) for s in src_story.sources]
        badge = _clean_source_badge(src_items)

        built_stories.append(
            BriefingStory(
                story_id=src_story.id,
                region_tag=region,
                countries=countries,
                accent_color=REGION_COLORS[region],
                short_headline=short_headline,
                data_callout=callout,
                source_badge=badge,
                visual_prompt_or_map_focus=vis_query or short_headline,
                visual_entities=vis_entities,
                tone=tone,
                is_update=short_headline.upper().startswith("UPDATE:"),
                narration_text=narr_raw,
                sources=src_items,
            )
        )

    fallback_hook = _build_concrete_stakes_hook(built_stories, edition, language=channel.language)
    raw_hook = _strip_forbidden_debug(str(raw.get("hook_text") or ""))
    hook_text = fallback_hook if _is_sleepy_hook(raw_hook) else raw_hook

    return BriefingScript(
        edition=edition.id if edition else "evening",
        hook_text=hook_text,
        stories=built_stories,
        signoff_text=signoff,
    )


def verify_briefing_script(
    briefing: BriefingScript,
    source_stories: list[NewsStory],
    model: str = _DEFAULT_MODEL,
) -> VerificationResult:
    """Verify every factual claim across the multi-story briefing against the clustered source excerpts."""
    source_corpus = "\n\n".join(
        f"[{st.id}] {st.headline}\n{(st.full_text or st.summary)[:1800]}"
        for st in source_stories
    )
    prompt = f"""Compare this multi-story NEWS BRIEFING against the SOURCE EXCERPTS below.
List the key factual claims made across the stories and mark each "supported" if grounded in the source excerpts (including standard paraphrasing/synthesis), otherwise "unsupported".
Ignore generic transition lines or the branded sign-off.
Return ONLY valid JSON: {{"claims": [{{"claim": "...", "status": "supported|unsupported"}}]}}

NEWS BRIEFING:
{briefing.full_spoken_script}

SOURCE EXCERPTS:
{source_corpus[:7500]}
"""
    data = dict(_call_gemini_json(prompt, model=model))
    clean_claims: list[dict[str, str]] = []
    for item in data.get("claims") or []:
        if isinstance(item, dict) and str(item.get("claim") or "").strip():
            st = str(item.get("status") or "unsupported").strip().lower()
            clean_claims.append({
                "claim": str(item["claim"]).strip(),
                "status": "supported" if st == "supported" else "unsupported",
            })
    data["claims"] = clean_claims
    return VerificationResult.model_validate(data)


def write_and_verify_briefing(
    stories: list[NewsStory],
    channel: ChannelConfig,
    *,
    edition: EditionSpec | None = None,
    previous_hooks: list[str] | None = None,
    target_stories: int = 3,
    extra_feedback: str = "",
    model: str = _DEFAULT_MODEL,
) -> tuple[BriefingScript | None, VerificationResult | None]:
    """Generate and fact-check a 44-65s edition-branded multi-story (3-5) briefing with 1 guided rewrite."""
    feedback = extra_feedback
    last_ver: VerificationResult | None = None
    n_target = max(3, min(5, min(target_stories, len(stories))))
    min_w, max_w = edition_word_budget(edition, n_target)

    for attempt in range(2):
        briefing = generate_briefing_script(
            stories,
            channel,
            edition=edition,
            previous_hooks=previous_hooks,
            target_stories=n_target,
            extra_feedback=feedback,
            model=model,
        )
        wc = briefing.total_word_count
        ver = verify_briefing_script(briefing, stories[:n_target], model=model)
        last_ver = ver

        issues: list[str] = []
        if wc < min_w - 8:
            issues.append(f"Total word count was {wc} (too short for target pacing; expand to {min_w}-{max_w} words).")
        elif wc > max_w + 10:
            issues.append(f"Total word count was {wc} (too long for runtime cap; tighten to {min_w}-{max_w} words).")
        if _is_sleepy_hook(briefing.hook_text):
            issues.append("Replace generic table-of-contents hook with a concrete 1-sentence stakes blitz naming the actual stories.")
        for st in briefing.stories:
            if _is_generic_callout(st.data_callout):
                issues.append(f"Replace generic callout '{st.data_callout}' with a concrete figure, treaty, or hard takeaway.")
            low_n = st.narration_text.lower()
            for filler in BANNED_VAGUE_FILLER_PHRASES:
                if filler in low_n:
                    issues.append(f"Remove vague AI filler '{filler}' and cite concrete facts from the source.")
        if not ver.all_supported:
            bad = [c.claim for c in ver.claims if c.status != "supported"][:3]
            issues.append(f"Remove or ground unsupported claims: {bad}")

        if not issues:
            return briefing, ver
        if attempt == 0:
            feedback = " ".join(issues)
            log.warning("Briefing verification pass 1 failed (%s); rewriting once...", feedback)
        else:
            if ver.all_supported and (min_w - 18) <= wc <= (max_w + 18):
                return briefing, ver
            log.warning("Briefing verification failed after rewrite: %s", issues)
    return None, last_ver
