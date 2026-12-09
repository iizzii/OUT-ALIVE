"""Slice 7 bespoke OUT ALIVE sprite sheets into 52 clean RGBA PNG cutouts + dark-stage audit sheet."""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_SHEETS_DIR = REPO_ROOT / "assets" / "raw_sheets"
CUTOUTS_DIR = REPO_ROOT / "assets" / "cutouts"
AUDIT_SHEET_PATH = REPO_ROOT / "output" / "cutouts_audit_sheet.png"
AUDIT_SHEET_V2_PATH = REPO_ROOT / "output" / "cutouts_audit_sheet_v2.png"

SHEET_SPECS_V2: list[tuple[str, int, int, list[str]]] = [
    (
        "sheet_08_p1_actors.png",
        4,
        2,
        [
            "child_walking",
            "child_swimming_guided",
            "adult_civilian_walking",
            "diver_guiding_survivor",
            "worker_walking",
            "worker_sitting_waiting",
            "survivor_on_wheeled_stretcher",
            "gurney_rolling",
        ],
    ),
    (
        "sheet_09_p1_p2_water_air.png",
        4,
        2,
        [
            "survivor_foil_blanket",
            "reunion_hug",
            "passenger_on_wing",
            "swimmer_life_vest",
            "airliner_ditched_floating",
            "life_raft_orange",
            "coast_guard_boat",
            "survivor_huddled_blanket",
        ],
    ),
    (
        "sheet_10_p2_mountain_mine.png",
        4,
        2,
        [
            "climber_injured_sitting",
            "rescue_litter_basket",
            "helicopter_hoist_litter",
            "avalanche_debris",
            "child_in_borewell",
            "capsule_with_miner",
            "winch_truck",
            "rathole_miner_digging",
        ],
    ),
    (
        "sheet_11_p2_p3_base_gear.png",
        4,
        2,
        [
            "rescue_pipe_segment",
            "excavator",
            "mine_cart",
            "floodlight_tower",
            "command_tent",
            "generator_unit",
            "oxygen_tank_rack",
            "rope_coil_guideline",
        ],
    ),
    (
        "sheet_12_p3_p4_sar_disaster.png",
        4,
        2,
        [
            "crowd_waiting",
            "reporter_camera",
            "rescue_dog",
            "collapsed_slab_building",
            "victim_under_slab",
            "firefighter_hose",
            "ladder_rescue",
            "survivor_waving_help",
        ],
    ),
]

INTERIOR_KNOCKOUT_V2_IDS: frozenset[str] = frozenset({
    "gurney_rolling",
    "rescue_litter_basket",
    "helicopter_hoist_litter",
    "capsule_with_miner",
    "winch_truck",
    "floodlight_tower",
    "command_tent",
    "generator_unit",
    "oxygen_tank_rack",
    "ladder_rescue",
    "excavator",
})

SHEET_SPECS: list[tuple[str, int, int, list[str]]] = [
    (
        "sheet_01_humans_core.png",
        4,
        2,
        [
            "worker_crouching",
            "child_trapped",
            "person_reaching_up",
            "victim_pinned",
            "rescuer_standing",
            "miner_crawling",
            "rescuer_rappelling",
            "person_lifting",
        ],
    ),
    (
        "sheet_02_humans_action.png",
        4,
        2,
        [
            "stretcher_team",
            "diver_swimming",
            "rescuer_pulling_rope",
            "firefighter_carrying",
            "person_running",
            "paramedic_kneeling",
            "rescuer_flashlight",
            "rescuer_climbing",
        ],
    ),
    (
        "sheet_03_vehicles_gear.png",
        4,
        2,
        [
            "ambulance",
            "fire_truck",
            "sedan_car",
            "rescue_boat",
            "helicopter",
            "auger_drill",
            "drill_rig_vertical",
            "rescue_tripod",
        ],
    ),
    (
        "sheet_04_props_hazards.png",
        4,
        2,
        [
            "steel_pipe",
            "steel_rebar",
            "crane_hook",
            "rescue_capsule",
            "rock_boulder",
            "rock_debris_pile",
            "collapsed_beam",
            "flame_cluster",
        ],
    ),
    (
        "sheet_05_backdrops.png",
        2,
        2,
        [
            "suburban_houses",
            "tree_fallen",
            "mountain_ridge",
            "city_building",
        ],
    ),
    (
        "sheet_06_specialty_vehicles.png",
        4,
        2,
        [
            "airliner_plane",
            "plane_fuselage_wreck",
            "commuter_ferry",
            "wooden_canoe",
            "airplane_seat_row",
            "water_pump_hose",
            "basecamp_tent",
            "bird_flock",
        ],
    ),
    (
        "sheet_07_wilderness_actors.png",
        4,
        2,
        [
            "mountaineer_iceaxe",
            "hiker_backpack",
            "jackhammer_drill",
            "mine_cage_platform",
            "glacier_crevasse",
            "canyon_walls_slot",
            "jungle_canopy_trees",
            "cargo_ship",
        ],
    ),
]

INTERIOR_KNOCKOUT_IDS: frozenset[str] = frozenset({
    "steel_rebar",
    "rescue_capsule",
    "drill_rig_vertical",
    "rescue_tripod",
    "fire_truck",
    "crane_hook",
    "tree_fallen",
    "rescuer_rappelling",
    "stretcher_team",
    "rescuer_pulling_rope",
    "rescuer_climbing",
    "plane_fuselage_wreck",
    "airplane_seat_row",
    "water_pump_hose",
    "mine_cage_platform",
    "jungle_canopy_trees",
    "cargo_ship",
    "canyon_walls_slot",
})

WIDE_BACKDROP_IDS: frozenset[str] = frozenset({
    "suburban_houses",
    "tree_fallen",
    "mountain_ridge",
    "city_building",
    "glacier_crevasse",
    "canyon_walls_slot",
    "jungle_canopy_trees",
})


def _border_flood_fill_mask(rgb: np.ndarray) -> np.ndarray:
    """4-neighbor border-connected flood-fill across near-white background pixels."""
    h, w, _ = rgb.shape
    r = rgb[:, :, 0].astype(np.int16)
    g = rgb[:, :, 1].astype(np.int16)
    b = rgb[:, :, 2].astype(np.int16)
    chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    is_bg = (r >= 238) & (g >= 238) & (b >= 238) & (chroma <= 16)

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    # Seed all 4 outer edges
    for x in range(w):
        if is_bg[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(1, h - 1):
        if is_bg[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    return visited


def _dilate_1px(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def knockout_cell(cell_img: Image.Image, asset_id: str) -> Image.Image:
    """Apply border flood-fill, optional interior knockout, anti-halo defringing, trim + 8px pad, resize."""
    rgb = np.asarray(cell_img.convert("RGB"), dtype=np.uint8)
    h, w, _ = rgb.shape

    bg_mask = _border_flood_fill_mask(rgb)

    if asset_id in INTERIOR_KNOCKOUT_IDS:
        r = rgb[:, :, 0].astype(np.int16)
        g = rgb[:, :, 1].astype(np.int16)
        b = rgb[:, :, 2].astype(np.int16)
        chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        interior_white = (r >= 245) & (g >= 245) & (b >= 245) & (chroma <= 8)
        bg_mask |= interior_white

    rgba = np.empty((h, w, 4), dtype=np.uint8)
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = np.where(bg_mask, 0, 255).astype(np.uint8)

    # Anti-white-halo defringing on 1-2px boundary adjacent to transparent background
    ring1 = _dilate_1px(bg_mask) & (~bg_mask)
    ring2 = _dilate_1px(ring1 | bg_mask) & (~bg_mask) & (~ring1)
    r_f = rgb[:, :, 0].astype(np.float32)
    g_f = rgb[:, :, 1].astype(np.float32)
    b_f = rgb[:, :, 2].astype(np.float32)
    lum = 0.299 * r_f + 0.587 * g_f + 0.114 * b_f
    chroma_f = np.maximum(np.maximum(r_f, g_f), b_f) - np.minimum(np.minimum(r_f, g_f), b_f)

    # Ring 1: aggressive defringe of white/light-gray anti-aliased fringe pixels
    fringe1 = ring1 & (lum > 180.0) & (chroma_f <= 28.0)
    if np.any(fringe1):
        # Smooth alpha feather: lum=180 -> 190, lum=245 -> 0
        new_a = np.clip((242.0 - lum[fringe1]) * (255.0 / 62.0), 0.0, 200.0).astype(np.uint8)
        rgba[fringe1, 3] = new_a
        # Darken RGB toward dark outline (#141820) so no bright halo shows on dark stage
        rgba[fringe1, 0] = np.clip(r_f[fringe1] * 0.25 + 20.0 * 0.75, 0, 255).astype(np.uint8)
        rgba[fringe1, 1] = np.clip(g_f[fringe1] * 0.25 + 24.0 * 0.75, 0, 255).astype(np.uint8)
        rgba[fringe1, 2] = np.clip(b_f[fringe1] * 0.25 + 32.0 * 0.75, 0, 255).astype(np.uint8)

    # Ring 2: gentle defringe on very bright low-sat pixels
    fringe2 = ring2 & (lum > 210.0) & (chroma_f <= 22.0)
    if np.any(fringe2):
        rgba[fringe2, 3] = np.clip((248.0 - lum[fringe2]) * (255.0 / 45.0), 0.0, 235.0).astype(np.uint8)
        rgba[fringe2, 0] = np.clip(r_f[fringe2] * 0.45 + 20.0 * 0.55, 0, 255).astype(np.uint8)
        rgba[fringe2, 1] = np.clip(g_f[fringe2] * 0.45 + 24.0 * 0.55, 0, 255).astype(np.uint8)
        rgba[fringe2, 2] = np.clip(b_f[fringe2] * 0.45 + 32.0 * 0.55, 0, 255).astype(np.uint8)

    out_im = Image.fromarray(rgba, mode="RGBA")
    bbox = out_im.getbbox()
    if bbox is None:
        raise RuntimeError(f"Empty bbox after knockout for '{asset_id}'")
    cropped = out_im.crop(bbox)

    # Proportional resize if larger than target max dimension
    max_dim = 1024 if asset_id in WIDE_BACKDROP_IDS else 768
    cw, ch = cropped.size
    if max(cw, ch) > max_dim:
        scale = max_dim / float(max(cw, ch))
        cropped = cropped.resize(
            (max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))),
            Image.Resampling.LANCZOS,
        )
        cw, ch = cropped.size

    # Uniform 8px transparent padding (guarantees 100% transparent 1px border perimeter)
    pad = 8
    final = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), (0, 0, 0, 0))
    final.paste(cropped, (pad, pad))
    return final


def build_audit_contact_sheet(asset_ids: list[str], cutouts_dir: Path, out_path: Path) -> None:
    """Composite all 52 sliced PNGs onto a #070A0F dark slate grid with asset_id labels."""
    cols = 8
    rows = (len(asset_ids) + cols - 1) // cols
    cell_w, cell_h = 220, 220
    label_h = 28
    pad = 14
    sheet_w = cols * cell_w + (cols + 1) * pad
    sheet_h = rows * (cell_h + label_h) + (rows + 1) * pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (7, 10, 15))
    draw = ImageDraw.Draw(sheet)

    for idx, aid in enumerate(asset_ids):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + label_h + pad)
        draw.rectangle([x, y, x + cell_w, y + cell_h], fill=(14, 20, 30), outline=(36, 48, 66))

        p = cutouts_dir / f"{aid}.png"
        if p.is_file():
            with Image.open(p) as im:
                spr = im.convert("RGBA")
                spr.thumbnail((cell_w - 16, cell_h - 16), Image.Resampling.LANCZOS)
                px = x + (cell_w - spr.width) // 2
                py = y + (cell_h - spr.height) // 2
                sheet.paste(spr, (px, py), spr)

        draw.text((x + 6, y + cell_h + 6), aid[:26], fill=(245, 166, 35))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


def knockout_cell_v2(cell_img: Image.Image, asset_id: str) -> Image.Image:
    """Preserve native alpha if present (min_alpha==0), else flood-fill white bg; resize to 512px long side + 6px/2px pad."""
    has_native_alpha = False
    if "A" in cell_img.getbands():
        alpha_arr = np.asarray(cell_img.getchannel("A"), dtype=np.uint8)
        has_native_alpha = int(alpha_arr.min()) == 0

    if has_native_alpha:
        arr = np.asarray(cell_img.convert("RGBA"), dtype=np.uint8).copy()
        # Zero out invisible alpha<=15 dust specks so getbbox() crops tightly to visible sprite
        arr[arr[:, :, 3] < 16, 3] = 0
        out_im = Image.fromarray(arr)
    else:
        rgb = np.asarray(cell_img.convert("RGB"), dtype=np.uint8)
        h, w, _ = rgb.shape
        bg_mask = _border_flood_fill_mask(rgb)
        if asset_id in INTERIOR_KNOCKOUT_V2_IDS:
            r = rgb[:, :, 0].astype(np.int16)
            g = rgb[:, :, 1].astype(np.int16)
            b = rgb[:, :, 2].astype(np.int16)
            chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
            bg_mask |= (r >= 246) & (g >= 246) & (b >= 246) & (chroma <= 8)

        rgba = np.empty((h, w, 4), dtype=np.uint8)
        rgba[:, :, :3] = rgb
        rgba[:, :, 3] = np.where(bg_mask, 0, 255).astype(np.uint8)

        ring1 = _dilate_1px(bg_mask) & (~bg_mask)
        r_f = rgb[:, :, 0].astype(np.float32)
        g_f = rgb[:, :, 1].astype(np.float32)
        b_f = rgb[:, :, 2].astype(np.float32)
        lum = 0.299 * r_f + 0.587 * g_f + 0.114 * b_f
        chroma_f = np.maximum(np.maximum(r_f, g_f), b_f) - np.minimum(np.minimum(r_f, g_f), b_f)
        fringe1 = ring1 & (lum > 180.0) & (chroma_f <= 28.0)
        if np.any(fringe1):
            rgba[fringe1, 3] = np.clip((242.0 - lum[fringe1]) * (255.0 / 62.0), 0.0, 200.0).astype(np.uint8)
            rgba[fringe1, 0] = np.clip(r_f[fringe1] * 0.25 + 20.0 * 0.75, 0, 255).astype(np.uint8)
            rgba[fringe1, 1] = np.clip(g_f[fringe1] * 0.25 + 24.0 * 0.75, 0, 255).astype(np.uint8)
            rgba[fringe1, 2] = np.clip(b_f[fringe1] * 0.25 + 32.0 * 0.75, 0, 255).astype(np.uint8)
        out_im = Image.fromarray(rgba)

    bbox = out_im.getbbox()
    if bbox is None:
        raise RuntimeError(f"Empty bbox after alpha check for '{asset_id}'")
    cropped = out_im.crop(bbox)

    # Proportional LANCZOS resize to 512px on the long side
    cw, ch = cropped.size
    long_side = max(cw, ch)
    if long_side != 512:
        scale = 512.0 / float(long_side)
        cropped = cropped.resize(
            (max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))),
            Image.Resampling.LANCZOS,
        )
        cw, ch = cropped.size

    # Exact transparent padding: 6px top/left/right, 2px bottom (clean grounding + 100% transparent 1px border)
    pad_l, pad_r, pad_t, pad_b = 6, 6, 6, 2
    final = Image.new("RGBA", (cw + pad_l + pad_r, ch + pad_t + pad_b), (0, 0, 0, 0))
    final.paste(cropped, (pad_l, pad_t))
    return final


def slice_v2_sheets() -> None:
    """Slice sheets 08-12 (40 new sprites) and write output/cutouts_audit_sheet_v2.png."""
    CUTOUTS_DIR.mkdir(parents=True, exist_ok=True)
    new_ids: list[str] = []
    warnings: list[str] = []

    for filename, cols, rows, names in SHEET_SPECS_V2:
        sheet_path = RAW_SHEETS_DIR / filename
        if not sheet_path.is_file():
            raise FileNotFoundError(f"Missing raw sheet: {sheet_path}")
        with Image.open(sheet_path) as sheet:
            sw, sh = sheet.size
            cell_w = sw / cols
            cell_h = sh / rows
            for idx, aid in enumerate(names):
                r, c = divmod(idx, cols)
                box = (
                    int(round(c * cell_w)),
                    int(round(r * cell_h)),
                    int(round((c + 1) * cell_w)),
                    int(round((r + 1) * cell_h)),
                )
                cell = sheet.crop(box)
                cutout = knockout_cell_v2(cell, aid)
                out_png = CUTOUTS_DIR / f"{aid}.png"
                cutout.save(out_png, format="PNG", optimize=True)
                new_ids.append(aid)

                alpha = np.asarray(cutout.getchannel("A"), dtype=np.uint8)
                t_ratio = float(np.mean(alpha < 16))
                border_ok = (
                    np.all(alpha[0, :] == 0)
                    and np.all(alpha[-1, :] == 0)
                    and np.all(alpha[:, 0] == 0)
                    and np.all(alpha[:, -1] == 0)
                )
                if not (0.10 <= t_ratio <= 0.90) or not border_ok or min(cutout.size) < 64:
                    warnings.append(
                        f"{aid}: size={cutout.size} transparent={t_ratio:.1%} border_ok={border_ok}"
                    )

    build_audit_contact_sheet(new_ids, CUTOUTS_DIR, AUDIT_SHEET_V2_PATH)
    total_mb = sum((CUTOUTS_DIR / f"{aid}.png").stat().st_size for aid in new_ids) / (1024 * 1024)
    print(f"SLICED_V2_OK count={len(new_ids)} new_mb={total_mb:.2f} audit={AUDIT_SHEET_V2_PATH}")
    if warnings:
        print("V2_QA_WARNINGS:")
        for w in warnings:
            print("  -", w)


def main() -> None:
    CUTOUTS_DIR.mkdir(parents=True, exist_ok=True)
    all_ids: list[str] = []
    warnings: list[str] = []

    for filename, cols, rows, names in SHEET_SPECS:
        sheet_path = RAW_SHEETS_DIR / filename
        if not sheet_path.is_file():
            raise FileNotFoundError(f"Missing raw sheet: {sheet_path}")
        with Image.open(sheet_path) as sheet:
            sw, sh = sheet.size
            cell_w = sw / cols
            cell_h = sh / rows
            for idx, aid in enumerate(names):
                r, c = divmod(idx, cols)
                box = (
                    int(round(c * cell_w)),
                    int(round(r * cell_h)),
                    int(round((c + 1) * cell_w)),
                    int(round((r + 1) * cell_h)),
                )
                cell = sheet.crop(box)
                cutout = knockout_cell(cell, aid)
                out_png = CUTOUTS_DIR / f"{aid}.png"
                cutout.save(out_png, format="PNG", optimize=True)
                all_ids.append(aid)

                # Inline QA verification
                alpha = np.asarray(cutout.getchannel("A"), dtype=np.uint8)
                t_ratio = float(np.mean(alpha < 16))
                border_ok = (
                    np.all(alpha[0, :] == 0)
                    and np.all(alpha[-1, :] == 0)
                    and np.all(alpha[:, 0] == 0)
                    and np.all(alpha[:, -1] == 0)
                )
                if not (0.10 <= t_ratio <= 0.92) or not border_ok or min(cutout.size) < 64:
                    warnings.append(
                        f"{aid}: size={cutout.size} transparent={t_ratio:.1%} border_ok={border_ok}"
                    )

    build_audit_contact_sheet(all_ids, CUTOUTS_DIR, AUDIT_SHEET_PATH)
    total_mb = sum((CUTOUTS_DIR / f"{aid}.png").stat().st_size for aid in all_ids) / (1024 * 1024)
    print(f"SLICED_OK count={len(all_ids)} total_mb={total_mb:.2f} audit={AUDIT_SHEET_PATH}")
    if warnings:
        print("QA_WARNINGS:")
        for w in warnings:
            print("  -", w)


if __name__ == "__main__":
    main()
