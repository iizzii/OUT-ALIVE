"""Pixabay Video API B-roll fetcher & 1080x1920 30fps FFmpeg normalizer with loud, tiered fallbacks."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw

log = logging.getLogger(__name__)

PIXABAY_VIDEOS_URL = "https://pixabay.com/api/videos/"
OUT_W = 1080
OUT_H = 1920
OUT_FPS = 30
# Simple single-word tech/news terms tried before ever resorting to the generated grid
SIMPLE_FALLBACK_QUERIES: tuple[str, ...] = ("server", "laptop", "code", "smartphone", "office")


def _say(msg: str) -> None:
    print(f"[broll] {msg}", flush=True)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _pick_video_url(hit: dict[str, Any]) -> str | None:
    """Parse hit['videos'] -> medium, then large, then small; prefer >=720p, accept any URL otherwise."""
    vids = hit.get("videos") or {}
    first_any: str | None = None
    for key in ("medium", "large", "small"):
        cand = vids.get(key)
        if not isinstance(cand, dict):
            continue
        url = str(cand.get("url") or "").strip()
        if not url:
            continue
        w, h = int(cand.get("width") or 0), int(cand.get("height") or 0)
        if max(w, h) >= 720:
            return url
        first_any = first_any or url
    return first_any


def _query_pixabay(api_key: str, query: str, seen_ids: set[int]) -> tuple[int, str] | None:
    """Query Pixabay Videos; log exact HTTP status / hit count; return (id, mp4_url) for the best unseen hit."""
    params = {
        "key": api_key,
        "q": query,
        "video_type": "film",
        "per_page": 10,
        "safesearch": "true",
    }
    try:
        resp = requests.get(PIXABAY_VIDEOS_URL, params=params, timeout=15)
    except Exception as exc:
        _say(f"WARNING query='{query}' request exception: {type(exc).__name__}: {str(exc).replace(api_key, '[REDACTED]')[:200]}")
        return None
    if resp.status_code != 200:
        body = resp.text[:160].replace(api_key, "[REDACTED]")
        _say(f"WARNING query='{query}' HTTP {resp.status_code} body='{body}'")
        return None
    try:
        hits = resp.json().get("hits") or []
    except Exception as exc:
        _say(f"WARNING query='{query}' bad JSON: {exc}")
        return None
    _say(f"query='{query}' -> HTTP 200, {len(hits)} hit(s)")

    ranked: list[tuple[int, int, int, str]] = []
    for hit in hits:
        vid_id = int(hit.get("id") or 0)
        if not vid_id or vid_id in seen_ids:
            continue
        url = _pick_video_url(hit)
        if not url:
            continue
        v = (hit.get("videos") or {}).get("medium") or (hit.get("videos") or {}).get("large") or {}
        vertical = 1 if int(v.get("height") or 0) >= int(v.get("width") or 1) else 0
        long_enough = 1 if float(hit.get("duration") or 0) >= 3.5 else 0
        ranked.append((long_enough, vertical, vid_id, url))
    if not ranked:
        return None
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _le, _vt, best_id, best_url = ranked[0]
    return best_id, best_url


def _normalize_clip_9x16(raw_mp4: Path, out_mp4: Path, duration_sec: float = 5.0) -> Path:
    """Normalize downloaded clip to full-bleed 1080x1920 30fps muted MP4 via center-crop."""
    vf = (
        f"scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={OUT_W}:{OUT_H},fps={OUT_FPS},setsar=1,format=yuv420p"
    )
    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-stream_loop", "-1",
        "-i", str(raw_mp4),
        "-t", f"{duration_sec:.2f}",
        "-vf", vf,
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(OUT_FPS),
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg B-roll normalize failed: {res.stderr[-300:]}")
    return out_mp4


def _generate_animated_tech_fallback(out_mp4: Path, idx: int, duration_sec: float = 5.0) -> Path:
    """Last-resort dark animated cyber-grid Ken Burns background."""
    base_png = out_mp4.with_suffix(".grid.png")
    gw, gh = 1440, 2560
    palettes = (
        ((7, 12, 26), (14, 34, 68), (0, 212, 255)),
        ((10, 14, 24), (36, 16, 44), (244, 63, 94)),
        ((6, 16, 28), (12, 46, 62), (56, 189, 248)),
        ((12, 12, 22), (32, 24, 52), (245, 158, 11)),
    )
    c_top, c_bot, c_accent = palettes[idx % len(palettes)]
    im = Image.new("RGB", (gw, gh), c_top)
    draw = ImageDraw.Draw(im)
    for y in range(0, gh, 8):
        frac = y / float(gh)
        col = tuple(int(c_top[c] * (1.0 - frac) + c_bot[c] * frac) for c in range(3))
        draw.rectangle([0, y, gw, y + 8], fill=col)
    grid_col = tuple(int(c_top[c] * 0.65 + c_accent[c] * 0.35) for c in range(3))
    for x in range(0, gw, 96):
        draw.line([(x, 0), (x, gh)], fill=grid_col, width=2)
    for y in range(0, gh, 96):
        draw.line([(0, y), (gw, y)], fill=grid_col, width=2)
    for k in range(1, 9):
        cx = (k * 173 + idx * 97) % (gw - 200) + 100
        cy = (k * 281 + idx * 131) % (gh - 300) + 150
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=c_accent)
    im.save(base_png, format="PNG")

    n_frames = max(30, int(round(duration_sec * OUT_FPS)))
    denom = max(1, n_frames - 1)
    p_expr = f"(0.5-0.5*cos(PI*min(1,on/{denom})))"
    z_expr = f"1.00+0.07*{p_expr}" if idx % 2 == 0 else f"1.07-0.07*{p_expr}"
    x_expr = f"(iw-iw/zoom)*(0.40+0.20*{p_expr})"
    y_expr = f"(ih-ih/zoom)*(0.45+0.10*{p_expr})"
    vf = (
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={n_frames}:s={OUT_W}x{OUT_H}:fps={OUT_FPS},"
        f"trim=duration={duration_sec:.2f},setpts=PTS-STARTPTS,format=yuv420p"
    )
    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-i", str(base_png),
        "-vf", vf,
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(OUT_FPS),
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
    base_png.unlink(missing_ok=True)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg fallback background failed: {res.stderr[-300:]}")
    return out_mp4


def _query_ladder(primary: str, idx: int) -> list[str]:
    """Primary phrase -> its last word -> simple single-word tech terms (rotated by clip index)."""
    ladder: list[str] = []
    for q in (primary, primary.split()[-1] if primary.split() else ""):
        q = q.strip()
        if q and q not in ladder:
            ladder.append(q)
    rotated = list(SIMPLE_FALLBACK_QUERIES[idx % len(SIMPLE_FALLBACK_QUERIES):]) + list(
        SIMPLE_FALLBACK_QUERIES[: idx % len(SIMPLE_FALLBACK_QUERIES)]
    )
    for q in rotated:
        if q not in ladder:
            ladder.append(q)
    return ladder


def fetch_broll_clips(
    queries: list[str],
    work_dir: Path,
    *,
    target_count: int = 4,
    clip_durations: tuple[float, ...] = (5.0, 5.5, 5.5, 5.0),
) -> list[Path]:
    """Fetch 3-4 HD Pixabay stock videos (query -> simplified -> single-word ladder) normalized to 1080x1920 30fps."""
    work_dir.mkdir(parents=True, exist_ok=True)
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        _say(
            "WARNING: PIXABAY_API_KEY is EMPTY/unset -> every clip will be the generated grid fallback. "
            "Add repo secret PIXABAY_API_KEY (Settings -> Secrets and variables -> Actions)."
        )

    seen_ids: set[int] = set()
    clips: list[Path] = []
    real_files: list[str] = []
    rate_limited = False

    for idx in range(target_count):
        dur = clip_durations[idx] if idx < len(clip_durations) else 4.8
        out_mp4 = work_dir / f"broll_{idx:02d}.mp4"
        got_real = False
        primary = queries[idx] if idx < len(queries) else ""

        if api_key and not rate_limited:
            for q in _query_ladder(primary, idx):
                hit = _query_pixabay(api_key, q, seen_ids)
                if not hit:
                    continue
                vid_id, url = hit
                raw_mp4 = work_dir / f"raw_{idx:02d}_{vid_id}.mp4"
                try:
                    with requests.get(url, stream=True, timeout=30) as r:
                        if r.status_code == 429:
                            rate_limited = True
                            _say("WARNING: Pixabay download rate-limited (HTTP 429); remaining clips use fallback.")
                            break
                        r.raise_for_status()
                        with raw_mp4.open("wb") as fh:
                            for chunk in r.iter_content(chunk_size=65536):
                                if chunk:
                                    fh.write(chunk)
                    _normalize_clip_9x16(raw_mp4, out_mp4, duration_sec=dur)
                    seen_ids.add(vid_id)
                    raw_mp4.unlink(missing_ok=True)
                    got_real = True
                    real_files.append(f"{out_mp4.name}<-pixabay:{vid_id}('{q}')")
                    _say(f"clip #{idx}: REAL Pixabay video id={vid_id} query='{q}' -> {out_mp4.name}")
                    break
                except Exception as exc:
                    _say(f"WARNING clip #{idx} download/normalize error for '{q}': {type(exc).__name__}: {exc}")
                    raw_mp4.unlink(missing_ok=True)

        if not got_real:
            _say(f"clip #{idx}: using GENERATED dark-tech grid fallback -> {out_mp4.name}")
            _generate_animated_tech_fallback(out_mp4, idx=idx, duration_sec=dur)
        clips.append(out_mp4)

    _say(f"SUMMARY: {len(real_files)}/{target_count} real Pixabay clips downloaded: {real_files or 'NONE'}")
    return clips
