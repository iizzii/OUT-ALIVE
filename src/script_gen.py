"""Single-story 30-40s Cyber, Scams & Tech Alerts script generator with deterministic QA."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from src.scraper import AlertStory

MIN_WORDS = 65
MAX_WORDS = 110
TARGET_MIN_WORDS = 75
TARGET_MAX_WORDS = 100
MAX_LOWER_THIRD_CHARS = 42
MAX_TAKEAWAY_WORDS = 5
SIGN_OFF = "Stay ahead of the threat \u2014 follow NEWS246 for daily alerts."

_GEMINI_KEY_ENVS: tuple[str, ...] = (
    "GEMINI_API_KEY", "GEMINI_API_KEY1", "GEMINI_API_KEY2", "GOOGLE_API_KEY", "G_API_KEY",
)
_GEMINI_MODELS: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest")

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

_ADMIN_KW: tuple[str, ...] = (
    "exchange server", "server", "enterprise", "admin", "cisa", "sharepoint", "vpn", "firewall",
    "kubernetes", "active directory", "cve-", "on-premises", "on-prem", "ivanti", "fortinet", "citrix",
    "cisco", "palo alto", "hypervisor", "vmware", "ssh", "supply chain", "npm", "pypi", "docker",
    "github actions", "windows server", "zero-day", "0-day", "remote code execution",
)
_CONSUMER_KW: tuple[str, ...] = (
    "iphone", "android", "whatsapp", "bank", "scam", "phishing", "smishing", "text message", "sms",
    "gift card", "shopping", "instagram", "facebook", "tiktok", "consumers", "your account",
    "crypto wallet", "paypal", "venmo", "delivery", "tickets", "dating", "romance",
)
_CREDENTIAL_KW: tuple[str, ...] = (
    "phishing", "smishing", "credential", "password", "account takeover", "infostealer", "stolen login",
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


def _log(msg: str) -> None:
    print(f"[script_gen] {msg}", flush=True)


class AlertScript(BaseModel):
    hook: str = Field(..., min_length=12)
    mechanism: str = Field(..., min_length=25)
    action: str = Field(..., min_length=15)
    lower_third_headline: str = Field(..., min_length=6)
    highlight_phrase: str = Field(..., min_length=6)
    alert_badge: str = Field(..., min_length=3)
    pixabay_queries: list[str] = Field(..., min_length=4, max_length=4)
    key_takeaways: list[str] = Field(default_factory=list)

    @property
    def full_narration(self) -> str:
        return " ".join(
            part.strip() for part in (self.hook, self.mechanism, self.action) if part and part.strip()
        )

    @property
    def word_count(self) -> int:
        return len(re.findall(r"[A-Za-z0-9'-]+", self.full_narration))


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------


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
    out = ""
    for w in clean.split():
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


def _story_blob(story: AlertStory) -> str:
    return f" {story.title} {story.summary} {story.article_excerpt[:900]} ".lower()


def _audience(story: AlertStory) -> str:
    """Classify the real target audience of the flaw: 'admin' (IT/servers), 'consumer', or 'general'."""
    blob = _story_blob(story)
    admin = sum(1 for k in _ADMIN_KW if k in blob)
    consumer = sum(1 for k in _CONSUMER_KW if k in blob)
    if admin > consumer and admin >= 1:
        return "admin"
    if consumer >= 1 and consumer >= admin:
        return "consumer"
    return "general"


def _default_badge(story: AlertStory) -> str:
    blob = _story_blob(story)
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
    h_words = story.title.split()
    if len(h_words) <= 7:
        return " ".join(h_words)
    return " ".join(h_words[:6])


def _brand_name(story: AlertStory) -> str:
    dom = (story.company_domain or "").lower().removeprefix("www.")
    stem = dom.split(".")[0] if dom else ""
    return stem.title() if stem else ""


def _trim_words(text: str, n: int = MAX_TAKEAWAY_WORDS) -> str:
    clean = re.sub(r"[\s]+", " ", str(text or "")).strip().strip("-\u2022*").strip().rstrip(".,;:!")
    return " ".join(clean.split()[:n])


def _fallback_takeaways(story: AlertStory) -> list[str]:
    blob = _story_blob(story)
    aud = _audience(story)
    brand = _brand_name(story)
    item1 = f"Affects {brand}" if brand and brand.lower() not in story.source_name.lower().replace(" ", "") else "Newly disclosed threat"
    if "exploit" in blob:
        item2 = "Actively exploited now"
    elif any(k in blob for k in ("breach", "leak", "exposed", "stolen")):
        item2 = "Sensitive data exposed"
    elif any(k in blob for k in ("scam", "phish", "fraud")):
        item2 = "Scam spreading right now"
    else:
        item2 = f"Reported by {story.source_name}"
    item3 = {
        "admin": "Apply vendor patch ASAP",
        "consumer": "Verify before you click",
        "general": "Install updates today",
    }[aud]
    return [_trim_words(item1), _trim_words(item2), _trim_words(item3)]


def _sanitize_takeaways(raw: list[str], story: AlertStory) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        t = _trim_words(str(item))
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
        if len(out) == 3:
            break
    for fb in _fallback_takeaways(story):
        if len(out) >= 3:
            break
        if fb.lower() not in {x.lower() for x in out}:
            out.append(fb)
    return out[:3]


# ---------------------------------------------------------------------------
# LLM call (loud failure logging)
# ---------------------------------------------------------------------------


def _gemini_keys() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for env_name in _GEMINI_KEY_ENVS:
        val = os.environ.get(env_name, "").strip()
        if val and val not in seen:
            out.append((env_name, val))
            seen.add(val)
    return out


def _redact(text: str, keys: list[tuple[str, str]]) -> str:
    out = str(text)
    for _n, k in keys:
        out = out.replace(k, "[REDACTED]")
    return out


def _call_gemini_json(prompt: str) -> dict[str, Any] | None:
    keys = _gemini_keys()
    if not keys:
        _log(f"LLM SKIPPED: no Gemini key found in env (checked {', '.join(_GEMINI_KEY_ENVS)}).")
        return None
    try:
        from google import genai
        from google.genai import types
    except Exception as exc:
        _log(f"LLM SKIPPED: google-genai import failed: {type(exc).__name__}: {exc}")
        return None

    for model in _GEMINI_MODELS:
        for env_name, api_key in keys:
            for attempt in range(2):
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
                        _log(f"LLM EMPTY response model={model} key={env_name}")
                        break
                    if raw.startswith("```"):
                        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        _log(f"LLM OK model={model} key={env_name}")
                        return data
                    _log(f"LLM BAD JSON shape model={model} key={env_name}: {type(data).__name__}")
                    break
                except Exception as exc:
                    code = getattr(exc, "code", None) or getattr(exc, "status_code", None) or ""
                    _log(
                        f"LLM CALL FAILED model={model} key={env_name} attempt={attempt + 1} status={code} "
                        f"{type(exc).__name__}: {_redact(str(exc), keys)[:320]}"
                    )
                    if attempt == 0 and str(code) in ("429", "503"):
                        time.sleep(3)
                        continue
                    break
    _log("LLM FAILED on every model/key combination -> using deterministic extractive fallback script.")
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

AUDIENCE RULE (critical): First decide who is REALLY affected by this story (e.g. IT admins running Exchange/VPN/servers,
developers, enterprise defenders, or everyday phone/bank/social-media users). Write the hook, mechanism and action for THAT audience only.
- Never tell everyday viewers to "turn on two-factor authentication" or "check your bank" unless the story is genuinely about credential theft, phishing or account takeover.
- For admin/enterprise flaws, the action is for people who run the affected product (patch, restrict access, review logs).
- NEVER paste the raw RSS headline into a sentence. Rewrite everything in natural spoken broadcast English with correct grammar.
- Do not use filler like "Watch out right now" or "putting everyday users at immediate risk" unless literally true.

STRICT JSON OUTPUT RULES:
1. Total spoken words across hook + mechanism + action MUST be strictly {TARGET_MIN_WORDS} to {TARGET_MAX_WORDS} words (hard bounds 65-110).
2. "hook" (0-5s, ~14-20 words): Urgent opener stating plainly WHO is at risk and WHAT is at risk right now.
3. "mechanism" (5-22s, ~38-52 words): Plain-English explanation of how the flaw/scam/breach works using ONLY facts from the source. Include exact product names, versions and numbers if present.
4. "action" (22-36s, ~18-28 words): One concrete protective step for the real audience, ending with the sign-off: "{SIGN_OFF}"
5. "lower_third_headline": Max {MAX_LOWER_THIRD_CHARS} characters, punchy broadcast headline.
6. "highlight_phrase": Exact 4 to 8 word phrase copied verbatim from the headline or opening summary.
7. "alert_badge": 1-2 word stamp (one of: "SCAM ALERT", "DATA BREACH", "PATCH NOW", "SECURITY ALERT", "TECH ALERT").
8. "key_takeaways": Array of EXACTLY 3 ultra-short bullets, MAX 5 words each, for an on-screen summary card
   (e.g. ["Affects Exchange Server SE", "Hijacks OWA sessions", "Apply Microsoft patch ASAP"]).
9. "pixabay_queries": Array of EXACTLY 4 concrete, physical stock-video search phrases (2-3 words each, e.g. "smartphone dark", "typing laptop", "server room", "credit card"). STRICTLY FORBID abstract words like "cybersecurity", "regulation", "economy", "security", "breach", "fraud", "privacy", "vulnerability", "hack", "scam", "malware".
{fb_line}
Return ONLY valid JSON:
{{
  "hook": "...",
  "mechanism": "...",
  "action": "...",
  "lower_third_headline": "...",
  "highlight_phrase": "...",
  "alert_badge": "SECURITY ALERT",
  "key_takeaways": ["...", "...", "..."],
  "pixabay_queries": ["server room", "typing laptop", "smartphone dark", "office monitor"]
}}"""


# ---------------------------------------------------------------------------
# Deterministic extractive fallback (no generic boilerplate)
# ---------------------------------------------------------------------------


def _sentences(text: str) -> list[str]:
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", str(text or "")).strip())]
    return [s for s in parts if len(s.split()) >= 6]


def _lead_sentence(sentence: str, max_words: int = 22) -> str:
    words = sentence.split()
    if len(words) <= max_words:
        return _repair_grammar(sentence)
    head = " ".join(words[:max_words])
    comma = head.rfind(",")
    if comma > len(head) * 0.5:
        head = head[:comma]
    return _repair_grammar(head.rstrip(",;:"))


def _fallback_action(story: AlertStory) -> str:
    aud = _audience(story)
    blob = _story_blob(story)
    if aud == "admin":
        core = "If you run the affected systems, install the vendor's security update today and review your logs for signs of compromise."
    elif aud == "consumer":
        core = "Do not click unexpected links or attachments, and review your recent account activity today."
        if any(k in blob for k in _CREDENTIAL_KW):
            core += " Turn on two-factor authentication on your key accounts."
    else:
        core = "Check the vendor's security advisory and install the latest updates today."
    return f"{core} {SIGN_OFF}"


def _fallback_script(story: AlertStory) -> AlertScript:
    sents = _sentences(story.article_excerpt)
    for s in _sentences(story.summary):
        if s not in sents:
            sents.append(s)
    if not sents:
        raise ValueError(f"Story '{story.title}' has no usable sentences for the fallback script.")

    hook = _lead_sentence(sents[0])
    mech_words: list[str] = []
    for s in sents[1:]:
        if len(mech_words) >= 52:
            break
        words = s.split()
        room = 52 - len(mech_words)
        mech_words.extend(words[:room])
    if len(mech_words) < 30 and len(sents[0].split()) > 22:
        mech_words = sents[0].split()[22:] + mech_words
    mechanism = _repair_grammar(" ".join(mech_words))

    script = AlertScript(
        hook=hook,
        mechanism=mechanism if len(mechanism) >= 25 else _repair_grammar(" ".join(sents[0].split())),
        action=_fallback_action(story),
        lower_third_headline=_trim_headline(story.title),
        highlight_phrase=_extract_highlight_phrase(story, ""),
        alert_badge=_default_badge(story),
        pixabay_queries=list(_FALLBACK_CONCRETE_QUERIES[:4]),
        key_takeaways=_fallback_takeaways(story),
    )
    return script


# ---------------------------------------------------------------------------
# QA + public entrypoint
# ---------------------------------------------------------------------------


def validate_and_repair_script(script: AlertScript, story: AlertStory) -> AlertScript:
    """Deterministic Python QA gate: grammar repairs, word count bounds, concrete queries, 3 short takeaways."""
    badge_words = re.findall(r"[A-Za-z0-9]+", str(script.alert_badge or "").upper())[:2]
    repaired = AlertScript(
        hook=_repair_grammar(script.hook),
        mechanism=_repair_grammar(script.mechanism),
        action=_repair_grammar(script.action),
        lower_third_headline=_trim_headline(script.lower_third_headline or story.title, MAX_LOWER_THIRD_CHARS),
        highlight_phrase=_extract_highlight_phrase(story, script.highlight_phrase),
        alert_badge=" ".join(badge_words) if badge_words else _default_badge(story),
        pixabay_queries=_sanitize_pixabay_queries(script.pixabay_queries),
        key_takeaways=_sanitize_takeaways(script.key_takeaways, story),
    )

    wc = repaired.word_count
    if wc > MAX_WORDS:
        excess = wc - TARGET_MAX_WORDS
        m_words = repaired.mechanism.split()
        if len(m_words) > excess + 18:
            repaired.mechanism = _repair_grammar(" ".join(m_words[:-excess]))

    final_wc = repaired.word_count
    if not (MIN_WORDS <= final_wc <= MAX_WORDS):
        raise ValueError(f"Script word count {final_wc} outside strict [{MIN_WORDS}, {MAX_WORDS}] range.")
    if len(repaired.pixabay_queries) != 4 or any(not q.strip() for q in repaired.pixabay_queries):
        raise ValueError(f"Invalid pixabay_queries: {repaired.pixabay_queries}")
    if len(repaired.key_takeaways) != 3:
        raise ValueError(f"Invalid key_takeaways: {repaired.key_takeaways}")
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
                "key_takeaways": [str(x) for x in (raw.get("key_takeaways") or [])],
            })
            wc = cand.word_count
            if attempt == 0 and not (MIN_WORDS <= wc <= MAX_WORDS):
                feedback = f"Previous draft had {wc} words; MUST be strictly between {TARGET_MIN_WORDS} and {TARGET_MAX_WORDS} words."
                _log(f"LLM draft rejected (attempt {attempt + 1}): {feedback}")
                continue
            return validate_and_repair_script(cand, story)
        except Exception as exc:
            feedback = f"Previous JSON failed validation ({exc}); return valid JSON matching all fields."
            _log(f"LLM draft invalid (attempt {attempt + 1}): {type(exc).__name__}: {str(exc)[:240]}")
            continue

    _log("Using EXTRACTIVE FALLBACK script (LLM unavailable or invalid).")
    return validate_and_repair_script(_fallback_script(story), story)
