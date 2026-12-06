#!/usr/bin/env python3
"""Generate missing pixel-locked 1080x810 expression/viseme sprites for all studio mascots using Gemini image edit."""

from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path

from PIL import Image

ANCHORS_ROOT = Path(__file__).resolve().parents[1] / "assets" / "news_anchor"
MASCOTS = {
    "owl": ("Cyber Owl", "beak"),
    "ocean": ("Sea Turtle", "mouth"),
    "chimp": ("Chimpanzee", "mouth/jaw"),
    "axolotl": ("Axolotl", "mouth"),
    "elephant": ("Elephant", "mouth beneath the trunk between the tusks (NEVER put a mouth on the trunk tip or trunk shaft)"),
}

EXPRESSION_PROMPTS = {
    "slight_open": "Edit ONLY the {mouth} so it is slightly parted in a small natural speaking opening. Keep eyes, brows, glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
    "open_mid": "Edit ONLY the {mouth} so it is moderately open mid-sentence while speaking clearly. Keep eyes, brows, glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
    "open_wide": "Edit ONLY the {mouth} so it is opened wide on an emphatic vowel while speaking. Keep eyes, brows, glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
    "narrow_o": "Edit ONLY the {mouth} so it is rounded into a narrow 'O/U' speaking shape. Keep eyes, brows, glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
    "blink": "Edit ONLY the eyes so both eyes are cleanly closed in a natural mid-blink, with the {mouth} firmly closed. Keep brows, glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
    "serious": "Edit ONLY the eyes and brows to give a stern, focused, furrowed-brow serious news-anchor expression, with the {mouth} firmly closed. Keep glasses, head position, outfit, desk, lighting, and studio background 100% pixel-identical to the input image.",
}

MODELS = [
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-2.0-flash-exp-image-generation",
]


def _extract_image_bytes(resp: object) -> bytes | None:
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is not None:
                data = getattr(inline, "data", None)
                if isinstance(data, (bytes, bytearray)) and len(data) > 1000:
                    return bytes(data)
    return None


def main() -> int:
    from google import genai
    from google.genai import types

    keys = [
        (name, val.strip())
        for name in ("GEMINI_API_KEY", "GEMINI_API_KEY1", "GEMINI_API_KEY2")
        if (val := os.environ.get(name, "").strip())
    ]
    if not keys:
        print("ERROR: No GEMINI_API_KEY* found in environment.", file=sys.stderr)
        return 1

    clients = [(name, genai.Client(api_key=val)) for name, val in keys]
    force = "--force" in sys.argv
    generated = 0
    failed = 0

    for mascot, (label, mouth_desc) in MASCOTS.items():
        mdir = ANCHORS_ROOT / mascot
        base_path = mdir / "closed.jpg"
        if not base_path.exists():
            print(f"[skip] {mascot}: missing {base_path}")
            continue
        base_img = Image.open(base_path).convert("RGB")

        for expr, tmpl in EXPRESSION_PROMPTS.items():
            out_path = mdir / f"{expr}.jpg"
            if out_path.exists() and not force:
                print(f"[exists] {mascot}/{expr}.jpg")
                continue

            prompt = (
                f"Photorealistic broadcast anchor sprite edit for {label}. "
                + tmpl.format(mouth=mouth_desc)
                + " Maintain exact 4:3 aspect ratio and framing."
            )
            raw_bytes: bytes | None = None
            for model in MODELS:
                for key_name, client in clients:
                    try:
                        resp = client.models.generate_content(
                            model=model,
                            contents=[prompt, base_img],
                            config=types.GenerateContentConfig(
                                response_modalities=["IMAGE", "TEXT"],
                            ),
                        )
                        raw_bytes = _extract_image_bytes(resp)
                        if raw_bytes:
                            print(f"[ok] {mascot}/{expr}.jpg via {model} ({key_name})")
                            break
                    except Exception as exc:
                        print(f"[warn] {mascot}/{expr} via {model} ({key_name}): {str(exc)[:140]}")
                        time.sleep(2.0)
                if raw_bytes:
                    break

            if not raw_bytes:
                print(f"[fail] {mascot}/{expr}.jpg")
                failed += 1
                continue

            with Image.open(io.BytesIO(raw_bytes)) as im:
                norm = im.convert("RGB").resize((1080, 810), Image.Resampling.LANCZOS)
                norm.save(out_path, format="JPEG", quality=90, optimize=True)
            generated += 1
            time.sleep(2.5)

    print(f"Summary: generated={generated}, failed={failed}")
    return 0 if failed == 0 or generated > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
