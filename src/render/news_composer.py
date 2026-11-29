"""Stage 6: 1080x1920 newsroom Short composer (image + overlay + Rex anchor + audio)."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
import shutil
import subprocess
import textwrap
import wave
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.geo.countries import get_country, render_flag_icon
from src.render.mascot_anchor import (
    MASCOT_BBOX,
    MASCOT_X0,
    MASCOT_Y0,
    MoodName,
    render_animated_mascot_pip,
)

if TYPE_CHECKING:
    from src.editions import EditionSpec
    from src.images.sourcer import VerifiedStoryVisual
    from src.script.writer import BriefingScript
    from src.voice.tts import WordTiming

# Cross-platform 9:16 (1080x1920) Safe Zone Box (YouTube Shorts / Instagram Reels / TikTok)
CANVAS_W = 1080
CANVAS_H = 1920
SAFE_LEFT = 60
SAFE_RIGHT = 920    # >= 160px right clearance for engagement icons
SAFE_TOP = 220      # >= 220px top clearance for status bar & tabs
SAFE_BOTTOM = 1500  # >= 420px bottom clearance for caption/handle/audio overlays
SAFE_WIDTH = SAFE_RIGHT - SAFE_LEFT  # 860px

# Strict 4-zone vertical layout coordinates (all strictly inside [60..920, 220..1500], ZERO overlap)
HEADER_BBOX = [64, 224, 916, 314]       # Zone 1: Edition header + live 3-segment progress bar
VIEWPORT_BBOX = [64, 328, 916, 808]     # Zone 2: Exact 852x480 (16:9) verified photo / vector map window
VIEWPORT_W = VIEWPORT_BBOX[2] - VIEWPORT_BBOX[0]  # 852
VIEWPORT_H = VIEWPORT_BBOX[3] - VIEWPORT_BBOX[1]  # 480
HEADLINE_CARD_TOP = 824                 # Zone 3: Dynamic-height closed-border headline card (<= y=1094)
HEADLINE_CARD_MAX_BOTTOM = 1094

ASS_MARGIN_L_WITH_MASCOT = 358  # 24px right of MASCOT_BBOX[2]=334 -> ZERO overlap!
ASS_MARGIN_L_NO_MASCOT = 72
ASS_MARGIN_R = 168              # 1080 - 168 = 912 <= SAFE_RIGHT (920)
ASS_MARGIN_V = 470              # 1920 - 470 = 1450 <= SAFE_BOTTOM (1500)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _load_font(size: int, *, prefer_devanagari: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    deva_fonts = [
        Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
        Path("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf"),
    ]
    latin_fonts = [
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ]
    candidates = [*deva_fonts, *latin_fonts] if prefer_devanagari else [*latin_fonts, *deva_fonts]
    for candidate in candidates:
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097f]", text))


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    s = str(hex_color or "#3B82F6").strip().lstrip("#")
    if len(s) != 6:
        return (59, 130, 246)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _fit_wrapped_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_lines: int = 3,
    *,
    start_size: int = 44,
    min_size: int = 24,
    prefer_devanagari: bool = False,
) -> tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont, int]:
    """Wrap *text* strictly on word boundaries and auto-downscale font so zero words clip."""
    clean = " ".join(str(text or "").strip().split())
    if not clean:
        font = _load_font(start_size, prefer_devanagari=prefer_devanagari)
        return [""], font, start_size

    words = clean.split()

    def _measure_w(s: str, fnt: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> int:
        bb = draw.textbbox((0, 0), s, font=fnt)
        return int(bb[2] - bb[0])

    for size in range(start_size, min(min_size, 18) - 1, -2):
        fnt = _load_font(size, prefer_devanagari=prefer_devanagari)
        lines: list[str] = []
        cur = ""
        fits = True
        for w in words:
            if _measure_w(w, fnt) > max_width:
                fits = False
                break
            cand = f"{cur} {w}".strip() if cur else w
            if _measure_w(cand, fnt) <= max_width:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if fits and len(lines) <= max_lines:
            return lines, fnt, size

    fnt = _load_font(18, prefer_devanagari=prefer_devanagari)
    lines = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if cur and _measure_w(cand, fnt) > max_width:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines, fnt, 18


def _fit_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    *,
    start_size: int = 24,
    min_size: int = 13,
    prefer_devanagari: bool = False,
) -> tuple[str, ImageFont.FreeTypeFont | ImageFont.ImageFont, int, int, int]:
    """Auto-scale a single-line badge/label so it never overflows *max_width* or clips mid-word."""
    clean = " ".join(str(text or "").strip().split())
    for size in range(start_size, min_size - 1, -1):
        fnt = _load_font(size, prefer_devanagari=prefer_devanagari)
        bb = draw.textbbox((0, 0), clean, font=fnt)
        tw, th = int(bb[2] - bb[0]), int(bb[3] - bb[1])
        if tw <= max_width:
            return clean, fnt, size, tw, th
    fnt = _load_font(min_size, prefer_devanagari=prefer_devanagari)
    words = clean.split()
    kept: list[str] = []
    for w in words:
        cand = " ".join([*kept, w])
        bb = draw.textbbox((0, 0), cand, font=fnt)
        if kept and (bb[2] - bb[0]) > max_width:
            break
        kept.append(w)
    final_txt = " ".join(kept) if kept else clean
    bb = draw.textbbox((0, 0), final_txt, font=fnt)
    return final_txt, fnt, min_size, int(bb[2] - bb[0]), int(bb[3] - bb[1])


def _escape_ass_text(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\n", " ")
        .strip()
    )


def _fmt_ass_time(sec: float) -> str:
    s = max(0.0, float(sec))
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    rem = s % 60.0
    cs = int(round((rem - int(rem)) * 100))
    sec_i = int(rem)
    if cs >= 100:
        cs = 0
        sec_i += 1
    return f"{h}:{m:02d}:{sec_i:02d}.{cs:02d}"


def _escape_ff_filter_path(path: Path) -> str:
    s = str(path.resolve()).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def _write_kinetic_briefing_ass(
    word_timings: list[WordTiming],
    out_ass: Path,
    *,
    enable_mascot: bool = True,
    prefer_devanagari: bool = False,
) -> tuple[Path, int, dict[str, Any]]:
    """Generate word-synced active-highlight ASS captions positioned cleanly beside (never over) the mascot."""
    font_name = "Noto Sans Devanagari" if prefer_devanagari else "DejaVu Sans"
    margin_l = ASS_MARGIN_L_WITH_MASCOT if enable_mascot else ASS_MARGIN_L_NO_MASCOT
    margin_r = ASS_MARGIN_R
    margin_v = ASS_MARGIN_V
    alignment = 1 if enable_mascot else 2  # Left-aligned beside mascot PIP, or bottom-center without mascot
    font_size = 44 if enable_mascot else 50
    max_words_per_cue = 3 if enable_mascot else 4
    max_chars_per_cue = 22 if enable_mascot else 28

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {CANVAS_W}\n"
        f"PlayResY: {CANVAS_H}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Kinetic,{font_name},{font_size},&H00FFFFFF,&H0038D9FF,&H00080C18,&H90080C18,"
        f"-1,0,0,0,100,100,0,0,1,4.2,2,{alignment},{margin_l},{margin_r},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    chunks: list[list[WordTiming]] = []
    buf: list[WordTiming] = []
    for wt in word_timings:
        if buf:
            gap = wt.start_sec - buf[-1].end_sec
            char_len = sum(len(x.text) + 1 for x in buf) + len(wt.text)
            prev_end_punct = buf[-1].text.endswith((".", "!", "?", "।"))
            if len(buf) >= max_words_per_cue or char_len > max_chars_per_cue or gap > 0.35 or prev_end_punct:
                chunks.append(buf)
                buf = []
        buf.append(wt)
    if buf:
        chunks.append(buf)

    events: list[str] = []
    for chunk in chunks:
        for active_i, wt in enumerate(chunk):
            t0 = max(0.0, wt.start_sec)
            t1 = chunk[active_i + 1].start_sec if active_i + 1 < len(chunk) else wt.end_sec
            if t1 <= t0 + 0.03:
                t1 = t0 + 0.06
            parts: list[str] = []
            for j, tok in enumerate(chunk):
                esc = _escape_ass_text(tok.text)
                if not esc:
                    continue
                if j == active_i:
                    parts.append(r"{\c&H0038D9FF&\fscx106\fscy106}" + esc + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                else:
                    parts.append(esc)
            if not parts:
                continue
            line = " ".join(parts)
            events.append(f"Dialogue: 0,{_fmt_ass_time(t0)},{_fmt_ass_time(t1)},Kinetic,,0,0,0,,{line}\n")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "".join(events), encoding="utf-8")

    caption_bbox = [margin_l, 1240, CANVAS_W - margin_r, CANVAS_H - margin_v]
    ass_meta = {
        "path": str(out_ass),
        "margin_l": margin_l,
        "margin_r": margin_r,
        "margin_v": margin_v,
        "alignment": alignment,
        "cue_count": len(events),
        "bbox": caption_bbox,
    }
    return out_ass, len(events), ass_meta


def _build_top_chrome_png(
    brand_title: str,
    date_edition_label: str,
    primary_hex: str,
    secondary_hex: str,
    segment_end_ratios: list[float],
    out_png: Path,
) -> tuple[Path, list[dict[str, Any]]]:
    """Render clean closed-border edition top header strictly inside [64..916, 224..314]."""
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    p_rgb = _hex_to_rgb(primary_hex)
    s_rgb = _hex_to_rgb(secondary_hex)
    use_hi = _has_devanagari(brand_title)

    x0, y0, x1, y1 = HEADER_BBOX
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=16,
        fill=(10, 15, 28, 236),
        outline=(*p_rgb, 185),
        width=2,
    )
    # Crisp dual-tone edition accent hairline along top edge
    mid_x = x0 + (x1 - x0) // 2
    draw.rectangle([x0 + 16, y0, mid_x, y0 + 4], fill=(*p_rgb, 255))
    draw.rectangle([mid_x, y0, x1 - 16, y0 + 4], fill=(*s_rgb, 255))

    # Live pulse dot + Edition brand title
    draw.ellipse([x0 + 18, y0 + 23, x0 + 34, y0 + 39], fill=(*p_rgb, 255))
    brand_txt, f_brand, _, bw, bh = _fit_single_line(
        draw, brand_title.upper(), max_width=450, start_size=24, min_size=16, prefer_devanagari=use_hi
    )
    draw.text((x0 + 44, y0 + 18), brand_txt, fill=(255, 255, 255, 255), font=f_brand)

    # Right date + edition tag (NO hardcoded duration claim!)
    date_txt, f_date, _, dw, dh = _fit_single_line(
        draw, date_edition_label.upper(), max_width=310, start_size=19, min_size=13
    )
    dx = x1 - 16 - dw
    draw.text((dx, y0 + 21), date_txt, fill=(204, 218, 240, 240), font=f_date)

    # Transparent cutout for the live 3-segment animated progress bar at [72, 292, 908, 302]
    tx0, ty0, tx1, ty1 = 72, 292, 908, 302
    img.paste((0, 0, 0, 0), (tx0, ty0, tx1, ty1))
    track_w = tx1 - tx0
    for ratio in segment_end_ratios[:-1]:
        if 0.04 < ratio < 0.96:
            div_x = int(tx0 + track_w * ratio)
            draw.rectangle([div_x - 3, ty0 - 1, div_x + 3, ty1 + 1], fill=(10, 15, 28, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")

    elements = [
        {
            "role": "header_bar",
            "group": "chrome",
            "text": "",
            "source_text": "",
            "bbox": list(HEADER_BBOX),
        },
        {
            "role": "channel_brand",
            "group": "chrome",
            "text": brand_txt,
            "source_text": brand_title.upper(),
            "bbox": [x0 + 44, y0 + 18, x0 + 44 + bw, y0 + 18 + bh],
        },
        {
            "role": "date_badge",
            "group": "chrome",
            "text": date_txt,
            "source_text": date_edition_label.upper(),
            "bbox": [dx, y0 + 21, dx + dw, y0 + 21 + dh],
        },
        {
            "role": "progress_bar",
            "group": "chrome",
            "text": "",
            "source_text": "",
            "bbox": [tx0, ty0, tx1, ty1],
        },
    ]
    return out_png, elements


def _build_callout_card_png(
    callout_text: str,
    accent_hex: str,
    out_png: Path,
) -> tuple[Path, dict[str, Any]]:
    """Build a crisp compact stat callout badge tucked inside top-left of the 16:9 viewport ([80..540, 344..402])."""
    clean = " ".join(str(callout_text or "").strip().split()).upper()
    use_hi = _has_devanagari(clean)
    tmp = Image.new("RGBA", (540, 80), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tmp)
    txt, fnt, _, tw, th = _fit_single_line(
        tdraw, clean, max_width=410, start_size=26, min_size=16, prefer_devanagari=use_hi
    )
    card_w = min(460, max(164, tw + 52))
    card_h = max(52, th + 24)
    card_w += card_w % 2
    card_h += card_h % 2

    accent = _hex_to_rgb(accent_hex)
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle(
        [0, 0, card_w - 1, card_h - 1],
        radius=12,
        fill=(10, 16, 30, 232),
        outline=(*accent, 240),
        width=2,
    )
    draw.rectangle([2, 8, 9, card_h - 8], fill=(*accent, 255))
    draw.text((22, (card_h - th) // 2 - 2), txt, fill=(255, 255, 255, 255), font=fnt)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_png, format="PNG")
    elem = {
        "role": "data_callout",
        "group": "viewport_overlay",
        "text": txt,
        "source_text": clean,
        "bbox": [80, 344, 80 + card_w, 344 + card_h],
    }
    return out_png, elem


def _format_country_region_label(countries: list[str], region_tag: str, story_index: int, total_stories: int) -> str:
    names: list[str] = []
    for iso in countries[:2]:
        info = get_country(iso)
        if info is not None and info.name.upper() not in names:
            names.append(info.name.upper())
    if len(names) == 2:
        prefix = f"{names[0]} & {names[1]}"
    elif len(names) == 1:
        prefix = names[0]
    else:
        prefix = region_tag.upper()
    if prefix == region_tag.upper():
        return f"{region_tag.upper()}  •  {story_index}/{total_stories}"
    return f"{prefix} • {region_tag.upper()} • {story_index}/{total_stories}"


def _build_segment_hud_png(
    *,
    kind: str,
    accent_hex: str,
    headline: str,
    region_pill: str,
    source_badge: str,
    viewport_attribution: str,
    countries: list[str],
    out_png: Path,
    subtitle_pills: list[tuple[str, str, list[str]]] | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Build per-segment HUD (scrim + framed 16:9 viewport border + dynamic-height closed-border headline card + vector flags)."""
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    accent = _hex_to_rgb(accent_hex)
    use_hi = _has_devanagari(headline)

    # Subtle ambient dark readability scrim over full frame (viewport window cleared to alpha=0 below!)
    for y in range(0, CANVAS_H, 4):
        alpha = 135 if y < 820 else min(225, 145 + int(85 * ((y - 820) / float(CANVAS_H - 820))))
        draw.rectangle([0, y, CANVAS_W, min(CANVAS_H, y + 4)], fill=(7, 11, 22, alpha))

    # Punch crisp transparent window for the 16:9 verified event photo / vector map viewport [64, 328, 916, 808]
    vx0, vy0, vx1, vy1 = VIEWPORT_BBOX
    overlay.paste((0, 0, 0, 0), (vx0 + 2, vy0 + 2, vx1 - 2, vy1 - 2))

    # Crisp closed rounded frame border around the 16:9 viewport
    draw.rounded_rectangle(
        [vx0, vy0, vx1, vy1],
        radius=16,
        outline=(*accent, 220),
        width=3,
    )

    elements: list[dict[str, Any]] = [
        {
            "role": "viewport_frame",
            "group": "viewport",
            "text": "",
            "source_text": "",
            "bbox": list(VIEWPORT_BBOX),
        }
    ]

    # Small clean attribution pill strictly inside bottom-right of the 16:9 viewport
    if viewport_attribution:
        attr_txt, f_attr, _, aw, ah = _fit_single_line(
            draw, viewport_attribution, max_width=320, start_size=16, min_size=12
        )
        ab_w = aw + 20
        ab_h = max(28, ah + 10)
        ab_x1 = vx1 - 12
        ab_y1 = vy1 - 12
        ab_x0 = ab_x1 - ab_w
        ab_y0 = ab_y1 - ab_h
        draw.rounded_rectangle([ab_x0, ab_y0, ab_x1, ab_y1], radius=8, fill=(8, 12, 24, 210))
        draw.text((ab_x0 + 10, ab_y0 + (ab_h - ah) // 2 - 1), attr_txt, fill=(214, 226, 244, 240), font=f_attr)
        elements.append({
            "role": "photo_credit",
            "group": "viewport_overlay",
            "text": attr_txt,
            "source_text": viewport_attribution,
            "bbox": [ab_x0, ab_y0, ab_x1, ab_y1],
        })

    # ── Zone 3: Dynamic-Height Closed-Border Editorial Headline Card (starts y=824, strictly <= y=1094) ──
    card_x0, card_y0, card_x1 = 64, HEADLINE_CARD_TOP, 916

    if kind == "story":
        # Measure wrapped headline FIRST so the card height fits tightly with ZERO dead padding or clipped borders!
        lines, f_head, f_size = _fit_wrapped_lines(
            draw,
            headline,
            max_width=800,
            max_lines=3,
            start_size=42,
            min_size=24,
            prefer_devanagari=use_hi,
        )
        line_h = int(f_size * 1.24)
        text_top = card_y0 + 66
        card_y1 = min(HEADLINE_CARD_MAX_BOTTOM, text_top + len(lines) * line_h + 22)

        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=18,
            fill=(11, 17, 32, 240),
            outline=(*accent, 210),
            width=2,
        )
        # Left color accent bar tucked cleanly inside rounded corners
        draw.rounded_rectangle([card_x0 + 3, card_y0 + 14, card_x0 + 11, card_y1 - 14], radius=4, fill=(*accent, 255))

        # Top row inside card: Vector Flag Icon(s) + Country/Region/Index Pill + Source Badge
        row_y = card_y0 + 16
        cursor_x = card_x0 + 24

        flag_isos = list(countries[:2]) if countries else ["GLOBAL"]
        for f_idx, iso in enumerate(flag_isos):
            flag_im = render_flag_icon(iso, width=40, height=28)
            overlay.paste(flag_im, (cursor_x, row_y + 3), flag_im)
            elements.append({
                "role": f"flag_icon_{f_idx}",
                "group": "headline_card",
                "text": "",
                "source_text": "",
                "bbox": [cursor_x, row_y + 3, cursor_x + 40, row_y + 31],
            })
            cursor_x += 46

        # Reserve right side for compact source badge
        src_max_w = 240
        src_txt, f_src, _, sw, sh = _fit_single_line(
            draw, source_badge, max_width=src_max_w, start_size=17, min_size=12
        )
        sx = card_x1 - 20 - sw
        sy = row_y + 7
        draw.text((sx, sy), src_txt, fill=(186, 206, 232, 235), font=f_src)
        elements.append({
            "role": "source_badge",
            "group": "headline_card",
            "text": src_txt,
            "source_text": source_badge,
            "bbox": [sx, sy, sx + sw, sy + sh],
        })

        # Country + Region + Index pill cleanly filling available width between flags & source badge
        pill_avail_w = max(160, sx - 16 - cursor_x - 24)
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=pill_avail_w, start_size=19, min_size=12
        )
        pill_box = [cursor_x, row_y, cursor_x + pw + 24, row_y + 34]
        draw.rounded_rectangle(pill_box, radius=9, fill=(*accent, 240))
        draw.text((cursor_x + 12, row_y + (34 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "headline_card",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        # Render full unclipped wrapped headline lines
        ty = text_top
        max_line_x1 = card_x0 + 24
        for ln in lines:
            bb = draw.textbbox((card_x0 + 24, ty), ln, font=f_head)
            max_line_x1 = max(max_line_x1, int(bb[2]))
            draw.text((card_x0 + 24, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += line_h

        elements.append({
            "role": "headline",
            "group": "headline_card",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [card_x0 + 24, text_top, min(card_x1 - 16, max_line_x1), min(card_y1 - 12, ty)],
        })
        elements.append({
            "role": "headline_card",
            "group": "headline_card",
            "text": "",
            "source_text": "",
            "bbox": [card_x0, card_y0, card_x1, card_y1],
        })

    elif kind == "hook":
        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=800, max_lines=2, start_size=42, min_size=26, prefer_devanagari=use_hi
        )
        line_h = int(f_size * 1.24)
        text_top = card_y0 + 66
        pills_top = text_top + len(lines) * line_h + 12
        card_y1 = min(HEADLINE_CARD_MAX_BOTTOM, pills_top + (46 if subtitle_pills else 10))

        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=18,
            fill=(11, 17, 32, 240),
            outline=(*accent, 230),
            width=2,
        )
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=520, start_size=20, min_size=14
        )
        pill_box = [card_x0 + 24, card_y0 + 16, card_x0 + 24 + pw + 28, card_y0 + 50]
        draw.rounded_rectangle(pill_box, radius=9, fill=(*accent, 245))
        draw.text((card_x0 + 38, card_y0 + 16 + (34 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "headline_card",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        ty = text_top
        max_x1 = card_x0 + 24
        for ln in lines:
            bb = draw.textbbox((card_x0 + 24, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((card_x0 + 24, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += line_h
        elements.append({
            "role": "hero_title",
            "group": "headline_card",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [card_x0 + 24, text_top, min(card_x1 - 16, max_x1), ty],
        })

        if subtitle_pills:
            px = card_x0 + 24
            for idx_p, (reg_lbl, reg_hex, c_list) in enumerate(subtitle_pills[:4]):
                rcol = _hex_to_rgb(reg_hex)
                c_iso = c_list[0] if c_list else "GLOBAL"
                ptxt, pf, _, ptw, pth = _fit_single_line(
                    draw, f"{idx_p + 1}. {reg_lbl}", max_width=210, start_size=16, min_size=12
                )
                bw_p = 32 + ptw + 20
                if px + bw_p > card_x1 - 16:
                    break
                pbox = [px, pills_top, px + bw_p, pills_top + 32]
                draw.rounded_rectangle(pbox, radius=8, fill=(*rcol, 225))
                fi = render_flag_icon(c_iso, width=26, height=18)
                overlay.paste(fi, (px + 6, pills_top + 7), fi)
                draw.text((px + 38, pills_top + (32 - pth) // 2 - 1), ptxt, fill=(255, 255, 255, 255), font=pf)
                elements.append({
                    "role": f"preview_region_{idx_p}",
                    "group": "headline_card",
                    "text": ptxt,
                    "source_text": f"{idx_p + 1}. {reg_lbl}",
                    "bbox": pbox,
                })
                px += bw_p + 10

        elements.append({
            "role": "headline_card",
            "group": "headline_card",
            "text": "",
            "source_text": "",
            "bbox": [card_x0, card_y0, card_x1, card_y1],
        })

    else:
        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=800, max_lines=2, start_size=40, min_size=26, prefer_devanagari=use_hi
        )
        line_h = int(f_size * 1.24)
        text_top = card_y0 + 66
        card_y1 = min(HEADLINE_CARD_MAX_BOTTOM, text_top + len(lines) * line_h + 24)

        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=18,
            fill=(11, 17, 32, 240),
            outline=(*accent, 235),
            width=2,
        )
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=520, start_size=20, min_size=14
        )
        pill_box = [card_x0 + 24, card_y0 + 16, card_x0 + 24 + pw + 28, card_y0 + 50]
        draw.rounded_rectangle(pill_box, radius=9, fill=(*accent, 245))
        draw.text((card_x0 + 38, card_y0 + 16 + (34 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "headline_card",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        ty = text_top
        max_x1 = card_x0 + 24
        for ln in lines:
            bb = draw.textbbox((card_x0 + 24, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((card_x0 + 24, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += line_h
        elements.append({
            "role": "signoff_cta",
            "group": "headline_card",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [card_x0 + 24, text_top, min(card_x1 - 16, max_x1), ty],
        })
        elements.append({
            "role": "headline_card",
            "group": "headline_card",
            "text": "",
            "source_text": "",
            "bbox": [card_x0, card_y0, card_x1, card_y1],
        })

    out_png.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_png, format="PNG")
    return out_png, elements


def _render_motion_segment(
    *,
    backdrop_image: Path,
    viewport_image: Path,
    hud_png: Path,
    callout_png: Path | None,
    duration_sec: float,
    motion_idx: int,
    out_mp4: Path,
) -> Path:
    """Render one animated 1080x1920 30fps segment: drifting map backdrop + 16:9 Ken Burns photo viewport + closed HUD."""
    fps = 30
    n_frames = max(15, int(round(duration_sec * fps)))
    denom = max(1, n_frames - 1)

    # Gentle atmospheric drift on real Natural Earth backdrop map
    bg_mode = motion_idx % 2
    if bg_mode == 0:
        bg_z = f"1.02+0.07*(on/{denom})"
        bg_x = f"(iw-iw/zoom)*(0.35+0.30*(on/{denom}))"
        bg_y = f"(ih-ih/zoom)*(0.40+0.20*(on/{denom}))"
    else:
        bg_z = f"1.09-0.07*(on/{denom})"
        bg_x = f"(iw-iw/zoom)*(0.65-0.30*(on/{denom}))"
        bg_y = f"(ih-ih/zoom)*(0.55-0.20*(on/{denom}))"

    # Smooth Ken Burns zoom/pan (scale 1.0 -> 1.07) inside the framed 852x480 16:9 event photo viewport
    vp_mode = motion_idx % 4
    if vp_mode == 0:
        vp_z = f"1.00+0.07*(on/{denom})"
        vp_x = f"(iw-iw/zoom)*(0.35+0.30*(on/{denom}))"
        vp_y = f"(ih-ih/zoom)*0.42"
    elif vp_mode == 1:
        vp_z = f"1.07-0.07*(on/{denom})"
        vp_x = f"(iw-iw/zoom)*(0.65-0.30*(on/{denom}))"
        vp_y = f"(ih-ih/zoom)*0.45"
    elif vp_mode == 2:
        vp_z = f"1.00+0.07*(on/{denom})"
        vp_x = f"(iw-iw/zoom)*0.50"
        vp_y = f"(ih-ih/zoom)*(0.55-0.25*(on/{denom}))"
    else:
        vp_z = f"1.07-0.07*(on/{denom})"
        vp_x = f"(iw-iw/zoom)*(0.30+0.40*(on/{denom}))"
        vp_y = f"(ih-ih/zoom)*(0.35+0.20*(on/{denom}))"

    bg_chain = (
        f"[0:v]scale=1240:2204:force_original_aspect_ratio=increase,crop=1240:2204,setsar=1,"
        f"zoompan=z='{bg_z}':x='{bg_x}':y='{bg_y}':d={n_frames}:s={CANVAS_W}x{CANVAS_H}:fps={fps},"
        f"trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS,format=yuv420p[bg]"
    )
    vp_chain = (
        f"[1:v]scale=1064:600:force_original_aspect_ratio=increase,crop=1064:600,setsar=1,"
        f"zoompan=z='{vp_z}':x='{vp_x}':y='{vp_y}':d={n_frames}:s={VIEWPORT_W}x{VIEWPORT_H}:fps={fps},"
        f"trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS,format=yuv420p[vp]"
    )

    inputs = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(backdrop_image),
        "-i", str(viewport_image),
        "-loop", "1", "-framerate", str(fps), "-t", f"{duration_sec:.3f}", "-i", str(hud_png),
    ]

    vx0, vy0 = VIEWPORT_BBOX[0], VIEWPORT_BBOX[1]
    if callout_png is not None:
        inputs.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{duration_sec:.3f}", "-i", str(callout_png)])
        fc = (
            f"{bg_chain};{vp_chain};"
            f"[bg][vp]overlay=x={vx0}:y={vy0}:shortest=1[bg_vp];"
            f"[bg_vp][2:v]overlay=0:0:shortest=1[hud];"
            f"[hud][3:v]overlay=x=80:y='338+6*min(1,t/0.40)+2*sin(2*PI*t/3.2)':shortest=1,"
            f"fps={fps},settb=1/30000,format=yuv420p[v]"
        )
    else:
        fc = (
            f"{bg_chain};{vp_chain};"
            f"[bg][vp]overlay=x={vx0}:y={vy0}:shortest=1[bg_vp];"
            f"[bg_vp][2:v]overlay=0:0:shortest=1,"
            f"fps={fps},settb=1/30000,format=yuv420p[v]"
        )

    cmd = [
        *inputs,
        "-filter_complex", fc,
        "-map", "[v]",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg briefing segment {motion_idx} render failed: {res.stderr[-500:]}")
    return out_mp4


def compose_briefing_short(
    *,
    briefing: BriefingScript,
    segment_bounds: list[tuple[float, float]],
    word_timings: list[WordTiming],
    master_audio_wav: Path,
    channel_name: str,
    accent_hex: str,
    out_mp4: Path,
    work_dir: Path,
    story_visuals: list[VerifiedStoryVisual] | None = None,
    bg_images: list[Path] | None = None,
    edition: EditionSpec | None = None,
    enable_mascot: bool = True,
    date_label: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Compose a 45-60s 9:16 edition-branded Global Briefing with verified imagery, real maps/flags, and animated mascot anchor."""
    n_stories = len(briefing.stories)
    n_expected = n_stories + 2  # hook + N stories + signoff
    if len(segment_bounds) != n_expected:
        raise ValueError(f"Expected {n_expected} segment_bounds, got {len(segment_bounds)}")

    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    primary_hex = edition.primary_color if edition else accent_hex
    secondary_hex = edition.secondary_color if edition else accent_hex
    brand_title = edition.title if edition else channel_name
    edition_badge = edition.short_badge if edition else "GLOBAL BRIEFING"

    total_dur = max(1.0, float(segment_bounds[-1][1]))
    min_seg_dur = min(max(0.2, b[1] - b[0]) for b in segment_bounds)
    xfade_dur = round(min(0.28, min_seg_dur * 0.30), 3)

    if not date_label:
        date_label = dt.datetime.now(dt.UTC).strftime(f"%b %d • {edition_badge}")

    # Resolve per-segment backdrop + 16:9 viewport images + audit metadata
    backdrop_paths: list[Path] = []
    viewport_paths: list[Path] = []
    attributions: list[str] = []
    story_visual_audits: list[dict[str, Any]] = []

    if story_visuals is not None and len(story_visuals) == n_stories:
        from src.geo.map_renderer import render_country_backdrop_map, render_country_viewport_map

        all_isos = [iso for st in briefing.stories for iso in st.countries[:1]]
        hook_bg = render_country_backdrop_map(all_isos, primary_hex, work_dir / "hook_bg_map.jpg")
        hook_vp = render_country_viewport_map(all_isos, primary_hex, work_dir / "hook_vp_map.jpg")
        signoff_bg = render_country_backdrop_map([], secondary_hex, work_dir / "signoff_bg_map.jpg")
        signoff_vp = render_country_viewport_map([], secondary_hex, work_dir / "signoff_vp_map.jpg")

        backdrop_paths.append(hook_bg)
        viewport_paths.append(hook_vp)
        attributions.append("Map: Natural Earth")

        for vis in story_visuals:
            backdrop_paths.append(vis.backdrop_map_path)
            viewport_paths.append(vis.viewport_path)
            attributions.append(vis.attribution)
            story_visual_audits.append(vis.to_audit_dict())

        backdrop_paths.append(signoff_bg)
        viewport_paths.append(signoff_vp)
        attributions.append("Map: Natural Earth")
    elif bg_images is not None and len(bg_images) == n_expected:
        backdrop_paths = list(bg_images)
        viewport_paths = list(bg_images)
        attributions = ["Map: Natural Earth"] * n_expected
        for _ in range(n_stories):
            story_visual_audits.append({
                "status": "verified_map",
                "attribution": "Map: Natural Earth",
                "source_url": "map://natural_earth_110m",
                "width": 1064,
                "height": 600,
                "relevance_verified": True,
                "is_logo_or_graphic": False,
                "verification_reason": "verified vector map fallback",
                "rejected_count": 0,
            })
    else:
        raise ValueError("Provide either story_visuals (len=N) or bg_images (len=N+2)")

    # 1. Top edition broadcast bar + 3-segment live progress track
    end_ratios = [round(b[1] / total_dur, 4) for b in segment_bounds]
    top_chrome_png, top_elements = _build_top_chrome_png(
        brand_title=brand_title,
        date_edition_label=date_label,
        primary_hex=primary_hex,
        secondary_hex=secondary_hex,
        segment_end_ratios=end_ratios,
        out_png=work_dir / "top_chrome.png",
    )

    # 2. Word-synced active-highlight ASS captions positioned cleanly beside mascot PIP
    use_hi = _has_devanagari(briefing.hook_text) or any(_has_devanagari(s.short_headline) for s in briefing.stories)
    ass_path, cue_count, ass_meta = _write_kinetic_briefing_ass(
        word_timings,
        work_dir / "briefing_captions.ass",
        enable_mascot=enable_mascot,
        prefer_devanagari=use_hi,
    )

    # 3. Render animated Studio Mascot Anchor PIP (deterministic 5-viseme lip-sync, blinks, moods, micro-motion)
    mascot_mov: Path | None = None
    mascot_telemetry: dict[str, Any] = {"enabled": False, "bbox": []}
    if enable_mascot:
        seg_moods: list[MoodName] = ["confident", *(st.tone for st in briefing.stories), "confident"]
        seg_accents = [primary_hex, *(st.accent_color for st in briefing.stories), primary_hex]
        mascot_mov, mascot_telemetry = render_animated_mascot_pip(
            audio_wav=master_audio_wav,
            total_dur=total_dur,
            segment_bounds=segment_bounds,
            segment_moods=seg_moods,
            segment_accents=seg_accents,
            word_timings=word_timings,
            out_mov=work_dir / "mascot_pip.mov",
        )

    # 4. Render each animated segment clip
    seg_clips: list[Path] = []
    manifest_segments: list[dict[str, Any]] = []
    region_previews = [(s.region_tag, s.accent_color, s.countries) for s in briefing.stories]

    for idx in range(n_expected):
        s_start, s_end = segment_bounds[idx]
        raw_dur = max(0.35, s_end - s_start)
        clip_dur = raw_dur + (xfade_dur if idx < n_expected - 1 else 0.0)

        callout_png: Path | None = None
        callout_elem: dict[str, Any] | None = None

        if idx == 0:
            seg_id = "hook"
            seg_kind = "hook"
            hook_title = "आज की बड़ी वैश्विक खबरें" if use_hi else f"TODAY'S TOP {n_stories} GLOBAL STORIES"
            hud_png, seg_elems = _build_segment_hud_png(
                kind="hook",
                accent_hex=primary_hex,
                headline=hook_title,
                region_pill="WORLD DESK",
                source_badge="",
                viewport_attribution=attributions[idx],
                countries=[],
                out_png=work_dir / f"hud_{idx}.png",
                subtitle_pills=region_previews,
            )
            callout_png, callout_elem = _build_callout_card_png(
                f"{edition_badge} • {n_stories} STORIES",
                primary_hex,
                work_dir / f"callout_{idx}.png",
            )
        elif idx <= n_stories:
            st = briefing.stories[idx - 1]
            seg_id = f"story_{idx - 1}"
            seg_kind = "story"
            reg_label = _format_country_region_label(st.countries, st.region_tag, idx, n_stories)
            hud_png, seg_elems = _build_segment_hud_png(
                kind="story",
                accent_hex=st.accent_color,
                headline=st.short_headline,
                region_pill=reg_label,
                source_badge=st.source_badge,
                viewport_attribution=attributions[idx],
                countries=st.countries,
                out_png=work_dir / f"hud_{idx}.png",
            )
            callout_png, callout_elem = _build_callout_card_png(
                st.data_callout,
                st.accent_color,
                work_dir / f"callout_{idx}.png",
            )
        else:
            seg_id = "signoff"
            seg_kind = "signoff"
            cta_title = "कल के अपडेट के लिए फॉलो करें" if use_hi else "FOLLOW FOR THE NEXT EDITION"
            hud_png, seg_elems = _build_segment_hud_png(
                kind="signoff",
                accent_hex=primary_hex,
                headline=cta_title,
                region_pill=f"{edition_badge} COMPLETE",
                source_badge="",
                viewport_attribution=attributions[idx],
                countries=[],
                out_png=work_dir / f"hud_{idx}.png",
            )

        seg_mp4 = _render_motion_segment(
            backdrop_image=backdrop_paths[idx],
            viewport_image=viewport_paths[idx],
            hud_png=hud_png,
            callout_png=callout_png,
            duration_sec=clip_dur,
            motion_idx=idx,
            out_mp4=work_dir / f"seg_{idx}.mp4",
        )
        seg_clips.append(seg_mp4)

        all_elems = [*top_elements, *seg_elems]
        if callout_elem is not None:
            all_elems.append(callout_elem)
        if enable_mascot:
            all_elems.append({
                "role": "mascot_pip",
                "group": "mascot",
                "text": "",
                "source_text": "",
                "bbox": list(MASCOT_BBOX),
            })
        all_elems.append({
            "role": "caption_zone",
            "group": "captions",
            "text": "",
            "source_text": "",
            "bbox": list(ass_meta["bbox"]),
        })
        manifest_segments.append({
            "id": seg_id,
            "kind": seg_kind,
            "start_sec": round(s_start, 3),
            "end_sec": round(s_end, 3),
            "elements": all_elems,
        })

    # 5. Chain segments via slideleft xfade + live 3-segment progress bar + top chrome + animated mascot PIP + kinetic ASS + master audio
    cmd: list[str] = [_ffmpeg(), "-y", "-loglevel", "error"]
    for clip in seg_clips:
        cmd.extend(["-i", str(clip)])
    top_idx = len(seg_clips)
    cmd.extend(["-loop", "1", "-framerate", "30", "-t", f"{total_dur:.3f}", "-i", str(top_chrome_png)])

    mascot_idx: int | None = None
    next_idx = top_idx + 1
    if enable_mascot and mascot_mov is not None:
        mascot_idx = next_idx
        cmd.extend(["-i", str(mascot_mov)])
        next_idx += 1

    audio_idx = next_idx
    cmd.extend(["-i", str(master_audio_wav)])

    fc_parts: list[str] = []
    for i in range(len(seg_clips)):
        fc_parts.append(f"[{i}:v]fps=30,settb=1/30000,format=yuv420p[s{i}]")

    cur_label = "s0"
    for i in range(1, len(seg_clips)):
        offset = round(segment_bounds[i - 1][1], 3)
        nxt_label = f"xf{i}"
        fc_parts.append(
            f"[{cur_label}][s{i}]xfade=transition=slideleft:duration={xfade_dur:.3f}:offset={offset:.3f}[{nxt_label}]"
        )
        cur_label = nxt_label

    acc_hex_clean = primary_hex.lstrip("#")
    fc_parts.append(f"color=c=0x1E293B@0.78:s=836x10:r=30:d={total_dur:.3f},format=rgba[p_track]")
    fc_parts.append(f"color=c=0x{acc_hex_clean}@1.0:s=836x10:r=30:d={total_dur:.3f},format=rgba[p_fill]")
    fc_parts.append(
        f"[p_track][p_fill]overlay=x='-834+834*min(1,t/{total_dur:.3f})':y=0:format=rgb:shortest=1[p_bar]"
    )
    fc_parts.append(f"[{cur_label}][p_bar]overlay=x=72:y=292:shortest=1[v_bar]")
    fc_parts.append(f"[v_bar][{top_idx}:v]overlay=0:0:shortest=1[v_chrome]")

    pre_ass = "v_chrome"
    if mascot_idx is not None:
        fc_parts.append(f"[v_chrome][{mascot_idx}:v]overlay=x={MASCOT_X0}:y={MASCOT_Y0}:shortest=1[v_mascot]")
        pre_ass = "v_mascot"

    if cue_count > 0:
        ass_esc = _escape_ff_filter_path(ass_path)
        fc_parts.append(f"[{pre_ass}]ass='{ass_esc}',format=yuv420p[v_out]")
    else:
        fc_parts.append(f"[{pre_ass}]format=yuv420p[v_out]")

    cmd.extend([
        "-filter_complex", ";".join(fc_parts),
        "-map", "[v_out]", "-map", f"{audio_idx}:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart", "-shortest",
        str(out_mp4),
    ])

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg briefing master compose failed (rc={res.returncode}): {res.stderr[-700:]}")

    layout_manifest: dict[str, Any] = {
        "canvas": {"width": CANVAS_W, "height": CANVAS_H, "fps": 30},
        "safe_zone": {
            "left": SAFE_LEFT,
            "right": SAFE_RIGHT,
            "top": SAFE_TOP,
            "bottom": SAFE_BOTTOM,
        },
        "edition": edition.id if edition else briefing.edition,
        "edition_title": brand_title,
        "total_duration_sec": total_dur,
        "story_count": n_stories,
        "mascot_enabled": enable_mascot,
        "mascot": mascot_telemetry,
        "story_visual_audits": story_visual_audits,
        "ass_captions": ass_meta,
        "segments": manifest_segments,
    }
    manifest_path = out_mp4.with_suffix(".layout_manifest.json")
    manifest_path.write_text(json.dumps(layout_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_mp4, layout_manifest


def _build_overlay_png(
    channel_name: str,
    source_name: str,
    headline: str,
    credit: str,
    accent_hex: str,
    anchor_png: Path,
    out_png: Path,
    *,
    draw_static_anchor: bool = True,
) -> Path:
    """Create a 1080x1920 RGBA newsroom HUD overlay (with optional static anchor)."""
    w, h = 1080, 1920
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    use_hi = _has_devanagari(headline) or _has_devanagari(channel_name)

    f_chan = _load_font(32, prefer_devanagari=use_hi)
    f_tag = _load_font(22, prefer_devanagari=False)
    f_head = _load_font(40, prefer_devanagari=use_hi)
    f_cred = _load_font(22, prefer_devanagari=False)

    # Dark gradient over bottom 42%
    for y in range(int(h * 0.58), h):
        alpha = int(220 * ((y - h * 0.58) / (h * 0.42)))
        draw.line([(0, y), (w, y)], fill=(8, 12, 22, alpha))

    # Top bar: channel name | AI ANCHOR | Source
    draw.rectangle([0, 0, w, 108], fill=(10, 14, 24, 225))
    draw.rectangle([0, 102, w, 110], fill=accent_hex)
    draw.text((34, 34), channel_name[:22], fill=(255, 255, 255, 255), font=f_chan)
    draw.rounded_rectangle([470, 32, 636, 74], radius=12, fill=(30, 41, 59, 240))
    draw.text((490, 40), "AI ANCHOR", fill=(180, 210, 240, 255), font=f_tag)
    draw.text((660, 40), f"Source: {source_name[:18]}", fill=(235, 242, 255, 255), font=f_tag)

    # Headline banner above anchor (auto-wrapped up to 2 lines)
    lines = textwrap.wrap(headline.strip()[:80], width=28)[:2] or [headline[:40]]
    box_h = 56 + len(lines) * 52
    y0 = 1245 - box_h
    draw.rounded_rectangle([48, y0, w - 120, 1245], radius=16, fill=(15, 20, 35, 236))
    draw.rectangle([48, y0, 62, 1245], fill=accent_hex)
    ty = y0 + 26
    for ln in lines:
        draw.text((84, ty), ln, fill=(255, 255, 255, 255), font=f_head)
        ty += 52

    # Anchor at bottom-left (only when rendering static fallback)
    if draw_static_anchor and anchor_png.exists():
        anc = Image.open(anchor_png).convert("RGBA").resize((420, 420), Image.Resampling.LANCZOS)
        overlay.paste(anc, (60, 1265), anc)

    # Small image credit line
    draw.text((48, 1705), f"Image: {credit[:52]}", fill=(180, 190, 205, 215), font=f_cred)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_png, format="PNG")
    return out_png


def _load_rex_frames(anchor_png: Path, size: int = 420) -> dict[str, bytes] | None:
    """Load lip-sync mouth states + blink from sibling Rex sprites if available."""
    if not anchor_png.exists():
        return None
    sprites_dir = anchor_png.parent
    open_p = sprites_dir / "neutral_open.png"
    half_p = sprites_dir / "neutral_half.png"
    closed_p = sprites_dir / "neutral_closed.png"
    blink_p = sprites_dir / "neutral_blink.png"
    if not (open_p.exists() and half_p.exists() and closed_p.exists()):
        return None

    def _raw(p: Path) -> bytes:
        with Image.open(p) as im:
            return im.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS).tobytes()

    return {
        "open": _raw(open_p),
        "half": _raw(half_p),
        "closed": _raw(closed_p),
        "blink": _raw(blink_p if blink_p.exists() else closed_p),
    }


def _wav_frame_rms(audio_wav: Path, fps: int = 30) -> list[float]:
    """Compute per-video-frame normalized audio RMS from a PCM WAV file."""
    with wave.open(str(audio_wav), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw != 2 or not raw:
        return [0.0] * fps
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        samples = samples.reshape(-1, ch).mean(axis=1)
    spf = max(1, int(round(sr / float(fps))))
    n_frames = max(1, int(np.ceil(len(samples) / float(spf))))
    rms_list: list[float] = []
    for i in range(n_frames):
        chunk = samples[i * spf : (i + 1) * spf]
        rms_list.append(float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0)
    return rms_list


def compose_news_short(
    bg_image: Path,
    audio_wav: Path,
    channel_name: str,
    source_name: str,
    headline: str,
    credit: str,
    accent_hex: str,
    anchor_png: Path,
    out_mp4: Path,
) -> Path:
    """Compose a 1080x1920 30fps H.264/AAC newsroom Short with lip-synced Rex anchor."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    overlay_png = out_mp4.with_suffix(".overlay.png")
    rex_frames = _load_rex_frames(anchor_png, size=420)
    animate_rex = rex_frames is not None

    _build_overlay_png(
        channel_name=channel_name,
        source_name=source_name,
        headline=headline,
        credit=credit,
        accent_hex=accent_hex,
        anchor_png=anchor_png,
        out_png=overlay_png,
        draw_static_anchor=not animate_rex,
    )

    stderr_log = out_mp4.with_suffix(".ffmpeg.log")
    try:
        if animate_rex and rex_frames is not None:
            rms_seq = _wav_frame_rms(audio_wav, fps=30)
            cmd = [
                _ffmpeg(), "-y", "-loglevel", "error",
                "-loop", "1", "-framerate", "30", "-i", str(bg_image),
                "-loop", "1", "-framerate", "30", "-i", str(overlay_png),
                "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "420x420", "-r", "30", "-i", "pipe:0",
                "-i", str(audio_wav),
                "-filter_complex",
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[bg];"
                "[bg][1:v]overlay=0:0:shortest=1[hud];"
                "[hud][2:v]overlay=60:1265:shortest=1[v]",
                "-map", "[v]", "-map", "3:a",
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart", "-shortest", str(out_mp4),
            ]
            with stderr_log.open("wb") as err_fh:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=err_fh,
                )
                assert proc.stdin is not None
                try:
                    with contextlib.suppress(BrokenPipeError):
                        for idx, rms in enumerate(rms_seq):
                            if rms > 0.065:
                                buf = rex_frames["open"]
                            elif rms > 0.022:
                                buf = rex_frames["half"]
                            elif (idx % 105) in (0, 1, 2, 3):
                                buf = rex_frames["blink"]
                            else:
                                buf = rex_frames["closed"]
                            proc.stdin.write(buf)
                finally:
                    with contextlib.suppress(OSError):
                        proc.stdin.close()
                rc = proc.wait()
            if rc != 0:
                err_tail = stderr_log.read_text(encoding="utf-8", errors="ignore")[-500:] if stderr_log.exists() else ""
                raise RuntimeError(f"FFmpeg animated news render failed (rc={rc}): {err_tail}")
        else:
            res = subprocess.run(
                [
                    _ffmpeg(), "-y", "-loglevel", "error",
                    "-loop", "1", "-framerate", "30", "-i", str(bg_image),
                    "-i", str(overlay_png),
                    "-i", str(audio_wav),
                    "-filter_complex",
                    "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[bg];"
                    "[bg][1:v]overlay=0:0:shortest=1[v]",
                    "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", "-shortest", str(out_mp4),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"FFmpeg static news render failed (rc={res.returncode}): {res.stderr[-500:]}")
    finally:
        overlay_png.unlink(missing_ok=True)
        stderr_log.unlink(missing_ok=True)
    return out_mp4
