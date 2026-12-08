"""Deterministic Playwright Chromium seekTo(t) -> FFmpeg MJPEG pipe compositor for NEWS246 Rescue."""

from __future__ import annotations

import base64
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.rescue.config import (
    STAGE_TEMPLATE_PATH,
    TAIL_PAD_SEC,
    VIDEO_FPS,
    VIDEO_H,
    VIDEO_W,
)


def _ffmpeg() -> str:
    bin_path = shutil.which("ffmpeg")
    if not bin_path:
        raise RuntimeError("ffmpeg binary not found in PATH.")
    return bin_path


def _img_to_data_uri(path: Path | None) -> str:
    if path is None or not path.is_file():
        return ""
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _escape_ass_path(path: Path) -> str:
    s = str(path.resolve()).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def render_rescue_video(
    *,
    script_data: dict[str, Any],
    timeline: dict[str, Any],
    work_dir: Path,
    output_mp4: Path,
    real_photo_path: str | None = None,
    photo_credit: str = "",
) -> Path:
    """Step stage.html frame-by-frame at 24fps, pipe JPEG frames to FFmpeg, burn .ass captions & mux audio."""
    from playwright.sync_api import sync_playwright

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    ass_path = work_dir / "captions.ass"
    audio_path = work_dir / "audio_mix.m4a"
    if not ass_path.is_file():
        raise FileNotFoundError(f"Missing captions file: {ass_path}")
    if not audio_path.is_file():
        raise FileNotFoundError(f"Missing audio mix file: {audio_path}")

    beat_images: list[str] = []
    for beat in script_data["beats"]:
        idx = int(beat["beat_index"])
        p = work_dir / f"beat_{idx}.jpg"
        if not p.is_file():
            raise FileNotFoundError(f"Missing beat artwork: {p}")
        beat_images.append(_img_to_data_uri(p))

    photo_p = Path(real_photo_path) if real_photo_path else None
    payload = {
        "script": script_data,
        "timeline": timeline,
        "beatImages": beat_images,
        "realPhoto": _img_to_data_uri(photo_p),
        "photoCredit": photo_credit,
    }

    spoken_dur = float(timeline["spoken_duration"])
    total_dur = float(timeline.get("total_duration") or (spoken_dur + TAIL_PAD_SEC))
    frame_count = max(VIDEO_FPS * 2, int(math.ceil(spoken_dur * VIDEO_FPS)))

    ass_escaped = _escape_ass_path(ass_path)
    vf = (
        f"fps={VIDEO_FPS},"
        f"tpad=stop_mode=clone:stop_duration={TAIL_PAD_SEC:.2f},"
        f"trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,"
        f"ass='{ass_escaped}',"
        f"scale=in_range=full:out_range=tv,format=yuv420p"
    )

    ffmpeg_cmd = [
        _ffmpeg(),
        "-y",
        "-loglevel",
        "error",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-framerate",
        str(VIDEO_FPS),
        "-i",
        "-",
        "-i",
        str(audio_path),
        "-vf",
        vf,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-color_range",
        "tv",
        "-r",
        str(VIDEO_FPS),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-t",
        f"{total_dur:.3f}",
        str(output_mp4),
    ]

    print(
        f"[stage_renderer] Rendering {frame_count} frames @ {VIDEO_FPS}fps "
        f"(speech={spoken_dur:.2f}s + {TAIL_PAD_SEC:.1f}s tail = {total_dur:.2f}s)..."
    )

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": VIDEO_W, "height": VIDEO_H}, device_scale_factor=1)
            page.goto(STAGE_TEMPLATE_PATH.resolve().as_uri(), wait_until="load", timeout=30_000)
            page.evaluate("async (p) => await window.initStage(p)", payload)

            for frame_idx in range(frame_count):
                t = frame_idx / float(VIDEO_FPS)
                page.evaluate("(ts) => window.seekTo(ts)", t)
                jpg_bytes = page.screenshot(type="jpeg", quality=92)
                proc.stdin.write(jpg_bytes)

            browser.close()
    except Exception:
        proc.kill()
        proc.wait()
        raise
    finally:
        if not proc.stdin.closed:
            proc.stdin.close()

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    rc = proc.wait(timeout=180)
    if rc != 0 or not output_mp4.is_file():
        err_txt = stderr_bytes.decode("utf-8", errors="replace")[-600:]
        raise RuntimeError(f"FFmpeg stage composite failed (rc={rc}): {err_txt}")

    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[stage_renderer] Rendered -> {output_mp4} ({size_mb:.2f} MB)")
    return output_mp4
