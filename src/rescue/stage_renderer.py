"""Deterministic Playwright Chromium seekTo(t) -> FFmpeg MJPEG pipe compositor for OUT ALIVE."""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.rescue.config import (
    BACKDROP_CUTOUT_IDS,
    BRAND_NAME,
    CUTOUTS_DIR,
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


def _img_to_data_uri(path: Path | None, mime: str = "image/jpeg") -> str:
    if path is None or not path.is_file():
        return ""
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _svg_to_white_data_uri(path: Path) -> str:
    """Encode an SVG silhouette with white currentColor so stage.html can tint it cleanly on canvas."""
    raw = path.read_text(encoding="utf-8")
    # Ensure currentColor resolves to solid #FFFFFF inside <img> so source-in tinting works cleanly
    if 'style=' not in raw[:120]:
        raw = re.sub(r"<svg\b", '<svg style="color:#FFFFFF"', raw, count=1)
    else:
        raw = raw.replace("currentColor", "#FFFFFF")
    b64 = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _collect_cutout_assets(
    script_data: dict[str, Any],
    work_dir: Path,
    cutouts_dir: Path = CUTOUTS_DIR,
) -> dict[str, dict[str, Any]]:
    """Load every referenced cutout: bespoke full-color PNG first, then custom FLUX PNG, then legacy SVG."""
    assets: dict[str, dict[str, Any]] = {}
    needed: set[str] = set()
    for beat in script_data.get("beats") or []:
        for co in beat.get("cutouts") or []:
            aid = str(co.get("asset_id") or "").strip()
            if aid:
                needed.add(aid)

    for aid in sorted(needed):
        bespoke_png = cutouts_dir / f"{aid}.png"
        custom_png = work_dir / "cutouts" / f"{aid}.png"
        local_svg = cutouts_dir / f"{aid}.svg"
        if bespoke_png.is_file():
            assets[aid] = {"uri": _img_to_data_uri(bespoke_png, mime="image/png"), "fullColor": True}
        elif custom_png.is_file():
            assets[aid] = {"uri": _img_to_data_uri(custom_png, mime="image/png"), "fullColor": False}
        elif local_svg.is_file():
            assets[aid] = {"uri": _svg_to_white_data_uri(local_svg), "fullColor": False}
        else:
            fallback_png = cutouts_dir / "rock_boulder.png"
            fallback_svg = cutouts_dir / "rock_boulder.svg"
            if fallback_png.is_file():
                assets[aid] = {"uri": _img_to_data_uri(fallback_png, mime="image/png"), "fullColor": True}
            elif fallback_svg.is_file():
                assets[aid] = {"uri": _svg_to_white_data_uri(fallback_svg), "fullColor": False}
    return assets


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

    cutout_assets = _collect_cutout_assets(script_data, work_dir)
    photo_p = Path(real_photo_path) if real_photo_path else None
    payload = {
        "brandName": BRAND_NAME,
        "script": script_data,
        "timeline": timeline,
        "cutoutAssets": cutout_assets,
        "backdropIds": sorted(BACKDROP_CUTOUT_IDS),
        "realPhoto": _img_to_data_uri(photo_p, mime="image/jpeg"),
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
        f"(assets={len(cutout_assets)}, speech={spoken_dur:.2f}s + {TAIL_PAD_SEC:.1f}s tail = {total_dur:.2f}s)..."
    )

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None

    layout_samples: list[dict[str, Any]] = []
    sample_stride = max(1, VIDEO_FPS // 2)  # collect layout telemetry twice per second
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": VIDEO_W, "height": VIDEO_H}, device_scale_factor=1)
            page.goto(STAGE_TEMPLATE_PATH.resolve().as_uri(), wait_until="load", timeout=30_000)
            page.evaluate("async (p) => await window.initStage(p)", payload)

            for frame_idx in range(frame_count):
                t = frame_idx / float(VIDEO_FPS)
                page.evaluate("(ts) => window.seekTo(ts)", t)
                if frame_idx % sample_stride == 0:
                    tel = page.evaluate("() => window.getLastFrameTelemetry()")
                    if isinstance(tel, dict) and tel.get("beatIndex", -1) >= 0:
                        layout_samples.append({"t": round(t, 2), **tel})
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

    occluded_frames = [s for s in layout_samples if s.get("hudOccludesActor")]
    telemetry_path = work_dir / "layout_telemetry.json"
    telemetry_path.write_text(
        json.dumps(
            {
                "sampled_frames": len(layout_samples),
                "hud_occluded_count": len(occluded_frames),
                "hud_occluded_samples": occluded_frames[:5],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    rc = proc.wait(timeout=180)
    if rc != 0 or not output_mp4.is_file():
        err_txt = stderr_bytes.decode("utf-8", errors="replace")[-600:]
        raise RuntimeError(f"FFmpeg stage composite failed (rc={rc}): {err_txt}")

    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[stage_renderer] Rendered -> {output_mp4} ({size_mb:.2f} MB)")
    return output_mp4
