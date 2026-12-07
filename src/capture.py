"""Playwright article capture, paywall/blank guard, company favicon fetch, and animated highlight cards."""

from __future__ import annotations

import io
import logging
import re
import textwrap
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

_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_BLOCK_PHRASES: tuple[str, ...] = (
    "just a moment",
    "verify you are human",
    "checking your browser",
    "enable javascript and cookies",
    "access denied",
    "403 forbidden",
    "subscribe to continue reading",
    "create a free account to continue",
    "attention required! | cloudflare",
    "please turn javascript on",
    "are you a robot",
)

_OVERLAY_HIDE_CSS = """
[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i],
[id*="onetrust" i], [class*="onetrust" i], [id*="gdpr" i], [class*="gdpr" i],
[class*="newsletter" i], [id*="newsletter" i], [class*="subscribe-modal" i],
[class*="popup" i], [class*="modal-overlay" i], [class*="paywall" i],
[class*="ad-banner" i], [class*="sticky-banner" i], [class*="floating-bar" i],
iframe[src*="ads" i], iframe[id*="google_ads" i], .fc-consent-root {
    display: none !important;
    visibility: hidden !important;
    opacity: 0 !important;
    pointer-events: none !important;
}
html, body { overflow: visible !important; }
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


def _render_editorial_fallback_card(story: AlertStory) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Render a crisp 920x560 editorial newspaper-style headline card when live capture is blocked/blank."""
    img = Image.new("RGB", (CARD_W, CARD_H), (249, 250, 252))
    draw = ImageDraw.Draw(img)

    # Top editorial masthead bar
    draw.rectangle([0, 0, CARD_W, 86], fill=(15, 23, 42))
    draw.rectangle([0, 82, CARD_W, 88], fill=(220, 38, 38))
    f_src = _load_font(30, bold=True)
    f_date = _load_font(22, bold=False)
    draw.text((40, 24), story.source_name.upper()[:34], fill=(248, 250, 252), font=f_src)
    date_txt = _format_pub_date(story.published_at)
    dbb = draw.textbbox((0, 0), date_txt, font=f_date)
    draw.text((CARD_W - 40 - (dbb[2] - dbb[0]), 30), date_txt, fill=(148, 163, 184), font=f_date)

    # Bold headline lines
    f_head = _load_font(42, bold=True)
    head_lines = textwrap.wrap(story.title.strip(), width=34)[:3]
    y = 118
    hl_y0 = y - 6
    for line in head_lines:
        draw.text((40, y), line, fill=(15, 23, 42), font=f_head)
        y += 54
    hl_y1 = y + 4

    # Thin divider
    y += 12
    draw.rectangle([40, y, CARD_W - 40, y + 3], fill=(226, 232, 240))
    y += 22

    # Lead paragraph excerpt
    f_body = _load_font(26, bold=False)
    lead = re.sub(r"\s+", " ", (story.summary or story.article_excerpt or "")).strip()
    body_lines = textwrap.wrap(lead, width=54)[:5]
    for line in body_lines:
        if y + 34 > CARD_H - 34:
            break
        draw.text((40, y), line, fill=(51, 65, 85), font=f_body)
        y += 36

    return img, (34, hl_y0, CARD_W - 44, min(hl_y1, hl_y0 + 114))


def _capture_live_article_playwright(story: AlertStory) -> tuple[Image.Image | None, tuple[int, int, int, int] | None, str]:
    """Capture a 920x560 crop around <h1> + first <p> using headless Chromium, guarding against paywalls/blank pages."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return None, None, f"playwright unavailable: {exc}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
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

            # Inject CSS & JS to hide cookie banners, sticky newsletter modals, and floating overlays
            page.add_style_tag(content=_OVERLAY_HIDE_CSS)
            page.evaluate(
                """() => {
                    const els = document.querySelectorAll('div, section, aside, dialog, footer, header');
                    for (const el of els) {
                        const st = window.getComputedStyle(el);
                        const z = parseInt(st.zIndex || '0', 10);
                        if ((st.position === 'fixed' || st.position === 'sticky') && z >= 100) {
                            const rect = el.getBoundingClientRect();
                            if (rect.height > 80) el.style.display = 'none';
                        }
                    }
                }"""
            )
            page.wait_for_timeout(300)

            body_text = (page.evaluate("() => (document.body && document.body.innerText) ? document.body.innerText.slice(0, 2000) : ''") or "").lower()
            if len(body_text.strip()) < 140:
                browser.close()
                return None, None, "page body text too short (<140 chars)"
            for phrase in _BLOCK_PHRASES:
                if phrase in body_text:
                    browser.close()
                    return None, None, f"paywall/bot-block detected ('{phrase}')"

            # Locate <h1> + first meaningful <p> bounding box
            box_info = page.evaluate(
                """() => {
                    const h1 = document.querySelector('article h1, main h1, h1');
                    if (!h1) return null;
                    const hr = h1.getBoundingClientRect();
                    if (hr.width < 120 || hr.height < 20) return null;
                    let pr = null;
                    const paras = document.querySelectorAll('article p, main p, p');
                    for (const p of paras) {
                        const txt = (p.innerText || '').trim();
                        const r = p.getBoundingClientRect();
                        if (txt.length >= 45 && r.top >= hr.bottom - 10 && r.width >= 200 && r.height >= 16) {
                            pr = r;
                            break;
                        }
                    }
                    return {
                        hx: hr.left, hy: hr.top, hw: hr.width, hh: hr.height,
                        px: pr ? pr.left : hr.left, py: pr ? pr.top : hr.bottom + 12,
                        pw: pr ? pr.width : hr.width, ph: pr ? pr.height : 80
                    };
                }"""
            )

            if not box_info:
                browser.close()
                return None, None, "no visible <h1> found"

            # Scroll slightly if h1 is below fold
            scroll_y = max(0, int(box_info["hy"] - 72))
            if scroll_y > 40:
                page.evaluate(f"window.scrollTo(0, {scroll_y})")
                page.wait_for_timeout(250)
                box_info["hy"] -= scroll_y
                box_info["py"] -= scroll_y

            raw_png = page.screenshot(full_page=False)
            browser.close()

        full_im = Image.open(io.BytesIO(raw_png)).convert("RGB")
        fw, fh = full_im.size
        crop_x = max(0, min(fw - CARD_W, int(box_info["hx"] - 36)))
        crop_y = max(0, min(fh - CARD_H, int(box_info["hy"] - 48)))
        cropped = full_im.crop((crop_x, crop_y, crop_x + CARD_W, crop_y + CARD_H))

        # Visual blank/flat-page variance guard
        arr = np.asarray(cropped, dtype=np.float32)
        if float(arr.std()) < 14.0:
            return None, None, f"captured screenshot visually blank (std={arr.std():.1f})"

        hl_x0 = max(20, int(box_info["hx"] - crop_x) - 8)
        hl_y0 = max(20, int(box_info["hy"] - crop_y) - 6)
        hl_x1 = min(CARD_W - 20, hl_x0 + max(320, int(box_info["hw"]) + 16))
        hl_y1 = min(CARD_H - 40, hl_y0 + max(54, min(145, int(box_info["hh"]) + 10)))
        return cropped, (hl_x0, hl_y0, hl_x1, hl_y1), "playwright_live_capture_ok"
    except Exception as exc:
        return None, None, f"playwright capture exception: {exc}"


def fetch_company_logo(domain: str | None, out_png: Path) -> Path | None:
    """Fetch affected company/source logo via Google S2 Favicon with Clearbit fallback; return None if unavailable."""
    dom = re.sub(r"^https?://", "", str(domain or "").strip()).split("/")[0].lower()
    if not dom or "." not in dom:
        return None

    urls = (
        f"https://www.google.com/s2/favicons?domain={dom}&sz=128",
        f"https://logo.clearbit.com/{dom}",
    )
    for url in urls:
        try:
            resp = requests.get(url, timeout=8, headers={"User-Agent": _DESKTOP_UA})
            if resp.status_code != 200 or len(resp.content) < 200:
                continue
            with Image.open(io.BytesIO(resp.content)) as im:
                rgba = im.convert("RGBA")
                if rgba.width < 24 or rgba.height < 24:
                    continue
                # Place inside clean circular white broadcast badge (96x96)
                badge_sz = 96
                badge = Image.new("RGBA", (badge_sz, badge_sz), (0, 0, 0, 0))
                bdraw = ImageDraw.Draw(badge)
                bdraw.ellipse([2, 2, badge_sz - 2, badge_sz - 2], fill=(255, 255, 255, 245), outline=(226, 232, 240, 255), width=3)
                rgba.thumbnail((60, 60), Image.Resampling.LANCZOS)
                lx = (badge_sz - rgba.width) // 2
                ly = (badge_sz - rgba.height) // 2
                badge.paste(rgba, (lx, ly), rgba)
                out_png.parent.mkdir(parents=True, exist_ok=True)
                badge.save(out_png, format="PNG")
                return out_png
        except Exception:
            continue
    return None


def _decorate_rounded_card(card_rgb: Image.Image) -> Image.Image:
    """Wrap 920x560 RGB card with 24px rounded corners, crisp light border, and soft broadcast drop shadow."""
    radius = 24
    mask = Image.new("L", (CARD_W, CARD_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, CARD_W - 1, CARD_H - 1], radius=radius, fill=255)

    rounded = card_rgb.convert("RGBA")
    rounded.putalpha(mask)

    # Soft shadow layer
    canvas = Image.new("RGBA", (OUT_CARD_W, OUT_CARD_H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (OUT_CARD_W, OUT_CARD_H), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rounded_rectangle(
        [SHADOW_PAD, SHADOW_PAD + 8, SHADOW_PAD + CARD_W, SHADOW_PAD + CARD_H + 8],
        radius=radius,
        fill=(0, 0, 0, 175),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, shadow)
    canvas.paste(rounded, (SHADOW_PAD, SHADOW_PAD), rounded)

    # Crisp subtle border
    bdraw = ImageDraw.Draw(canvas)
    bdraw.rounded_rectangle(
        [SHADOW_PAD, SHADOW_PAD, SHADOW_PAD + CARD_W - 1, SHADOW_PAD + CARD_H - 1],
        radius=radius,
        outline=(255, 255, 255, 75),
        width=2,
    )
    return canvas


def _apply_yellow_marker_highlight(card_rgb: Image.Image, hl_box: tuple[int, int, int, int]) -> Image.Image:
    """Draw a semi-transparent broadcast yellow highlighter band (#FFE600) across the headline region."""
    base = card_rgb.convert("RGBA")
    marker = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(marker)

    x0, y0, x1, y1 = hl_box
    total_h = max(44, y1 - y0)
    # Split into 2 realistic marker strokes if headline spans multiple lines
    if total_h > 78:
        mid = y0 + total_h // 2
        draw.rounded_rectangle([x0, y0 + 2, x1, mid - 2], radius=8, fill=(255, 230, 0, 132))
        draw.rounded_rectangle([x0, mid + 2, max(x0 + 220, int(x0 + (x1 - x0) * 0.84)), y1 - 2], radius=8, fill=(255, 230, 0, 132))
    else:
        draw.rounded_rectangle([x0, y0 + 2, x1, y1 - 2], radius=8, fill=(255, 230, 0, 138))

    # Multiply-style blend keeps dark headline text razor-sharp under the yellow marker!
    b_arr = np.asarray(base, dtype=np.float32)
    m_arr = np.asarray(marker, dtype=np.float32)
    alpha = (m_arr[:, :, 3:4] / 255.0)
    # Dark pixels (text) stay crisp black; light paper pixels tint vividly to #FFE600
    tinted = b_arr[:, :, :3] * (m_arr[:, :, :3] / 255.0)
    out_rgb = np.clip(b_arr[:, :, :3] * (1.0 - alpha) + tinted * alpha, 0, 255).astype(np.uint8)
    return Image.fromarray(out_rgb, mode="RGB")


def capture_article_cards(
    story: AlertStory,
    highlight_phrase: str,
    work_dir: Path,
) -> CaptureBundle:
    """Capture article screenshot (or crisp editorial fallback), fetch logo, and export base + highlighted PNG cards."""
    work_dir.mkdir(parents=True, exist_ok=True)
    live_img, live_hl_box, note = _capture_live_article_playwright(story)
    used_fallback = live_img is None
    if live_img is None or live_hl_box is None:
        log.info("Article capture fallback triggered (%s); rendering editorial card.", note)
        card_rgb, hl_box = _render_editorial_fallback_card(story)
    else:
        card_rgb, hl_box = live_img, live_hl_box

    base_png = work_dir / "article_card_base.png"
    highlighted_png = work_dir / "article_card_highlighted.png"

    _decorate_rounded_card(card_rgb).save(base_png, format="PNG")
    hl_rgb = _apply_yellow_marker_highlight(card_rgb, hl_box)
    _decorate_rounded_card(hl_rgb).save(highlighted_png, format="PNG")

    logo_png = fetch_company_logo(story.company_domain, work_dir / "company_logo.png")
    return CaptureBundle(
        base_card_png=base_png,
        highlighted_card_png=highlighted_png,
        logo_png=logo_png,
        used_fallback_card=used_fallback,
        capture_note=f"{note} | highlight='{highlight_phrase[:40]}'",
    )
