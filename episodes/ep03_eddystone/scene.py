"""Episode 03: 'The wooden lighthouse the sea erased' (Eddystone Lighthouse, 1698–1703).

Stormy ocean-night miniature diorama with deep cool sea-blue vs warm glowing
lighthouse lantern contrast. Uses real CC0 Kenney pirate ships, rowboats, rocks,
and mini-character via engine/asset_loader.py + 1 custom octagonal wooden lighthouse.
Opening shot: low-angle upward hero reveal from ocean wave level.
"""
import json
import math
import os
import sys

import bmesh
import bpy

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from engine.asset_loader import animate_character, load_asset, make_pbr_material

SLUG = "ep03_eddystone"
TIMELINE_PATH = os.path.join(PROJECT_ROOT, "work", SLUG, "timeline.json")
BLEND_OUT = os.path.join(PROJECT_ROOT, "work", SLUG, "scene.blend")
SFX_CUES_OUT = os.path.join(PROJECT_ROOT, "work", SLUG, "sfx_cues.json")
R = math.radians
MATS = {}


def hex_lin(hc):
    h = hc.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


def make_mat(name, hc, rough=0.72, metal=0.0, em=0.0, em_hc=None, bump=0.0, coat=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    col = hex_lin(hc)
    b.inputs["Base Color"].default_value = col
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs: b.inputs["Coat Weight"].default_value = coat
    if em > 0.0 or em_hc:
        b.inputs["Emission Color"].default_value = hex_lin(em_hc or hc)
        b.inputs["Emission Strength"].default_value = em
    if bump > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        ns = nt.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = 10.0
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])
        nt.links.new(ns.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    MATS[name] = m
    return m


def build_palette():
    MATS.clear()
    make_mat("Sea_Blue", "#24688E", rough=0.28, bump=0.24, coat=0.50)
    make_mat("Sea_Foam", "#D8EEF8", rough=0.55, em=0.24, em_hc="#C8E6F5")
    MATS["Reef_Rock"] = make_pbr_material("Reef_Rock", "rock", uv_scale=0.65, tint_hex="#465260", tint_factor=0.45)
    MATS["Wood_Oak"] = make_pbr_material("Wood_Oak", "wood", uv_scale=0.85, tint_hex="#9C6A42", tint_factor=0.40)
    MATS["Wood_Dark"] = make_pbr_material("Wood_Dark", "wood", uv_scale=0.90, tint_hex="#5A3922", tint_factor=0.55)
    make_mat("Tower_Cream", "#EFE5CE", rough=0.68)
    make_mat("Tower_Red", "#B83F2E", rough=0.64)
    MATS["Iron_Dark"] = make_pbr_material("Iron_Dark", "metal", uv_scale=1.2, tint_hex="#262E38", tint_factor=0.50)
    make_mat("Lantern_Gold", "#FFD666", rough=0.20, em=10.5, em_hc="#FFC444")
    make_mat("Cloud_Storm", "#526782", rough=0.92, em=0.06, em_hc="#6B829E")
    make_mat("HUD_Plate", "#162233", rough=0.55, em=0.22, em_hc="#1A283D")
    make_mat("HUD_Rim", "#F2BE46", rough=0.42, em=0.45, em_hc="#F5C452")
    make_mat("HUD_Text", "#FFFDF4", rough=0.30, em=1.05, em_hc="#FFFBF0")


def new_col(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def make_empty(name, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    o.location, o.rotation_euler = loc, rot
    if parent: o.parent = parent
    col.objects.link(o)
    return o


def make_box(name, sz, mat_n, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None, bevel=0.03, base_z=True, shadow=True):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sz[0]; v.co.y *= sz[1]; v.co.z = (v.co.z + 0.5) * sz[2] if base_z else v.co.z * sz[2]
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); o.location, o.rotation_euler = loc, rot
    me.materials.append(MATS[mat_n])
    if bevel > 0:
        m = o.modifiers.new("Bevel", "BEVEL"); m.width = bevel; m.segments = 3; m.limit_method = "ANGLE"
    o.visible_shadow = shadow
    if parent: o.parent = parent
    col.objects.link(o)
    return o


def make_cyl(name, r1, r2, d, mat_n, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None, segs=8, base_z=True, shadow=True, smooth=False):
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=d)
    if base_z: bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, d * 0.5))
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    if smooth: me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me); o.location, o.rotation_euler = loc, rot
    me.materials.append(MATS[mat_n]); o.visible_shadow = shadow
    if parent: o.parent = parent
    col.objects.link(o)
    return o


def make_sphere(name, r, mat_n, col, loc=(0, 0, 0), scale=(1, 1, 1), parent=None, shadow=True):
    bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=r)
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me); o.location, o.scale = loc, scale
    me.materials.append(MATS[mat_n]); o.visible_shadow = shadow
    if parent: o.parent = parent
    col.objects.link(o)
    return o


def make_text(name, body, mat_n, col, size=0.07, loc=(0, 0, 0), parent=None):
    cv = bpy.data.curves.new(name, "FONT")
    cv.body, cv.size, cv.extrude, cv.bevel_depth = body, size, 0.004, 0.001
    cv.align_x, cv.align_y, cv.space_character = "CENTER", "CENTER", 1.06
    o = bpy.data.objects.new(name, cv); o.location = loc
    o.data.materials.append(MATS[mat_n]); o.visible_shadow = False
    if parent: o.parent = parent
    col.objects.link(o)
    return o


def key(o, path, f, val=None):
    if val is not None: setattr(o, path, val)
    o.keyframe_insert(data_path=path, frame=f)


def pop_in(o, f, dur=7, over=1.16, end_scale=None):
    es = end_scale or tuple(o.scale)
    f = max(2, int(f))
    key(o, "scale", 1, (0.001, 0.001, 0.001))
    key(o, "scale", f - 1, (0.001, 0.001, 0.001))
    key(o, "scale", f + max(2, int(dur * 0.6)), tuple(v * over for v in es))
    key(o, "scale", f + dur, es)


def b_lerp(b, frac): return int(round(b["start_frame"] + (b["end_frame"] - b["start_frame"]) * frac))


def set_vis(col, f0, f1, tot):
    from bpy_extras import anim_utils
    for o in list(col.all_objects):
        if o.type == "CAMERA": continue
        if f0 > 1:
            key(o, "hide_viewport", 1, True); key(o, "hide_render", 1, True)
            key(o, "hide_viewport", f0 - 1, True); key(o, "hide_render", f0 - 1, True)
        key(o, "hide_viewport", f0, False); key(o, "hide_render", f0, False)
        key(o, "hide_viewport", f1, False); key(o, "hide_render", f1, False)
        if f1 < tot:
            key(o, "hide_viewport", f1 + 1, True); key(o, "hide_render", f1 + 1, True)
        ad = o.animation_data
        if ad and ad.action and ad.action_slot:
            cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
            if cb:
                for fc in cb.fcurves:
                    if fc.data_path in ("hide_viewport", "hide_render"):
                        for kp in fc.keyframe_points: kp.interpolation = "CONSTANT"


def cc0(aid, col, loc, rot_z=0.0, h=None, sc=1.0, parent=None, name=None):
    o = load_asset(aid, location=loc, rotation_deg=(0, 0, rot_z), target_height_m=h,
                   scale=sc, collection=col, diorama_roughness=0.72, name=name)
    if parent: o.parent = parent
    return o


def make_cam(name, cam_col, lens=42.0, eye=(0, -10, 4), target=(0, 0, 2), dof=None):
    cd = bpy.data.cameras.new(name)
    cd.lens, cd.sensor_fit, cd.sensor_height, cd.clip_start, cd.clip_end = lens, "VERTICAL", 36.0, 0.05, 300.0
    cam = bpy.data.objects.new(name, cd); cam.location = eye; cam_col.objects.link(cam)
    tgt = make_empty(f"{name}_Target", cam_col, loc=target)
    con = cam.constraints.new("TRACK_TO", name="TrackTarget")
    con.target, con.track_axis, con.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    if dof:
        cd.dof.use_dof = True; cd.dof.focus_object = tgt; cd.dof.aperture_fstop = dof
    return cam, tgt


def attach_hud(cam, col, text, name="HUD"):
    dist = 2.2
    hh = dist * (cam.data.sensor_height * 0.5) / cam.data.lens
    hw = hh * (1080.0 / 1920.0)
    cx, cy = (0.44 - 0.5) * 2.0 * hw, (0.835 - 0.5) * 2.0 * hh
    pw = min(hw * 1.42, 0.12 + len(text) * 0.052)
    root = make_empty(name, col, loc=(cx, cy, -dist), parent=cam)
    make_box(f"{name}_Rim", (pw + 0.026, 0.16, 0.012), "HUD_Rim", col, loc=(0, 0, -0.008), parent=root, bevel=0.004, base_z=False, shadow=False)
    make_box(f"{name}_Plate", (pw, 0.135, 0.014), "HUD_Plate", col, loc=(0, 0, 0), parent=root, bevel=0.004, base_z=False, shadow=False)
    make_text(f"{name}_Txt", text, "HUD_Text", col, size=0.068, loc=(0, -0.005, 0.010), parent=root)
    return root


def build_sea_and_reef(prefix, col, f0, f1, stormy=False):
    """Stylized ocean plane + animated chunky wave bars + CC0 jagged Eddystone reef rocks."""
    make_box(f"{prefix}_Sea", (60, 60, 0.5), "Sea_Blue", col, loc=(0, 0, -0.5), bevel=0.02)
    # Animated stylized foam wave ridges (bobbing gently or dramatically in storm!)
    amp = 0.28 if stormy else 0.10
    for i, (wx, wy, wl) in enumerate([(-4.5, -4.5, 4.5), (3.8, -5.2, 5.0), (-5.2, 4.2, 5.5), (4.8, 3.8, 4.8), (0.0, -7.2, 6.0)]):
        wv = make_box(f"{prefix}_Wave_{i}", (wl, 0.45, 0.22), "Sea_Foam", col, loc=(wx, wy, -0.05), rot=(0, 0, R(i * 18 - 25)), bevel=0.08, shadow=False)
        for k in range(5):
            fr = int(f0 + (f1 - f0) * k / 4)
            dz = amp * math.sin(k * math.pi * 0.9 + i)
            key(wv, "location", fr, (wx + 0.3 * math.cos(k + i), wy, -0.06 + dz))

    # Film-grade Poly Haven CC0 coastal rocks forming realistic rugged Eddystone Reef!
    cc0("polyhaven_models__coast_land_rocks_02_1k", col, loc=(0.0, 0.0, -0.35), rot_z=15, h=2.0, name=f"{prefix}_RockMain")
    cc0("polyhaven_models__boulder_01_1k", col, loc=(-1.95, -0.55, -0.25), rot_z=80, h=1.30, name=f"{prefix}_RockL")
    cc0("polyhaven_models__boulder_01_1k", col, loc=( 1.85,  0.65, -0.30), rot_z=-40, h=1.15, name=f"{prefix}_RockR")

    # Storm clouds overhead
    for i, (cx, cy, cz, sc) in enumerate([(-3.5, 16.0, 8.2, 1.8), (4.2, 18.0, 7.2, 1.5)]):
        cr = make_empty(f"{prefix}_Cld_{i}", col, loc=(cx, cy, cz)); cr.scale = (sc, sc, sc)
        for j, (pl, r) in enumerate([((0, 0, 0), 0.72), ((-0.75, 0, -0.1), 0.52), ((0.75, 0, -0.1), 0.52)]):
            make_sphere(f"{prefix}_Cld_{i}_{j}", r, "Cloud_Storm", col, loc=pl, parent=cr, shadow=False)
        key(cr, "location", f0, (cx, cy, cz)); key(cr, "location", f1, (cx + 2.2, cy, cz))


def build_eddystone_lighthouse(name, col, loc=(0, 0, 1.35), lit=True, parent=None):
    """Custom hero prop: Winstanley's 1698 octagonal wooden lighthouse with warm glowing lantern."""
    rt = make_empty(name, col, loc=loc, parent=parent)
    # Stone-clad base + iron anchor rods sticking into rock
    make_cyl(f"{name}_Base", 1.12, 0.96, 1.15, "Reef_Rock", col, loc=(0, 0, 0.0), parent=rt, segs=8)
    make_cyl(f"{name}_IronBand1", 1.02, 1.00, 0.14, "Iron_Dark", col, loc=(0, 0, 1.08), parent=rt, segs=8)
    # Octagonal timber main shaft with charming vintage red/cream accent bands
    make_cyl(f"{name}_Wood1", 0.92, 0.76, 1.75, "Wood_Oak", col, loc=(0, 0, 1.15), parent=rt, segs=8)
    make_cyl(f"{name}_Trim1", 0.88, 0.88, 0.18, "Tower_Red", col, loc=(0, 0, 2.80), parent=rt, segs=8)
    # Ornate projecting balcony deck + carved posts (Winstanley's signature eccentric wooden gallery!)
    make_cyl(f"{name}_Deck", 1.12, 1.18, 0.22, "Wood_Dark", col, loc=(0, 0, 2.95), parent=rt, segs=8)
    make_cyl(f"{name}_Upper", 0.72, 0.64, 1.10, "Tower_Cream", col, loc=(0, 0, 3.15), parent=rt, segs=8)
    # Glowing warm golden lantern room + real point light (NO light beam per AGENTS.md!)
    make_cyl(f"{name}_Lantern", 0.62, 0.62, 0.85, "Lantern_Gold" if lit else "Tower_Cream", col, loc=(0, 0, 4.22), parent=rt, segs=8, shadow=False)
    for i in range(8):
        a = R(i * 45)
        make_cyl(f"{name}_Mull_{i}", 0.045, 0.045, 0.90, "Iron_Dark", col, loc=(0.64 * math.cos(a), 0.64 * math.sin(a), 4.20), parent=rt, segs=6)
    # Stepped pagoda cupola roof + iron weathervane spire
    make_cyl(f"{name}_Roof", 0.96, 0.12, 0.85, "Tower_Red", col, loc=(0, 0, 5.05), parent=rt, segs=8)
    make_cyl(f"{name}_Spire", 0.05, 0.015, 0.65, "Iron_Dark", col, loc=(0, 0, 5.85), parent=rt, segs=8)
    if lit:
        ld = bpy.data.lights.new(f"{name}_Light", "POINT")
        ld.color = (1.0, 0.78, 0.36); ld.energy = 2600.0; ld.shadow_soft_size = 0.9
        lo = bpy.data.objects.new(f"{name}_Light", ld); lo.location = (0, 0, 4.65); lo.parent = rt
        col.objects.link(lo)
    return rt


def build_all():
    with open(TIMELINE_PATH) as f: tl = json.load(f)
    fps, tot, beats = int(tl["fps"]), int(tl["total_frames"]), tl["beats"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = "EP03_Eddystone"
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = 1080, 1920, fps
    sc.frame_start, sc.frame_end = 1, tot
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.eevee.taa_render_samples = 24
    if hasattr(sc.eevee, "use_raytracing"): sc.eevee.use_raytracing = True
    sc.view_settings.view_transform = "AgX"
    try: sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception: pass
    sc.view_settings.exposure = 0.12

    build_palette()
    cam_col = new_col("Cameras")
    sfx = []

    # ---- BEAT 1: IN-MEDIA-RES STORM HOOK — lighthouse rocking in dark raging seas! (LOOP ANCHOR!) ----
    b1 = beats[0]; f0, f1 = b1["start_frame"], b1["end_frame"]
    c1 = new_col("Set_01_HeroReveal")
    build_sea_and_reef("S1", c1, f0, f1, stormy=True)
    tw1 = build_eddystone_lighthouse("S1_Tower", c1, loc=(0, 0, 1.35), lit=True)
    # Dramatic storm sway on the wooden tower right in the first 2 seconds!
    for k, ang in enumerate([0, 7, -6, 9, -4, 0]):
        fr = int(f0 + (f1 - f0) * k / 5)
        key(tw1, "rotation_euler", fr, (R(ang * 0.7), R(ang), 0))
    eye1_start, tgt1_start = (-5.4, -12.6, 2.6), (0.2, 0.0, 4.3)
    cam1, tgt1 = make_cam("Cam_Beat_01", cam_col, lens=38.0, eye=eye1_start, target=tgt1_start)
    key(cam1, "location", f0, eye1_start); key(cam1, "location", f1, (-3.4, -10.4, 3.6))
    key(tgt1, "location", f0, tgt1_start); key(tgt1, "location", f1, (0.2, 0.0, 4.5))
    lbl1 = attach_hud(cam1, c1, "ENGLAND, 1698", "S1_HUD")
    pop_in(lbl1, f0 + 3, dur=7, over=1.12)
    sfx.append({"sfx": "lid_reveal", "frame": f0 + 1, "gain": 0.62, "pitch": 0.85})
    sfx.append({"sfx": "dusk_swell", "frame": f0 + 2, "gain": 0.52, "pitch": 0.82})
    set_vis(c1, f0, f1, tot)

    # ---- BEAT 2: Winstanley actively working on the rock as wooden tiers pop up ----
    b2 = beats[1]; f0, f1 = b2["start_frame"], b2["end_frame"]
    c2 = new_col("Set_02_BuildOnRock")
    build_sea_and_reef("S2", c2, f0, f1, stormy=False)
    win2 = cc0("kenney_characters__character_male_c", c2, loc=(-1.35, -0.55, 0.95), rot_z=30, h=1.25, name="S2_Winstanley")
    animate_character(win2, mode="cheer", f_start=f0, f_end=f1, seed=22)
    cc0("polyhaven_models__barrel_01_1k", c2, loc=(1.55, -0.75, 0.85), rot_z=20, h=0.75, name="S2_Barrel")
    boat = cc0("kenney_pirate__boat_row_large", c2, loc=(-3.6, -2.6, -0.05), rot_z=38, h=0.85, name="S2_Boat")
    key(boat, "location", f0, (-3.6, -2.6, -0.05)); key(boat, "location", b_lerp(b2, 0.5), (-3.5, -2.5, 0.12)); key(boat, "location", f1, (-3.6, -2.6, -0.05))
    # Staggered pop-up of lighthouse tiers!
    t_root = make_empty("S2_TowerRoot", c2, loc=(0, 0, 1.35))
    tiers = [
        (make_cyl("S2_Base", 1.12, 0.96, 1.15, "Reef_Rock", c2, loc=(0, 0, 0.0), parent=t_root, segs=8), 0.16),
        (make_cyl("S2_Wood", 0.92, 0.76, 1.75, "Wood_Oak", c2, loc=(0, 0, 1.15), parent=t_root, segs=8), 0.34),
        (make_cyl("S2_Deck", 1.12, 1.18, 0.22, "Wood_Dark", c2, loc=(0, 0, 2.90), parent=t_root, segs=8), 0.50),
        (make_cyl("S2_Upper", 0.72, 0.64, 1.10, "Tower_Cream", c2, loc=(0, 0, 3.12), parent=t_root, segs=8), 0.64),
        (make_cyl("S2_Lant", 0.62, 0.62, 0.85, "Lantern_Gold", c2, loc=(0, 0, 4.20), parent=t_root, segs=8, shadow=False), 0.76),
        (make_cyl("S2_Roof", 0.96, 0.12, 0.85, "Tower_Red", c2, loc=(0, 0, 5.05), parent=t_root, segs=8), 0.84),
    ]
    for idx, (o, frac) in enumerate(tiers):
        fr = b_lerp(b2, frac)
        pop_in(o, fr, dur=6, over=1.18)
        sfx.append({"sfx": "wood_pop", "frame": fr, "gain": 0.44, "pitch": 0.88 + idx * 0.10})
    cam2, tgt2 = make_cam("Cam_Beat_02", cam_col, lens=38.0, eye=(-7.8, -11.5, 5.6), target=(0.0, 0.0, 3.0), dof=6.4)
    key(cam2, "location", f0, (-7.8, -11.5, 5.6)); key(cam2, "location", f1, (4.2, -12.2, 6.2))
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.44, "pitch": 1.04})
    set_vis(c2, f0, f1, tot)

    # ---- BEAT 3: Wide open-ocean view — tiny lone rock tower surrounded by endless sea ----
    b3 = beats[2]; f0, f1 = b3["start_frame"], b3["end_frame"]
    c3 = new_col("Set_03_OpenOcean")
    build_sea_and_reef("S3", c3, f0, f1, stormy=False)
    build_eddystone_lighthouse("S3_Tower", c3, loc=(0, 0, 1.35), lit=True)
    cc0("kenney_pirate__ship_wreck", c3, loc=(5.8, 3.4, -0.35), rot_z=-125, h=3.2, name="S3_Wreck")
    cam3, tgt3 = make_cam("Cam_Beat_03", cam_col, lens=36.0, eye=(7.5, -14.5, 10.2), target=(0.4, 0.2, 2.8), dof=7.1)
    key(cam3, "location", f0, (7.5, -14.5, 10.2)); key(cam3, "location", f1, (2.2, -15.5, 11.4))
    lbl3 = attach_hud(cam3, c3, "OPEN-SEA TOWER", "S3_HUD")
    pop_in(lbl3, f0 + 6, dur=7, over=1.10)
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.42, "pitch": 0.96})
    set_vis(c3, f0, f1, tot)

    # ---- BEAT 4: Wooden sailing ship glides safely past the glowing Eddystone lantern ----
    b4 = beats[3]; f0, f1 = b4["start_frame"], b4["end_frame"]
    c4 = new_col("Set_04_SafePassage")
    build_sea_and_reef("S4", c4, f0, f1, stormy=False)
    build_eddystone_lighthouse("S4_Tower", c4, loc=(1.4, 2.2, 1.35), lit=True)
    ship = cc0("kenney_pirate__ship_medium", c4, loc=(-8.5, -3.5, -0.15), rot_z=75, h=4.8, name="S4_Ship")
    key(ship, "location", f0, (-8.5, -3.5, -0.15)); key(ship, "location", f1, (6.5, -2.5, -0.15))
    key(ship, "rotation_euler", f0, (R(-3), R(2), R(75)))
    key(ship, "rotation_euler", b_lerp(b4, 0.5), (R(3), R(-2), R(78)))
    key(ship, "rotation_euler", f1, (R(-2), R(2), R(75)))
    cam4, tgt4 = make_cam("Cam_Beat_04", cam_col, lens=40.0, eye=(-3.5, -13.5, 4.6), target=(0.2, 0.0, 2.8), dof=5.6)
    key(cam4, "location", f0, (-3.5, -13.5, 4.6)); key(cam4, "location", f1, (2.5, -12.8, 4.8))
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.44, "pitch": 1.05})
    sfx.append({"sfx": "car_swoosh", "frame": b_lerp(b4, 0.35), "gain": 0.42, "pitch": 0.80})
    set_vis(c4, f0, f1, tot)

    # ---- BEAT 5: Nov 1703 — Winstanley rows out to the tower as dark storm swells rise ----
    b5 = beats[4]; f0, f1 = b5["start_frame"], b5["end_frame"]
    c5 = new_col("Set_05_Nov1703")
    build_sea_and_reef("S5", c5, f0, f1, stormy=True)
    build_eddystone_lighthouse("S5_Tower", c5, loc=(1.2, 1.6, 1.35), lit=True)
    row = make_empty("S5_RowGroup", c5, loc=(-6.5, -5.2, 0.0))
    cc0("kenney_pirate__boat_row_large", c5, loc=(0, 0, 0), rot_z=42, h=0.95, parent=row, name="S5_Rowboat")
    win5 = cc0("kenney_characters__character_male_c", c5, loc=(0, 0, 0.38), rot_z=42, h=1.15, parent=row, name="S5_WinChar")
    animate_character(win5, mode="row", f_start=f0, f_end=f1, seed=55)
    key(row, "location", f0, (-6.2, -5.0, -0.05)); key(row, "location", f1, (-1.8, -1.6, 0.08))
    for k in range(5):
        fr = int(f0 + (f1 - f0) * k / 4)
        key(row, "rotation_euler", fr, (R(8 * math.sin(k * 1.8)), R(6 * math.cos(k * 1.8)), 0))
    cam5, tgt5 = make_cam("Cam_Beat_05", cam_col, lens=36.0, eye=(-8.8, -13.2, 4.2), target=(-0.4, 0.2, 3.2), dof=5.6)
    key(cam5, "location", f0, (-8.8, -13.2, 4.2)); key(cam5, "location", f1, (-5.2, -11.8, 4.6))
    lbl5 = attach_hud(cam5, c5, "NOVEMBER 1703", "S5_HUD")
    pop_in(lbl5, f0 + 6, dur=7, over=1.10)
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.46, "pitch": 0.88})
    sfx.append({"sfx": "dusk_swell", "frame": f0 + 8, "gain": 0.56, "pitch": 0.78})
    set_vis(c5, f0, f1, tot)

    # ---- BEAT 6: Great Storm sweeps tower away — ONLY twisted iron rods remain on bare rock -> loops to Frame 1! ----
    b6 = beats[5]; f0, f1 = b6["start_frame"], b6["end_frame"]
    c6 = new_col("Set_06_TwistedIron")
    build_sea_and_reef("S6", c6, f0, f1, stormy=True)
    # Tower tilts & snaps away into the dark sea early in Beat 6, leaving ONLY bent iron anchor rods!
    tw = build_eddystone_lighthouse("S6_Tower", c6, loc=(0, 0, 1.35), lit=True)
    f_snap = b_lerp(b6, 0.25)
    key(tw, "rotation_euler", f0, (R(4), R(-3), 0))
    key(tw, "rotation_euler", f_snap, (R(22), R(-16), R(8)))
    key(tw, "rotation_euler", f_snap + 18, (R(88), R(-40), R(25)))
    key(tw, "location", f0, (0, 0, 1.35))
    key(tw, "location", f_snap, (0.3, 0.2, 1.2))
    key(tw, "location", f_snap + 20, (4.5, 5.0, -5.5))
    # Twisted iron anchor rods bolted into the bare Eddystone rock!
    for i, (rx, ry, ang_x, ang_y) in enumerate([(-0.42, -0.25, 34, -22), (0.38, -0.30, -28, 36), (0.05, 0.35, 42, 18), (-0.28, 0.28, -35, -28)]):
        make_cyl(f"S6_IronRod_{i}", 0.06, 0.045, 0.95, "Iron_Dark", c6, loc=(rx, ry, 1.15), rot=(R(ang_x), R(ang_y), R(i * 40)), segs=8)

    cam6, tgt6 = make_cam("Cam_Beat_06", cam_col, lens=38.0, eye=(-3.8, -10.5, 3.8), target=(0.0, 0.0, 2.4))
    key(cam6, "location", f0, (-3.2, -8.5, 3.6))
    key(cam6, "location", f1 - 24, eye1_start)
    key(cam6, "location", f1, eye1_start)
    key(tgt6, "location", f0, (0.0, 0.0, 2.4))
    key(tgt6, "location", f1 - 24, tgt1_start)
    key(tgt6, "location", f1, tgt1_start)
    sfx.append({"sfx": "lid_reveal", "frame": f0 + 4, "gain": 0.88, "pitch": 0.78})
    sfx.append({"sfx": "wire_shimmer", "frame": f_snap + 10, "gain": 0.46, "pitch": 0.75})
    set_vis(c6, f0, f1, tot)

    # Bind marker cameras
    sc.camera = cam1
    sc.timeline_markers.clear()
    for b, cm in zip(beats, [cam1, cam2, cam3, cam4, cam5, cam6]):
        m = sc.timeline_markers.new(f"Beat_{b['index']:02d}", frame=b["start_frame"])
        m.camera = cm

    # Dramatic cool ocean-twilight -> storm night -> exact Frame 1 twilight loop!
    world = bpy.data.worlds.new("OceanWorld"); sc.world = world
    nt = world.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld"); bg = nt.nodes.new("ShaderNodeBackground")
    tc = nt.nodes.new("ShaderNodeTexCoord"); sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    rmp = nt.nodes.new("ShaderNodeValToRGB")
    rmp.color_ramp.elements[0].position, rmp.color_ramp.elements[1].position = 0.0, 0.55
    nt.links.new(tc.outputs["Generated"], sp.inputs["Vector"])
    nt.links.new(sp.outputs["Z"], rmp.inputs["Fac"])
    nt.links.new(rmp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    cb, ct = rmp.color_ramp.elements[0], rmp.color_ramp.elements[1]

    sd = bpy.data.lights.new("Sun_Key", "SUN"); sd.angle = R(6.0)
    sun = bpy.data.objects.new("Sun_Key", sd); sc.collection.objects.link(sun)
    fd = bpy.data.lights.new("Sky_Fill", "SUN"); fd.angle = R(30.0)
    fill = bpy.data.objects.new("Sky_Fill", fd); fill.rotation_euler = (R(52), R(-20), R(-140)); sc.collection.objects.link(fill)

    def kl(fr, sr, srgb, se, frgb, fe, sb, st, bgs):
        key(sun, "rotation_euler", fr, sr); key(sd, "color", fr, srgb); key(sd, "energy", fr, se)
        key(fd, "color", fr, frgb); key(fd, "energy", fr, fe)
        cb.color = hex_lin(sb); cb.keyframe_insert("color", frame=fr)
        ct.color = hex_lin(st); ct.keyframe_insert("color", frame=fr)
        bg.inputs["Strength"].default_value = bgs; bg.inputs["Strength"].keyframe_insert("default_value", frame=fr)

    # Beat 1 opens in dramatic STORM (in-media-res hook!), Cuts to calmer SEA_DAY for 1698–1703 (Beats 2-4),
    # returns to STORM for Beats 5-6 -> seamless loop right back into Beat 1 STORM!
    SEA_DAY = ((R(48), R(10), R(36)), (0.95, 0.94, 0.90), 2.8, (0.58, 0.78, 1.0), 1.05, "#7CA8C8", "#2B4C73", 0.92)
    STORM   = ((R(58), R(14), R(52)), (0.68, 0.80, 1.0),  1.9, (0.44, 0.62, 0.95), 0.95, "#3E5875", "#182740", 0.78)
    kl(1, *STORM); kl(b2["start_frame"] - 1, *STORM)
    kl(b2["start_frame"], *SEA_DAY); kl(b5["start_frame"] - 1, *SEA_DAY)
    kl(b5["start_frame"], *STORM); kl(tot, *STORM)

    os.makedirs(os.path.dirname(BLEND_OUT), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
    with open(SFX_CUES_OUT, "w") as f:
        json.dump({"fps": fps, "total_frames": tot, "cues": sfx}, f, indent=2)
    print(f"EP03_BUILT: {BLEND_OUT} ({len(bpy.data.objects)} objs, {len(sfx)} cues, 1..{tot})")
    return tl


if __name__ == "__main__":
    tl = build_all()
    if "--contact-sheet" in sys.argv:
        sc = bpy.context.scene
        sc.render.resolution_x, sc.render.resolution_y, sc.eevee.taa_render_samples = 540, 960, 20
        cs_dir = os.path.join(PROJECT_ROOT, "work", SLUG, "cs_frames")
        os.makedirs(cs_dir, exist_ok=True)
        for b in tl["beats"]:
            sc.camera = bpy.data.objects[f"Cam_Beat_{b['index']:02d}"]
            sc.frame_set(int(b["mid_frame"]))
            sc.render.filepath = os.path.join(cs_dir, f"beat_{b['index']:02d}_f{b['mid_frame']:04d}.png")
            bpy.ops.render.render(write_still=True)
