"""Deterministic Playwright Chromium seekTo(t) -> FFmpeg MJPEG pipe compositor for the OUT ALIVE world stage."""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from src.rescue.config import (
    BRAND_NAME,
    CUTOUTS_DIR,
    HOOK_OVERLAY_SEC,
    HUMAN_ACTOR_ASSETS,
    OUTRO_CTA_TEXT,
    PUPPET_ARCHETYPES,
    STAGE_TEMPLATE_PATH,
    TAIL_PAD_SEC,
    VIDEO_FPS,
    VIDEO_H,
    VIDEO_W,
)
from src.rescue.cutout_factory import iter_asset_refs
from src.rescue.world_layout import get_world_layout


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
    """Encode an SVG silhouette with white currentColor so stage.html can render it cleanly."""
    raw = path.read_text(encoding="utf-8")
    if "style=" not in raw[:120]:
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
    needed = {str(ref.get("asset_id") or "").strip() for ref in iter_asset_refs(script_data)}
    needed.discard("")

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
            if fallback_png.is_file():
                assets[aid] = {"uri": _img_to_data_uri(fallback_png, mime="image/png"), "fullColor": True}
    return assets


def build_stage_payload(
    *,
    script_data: dict[str, Any],
    timeline: dict[str, Any],
    work_dir: Path,
    real_photo_path: str | None = None,
    photo_credit: str = "",
) -> dict[str, Any]:
    """Assemble the exact JSON payload consumed by stage.html window.initStage()."""
    photo_p = Path(real_photo_path) if real_photo_path else None
    return {
        "brandName": BRAND_NAME,
        "script": script_data,
        "timeline": timeline,
        "worldLayout": get_world_layout(str(script_data.get("world_arena") or script_data.get("world_type") or "cave_cutaway")),
        "puppetArchetypes": dict(PUPPET_ARCHETYPES),
        "humanAssets": sorted(HUMAN_ACTOR_ASSETS),
        "cutoutAssets": _collect_cutout_assets(script_data, work_dir),
        "realPhoto": _img_to_data_uri(photo_p, mime="image/jpeg"),
        "photoCredit": photo_credit,
        "outroCta": OUTRO_CTA_TEXT,
        "hookSec": HOOK_OVERLAY_SEC,
    }


def _escape_ass_path(path: Path) -> str:
    s = str(path.resolve()).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def summarize_layout_telemetry(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-frame stage telemetry into the layout_telemetry.json consumed by video_qa."""
    per_beat: dict[int, dict[str, Any]] = {}
    overlap_frames = [s for s in samples if s.get("actorOverlap")]
    arenas = sorted({str(s.get("arena")) for s in samples if s.get("arena")})
    joint_track: dict[int, dict[str, list[list[float]]]] = {}
    for s in samples:
        b = int(s.get("beatIndex", -1))
        if b < 0:
            continue
        for eid, info in (s.get("puppets") or {}).items():
            angles = (info or {}).get("angles") or []
            if angles:
                joint_track.setdefault(b, {}).setdefault(eid, []).append([float(a) for a in angles])
    for s in samples:
        b = int(s.get("beatIndex", -1))
        if b < 0:
            continue
        cam = s.get("camera") or {}
        entry = per_beat.setdefault(b, {"camera_start": cam, "camera_end": cam, "entities": set(), "samples": 0,
                                        "water_min": s.get("waterLevel", 0.0), "water_max": s.get("waterLevel", 0.0),
                                        "sealed": False})
        entry["camera_end"] = cam
        entry["samples"] += 1
        entry["sealed"] = entry["sealed"] or bool(s.get("sealed"))
        entry["entities"].update(s.get("visibleEntities") or [])
        wl = float(s.get("waterLevel", 0.0) or 0.0)
        entry["water_min"] = min(float(entry["water_min"] or 0.0), wl)
        entry["water_max"] = max(float(entry["water_max"] or 0.0), wl)
    beats_out: dict[str, Any] = {}
    for b, e in sorted(per_beat.items()):
        c0, c1 = e["camera_start"] or {}, e["camera_end"] or {}
        z = max(0.01, float(c1.get("zoom", 1.0) or 1.0))
        travel_px = math.hypot(float(c1.get("x", 0)) - float(c0.get("x", 0)),
                               float(c1.get("y", 0)) - float(c0.get("y", 0))) * z
        zoom_delta = abs(float(c1.get("zoom", 1.0) or 1.0) - float(c0.get("zoom", 1.0) or 1.0))
        joint_motion = 0.0
        tracks = joint_track.get(b, {})
        for series in tracks.values():
            if len(series) < 2:
                continue
            for k in range(len(series[0])):
                vals = [row[k] for row in series if k < len(row)]
                joint_motion = max(joint_motion, max(vals) - min(vals))
        beats_out[str(b)] = {
            "samples": e["samples"],
            "camera_start": c0,
            "camera_end": c1,
            "camera_travel_px": round(travel_px, 1),
            "camera_zoom_delta": round(zoom_delta, 4),
            "visible_entities": sorted(e["entities"]),
            "water_delta": round(float(e["water_max"]) - float(e["water_min"]), 3),
            "water_max": round(float(e["water_max"] or 0.0), 3),
            "sealed": bool(e["sealed"]),
            "puppet_entities": sorted(tracks.keys()),
            "joint_motion_deg": round(joint_motion, 2),
        }
    return {
        "sampled_frames": len(samples),
        "arenas": arenas,
        "actor_overlap_count": len(overlap_frames),
        "actor_overlap_samples": overlap_frames[:5],
        "labels_suppressed": sum(int(s.get("labelsSuppressed", 0) or 0) for s in samples),
        "legacy_ui_present": any(bool(s.get("legacyUi")) for s in samples),
        "sealed_beats": sorted(str(b) for b, e in per_beat.items() if e["sealed"]),
        "surface_props_max": max((int(s.get("surfaceProps", 0) or 0) for s in samples), default=0),
        "beats": beats_out,
    }


def capture_stage_frames(
    payload: dict[str, Any],
    times: Iterable[float],
    *,
    jpeg_quality: int = 90,
    telemetry_stride: int = 1,
) -> tuple[list[tuple[float, bytes]], list[dict[str, Any]]]:
    """Render specific timestamps (used by the GitHub preview workflow without TTS/LLM)."""
    from playwright.sync_api import sync_playwright

    frames: list[tuple[float, bytes]] = []
    samples: list[dict[str, Any]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": VIDEO_W, "height": VIDEO_H}, device_scale_factor=1)
        page.goto(STAGE_TEMPLATE_PATH.resolve().as_uri(), wait_until="load", timeout=30_000)
        page.evaluate("async (p) => await window.initStage(p)", payload)
        for idx, t in enumerate(times):
            page.evaluate("(ts) => window.seekTo(ts)", float(t))
            if idx % max(1, telemetry_stride) == 0:
                tel = page.evaluate("() => window.getLastFrameTelemetry()")
                if isinstance(tel, dict):
                    samples.append({"t": round(float(t), 3), **tel})
            frames.append((float(t), page.screenshot(type="jpeg", quality=jpeg_quality)))
        browser.close()
    return frames, samples


def render_rescue_video(
    *,
    script_data: dict[str, Any],
    timeline: dict[str, Any],
    work_dir: Path,
    output_mp4: Path,
    real_photo_path: str | None = None,
    photo_credit: str = "",
    with_audio: bool = True,
    burn_captions: bool = True,
    fps: int = VIDEO_FPS,
) -> Path:
    """Step stage.html frame-by-frame, pipe JPEG frames to FFmpeg, burn .ass captions & mux audio."""
    from playwright.sync_api import sync_playwright

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    ass_path = work_dir / "captions.ass"
    audio_path = work_dir / "audio_mix.m4a"
    if burn_captions and not ass_path.is_file():
        raise FileNotFoundError(f"Missing captions file: {ass_path}")
    if with_audio and not audio_path.is_file():
        raise FileNotFoundError(f"Missing audio mix file: {audio_path}")

    payload = build_stage_payload(
        script_data=script_data,
        timeline=timeline,
        work_dir=work_dir,
        real_photo_path=real_photo_path,
        photo_credit=photo_credit,
    )
    spoken_dur = float(timeline["spoken_duration"])
    total_dur = float(timeline.get("total_duration") or (spoken_dur + TAIL_PAD_SEC))
    frame_count = max(fps * 2, int(math.ceil(spoken_dur * fps)))

    vf_parts = [f"fps={fps}", f"tpad=stop_mode=clone:stop_duration={TAIL_PAD_SEC:.2f}",
                f"trim=duration={total_dur:.3f}", "setpts=PTS-STARTPTS"]
    if burn_captions:
        vf_parts.append(f"ass='{_escape_ass_path(ass_path)}'")
    vf_parts.append("scale=in_range=full:out_range=tv,format=yuv420p")

    ffmpeg_cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg",
                  "-framerate", str(fps), "-i", "-"]
    if with_audio:
        ffmpeg_cmd += ["-i", str(audio_path)]
    ffmpeg_cmd += ["-vf", ",".join(vf_parts), "-map", "0:v:0"]
    if with_audio:
        ffmpeg_cmd += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    ffmpeg_cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
                   "-color_range", "tv", "-r", str(fps), "-movflags", "+faststart",
                   "-t", f"{total_dur:.3f}", str(output_mp4)]

    print(
        f"[stage_renderer] Rendering {frame_count} frames @ {fps}fps world={script_data.get('world_type')} "
        f"(assets={len(payload['cutoutAssets'])}, speech={spoken_dur:.2f}s + {TAIL_PAD_SEC:.1f}s tail)..."
    )
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    samples: list[dict[str, Any]] = []
    sample_stride = max(1, fps // 4)  # telemetry 4x per second
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": VIDEO_W, "height": VIDEO_H}, device_scale_factor=1)
            page.goto(STAGE_TEMPLATE_PATH.resolve().as_uri(), wait_until="load", timeout=30_000)
            page.evaluate("async (p) => await window.initStage(p)", payload)
            for frame_idx in range(frame_count):
                t = frame_idx / float(fps)
                page.evaluate("(ts) => window.seekTo(ts)", t)
                if frame_idx % sample_stride == 0:
                    tel = page.evaluate("() => window.getLastFrameTelemetry()")
                    if isinstance(tel, dict):
                        samples.append({"t": round(t, 3), **tel})
                proc.stdin.write(page.screenshot(type="jpeg", quality=92))
            browser.close()
    except Exception:
        proc.kill()
        proc.wait()
        raise
    finally:
        if not proc.stdin.closed:
            proc.stdin.close()

    telemetry_path = work_dir / "layout_telemetry.json"
    telemetry_path.write_text(json.dumps(summarize_layout_telemetry(samples), indent=2) + "\n", encoding="utf-8")

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    rc = proc.wait(timeout=180)
    if rc != 0 or not output_mp4.is_file():
        err_txt = stderr_bytes.decode("utf-8", errors="replace")[-600:]
        raise RuntimeError(f"FFmpeg stage composite failed (rc={rc}): {err_txt}")

    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"[stage_renderer] Rendered -> {output_mp4} ({size_mb:.2f} MB)")
    return output_mp4
