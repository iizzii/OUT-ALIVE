#!/usr/bin/env python3
"""OUT-ALIVE Daily Cloud & Local Orchestrator (macos-latest Apple Silicon GPU + Local M4).
Pipeline:
  1. Pick next episode from state/queue.json (or --story / --idea / fresh AI generation)
  2. Synthesize audio-locked voice (Kokoro MLX -> Edge-TTS fallback) + Whisper word-sync -> -14 LUFS MP3
  3. Render 1080x1920 30fps broadcast MP4 (Remotion + Three.js V3.5 Cinema Engine on Metal)
  4. Strict deterministic Per-Shot QA Gate (blocks broken uploads)
  5. Extract best high-sharpness 1080x1920 thumbnail JPEG
  6. Publish to YouTube Shorts + Instagram Reels (with ephemeral GH Release staging)
  7. Update state/queue.json + state/published.json & optional Telegram notification
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
STATE_DIR = ROOT / "state"
QUEUE_FILE = STATE_DIR / "queue.json"
PUBLISHED_FILE = STATE_DIR / "published.json"
OUT_DIR = ROOT / "out"
EPISODE_JSON = ROOT / "src" / "data" / "episode.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

import llm_router
import story_brain
from src.publish.instagram import publish_instagram_reel_file
from src.publish.youtube import publish_youtube_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("publish_today")


def _load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _run(cmd: list[str], cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    log.info("Running: %s", " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(cwd), env=env or os.environ.copy(), check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed (exit {res.returncode}): {' '.join(cmd)}")


def _extract_hero_thumbnail(mp4_path: Path, ep: dict[str, Any], out_jpg: Path) -> Path:
    """Pick the most dramatic mid-climax frame (around 55-68% through the Short) as crisp 1080x1920 cover."""
    fps = float(ep.get("fps", 30) or 30)
    shots = ep.get("shots") or []
    target_sec = 22.0
    if len(shots) >= 4:
        # Prefer dramatic Act 2/3 reveal shot (usually s04-s06, low_angle_loom / twist_snap_zoom)
        pick = next(
            (s for s in shots if s.get("camera") in ("low_angle_loom", "twist_snap_zoom", "two_shot_confrontation")),
            shots[len(shots) // 2],
        )
        target_sec = ((int(pick["start_frame"]) + int(pick["end_frame"])) / 2.0) / fps
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-ss", f"{target_sec:.2f}",
            "-i", str(mp4_path), "-vframes", "1", "-q:v", "2", str(out_jpg),
        ],
        check=True,
    )
    return out_jpg


def _build_publish_metadata(ep: dict[str, Any]) -> dict[str, Any]:
    title = str(ep.get("youtube_title") or ep.get("title") or "In This Town... #shorts").strip()
    if "#shorts" not in title.lower():
        title = f"{title[:91]} #shorts"
    base_desc = str(ep.get("youtube_description") or ep.get("rule_hook") or title).strip()
    tags = [str(t).lstrip("#").strip() for t in (ep.get("youtube_tags") or []) if str(t).strip()]
    for core in ("inthistown", "robloxstory", "scarystories", "shorts", "horror", "storytime"):
        if core not in [t.lower() for t in tags]:
            tags.append(core)

    # YouTube Shorts: 3-4 niche tags + #shorts, channel anthology funnel (no generic "Subscribe!" bait)
    yt_niche = [t for t in tags if t.lower() != "shorts"][:4]
    yt_hashtags = " ".join(f"#{t}" for t in yt_niche) + " #shorts"
    yt_desc = (
        f"{base_desc}\n\n"
        f"Watch the full 'In This Town' 3D horror anthology on the channel.\n\n"
        f"{yt_hashtags}"
    )

    # Instagram Reels: native <=125-char SEO first line + single named-recipient Send CTA + 4 niche tags (zero #shorts, zero bait)
    ig_niche = [t for t in tags if t.lower() != "shorts"][:4]
    ig_hashtags = " ".join(f"#{t}" for t in ig_niche)
    custom_ig = str(ep.get("instagram_caption") or "").strip()
    if custom_ig:
        ig_caption = custom_ig
        if "#" not in ig_caption and ig_hashtags:
            ig_caption = f"{ig_caption}\n\n{ig_hashtags}"
    else:
        town = str(ep.get("town_name") or "this town").strip()
        hook_lead = str(ep.get("rule_hook") or ep.get("title") or title).replace("#shorts", "").replace("#Shorts", "").strip()
        first_line = hook_lead[:122].rstrip()
        ig_caption = (
            f"{first_line}\n\n"
            f"Send this to the friend who would break {town}'s rule on night one.\n\n"
            f"{ig_hashtags}"
        )

    town_name = str(ep.get("town_name") or "this town").strip()
    pinned_comment = str(ep.get("pinned_comment") or "").strip() or (
        f"Which rule in {town_name} would have caught you first — or did you spot the twist before the ending?"
    )
    return {
        "youtube": {
            "title": title[:100],
            "description": yt_desc[:4900],
            "tags": tags[:15],
            "category_id": "24",
            "pinned_comment": pinned_comment,
        },
        "instagram": {
            "caption": ig_caption[:2100],
        },
    }


def _post_youtube_pinned_comment(video_id: str, comment_text: str) -> None:
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not all([cid, csec, rtok, video_id, comment_text]):
        return
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(
            token=None,
            refresh_token=rtok,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=cid,
            client_secret=csec,
        )
        yt = build("youtube", "v3", credentials=creds)
        yt.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": comment_text}},
                }
            },
        ).execute()
        log.info("Posted engagement comment on YouTube video %s", video_id)
    except Exception as exc:
        log.warning("YouTube first-comment skipped: %s", str(exc)[:180])


def _notify_telegram(msg: str) -> None:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            data={"chat_id": chat, "text": msg[:3900], "disable_web_page_preview": "true"},
            timeout=15,
        )
    except Exception as exc:
        log.warning("Telegram notify failed: %s", exc)


def _send_telegram_video(mp4_path: Path, thumb_path: Path | None, caption: str, duration_s: float) -> dict[str, Any]:
    """Send the rendered 9:16 MP4 directly to Telegram (duration-capped <=28 MB preview + streaming curl)."""
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return {"status": "skipped", "reason": "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing"}

    send_path = mp4_path
    temp_copy: Path | None = None
    size_mb = mp4_path.stat().st_size / (1024 * 1024)
    if size_mb > 38.0:
        temp_copy = mp4_path.parent / f"{mp4_path.stem}_tg.mp4"
        dur_safe = max(10.0, float(duration_s or 60.0))
        max_v_kbps = max(900, min(3000, int((28.0 * 8192.0 / dur_safe) - 128.0)))
        log.info(
            "Video is %.2f MB (>38 MB Telegram preview target); compressing <=28 MB (maxrate=%dk)...",
            size_mb,
            max_v_kbps,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(mp4_path),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "24",
                "-maxrate", f"{max_v_kbps}k", "-bufsize", f"{max_v_kbps * 2}k",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
                "-movflags", "+faststart", str(temp_copy),
            ],
            check=True,
        )
        send_path = temp_copy

    try:
        send_mb = send_path.stat().st_size / (1024 * 1024)
        url = f"https://api.telegram.org/bot{tok}/sendVideo"
        log.info("Uploading %.2f MB video to Telegram (%s)...", send_mb, send_path.name)

        curl_bin = shutil.which("curl")
        if curl_bin:
            cmd = [
                curl_bin, "-sS",
                "--retry", "2",
                "--retry-delay", "4",
                "--connect-timeout", "20",
                "--max-time", "240",
                "-X", "POST", url,
                "-F", f"chat_id={chat}",
                "-F", f"caption={caption[:1000]}",
                "-F", "width=1080",
                "-F", "height=1920",
                "-F", f"duration={int(round(duration_s))}",
                "-F", "supports_streaming=true",
                "-F", f"video=@{send_path};type=video/mp4",
            ]
            if thumb_path and thumb_path.exists():
                cmd += ["-F", f"thumbnail=@{thumb_path};type=image/jpeg"]
            last_err = ""
            for attempt in range(1, 3):
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if proc.returncode == 0 and proc.stdout.strip():
                    try:
                        data = json.loads(proc.stdout)
                        if data.get("ok"):
                            mid = (data.get("result") or {}).get("message_id")
                            log.info("Telegram video sent! message_id=%s (%.2f MB)", mid, send_mb)
                            return {"status": "sent", "message_id": mid, "size_mb": round(send_mb, 2)}
                        last_err = proc.stdout[:260]
                        log.error("Telegram sendVideo API error (attempt %d): %s", attempt, last_err)
                        return {"status": "failed", "error": last_err}
                    except json.JSONDecodeError:
                        last_err = f"Non-JSON response: {proc.stdout[:220]}"
                else:
                    last_err = (proc.stderr or proc.stdout)[:260]
                log.warning("Telegram curl upload attempt %d failed: %s", attempt, last_err)
            return {"status": "failed", "error": last_err}

        # Fallback to requests if curl is unavailable
        last_exc: Exception | None = None
        for attempt in range(1, 4):
            try:
                files: dict[str, Any] = {}
                with send_path.open("rb") as vf:
                    files["video"] = (send_path.name, vf, "video/mp4")
                    tf = thumb_path.open("rb") if (thumb_path and thumb_path.exists()) else None
                    try:
                        if tf:
                            files["thumbnail"] = (thumb_path.name, tf, "image/jpeg")
                        resp = requests.post(
                            url,
                            data={
                                "chat_id": chat,
                                "caption": caption[:1000],
                                "width": "1080",
                                "height": "1920",
                                "duration": str(int(round(duration_s))),
                                "supports_streaming": "true",
                            },
                            files=files,
                            timeout=(25, 240),
                        )
                    finally:
                        if tf:
                            tf.close()
                if resp.ok and resp.json().get("ok"):
                    mid = (resp.json().get("result") or {}).get("message_id")
                    log.info("Telegram video sent! message_id=%s (%.2f MB)", mid, send_mb)
                    return {"status": "sent", "message_id": mid, "size_mb": round(send_mb, 2)}
                err = resp.text[:260]
                log.error("Telegram sendVideo failed HTTP %s: %s", resp.status_code, err)
                return {"status": "failed", "code": resp.status_code, "error": err}
            except Exception as exc:
                last_exc = exc
                log.warning("Telegram requests upload attempt %d failed: %s", attempt, exc)
        return {"status": "failed", "error": str(last_exc)}
    finally:
        if temp_copy and temp_copy.exists():
            temp_copy.unlink(missing_ok=True)


def select_or_generate_episode(
    *,
    story_arg: str,
    idea_arg: str,
    fmt_arg: str,
    queue_data: dict[str, Any],
    published_data: dict[str, Any],
) -> tuple[Path, dict[str, Any], bool]:
    """Returns (story_path, episode_dict, consumed_from_queue)."""
    published_titles = {str(e.get("title", "")).lower() for e in published_data.get("episodes", [])}
    published_ids = {str(e.get("id", "")) for e in published_data.get("episodes", [])}

    # 1. Explicit story JSON file provided
    if story_arg:
        sp = Path(story_arg)
        if not sp.is_absolute():
            sp = ROOT / sp
        if not sp.exists():
            raise FileNotFoundError(f"Story file not found: {sp}")
        ep = json.loads(sp.read_text(encoding="utf-8"))
        EPISODE_JSON.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
        return sp, ep, False

    # 2. Explicit custom idea provided -> generate via free multi-provider LLM router
    if idea_arg:
        log.info("Generating new %s episode from custom idea...", fmt_arg)
        res = story_brain.generate_story_ai(idea=idea_arg, fmt=fmt_arg, include_custom_3d=True)
        ep = res["bundle"]["episode"]
        sp = ROOT / "stories" / res["installed"]["saved_story"]
        return sp, ep, False

    # 3. Pop next pending item from state/queue.json
    items = queue_data.get("items") or []
    while items:
        item = items[0]
        if item.get("story_file"):
            sp = ROOT / item["story_file"]
            if sp.exists():
                ep = json.loads(sp.read_text(encoding="utf-8"))
                if ep.get("id") not in published_ids:
                    EPISODE_JSON.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
                    return sp, ep, True
            items.pop(0)
            continue

        idea = str(item.get("idea") or "").strip()
        fmt = str(item.get("format") or fmt_arg or "punchy")
        if idea:
            log.info("Generating queued %s episode: %s", fmt, idea[:90])
            res = story_brain.generate_story_ai(idea=idea, fmt=fmt, include_custom_3d=True)
            ep = res["bundle"]["episode"]
            sp = ROOT / "stories" / res["installed"]["saved_story"]
            return sp, ep, True
        items.pop(0)

    # 4. Queue empty -> invent a completely fresh non-duplicate scary/thriller "In This Town" episode automatically!
    avoid_list = ", ".join(sorted(t for t in published_titles if t)[:20])
    fresh_idea = (
        "Invent a brand-new, chilling, terrifying SCARY HORROR / PSYCHOLOGICAL THRILLER 'In This Town' viral story "
        "featuring a full cast of 4-7 townspeople, wide town crowds, emotional high-stakes tension, supernatural dread "
        "(ghost, giant, entity, or cursed town rule), and an unforgettable twist ending "
        f"(NEVER lighthearted or comedic; do NOT repeat any previous titles: {avoid_list or 'none'})."
    )
    log.info("Queue empty; generating fresh original %s episode...", fmt_arg)
    res = story_brain.generate_story_ai(idea=fresh_idea, fmt=fmt_arg, include_custom_3d=True)
    ep = res["bundle"]["episode"]
    sp = ROOT / "stories" / res["installed"]["saved_story"]
    return sp, ep, False


def main() -> None:
    llm_router.load_studio_env()

    parser = argparse.ArgumentParser(description="OUT-ALIVE Daily Cloud & Local Publish Pipeline")
    parser.add_argument("--story", default="", help="Specific story JSON path (e.g. stories/ep_santa_thief_01.json)")
    parser.add_argument("--idea", default="", help="Custom story prompt to generate & render")
    parser.add_argument("--format", default="punchy", choices=["punchy", "epic"])
    parser.add_argument("--tts", default="kokoro", choices=["kokoro", "edge", "auto"])
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    parser.add_argument("--skip-audio", action="store_true", help="Reuse existing synthesized audio if present")
    parser.add_argument("--skip-render", action="store_true", help="Reuse existing MP4 in out/<id>.mp4 if present")
    parser.add_argument("--prep-only", action="store_true", help="Select/generate episode + synthesize audio, then save out/active_prep.json and exit")
    parser.add_argument("--assemble-shards", default="", help="Directory of shard_*.mp4 chunks to stitch + mux with mastered audio")
    parser.add_argument("--skip-yt", action="store_true")
    parser.add_argument("--skip-ig", action="store_true")
    parser.add_argument("--telegram-video", action="store_true", help="Send rendered MP4 directly to Telegram")
    parser.add_argument("--dry-run", action="store_true", help="Run full build + QA + thumbnail without uploading to YT/IG")
    args = parser.parse_args()

    queue_data = _load_json(QUEUE_FILE, {"version": 1, "items": []})
    published_data = _load_json(PUBLISHED_FILE, {"version": 1, "episodes": []})
    prep_file = OUT_DIR / "active_prep.json"

    if args.assemble_shards and prep_file.exists():
        prep = json.loads(prep_file.read_text(encoding="utf-8"))
        story_path = ROOT / prep["story_file"]
        ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
        consumed_queue = bool(prep.get("consumed_queue", False))
    else:
        story_path, ep, consumed_queue = select_or_generate_episode(
            story_arg=args.story.strip(),
            idea_arg=args.idea.strip(),
            fmt_arg=args.format,
            queue_data=queue_data,
            published_data=published_data,
        )
    ep_id = ep["id"]
    log.info("Active episode: %s — %s (%s)", ep_id, ep.get("title"), story_path.name)

    py = sys.executable
    audio_mp3 = ROOT / "public" / "audio" / f"{ep_id}.mp3"
    out_mp4 = OUT_DIR / f"{ep_id}.mp4"
    qa_json = OUT_DIR / f"{ep_id}_qa.json"
    thumb_jpg = OUT_DIR / f"{ep_id}_thumb.jpg"

    # Step 1: Synthesize Audio-Locked Voice + Whisper Alignment + -14 LUFS Mix
    if (args.skip_audio or args.assemble_shards) and audio_mp3.exists() and ep.get("audio_file") == f"audio/{ep_id}.mp3":
        log.info("Reusing existing audio: %s", audio_mp3)
    else:
        tts_choice = "kokoro" if args.tts == "auto" else args.tts
        _run([py, str(SCRIPTS_DIR / "synthesize_audio.py"), "--episode", str(EPISODE_JSON), "--engine", tts_choice])
        # Sync updated audio-locked frame timings back to stories/<id>.json
        ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
        story_path.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")

    if args.prep_only:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        prep_meta = {
            "id": ep_id,
            "story_file": str(story_path.relative_to(ROOT)),
            "audio_file": str(audio_mp3.relative_to(ROOT)),
            "duration_frames": int(ep.get("duration_frames", 0)),
            "fps": int(ep.get("fps", 30)),
            "consumed_queue": consumed_queue,
        }
        prep_file.write_text(json.dumps(prep_meta, indent=2) + "\n", encoding="utf-8")
        log.info("[PREP COMPLETE] %s", json.dumps(prep_meta))
        return

    # Step 2: Render Broadcast 1080x1920 30fps MP4 (or assemble parallel cloud shards!)
    if args.assemble_shards:
        import re as _re

        shard_dir = Path(args.assemble_shards)
        shards = sorted(
            shard_dir.rglob("shard_*.mp4"),
            key=lambda p: int(_re.search(r"(\d+)", p.stem).group(1)),
        )
        if not shards:
            raise FileNotFoundError(f"No shard_*.mp4 files found in {shard_dir}")
        list_txt = shard_dir / "concat_list.txt"
        list_txt.write_text(
            "".join(f"file '{p.resolve().as_posix()}'\n" for p in shards),
            encoding="utf-8",
        )
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        log.info("Assembling %d parallel cloud shards + audio into %s...", len(shards), out_mp4)
        _run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_txt),
            "-i", str(audio_mp3),
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-color_range", "tv",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-crf", "20", "-maxrate", "4600k", "-bufsize", "9200k", "-preset", "faster", "-r", str(int(ep.get("fps", 30))),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            str(out_mp4),
        ])
    elif args.skip_render and out_mp4.exists() and out_mp4.stat().st_size > 500_000:
        log.info("Reusing existing rendered MP4: %s", out_mp4)
    else:
        _run(["node", str(SCRIPTS_DIR / "render_episode.mjs"), str(EPISODE_JSON), str(out_mp4)])

    # Step 3: Strict Deterministic Per-Shot QA Gate (hard-blocks broken renders!)
    _run([py, str(SCRIPTS_DIR / "qa_gate.py"), str(out_mp4), "--episode", str(EPISODE_JSON), "--json-out", str(qa_json)])
    qa_raw = json.loads(qa_json.read_text(encoding="utf-8"))
    qa_report = qa_raw.get("checks") if isinstance(qa_raw.get("checks"), dict) else qa_raw
    log.info(
        "QA PASSED: %.2fs | %.2f MB | sharpness_min=%.1f",
        float(qa_report.get("video_duration_s", 0)),
        float(qa_report.get("size_mb", 0)),
        float(qa_report.get("sharpness_min", 0)),
    )

    # Step 4: Extract Cover Thumbnail + Build Metadata
    _extract_hero_thumbnail(out_mp4, ep, thumb_jpg)
    meta = _build_publish_metadata(ep)
    (OUT_DIR / f"{ep_id}_publish_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    # Optional: send rendered MP4 directly to Telegram (works in BOTH live & dry-run cloud preview modes!)
    if args.telegram_video:
        runner_lbl = os.environ.get("RUNNER_OS", "Local") + " / " + os.environ.get("REMOTION_GL", "angle")
        tg_cap = (
            f"🎬 OUT-ALIVE Cloud Render: {ep.get('title')}\n"
            f"⏱ {qa_report.get('video_duration_s')}s | {qa_report.get('size_mb')} MB | QA PASS\n"
            f"☁️ Runner: {runner_lbl} (zero local Mac usage)"
        )
        tg_res = _send_telegram_video(
            out_mp4,
            thumb_jpg if thumb_jpg.exists() else None,
            tg_cap,
            float(qa_report.get("video_duration_s", 60)),
        )
        log.info("Telegram video result: %s", json.dumps(tg_res))
        if args.dry_run and tg_res.get("status") != "sent":
            raise RuntimeError(f"Telegram video delivery failed: {tg_res}")

    if args.dry_run:
        log.info("[DRY RUN COMPLETE] Video: %s | Thumb: %s | QA: PASS", out_mp4, thumb_jpg)
        return

    # Step 5: Publish to YouTube Shorts & Instagram Reels
    yt_res: dict[str, Any] = {"status": "skipped", "reason": "--skip-yt"}
    if not args.skip_yt:
        yt_res = publish_youtube_video(
            final_mp4=out_mp4,
            thumb_jpg=thumb_jpg,
            meta=meta["youtube"],
            privacy=args.privacy,
            config={"publishing": {"youtube": {"category_id": meta["youtube"]["category_id"]}}},
        )
        log.info("YouTube result: %s", json.dumps(yt_res))
        if yt_res.get("status") == "uploaded" and yt_res.get("video_id"):
            _post_youtube_pinned_comment(str(yt_res["video_id"]), meta["youtube"]["pinned_comment"])

    ig_res: dict[str, Any] = {"status": "skipped", "reason": "--skip-ig"}
    if not args.skip_ig:
        ig_res = publish_instagram_reel_file(
            video_path=out_mp4,
            caption=meta["instagram"]["caption"],
            cover_path=thumb_jpg if thumb_jpg.exists() else None,
        )
        log.info("Instagram result: %s", json.dumps(ig_res))

    yt_ok = yt_res.get("status") == "uploaded"
    ig_ok = ig_res.get("status") == "published"
    if not yt_ok and not ig_ok:
        _notify_telegram(f"❌ OUT-ALIVE publish failed for {ep_id}\nYT: {yt_res}\nIG: {ig_res}")
        raise RuntimeError(f"Both YouTube and Instagram failed/skipped: YT={yt_res} | IG={ig_res}")

    # Step 6: Update persistent queue & published ledger
    if consumed_queue and queue_data.get("items"):
        queue_data["items"].pop(0)
        _save_json(QUEUE_FILE, queue_data)

    record = {
        "id": ep_id,
        "title": ep.get("title"),
        "town_name": ep.get("town_name"),
        "story_file": str(story_path.relative_to(ROOT)),
        "published_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "duration_s": qa_report.get("video_duration_s"),
        "size_mb": qa_report.get("size_mb"),
        "youtube": yt_res,
        "instagram": ig_res,
    }
    published_data.setdefault("episodes", []).append(record)
    _save_json(PUBLISHED_FILE, published_data)

    yt_link = f"https://youtube.com/shorts/{yt_res['video_id']}" if yt_ok and yt_res.get("video_id") else yt_res.get("status")
    ig_status = f"IG Media {ig_res.get('media_id')}" if ig_ok else ig_res.get("status")
    _notify_telegram(
        f"✅ OUT-ALIVE Published: {ep.get('title')}\n"
        f"⏱ {qa_report.get('video_duration_s')}s | {qa_report.get('size_mb')} MB | QA PASS\n"
        f"▶️ YouTube: {yt_link}\n"
        f"📸 Instagram: {ig_status}"
    )
    log.info("Daily publish complete! YT=%s | IG=%s", yt_link, ig_status)


if __name__ == "__main__":
    main()
