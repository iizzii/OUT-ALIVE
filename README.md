# Weird True Stories (`OUT-ALIVE`)

Vertical 3D Shorts about strange true stories — stylized miniature dioramas built in Blender 5.3.1 (EEVEE), voiced locally with Kokoro (`mlx-audio`) + Whisper word timings, plus YouTube & Instagram publishing modules in `src/publish/`.

## Quick setup on a new machine

1. Install **Blender 5.3.1**, **ffmpeg**, and **uv**.
2. Set up Python environment:
   ```zsh
   uv venv --python 3.12 --seed
   uv pip install -r requirements.txt
   ```
3. Download the CC0 3D asset library (Kenney, KayKit, Poly Haven HDRIs & 3D models, AmbientCG PBR textures — ~150 MB, gitignored):
   ```zsh
   .venv/bin/python scripts/fetch_assets.py
   .venv/bin/python scripts/index_assets.py
   ```
4. Search assets without opening `assets/catalog.json`:
   ```zsh
   .venv/bin/python scripts/find_asset.py train
   ```
5. Build a scene & render a preview Reel:
   ```zsh
   /Applications/Blender.app/Contents/MacOS/Blender -b -P episodes/pilot_boeing/scene.py -- --contact-sheet
   .venv/bin/python scripts/render_preview.py pilot_boeing
   ```

## Kept publishing modules
- `src/publish/youtube.py` — YouTube Data API v3 upload
- `src/publish/instagram.py` — Instagram Reels publish
- `.github/workflows/token-health.yml` — OAuth token health check
