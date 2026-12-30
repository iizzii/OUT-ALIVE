#!/usr/bin/env python3
"""OUT-ALIVE Dark Thriller 3D Video Studio Portal Server (http://127.0.0.1:8766)."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import llm_router
import story_brain

STUDIO_HTML = ROOT / "studio" / "index.html"
EPISODE_JSON = ROOT / "src" / "data" / "episode.json"
STORIES_DIR = ROOT / "stories"
OUT_DIR = ROOT / "out"
TMP_DIR = ROOT / "tmp"
THREE_MODULE = ROOT / "node_modules" / "three" / "build" / "three.module.js"
VENV_PY = ROOT / ".venv" / "bin" / "python"
PYTHON_BIN = str(VENV_PY) if VENV_PY.exists() else sys.executable

STORIES_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

# Seed Story Vault with current active episode if vault is empty
if EPISODE_JSON.exists() and not any(STORIES_DIR.glob("*.json")):
    try:
        ep0 = json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
        (STORIES_DIR / f"{ep0.get('id', 'pilot')}.json").write_text(
            json.dumps(ep0, indent=2) + "\n", encoding="utf-8"
        )
    except Exception:
        pass

_LOCK = threading.Lock()
_PROC: subprocess.Popen[str] | None = None
_JOB: dict[str, Any] = {
    "running": False,
    "stage": "Idle",
    "progress": 0,
    "episode_id": None,
    "mode": None,
    "logs": [],
    "error": None,
    "output_mp4": None,
    "qa_passed": None,
    "started_at": None,
}


def _log(line: str) -> None:
    ts = time.strftime("%H:%M:%S")
    with _LOCK:
        _JOB["logs"].append(f"[{ts}] {line}")
        if len(_JOB["logs"]) > 500:
            _JOB["logs"] = _JOB["logs"][-500:]


def _set_job(**kwargs: Any) -> None:
    with _LOCK:
        _JOB.update(kwargs)


def _disk_free_gb() -> float:
    try:
        usage = shutil.disk_usage(ROOT)
        return round(usage.free / (1024**3), 2)
    except Exception:
        return 0.0


def _list_stories() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in sorted(STORIES_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            shots = d.get("shots") or []
            wc = sum(len(str(s.get("text", "")).split()) for s in shots)
            items.append({
                "filename": p.name,
                "id": d.get("id", p.stem),
                "title": d.get("title", p.stem),
                "town_name": d.get("town_name", ""),
                "format": d.get("format", "punchy"),
                "mood": d.get("mood", "sodium_fog_night"),
                "shots_count": len(shots),
                "word_count": wc,
                "duration_s": round(int(d.get("duration_frames", 0) or 0) / max(1, int(d.get("fps", 30) or 30)), 1),
                "mtime": int(p.stat().st_mtime),
            })
        except Exception:
            continue
    return items


def _list_renders() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in sorted(OUT_DIR.glob("*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True):
        qa_path = OUT_DIR / f"{p.stem}_qa.json"
        qa_info = None
        if qa_path.exists():
            try:
                qa_info = json.loads(qa_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        items.append({
            "filename": p.name,
            "url": f"/out/{p.name}",
            "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
            "mtime": int(p.stat().st_mtime),
            "qa_passed": qa_info.get("passed") if qa_info else None,
            "qa_checks": qa_info.get("checks") if qa_info else None,
            "qa_errors": qa_info.get("errors") if qa_info else [],
        })
    return items


def _stream_cmd(cmd: list[str], label: str, progress_base: int, progress_span: int) -> None:
    global _PROC
    _log(f"▶ {label}")
    env = os.environ.copy()
    env["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{env.get('PATH', '')}"
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
        start_new_session=True,
    )
    with _LOCK:
        _PROC = proc

    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.rstrip()
        if not line:
            continue
        _log(line)
        m = re.search(r"\[Render\]\s+(\d+)%", line)
        if m:
            pct = int(m.group(1))
            _set_job(progress=min(98, progress_base + int(progress_span * pct / 100)))

    rc = proc.wait()
    with _LOCK:
        _PROC = None
    if rc != 0:
        raise RuntimeError(f"{label} failed (exit code {rc})")


def _run_render_worker(mode: str, tts_engine: str, skip_audio: bool) -> None:
    try:
        ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
        ep_id = str(ep.get("id", "episode"))
        out_mp4 = OUT_DIR / f"{ep_id}.mp4"
        qa_json = OUT_DIR / f"{ep_id}_qa.json"
        _set_job(
            running=True,
            stage="Starting",
            progress=4,
            episode_id=ep_id,
            mode=mode,
            error=None,
            output_mp4=None,
            qa_passed=None,
            started_at=time.time(),
            logs=[],
        )

        if not skip_audio or mode == "audio_only":
            _set_job(stage=f"Synthesizing Voice ({tts_engine}) + Whisper Sync", progress=10)
            _stream_cmd(
                [PYTHON_BIN, "scripts/synthesize_audio.py", "--episode", "src/data/episode.json", "--engine", tts_engine],
                f"Audio + Whisper Sync ({tts_engine})",
                10,
                22,
            )
            # Mirror updated word-locked episode back into Story Vault
            try:
                updated_ep = EPISODE_JSON.read_text(encoding="utf-8")
                (STORIES_DIR / f"{ep_id}.json").write_text(updated_ep, encoding="utf-8")
            except Exception:
                pass

        if mode == "audio_only":
            _set_job(running=False, stage="Audio Ready", progress=100)
            return

        if mode == "qa_sheet":
            _set_job(stage="Rendering 9-Shot QA Sheet", progress=45)
            _stream_cmd(["node", "scripts/render_qa_sheet.mjs"], "9-Shot QA Contact Sheet", 45, 50)
            _set_job(running=False, stage="QA Sheet Ready", progress=100)
            return

        _set_job(stage="Rendering 9-Shot Preview Sheet", progress=34)
        _stream_cmd(["node", "scripts/render_qa_sheet.mjs"], "9-Shot QA Sheet", 34, 14)

        _set_job(stage="Rendering 1080x1920 MP4 (Apple Metal)", progress=48)
        _stream_cmd(
            ["node", "scripts/render_episode.mjs", "src/data/episode.json", str(out_mp4)],
            f"Remotion 3D Render → {out_mp4.name}",
            48,
            42,
        )

        _set_job(stage="Running Per-Shot QA Gate", progress=92)
        _stream_cmd(
            [PYTHON_BIN, "scripts/qa_gate.py", str(out_mp4), "--episode", "src/data/episode.json", "--json-out", str(qa_json)],
            "Deterministic Per-Shot QA Gate",
            92,
            8,
        )

        _set_job(
            running=False,
            stage="Complete — QA PASS",
            progress=100,
            output_mp4=out_mp4.name,
            qa_passed=True,
        )
        _log(f"DONE: {out_mp4.name} passed all QA checks.")
    except Exception as exc:
        _log(f"ERROR: {exc}")
        _set_job(running=False, stage="Failed", error=str(exc), qa_passed=False)


def _start_render_job(mode: str = "full", tts_engine: str = "kokoro", skip_audio: bool = False) -> None:
    with _LOCK:
        if _JOB["running"]:
            raise RuntimeError("A render job is already running. Stop it first.")
    t = threading.Thread(target=_run_render_worker, args=(mode, tts_engine, skip_audio), daemon=True)
    t.start()


def _stop_job() -> bool:
    global _PROC
    with _LOCK:
        proc = _PROC
    if proc is not None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        _log("Job stopped by user.")
        _set_job(running=False, stage="Stopped", error="Cancelled by user")
        return True
    return False


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        return  # Keep terminal clean

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8") or "{}")

    def _serve_file(self, path: Path, content_type: str | None = None) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        size = path.stat().st_size
        ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            parts = rng.replace("bytes=", "").split("-")
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if len(parts) > 1 and parts[1] else size - 1
            end = min(end, size - 1)
            length = max(0, end - start + 1)
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            with path.open("rb") as f:
                f.seek(start)
                self.wfile.write(f.read(length))
            return

        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path in {"/", "/index.html"}:
                self._serve_file(STUDIO_HTML, "text/html; charset=utf-8")
                return
            if path == "/vendor/three.module.js":
                self._serve_file(THREE_MODULE, "application/javascript; charset=utf-8")
                return
            if path.startswith("/out/"):
                fname = Path(unquote(path[5:])).name
                self._serve_file(OUT_DIR / fname)
                return
            if path.startswith("/tmp/"):
                fname = Path(unquote(path[5:])).name
                self._serve_file(TMP_DIR / fname)
                return
            if path == "/api/state":
                active_ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8")) if EPISODE_JSON.exists() else None
                providers = [f"{p.name} ({p.models[0]})" for p in llm_router.get_configured_providers()]
                with _LOCK:
                    job_snap = dict(_JOB)
                    job_snap["logs"] = list(_JOB["logs"][-120:])
                self._send_json({
                    "active_episode": active_ep,
                    "stories": _list_stories(),
                    "renders": _list_renders(),
                    "qa_sheet_exists": (OUT_DIR / "qa_contact_sheet.png").exists(),
                    "qa_sheet_mtime": int((OUT_DIR / "qa_contact_sheet.png").stat().st_mtime) if (OUT_DIR / "qa_contact_sheet.png").exists() else 0,
                    "custom_arenas": story_brain.load_custom_arenas().get("arenas", {}),
                    "custom_assets": story_brain.load_custom_assets().get("assets", {}),
                    "enums": story_brain.ENUMS,
                    "set_anchors": story_brain.SET_ANCHORS,
                    "viral_seeds": story_brain.VIRAL_IDEA_SEEDS,
                    "providers": providers,
                    "disk_free_gb": _disk_free_gb(),
                    "job": job_snap,
                })
                return
            if path == "/api/llm/test":
                self._send_json({"results": llm_router.test_providers()})
                return
            if path == "/api/bundle/master-prompt":
                idea = (qs.get("idea") or [""])[0]
                fmt = (qs.get("format") or ["punchy"])[0]
                self._send_json({"prompt": story_brain.build_master_bundle_prompt(idea=idea, fmt=fmt)})
                return

            self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc), "trace": traceback.format_exc()[-500:]}, status=500)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            body = self._read_json()

            if path == "/api/bundle/validate":
                bundle = story_brain.parse_and_validate_bundle(str(body.get("raw", "")))
                self._send_json({"ok": True, "bundle": bundle})
                return

            if path == "/api/bundle/run":
                bundle = story_brain.parse_and_validate_bundle(str(body.get("raw", "")))
                installed = story_brain.install_bundle(bundle)
                started = False
                if body.get("render_now") and bundle.get("episode"):
                    _start_render_job(
                        mode=str(body.get("mode", "full")),
                        tts_engine=str(body.get("tts_engine", "kokoro")),
                        skip_audio=False,
                    )
                    started = True
                self._send_json({"ok": True, "installed": installed, "summary": bundle["summary"], "render_started": started})
                return

            if path == "/api/story/generate":
                idea = str(body.get("idea") or "").strip()
                fmt = str(body.get("format") or "punchy")
                include_3d = bool(body.get("include_custom_3d", True))
                res = story_brain.generate_story_ai(idea=idea, fmt=fmt, include_custom_3d=include_3d)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/story/remake":
                ep = body.get("episode") or json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
                suggestions = str(body.get("suggestions") or "").strip()
                if not suggestions:
                    raise ValueError("Enter remake instructions first.")
                res = story_brain.remake_episode_ai(ep, suggestions)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/story/save":
                ep = story_brain.normalize_episode(body.get("episode") or {})
                STORIES_DIR.mkdir(parents=True, exist_ok=True)
                (STORIES_DIR / f"{ep['id']}.json").write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
                EPISODE_JSON.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
                self._send_json({"ok": True, "episode": ep})
                return

            if path == "/api/story/load":
                fname = Path(str(body.get("filename") or "")).name
                p = STORIES_DIR / fname
                if not p.exists():
                    raise FileNotFoundError(f"Story not found: {fname}")
                ep = story_brain.normalize_episode(json.loads(p.read_text(encoding="utf-8")))
                EPISODE_JSON.write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
                self._send_json({"ok": True, "episode": ep})
                return

            if path == "/api/story/delete":
                fname = Path(str(body.get("filename") or "")).name
                p = STORIES_DIR / fname
                if p.exists():
                    p.unlink()
                self._send_json({"ok": True})
                return

            if path == "/api/tts/audition":
                text = str(body.get("text") or "In this town, never answer your name after midnight.").strip()
                role = str(body.get("role") or "narrator")
                engine = str(body.get("engine") or "kokoro")
                out_wav = TMP_DIR / "tts_audition.wav"
                import soundfile as sf
                import synthesize_audio

                synth = synthesize_audio.VoiceSynthesizer(engine=engine)
                clip, sr = synth.synth_line(text, role)
                sf.write(out_wav, clip, sr)
                self._send_json({"ok": True, "url": f"/tmp/tts_audition.wav?t={int(time.time()*1000)}", "engine": synth.active})
                return

            if path == "/api/assets/forge":
                name = str(body.get("name") or "").strip()
                desc = str(body.get("description") or "").strip()
                if not name or not desc:
                    raise ValueError("Provide both an asset name and description.")
                res = story_brain.forge_asset_ai(name, desc)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/assets/save":
                raw = body.get("asset") or {}
                aid = story_brain.slugify_id(str(raw.get("id") or raw.get("name") or "prop"), prefix="custom_")
                asset = {
                    "id": aid,
                    "name": str(raw.get("name") or aid),
                    "description": str(raw.get("description") or ""),
                    "category": str(raw.get("category") or "prop"),
                    "height": float(raw.get("height", 1.5) or 1.5),
                    "focusY": float(raw.get("focusY", 1.0) or 1.0),
                    "code": str(raw.get("code") or ""),
                }
                if not asset["code"].strip():
                    raise ValueError("Three.js asset code cannot be empty.")
                reg = story_brain.load_custom_assets()
                reg.setdefault("assets", {})[aid] = asset
                story_brain.save_custom_assets(reg)
                self._send_json({"ok": True, "asset": asset})
                return

            if path == "/api/assets/delete":
                aid = str(body.get("id") or "")
                reg = story_brain.load_custom_assets()
                reg.get("assets", {}).pop(aid, None)
                story_brain.save_custom_assets(reg)
                self._send_json({"ok": True})
                return

            if path == "/api/arenas/forge":
                name = str(body.get("name") or "").strip()
                desc = str(body.get("description") or "").strip()
                if not name or not desc:
                    raise ValueError("Provide both an arena name and description.")
                res = story_brain.forge_arena_ai(
                    name, desc, bool(body.get("is_indoor", False)), str(body.get("mood") or "sodium_fog_night")
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/arenas/save":
                raw = body.get("arena") or {}
                aid = story_brain.slugify_id(str(raw.get("id") or raw.get("name") or "arena"), prefix="arena_")
                arena = {
                    "id": aid,
                    "name": str(raw.get("name") or aid),
                    "description": str(raw.get("description") or ""),
                    "mood": str(raw.get("mood") or "sodium_fog_night"),
                    "ground_color": str(raw.get("ground_color") or "#1f2633"),
                    "is_indoor": bool(raw.get("is_indoor", False)),
                    "anchors": raw.get("anchors") if isinstance(raw.get("anchors"), dict) else {"center": [0, 0, 0.4], "left": [-1.8, 0, 0.4], "right": [1.8, 0, 0.4]},
                    "code": str(raw.get("code") or ""),
                }
                if not arena["code"].strip():
                    raise ValueError("Three.js arena code cannot be empty.")
                reg = story_brain.load_custom_arenas()
                reg.setdefault("arenas", {})[aid] = arena
                story_brain.save_custom_arenas(reg)
                self._send_json({"ok": True, "arena": arena})
                return

            if path == "/api/arenas/delete":
                aid = str(body.get("id") or "")
                reg = story_brain.load_custom_arenas()
                reg.get("arenas", {}).pop(aid, None)
                story_brain.save_custom_arenas(reg)
                self._send_json({"ok": True})
                return

            if path == "/api/render/start":
                _start_render_job(
                    mode=str(body.get("mode", "full")),
                    tts_engine=str(body.get("tts_engine", "kokoro")),
                    skip_audio=bool(body.get("skip_audio", False)),
                )
                self._send_json({"ok": True})
                return

            if path == "/api/job/stop":
                self._send_json({"ok": True, "stopped": _stop_job()})
                return

            if path == "/api/open-finder":
                fname = Path(str(body.get("filename") or "")).name
                target = OUT_DIR / fname
                if target.exists():
                    subprocess.Popen(["open", "-R", str(target)])
                self._send_json({"ok": True})
                return

            if path == "/api/publish/queue":
                ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8"))
                ep_id = str(ep.get("id") or "episode")
                story_rel = f"stories/{ep_id}.json"
                (ROOT / story_rel).write_text(json.dumps(ep, indent=2) + "\n", encoding="utf-8")
                q_path = ROOT / "state" / "queue.json"
                q_path.parent.mkdir(parents=True, exist_ok=True)
                q_data = json.loads(q_path.read_text(encoding="utf-8")) if q_path.exists() else {"version": 1, "items": []}
                items = [it for it in (q_data.get("items") or []) if it.get("story_file") != story_rel]
                items.insert(0, {"story_file": story_rel, "format": ep.get("format", "punchy"), "note": ep.get("title", ep_id)})
                q_data["items"] = items
                q_path.write_text(json.dumps(q_data, indent=2) + "\n", encoding="utf-8")
                self._send_json({"ok": True, "queued": story_rel, "queue_len": len(items)})
                return

            if path == "/api/publish/cloud":
                ep = json.loads(EPISODE_JSON.read_text(encoding="utf-8")) if EPISODE_JSON.exists() else {}
                story_rel = f"stories/{ep['id']}.json" if ep.get("id") else ""
                dry_run = "true" if body.get("dry_run") else "false"
                privacy = str(body.get("privacy") or "public")
                cmd = [
                    "gh", "workflow", "run", "daily-publish.yml",
                    "-f", f"privacy={privacy}",
                    "-f", f"dry_run={dry_run}",
                ]
                if story_rel and (ROOT / story_rel).exists():
                    cmd.extend(["-f", f"story_file={story_rel}"])
                res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False, timeout=25)
                if res.returncode != 0:
                    raise RuntimeError((res.stderr or res.stdout or "gh workflow run failed").strip()[:240])
                self._send_json({"ok": True, "message": "Triggered GitHub macos-latest Daily Publish workflow!"})
                return

            self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)


def main() -> None:
    port = int(os.getenv("OUTALIVE_PORT", "8766"))
    server = ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    print(f"OUT-ALIVE 3D Storytelling Studio running at http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down OUT-ALIVE Studio...")
        _stop_job()
        server.server_close()


if __name__ == "__main__":
    main()
