"""Pixabay Video API B-roll fetcher & 1080x1920 30fps FFmpeg normalizer with animated fallback."""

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
_FALLBACK_QUERIES: tuple[str, ...] = ("dark technology", "smartphone screen", "typing computer", "server lights")


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _pick_best_video_url(hit: dict[str, Any]) -> str | None:
    """Choose best >=720p MP4 stream from a Pixabay video hit, preferring vertical or HD crispness."""
    vids = hit.get("videos") or {}
    for key in ("large", "medium", "small"):
        cand = vids.get(key)
        if not isinstance(cand, dict):
            continue
        url = str(cand.get("url") or "").strip()
        w = int(cand.get("width") or 0)
        h = int(cand.get("height") or 0)
        if url and max(w, h) >= 720:
            return url
    return None


def _query_pixabay(api_key: str, query: str, seen_ids: set[int]) -> tuple[int, str] | None:
    try:
        resp = requests.get(
            PIXABAY_VIDEOS_URL,
            params={
                "key": api_key,
                "q": query,
                "safesearch": "true",
                "per_page": 10,
                "editors_choice": "false",
            },
            timeout=12,
        )
        if resp.status_code != 200:
            log.warning("Pixabay API HTTP %s for query '%s'", resp.status_code, query)
            return None
        hits = resp.json().get("hits") or []
    except Exception as exc:
        log.warning("Pixabay query '%s' failed: %s", query, exc)
        return None

    # Prefer vertical clips first, then any >=720p HD clip
    ranked: list[tuple[int, int, str]] = []
    for hit in hits:
        vid_id = int(hit.get("id") or 0)
        if not vid_id or vid_id in seen_ids:
            continue
        dur = float(hit.get("duration") or 0)
        if dur < 3.5:
            continue
        url = _pick_best_video_url(hit)
        if not url:
            continue
        v_meta = (hit.get("videos") or {}).get("large") or (hit.get("videos") or {}).get("medium") or {}
        w, h = int(v_meta.get("width") or 1280), int(v_meta.get("height") or 720)
        vertical_bonus = 1 if h >= w else 0
        ranked.append((vertical_bonus, vid_id, url))

    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0], reverse=True)
    _, best_id, best_url = ranked[0]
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
    """Generate a sleek dark animated cyber-grid Ken Burns background when Pixabay is unavailable."""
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

    # Subtle glowing cyber grid lines & node accents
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


def fetch_broll_clips(
    queries: list[str],
    work_dir: Path,
    *,
    target_count: int = 4,
    clip_durations: tuple[float, ...] = (5.0, 5.5, 5.5, 5.0),
) -> list[Path]:
    """Fetch 3-4 HD Pixabay stock videos matching concrete queries and normalize to 1080x1920 30fps."""
    work_dir.mkdir(parents=True, exist_ok=True)
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    seen_ids: set[int] = set()
    clips: list[Path] = []

    search_queue = list(queries[:target_count]) + list(_FALLBACK_QUERIES)
    for idx in range(target_count):
        dur = clip_durations[idx] if idx < len(clip_durations) else 4.8
        out_mp4 = work_dir / f"broll_{idx:02d}.mp4"
        downloaded_ok = False

        if api_key:
            q_candidates = [search_queue[idx]] if idx < len(search_queue) else []
            q_candidates.extend(q for q in _FALLBACK_QUERIES if q not in q_candidates)
            for q in q_candidates:
                hit = _query_pixabay(api_key, q, seen_ids)
                if not hit:
                    continue
                vid_id, url = hit
                raw_mp4 = work_dir / f"raw_{idx:02d}_{vid_id}.mp4"
                try:
                    with requests.get(url, stream=True, timeout=25) as r:
                        r.raise_for_status()
                        with raw_mp4.open("wb") as fh:
                            for chunk in r.iter_content(chunk_size=65536):
                                if chunk:
                                    fh.write(chunk)
                    _normalize_clip_9x16(raw_mp4, out_mp4, duration_sec=dur)
                    seen_ids.add(vid_id)
                    raw_mp4.unlink(missing_ok=True)
                    downloaded_ok = True
                    log.info("Pixabay B-roll #%d ok (query='%s', id=%d)", idx, q, vid_id)
                    break
                except Exception as exc:
                    log.warning("Pixabay clip #%d download/normalize error: %s", idx, exc)
                    raw_mp4.unlink(missing_ok=True)

        if not downloaded_ok:
            log.info("Using animated dark-tech fallback for B-roll #%d", idx)
            _generate_animated_tech_fallback(out_mp4, idx=idx, duration_sec=dur)
        clips.append(out_mp4)

    return clips
