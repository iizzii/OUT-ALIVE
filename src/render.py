"""Full-bleed 9:16 (1080x1920 @ 30fps) broadcast FFmpeg compositor with 3-element rule and ffprobe gate."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from src.audio import TAIL_PAD_SEC, AudioBundle
from src.capture import OUT_CARD_H, OUT_CARD_W, CaptureBundle
from src.scraper import AlertStory
from src.script_gen import AlertScript

W = 1080
H = 1920
FPS = 30
BRAND_BUG_PATH = Path("assets/brand/news246_bug.png")

# Hook lower-third sits mid-frame (above the caption band, which tops out around y~1300)
LOWER_THIRD_X = 80
LOWER_THIRD_Y = 780
LOWER_THIRD_W = 920
# Proof card + takeaways card geometry
CARD_Y = 430
CARD_CENTER_Y = CARD_Y + OUT_CARD_H // 2
HL_REL_START = 1.9  # highlight wipe starts ~1.5s after the card has finished sliding in (0.45s)
HL_DUR = 1.2
CARD_ZOOM = 0.04  # 100% -> 104% over the hold
KA_W = 920
KA_H = 480
KA_X = (W - KA_W) // 2
KA_Y = 430


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _ffprobe() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = (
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
    for p in paths:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                continue
    return ImageFont.load_default()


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


def _build_corner_bug_png(out_png: Path) -> Path:
    """Use assets/brand/news246_bug.png when present, else render a crisp red/white NEWS246 broadcast bug."""
    if BRAND_BUG_PATH.exists() and BRAND_BUG_PATH.stat().st_size > 500:
        with Image.open(BRAND_BUG_PATH) as im:
            rgba = im.convert("RGBA")
            rgba.thumbnail((240, 64), Image.Resampling.LANCZOS)
            rgba.save(out_png, format="PNG")
            return out_png

    bw, bh = 236, 58
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=12, fill=(10, 15, 28, 232), outline=(220, 38, 38, 255), width=2)
    draw.rounded_rectangle([4, 4, 156, bh - 5], radius=9, fill=(220, 38, 38, 255))
    f = _load_font(30, bold=True)
    draw.text((18, 12), "NEWS", fill=(255, 255, 255, 255), font=f)
    draw.text((166, 12), "246", fill=(255, 255, 255, 255), font=f)
    im.save(out_png, format="PNG")
    return out_png


def _build_source_pill_png(source_name: str, out_png: Path) -> Path:
    """Render clean single-line 'Source: <source_name>' credit badge."""
    label = f"Source: {source_name.strip()[:34]}"
    f = _load_font(24, bold=True)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bb = tmp.textbbox((0, 0), label, font=f)
    tw, th = int(bb[2] - bb[0]), int(bb[3] - bb[1])
    pw, ph = min(640, tw + 36), 44
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=10, fill=(10, 15, 28, 212), outline=(148, 163, 184, 145), width=2)
    draw.text((18, (ph - th) // 2 - bb[1]), label, fill=(241, 245, 249, 255), font=f)
    im.save(out_png, format="PNG")
    return out_png


def _build_lower_third_png(headline: str, alert_badge: str, out_png: Path) -> Path:
    """Breaking-news hook card: red alert badge + headline wrapped to <=2 lines inside a dynamically sized box."""
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    text = headline.strip().upper()
    inner_w = LOWER_THIRD_W - 30 - 28
    size = 46
    lines = _wrap_px(probe, text, _load_font(size), inner_w)
    while len(lines) > 2 and size > 28:
        size -= 2
        lines = _wrap_px(probe, text, _load_font(size), inner_w)
    if len(lines) > 2:
        lines = [lines[0], lines[1].rstrip(" .,;:")[:-1] + "\u2026"]
    f_head = _load_font(size)
    line_h = int(size * 1.25)
    pad_y = 24
    box_h = pad_y * 2 + line_h * len(lines)
    badge_h, gap = 46, 10
    lh = badge_h + gap + box_h

    im = Image.new("RGBA", (LOWER_THIRD_W, lh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    badge_txt = alert_badge.strip().upper()[:18]
    f_badge = _load_font(26)
    bbb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw = int(bbb[2] - bbb[0]) + 44
    draw.rounded_rectangle([0, 0, bw, badge_h], radius=10, fill=(220, 38, 38, 248))
    draw.ellipse([14, 16, 28, 30], fill=(255, 255, 255, 255))
    draw.text((36, 8), badge_txt, fill=(255, 255, 255, 255), font=f_badge)

    top = badge_h + gap
    draw.rounded_rectangle([0, top, LOWER_THIRD_W - 1, lh - 1], radius=16, fill=(9, 14, 28, 238), outline=(220, 38, 38, 230), width=3)
    draw.rectangle([0, top + 8, 12, lh - 9], fill=(255, 230, 0, 255))
    y = top + pad_y
    for line in lines:
        draw.text((30, y), line, fill=(255, 255, 255, 255), font=f_head)
        y += line_h
    im.save(out_png, format="PNG")
    return out_png


def _build_badge_icon_fallback_png(alert_badge: str, out_png: Path) -> Path:
    """Compact red alert pill used at top-right of proof card when company logo is unavailable."""
    txt = alert_badge.strip().upper()[:16]
    f = _load_font(22)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bb = tmp.textbbox((0, 0), txt, font=f)
    pw, ph = int(bb[2] - bb[0]) + 34, 44
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=12, fill=(220, 38, 38, 245), outline=(255, 255, 255, 220), width=2)
    draw.text((17, (ph - (bb[3] - bb[1])) // 2 - bb[1]), txt, fill=(255, 255, 255, 255), font=f)
    im.save(out_png, format="PNG")
    return out_png


def _build_takeaways_layers(takeaways: list[str], work_dir: Path) -> list[Path]:
    """KEY TAKEAWAYS card background + one transparent row layer per bullet (all KA_W x KA_H, same origin)."""
    paths: list[Path] = []

    bg = Image.new("RGBA", (KA_W, KA_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(bg)
    d.rounded_rectangle([0, 0, KA_W - 1, KA_H - 1], radius=26, fill=(8, 12, 24, 222), outline=(255, 255, 255, 70), width=2)
    d.rounded_rectangle([0, 0, KA_W - 1, 10], radius=5, fill=(220, 38, 38, 255))
    d.ellipse([40, 44, 58, 62], fill=(220, 38, 38, 255))
    d.text((72, 32), "KEY TAKEAWAYS", fill=(255, 255, 255, 255), font=_load_font(40))
    d.rectangle([40, 98, 300, 103], fill=(255, 230, 0, 255))
    p = work_dir / "ka_card.png"
    bg.save(p, format="PNG")
    paths.append(p)

    for i, item in enumerate(takeaways[:3]):
        row = Image.new("RGBA", (KA_W, KA_H), (0, 0, 0, 0))
        rd = ImageDraw.Draw(row)
        cy = 128 + i * 116 + 50
        rd.ellipse([40, cy - 32, 104, cy + 32], fill=(220, 38, 38, 255), outline=(255, 255, 255, 230), width=3)
        num = str(i + 1)
        nf = _load_font(38)
        nb = rd.textbbox((0, 0), num, font=nf)
        rd.text((72 - (nb[2] - nb[0]) / 2 - nb[0], cy - (nb[3] - nb[1]) / 2 - nb[1]), num, fill=(255, 255, 255, 255), font=nf)

        text = item.strip().upper()
        size = 42
        lines = _wrap_px(rd, text, _load_font(size), KA_W - 150 - 40)
        while (len(lines) > 2 or any(rd.textlength(ln, font=_load_font(size)) > KA_W - 190 for ln in lines)) and size > 26:
            size -= 2
            lines = _wrap_px(rd, text, _load_font(size), KA_W - 190)
        f = _load_font(size)
        lh = int(size * 1.22)
        y0 = cy - (lh * len(lines)) / 2
        for k, ln in enumerate(lines[:2]):
            rd.text((132, y0 + k * lh), ln, fill=(255, 255, 255, 255), font=f)
        if i < 2:
            rd.rectangle([132, cy + 58, KA_W - 40, cy + 60], fill=(255, 255, 255, 40))
        rp = work_dir / f"ka_row_{i}.png"
        row.save(rp, format="PNG")
        paths.append(rp)
    return paths


def _build_broll_timeline_mp4(
    broll_clips: list[Path],
    total_video_sec: float,
    out_mp4: Path,
    blur_from: float | None = None,
) -> Path:
    """Full-bleed B-roll timeline: hook [0-4.5], darkened+blurred proof bed [4.5-16], Ken Burns cuts (blurred behind takeaways)."""
    if not broll_clips:
        raise ValueError("broll_clips must contain at least 1 normalized 1080x1920 clip.")

    segments: list[tuple[Path, float, str]] = [(broll_clips[0], min(4.5, total_video_sec), "hook")]
    cursor = 4.5
    if total_video_sec > 4.5:
        proof_end = min(16.0, total_video_sec)
        proof_dur = proof_end - 4.5
        if proof_dur > 5.8:
            half = proof_dur / 2.0
            segments.append((broll_clips[1 % len(broll_clips)], half, "proof"))
            segments.append((broll_clips[2 % len(broll_clips)], proof_dur - half, "proof"))
        else:
            segments.append((broll_clips[1 % len(broll_clips)], proof_dur, "proof"))
        cursor = proof_end

    cut_idx = 0
    while cursor < total_video_sec - 0.05:
        seg_dur = min(4.0, total_video_sec - cursor)
        if total_video_sec - (cursor + seg_dur) < 1.8:
            seg_dur = total_video_sec - cursor
        mode = "action"
        if blur_from is not None:
            if cursor >= blur_from - 0.01:
                mode = "proof"
            elif cursor + seg_dur > blur_from + 0.4:
                seg_dur = blur_from - cursor
        segments.append((broll_clips[(2 + cut_idx) % len(broll_clips)], seg_dur, mode))
        cursor += seg_dur
        cut_idx += 1

    inputs = [_ffmpeg(), "-y", "-loglevel", "error"]
    fc_parts: list[str] = []
    labels: list[str] = []
    for i, (clip_path, dur, mode) in enumerate(segments):
        inputs.extend(["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", str(clip_path)])
        if mode == "proof":
            fc_parts.append(
                f"[{i}:v]fps={FPS},scale={W}:{H},setsar=1,"
                f"eq=brightness=-0.16:contrast=1.08,gblur=sigma=8,"
                f"trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
            )
        else:
            z_rate = 0.06 / max(dur, 1.0)
            fc_parts.append(
                f"[{i}:v]fps={FPS},scale={W}:{H},setsar=1,"
                f"scale=w='trunc((iw*(1+{z_rate:.5f}*t))/2)*2':h='trunc((ih*(1+{z_rate:.5f}*t))/2)*2':eval=frame:flags=bilinear,"
                f"crop={W}:{H}:x='(iw-{W})/2':y='(ih-{H})/2',"
                f"eq=brightness=-0.05:contrast=1.05,"
                f"trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
            )
        labels.append(f"[s{i}]")

    fc_parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0,fps={FPS},format=yuv420p[vout]")
    cmd = [
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg B-roll timeline build failed: {res.stderr[-400:]}")
    return out_mp4


def _escape_ass_filter_path(path: Path) -> str:
    s = str(path.resolve()).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def verify_output_video(mp4_path: Path, *, min_sec: float = 28.0, max_sec: float = 48.0) -> dict[str, Any]:
    """ffprobe integrity check: 1080x1920, audio stream present, duration in [28s, 48s], non-zero size."""
    if not mp4_path.exists() or mp4_path.stat().st_size < 50_000:
        raise RuntimeError(f"Output video missing or too small: {mp4_path}")
    res = subprocess.run(
        [
            _ffprobe(), "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,width,height,r_frame_rate",
            "-of", "json", str(mp4_path),
        ],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(res.stdout or "{}")
    streams = info.get("streams") or []
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams:
        raise RuntimeError("ffprobe check failed: no video stream present.")
    if not a_streams:
        raise RuntimeError("ffprobe check failed: no audio stream present.")
    vw, vh = int(v_streams[0].get("width") or 0), int(v_streams[0].get("height") or 0)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    size_bytes = int((info.get("format") or {}).get("size") or mp4_path.stat().st_size)
    if (vw, vh) != (W, H):
        raise RuntimeError(f"ffprobe check failed: expected {W}x{H}, got {vw}x{vh}.")
    if not (min_sec <= dur <= max_sec):
        raise RuntimeError(f"ffprobe check failed: duration {dur:.2f}s outside [{min_sec:.1f}s, {max_sec:.1f}s].")
    return {"width": vw, "height": vh, "duration_sec": round(dur, 2), "size_bytes": size_bytes, "has_audio": True, "passed": True}


def _loop_input(path: Path, dur: float) -> list[str]:
    return ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", str(path)]


def render_broadcast_short(
    story: AlertStory,
    script: AlertScript,
    capture: CaptureBundle,
    broll_clips: list[Path],
    audio: AudioBundle,
    out_mp4: Path,
    work_dir: Path,
) -> tuple[Path, dict[str, Any]]:
    """Compose the 3-element broadcast Short: centered hook card, animated highlight proof card, takeaways card, captions."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    body_dur = max(18.0, audio.speech_duration_sec)
    total_dur = audio.total_duration_sec
    speech_end = audio.speech_duration_sec

    proof_in = 4.5
    proof_out = min(16.0, body_dur - 2.0)
    card_dur = max(3.0, proof_out - proof_in)

    # Takeaways card: ~19.0s until 1.5s before the end (= end of speech); skipped only if the clip is too short
    ka_in = max(proof_out + 0.6, min(19.0, speech_end - 7.0))
    ka_out = speech_end
    show_takeaways = (ka_out - ka_in) >= 4.0 and len(script.key_takeaways) >= 1

    broll_bg_mp4 = _build_broll_timeline_mp4(
        broll_clips, body_dur, work_dir / "broll_bg.mp4", blur_from=ka_in if show_takeaways else None
    )
    bug_png = _build_corner_bug_png(work_dir / "corner_bug.png")
    src_png = _build_source_pill_png(story.source_name, work_dir / "source_pill.png")
    lower_png = _build_lower_third_png(script.lower_third_headline, script.alert_badge, work_dir / "lower_third.png")
    card_badge_png = capture.logo_png or _build_badge_icon_fallback_png(script.alert_badge, work_dir / "card_badge.png")

    with Image.open(card_badge_png) as bim:
        badge_w, _badge_h = bim.size
    card_x = (W - OUT_CARD_W) // 2
    badge_x = card_x + OUT_CARD_W - badge_w - 10
    badge_y = CARD_Y - 18

    ass_escaped = _escape_ass_filter_path(audio.ass_path)

    inputs: list[list[str]] = []

    def add(args: list[str]) -> int:
        inputs.append(args)
        return len(inputs) - 1

    i_bg = add(["-i", str(broll_bg_mp4)])
    i_bug = add(["-i", str(bug_png)])
    i_src = add(["-i", str(src_png)])
    i_low = add(["-i", str(lower_png)])
    hl_in_dur = HL_REL_START + HL_DUR + 0.25
    i_cb = add(_loop_input(capture.base_card_png, card_dur + 0.2))
    i_ch = add(_loop_input(capture.highlighted_card_png, hl_in_dur))
    i_badge = add(["-i", str(card_badge_png)])

    ka_paths: list[Path] = []
    ka_idx: list[int] = []
    if show_takeaways:
        ka_paths = _build_takeaways_layers(script.key_takeaways, work_dir)
        for p in ka_paths:
            ka_idx.append(add(_loop_input(p, (ka_out - ka_in) + 0.2)))
    i_audio = add(["-i", str(audio.mixed_wav)])

    slide_in = 0.45
    slide_out = 0.35
    y_slide = (
        f"if(lt(t,{proof_in + slide_in:.2f}),180*(1-(t-{proof_in:.2f})/{slide_in}),"
        f"if(gt(t,{proof_out - slide_out:.2f}),-160*min(1,(t-{proof_out - slide_out:.2f})/{slide_out}),0))"
    )

    fc: list[str] = [
        # Base B-roll + mandatory 1.5s tail freeze + subtle top scrim for corner bug readability
        (
            f"[{i_bg}:v]fps={FPS},tpad=stop_mode=clone:stop_duration={TAIL_PAD_SEC:.2f},"
            f"trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,"
            "drawbox=x=0:y=0:w=iw:h=360:color=black@0.28:t=fill[v0]"
        ),
        # 1) Corner bug (64,210)  2) Source pill (64,285)
        f"[v0][{i_bug}:v]overlay=x=64:y=210:eof_action=repeat[v1]",
        f"[v1][{i_src}:v]overlay=x=64:y=285:eof_action=repeat[v2]",
        # 3a) Hook card 0.10s-4.35s: centered mid-frame (y=780), ABOVE the caption band, slides in/out horizontally
        (
            f"[v2][{i_low}:v]overlay="
            f"x='if(lt(t,0.45),-960+({LOWER_THIRD_X}+960)*min(1,(t-0.10)/0.35),"
            f"if(gt(t,3.95),{LOWER_THIRD_X}-1060*min(1,(t-3.95)/0.38),{LOWER_THIRD_X}))':"
            f"y={LOWER_THIRD_Y}:enable='between(t,0.10,4.35)':eof_action=repeat[v3]"
        ),
        # 3b) Proof card: base + left-to-right alpha-mask reveal of the yellow-highlighted card, slow 100%->104% zoom
        # Pad by 24px transparent margin before frame-wise zoom + constant-size crop so overlay never sees size changes
        f"[{i_cb}:v]format=yuva420p,setpts=PTS-STARTPTS[cb]",
        (
            f"[{i_ch}:v]format=yuva420p,setpts=PTS-STARTPTS,"
            f"geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':"
            f"a='if(lt(X,W*min(1,max(0,(T-{HL_REL_START:.2f})/{HL_DUR:.2f}))),alpha(X,Y),0)'[ch]"
        ),
        "[cb][ch]overlay=format=auto:eof_action=repeat[cc]",
        (
            f"[cc]pad=w=iw+48:h=ih+48:x=24:y=24:color=black@0,"
            f"scale=w='2*trunc(iw*(1+{CARD_ZOOM}*t/{card_dur:.2f})/2)':"
            f"h='2*trunc(ih*(1+{CARD_ZOOM}*t/{card_dur:.2f})/2)':eval=frame:flags=bicubic,"
            f"crop=w={OUT_CARD_W + 48}:h={OUT_CARD_H + 48}:x='(iw-ow)/2':y='(ih-oh)/2',"
            f"setpts=PTS-STARTPTS+{proof_in:.2f}/TB[card_anim]"
        ),
        (
            f"[v3][card_anim]overlay=x='(main_w-overlay_w)/2':"
            f"y='{CARD_CENTER_Y}-overlay_h/2+{y_slide}':"
            f"enable='between(t,{proof_in:.2f},{proof_out:.2f})':eof_action=pass[v5]"
        ),
        # 3c) Company logo / alert badge pop-in at top-right of the card
        (
            f"[v5][{i_badge}:v]overlay=x={badge_x}:"
            f"y='if(lt(t,{proof_in + 0.90:.2f}),{badge_y - 36}+36*min(1,(t-{proof_in + 0.60:.2f})/0.30),"
            f"if(gt(t,{proof_out - slide_out:.2f}),{badge_y}-160*min(1,(t-{proof_out - slide_out:.2f})/{slide_out}),{badge_y}))':"
            f"enable='between(t,{proof_in + 0.60:.2f},{proof_out:.2f})':eof_action=repeat[v6]"
        ),
    ]

    last = "v6"
    if show_takeaways:
        ka_dur = ka_out - ka_in
        for n, idx in enumerate(ka_idx):
            delay = 0.0 if n == 0 else 0.55 + 0.6 * (n - 1)
            fc.append(
                f"[{idx}:v]format=yuva420p,"
                f"fade=t=in:st={delay:.2f}:d=0.35:alpha=1,"
                f"fade=t=out:st={max(delay + 0.4, ka_dur - 0.4):.2f}:d=0.35:alpha=1,"
                f"setpts=PTS-STARTPTS+{ka_in:.2f}/TB[ka{n}]"
            )
            nxt = f"vk{n}"
            fc.append(
                f"[{last}][ka{n}]overlay=x={KA_X}:y={KA_Y}:"
                f"enable='between(t,{ka_in:.2f},{ka_out:.2f})':eof_action=pass[{nxt}]"
            )
            last = nxt

    # 4) Burn mobile-safe .ass captions on top of everything
    fc.append(f"[{last}]ass='{ass_escaped}',fps={FPS},format=yuv420p[vfinal]")

    cmd = [_ffmpeg(), "-y", "-loglevel", "error"]
    for args in inputs:
        cmd.extend(args)
    cmd += [
        "-filter_complex", ";".join(fc),
        "-map", "[vfinal]",
        "-map", f"{i_audio}:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=300)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg final 9:16 composite failed: {res.stderr[-700:]}")

    probe_report = verify_output_video(out_mp4)
    probe_report["takeaways_card"] = bool(show_takeaways)
    return out_mp4, probe_report
