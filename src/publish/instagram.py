"""Instagram Reels publisher via Meta Graph API v21.0 (with Meta-strict MP4 pre-flight & ephemeral GitHub Release staging)."""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import requests

GRAPH_BASE = "https://graph.facebook.com/v21.0"
_GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ALLOWED_HOSTS = {"graph.facebook.com", "graph.instagram.com"}


def _graph_base_for_token(token: str) -> str:
    """Resolve Meta Graph API base URL (auto-detects graph.instagram.com for IGAA tokens vs graph.facebook.com)."""
    host_override = os.environ.get("IG_API_HOST", "").strip().lower()
    if host_override in _ALLOWED_HOSTS:
        return f"https://{host_override}/v21.0"
    if token.startswith("IG"):
        return "https://graph.instagram.com/v21.0"
    return GRAPH_BASE


def _prepare_instagram_mp4(video_path: Path) -> tuple[Path, bool]:
    """Transcode MP4 to strict Meta Reels API specs (H.264 High 4.2, closed GOP, AAC 48kHz stereo, no edit lists)."""
    if not video_path.exists() or video_path.stat().st_size <= 100_000:
        return video_path, False
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return video_path, False

    out_path = video_path.parent / f"{video_path.stem}_ig_reels.mp4"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-flags",
        "+cgop",
        "-crf",
        "22",
        "-maxrate",
        "3500k",
        "-bufsize",
        "7000k",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "128k",
        "-use_editlist",
        "0",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=180)
    if res.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 16:
        return out_path, True
    return video_path, False


def _github_staging_creds() -> tuple[str, str] | None:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if repo and token and _GH_REPO_RE.match(repo) and shutil.which("gh"):
        return repo, token
    return None


def _create_github_release_stage(
    files: list[Path],
    repo: str,
    token: str,
) -> tuple[str, dict[str, str]]:
    """Upload *files* to an ephemeral GitHub prerelease and return ``(tag, {filename: public_https_url})``."""
    tag = f"ig-stage-{int(time.time())}-{os.getpid()}"
    env = {**os.environ, "GH_TOKEN": token}
    cmd = [
        "gh",
        "release",
        "create",
        tag,
        *(str(p) for p in files),
        "--repo",
        repo,
        "--prerelease",
        "--title",
        f"Temporary IG Reel Stage ({tag})",
        "--notes",
        "Ephemeral staging asset for Instagram Graph API ingestion; auto-deleted immediately.",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to stage IG Reel via GitHub Release: {res.stderr.strip()[:300]}")
    urls = {p.name: f"https://github.com/{repo}/releases/download/{tag}/{p.name}" for p in files}
    return tag, urls


def _cleanup_github_release_stage(tag: str, repo: str, token: str) -> None:
    """Delete ephemeral GitHub prerelease and its git tag immediately after Meta ingestion."""
    env = {**os.environ, "GH_TOKEN": token}
    with contextlib.suppress(Exception):
        subprocess.run(
            ["gh", "release", "delete", tag, "--repo", repo, "--cleanup-tag", "--yes"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
            timeout=60,
        )


def publish_instagram_reel(
    video_url: str,
    caption: str,
    *,
    cover_url: str | None = None,
    wait_until_utc: dt.datetime | None = None,
) -> dict[str, Any]:
    """Publish a Reel to Instagram from a public HTTPS ``video_url`` (optionally holding final publish until *wait_until_utc*)."""
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not ig_user_id or not token:
        return {"status": "skipped", "reason": "IG_USER_ID or IG_ACCESS_TOKEN missing"}

    graph_base = _graph_base_for_token(token)
    payload: dict[str, Any] = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption[:2200],
        "share_to_feed": "true",
        "access_token": token,
    }
    if cover_url:
        payload["cover_url"] = cover_url

    # 1. Create Reel media container
    r1 = requests.post(f"{graph_base}/{ig_user_id}/media", data=payload, timeout=45)
    if not r1.ok:
        return {"status": "failed", "stage": "create", "code": r1.status_code, "body": r1.text[:300]}
    creation_id = str(r1.json().get("id") or "").strip()
    if not creation_id:
        return {"status": "failed", "stage": "create", "error": "empty creation_id"}

    # 2. Poll container status until FINISHED (up to 4 minutes)
    last_st: dict[str, Any] = {}
    for _ in range(48):
        st_resp = requests.get(
            f"{graph_base}/{creation_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=20,
        )
        if st_resp.ok:
            last_st = st_resp.json()
            code = str(last_st.get("status_code") or "").upper()
            if code in ("FINISHED", "PUBLISHED"):
                break
            if code in ("ERROR", "EXPIRED"):
                return {"status": "failed", "stage": "poll", "error": last_st}
        time.sleep(5)
    else:
        return {"status": "failed", "stage": "poll_timeout", "last_status": last_st}

    # 3. Optional precision wait right before media_publish (container is already FINISHED!)
    if wait_until_utc is not None:
        now = dt.datetime.now(dt.UTC)
        rem = (wait_until_utc - now).total_seconds()
        if 0.0 < rem <= 900.0:
            time.sleep(rem)

    # 4. Publish Reel
    r2 = requests.post(
        f"{graph_base}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=45,
    )
    if not r2.ok:
        return {"status": "failed", "stage": "publish", "code": r2.status_code, "body": r2.text[:300]}
    return {"status": "published", "media_id": r2.json().get("id"), "creation_id": creation_id}


def publish_instagram_reel_file(
    video_path: Path,
    caption: str,
    *,
    cover_path: Path | None = None,
    wait_until_utc: dt.datetime | None = None,
) -> dict[str, Any]:
    """Publish a local 9:16 MP4 to Instagram Reels via Meta-strict pre-flight + ephemeral GitHub Release HTTPS staging."""
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not ig_user_id or not token:
        return {"status": "skipped", "reason": "IG_USER_ID or IG_ACCESS_TOKEN missing"}

    creds = _github_staging_creds()
    if creds is None:
        return {
            "status": "skipped",
            "reason": "GitHub Release staging unavailable (GITHUB_REPOSITORY/GH_TOKEN/gh missing)",
        }

    upload_mp4, is_temp = _prepare_instagram_mp4(video_path)
    stage_files = [upload_mp4]
    use_cover = cover_path is not None and cover_path.is_file() and cover_path.stat().st_size > 100
    if use_cover and cover_path is not None:
        stage_files.append(cover_path)

    repo, gh_token = creds
    tag = ""
    try:
        tag, urls = _create_github_release_stage(stage_files, repo, gh_token)
        vid_url = urls[upload_mp4.name]
        cov_url = urls.get(cover_path.name) if (use_cover and cover_path is not None) else None
        return publish_instagram_reel(
            vid_url,
            caption,
            cover_url=cov_url,
            wait_until_utc=wait_until_utc,
        )
    except Exception as exc:
        safe_msg = str(exc).replace(token, "[REDACTED]").replace(gh_token, "[REDACTED]")
        return {"status": "failed", "error": safe_msg[:300]}
    finally:
        if tag:
            _cleanup_github_release_stage(tag, repo, gh_token)
        if is_temp:
            with contextlib.suppress(OSError):
                upload_mp4.unlink(missing_ok=True)
