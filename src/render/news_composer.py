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
from src.geo.map_renderer import render_country_viewport_map, render_newsroom_studio_backdrop
from src.render.mascot_anchor import (
    ANCHOR_FACE_ROI,
    ANCHOR_Y0,
    MoodName,
    render_studio_anchor_desk,
    resolve_mascot_sprites_dir,
)
from src.voice.tts import analyze_broadcast_audio_metrics

if TYPE_CHECKING:
    from src.editions import EditionSpec
    from src.images.sourcer import VerifiedStoryVisual
    from src.script.writer import BriefingScript
    from src.voice.tts import WordTiming

# Broadcast 9:16 Studio Layout Geometry (1080x1920)
CANVAS_W = 1080
CANVAS_H = 1920
# Cross-platform safety constants (top chrome centered with 48px L/R; lower captions maintain right >= 150px)
SAFE_LEFT = 48
SAFE_RIGHT = 1032
SAFE_TOP = 156
SAFE_BOTTOM = 1540  # Anchor head/muzzle & raised desk badge sit strictly above bottom 380px Shorts/Reels UI (y <= 1540)
LOWER_SAFE_RIGHT = 930  # >= 150px right clearance in lower half for Shorts/Reels action icons

# Cohesive 4-Zone Broadcast Newsroom Coordinates (ZERO overlap between zones!)
HEADER_BBOX = [48, 164, 1032, 248]         # Zone 1: Centered top bar (984px wide, 48px L/R margins)
PROGRESS_BBOX = [64, 226, 1016, 236]       # Dynamic 3/4/5-segment progress track (952x10)
MONITOR_BBOX = [48, 264, 1032, 980]        # Zone 2: Centered Studio LED Video Wall + attached Lower-Third (984px wide)
VIEWPORT_BBOX = [52, 268, 1028, 818]       # Upper widescreen LED display (976x550 ~ 16:9)
VIEWPORT_W = VIEWPORT_BBOX[2] - VIEWPORT_BBOX[0]  # 976
VIEWPORT_H = VIEWPORT_BBOX[3] - VIEWPORT_BBOX[1]  # 550
LOWER_THIRD_BBOX = [48, 818, 1032, 980]    # Seamlessly attached lower-third headline strip
CAPTION_BBOX = [64, 1000, 920, 1134]       # Zone 3: Kinetic captions strip (right >= 160px, cleanly above anchor!)

ASS_MARGIN_L = 64
ASS_MARGIN_R = 160   # >= 150px right clearance from Shorts/Reels action buttons
ASS_MARGIN_V = 1020  # Top-center Alignment=8 at y=1020 -> cleanly inside y=1000..1134 between Monitor & Anchor Desk!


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
    s = str(hex_color or "#DC2626").strip().lstrip("#")
    if len(s) != 6:
        return (220, 38, 38)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _sanitize_editorial_attribution(attr: str) -> str:
    """Ensure only clean editorial credits appear on screen (never internal pipeline/scraper/Commons strings)."""
    clean = " ".join(str(attr or "").strip().split())
    if not clean:
        return ""
    low = clean.lower()
    if any(bad in low for bad in ("verified wire", "generated data card", "placeholder")):
        return ""
    clean = re.sub(r"\bWikimedia\s+Commons\b", "Wikimedia", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\bCommons\b", "Wikimedia", clean, flags=re.IGNORECASE)
    return clean.strip()


def _fit_wrapped_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_lines: int = 2,
    *,
    start_size: int = 40,
    min_size: int = 22,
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


def _fmt_ass_cs(cs_total: int) -> str:
    """Format exact integer centiseconds into ASS timestamp H:MM:SS.CC (zero float rounding drift)."""
    cs_clamped = max(0, int(cs_total))
    h = cs_clamped // 360000
    m = (cs_clamped // 6000) % 60
    s = (cs_clamped // 100) % 60
    cs = cs_clamped % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _fmt_ass_time(sec: float) -> str:
    return _fmt_ass_cs(int(round(max(0.0, float(sec)) * 100.0)))


def _escape_ff_filter_path(path: Path) -> str:
    s = str(path.resolve()).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def _write_kinetic_briefing_ass(
    word_timings: list[WordTiming],
    out_ass: Path,
    *,
    segment_bounds: list[tuple[float, float]] | None = None,
    prefer_devanagari: bool = False,
) -> tuple[Path, int, dict[str, Any]]:
    """Generate strict non-overlapping centisecond-safe kinetic captions flushed cleanly on every segment boundary."""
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
        f"Style: Kinetic,{font_name},46,&H00FFFFFF,&H0038D9FF,&H00060A14,&H96060A14,"
        f"-1,0,0,0,100,100,0,0,1,4.5,2,8,{ASS_MARGIN_L},{ASS_MARGIN_R},{ASS_MARGIN_V},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    def _resolve_seg_idx(wt: WordTiming) -> int:
        if segment_bounds:
            for idx_b, (b0, b1) in enumerate(segment_bounds):
                if b0 - 0.005 <= wt.start_sec < b1:
                    return idx_b
            return max(0, len(segment_bounds) - 1)
        return int(getattr(wt, "segment_idx", 0))

    # 1. Group words into compact 3-4 word chunks, flushing strictly on EVERY segment boundary!
    chunks: list[tuple[int, list[WordTiming]]] = []
    buf: list[WordTiming] = []
    buf_seg = -1
    for wt in word_timings:
        seg_i = _resolve_seg_idx(wt)
        if buf:
            gap = wt.start_sec - buf[-1].end_sec
            char_len = sum(len(x.text) + 1 for x in buf) + len(wt.text)
            prev_end_punct = buf[-1].text.endswith((".", "!", "?", "।"))
            seg_changed = seg_i != buf_seg or int(getattr(wt, "segment_idx", seg_i)) != int(
                getattr(buf[-1], "segment_idx", buf_seg)
            )
            if seg_changed or len(buf) >= 4 or char_len > 30 or gap > 0.30 or prev_end_punct:
                chunks.append((buf_seg, buf))
                buf = []
        if not buf:
            buf_seg = seg_i
        buf.append(wt)
    if buf:
        chunks.append((buf_seg, buf))

    # 2. Convert into integer-centisecond cues [cs0, cs1, chunk_id, line_text]
    raw_cues: list[list[Any]] = []
    for chunk_id, (seg_i, chunk) in enumerate(chunks):
        seg_max_cs: int | None = None
        if segment_bounds and 0 <= seg_i < len(segment_bounds) - 1:
            # Flush active caption at least 0.03s before the next segment begins
            seg_max_cs = max(0, int(round((segment_bounds[seg_i][1] - 0.03) * 100.0)))

        for active_i, wt in enumerate(chunk):
            t0 = max(0.0, wt.start_sec)
            t1 = chunk[active_i + 1].start_sec if active_i + 1 < len(chunk) else wt.end_sec
            cs0 = max(0, int(round(t0 * 100.0)))
            cs1 = max(cs0 + 4, int(round(t1 * 100.0)))
            if seg_max_cs is not None and active_i == len(chunk) - 1:
                cs1 = min(cs1, max(cs0 + 2, seg_max_cs))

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
            raw_cues.append([cs0, cs1, chunk_id, " ".join(parts)])

    # 3. Enforce strict centisecond non-overlapping invariant:
    #    - Within same chunk: cue[i].end <= cue[i+1].start (zero overlap, seamless active-word handoff)
    #    - Across distinct chunks / segments: chunk[k].end <= chunk[k+1].start - 3cs (0.03s clear flush!)
    final_cues: list[list[Any]] = []
    for cue in raw_cues:
        cs0, cs1, cid, line = int(cue[0]), int(cue[1]), int(cue[2]), str(cue[3])
        if final_cues:
            prev = final_cues[-1]
            same_chunk = prev[2] == cid
            req_gap = 0 if same_chunk else 3
            if prev[1] > cs0 - req_gap:
                target_prev_end = cs0 - req_gap
                if target_prev_end >= prev[0] + 2:
                    prev[1] = target_prev_end
                else:
                    prev[1] = max(prev[0] + 2, min(prev[1], target_prev_end))
                    cs0 = max(cs0, prev[1] + req_gap)
        if cs1 <= cs0 + 1:
            cs1 = cs0 + 2
        final_cues.append([cs0, cs1, cid, line])

    # Final defensive verification pass ensuring 0 overlapping pairs across every rendered Dialogue line
    verified_cues: list[list[Any]] = []
    for cue in final_cues:
        if verified_cues:
            prev = verified_cues[-1]
            req_gap = 0 if prev[2] == cue[2] else 3
            if prev[1] > cue[0] - req_gap:
                if cue[0] - req_gap >= prev[0] + 2:
                    prev[1] = cue[0] - req_gap
                else:
                    cue[0] = prev[1] + req_gap
                    if cue[1] <= cue[0] + 1:
                        cue[1] = cue[0] + 2
        verified_cues.append(cue)

    overlapping_pairs = 0
    min_inter_chunk_gap_cs: int | None = None
    for i in range(len(verified_cues) - 1):
        c_cur = verified_cues[i]
        c_nxt = verified_cues[i + 1]
        if c_cur[1] > c_nxt[0]:
            overlapping_pairs += 1
        if c_cur[2] != c_nxt[2]:
            gap_cs = c_nxt[0] - c_cur[1]
            min_inter_chunk_gap_cs = gap_cs if min_inter_chunk_gap_cs is None else min(min_inter_chunk_gap_cs, gap_cs)

    events = [
        f"Dialogue: 0,{_fmt_ass_cs(c[0])},{_fmt_ass_cs(c[1])},Kinetic,,0,0,0,,{c[3]}\n"
        for c in verified_cues
    ]

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "".join(events), encoding="utf-8")

    ass_meta = {
        "path": str(out_ass),
        "margin_l": ASS_MARGIN_L,
        "margin_r": ASS_MARGIN_R,
        "margin_v": ASS_MARGIN_V,
        "alignment": 8,
        "cue_count": len(events),
        "chunk_count": len(chunks),
        "overlapping_pairs": overlapping_pairs,
        "min_inter_chunk_gap_sec": round((min_inter_chunk_gap_cs or 0) / 100.0, 3),
        "bbox": list(CAPTION_BBOX),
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
    """Render CENTERED top broadcast bar [48..1032, 164..248] with dynamic N-segment progress track."""
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    p_rgb = _hex_to_rgb(primary_hex)
    s_rgb = _hex_to_rgb(secondary_hex)
    use_hi = _has_devanagari(brand_title)

    x0, y0, x1, y1 = HEADER_BBOX
    # Soft studio glass shadow + dark frosted header housing
    draw.rounded_rectangle([x0 - 2, y0 + 4, x1 + 2, y1 + 6], radius=16, fill=(2, 5, 12, 145))
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=14,
        fill=(10, 16, 30, 236),
        outline=(255, 255, 255, 42),
        width=2,
    )
    # Dual-tone edition top rim glow
    mid_x = x0 + (x1 - x0) // 2
    draw.rectangle([x0 + 18, y0, mid_x, y0 + 4], fill=(*p_rgb, 255))
    draw.rectangle([mid_x, y0, x1 - 18, y0 + 4], fill=(*s_rgb, 255))

    # Live pulse dot + Edition brand title
    draw.ellipse([x0 + 20, y0 + 21, x0 + 36, y0 + 37], fill=(*p_rgb, 255))
    brand_txt, f_brand, _, bw, bh = _fit_single_line(
        draw, brand_title.upper(), max_width=520, start_size=26, min_size=16, prefer_devanagari=use_hi
    )
    draw.text((x0 + 48, y0 + 15), brand_txt, fill=(255, 255, 255, 255), font=f_brand)

    # Right date + dynamic story count badge
    date_txt, f_date, _, dw, dh = _fit_single_line(
        draw, date_edition_label.upper(), max_width=340, start_size=20, min_size=13
    )
    dx = x1 - 20 - dw
    draw.text((dx, y0 + 19), date_txt, fill=(208, 222, 242, 240), font=f_date)

    # Transparent cutout for the live dynamic 3/4/5-segment progress bar at PROGRESS_BBOX
    tx0, ty0, tx1, ty1 = PROGRESS_BBOX
    img.paste((0, 0, 0, 0), (tx0, ty0, tx1, ty1))
    track_w = tx1 - tx0
    for ratio in segment_end_ratios[:-1]:
        if 0.03 < ratio < 0.97:
            div_x = int(tx0 + track_w * ratio)
            draw.rectangle([div_x - 3, ty0 - 1, div_x + 3, ty1 + 1], fill=(10, 16, 30, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")

    elements = [
        {"role": "header_bar", "group": "chrome", "text": "", "source_text": "", "bbox": list(HEADER_BBOX)},
        {
            "role": "channel_brand",
            "group": "chrome",
            "text": brand_txt,
            "source_text": brand_title.upper(),
            "bbox": [x0 + 48, y0 + 15, x0 + 48 + bw, y0 + 15 + bh],
        },
        {
            "role": "date_badge",
            "group": "chrome",
            "text": date_txt,
            "source_text": date_edition_label.upper(),
            "bbox": [dx, y0 + 19, dx + dw, y0 + 19 + dh],
        },
        {"role": "progress_bar", "group": "chrome", "text": "", "source_text": "", "bbox": list(PROGRESS_BBOX)},
    ]
    return out_png, elements


def _build_callout_card_png(
    callout_text: str,
    accent_hex: str,
    out_png: Path,
) -> tuple[Path, dict[str, Any]]:
    """Build crisp stat callout pill tucked cleanly at top-left of the studio LED monitor ([68..520, 284..338])."""
    clean = " ".join(str(callout_text or "").strip().split()).upper()
    use_hi = _has_devanagari(clean)
    tmp = Image.new("RGBA", (540, 80), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tmp)
    txt, fnt, _, tw, th = _fit_single_line(
        tdraw, clean, max_width=400, start_size=24, min_size=15, prefer_devanagari=use_hi
    )
    card_w = min(450, max(164, tw + 50))
    card_h = max(48, th + 22)
    card_w += card_w % 2
    card_h += card_h % 2

    accent = _hex_to_rgb(accent_hex)
    card = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle(
        [0, 0, card_w - 1, card_h - 1],
        radius=10,
        fill=(9, 15, 28, 228),
        outline=(*accent, 240),
        width=2,
    )
    draw.rectangle([2, 7, 9, card_h - 7], fill=(*accent, 255))
    draw.text((20, (card_h - th) // 2 - 2), txt, fill=(255, 255, 255, 255), font=fnt)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_png, format="PNG")
    elem = {
        "role": "data_callout",
        "group": "monitor_overlay",
        "text": txt,
        "source_text": clean,
        "bbox": [68, 284, 68 + card_w, 284 + card_h],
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


def _build_monitor_hud_png(
    *,
    kind: str,
    accent_hex: str,
    edition_hex: str,
    headline: str,
    region_pill: str,
    source_badge: str,
    viewport_attribution: str,
    countries: list[str],
    out_png: Path,
    subtitle_pills: list[tuple[str, str, list[str]]] | None = None,
    trust_ticker: str = "",
) -> tuple[Path, list[dict[str, Any]]]:
    """Render the Studio Video Wall Monitor bevel + subtle NEWS246 bezel watermark + Broadcast Trust Lower-Third."""
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    accent = _hex_to_rgb(accent_hex)
    ed_rgb = _hex_to_rgb(edition_hex)
    use_hi = _has_devanagari(headline)

    mx0, my0, mx1, my1 = MONITOR_BBOX
    vx0, vy0, vx1, vy1 = VIEWPORT_BBOX
    lx0, ly0, lx1, ly1 = LOWER_THIRD_BBOX

    # 1. Soft studio wall drop shadow & subtle edition accent outer glow behind the LED display monitor
    for pad, alpha in ((14, 24), (8, 42), (4, 70)):
        draw.rounded_rectangle([mx0 - pad, my0 - pad + 4, mx1 + pad, my1 + pad + 8], radius=22, fill=(2, 5, 12, alpha))
    draw.rounded_rectangle([mx0 - 3, my0 - 3, mx1 + 3, my1 + 3], radius=19, outline=(*ed_rgb, 115), width=3)

    # 2. Dark brushed-metal / glass outer studio monitor housing (screen window punched transparent!)
    draw.rounded_rectangle([mx0, my0, mx1, my1], radius=16, fill=(11, 17, 31, 246), outline=(140, 165, 200, 75), width=2)
    overlay.paste((0, 0, 0, 0), (vx0, vy0, vx1, vy1))
    draw.rectangle([vx0 - 1, vy0 - 1, vx1 + 1, vy1 + 1], outline=(255, 255, 255, 34), width=1)

    elements: list[dict[str, Any]] = [
        {"role": "monitor_frame", "group": "monitor", "text": "", "source_text": "", "bbox": list(MONITOR_BBOX)},
        {"role": "viewport_frame", "group": "monitor", "text": "", "source_text": "", "bbox": list(VIEWPORT_BBOX)},
    ]

    # 2b. Subtle broadcast glass NEWS246 studio monitor bezel watermark (top-right inside LED frame)
    mb_x0, mb_y0, mb_x1, mb_y1 = vx1 - 126, vy0 + 10, vx1 - 10, vy0 + 38
    draw.rounded_rectangle(
        [mb_x0, mb_y0, mb_x1, mb_y1],
        radius=7,
        fill=(9, 15, 28, 168),
        outline=(255, 255, 255, 48),
        width=1,
    )
    f_mb = _load_font(15)
    n_bb = draw.textbbox((0, 0), "NEWS", font=f_mb)
    nw = int(n_bb[2] - n_bb[0])
    nh = int(n_bb[3] - n_bb[1])
    mb_ty = mb_y0 + (mb_y1 - mb_y0 - nh) // 2 - 1
    draw.text((mb_x0 + 14, mb_ty), "NEWS", fill=(235, 242, 252, 220), font=f_mb)
    draw.text((mb_x0 + 14 + nw + 2, mb_ty), "246", fill=(*ed_rgb, 240), font=f_mb)
    elements.append({
        "role": "monitor_brand",
        "group": "monitor_overlay",
        "text": "NEWS246",
        "source_text": "NEWS246",
        "bbox": [mb_x0, mb_y0, mb_x1, mb_y1],
    })

    # 3. Clean small attribution tag inside bottom-right of LED screen (only clean editorial credits)
    clean_attr = _sanitize_editorial_attribution(viewport_attribution)
    if clean_attr:
        attr_txt, f_attr, _, aw, ah = _fit_single_line(
            draw, clean_attr, max_width=320, start_size=16, min_size=12
        )
        ab_w = aw + 20
        ab_h = max(26, ah + 8)
        ab_x1 = vx1 - 12
        ab_y1 = vy1 - 10
        ab_x0 = ab_x1 - ab_w
        ab_y0 = ab_y1 - ab_h
        draw.rounded_rectangle([ab_x0, ab_y0, ab_x1, ab_y1], radius=6, fill=(7, 11, 22, 215))
        draw.text((ab_x0 + 10, ab_y0 + (ab_h - ah) // 2 - 1), attr_txt, fill=(216, 228, 244, 242), font=f_attr)
        elements.append({
            "role": "photo_credit",
            "group": "monitor_overlay",
            "text": attr_txt,
            "source_text": clean_attr,
            "bbox": [ab_x0, ab_y0, ab_x1, ab_y1],
        })

    # 4. Seamlessly Attached Broadcast Lower-Third Strip ([48..1032, 818..980])
    draw.rectangle([lx0 + 2, ly0, lx1 - 2, ly0 + 3], fill=(*accent, 245))
    draw.rectangle([lx0 + 2, ly0 + 3, lx0 + 10, ly1 - 28], fill=(*accent, 255))

    has_ticker = bool(trust_ticker.strip())
    head_max_y = ly1 - 30 if has_ticker else ly1 - 8

    if kind == "story":
        row_y = ly0 + 11
        cursor_x = lx0 + 22
        flag_isos = list(countries[:2]) if countries else ["GLOBAL"]
        for f_idx, iso in enumerate(flag_isos):
            flag_im = render_flag_icon(iso, width=40, height=28)
            overlay.paste(flag_im, (cursor_x, row_y + 1), flag_im)
            elements.append({
                "role": f"flag_icon_{f_idx}",
                "group": "lower_third",
                "text": "",
                "source_text": "",
                "bbox": [cursor_x, row_y + 1, cursor_x + 40, row_y + 29],
            })
            cursor_x += 46

        # Verified Wire Source Pill with emerald trust indicator dot
        src_txt, f_src, _, sw, sh = _fit_single_line(
            draw, source_badge, max_width=242, start_size=15, min_size=11
        )
        sb_w = sw + 30
        sb_h = 28
        sb_x1 = lx1 - 16
        sb_x0 = sb_x1 - sb_w
        sb_y0 = row_y + 1
        sb_y1 = sb_y0 + sb_h
        draw.rounded_rectangle(
            [sb_x0, sb_y0, sb_x1, sb_y1],
            radius=7,
            fill=(15, 29, 52, 232),
            outline=(52, 211, 153, 150),
            width=1,
        )
        draw.ellipse([sb_x0 + 8, sb_y0 + 10, sb_x0 + 16, sb_y0 + 18], fill=(52, 211, 153, 255))
        draw.text((sb_x0 + 22, sb_y0 + (sb_h - sh) // 2 - 1), src_txt, fill=(214, 232, 250, 248), font=f_src)
        elements.append({
            "role": "source_badge",
            "group": "lower_third",
            "text": src_txt,
            "source_text": source_badge,
            "bbox": [sb_x0, sb_y0, sb_x1, sb_y1],
        })

        pill_avail_w = max(170, sb_x0 - 12 - cursor_x - 24)
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=pill_avail_w, start_size=18, min_size=12
        )
        pill_box = [cursor_x, row_y, cursor_x + pw + 24, row_y + 30]
        draw.rounded_rectangle(pill_box, radius=8, fill=(*accent, 240))
        draw.text((cursor_x + 12, row_y + (30 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "lower_third",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=936, max_lines=2, start_size=36, min_size=22, prefer_devanagari=use_hi
        )
        line_h = int(f_size * 1.18)
        ty = ly0 + 49 + (16 if len(lines) == 1 else 1)
        max_x1 = lx0 + 22
        for ln in lines:
            bb = draw.textbbox((lx0 + 22, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((lx0 + 22, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += line_h
        elements.append({
            "role": "headline",
            "group": "lower_third",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [lx0 + 22, ly0 + 49, min(lx1 - 16, max_x1), min(head_max_y, ty)],
        })

    elif kind == "hook":
        row_y = ly0 + 11
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=420, start_size=18, min_size=13
        )
        pill_box = [lx0 + 22, row_y, lx0 + 22 + pw + 24, row_y + 30]
        draw.rounded_rectangle(pill_box, radius=8, fill=(*accent, 245))
        draw.text((lx0 + 34, row_y + (30 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "lower_third",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        if subtitle_pills:
            px = pill_box[2] + 14
            for idx_p, (reg_lbl, reg_hex, c_list) in enumerate(subtitle_pills[:5]):
                rcol = _hex_to_rgb(reg_hex)
                c_iso = c_list[0] if c_list else "GLOBAL"
                ptxt, pf, _, ptw, pth = _fit_single_line(
                    draw, f"{idx_p + 1}. {reg_lbl}", max_width=155, start_size=14, min_size=11
                )
                bw_p = 28 + ptw + 14
                if px + bw_p > lx1 - 16:
                    break
                pbox = [px, row_y + 1, px + bw_p, row_y + 29]
                draw.rounded_rectangle(pbox, radius=7, fill=(*rcol, 225))
                fi = render_flag_icon(c_iso, width=22, height=15)
                overlay.paste(fi, (px + 5, row_y + 7), fi)
                draw.text((px + 32, row_y + 1 + (28 - pth) // 2 - 1), ptxt, fill=(255, 255, 255, 255), font=pf)
                elements.append({
                    "role": f"preview_region_{idx_p}",
                    "group": "lower_third",
                    "text": ptxt,
                    "source_text": f"{idx_p + 1}. {reg_lbl}",
                    "bbox": pbox,
                })
                px += bw_p + 8

        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=936, max_lines=2, start_size=34, min_size=20, prefer_devanagari=use_hi
        )
        ty = ly0 + 51 + (14 if len(lines) == 1 else 0)
        max_x1 = lx0 + 22
        for ln in lines:
            bb = draw.textbbox((lx0 + 22, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((lx0 + 22, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += int(f_size * 1.18)
        elements.append({
            "role": "hero_title",
            "group": "lower_third",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [lx0 + 22, ly0 + 51, min(lx1 - 16, max_x1), min(head_max_y, ty)],
        })

    else:
        row_y = ly0 + 11
        pill_txt, f_pill, _, pw, ph = _fit_single_line(
            draw, region_pill.upper(), max_width=460, start_size=18, min_size=13
        )
        pill_box = [lx0 + 22, row_y, lx0 + 22 + pw + 24, row_y + 30]
        draw.rounded_rectangle(pill_box, radius=8, fill=(*accent, 245))
        draw.text((lx0 + 34, row_y + (30 - ph) // 2 - 1), pill_txt, fill=(255, 255, 255, 255), font=f_pill)
        elements.append({
            "role": "region_pill",
            "group": "lower_third",
            "text": pill_txt,
            "source_text": region_pill.upper(),
            "bbox": pill_box,
        })

        lines, f_head, f_size = _fit_wrapped_lines(
            draw, headline, max_width=936, max_lines=2, start_size=34, min_size=22, prefer_devanagari=use_hi
        )
        ty = ly0 + 52 + (14 if len(lines) == 1 else 0)
        max_x1 = lx0 + 22
        for ln in lines:
            bb = draw.textbbox((lx0 + 22, ty), ln, font=f_head)
            max_x1 = max(max_x1, int(bb[2]))
            draw.text((lx0 + 22, ty), ln, fill=(255, 255, 255, 255), font=f_head)
            ty += int(f_size * 1.18)
        elements.append({
            "role": "signoff_cta",
            "group": "lower_third",
            "text": " ".join(lines),
            "source_text": " ".join(headline.split()),
            "bbox": [lx0 + 22, ly0 + 52, min(lx1 - 16, max_x1), min(head_max_y, ty)],
        })

    # 4b. Crisp Broadcast Editorial Fact-Desk Verification Bar along bottom edge of lower-third (y=954..976)
    if has_ticker:
        tk_y0, tk_y1 = ly1 - 24, ly1 - 3
        draw.line([(lx0 + 16, tk_y0 - 2), (lx1 - 16, tk_y0 - 2)], fill=(140, 170, 212, 52), width=1)
        draw.rectangle([lx0 + 16, tk_y0, lx1 - 16, tk_y1], fill=(7, 12, 24, 210))
        draw.ellipse([lx0 + 24, tk_y0 + 6, lx0 + 32, tk_y0 + 14], fill=(52, 211, 153, 255))
        tk_txt, f_tk, _, tw, th = _fit_single_line(
            draw, trust_ticker.strip().upper(), max_width=(lx1 - lx0 - 64), start_size=13, min_size=10
        )
        draw.text((lx0 + 40, tk_y0 + (tk_y1 - tk_y0 - th) // 2 - 1), tk_txt, fill=(182, 206, 234, 238), font=f_tk)
        elements.append({
            "role": "trust_ticker",
            "group": "lower_third",
            "text": tk_txt,
            "source_text": trust_ticker.strip().upper(),
            "bbox": [lx0 + 24, tk_y0, min(lx1 - 16, lx0 + 44 + tw), tk_y1],
        })

    out_png.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_png, format="PNG")
    return out_png, elements


def _build_hook_flash_overlay_png(
    *,
    flash_label: str,
    countries: list[str],
    story_num: int,
    total_stories: int,
    accent_hex: str,
    out_png: Path,
) -> Path:
    """Build bold 2-3 word high-stakes flash badge overlaid on each 0.8s-1.0s hook story flash cut."""
    img = Image.new("RGBA", (VIEWPORT_W, VIEWPORT_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    accent = _hex_to_rgb(accent_hex)
    clean_lbl = " ".join(str(flash_label or "").strip().split()).upper()
    use_hi = _has_devanagari(clean_lbl)

    # Subtle bottom gradient vignette so flash pill pops crisply over bright photos
    for y in range(VIEWPORT_H - 125, VIEWPORT_H):
        a = int(165 * ((y - (VIEWPORT_H - 125)) / 125.0))
        draw.line([(0, y), (VIEWPORT_W, y)], fill=(6, 10, 20, a))

    # Bold high-contrast flash pill at bottom-left inside the LED screen
    txt, f_lbl, _, tw, th = _fit_single_line(
        draw, clean_lbl, max_width=560, start_size=34, min_size=20, prefer_devanagari=use_hi
    )
    f_num = _load_font(20)
    num_str = f"0{story_num}/{total_stories}"
    n_bb = draw.textbbox((0, 0), num_str, font=f_num)
    nw = int(n_bb[2] - n_bb[0])
    nh = int(n_bb[3] - n_bb[1])

    flag_iso = countries[0] if countries else "GLOBAL"
    pill_h = max(62, th + 24)
    pill_w = min(VIEWPORT_W - 44, 18 + 44 + 14 + nw + 18 + tw + 26)
    px0, py0 = 20, VIEWPORT_H - pill_h - 18
    px1, py1 = px0 + pill_w, py0 + pill_h

    draw.rounded_rectangle(
        [px0, py0, px1, py1],
        radius=12,
        fill=(8, 13, 25, 232),
        outline=(*accent, 245),
        width=3,
    )
    draw.rectangle([px0 + 3, py0 + 8, px0 + 11, py1 - 8], fill=(*accent, 255))

    flag_im = render_flag_icon(flag_iso, width=40, height=28)
    img.paste(flag_im, (px0 + 20, py0 + (pill_h - 28) // 2), flag_im)

    num_x = px0 + 70
    draw.rounded_rectangle(
        [num_x, py0 + (pill_h - 30) // 2, num_x + nw + 14, py0 + (pill_h + 30) // 2],
        radius=6,
        fill=(*accent, 240),
    )
    draw.text((num_x + 7, py0 + (pill_h - nh) // 2 - 2), num_str, fill=(255, 255, 255, 255), font=f_num)
    draw.text((num_x + nw + 24, py0 + (pill_h - th) // 2 - 2), txt, fill=(255, 255, 255, 255), font=f_lbl)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


def _build_beat1_viewport_overlay_png(
    *,
    callout_text: str,
    attribution: str,
    accent_hex: str,
    out_png: Path,
) -> tuple[Path, dict[str, Any], dict[str, Any] | None]:
    """Render Beat 1 LED viewport overlay: top-left concrete Data Callout pill + clean bottom-right attribution."""
    img = Image.new("RGBA", (VIEWPORT_W, VIEWPORT_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    accent = _hex_to_rgb(accent_hex)
    vx0, vy0 = VIEWPORT_BBOX[0], VIEWPORT_BBOX[1]

    # Top-left Data Callout pill (x=16, y=16 in viewport -> [68, 284] in full canvas)
    clean_call = " ".join(str(callout_text or "").strip().split()).upper()
    use_hi = _has_devanagari(clean_call)
    c_txt, f_call, _, cw, ch = _fit_single_line(
        draw, clean_call, max_width=400, start_size=24, min_size=15, prefer_devanagari=use_hi
    )
    card_w = min(450, max(164, cw + 50))
    card_h = max(48, ch + 22)
    cx0, cy0 = 16, 16
    draw.rounded_rectangle(
        [cx0, cy0, cx0 + card_w, cy0 + card_h],
        radius=10,
        fill=(9, 15, 28, 232),
        outline=(*accent, 240),
        width=2,
    )
    draw.rectangle([cx0 + 2, cy0 + 7, cx0 + 9, cy0 + card_h - 7], fill=(*accent, 255))
    draw.text((cx0 + 20, cy0 + (card_h - ch) // 2 - 2), c_txt, fill=(255, 255, 255, 255), font=f_call)
    callout_elem = {
        "role": "data_callout",
        "group": "monitor_overlay",
        "text": c_txt,
        "source_text": clean_call,
        "bbox": [vx0 + cx0, vy0 + cy0, vx0 + cx0 + card_w, vy0 + cy0 + card_h],
    }

    credit_elem: dict[str, Any] | None = None
    clean_attr = _sanitize_editorial_attribution(attribution)
    if clean_attr:
        a_txt, f_attr, _, aw, ah = _fit_single_line(draw, clean_attr, max_width=320, start_size=16, min_size=12)
        ab_w = aw + 20
        ab_h = max(26, ah + 8)
        ab_x1 = VIEWPORT_W - 12
        ab_y1 = VIEWPORT_H - 10
        ab_x0 = ab_x1 - ab_w
        ab_y0 = ab_y1 - ab_h
        draw.rounded_rectangle([ab_x0, ab_y0, ab_x1, ab_y1], radius=6, fill=(7, 11, 22, 215))
        draw.text((ab_x0 + 10, ab_y0 + (ab_h - ah) // 2 - 1), a_txt, fill=(216, 228, 244, 242), font=f_attr)
        credit_elem = {
            "role": "photo_credit",
            "group": "monitor_overlay",
            "text": a_txt,
            "source_text": clean_attr,
            "bbox": [vx0 + ab_x0, vy0 + ab_y0, vx0 + ab_x1, vy0 + ab_y1],
        }

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png, callout_elem, credit_elem


def _build_beat2_viewport_overlay_png(
    *,
    callout_text: str,
    countries: list[str],
    region_tag: str,
    attribution: str,
    accent_hex: str,
    is_map_beat: bool,
    out_png: Path,
) -> Path:
    """Render Beat 2 LED viewport overlay: prominent Data Callout focus card on dark Natural Earth map (or 2nd photo)."""
    img = Image.new("RGBA", (VIEWPORT_W, VIEWPORT_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    accent = _hex_to_rgb(accent_hex)
    clean_call = " ".join(str(callout_text or "").strip().split()).upper()
    use_hi = _has_devanagari(clean_call)

    if is_map_beat:
        # Subtle bottom map scrim + bold editorial Geo Data Callout Card at bottom-left
        for y in range(VIEWPORT_H - 135, VIEWPORT_H):
            a = int(145 * ((y - (VIEWPORT_H - 135)) / 135.0))
            draw.line([(0, y), (VIEWPORT_W, y)], fill=(6, 10, 20, a))

        country_names = [c.name.upper() for iso in countries[:2] if (c := get_country(iso)) is not None]
        geo_lbl = " & ".join(country_names) if country_names else region_tag.upper()

        call_txt, f_call, _, cw, ch = _fit_single_line(
            draw, clean_call, max_width=520, start_size=34, min_size=20, prefer_devanagari=use_hi
        )
        geo_txt, f_geo, _, gw, _gh = _fit_single_line(draw, geo_lbl, max_width=460, start_size=16, min_size=12)

        flags = list(countries[:2]) if countries else ["GLOBAL"]
        flags_w = len(flags) * 38
        card_w = min(640, max(270, max(cw + 44, gw + flags_w + 48)))
        card_h = max(92, ch + 52)
        cx0, cy0 = 20, VIEWPORT_H - card_h - 16
        cx1, cy1 = cx0 + card_w, cy0 + card_h

        draw.rounded_rectangle(
            [cx0, cy0, cx1, cy1],
            radius=12,
            fill=(8, 14, 27, 236),
            outline=(*accent, 245),
            width=2,
        )
        draw.rectangle([cx0 + 2, cy0 + 8, cx0 + 10, cy1 - 8], fill=(*accent, 255))

        fx = cx0 + 20
        for iso in flags:
            fim = render_flag_icon(iso, width=32, height=22)
            img.paste(fim, (fx, cy0 + 12), fim)
            fx += 38
        draw.text((fx + 4, cy0 + 14), geo_txt, fill=(192, 214, 242, 245), font=f_geo)
        draw.text((cx0 + 20, cy0 + 44), call_txt, fill=(255, 255, 255, 255), font=f_call)
    else:
        # 2nd verified event photo keeps crisp top-left Data Callout pill
        c_txt, f_call, _, cw, ch = _fit_single_line(
            draw, clean_call, max_width=400, start_size=24, min_size=15, prefer_devanagari=use_hi
        )
        card_w = min(450, max(164, cw + 50))
        card_h = max(48, ch + 22)
        draw.rounded_rectangle(
            [16, 16, 16 + card_w, 16 + card_h],
            radius=10,
            fill=(9, 15, 28, 232),
            outline=(*accent, 240),
            width=2,
        )
        draw.rectangle([18, 23, 25, 16 + card_h - 7], fill=(*accent, 255))
        draw.text((36, 16 + (card_h - ch) // 2 - 2), c_txt, fill=(255, 255, 255, 255), font=f_call)

    clean_attr = _sanitize_editorial_attribution(attribution)
    if clean_attr:
        a_txt, f_attr, _, aw, ah = _fit_single_line(draw, clean_attr, max_width=320, start_size=16, min_size=12)
        ab_w = aw + 20
        ab_h = max(26, ah + 8)
        ab_x1 = VIEWPORT_W - 12
        ab_y1 = VIEWPORT_H - 10
        ab_x0 = ab_x1 - ab_w
        ab_y0 = ab_y1 - ab_h
        draw.rounded_rectangle([ab_x0, ab_y0, ab_x1, ab_y1], radius=6, fill=(7, 11, 22, 215))
        draw.text((ab_x0 + 10, ab_y0 + (ab_h - ah) // 2 - 1), a_txt, fill=(216, 228, 244, 242), font=f_attr)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


def _bake_studio_frame_mask(studio_backdrop: Path, hud_png: Path, out_png: Path) -> Path:
    """Composite static studio backdrop (LED screen punched transparent) + HUD into ONE RGBA PNG to avoid FFmpeg -loop 1 deadlocks."""
    vx0, vy0, vx1, vy1 = VIEWPORT_BBOX
    with Image.open(studio_backdrop) as bg_im:
        base = bg_im.convert("RGBA").resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
    base.paste((0, 0, 0, 0), (vx0, vy0, vx1, vy1))
    with Image.open(hud_png) as hud_im:
        hud = hud_im.convert("RGBA")
        if hud.size != (CANVAS_W, CANVAS_H):
            hud = hud.resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
        composed = Image.alpha_composite(base, hud)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    composed.save(out_png, format="PNG")
    return out_png


def _render_hook_flash_segment(
    *,
    studio_backdrop: Path,
    flash_photos: list[Path],
    flash_overlays: list[Path],
    hud_png: Path,
    duration_sec: float,
    out_mp4: Path,
) -> Path:
    """Render high-energy rapid flash-cut intro montage (0.8s-1.0s per story photo + bold flash pill; zero -loop 1 inputs)."""
    fps = 30
    n_cuts = max(1, len(flash_photos))
    sub_dur = max(0.35, duration_sec / float(n_cuts))
    frame_mask_png = _bake_studio_frame_mask(studio_backdrop, hud_png, out_mp4.with_suffix(".frame_mask.png"))

    inputs: list[str] = [_ffmpeg(), "-y", "-loglevel", "error", "-i", str(frame_mask_png)]
    fc_parts: list[str] = []
    concat_labels: list[str] = []

    next_in = 1
    for k in range(n_cuts):
        is_last = k == n_cuts - 1
        d_k = max(0.35, duration_sec - sub_dur * k) if is_last else sub_dur
        nf = max(12, int(d_k * fps) + 3)
        denom = max(1, nf - 1)
        ph_idx = next_in
        ov_idx = next_in + 1
        next_in += 2
        inputs.extend(["-i", str(flash_photos[k]), "-i", str(flash_overlays[k])])
        p_expr = f"(0.5-0.5*cos(PI*min(1,on/{denom})))"
        z_expr = f"1.00+0.07*{p_expr}" if k % 2 == 0 else f"1.07-0.07*{p_expr}"
        x_expr = f"(iw-iw/zoom)*(0.44+0.12*{p_expr})"
        fc_parts.append(
            f"[{ph_idx}:v]scale=1180:666:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1180:666:x='(iw-1180)/2':y='if(gt(ih,740),(ih-666)*0.18,(ih-666)/2)',setsar=1,"
            "scale=3540:1998:flags=lanczos,"
            f"zoompan=z='{z_expr}':x='{x_expr}':y='(ih-ih/zoom)*0.42':d={nf}:s={VIEWPORT_W}x{VIEWPORT_H}:fps={fps},"
            f"trim=duration={d_k:.3f},setpts=PTS-STARTPTS[fp{k}]"
        )
        fc_parts.append(
            f"[fp{k}][{ov_idx}:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[fc{k}]"
        )
        concat_labels.append(f"[fc{k}]")

    if n_cuts > 1:
        fc_parts.append(f"{''.join(concat_labels)}concat=n={n_cuts}:v=1:a=0,trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS[vp]")
    else:
        fc_parts.append(f"[fc0]trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS[vp]")

    vx0, vy0 = VIEWPORT_BBOX[0], VIEWPORT_BBOX[1]
    fc_parts.append(f"[vp]pad={CANVAS_W}:{CANVAS_H}:{vx0}:{vy0}:0x090e1a[vp_pad]")
    fc_parts.append(f"[vp_pad][0:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[v]")

    cmd = [
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[v]",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-t", f"{duration_sec:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg hook flash montage render failed: {res.stderr[-500:]}")
    return out_mp4


def _render_story_two_beat_segment(
    *,
    studio_backdrop: Path,
    beat1_image: Path,
    beat1_overlay_png: Path,
    beat2_image: Path,
    beat2_overlay_png: Path,
    hud_png: Path,
    beat1_dur: float,
    total_clip_dur: float,
    xf_beat: float,
    motion_idx: int,
    out_mp4: Path,
) -> Path:
    """Render 2-beat story LED monitor clip: Beat 1 (photo Ken Burns 1.00->1.09) -> 0.20s smoothleft -> Beat 2 (map/2nd photo)."""
    fps = 30
    b1_clip = max(0.45, beat1_dur + xf_beat)
    b2_clip = max(0.45, total_clip_dur - beat1_dur)
    b1_frames = max(14, int(b1_clip * fps) + 3)
    b2_frames = max(14, int(b2_clip * fps) + 3)
    b1_den = max(1, b1_frames - 1)
    b2_den = max(1, b2_frames - 1)
    frame_mask_png = _bake_studio_frame_mask(studio_backdrop, hud_png, out_mp4.with_suffix(".frame_mask.png"))

    b1_p = f"(0.5-0.5*cos(PI*min(1,on/{b1_den})))"
    b2_p = f"(0.5-0.5*cos(PI*min(1,on/{b2_den})))"
    vp_mode = motion_idx % 4
    if vp_mode == 0:
        b1_z = f"1.00+0.08*{b1_p}"
        b1_x = f"(iw-iw/zoom)*(0.42+0.16*{b1_p})"
        b1_y = "(ih-ih/zoom)*0.42"
    elif vp_mode == 1:
        b1_z = f"1.08-0.08*{b1_p}"
        b1_x = f"(iw-iw/zoom)*(0.58-0.16*{b1_p})"
        b1_y = "(ih-ih/zoom)*0.44"
    elif vp_mode == 2:
        b1_z = f"1.00+0.08*{b1_p}"
        b1_x = "(iw-iw/zoom)*0.50"
        b1_y = f"(ih-ih/zoom)*(0.52-0.14*{b1_p})"
    else:
        b1_z = f"1.08-0.08*{b1_p}"
        b1_x = f"(iw-iw/zoom)*(0.40+0.20*{b1_p})"
        b1_y = f"(ih-ih/zoom)*(0.40+0.12*{b1_p})"

    b2_z = f"1.00+0.06*{b2_p}"
    b2_x = "(iw-iw/zoom)*0.50"
    b2_y = "(ih-ih/zoom)*0.46"

    vx0, vy0 = VIEWPORT_BBOX[0], VIEWPORT_BBOX[1]
    fc = (
        "[1:v]scale=1180:666:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1180:666:x='(iw-1180)/2':y='if(gt(ih,740),(ih-666)*0.18,(ih-666)/2)',setsar=1,"
        "scale=3540:1998:flags=lanczos,"
        f"zoompan=z='{b1_z}':x='{b1_x}':y='{b1_y}':d={b1_frames}:s={VIEWPORT_W}x{VIEWPORT_H}:fps={fps},"
        f"trim=duration={b1_clip:.3f},setpts=PTS-STARTPTS[b1_raw];"
        f"[b1_raw][2:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[vp1];"
        "[3:v]scale=1180:666:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1180:666:x='(iw-1180)/2':y='(ih-666)/2',setsar=1,"
        "scale=3540:1998:flags=lanczos,"
        f"zoompan=z='{b2_z}':x='{b2_x}':y='{b2_y}':d={b2_frames}:s={VIEWPORT_W}x{VIEWPORT_H}:fps={fps},"
        f"trim=duration={b2_clip:.3f},setpts=PTS-STARTPTS[b2_raw];"
        f"[b2_raw][4:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[vp2];"
        f"[vp1][vp2]xfade=transition=smoothleft:duration={xf_beat:.3f}:offset={beat1_dur:.3f},"
        f"trim=duration={total_clip_dur:.3f},setpts=PTS-STARTPTS,"
        f"pad={CANVAS_W}:{CANVAS_H}:{vx0}:{vy0}:0x090e1a[vp_pad];"
        f"[vp_pad][0:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[v]"
    )

    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(frame_mask_png),
        "-i", str(beat1_image),
        "-i", str(beat1_overlay_png),
        "-i", str(beat2_image),
        "-i", str(beat2_overlay_png),
        "-filter_complex", fc,
        "-map", "[v]",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-t", f"{total_clip_dur:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 2-beat story segment {motion_idx} render failed: {res.stderr[-500:]}")
    return out_mp4


def _render_studio_monitor_segment(
    *,
    studio_backdrop: Path,
    viewport_image: Path,
    hud_png: Path,
    callout_png: Path | None,
    duration_sec: float,
    motion_idx: int,
    out_mp4: Path,
) -> Path:
    """Render one animated 1080x1920 30fps studio monitor segment (used for clean outro/signoff; zero -loop 1 inputs)."""
    fps = 30
    n_frames = max(15, int(duration_sec * fps) + 3)
    denom = max(1, n_frames - 1)
    frame_mask_png = _bake_studio_frame_mask(studio_backdrop, hud_png, out_mp4.with_suffix(".frame_mask.png"))

    vp_p = f"(0.5-0.5*cos(PI*min(1,on/{denom})))"
    vp_mode = motion_idx % 4
    if vp_mode == 0:
        vp_z = f"1.00+0.07*{vp_p}"
        vp_x = f"(iw-iw/zoom)*(0.43+0.14*{vp_p})"
        vp_y = "(ih-ih/zoom)*0.42"
    elif vp_mode == 1:
        vp_z = f"1.07-0.07*{vp_p}"
        vp_x = f"(iw-iw/zoom)*(0.57-0.14*{vp_p})"
        vp_y = "(ih-ih/zoom)*0.45"
    elif vp_mode == 2:
        vp_z = f"1.00+0.07*{vp_p}"
        vp_x = "(iw-iw/zoom)*0.50"
        vp_y = f"(ih-ih/zoom)*(0.52-0.14*{vp_p})"
    else:
        vp_z = f"1.07-0.07*{vp_p}"
        vp_x = f"(iw-iw/zoom)*(0.42+0.16*{vp_p})"
        vp_y = f"(ih-ih/zoom)*(0.40+0.12*{vp_p})"

    vx0, vy0 = VIEWPORT_BBOX[0], VIEWPORT_BBOX[1]
    vp_chain = (
        "[1:v]scale=1180:666:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1180:666:x='(iw-1180)/2':y='if(gt(ih,740),(ih-666)*0.18,(ih-666)/2)',setsar=1,"
        "scale=3540:1998:flags=lanczos,"
        f"zoompan=z='{vp_z}':x='{vp_x}':y='{vp_y}':d={n_frames}:s={VIEWPORT_W}x{VIEWPORT_H}:fps={fps},"
        f"trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS,"
        f"pad={CANVAS_W}:{CANVAS_H}:{vx0}:{vy0}:0x090e1a[vp_pad]"
    )

    inputs = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(frame_mask_png),
        "-i", str(viewport_image),
    ]

    if callout_png is not None:
        inputs.extend(["-i", str(callout_png)])
        fc = (
            f"{vp_chain};"
            "[vp_pad][0:v]overlay=0:0:eof_action=repeat[hud];"
            "[hud][2:v]overlay=x=68:y='278+6*min(1,t/0.40)+2*sin(2*PI*t/3.2)':eof_action=repeat,"
            f"fps={fps},settb=1/30000,format=yuv420p[v]"
        )
    else:
        fc = (
            f"{vp_chain};"
            f"[vp_pad][0:v]overlay=0:0:eof_action=repeat,fps={fps},settb=1/30000,format=yuv420p[v]"
        )

    cmd = [
        *inputs,
        "-filter_complex", fc,
        "-map", "[v]",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-t", f"{duration_sec:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg studio monitor segment {motion_idx} render failed: {res.stderr[-500:]}")
    return out_mp4


def _build_editorial_photo_mosaic(
    photo_paths: list[Path],
    out_path: Path,
    *,
    size: tuple[int, int] = (1064, 600),
    dim_alpha: int = 0,
) -> Path:
    """Build a crisp TV-newsroom editorial photo wall mosaic (1/2/3/4-panel) from verified story photos."""
    w, h = size
    canvas = Image.new("RGB", (w, h), (9, 14, 26))
    gap = 6

    def _fit_tile(path: Path, tw: int, th: int) -> Image.Image:
        with Image.open(path) as src:
            im = src.convert("RGB")
            sw, sh = im.size
            scale = max(tw / float(max(1, sw)), th / float(max(1, sh)))
            nw, nh = max(tw, int(round(sw * scale))), max(th, int(round(sh * scale)))
            im = im.resize((nw, nh), Image.Resampling.LANCZOS)
            x0 = max(0, (nw - tw) // 2)
            y0 = max(0, int((nh - th) * (0.18 if sh > sw else 0.42)))
            return im.crop((x0, y0, x0 + tw, y0 + th))

    valid = [p for p in photo_paths if p.exists()][:4]
    if len(valid) == 1:
        canvas.paste(_fit_tile(valid[0], w, h), (0, 0))
    elif len(valid) == 2:
        tw = (w - gap) // 2
        canvas.paste(_fit_tile(valid[0], tw, h), (0, 0))
        canvas.paste(_fit_tile(valid[1], w - tw - gap, h), (tw + gap, 0))
    elif len(valid) == 3:
        lw = int(w * 0.56)
        rw = w - lw - gap
        rh = (h - gap) // 2
        canvas.paste(_fit_tile(valid[0], lw, h), (0, 0))
        canvas.paste(_fit_tile(valid[1], rw, rh), (lw + gap, 0))
        canvas.paste(_fit_tile(valid[2], rw, h - rh - gap), (lw + gap, rh + gap))
    else:
        tw = (w - gap) // 2
        th = (h - gap) // 2
        coords = [
            (0, 0, tw, th),
            (tw + gap, 0, w - tw - gap, th),
            (0, th + gap, tw, h - th - gap),
            (tw + gap, th + gap, w - tw - gap, h - th - gap),
        ]
        for p, (cx, cy, cw, ch) in zip(valid, coords, strict=True):
            canvas.paste(_fit_tile(p, cw, ch), (cx, cy))

    if dim_alpha > 0:
        rgba = canvas.convert("RGBA")
        veil = Image.new("RGBA", (w, h), (8, 13, 24, min(220, dim_alpha)))
        canvas = Image.alpha_composite(rgba, veil).convert("RGB")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=92)
    return out_path


def _build_hook_stakes_headline(briefing: BriefingScript, *, use_hi: bool) -> str:
    """Build concrete stakes-first intro headline from story callouts (never table-of-contents filler!)."""
    if use_hi:
        return "ताज़ा वैश्विक घटनाक्रम"
    pills = [st.data_callout.strip().upper() for st in briefing.stories[:3] if st.data_callout.strip()]
    if pills:
        return " • ".join(pills)
    return briefing.stories[0].short_headline.upper() if briefing.stories else "BREAKING GLOBAL FLASHPOINTS"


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
    locked_voice_id: str = "",
    narration_rate: str = "+12%",
    date_label: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Compose publish-ready Broadcast Newsroom Studio briefing (rapid hook flash cuts, 2-beat stories, zero-overlap captions, raised desk branding, composed canine rig)."""
    n_stories = len(briefing.stories)
    n_expected = n_stories + 2  # hook + N stories + signoff
    if len(segment_bounds) != n_expected:
        raise ValueError(f"Expected {n_expected} segment_bounds, got {len(segment_bounds)}")

    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    primary_hex = edition.primary_color if edition else accent_hex
    secondary_hex = edition.secondary_color if edition else "#1E3A8A"
    brand_title = edition.title if edition else channel_name
    edition_badge = edition.short_badge if edition else "GLOBAL BRIEFING"

    total_dur = max(1.0, float(segment_bounds[-1][1]))
    min_seg_dur = min(max(0.2, b[1] - b[0]) for b in segment_bounds)
    xfade_dur = round(min(0.25, min_seg_dur * 0.28), 3)

    if not date_label:
        date_label = dt.datetime.now(dt.UTC).strftime(f"%b %d • {n_stories} STORIES")

    # 0. Render unified layered dark Broadcast Newsroom Studio backdrop
    all_isos = [iso for st in briefing.stories for iso in st.countries[:1]]
    studio_backdrop = render_newsroom_studio_backdrop(
        primary_hex=primary_hex,
        secondary_hex=secondary_hex,
        out_path=work_dir / "newsroom_studio_bg.jpg",
        size=(CANVAS_W, CANVAS_H),
        highlight_iso2s=all_isos,
    )

    # Resolve per-story Beat 1 visuals + optional Beat 2 secondary photos + clean editorial attributions (NO internal dev strings!)
    story_beat1_paths: list[Path] = []
    story_beat1_attrs: list[str] = []
    story_beat1_is_photo: list[bool] = []
    story_beat2_sec_paths: list[Path | None] = []
    story_beat2_sec_attrs: list[str] = []
    story_visual_audits: list[dict[str, Any]] = []

    if story_visuals is not None and len(story_visuals) == n_stories:
        real_photos = [
            v.viewport_path
            for v in story_visuals
            if v.status in ("verified_tier1", "verified_tier2") and v.viewport_path.exists()
        ]
        if real_photos:
            signoff_vp = _build_editorial_photo_mosaic(real_photos, work_dir / "signoff_photo_wall.jpg", dim_alpha=72)
            signoff_attr = ""
        else:
            signoff_vp = render_country_viewport_map([], secondary_hex, work_dir / "signoff_vp_map.jpg")
            signoff_attr = "Map: Natural Earth"

        for vis in story_visuals:
            story_beat1_paths.append(vis.viewport_path)
            story_beat1_attrs.append(_sanitize_editorial_attribution(vis.attribution))
            story_beat1_is_photo.append(vis.status in ("verified_tier1", "verified_tier2"))
            sec_p = getattr(vis, "secondary_viewport_path", None)
            story_beat2_sec_paths.append(sec_p if (sec_p is not None and sec_p.exists()) else None)
            story_beat2_sec_attrs.append(_sanitize_editorial_attribution(getattr(vis, "secondary_attribution", "")))
            audit = vis.to_audit_dict()
            audit["attribution"] = _sanitize_editorial_attribution(str(audit.get("attribution") or ""))
            story_visual_audits.append(audit)
    elif bg_images is not None and len(bg_images) == n_expected:
        signoff_vp = bg_images[-1]
        signoff_attr = "Map: Natural Earth"
        for i in range(n_stories):
            story_beat1_paths.append(bg_images[i + 1])
            story_beat1_attrs.append("Map: Natural Earth")
            story_beat1_is_photo.append(False)
            story_beat2_sec_paths.append(None)
            story_beat2_sec_attrs.append("")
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

    # 1. Centered Top Broadcast Bar + dynamic N-segment progress track
    end_ratios = [round(b[1] / total_dur, 4) for b in segment_bounds]
    top_chrome_png, top_elements = _build_top_chrome_png(
        brand_title=brand_title,
        date_edition_label=date_label,
        primary_hex=primary_hex,
        secondary_hex=secondary_hex,
        segment_end_ratios=end_ratios,
        out_png=work_dir / "top_chrome.png",
    )

    # 2. Strict non-overlapping segment-flushed Kinetic Captions
    use_hi = _has_devanagari(briefing.hook_text) or any(_has_devanagari(s.short_headline) for s in briefing.stories)
    ass_path, cue_count, ass_meta = _write_kinetic_briefing_ass(
        word_timings,
        work_dir / "briefing_captions.ass",
        segment_bounds=segment_bounds,
        prefer_devanagari=use_hi,
    )

    # 3. Integrated Studio Anchor Desk with Serious/Welcoming Canine Rig, Raised NEWS246 Plaque & Micro-Motion
    anchor_desk_mp4: Path | None = None
    mascot_telemetry: dict[str, Any] = {"enabled": False, "bbox": []}
    if enable_mascot:
        has_serious_stories = any(st.tone in ("serious", "alert") for st in briefing.stories)
        hook_mood: MoodName = "alert" if has_serious_stories else "confident"
        seg_moods: list[MoodName] = [hook_mood, *(st.tone for st in briefing.stories), "confident"]
        seg_accents = [primary_hex, *(st.accent_color for st in briefing.stories), primary_hex]
        anchor_desk_mp4, mascot_telemetry = render_studio_anchor_desk(
            audio_wav=master_audio_wav,
            studio_backdrop_path=studio_backdrop,
            total_dur=total_dur,
            segment_bounds=segment_bounds,
            segment_moods=seg_moods,
            segment_accents=seg_accents,
            word_timings=word_timings,
            out_mp4=work_dir / "studio_anchor_desk.mp4",
            sprites_dir=resolve_mascot_sprites_dir(edition.mascot_dir if edition else None),
            desk_label=(edition.desk_label or edition.short_badge) if edition else "",
            desk_accent_hex=primary_hex,
        )

    # 4. Render Studio Video Wall segments (Hook flash montage -> 2-beat story clips -> clean signoff)
    seg_clips: list[Path] = []
    manifest_segments: list[dict[str, Any]] = []
    region_previews = [(s.region_tag, s.accent_color, s.countries) for s in briefing.stories]
    all_wire_names = list(
        dict.fromkeys(src.name.strip().upper() for st in briefing.stories for src in st.sources if src.name.strip())
    )
    hook_trust_ticker = (
        f"WIRE DESK: {' • '.join(all_wire_names[:4])} • FACT-CHECKED"
        if all_wire_names
        else "NEWS246 INTERNATIONAL WIRE DESK • FACT-CHECKED"
    )

    for idx in range(n_expected):
        s_start, s_end = segment_bounds[idx]
        raw_dur = max(0.35, s_end - s_start)
        clip_dur = raw_dur + (xfade_dur if idx < n_expected - 1 else 0.0)
        extra_elems: list[dict[str, Any]] = []
        visual_beats: list[dict[str, Any]] = []

        if idx == 0:
            seg_id = "hook"
            seg_kind = "hook"
            hook_title = _build_hook_stakes_headline(briefing, use_hi=use_hi)
            hud_png, seg_elems = _build_monitor_hud_png(
                kind="hook",
                accent_hex=primary_hex,
                edition_hex=primary_hex,
                headline=hook_title,
                region_pill="WORLD DESK",
                source_badge="",
                viewport_attribution="",
                countries=[],
                out_png=work_dir / f"hud_{idx}.png",
                subtitle_pills=region_previews,
                trust_ticker=hook_trust_ticker,
            )

            # Build rapid 0.8s-1.0s story flash cuts with bold 2-3 word flash labels!
            flash_photos: list[Path] = []
            flash_overlays: list[Path] = []
            flash_count = min(3, n_stories)
            per_flash_dur = round(raw_dur / float(max(1, flash_count)), 3)
            for fk in range(flash_count):
                fst = briefing.stories[fk]
                flash_photos.append(story_beat1_paths[fk])
                ov_p = _build_hook_flash_overlay_png(
                    flash_label=fst.data_callout,
                    countries=fst.countries,
                    story_num=fk + 1,
                    total_stories=n_stories,
                    accent_hex=fst.accent_color,
                    out_png=work_dir / f"hook_flash_ov_{fk}.png",
                )
                flash_overlays.append(ov_p)
                visual_beats.append({
                    "beat": fk + 1,
                    "kind": "hook_flash_photo",
                    "label": fst.data_callout,
                    "start_sec": round(s_start + fk * per_flash_dur, 3),
                    "end_sec": round(min(s_end, s_start + (fk + 1) * per_flash_dur), 3),
                    "duration_sec": per_flash_dur,
                })

            seg_mp4 = _render_hook_flash_segment(
                studio_backdrop=studio_backdrop,
                flash_photos=flash_photos,
                flash_overlays=flash_overlays,
                hud_png=hud_png,
                duration_sec=clip_dur,
                out_mp4=work_dir / f"seg_{idx}.mp4",
            )

        elif idx <= n_stories:
            st_i = idx - 1
            st = briefing.stories[st_i]
            seg_id = f"story_{st_i}"
            seg_kind = "story"
            reg_label = _format_country_region_label(st.countries, st.region_tag, idx, n_stories)
            st_src_names = list(dict.fromkeys(s.name.strip().upper() for s in st.sources if s.name.strip()))
            if len(st_src_names) >= 2:
                story_ticker = f"{len(st_src_names)}-SOURCE CORROBORATED: {', '.join(st_src_names[:3])} • EDITORIAL VERIFIED"
            elif st_src_names:
                story_ticker = f"PRIMARY WIRE REPORTING: {st_src_names[0]} • EDITORIAL FACT-CHECKED"
            else:
                story_ticker = f"GLOBAL DESK DATELINE: {st.region_tag.upper()} • FACT-CHECKED"
            hud_png, seg_elems = _build_monitor_hud_png(
                kind="story",
                accent_hex=st.accent_color,
                edition_hex=primary_hex,
                headline=st.short_headline,
                region_pill=reg_label,
                source_badge=st.source_badge,
                viewport_attribution="",  # Beat 1 & Beat 2 each carry clean per-beat attribution inside the viewport
                countries=st.countries,
                out_png=work_dir / f"hud_{idx}.png",
                trust_ticker=story_ticker,
            )

            # Split story into Beat 1 (verified photo Ken Burns 1.00->1.09, <=6.8s) + Beat 2 (zoomed map + Data Callout or 2nd photo)
            xf_beat = round(min(0.20, raw_dur * 0.14), 3)
            if raw_dur <= 13.6:
                beat1_raw = round(min(6.8, max(0.65, raw_dur * 0.54)), 3)
                beat2_raw = round(max(0.35, raw_dur - beat1_raw), 3)
                if beat2_raw > 7.4:
                    beat1_raw = round(raw_dur * 0.50, 3)
                    beat2_raw = round(raw_dur - beat1_raw, 3)
            else:
                beat1_raw = round(raw_dur * 0.50, 3)
                beat2_raw = round(raw_dur - beat1_raw, 3)

            beat1_ov_png, callout_elem, credit_elem = _build_beat1_viewport_overlay_png(
                callout_text=st.data_callout,
                attribution=story_beat1_attrs[st_i],
                accent_hex=st.accent_color,
                out_png=work_dir / f"beat1_ov_{st_i}.png",
            )
            extra_elems.append(callout_elem)
            if credit_elem is not None:
                extra_elems.append(credit_elem)

            sec_photo = story_beat2_sec_paths[st_i]
            if sec_photo is not None:
                beat2_img = sec_photo
                beat2_is_map = False
                beat2_kind = "secondary_verified_photo"
                beat2_attr = story_beat2_sec_attrs[st_i] or story_beat1_attrs[st_i]
            else:
                beat2_img = render_country_viewport_map(
                    st.countries,
                    st.accent_color,
                    work_dir / f"story_{st_i}_beat2_map.jpg",
                )
                beat2_is_map = True
                beat2_kind = "natural_earth_map_callout"
                beat2_attr = "Map: Natural Earth"

            beat2_ov_png = _build_beat2_viewport_overlay_png(
                callout_text=st.data_callout,
                countries=st.countries,
                region_tag=st.region_tag,
                attribution=beat2_attr,
                accent_hex=st.accent_color,
                is_map_beat=beat2_is_map,
                out_png=work_dir / f"beat2_ov_{st_i}.png",
            )

            seg_mp4 = _render_story_two_beat_segment(
                studio_backdrop=studio_backdrop,
                beat1_image=story_beat1_paths[st_i],
                beat1_overlay_png=beat1_ov_png,
                beat2_image=beat2_img,
                beat2_overlay_png=beat2_ov_png,
                hud_png=hud_png,
                beat1_dur=beat1_raw,
                total_clip_dur=clip_dur,
                xf_beat=xf_beat,
                motion_idx=idx,
                out_mp4=work_dir / f"seg_{idx}.mp4",
            )

            visual_beats = [
                {
                    "beat": 1,
                    "kind": "verified_photo" if story_beat1_is_photo[st_i] else "natural_earth_map",
                    "start_sec": round(s_start, 3),
                    "end_sec": round(s_start + beat1_raw, 3),
                    "duration_sec": beat1_raw,
                    "attribution": story_beat1_attrs[st_i],
                    "ken_burns_scale": "1.00->1.09",
                },
                {
                    "beat": 2,
                    "kind": beat2_kind,
                    "start_sec": round(s_start + beat1_raw, 3),
                    "end_sec": round(s_end, 3),
                    "duration_sec": beat2_raw,
                    "attribution": beat2_attr,
                    "transition": f"smoothleft_{xf_beat:.2f}s",
                },
            ]

        else:
            seg_id = "signoff"
            seg_kind = "signoff"
            nums_cta = ", ".join(str(k) for k in range(1, n_stories)) + f" OR {n_stories}"
            cta_title = "कल के अपडेट के लिए फॉलो करें" if use_hi else f"COMMENT {nums_cta} • FOLLOW NEWS246"
            hud_png, seg_elems = _build_monitor_hud_png(
                kind="signoff",
                accent_hex=primary_hex,
                edition_hex=primary_hex,
                headline=cta_title,
                region_pill=f"{edition_badge} COMPLETE",
                source_badge="",
                viewport_attribution=signoff_attr,
                countries=[],
                out_png=work_dir / f"hud_{idx}.png",
                trust_ticker="NEWS246 GLOBAL DESK • FULL WIRE SOURCE LINKS IN DESCRIPTION & PINNED COMMENT",
            )
            seg_mp4 = _render_studio_monitor_segment(
                studio_backdrop=studio_backdrop,
                viewport_image=signoff_vp,
                hud_png=hud_png,
                callout_png=None,
                duration_sec=clip_dur,
                motion_idx=idx,
                out_mp4=work_dir / f"seg_{idx}.mp4",
            )
            visual_beats = [
                {
                    "beat": 1,
                    "kind": "signoff_wall",
                    "start_sec": round(s_start, 3),
                    "end_sec": round(s_end, 3),
                    "duration_sec": round(raw_dur, 3),
                }
            ]

        seg_clips.append(seg_mp4)

        all_elems = [*top_elements, *seg_elems, *extra_elems]
        if enable_mascot:
            all_elems.append({
                "role": "anchor_face",
                "group": "anchor",
                "text": "",
                "source_text": "",
                "bbox": list(ANCHOR_FACE_ROI),
            })
        all_elems.append({
            "role": "caption_zone",
            "group": "captions",
            "text": "",
            "source_text": "",
            "bbox": list(CAPTION_BBOX),
        })
        manifest_segments.append({
            "id": seg_id,
            "kind": seg_kind,
            "start_sec": round(s_start, 3),
            "end_sec": round(s_end, 3),
            "visual_beats": visual_beats,
            "elements": all_elems,
        })

    # 5. Chain Studio Video Wall segments via slideleft xfade -> layer continuous Studio Anchor Desk + Top Bar + Progress + Captions
    cmd: list[str] = [_ffmpeg(), "-y", "-loglevel", "error"]
    for clip in seg_clips:
        cmd.extend(["-i", str(clip)])
    top_idx = len(seg_clips)
    cmd.extend(["-i", str(top_chrome_png)])

    anchor_idx: int | None = None
    next_idx = top_idx + 1
    if enable_mascot and anchor_desk_mp4 is not None:
        anchor_idx = next_idx
        cmd.extend(["-i", str(anchor_desk_mp4)])
        next_idx += 1

    audio_idx = next_idx
    cmd.extend(["-i", str(master_audio_wav)])

    fc_parts: list[str] = []
    for i in range(len(seg_clips)):
        fc_parts.append(f"[{i}:v]fps=30,settb=1/30000,setpts=PTS-STARTPTS,format=yuv420p[s{i}]")

    cur_label = "s0"
    for i in range(1, len(seg_clips)):
        offset = round(segment_bounds[i - 1][1], 3)
        nxt_label = f"xf{i}"
        fc_parts.append(
            f"[{cur_label}][s{i}]xfade=transition=slideleft:duration={xfade_dur:.3f}:offset={offset:.3f}[{nxt_label}]"
        )
        cur_label = nxt_label

    stage_label = cur_label
    if anchor_idx is not None:
        fc_parts.append(f"[{anchor_idx}:v]fps=30,settb=1/30000,setpts=PTS-STARTPTS[desk_v]")
        fc_parts.append(f"[{stage_label}][desk_v]overlay=x=0:y={ANCHOR_Y0}:eof_action=repeat[v_desk]")
        stage_label = "v_desk"

    acc_hex_clean = primary_hex.lstrip("#")
    p_w = PROGRESS_BBOX[2] - PROGRESS_BBOX[0]
    p_h = PROGRESS_BBOX[3] - PROGRESS_BBOX[1]
    fc_parts.append(f"color=c=0x1E293B@0.82:s={p_w}x{p_h}:r=30:d={total_dur:.3f},format=rgba[p_track]")
    fc_parts.append(f"color=c=0x{acc_hex_clean}@1.0:s={p_w}x{p_h}:r=30:d={total_dur:.3f},format=rgba[p_fill]")
    fc_parts.append(
        f"[p_track][p_fill]overlay=x='-{p_w - 2}+{p_w - 2}*min(1,t/{total_dur:.3f})':y=0:format=rgb:eof_action=repeat[p_bar]"
    )
    fc_parts.append(f"[{stage_label}][p_bar]overlay=x={PROGRESS_BBOX[0]}:y={PROGRESS_BBOX[1]}:eof_action=repeat[v_bar]")
    fc_parts.append(f"[v_bar][{top_idx}:v]overlay=0:0:eof_action=repeat[v_chrome]")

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
        "-max_muxing_queue_size", "1024",
        "-t", f"{total_dur:.3f}",
        "-movflags", "+faststart",
        str(out_mp4),
    ])

    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg briefing master compose failed (rc={res.returncode}): {res.stderr[-700:]}")

    audio_metrics = analyze_broadcast_audio_metrics(master_audio_wav, segment_bounds)
    audio_metrics["narration_rate"] = narration_rate

    layout_manifest: dict[str, Any] = {
        "canvas": {"width": CANVAS_W, "height": CANVAS_H, "fps": 30},
        "layout_mode": "broadcast_newsroom_studio_v2",
        "safe_zone": {
            "left": SAFE_LEFT,
            "right": SAFE_RIGHT,
            "top": SAFE_TOP,
            "bottom": SAFE_BOTTOM,
            "lower_right": LOWER_SAFE_RIGHT,
        },
        "edition": edition.id if edition else briefing.edition,
        "edition_title": brand_title,
        "hook_text": briefing.hook_text,
        "locked_voice_id": locked_voice_id,
        "total_duration_sec": total_dur,
        "story_count": n_stories,
        "mascot_enabled": enable_mascot,
        "mascot": mascot_telemetry,
        "audio_metrics": audio_metrics,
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
