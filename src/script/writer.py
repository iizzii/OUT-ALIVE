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
from src.news.fetcher import REGION_COLORS, NewsStory, infer_region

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

BANNED_OPENING_PREFIXES: tuple[str, ...] = (
    "according to",
    "today in the news",
    "welcome to news246",
    "welcome to ",
    "i'm your news",
    "im your news",
    "hello and welcome",
    "in today's news",
)

FORBIDDEN_DEBUG_STRINGS: tuple[str, ...] = (
    "generated data card",
    "image: generated",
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
    region_tag: Literal["EUROPE", "ASIA", "MIDDLE EAST", "AMERICAS", "AFRICA", "GLOBAL"]
    accent_color: str
    short_headline: str
    data_callout: str
    source_badge: str
    visual_prompt_or_map_focus: str
    narration_text: str
    sources: list[SourceItem] = Field(default_factory=list)


class BriefingScript(BaseModel):
    """Complete 3-4 story 45-60s Global News Briefing script."""

    hook_text: str
    stories: list[BriefingStory] = Field(..., min_length=3, max_length=4)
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


def _default_signoff(channel: ChannelConfig) -> str:
    if channel.language == "hi":
        return f"यह था आपका {channel.name} ब्रीफिंग। कल के अपडेट के लिए फॉलो करें।"
    return f"That's your {channel.name} Briefing. Follow for tomorrow's update."


def generate_briefing_script(
    stories: list[NewsStory],
    channel: ChannelConfig,
    *,
    previous_hooks: list[str] | None = None,
    target_stories: int = 3,
    extra_feedback: str = "",
    model: str = _DEFAULT_MODEL,
) -> BriefingScript:
    """Synthesize a crisp 45-60s (135-160 words) multi-story editorial briefing from clustered stories."""
    selected = stories[: max(3, min(4, target_stories))]
    if len(selected) < 3:
        raise ValueError(f"Briefing requires at least 3 distinct stories, got {len(selected)}")

    story_blocks: list[str] = []
    for idx, st in enumerate(selected, 1):
        src_names = " / ".join(s.name for s in st.sources[:2])
        story_blocks.append(
            f"STORY {idx} (id={st.id}, suggested_region={st.region}, sources={src_names}):\n"
            f"Headline: {st.headline}\n"
            f"Source excerpt: {(st.full_text or st.summary)[:1400]}\n"
        )

    signoff = _default_signoff(channel)
    per_story_words = "34 to 42" if len(selected) == 3 else "26 to 33"
    lang_rule = (
        "Write hook_text, short_headline, data_callout, and narration_text in clear Devanagari Hindi "
        "(keep region_tag in English uppercase: EUROPE, ASIA, MIDDLE EAST, AMERICAS, AFRICA, GLOBAL; "
        "keep visual_prompt_or_map_focus in English for Wikimedia Commons search)."
        if channel.language == "hi"
        else "Write all copy in crisp, punchy broadcast English."
    )
    hooks_rule = f"Avoid repeating these recent hooks: {previous_hooks[:4]}" if previous_hooks else ""
    feedback_block = f"\nCORRECTION FROM PREVIOUS PASS: {extra_feedback}\n" if extra_feedback else ""

    prompt = f"""You are the senior executive producer for {channel.name}, writing a tight 50-55 second vertical news briefing covering {len(selected)} distinct world stories.

STRICT EDITORIAL RULES:
1. TOTAL SPOKEN WORD COUNT (hook_text + all narration_text + signoff_text): MUST be **135 to 160 words**!
2. hook_text (0:00-0:03): ONE punchy stakes-first line (7 to 12 words).
   - STRICTLY BANNED OPENINGS: NEVER start with "According to", "Today in the news", "Welcome to", "I'm your news", or any outlet name!
   - Example energy: "Three major global shifts just reshaped energy, trade, and security."
3. For EACH of the {len(selected)} stories below, synthesize an original summary grounded ONLY in the provided source excerpts (never copy a single outlet verbatim, never invent numbers or facts!):
   - region_tag: one of "EUROPE", "ASIA", "MIDDLE EAST", "AMERICAS", "AFRICA", "GLOBAL"
   - short_headline: punchy editorial headline, strictly **4 to 7 words** (never cut off mid-word!)
   - data_callout: ONE high-impact number, vote, or key fact badge <= 20 chars (e.g. "1,000+ DRONES", "18-3 VOTE", "$1.7B DEAL", "UN TRIBUNAL")
   - visual_prompt_or_map_focus: 2-4 clean English search keywords for Wikimedia Commons photography (e.g. "United Nations Geneva hall", "Falkland Islands coast")
   - narration_text: EXACTLY **2 crisp sentences** ({per_story_words} words):
     * Sentence 1: What just happened (concrete, specific).
     * Sentence 2: Why it matters globally (stakes/consequence).
     * Never start narration_text with "According to".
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
      "region_tag": "EUROPE",
      "short_headline": "...",
      "data_callout": "...",
      "visual_prompt_or_map_focus": "...",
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
        # Match by story_id first, else positional
        for cand in raw_stories:
            if isinstance(cand, dict) and str(cand.get("story_id") or "").strip() == src_story.id:
                item = cand
                break
        if not item and idx < len(raw_stories) and isinstance(raw_stories[idx], dict):
            item = raw_stories[idx]

        reg_raw = str(item.get("region_tag") or src_story.region or "GLOBAL").strip().upper()
        region = reg_raw if reg_raw in _VALID_REGIONS else infer_region(src_story.headline)
        if region not in _VALID_REGIONS:
            region = "GLOBAL"

        headline_raw = _strip_forbidden_debug(str(item.get("short_headline") or src_story.headline))
        short_headline = _truncate_words_clean(headline_raw, max_words=8, max_chars=52)
        if not short_headline:
            short_headline = _truncate_words_clean(src_story.headline, max_words=8, max_chars=52)

        callout_raw = _strip_forbidden_debug(str(item.get("data_callout") or "")).upper()
        callout = _truncate_words_clean(callout_raw, max_words=3, max_chars=22)
        if not callout:
            callout = f"{region} UPDATE"

        narr_raw = _strip_forbidden_debug(str(item.get("narration_text") or ""))
        narr_raw = _enforce_no_weak_opening(
            narr_raw,
            f"{short_headline} marks a significant shift in {region.title()}. Officials warn the development carries wider global consequences.",
        )

        vis_query = _strip_forbidden_debug(str(item.get("visual_prompt_or_map_focus") or short_headline))
        src_items = [SourceItem(name=s.name, url=s.url) for s in src_story.sources]
        badge = _clean_source_badge(src_items)

        built_stories.append(
            BriefingStory(
                story_id=src_story.id,
                region_tag=region,  # type: ignore[arg-type]
                accent_color=REGION_COLORS[region],
                short_headline=short_headline,
                data_callout=callout,
                source_badge=badge,
                visual_prompt_or_map_focus=vis_query or short_headline,
                narration_text=narr_raw,
                sources=src_items,
            )
        )

    fallback_hook = (
        f"आज की {len(built_stories)} बड़ी खबरें जो दुनिया को प्रभावित कर रही हैं।"
        if channel.language == "hi"
        else f"{len(built_stories)} major global developments reshaping diplomacy, security, and markets right now."
    )
    hook_text = _enforce_no_weak_opening(_strip_forbidden_debug(str(raw.get("hook_text") or "")), fallback_hook)

    return BriefingScript(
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
    previous_hooks: list[str] | None = None,
    target_stories: int = 3,
    extra_feedback: str = "",
    model: str = _DEFAULT_MODEL,
) -> tuple[BriefingScript | None, VerificationResult | None]:
    """Generate and fact-check a 45-60s (135-160 words) multi-story briefing with 1 guided rewrite."""
    feedback = extra_feedback
    last_ver: VerificationResult | None = None
    for attempt in range(2):
        briefing = generate_briefing_script(
            stories,
            channel,
            previous_hooks=previous_hooks,
            target_stories=target_stories,
            extra_feedback=feedback,
            model=model,
        )
        wc = briefing.total_word_count
        ver = verify_briefing_script(briefing, stories[:target_stories], model=model)
        last_ver = ver

        issues: list[str] = []
        if wc < 130:
            issues.append(f"Total word count was {wc} (too short for 45-60s target; expand to 138-158 words).")
        elif wc > 168:
            issues.append(f"Total word count was {wc} (too long for 60s; tighten to 135-155 words).")
        if not ver.all_supported:
            bad = [c.claim for c in ver.claims if c.status != "supported"][:3]
            issues.append(f"Remove or ground unsupported claims: {bad}")

        if not issues:
            return briefing, ver
        if attempt == 0:
            feedback = " ".join(issues)
            log.warning("Briefing verification pass 1 failed (%s); rewriting once...", feedback)
        else:
            # Accept on pass 2 only if factually grounded and within safe runtime bounds (120..172w)
            if ver.all_supported and 120 <= wc <= 172:
                return briefing, ver
            log.warning("Briefing verification failed after rewrite: %s", issues)
    return None, last_ver
