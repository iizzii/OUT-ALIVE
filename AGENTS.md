# Project: Weird True Stories

Vertical 3D Shorts about strange but true stories from our world.
Style: stylized miniature diorama, made in Blender.

## Machine
- MacBook, Apple Silicon M4, 16 GB RAM
- Blender 5.3.1: /Applications/Blender.app/Contents/MacOS/Blender
- Keep this project at a short path (~/weird-world). The speech tools can
  fail on very long paths.

## How to work with me
- I am not a Blender expert. Explain briefly, in plain words.
- Work on one stage at a time. Stop at every "STOP" and wait for my reply.
- Never say something works unless you ran it and saw the result.
- If a tool or step fails, tell me. Do not silently swap in something else.
- Ask before installing or changing anything outside this folder.
- Never upload or publish anything without my clear "yes".
- Never open, print or commit anything in secrets/.

## Blender 5.x rules
- EEVEE's engine name is BLENDER_EEVEE (never BLENDER_EEVEE_NEXT).
- action.fcurves no longer exists. Use keyframe_insert. If you must edit
  curves, use the channelbag API in bpy_extras.anim_utils.
- scene.eevee.use_gtao no longer exists.
- Set image_settings.media_type before file_format.
- New materials already have nodes.
- If unsure about an API, check it in the installed Blender before using it.
  The blender-core skill has a 4.x to 5.3 migration reference.
- Headless scripts are the source of truth. MCP is for looking and small
  tests. Any fix made through MCP must be written back into the script.
- If Metal is unavailable inside your sandbox, ask my permission to run the
  Blender or MLX command outside it.

## Video rules (single source of truth)
- 1080x1920, 30 fps, 25 to 45 seconds
- 5 to 8 beats, 70 to 110 words, at most 20 words per beat
- Hook (first beat) at most 8 words. Last sentence at most 5 words.
- Keep text and main subjects out of the top 10%, bottom 22% and right 15%.

## Truth rules
- Every factual claim needs 2 sources from different website domains, saved
  in facts.md. This includes single words such as "secret" or "wooden".
- Open each source and confirm it says what we claim.
- No invented dates, numbers, quotes, actors or events.
- If sources disagree or a claim is weak, leave it out and tell me.
- Visual simplifications are fine. Do not present invented details as fact.

## Look rules
- Chunky bevelled shapes, warm and cool contrast, clear silhouettes.
- Never default grey. One clear subject per shot.
- Avoid light beams, smoke, fire, water spray and realistic humans.
- No real logos and no likeness of real people.

## Keep context small
- Run commands quietly. Show only the last lines when something fails.
- Look at one contact sheet, not individual frames.
- Do not open binary files.

## Pre-made 3D assets
- Never open `assets/catalog.json` directly (it is large). Always query it via `python scripts/find_asset.py <keywords>`.
- Reuse CC0 models from `assets/packs/` for buildings, roads, trees, vehicles, furniture, food, and simple characters. Only write `custom_props.py` for 1–2 story-specific hero props or animations.
