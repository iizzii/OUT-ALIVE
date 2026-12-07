"""Single-story 30-40s Cyber, Scams & Tech Alerts script generator with deterministic QA."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from src.scraper import AlertStory

MIN_WORDS = 65
MAX_WORDS = 110
TARGET_MIN_WORDS = 75
TARGET_MAX_WORDS = 100
MAX_LOWER_THIRD_CHARS = 42

_FORBIDDEN_ABSTRACT_WORDS: frozenset[str] = frozenset({
    "regulation", "cybersecurity", "economy", "security", "vulnerability", "breach",
    "privacy", "threat", "lawsuit", "policy", "finance", "fraud", "scam", "hack",
    "technology", "software", "data", "internet", "network", "attack", "warning",
    "alert", "crime", "news", "update", "phishing", "malware", "ransomware",
})

_FALLBACK_CONCRETE_QUERIES: tuple[str, ...] = (
    "smartphone dark",
    "typing laptop",
    "server room",
    "credit card",
    "glowing screen",
    "person phone",
    "padlock metal",
    "office monitor",
)

_GRAMMAR_REPAIRS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bIn United States\b"), "In the United States"),
    (re.compile(r"\bin United States\b"), "in the United States"),
    (re.compile(r"\bIn United Kingdom\b"), "In the United Kingdom"),
    (re.compile(r"\bin United Kingdom\b"), "in the United Kingdom"),
    (re.compile(r"\bIn European Union\b"), "In the European Union"),
    (re.compile(r"\bin European Union\b"), "in the European Union"),
    (re.compile(r"\bIn US\b"), "In the U.S."),
    (re.compile(r"\bIn UK\b"), "In the U.K."),
    (re.compile(r"\s{2,}"), " "),
)


class AlertScript(BaseModel):
    hook: str = Field(..., min_length=12)
    mechanism: str = Field(..., min_length=25)
    action: str = Field(..., min_length=15)
    lower_third_headline: str = Field(..., min_length=6)
    highlight_phrase: str = Field(..., min_length=6)
    alert_badge: str = Field(..., min_length=3)
    pixabay_queries: list[str] = Field(..., min_length=4, max_length=4)

    @property
    def full_narration(self) -> str:
        return " ".join(
            part.strip() for part in (self.hook, self.mechanism, self.action) if part and part.strip()
        )

    @property
    def word_count(self) -> int:
        return len(re.findall(r"[A-Za-z0-9'-]+", self.full_narration))


def _repair_grammar(text: str) -> str:
    out = str(text or "").strip()
    for pat, repl in _GRAMMAR_REPAIRS:
        out = pat.sub(repl, out)
    out = re.sub(r"\s+([.,!?;:])", r"\1", out)
    if out and out[-1] not in ".!?":
        out += "."
    return out


def _trim_headline(text: str, max_chars: int = MAX_LOWER_THIRD_CHARS) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip().strip('"').strip("'")
    if len(clean) <= max_chars:
        return clean
    words = clean.split()
    out = ""
    for w in words:
        cand = f"{out} {w}".strip()
        if len(cand) > max_chars:
            break
        out = cand
    return out or clean[:max_chars].rstrip()


def _sanitize_pixabay_queries(raw_queries: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for q in raw_queries:
        words = [w for w in re.findall(r"[a-zA-Z]+", str(q or "").lower()) if w not in _FORBIDDEN_ABSTRACT_WORDS]
        if 2 <= len(words) <= 3:
            phrase = " ".join(words)
            if phrase not in seen:
                clean.append(phrase)
                seen.add(phrase)
    for fb in _FALLBACK_CONCRETE_QUERIES:
        if len(clean) >= 4:
            break
        if fb not in seen:
            clean.append(fb)
            seen.add(fb)
    return clean[:4]


def _default_badge(story: AlertStory) -> str:
    blob = f"{story.title} {story.summary}".lower()
    if any(k in blob for k in ("scam", "phish", "fraud", "fake", "impersonat")):
        return "SCAM ALERT"
    if any(k in blob for k in ("breach", "leak", "exposed", "stolen")):
        return "DATA BREACH"
    if any(k in blob for k in ("patch", "zero-day", "0-day", "update", "flaw", "vulnerability")):
        return "PATCH NOW"
    return "SECURITY ALERT"


def _extract_highlight_phrase(story: AlertStory, candidate: str) -> str:
    cand = re.sub(r"\s+", " ", str(candidate or "")).strip().strip('"').strip("'")
    words = cand.split()
    if 4 <= len(words) <= 8:
        return cand
    # Fall back to the punchiest 5-7 word slice of the article headline
    h_words = story.title.split()
    if len(h_words) <= 7:
        return " ".join(h_words)
    return " ".join(h_words[:6])


def _gemini_keys() -> list[str]:
    out: list[str] = []
    for env_name in ("GEMINI_API_KEY", "GEMINI_API_KEY1", "GEMINI_API_KEY2", "G_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val and val not in out:
            out.append(val)
    return out


def _call_gemini_json(prompt: str) -> dict[str, Any] | None:
    keys = _gemini_keys()
    if not keys:
        return None
    try:
        from google import genai
        from google.genai import types
    except Exception:
        return None

    models = ("gemini-2.5-flash", "gemini-2.0-flash")
    for model in models:
        for api_key in keys:
            try:
                client = genai.Client(api_key=api_key)
                resp = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.35,
                        response_mime_type="application/json",
                    ),
                )
                raw = (getattr(resp, "text", None) or "").strip()
                if not raw:
                    continue
                if raw.startswith("```"):
                    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
    return None


def _build_prompt(story: AlertStory, feedback: str = "") -> str:
    fb_line = f"\nCORRECTION REQUIRED: {feedback}\n" if feedback else ""
    return f"""You are a senior broadcast producer for NEWS246 Cyber, Scams & Tech Alerts.
Write ONE sharp 30-to-40 second vertical news alert script for this single real story.

SOURCE STORY:
- Source: {story.source_name}
- Published: {story.published_at}
- Headline: {story.title}
- Summary / Excerpt: {story.article_excerpt[:1400]}

STRICT JSON OUTPUT RULES:
1. Total spoken words across hook + mechanism + action MUST be strictly {TARGET_MIN_WORDS} to {TARGET_MAX_WORDS} words (hard bounds 65-110).
2. "hook" (0-5s, ~14-20 words): Urgent consumer-impact opener stating clearly what is at risk right now. Never start with "Welcome to" or "According to".
3. "mechanism" (5-22s, ~38-52 words): Plain-English explanation of how the scam, breach, or tech flaw works using ONLY facts from the source. Include exact numbers/brands if present.
4. "action" (22-36s, ~18-28 words): One concrete protective step viewers should take today, ending with a crisp broadcast sign-off like "Stay ahead of the threat — follow NEWS246 for daily alerts."
5. "lower_third_headline": Max {MAX_LOWER_THIRD_CHARS} characters, punchy uppercase-friendly broadcast headline.
6. "highlight_phrase": Exact 4 to 8 word phrase copied verbatim from the headline or opening summary to highlight visually.
7. "alert_badge": 1-2 word stamp (one of: "SCAM ALERT", "DATA BREACH", "PATCH NOW", "SECURITY ALERT", "TECH ALERT").
8. "pixabay_queries": Array of EXACTLY 4 concrete, physical stock-video search phrases (2-3 words each, e.g. "smartphone dark", "typing laptop", "server room", "credit card"). STRICTLY FORBID abstract words like "cybersecurity", "regulation", "economy", "security", "breach", "fraud", "privacy", "vulnerability", "hack", "scam", "malware".
{fb_line}
Return ONLY valid JSON:
{{
  "hook": "...",
  "mechanism": "...",
  "action": "...",
  "lower_third_headline": "...",
  "highlight_phrase": "...",
  "alert_badge": "SECURITY ALERT",
  "pixabay_queries": ["smartphone dark", "typing laptop", "server room", "credit card"]
}}"""


def _fallback_script(story: AlertStory) -> AlertScript:
    badge = _default_badge(story)
    excerpt_sents = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", story.article_excerpt or story.summary)
        if len(s.strip().split()) >= 6
    ]
    detail = " ".join(excerpt_sents[:2]) if excerpt_sents else story.summary
    detail_words = detail.split()[:46]
    mechanism = _repair_grammar(" ".join(detail_words))
    hook = _repair_grammar(f"Watch out right now: {story.title} is putting everyday users at immediate risk")
    action = (
        "Check your accounts, install the latest security update today, and turn on two-factor authentication. "
        "Stay ahead of the threat — follow NEWS246 for daily alerts."
    )
    return AlertScript(
        hook=hook,
        mechanism=mechanism,
        action=action,
        lower_third_headline=_trim_headline(story.title),
        highlight_phrase=_extract_highlight_phrase(story, ""),
        alert_badge=badge,
        pixabay_queries=list(_FALLBACK_CONCRETE_QUERIES[:4]),
    )


def validate_and_repair_script(script: AlertScript, story: AlertStory) -> AlertScript:
    """Deterministic Python QA gate: grammar repairs, word count bounds, concrete Pixabay queries."""
    hook = _repair_grammar(script.hook)
    mechanism = _repair_grammar(script.mechanism)
    action = _repair_grammar(script.action)
    lower_third = _trim_headline(script.lower_third_headline or story.title, MAX_LOWER_THIRD_CHARS)
    highlight = _extract_highlight_phrase(story, script.highlight_phrase)
    badge_words = re.findall(r"[A-Za-z0-9]+", str(script.alert_badge or "").upper())[:2]
    badge = " ".join(badge_words) if badge_words else _default_badge(story)
    queries = _sanitize_pixabay_queries(script.pixabay_queries)

    repaired = AlertScript(
        hook=hook,
        mechanism=mechanism,
        action=action,
        lower_third_headline=lower_third,
        highlight_phrase=highlight,
        alert_badge=badge,
        pixabay_queries=queries,
    )

    wc = repaired.word_count
    if wc > MAX_WORDS:
        # Trim mechanism cleanly on sentence/word boundary to stay <= MAX_WORDS
        excess = wc - TARGET_MAX_WORDS
        m_words = repaired.mechanism.split()
        if len(m_words) > excess + 18:
            repaired.mechanism = _repair_grammar(" ".join(m_words[:-excess]))
    elif wc < MIN_WORDS:
        pad = f" {story.source_name} confirms the issue is actively affecting users right now and urges immediate caution."
        repaired.mechanism = _repair_grammar(repaired.mechanism.rstrip(".") + "." + pad)

    final_wc = repaired.word_count
    if not (MIN_WORDS <= final_wc <= MAX_WORDS):
        raise ValueError(f"Script word count {final_wc} outside strict [{MIN_WORDS}, {MAX_WORDS}] range.")
    if len(repaired.pixabay_queries) != 4 or any(not q.strip() for q in repaired.pixabay_queries):
        raise ValueError(f"Invalid pixabay_queries: {repaired.pixabay_queries}")
    return repaired


def generate_alert_script(story: AlertStory) -> AlertScript:
    """Generate and deterministically QA-verify a 30-40s single-story alert script."""
    usable_words = len(re.findall(r"[A-Za-z0-9]+", f"{story.title} {story.summary} {story.article_excerpt}"))
    if usable_words < 12:
        raise ValueError(f"Story '{story.title}' lacks usable text ({usable_words} words < 12); aborting fast.")

    feedback = ""
    for attempt in range(2):
        raw = _call_gemini_json(_build_prompt(story, feedback=feedback))
        if raw is None:
            break
        try:
            cand = AlertScript.model_validate({
                "hook": str(raw.get("hook") or ""),
                "mechanism": str(raw.get("mechanism") or ""),
                "action": str(raw.get("action") or ""),
                "lower_third_headline": str(raw.get("lower_third_headline") or story.title),
                "highlight_phrase": str(raw.get("highlight_phrase") or ""),
                "alert_badge": str(raw.get("alert_badge") or _default_badge(story)),
                "pixabay_queries": list(raw.get("pixabay_queries") or []),
            })
            wc = cand.word_count
            if attempt == 0 and not (MIN_WORDS <= wc <= MAX_WORDS):
                feedback = f"Previous draft had {wc} words; MUST be strictly between {TARGET_MIN_WORDS} and {TARGET_MAX_WORDS} words."
                continue
            return validate_and_repair_script(cand, story)
        except Exception as exc:
            feedback = f"Previous JSON failed validation ({exc}); return valid JSON matching all fields."
            continue

    return validate_and_repair_script(_fallback_script(story), story)
