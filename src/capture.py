"""Playwright article capture (tight article column), quality gate, logo fetch, and highlighter cards."""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.scraper import AlertStory

log = logging.getLogger(__name__)

CARD_W = 920
CARD_H = 560
SHADOW_PAD = 24
OUT_CARD_W = CARD_W + SHADOW_PAD * 2
OUT_CARD_H = CARD_H + SHADOW_PAD * 2

COLUMN_W = 760  # tight article-only column captured from the live page
COLUMN_H = round(COLUMN_W * CARD_H / CARD_W)  # 462 -> same aspect as the 920x560 card
# Multiply-blend strength of the yellow (#FFE600) highlighter stroke. A plain rgba(255,230,0,0.45)
# composite is washed-out on a white card, so the stroke is multiplied (text stays black, paper -> vivid yellow).
HIGHLIGHT_STRENGTH = 0.85

Box = tuple[int, int, int, int]

_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_BLOCK_PHRASES: tuple[str, ...] = (
    "just a moment", "verify you are human", "checking your browser", "enable javascript and cookies",
    "access denied", "403 forbidden", "subscribe to continue reading", "create a free account to continue",
    "attention required! | cloudflare", "please turn javascript on", "are you a robot",
)

# Every selector is guarded with :not(:has(h1)) so the article's own <header>/<div> holding the headline survives.
_G = ":not(:has(h1)):not(:has(article))"
_OVERLAY_HIDE_CSS = f"""
header{_G}, nav, aside, footer,
[class*="sticky" i]{_G}, [class*="sidebar" i]{_G}, [class*="ad-" i]{_G}, [class*="banner" i]{_G},
[class*="cookie" i]{_G}, [id*="cookie" i]{_G}, [class*="consent" i]{_G}, [id*="consent" i]{_G},
[class*="onetrust" i], [class*="gdpr" i]{_G}, [class*="newsletter" i]{_G}, [class*="subscribe" i]{_G},
[class*="popup" i]{_G}, [class*="modal" i]{_G}, [class*="overlay" i]{_G}, [class*="paywall" i]{_G},
[class*="promo" i]{_G}, [class*="advert" i]{_G}, [id*="ad-" i]{_G},
iframe[src*="ads" i], iframe[id*="google_ads" i], .fc-consent-root {{
    display: none !important;
    visibility: hidden !important;
    opacity: 0 !important;
    pointer-events: none !important;
}}
html, body {{ overflow: visible !important; }}
"""


@dataclass
class CaptureBundle:
    base_card_png: Path
    highlighted_card_png: Path
    logo_png: Path | None
    used_fallback_card: bool
    capture_note: str


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        (
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        )
        if bold
        else (
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        )
    )
    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _format_pub_date(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except Exception:
        return "BREAKING"


def _wrap_px(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in str(text).split():
        cand = f"{cur} {word}".strip()
        if draw.textlength(cand, font=font) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _render_editorial_fallback_card(story: AlertStory) -> tuple[Image.Image, list[Box]]:
    """Crisp 920x560 editorial headline card: source, date, FULL bold title, 2-line deck."""
    img = Image.new("RGB", (CARD_W, CARD_H), (249, 250, 252))
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, CARD_W, 86], fill=(15, 23, 42))
    draw.rectangle([0, 82, CARD_W, 88], fill=(220, 38, 38))
    f_src = _load_font(30, bold=True)
    f_date = _load_font(22, bold=False)
    draw.text((40, 24), story.source_name.upper()[:34], fill=(248, 250, 252), font=f_src)
    date_txt = _format_pub_date(story.published_at)
    dbb = draw.textbbox((0, 0), date_txt, font=f_date)
    draw.text((CARD_W - 40 - (dbb[2] - dbb[0]), 30), date_txt, fill=(148, 163, 184), font=f_date)

    # Full bold title (auto-shrink so it always fits in <= 4 lines, never clipped)
    max_w = CARD_W - 80
    title = re.sub(r"\s+", " ", story.title).strip()
    size = 46
    lines = _wrap_px(draw, title, _load_font(size, True), max_w)
    while len(lines) > 4 and size > 32:
        size -= 2
        lines = _wrap_px(draw, title, _load_font(size, True), max_w)
    f_head = _load_font(size, True)
    line_h = int(size * 1.28)
    y = 116
    boxes: list[Box] = []
    for line in lines[:4]:
        tw = int(draw.textlength(line, font=f_head))
        draw.text((40, y), line, fill=(15, 23, 42), font=f_head)
        boxes.append((40 - 8, y - 2, 40 + tw + 8, y + line_h - 6))
        y += line_h

    y += 14
    draw.rectangle([40, y, CARD_W - 40, y + 3], fill=(226, 232, 240))
    y += 22

    # 2-line deck
    f_body = _load_font(27, bold=False)
    lead = re.sub(r"\s+", " ", (story.summary or story.article_excerpt or "")).strip()
    deck = _wrap_px(draw, lead, f_body, max_w)[:2]
    if len(_wrap_px(draw, lead, f_body, max_w)) > 2 and deck:
        deck[-1] = deck[-1].rstrip(".,;: ")[: max(0, len(deck[-1]) - 1)] + "\u2026"
    for line in deck:
        draw.text((40, y), line, fill=(51, 65, 85), font=f_body)
        y += 38
    return img, boxes


def _capture_live_article_playwright(story: AlertStory) -> tuple[Image.Image | None, list[Box] | None, str]:
    """Capture a tight <=760px article column around h1 + lead; gate on full-headline readability."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return None, None, f"playwright unavailable: {exc}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                device_scale_factor=2,
                user_agent=_DESKTOP_UA,
                locale="en-US",
            )
            page = context.new_page()
            page.set_default_timeout(15_000)
            try:
                page.goto(story.url, wait_until="domcontentloaded", timeout=15_000)
                page.wait_for_timeout(1400)
            except Exception as nav_exc:
                browser.close()
                return None, None, f"navigation timeout/error: {nav_exc}"

            page.add_style_tag(content=_OVERLAY_HIDE_CSS)
            page.evaluate(
                """() => {
                    for (const el of document.querySelectorAll('div, section, aside, dialog, header, footer')) {
                        const st = window.getComputedStyle(el);
                        const z = parseInt(st.zIndex || '0', 10);
                        if ((st.position === 'fixed' || st.position === 'sticky') && z >= 10 && !el.querySelector('h1')) {
                            if (el.getBoundingClientRect().height > 40) el.style.display = 'none';
                        }
                    }
                }"""
            )
            page.wait_for_timeout(250)

            body_text = (page.evaluate("() => (document.body && document.body.innerText) ? document.body.innerText.slice(0, 2500) : ''") or "").lower()
            if len(body_text.strip()) < 140:
                browser.close()
                return None, None, "page body text too short (<140 chars)"
            for phrase in _BLOCK_PHRASES:
                if phrase in body_text:
                    browser.close()
                    return None, None, f"paywall/bot-block detected ('{phrase}')"

            has_h1 = page.evaluate("() => !!document.querySelector('h1')")
            if not has_h1:
                browser.close()
                return None, None, "no <h1> found"
            page.evaluate("() => document.querySelector('article h1, main h1, h1').scrollIntoView({block: 'start'})")
            page.wait_for_timeout(400)

            info = page.evaluate(
                """() => {
                    const h1 = document.querySelector('article h1, main h1, h1');
                    const hr = h1.getBoundingClientRect();
                    const range = document.createRange();
                    range.selectNodeContents(h1);
                    const raw = Array.from(range.getClientRects()).filter(r => r.width > 20 && r.height > 10);
                    const lines = [];
                    for (const r of raw) {
                        const last = lines[lines.length - 1];
                        if (last && Math.abs(last.top - r.top) < 8) {
                            last.left = Math.min(last.left, r.left); last.right = Math.max(last.right, r.right);
                            last.bottom = Math.max(last.bottom, r.bottom);
                        } else {
                            lines.push({left: r.left, right: r.right, top: r.top, bottom: r.bottom});
                        }
                    }
                    return {text: (h1.innerText || '').trim(), left: hr.left, top: hr.top, right: hr.right,
                            bottom: hr.bottom, width: hr.width, height: hr.height, lines};
                }"""
            )

            h1_text = str(info.get("text") or "")
            a = set(re.findall(r"[a-z0-9]{3,}", h1_text.lower()))
            b = set(re.findall(r"[a-z0-9]{3,}", story.title.lower()))
            if not a or len(a & b) / max(1, len(a | b)) < 0.30:
                browser.close()
                return None, None, f"h1 text does not match story title ('{h1_text[:50]}')"

            hl, hr_, ht, hb = float(info["left"]), float(info["right"]), float(info["top"]), float(info["bottom"])
            if hr_ - hl > COLUMN_W - 24:
                browser.close()
                return None, None, f"h1 wider than {COLUMN_W - 24}px column ({hr_ - hl:.0f}px)"
            if len(info.get("lines") or []) > 5:
                browser.close()
                return None, None, "h1 spans too many lines"

            clip_x = max(0.0, min(1280.0 - COLUMN_W, (hl + hr_) / 2.0 - COLUMN_W / 2.0))
            if hl < clip_x + 12 or hr_ > clip_x + COLUMN_W - 12:
                clip_x = max(0.0, min(1280.0 - COLUMN_W, hl - 24.0))
            clip_y = max(0.0, ht - 40.0)
            if hl < clip_x + 6 or hr_ > clip_x + COLUMN_W - 6 or hb > clip_y + COLUMN_H - 70:
                browser.close()
                return None, None, "full h1 does not fit inside captured column"

            raw_png = page.screenshot(
                clip={"x": clip_x, "y": clip_y, "width": COLUMN_W, "height": COLUMN_H},
            )
            browser.close()

        shot = Image.open(io.BytesIO(raw_png)).convert("RGB").resize((CARD_W, CARD_H), Image.Resampling.LANCZOS)
        arr = np.asarray(shot, dtype=np.float32)
        if float(arr.std()) < 14.0:
            return None, None, f"captured screenshot visually blank (std={arr.std():.1f})"
        # Clutter gate: a clean article crop is mostly light/dark neutral text; reject heavy saturated ad blocks
        sat = (arr.max(axis=2) - arr.min(axis=2))
        if float((sat > 90).mean()) > 0.22:
            return None, None, "captured crop cluttered by saturated banner/ad regions"

        sx, sy = CARD_W / COLUMN_W, CARD_H / COLUMN_H
        boxes: list[Box] = []
        for ln in info["lines"]:
            x0 = int((float(ln["left"]) - clip_x) * sx) - 8
            x1 = int((float(ln["right"]) - clip_x) * sx) + 8
            y0 = int((float(ln["top"]) - clip_y) * sy) - 2
            y1 = int((float(ln["bottom"]) - clip_y) * sy) + 2
            boxes.append((max(6, x0), max(6, y0), min(CARD_W - 6, x1), min(CARD_H - 6, y1)))
        if not boxes:
            boxes = [(
                max(6, int((hl - clip_x) * sx) - 8), max(6, int((ht - clip_y) * sy) - 2),
                min(CARD_W - 6, int((hr_ - clip_x) * sx) + 8), min(CARD_H - 6, int((hb - clip_y) * sy) + 2),
            )]
        return shot, boxes, "playwright_live_capture_ok"
    except Exception as exc:
        return None, None, f"playwright capture exception: {exc}"


def fetch_company_logo(domain: str | None, out_png: Path) -> Path | None:
    """Fetch affected company/source logo via Google S2 Favicon with Clearbit fallback; None if unavailable."""
    dom = re.sub(r"^https?://", "", str(domain or "").strip()).split("/")[0].lower()
    if not dom or "." not in dom:
        return None
    for url in (f"https://www.google.com/s2/favicons?domain={dom}&sz=128", f"https://logo.clearbit.com/{dom}"):
        try:
            resp = requests.get(url, timeout=8, headers={"User-Agent": _DESKTOP_UA})
            if resp.status_code != 200 or len(resp.content) < 200:
                continue
            with Image.open(io.BytesIO(resp.content)) as im:
                rgba = im.convert("RGBA")
                if rgba.width < 24 or rgba.height < 24:
                    continue
                badge_sz = 96
                badge = Image.new("RGBA", (badge_sz, badge_sz), (0, 0, 0, 0))
                bdraw = ImageDraw.Draw(badge)
                bdraw.ellipse([2, 2, badge_sz - 2, badge_sz - 2], fill=(255, 255, 255, 245), outline=(226, 232, 240, 255), width=3)
                rgba.thumbnail((60, 60), Image.Resampling.LANCZOS)
                badge.paste(rgba, ((badge_sz - rgba.width) // 2, (badge_sz - rgba.height) // 2), rgba)
                out_png.parent.mkdir(parents=True, exist_ok=True)
                badge.save(out_png, format="PNG")
                return out_png
        except Exception:
            continue
    return None


def _decorate_rounded_card(card_rgb: Image.Image) -> Image.Image:
    """Wrap 920x560 RGB card with rounded corners, light border, and soft drop shadow."""
    radius = 24
    mask = Image.new("L", (CARD_W, CARD_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, CARD_W - 1, CARD_H - 1], radius=radius, fill=255)
    rounded = card_rgb.convert("RGBA")
    rounded.putalpha(mask)

    canvas = Image.new("RGBA", (OUT_CARD_W, OUT_CARD_H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (OUT_CARD_W, OUT_CARD_H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [SHADOW_PAD, SHADOW_PAD + 8, SHADOW_PAD + CARD_W, SHADOW_PAD + CARD_H + 8], radius=radius, fill=(0, 0, 0, 175)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, shadow)
    canvas.paste(rounded, (SHADOW_PAD, SHADOW_PAD), rounded)
    ImageDraw.Draw(canvas).rounded_rectangle(
        [SHADOW_PAD, SHADOW_PAD, SHADOW_PAD + CARD_W - 1, SHADOW_PAD + CARD_H - 1],
        radius=radius, outline=(255, 255, 255, 75), width=2,
    )
    return canvas


def _apply_yellow_marker_highlight(card_rgb: Image.Image, boxes: list[Box]) -> Image.Image:
    """Vivid #FFE600 highlighter stroke drawn behind every headline line (multiply keeps text razor-sharp)."""
    base = np.asarray(card_rgb.convert("RGB"), dtype=np.float32)
    stroke = Image.new("L", (CARD_W, CARD_H), 0)
    sdraw = ImageDraw.Draw(stroke)
    for x0, y0, x1, y1 in boxes:
        sdraw.rounded_rectangle([x0, y0, max(x1, x0 + 40), max(y1, y0 + 20)], radius=9, fill=255)
    stroke = stroke.filter(ImageFilter.GaussianBlur(radius=1.2))
    a = (np.asarray(stroke, dtype=np.float32) / 255.0)[:, :, None] * HIGHLIGHT_STRENGTH
    yellow = np.array([255.0, 230.0, 0.0], dtype=np.float32) / 255.0
    multiplied = base * yellow[None, None, :]
    out = np.clip(base * (1.0 - a) + multiplied * a, 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGB")


def capture_article_cards(story: AlertStory, highlight_phrase: str, work_dir: Path) -> CaptureBundle:
    """Capture article (or editorial fallback), fetch logo, export base + highlighted PNG cards."""
    work_dir.mkdir(parents=True, exist_ok=True)
    live_img, live_boxes, note = _capture_live_article_playwright(story)
    used_fallback = live_img is None or not live_boxes
    if used_fallback:
        print(f"[capture] live capture rejected -> editorial fallback card. reason: {note}", flush=True)
        card_rgb, boxes = _render_editorial_fallback_card(story)
    else:
        card_rgb, boxes = live_img, live_boxes

    base_png = work_dir / "article_card_base.png"
    highlighted_png = work_dir / "article_card_highlighted.png"
    _decorate_rounded_card(card_rgb).save(base_png, format="PNG")
    _decorate_rounded_card(_apply_yellow_marker_highlight(card_rgb, boxes)).save(highlighted_png, format="PNG")

    logo_png = fetch_company_logo(story.company_domain, work_dir / "company_logo.png")
    return CaptureBundle(
        base_card_png=base_png,
        highlighted_card_png=highlighted_png,
        logo_png=logo_png,
        used_fallback_card=used_fallback,
        capture_note=f"{note} | highlight_lines={len(boxes)} | phrase='{highlight_phrase[:40]}'",
    )
