"""Reusable fast preview renderer + SFX mixer + kinetic Pillow caption muxer.

Usage:
    python scripts/render_preview.py <slug>
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


def build_contact_sheet(slug, tl):
    Wcs, Hcs, HDR, PAD = 540, 960, 44, 12
    beats = tl["beats"]
    cols = 3
    rows = (len(beats) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * Wcs + (cols + 1) * PAD, rows * (Hcs + HDR) + (rows + 1) * PAD), (18, 22, 28))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
    except Exception:
        font = ImageFont.load_default()
    for i, b in enumerate(beats):
        r, c = divmod(i, cols)
        x0, y0 = PAD + c * (Wcs + PAD), PAD + r * (Hcs + HDR + PAD)
        p = ROOT / "work" / slug / "cs_frames" / f"beat_{b['index']:02d}_f{b['mid_frame']:04d}.png"
        im = Image.open(p).convert("RGB")
        if im.size != (Wcs, Hcs):
            im = im.resize((Wcs, Hcs), Image.LANCZOS)
        draw.rectangle([x0, y0, x0 + Wcs, y0 + HDR], fill=(28, 36, 48))
        draw.text((x0 + 14, y0 + 10), f"Beat {b['index']}  |  f{b['mid_frame']}  ({b['start_sec']:.1f}-{b['end_sec']:.1f}s)",
                  fill=(245, 240, 225), font=font)
        sheet.paste(im, (x0, y0 + HDR))
    out = ROOT / "review" / slug / "contact_sheet.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print("CONTACT_SHEET_OK:", out.relative_to(ROOT))


def mix_audio(slug, tl):
    FPS = int(tl["fps"])
    voice, sr = sf.read(ROOT / "work" / slug / "narration.wav", dtype="float32")
    if voice.ndim > 1:
        voice = voice.mean(axis=1)
    sfx_bed = np.zeros_like(voice)
    cues_path = ROOT / "work" / slug / "sfx_cues.json"
    cues = json.loads(cues_path.read_text())["cues"] if cues_path.exists() else []
    cache = {}
    for cue in cues:
        name = cue["sfx"]
        if name not in cache:
            p = ROOT / "assets" / "sfx" / f"{name}.wav"
            if not p.exists():
                continue
            a, s = sf.read(p, dtype="float32")
            if a.ndim > 1:
                a = a.mean(axis=1)
            if s != sr:
                n = int(round(len(a) * sr / s))
                a = np.interp(np.linspace(0, 1, n, endpoint=False), np.linspace(0, 1, len(a), endpoint=False), a).astype(np.float32)
            cache[name] = a
        a = cache[name]
        pitch = float(cue.get("pitch", 1.0))
        if abs(pitch - 1.0) > 0.01:
            n = max(64, int(round(len(a) / pitch)))
            a = np.interp(np.linspace(0, 1, n, endpoint=False), np.linspace(0, 1, len(a), endpoint=False), a).astype(np.float32)
        start_s = int(round(((int(cue["frame"]) - 1) / FPS) * sr))
        if start_s < 0 or start_s >= len(sfx_bed):
            continue
        end_s = min(len(sfx_bed), start_s + len(a))
        sfx_bed[start_s:end_s] += a[:end_s - start_s] * float(cue.get("gain", 0.45))

    mix = voice * 0.92 + sfx_bed * 0.36
    peak = float(np.max(np.abs(mix)) + 1e-8)
    if peak > 0.95:
        mix = mix / peak * 0.95
    out_wav = ROOT / "work" / slug / "preview_mix.wav"
    sf.write(out_wav, mix, sr)
    print(f"AUDIO_MIX_OK: {out_wav.relative_to(ROOT)} ({len(cues)} SFX cues)")
    return out_wav


def render_and_mux(slug, tl, mix_wav):
    FPS = int(tl["fps"])
    TOTAL = int(tl["total_frames"])
    W, H = 360, 640
    frames_dir = ROOT / "work" / slug / "preview_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    blend = ROOT / "work" / slug / "scene.blend"

    expr = (
        "import bpy, os, time; "
        "sc = bpy.context.scene; "
        "sc.render.resolution_x, sc.render.resolution_y = 360, 640; "
        "sc.render.resolution_percentage = 100; "
        "sc.eevee.taa_render_samples = 6; "
        "sc.render.image_settings.media_type = 'IMAGE'; "
        "sc.render.image_settings.file_format = 'PNG'; "
        "sc.render.image_settings.compression = 15; "
        f"sc.render.filepath = {repr(str(frames_dir / 'f_'))}; "
        "t0 = time.time(); bpy.ops.render.render(animation=True); "
        "print(f'RENDER_OK: {sc.frame_end} frames in {time.time()-t0:.1f}s')"
    )
    proc = subprocess.run([BLENDER, "-b", str(blend), "--python-expr", expr], capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr[-1500:], file=sys.stderr)
        sys.exit(proc.returncode)
    for ln in proc.stdout.splitlines()[-5:]:
        print(ln)

    # Kinetic Shorts captions (strictly inside safe zone [0.05..0.85, 0.10..0.78])
    chunks = []
    for b in tl["beats"]:
        cur = []
        for w in b["words"]:
            cur.append(w)
            ends = w["word"][-1] in ".?!,;"
            if len(cur) >= 3 or (ends and len(cur) >= 2) or (w["word"].endswith(("?", "!", ".")) and len(cur) >= 1):
                chunks.append(cur)
                cur = []
        if cur:
            if len(cur) == 1 and chunks and chunks[-1][-1]["word"][-1] not in ".?!":
                chunks[-1].extend(cur)
            else:
                chunks.append(cur)

    frame_cap = {}
    for ch in chunks:
        for fr in range(ch[0]["start_frame"], min(TOTAL, ch[-1]["end_frame"]) + 1):
            act, age = 0, 0
            for wi, w in enumerate(ch):
                if fr >= w["start_frame"]:
                    act, age = wi, fr - w["start_frame"]
            frame_cap[fr] = (ch, act, min(age, 4))

    font_path = next((fp for fp in (
        "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ) if os.path.exists(fp)), None)
    f_norm = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
    f_pops = [ImageFont.truetype(font_path, sz) if font_path else f_norm for sz in (33, 35, 32, 31, 31)]

    ov_cache = {}
    def get_overlay(ch, act, age):
        key = (ch[0]["start_frame"], act, age)
        if key in ov_cache:
            return ov_cache[key]
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ov)
        f_act = f_pops[min(age, len(f_pops) - 1)]
        words = [w["word"].upper() for w in ch]
        max_w = int(W * 0.74)
        space_w = draw.textlength(" ", font=f_norm) + 2
        lines, cur_l, cur_w = [], [], 0.0
        for wi, wd in enumerate(words):
            fn = f_act if wi == act else f_norm
            ww = draw.textlength(wd, font=fn)
            add = ww if not cur_l else space_w + ww
            if cur_l and cur_w + add > max_w:
                lines.append(cur_l); cur_l, cur_w = [(wi, wd, ww, fn)], ww
            else:
                cur_l.append((wi, wd, ww, fn)); cur_w += add
        if cur_l:
            lines.append(cur_l)
        line_h = 38
        cx, cy = int(W * 0.44), int(H * 0.715)
        y0 = cy - len(lines) * line_h / 2.0
        for li, ln in enumerate(lines):
            lw = sum(it[2] for it in ln) + space_w * (len(ln) - 1)
            x = max(W * 0.05, min(cx - lw / 2.0, W * 0.85 - lw))
            y_base = y0 + li * line_h
            for wi, wd, ww, fn in ln:
                y_off = -4 if wi == act else 0
                col = (255, 218, 68, 255) if wi == act else (255, 254, 248, 255)
                draw.text((x + 2, y_base + y_off + 3), wd, font=fn, fill=(0, 0, 0, 210), stroke_width=4, stroke_fill=(0, 0, 0, 210))
                draw.text((x, y_base + y_off), wd, font=fn, fill=col, stroke_width=3, stroke_fill=(14, 18, 26, 255))
                x += ww + space_w
        ov_cache[key] = ov
        return ov

    out_mp4 = ROOT / "review" / slug / "preview.mp4"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(mix_wav),
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-shortest", str(out_mp4),
    ]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in range(1, TOTAL + 1):
        im = Image.open(frames_dir / f"f_{fr:04d}.png").convert("RGBA")
        if fr in frame_cap:
            ch, act, age = frame_cap[fr]
            im.alpha_composite(get_overlay(ch, act, age))
        ff.stdin.write(im.convert("RGB").tobytes())
    ff.stdin.close()
    assert ff.wait() == 0, "ffmpeg failed"
    shutil.rmtree(frames_dir, ignore_errors=True)
    print("PREVIEW_MP4_OK:", out_mp4.relative_to(ROOT))


def main():
    slug = sys.argv[1]
    only_cs = "--contact-sheet-only" in sys.argv
    tl = json.loads((ROOT / "work" / slug / "timeline.json").read_text())
    build_contact_sheet(slug, tl)
    if not only_cs:
        mix_wav = mix_audio(slug, tl)
        render_and_mux(slug, tl, mix_wav)


if __name__ == "__main__":
    main()
