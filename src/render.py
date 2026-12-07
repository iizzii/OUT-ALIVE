"""Full-bleed 9:16 (1080x1920 @ 30fps) broadcast FFmpeg compositor with 3-element rule and ffprobe gate."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from src.audio import AudioBundle, TAIL_PAD_SEC
from src.capture import CaptureBundle, OUT_CARD_H, OUT_CARD_W
from src.scraper import AlertStory
from src.script_gen import AlertScript

W = 1080
H = 1920
FPS = 30
BRAND_BUG_PATH = Path("assets/brand/news246_bug.png")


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
    """Render broadcast hook lower-third (red alert badge pill + bold headline, fits inside safe zone at y=1180)."""
    lw, lh = 920, 176
    im = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    # Red alert badge pill sitting cleanly above headline bar
    badge_txt = alert_badge.strip().upper()[:18]
    f_badge = _load_font(26, bold=True)
    bbb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw = int(bbb[2] - bbb[0]) + 44
    draw.rounded_rectangle([0, 0, bw, 46], radius=10, fill=(220, 38, 38, 248))
    draw.ellipse([14, 16, 28, 30], fill=(255, 255, 255, 255))
    draw.text((36, 8), badge_txt, fill=(255, 255, 255, 255), font=f_badge)

    # Dark glass headline card
    draw.rounded_rectangle([0, 54, lw - 1, lh - 1], radius=16, fill=(9, 14, 28, 232), outline=(220, 38, 38, 220), width=3)
    draw.rectangle([0, 62, 12, lh - 8], fill=(255, 230, 0, 255))

    f_head = _load_font(40, bold=True)
    lines = textwrap.wrap(headline.strip().upper(), width=24)[:2]
    y = 70 if len(lines) == 2 else 88
    for line in lines:
        draw.text((30, y), line, fill=(255, 255, 255, 255), font=f_head)
        y += 48
    im.save(out_png, format="PNG")
    return out_png


def _build_badge_icon_fallback_png(alert_badge: str, out_png: Path) -> Path:
    """Compact red broadcast alert pill used at top-right of proof card when company logo is unavailable."""
    txt = alert_badge.strip().upper()[:16]
    f = _load_font(22, bold=True)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bb = tmp.textbbox((0, 0), txt, font=f)
    pw, ph = int(bb[2] - bb[0]) + 34, 44
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=12, fill=(220, 38, 38, 245), outline=(255, 255, 255, 220), width=2)
    draw.text((17, (ph - (bb[3] - bb[1])) // 2 - bb[1]), txt, fill=(255, 255, 255, 255), font=f)
    im.save(out_png, format="PNG")
    return out_png


def _build_broll_timeline_mp4(broll_clips: list[Path], total_video_sec: float, out_mp4: Path) -> Path:
    """Assemble full-bleed 9:16 B-roll timeline with 0-4.5s hook, 4.5-16s darkened blurred proof bed, and 16s+ brisk Ken Burns cuts."""
    if not broll_clips:
        raise ValueError("broll_clips must contain at least 1 normalized 1080x1920 clip.")

    # Build segment plan: Hook [0..4.5], Proof 1 [4.5..10.25], Proof 2 [10.25..16.0], Impact/Action brisk 4.0s cuts
    segments: list[tuple[Path, float, str]] = [
        (broll_clips[0 % len(broll_clips)], min(4.5, total_video_sec), "hook"),
    ]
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
        clip_src = broll_clips[(2 + cut_idx) % len(broll_clips)]
        segments.append((clip_src, seg_dur, "action"))
        cursor += seg_dur
        cut_idx += 1

    inputs = [_ffmpeg(), "-y", "-loglevel", "error"]
    fc_parts: list[str] = []
    labels: list[str] = []

    for i, (clip_path, dur, mode) in enumerate(segments):
        inputs.extend(["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", str(clip_path)])
        if mode == "proof":
            # Darkened + lightly blurred (gblur=sigma=8) backdrop behind Proof Beat article card
            fc_parts.append(
                f"[{i}:v]fps={FPS},scale={W}:{H},setsar=1,"
                f"eq=brightness=-0.16:contrast=1.08,gblur=sigma=8,"
                f"trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
            )
        else:
            # Crisp 100% -> 106% subtle Ken Burns zoom on live video via smooth frame-wise scale+crop
            z_rate = 0.06 / max(dur, 1.0)
            fc_parts.append(
                f"[{i}:v]fps={FPS},scale={W}:{H},setsar=1,"
                f"scale=w='trunc((iw*(1+{z_rate:.5f}*t))/2)*2':h='trunc((ih*(1+{z_rate:.5f}*t))/2)*2':eval=frame:flags=bilinear,"
                f"crop={W}:{H}:x='(iw-{W})/2':y='(ih-{H})/2',"
                f"eq=brightness=-0.05:contrast=1.05,"
                f"trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
            )
        labels.append(f"[s{i}]")

    fc_parts.append(
        f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0,fps={FPS},format=yuv420p[vout]"
    )

    cmd = [
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
        "-an",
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


def verify_output_video(
    mp4_path: Path,
    *,
    min_sec: float = 28.0,
    max_sec: float = 48.0,
) -> dict[str, Any]:
    """Run ffprobe integrity check: 1080x1920, audio stream present, duration in [28s, 48s], non-zero size."""
    if not mp4_path.exists() or mp4_path.stat().st_size < 50_000:
        raise RuntimeError(f"Output video missing or too small: {mp4_path}")

    res = subprocess.run(
        [
            _ffprobe(), "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,width,height,r_frame_rate",
            "-of", "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(res.stdout or "{}")
    streams = info.get("streams") or []
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams:
        raise RuntimeError("ffprobe check failed: no video stream present.")
    if not a_streams:
        raise RuntimeError("ffprobe check failed: no audio stream present.")

    vw = int(v_streams[0].get("width") or 0)
    vh = int(v_streams[0].get("height") or 0)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    size_bytes = int((info.get("format") or {}).get("size") or mp4_path.stat().st_size)

    if (vw, vh) != (W, H):
        raise RuntimeError(f"ffprobe check failed: expected {W}x{H}, got {vw}x{vh}.")
    if not (min_sec <= dur <= max_sec):
        raise RuntimeError(f"ffprobe check failed: duration {dur:.2f}s outside [{min_sec:.1f}s, {max_sec:.1f}s].")

    return {
        "width": vw,
        "height": vh,
        "duration_sec": round(dur, 2),
        "size_bytes": size_bytes,
        "has_audio": True,
        "passed": True,
    }


def render_broadcast_short(
    story: AlertStory,
    script: AlertScript,
    capture: CaptureBundle,
    broll_clips: list[Path],
    audio: AudioBundle,
    out_mp4: Path,
    work_dir: Path,
) -> tuple[Path, dict[str, Any]]:
    """Compose full-bleed 9:16 3-element broadcast Short with animated lower-third, highlight card wipe, and .ass captions."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Render base B-roll up to speech end, then tpad clones last frame for mandatory 1.5s tail buffer
    body_dur = max(18.0, audio.speech_duration_sec)
    total_dur = audio.total_duration_sec

    broll_bg_mp4 = _build_broll_timeline_mp4(broll_clips, body_dur, work_dir / "broll_bg.mp4")
    bug_png = _build_corner_bug_png(work_dir / "corner_bug.png")
    src_png = _build_source_pill_png(story.source_name, work_dir / "source_pill.png")
    lower_png = _build_lower_third_png(script.lower_third_headline, script.alert_badge, work_dir / "lower_third.png")
    card_badge_png = capture.logo_png or _build_badge_icon_fallback_png(script.alert_badge, work_dir / "card_badge.png")

    card_x = (W - OUT_CARD_W) // 2
    card_y = 430
    proof_in = 4.5
    proof_out = min(16.0, body_dur - 2.0)
    hl_start = max(proof_in + 0.8, min(proof_out - 1.8, audio.highlight_start_sec))
    hl_dur = 1.2

    # Position company logo / alert badge cleanly at top-right of the proof card
    with Image.open(card_badge_png) as bim:
        badge_w, badge_h = bim.size
    badge_x = card_x + OUT_CARD_W - badge_w - 10
    badge_y = card_y - 18

    ass_escaped = _escape_ass_filter_path(audio.ass_path)

    proof_dur = max(2.0, proof_out - proof_in)
    hl_offset = max(0.6, min(proof_dur - hl_dur - 0.5, hl_start - proof_in))

    # Build clean FFmpeg overlay graph (native xfade=wiperight animates the 1.2s left-to-right yellow highlight wipe)
    fc = ";".join([
        # Base B-roll + mandatory 1.5s tail freeze (tpad) + subtle top scrim for corner bug readability
        (
            f"[0:v]fps={FPS},tpad=stop_mode=clone:stop_duration={TAIL_PAD_SEC:.2f},"
            f"trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,"
            "drawbox=x=0:y=0:w=iw:h=360:color=black@0.28:t=fill[v0]"
        ),
        # 1) Consistent Corner Bug (x=64, y=210)
        "[v0][1:v]overlay=x=64:y=210:eof_action=repeat[v1]",
        # 2) Source Credit Pill (x=64, y=285)
        "[v1][2:v]overlay=x=64:y=285:eof_action=repeat[v2]",
        # 3a) Hook Lower-Third (0.10s..4.35s) sliding in from left at y=1180 and sliding out cleanly
        (
            "[v2][3:v]overlay="
            "x='if(lt(t,0.45), -960+(960+64)*min(1,(t-0.10)/0.35), if(gt(t,3.95), 64-(1060)*min(1,(t-3.95)/0.38), 64))':"
            "y=1180:enable='between(t,0.10,4.35)':eof_action=repeat[v3]"
        ),
        # 3b) Proof Beat animated card: base -> 1.2s left-to-right highlight wipe -> highlighted (preserving alpha)
        (
            f"[4:v]format=yuva420p,trim=duration={hl_offset + hl_dur:.3f},setpts=PTS-STARTPTS[card_b];"
            f"[5:v]format=yuva420p,trim=duration={max(1.0, proof_dur - hl_offset):.3f},setpts=PTS-STARTPTS[card_h];"
            f"[card_b][card_h]xfade=transition=wiperight:duration={hl_dur:.2f}:offset={hl_offset:.2f},"
            f"setpts=PTS+{proof_in:.2f}/TB[card_anim]"
        ),
        (
            "[v3][card_anim]overlay="
            f"x={card_x}:"
            f"y='if(lt(t,{proof_in + 0.45:.2f}), {card_y + 180}-180*min(1,(t-{proof_in:.2f})/0.45), "
            f"if(gt(t,{proof_out - 0.35:.2f}), {card_y}-160*min(1,(t-{proof_out - 0.35:.2f})/0.35), {card_y}))':"
            f"enable='between(t,{proof_in:.2f},{proof_out:.2f})':eof_action=pass[v5]"
        ),
        # 3c) Company logo / alert badge pop-in at top-right of card (5.1s..proof_out)
        (
            "[v5][6:v]overlay="
            f"x={badge_x}:"
            f"y='if(lt(t,{proof_in + 0.90:.2f}), {badge_y - 36}+36*min(1,(t-{proof_in + 0.60:.2f})/0.30), "
            f"if(gt(t,{proof_out - 0.35:.2f}), {badge_y}-160*min(1,(t-{proof_out - 0.35:.2f})/0.35), {badge_y}))':"
            f"enable='between(t,{proof_in + 0.60:.2f},{proof_out:.2f})':eof_action=repeat[v6]"
        ),
        # 4) Burn mobile-safe .ass captions across the entire video
        f"[v6]ass='{ass_escaped}',fps={FPS},format=yuv420p[vfinal]",
    ])

    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(broll_bg_mp4),
        "-i", str(bug_png),
        "-i", str(src_png),
        "-i", str(lower_png),
        "-loop", "1", "-framerate", str(FPS), "-t", f"{hl_offset + hl_dur + 0.2:.3f}", "-i", str(capture.base_card_png),
        "-loop", "1", "-framerate", str(FPS), "-t", f"{max(1.2, proof_dur - hl_offset + 0.2):.3f}", "-i", str(capture.highlighted_card_png),
        "-i", str(card_badge_png),
        "-i", str(audio.mixed_wav),
        "-filter_complex", fc,
        "-map", "[vfinal]",
        "-map", "7:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg final 9:16 composite failed: {res.stderr[-500:]}")

    probe_report = verify_output_video(out_mp4)
    return out_mp4, probe_report
