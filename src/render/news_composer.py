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

if TYPE_CHECKING:
    from src.script.writer import BriefingScript
    from src.voice.tts import WordTiming

# Cross-platform 9:16 (1080x1920) Safe Zone Box (YouTube Shorts / Instagram Reels / TikTok)
CANVAS_W = 1080
CANVAS_H = 1920
SAFE_LEFT = 60
SAFE_RIGHT = 920   # 160px right clearance for like/comment/share buttons
SAFE_TOP = 220     # 220px top clearance for status bar & tabs
SAFE_BOTTOM = 1500  # 420px bottom clearance for caption/handle/audio overlays
SAFE_WIDTH = SAFE_RIGHT - SAFE_LEFT  # 860px

ASS_MARGIN_L = 72
ASS_MARGIN_R = 172  # >= 160px right safe margin
ASS_MARGIN_V = 470  # >= 420px bottom safe margin (captions sit above y=1450)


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
    start_size: int = 48,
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

    # Final safety pass at compact font size preserving all words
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
    start_size: int = 26,
    min_size: int = 16,
    prefer_devanagari: bool = False,
) -> tuple[str, ImageFont.FreeTypeFont | ImageFont.ImageFont, int, int, int]:
    """Auto-scale a single-line badge/label so it never overflows *max_width* or clips mid-word."""
    clean = " ".join(str(text or "").strip().split())
    for size in range(start_size, min_size - 1, -2):
        fnt = _load_font(size, prefer_devanagari=prefer_devanagari)
        bb = draw.textbbox((0, 0), clean, font=fnt)
        tw, th = int(bb[2] - bb[0]), int(bb[3] - bb[1])
        if tw <= max_width:
            return clean, fnt, size, tw, th
    fnt = _load_font(min_size, prefer_devanagari=prefer_devanagari)
    # Trim cleanly on word boundary if still wider than max_width at min_size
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
    prefer_devanagari: bool = False,
) -> tuple[Path, int]:
    """Generate kinetic 3-4 word ASS captions with active-word gold highlight strictly inside safe box."""
    font_name = "Noto Sans Devanagari" if prefer_devanagari else "DejaVu Sans"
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
        f"Style: Kinetic,{font_name},52,&H00FFFFFF,&H0038D9FF,&H00080C18,&H90080C18,"
        f"-1,0,0,0,100,100,0,0,1,4.5,2,2,{ASS_MARGIN_L},{ASS_MARGIN_R},{ASS_MARGIN_V},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    # Chunk spoken words into crisp 3-4 word broadcast cues (splitting early on pauses or sentence ends)
    chunks: list[list[WordTiming]] = []
    buf: list[WordTiming] = []
    for wt in word_timings:
        if buf:
            gap = wt.start_sec - buf[-1].end_sec
            char_len = sum(len(x.text) + 1 for x in buf) + len(wt.text)
            prev_end_punct = buf[-1].text.endswith((".", "!", "?", "।"))
            if len(buf) >= 4 or char_len > 28 or gap > 0.35 or prev_end_punct:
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
            events.append(
                f"Dialogue: 0,{_fmt_ass_time(t0)},{_fmt_ass_time(t1)},Kinetic,,0,0,0,,{line}\n"
            )

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "".join(events), encoding="utf-8")
    return out_ass, len(events)


def _build_top_chrome_png(
    channel_name: str,
    date_label: str,
    accent_hex: str,
    segment_end_ratios: list[float],
    out_png: Path,
) -> tuple[Path, list[dict[str, Any]]]:
    """Render top broadcast header strictly inside [60..920, 220..314] with transparent progress track cutout."""
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    accent = _hex_to_rgb(accent_hex)
    use_hi = _has_devanagari(channel_name)

    # Compact glass broadcast bar inside safe box: [64, 224, 916, 312]
    bar_box = [64, 224, 916, 312]
    draw.rounded_rectangle(bar_box, radius=16, fill=(10, 15, 28, 228), outline=(255, 255, 255, 34), width=2)

    # Live red broadcast dot + Channel brand (left)
    draw.ellipse([82, 246, 98, 262], fill=(239, 68, 68, 255))
    brand_txt, f_brand, _, bw, bh = _fit_single_line(
        draw, channel_name.upper(), max_width=380, start_size=26, min_size=18, prefer_devanagari=use_hi
    )
    draw.text((110, 240), brand_txt, fill=(255, 255, 255, 255), font=f_brand)

    # Right date / briefing label
    date_txt, f_date, _, dw, dh = _fit_single_line(
        draw, date_label.upper(), max_width=330, start_size=20, min_size=14, prefer_devanagari=False
    )
    dx = 900 - dw
    draw.text((dx, 244), date_txt, fill=(196, 212, 238, 240), font=f_date)

    # Clear transparent cutout for the live animated progress bar at [72, 290, 908, 300]
    track_x0, track_y0, track_x1, track_y1 = 72, 290, 908, 300
    img.paste((0, 0, 0, 0), (track_x0, track_y0, track_x1, track_y1))
    # Draw crisp segment dividers over the progress bar at each story boundary
    track_w = track_x1 - track_x0
    for ratio in segment_end_ratios[:-1]:
        if 0.04 < ratio < 0.96:
            div_x = int(track_x0 + track_w * ratio)
            draw.rectangle([div_x - 3, track_y0 - 1, div_x + 3, track_y1 + 1], fill=(10, 15, 28, 255))

    # Subtle accent hairline along top edge of header bar
    draw.rectangle([78, 224, 902, 228], fill=(*accent, 235))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")

    elements = [
        {
            "role": "channel_brand",
            "text": brand_txt,
            "source_text": channel_name.upper(),
            "bbox": [110, 240, 110 + bw, 240 + bh],
        },
        {
            "role": "date_badge",
            "text": date_txt,
            "source_text": date_label.upper(),
            "bbox": [dx, 244, dx + dw, 244 + dh],
        },
        {
            "role": "progress_bar",
            "text": "",
            "source_text": "",
            "bbox": [track_x0, track_y0, track_x1, track_y1],
        },
    ]
    return out_png, elements


def _build_callout_card_png(
    callout_text: str,
    accent_hex: str,
    out_png: Path,
) -> tuple[Path, dict[str, Any]]:
    """Build a crisp standalone data-callout pill PNG (placed at x=64, y=344 inside safe zone)."""
    clean = " ".join(str(callout_text or "").strip().split()).upper()
    use_hi = _has_devanagari(clean)
    tmp = Image.new("RGBA", (600, 90), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tmp)
    txt, fnt, _, tw, th = _fit_single_line(
        tdraw, clean, max_width=460, start_size=30, min_size=18, prefer_devanagari=use_hi
    )
    card_w = min(540, max(180, tw + 68))
    card_h = max(62, th + 28)
    # Keep even dimensions for clean FFmpeg overlay
    card_w += card_w % 2
    card_h += card_h % 2

    accent = _hex_to_rgb(accent_hex)
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=14, fill=(12, 18, 34, 238), outline=(*accent, 235), width=3)
    draw.rectangle([0, 10, 10, card_h - 10], fill=(*accent, 255))
    draw.text((28, (card_h - th) // 2 - 2), txt, fill=(255, 255, 255, 255), font=fnt)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_png, format="PNG")
    # Resting placement coordinates inside 1080x1920 frame: x=64, y=346..346+card_h
    elem = {
        "role": "data_callout",
        "text": txt,
        "source_text": clean,
        "bbox": [64, 346, 64 + card_w, 346 + card_h],
    }
    return out_png, elem


def _build_segment_hud_png(
    *,
    kind: str,
    accent_hex: str,
    headline: str,
    region_pill: str,
    source_badge: str,
    out_png: Path,
    subtitle_pills: list[tuple[str, str]] | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Build per-segment HUD overlay (scrim + editorial card strictly inside [60..920, 220..1500])."""
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    accent = _hex_to_rgb(accent_hex)
    use_hi = _has_devanagari(headline)

    # Top readability vignette (y = 0..360)
    for y in range(0, 360, 2):
        alpha = int(165 * (1.0 - y / 360.0))
        draw.rectangle([0, y, CANVAS_W, y + 2], fill=(6, 10, 20, alpha))

    # Bottom readability gradient scrim (y = 760..1920) so headline & kinetic captions pop
    for y in range(760, CANVAS_H, 2):
        frac = (y - 760) / float(CANVAS_H - 760)
        alpha = int(min(238, 40 + 215 * (frac ** 0.82)))
        draw.rectangle([0, y, CANVAS_W, y + 2], fill=(6, 10, 20, alpha))

    elements: list[dict[str, Any]] = []

    if kind == "story":
        # Story editorial card strictly inside [64..916, 846..1142]
        card_x0, card_y0, card_x1, card_y1 = 64, 846, 916, 1142
        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=20,
            fill=(11, 17, 32, 232),
            outline=(255, 255, 255, 32),
            width=2,
        )
        # Left region color spine
        draw.rectangle([card_x0, card_y0 + 18, card_x0 + 10, card_y1 - 18], fill=(*accent, 255))

        # Region pill badge (top-left of card)
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=360, start_size=22, min_size=15, prefer_devanagari=False
        )
        pill_box = [88, 864, 88 + pw + 30, 864 + max(36, ph + 14)]
        draw.rounded_rectangle(pill_box, radius=10, fill=(*accent, 245))
        draw.text((103, 864 + (pill_box[3] - pill_box[1] - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        # Source attribution badge (top-right of card, compact)
        avail_src_w = max(140, 896 - (pill_box[2] + 18))
        src_txt, f_src, _, sw, sh = _fit_single_line(
            draw, source_badge, max_width=avail_src_w, start_size=19, min_size=13, prefer_devanagari=False
        )
        sx = 896 - sw
        sy = 872
        draw.text((sx, sy), src_txt, fill=(186, 204, 230, 230), font=f_src)
        elements.append({
            "role": "source_badge",
            "text": src_txt,
            "source_text": source_badge,
            "bbox": [sx, sy, sx + sw, sy + sh],
        })

        # Auto-wrapped, auto-scaled headline (ZERO mid-word truncation, strictly <= x=896, <= y=1122)
        lines, f_head, f_size = _fit_wrapped_lines(
            draw,
            headline,
            max_width=804,
            max_lines=3,
            start_size=46,
            min_size=26,
            prefer_devanagari=use_hi,
        )
        line_h = int(f_size * 1.24)
        ty = 922
        max_line_x1 = 88
        for ln in lines:
            bb = draw.textbbox((88, ty), ln, font=f_head)
            max_line_x1 = max(max_line_x1, int(bb[2]))
            draw.text((88, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += line_h
        elements.append({
            "role": "headline",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [88, 922, min(916, max_line_x1), min(card_y1, ty)],
        })

    elif kind == "hook":
        # Opening broadcast title plate strictly inside [64..916, 860..1136]
        card_x0, card_y0, card_x1, card_y1 = 64, 860, 916, 1136
        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=22,
            fill=(11, 17, 32, 232),
            outline=(*accent, 215),
            width=3,
        )
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=460, start_size=22, min_size=16, prefer_devanagari=False
        )
        pill_box = [90, 882, 90 + pw + 32, 882 + max(38, ph + 14)]
        draw.rounded_rectangle(pill_box, radius=10, fill=(*accent, 245))
        draw.text((106, 882 + (pill_box[3] - pill_box[1] - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=800, max_lines=2, start_size=48, min_size=28, prefer_devanagari=use_hi
        )
        ty = 940
        max_x1 = 90
        for ln in lines:
            bb = draw.textbbox((90, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((90, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += int(f_size * 1.24)
        elements.append({
            "role": "hero_title",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [90, 940, min(916, max_x1), min(1062, ty)],
        })

        # Compact region preview pills across bottom row of hook card (y=1074..1114)
        if subtitle_pills:
            px = 90
            for idx_p, (reg_lbl, reg_hex) in enumerate(subtitle_pills[:4]):
                rcol = _hex_to_rgb(reg_hex)
                ptxt, pf, _, ptw, pth = _fit_single_line(
                    draw, f"{idx_p + 1}. {reg_lbl}", max_width=240, start_size=19, min_size=14
                )
                bw_p = ptw + 24
                if px + bw_p > 896:
                    break
                pbox = [px, 1074, px + bw_p, 1112]
                draw.rounded_rectangle(pbox, radius=8, fill=(*rcol, 220))
                draw.text((px + 12, 1074 + (38 - pth) // 2 - 1), ptxt, fill=(255, 255, 255, 255), font=pf)
                elements.append({
                    "role": f"preview_region_{idx_p}",
                    "text": ptxt,
                    "source_text": f"{idx_p + 1}. {reg_lbl}",
                    "bbox": pbox,
                })
                px += bw_p + 12

    else:
        # Clean branded sign-off card strictly inside [64..916, 870..1130]
        card_x0, card_y0, card_x1, card_y1 = 64, 870, 916, 1130
        draw.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=22,
            fill=(11, 17, 32, 236),
            outline=(*accent, 235),
            width=3,
        )
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=460, start_size=22, min_size=16
        )
        pill_box = [90, 892, 90 + pw + 32, 892 + max(38, ph + 14)]
        draw.rounded_rectangle(pill_box, radius=10, fill=(*accent, 245))
        draw.text((106, 892 + (pill_box[3] - pill_box[1] - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=800, max_lines=2, start_size=46, min_size=28, prefer_devanagari=use_hi
        )
        ty = 952
        max_x1 = 90
        for ln in lines:
            bb = draw.textbbox((90, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((90, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += int(f_size * 1.25)
        elements.append({
            "role": "signoff_cta",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [90, 952, min(916, max_x1), min(1110, ty)],
        })

    out_png.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_png, format="PNG")
    return out_png, elements


def _render_motion_segment(
    *,
    bg_image: Path,
    hud_png: Path,
    callout_png: Path | None,
    duration_sec: float,
    motion_idx: int,
    out_mp4: Path,
) -> Path:
    """Render one animated 1080x1920 30fps segment with continuous Ken Burns motion + floating callout."""
    fps = 30
    n_frames = max(15, int(round(duration_sec * fps)))
    denom = max(1, n_frames - 1)

    # Alternate smooth Ken Burns zoom & pan vectors across segments (zero static frames > 0.5s)
    mode = motion_idx % 4
    if mode == 0:
        z_expr = f"1.04+0.15*(on/{denom})"
        x_expr = f"(iw-iw/zoom)*(0.20+0.60*(on/{denom}))"
        y_expr = f"(ih-ih/zoom)*(0.32+0.30*(on/{denom}))"
    elif mode == 1:
        z_expr = f"1.19-0.15*(on/{denom})"
        x_expr = f"(iw-iw/zoom)*(0.80-0.60*(on/{denom}))"
        y_expr = f"(ih-ih/zoom)*(0.52-0.26*(on/{denom}))"
    elif mode == 2:
        z_expr = f"1.05+0.14*(on/{denom})"
        x_expr = f"(iw-iw/zoom)*(0.25+0.50*(on/{denom}))"
        y_expr = f"(ih-ih/zoom)*(0.62-0.38*(on/{denom}))"
    else:
        z_expr = f"1.18-0.14*(on/{denom})"
        x_expr = f"(iw-iw/zoom)*(0.75-0.50*(on/{denom}))"
        y_expr = f"(ih-ih/zoom)*(0.24+0.38*(on/{denom}))"

    bg_chain = (
        f"[0:v]scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,setsar=1,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={n_frames}:s={CANVAS_W}x{CANVAS_H}:fps={fps},"
        f"trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS,format=yuv420p[bg]"
    )

    inputs = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(bg_image),
        "-loop", "1", "-framerate", str(fps), "-t", f"{duration_sec:.3f}", "-i", str(hud_png),
    ]

    if callout_png is not None:
        inputs.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{duration_sec:.3f}", "-i", str(callout_png)])
        # Smooth safe-zone-locked drop-in + gentle broadcast hover (y stays strictly in [332, 352])
        fc = (
            f"{bg_chain};"
            f"[bg][1:v]overlay=0:0:shortest=1[hud];"
            f"[hud][2:v]overlay=x=64:y='332+14*min(1,t/0.45)+4*sin(2*PI*t/3.2)':shortest=1,"
            f"fps={fps},settb=1/30000,format=yuv420p[v]"
        )
    else:
        fc = (
            f"{bg_chain};"
            f"[bg][1:v]overlay=0:0:shortest=1,"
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
    bg_images: list[Path],
    master_audio_wav: Path,
    channel_name: str,
    accent_hex: str,
    out_mp4: Path,
    work_dir: Path,
    date_label: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Compose a 45-60s multi-story 9:16 Global News Briefing strictly inside safe zones."""
    n_expected = len(briefing.stories) + 2  # hook + N stories + signoff
    if len(segment_bounds) != n_expected:
        raise ValueError(f"Expected {n_expected} segment_bounds, got {len(segment_bounds)}")
    if len(bg_images) != n_expected:
        raise ValueError(f"Expected {n_expected} bg_images, got {len(bg_images)}")

    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    total_dur = max(1.0, float(segment_bounds[-1][1]))
    min_seg_dur = min(max(0.2, b[1] - b[0]) for b in segment_bounds)
    xfade_dur = round(min(0.28, min_seg_dur * 0.32), 3)

    if not date_label:
        date_label = dt.datetime.now(dt.UTC).strftime("%b %d • GLOBAL BRIEFING")

    # 1. Top broadcast chrome + segment boundary dividers
    end_ratios = [round(b[1] / total_dur, 4) for b in segment_bounds]
    top_chrome_png, top_elements = _build_top_chrome_png(
        channel_name=channel_name,
        date_label=date_label,
        accent_hex=accent_hex,
        segment_end_ratios=end_ratios,
        out_png=work_dir / "top_chrome.png",
    )

    # 2. Kinetic word-synced ASS captions
    use_hi = _has_devanagari(briefing.hook_text) or any(_has_devanagari(s.short_headline) for s in briefing.stories)
    ass_path, cue_count = _write_kinetic_briefing_ass(
        word_timings,
        work_dir / "briefing_captions.ass",
        prefer_devanagari=use_hi,
    )

    # 3. Render each animated segment clip with continuous Ken Burns motion + per-segment HUD
    seg_clips: list[Path] = []
    manifest_segments: list[dict[str, Any]] = []
    region_previews = [(s.region_tag, s.accent_color) for s in briefing.stories]
    n_stories = len(briefing.stories)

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
                accent_hex=accent_hex,
                headline=hook_title,
                region_pill="BREAKING BRIEFING",
                source_badge="",
                out_png=work_dir / f"hud_{idx}.png",
                subtitle_pills=region_previews,
            )
            callout_png, callout_elem = _build_callout_card_png(
                f"{n_stories} STORIES • 60 SECONDS",
                accent_hex,
                work_dir / f"callout_{idx}.png",
            )
        elif idx <= n_stories:
            st = briefing.stories[idx - 1]
            seg_id = f"story_{idx - 1}"
            seg_kind = "story"
            hud_png, seg_elems = _build_segment_hud_png(
                kind="story",
                accent_hex=st.accent_color,
                headline=st.short_headline,
                region_pill=f"{st.region_tag}  •  {idx}/{n_stories}",
                source_badge=st.source_badge,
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
            cta_title = "कल के अपडेट के लिए फॉलो करें" if use_hi else "FOLLOW FOR TOMORROW'S UPDATE"
            hud_png, seg_elems = _build_segment_hud_png(
                kind="signoff",
                accent_hex=accent_hex,
                headline=cta_title,
                region_pill="DAILY UPDATE COMPLETE",
                source_badge="",
                out_png=work_dir / f"hud_{idx}.png",
            )

        seg_mp4 = _render_motion_segment(
            bg_image=bg_images[idx],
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
        manifest_segments.append({
            "id": seg_id,
            "kind": seg_kind,
            "start_sec": round(s_start, 3),
            "end_sec": round(s_end, 3),
            "elements": all_elems,
        })

    # 4. Chain segments via exact slideleft xfade transitions + live progress bar + top chrome + ASS captions + master audio
    cmd: list[str] = [_ffmpeg(), "-y", "-loglevel", "error"]
    for clip in seg_clips:
        cmd.extend(["-i", str(clip)])
    top_idx = len(seg_clips)
    audio_idx = top_idx + 1
    cmd.extend(["-loop", "1", "-framerate", "30", "-t", f"{total_dur:.3f}", "-i", str(top_chrome_png)])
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

    # Live animated progress bar clipped strictly to 836x10 at (72, 290) beneath top_chrome dividers
    acc_hex_clean = accent_hex.lstrip("#")
    fc_parts.append(f"color=c=0x1E293B@0.78:s=836x10:r=30:d={total_dur:.3f},format=rgba[p_track]")
    fc_parts.append(f"color=c=0x{acc_hex_clean}@1.0:s=836x10:r=30:d={total_dur:.3f},format=rgba[p_fill]")
    fc_parts.append(
        f"[p_track][p_fill]overlay=x='-834+834*min(1,t/{total_dur:.3f})':y=0:format=rgb:shortest=1[p_bar]"
    )
    fc_parts.append(f"[{cur_label}][p_bar]overlay=x=72:y=290:shortest=1[v_bar]")
    fc_parts.append(f"[v_bar][{top_idx}:v]overlay=0:0:shortest=1[v_chrome]")

    if cue_count > 0:
        ass_esc = _escape_ff_filter_path(ass_path)
        fc_parts.append(f"[v_chrome]ass='{ass_esc}',format=yuv420p[v_out]")
    else:
        fc_parts.append("[v_chrome]format=yuv420p[v_out]")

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
        "total_duration_sec": total_dur,
        "story_count": len(briefing.stories),
        "mascot_enabled": False,
        "ass_captions": {
            "path": str(ass_path),
            "margin_l": ASS_MARGIN_L,
            "margin_r": ASS_MARGIN_R,
            "margin_v": ASS_MARGIN_V,
            "alignment": 2,
            "cue_count": cue_count,
        },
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
