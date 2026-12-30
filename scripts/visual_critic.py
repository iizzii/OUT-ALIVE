#!/usr/bin/env python3
"""Multimodal Vision Art Director Critic for OUT-ALIVE Shorts.
Extracts all shot keyframes from a rendered MP4 + viral YouTube Shorts reference strip
and gets an objective shot-by-shot visual critique + publish-readiness score from Gemini Vision.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import requests

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
sys.path.insert(0, str(SCRIPTS_DIR))
import llm_router

REF_VIDEOS = ["bSHxLyxosN4", "erl_V_OMVUs", "1qFpTYEB_bw"]


def build_shot_strips(mp4_path: Path, ep_path: Path) -> tuple[list[Path], list[str]]:
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    fps = float(ep.get("fps", 30) or 30)
    shots = ep.get("shots") or []
    tmp_dir = ROOT / "tmp" / "critic_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for old in tmp_dir.glob("*.jpg"):
        old.unlink()

    labels: list[str] = []
    frame_paths: list[Path] = []
    for i, s in enumerate(shots):
        mid_t = ((int(s["start_frame"]) + int(s["end_frame"])) / 2.0) / fps
        fp = tmp_dir / f"s{i+1:02d}.jpg"
        labels.append(f"{s['id']} ({s['set']}/{s.get('custom_arena') or '-'}, {s['camera']}): {s['text']}")
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-ss", f"{mid_t:.2f}", "-i", str(mp4_path),
                "-vframes", "1", "-vf", "scale=378:672", "-q:v", "2", str(fp),
            ],
            check=True,
        )
        frame_paths.append(fp)

    strips: list[Path] = []
    chunk_size = 6
    for idx in range(0, len(frame_paths), chunk_size):
        chunk = list(frame_paths[idx : idx + chunk_size])
        while len(chunk) < 6:
            pad = tmp_dir / f"pad_{idx}_{len(chunk)}.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=378x672:d=0.1", "-vframes", "1", str(pad)],
                check=True,
            )
            chunk.append(pad)
        out_jpg = ROOT / "tmp" / f"critic_part_{len(strips)+1}.jpg"
        ins = sum([["-i", str(p)] for p in chunk], [])
        fc = "[0:v][1:v][2:v]hstack=inputs=3[r0];[3:v][4:v][5:v]hstack=inputs=3[r1];[r0][r1]vstack=inputs=2[out]"
        subprocess.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[out]", "-q:v", "2", str(out_jpg)], check=True)
        strips.append(out_jpg)
    return strips, labels


def build_ref_strip(out_jpg: Path) -> Path | None:
    tmp_dir = ROOT / "tmp" / "critic_refs"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    imgs: list[Path] = []
    for vid in REF_VIDEOS:
        p = tmp_dir / f"{vid}.jpg"
        if not p.exists():
            try:
                urllib.request.urlretrieve(f"https://i.ytimg.com/vi/{vid}/hq2.jpg", p)
            except Exception:
                continue
        if p.exists() and p.stat().st_size > 2000:
            imgs.append(p)
    if not imgs:
        return None
    inputs = sum([["-i", str(p)] for p in imgs], [])
    fc = "".join(f"[{i}:v]scale=320:240:force_original_aspect_ratio=decrease,pad=320:240:(ow-iw)/2:(oh-ih)/2[v{i}];" for i in range(len(imgs)))
    fc += "".join(f"[v{i}]" for i in range(len(imgs))) + f"hstack=inputs={len(imgs)}[out]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc, "-map", "[out]", "-q:v", "3", str(out_jpg)], check=True)
    return out_jpg


def critique_strips(strips: list[Path], ref_jpg: Path | None, shot_labels: list[str]) -> str:
    llm_router.load_studio_env()
    api_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
        or os.getenv("G_API_KEY", "").strip()
    )
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found for Vision Critique.")

    parts: list[dict] = []
    if ref_jpg and ref_jpg.exists():
        parts.append({"text": "REFERENCE IMAGE (DO NOT NUMBER THESE AS SHOTS — 3 viral YouTube Shorts thumbnails for quality benchmarking only):"})
        parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(ref_jpg.read_bytes()).decode("ascii"),
            }
        })

    for si, sp in enumerate(strips):
        start_i = si * 6
        names = [f"s{start_i + k + 1:02d}" for k in range(6) if start_i + k < len(shot_labels)]
        parts.append({
            "text": f"OUR RENDERED SHOTS PART {si+1} (Top row L->R: {', '.join(names[:3])}; Bottom row L->R: {', '.join(names[3:])}):"
        })
        parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": base64.b64encode(sp.read_bytes()).decode("ascii"),
            }
        })

    parts.append({
        "text": (
            "You are an objective, honest senior 3D Art Director & YouTube Shorts Producer.\n"
            "Compare OUR RENDERED SHOTS against the REFERENCE IMAGE.\n"
            "Do NOT exaggerate or invent flaws, and do NOT ignore real flaws.\n"
            "1. For EACH shot (1 concise line per shot): state the caption text visible, what looks GOOD, and any REMAINING concrete visual defect (or NONE if clean).\n"
            "2. Give an HONEST PUBLISH-READINESS SCORE (1.0 - 10.0) for posting on YouTube Shorts / Instagram Reels today.\n"
            "3. List ONLY the remaining real visual flaws (if any) blocking an 8.5+/10 publish score."
        )
    })

    models = ["gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-flash-latest", "gemini-2.5-flash-lite"]
    last_err = ""
    for m in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        try:
            resp = requests.post(
                url,
                json={"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.15, "maxOutputTokens": 4096}},
                timeout=45,
            )
            if resp.status_code == 200:
                data = resp.json()
                print(f"[Vision Critic Model: {m}]\n")
                return data["candidates"][0]["content"]["parts"][0]["text"]
            last_err = f"{m} HTTP {resp.status_code}: {resp.text[:180]}"
        except requests.RequestException as exc:
            last_err = f"{m} err: {exc}"
    raise RuntimeError(f"All Gemini Vision models failed: {last_err}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mp4", default="out/ep_santa_thief_01.mp4", nargs="?")
    parser.add_argument("--episode", default="src/data/episode.json")
    args = parser.parse_args()

    ref = ROOT / "tmp" / "critic_ref_strip.jpg"
    strips, labels = build_shot_strips(Path(args.mp4).resolve(), Path(args.episode).resolve())
    ref_out = build_ref_strip(ref)
    print(critique_strips(strips, ref_out, labels))


if __name__ == "__main__":
    main()
