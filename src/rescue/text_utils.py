"""Shared word-safe text helpers: number grounding, mid-word truncation detection, place shortening."""

from __future__ import annotations

import re

from src.rescue.config import word_safe_truncate

__all__ = [
    "NUMBER_WORDS",
    "extract_numbers",
    "looks_midword_truncated",
    "numbers_grounded",
    "word_safe_truncate",
    "word_safe_upper",
]

_UNITS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _build_number_words() -> dict[str, int]:
    out = dict(_UNITS)
    out.update(_TENS)
    for tw, tv in _TENS.items():
        for uw, uv in _UNITS.items():
            if 1 <= uv <= 9:
                out[f"{tw}-{uw}"] = tv + uv
                out[f"{tw} {uw}"] = tv + uv
    out["hundred"] = 100
    out["a hundred"] = 100
    out["dozen"] = 12
    return out


NUMBER_WORDS: dict[str, int] = _build_number_words()
_NUM_WORD_RE = re.compile(
    r"\b(" + "|".join(sorted((re.escape(k) for k in NUMBER_WORDS), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_DIGIT_RE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)(?![\w])")

_VALID_SHORT_END_WORDS: frozenset[str] = frozenset({
    "a", "i", "in", "on", "to", "of", "at", "up", "by", "or", "an", "as", "it", "is", "no", "so", "us",
    "we", "he", "be", "do", "go", "ft", "m", "km", "kg", "o2", "am", "pm", "uk", "us",
})
_KNOWN_CLIPPED_ENDINGS: frozenset[str] = frozenset({
    "floodwate", "floodwat", "underwat", "underwate", "emergen", "evacuat", "evacuati", "submerg",
    "extracti", "extractio", "collaps", "trappe", "rescu", "rescuer", "mountai", "passeng", "passenge",
    "survivo", "chambe", "entran", "entranc", "passag", "flooded_", "breakthroug", "helicopt",
})


def extract_numbers(text: str) -> set[str]:
    """Return normalized number strings from digits ('41', '4.5') and spelled numbers ('forty-one')."""
    s = str(text or "")
    found: set[str] = set()
    for m in _DIGIT_RE.finditer(s):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        found.add(str(int(val)) if val.is_integer() else str(val))
    for m in _NUM_WORD_RE.finditer(s):
        found.add(str(NUMBER_WORDS[m.group(1).lower()]))
    return found


def numbers_grounded(text: str, corpus: str) -> bool:
    """True when every number in `text` also appears (as digits or words) somewhere in `corpus`.

    "DAY 1" is always grounded: it anchors the start of the story rather than asserting a new fact.
    """
    clean = re.sub(r"^\s*DAY\s+(1|ONE)\b", "", str(text or ""), flags=re.IGNORECASE)
    nums = extract_numbers(clean)
    if not nums:
        return True
    corpus_nums = extract_numbers(corpus)
    return nums.issubset(corpus_nums)


def looks_midword_truncated(text: str, *, max_limit: int) -> bool:
    """Detect raw string-slice truncation like 'floodwate' or dangling connector fragments."""
    s = str(text or "").strip()
    if not s:
        return False
    if s.endswith(("-", "—", "–", "/", "(", "&", ",")):
        return True
    last_tok = re.sub(r"[^A-Za-z0-9%]+$", "", s.split()[-1]).lower()
    if not last_tok:
        return False
    if last_tok in _KNOWN_CLIPPED_ENDINGS:
        return True
    return (
        len(s) >= max_limit - 1
        and last_tok.isalpha()
        and len(last_tok) <= 2
        and last_tok not in _VALID_SHORT_END_WORDS
    )


def word_safe_upper(text: str, max_chars: int) -> str:
    """Uppercase + collapse whitespace + word-boundary truncation (never slices a word)."""
    return word_safe_truncate(str(text or "").upper(), max_chars)
