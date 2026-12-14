"""Episode 02: 'The train crash 40,000 people watched' (Crash at Crush, Texas — 1896).

Warm vintage Texas plains miniature diorama built with real CC0 Kenney trains,
tracks, suburban buildings, nature trees, and mini-characters via engine/asset_loader.py.
Opening shot: low track-level locomotive charge (completely distinct from pilot_boeing).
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

SLUG = "ep02_crash_at_crush"
TIMELINE_PATH = os.path.join(PROJECT_ROOT, "work", SLUG, "timeline.json")
BLEND_OUT = os.path.join(PROJECT_ROOT, "work", SLUG, "scene.blend")
SFX_CUES_OUT = os.path.join(PROJECT_ROOT, "work", SLUG, "sfx_cues.json")
R = math.radians
MATS = {}


def hex_lin(hc):
    h = hc.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


def make_mat(name, hc, rough=0.75, metal=0.0, em=0.0, em_hc=None, bump=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    col = hex_lin(hc)
    b.inputs["Base Color"].default_value = col
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if em > 0.0 or em_hc:
        b.inputs["Emission Color"].default_value = hex_lin(em_hc or hc)
        b.inputs["Emission Strength"].default_value = em
    if bump > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        ns = nt.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = 14.0
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])
        nt.links.new(ns.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    MATS[name] = m
    return m


def build_palette():
    MATS.clear()
    MATS["Texas_Dirt"] = make_pbr_material("Texas_Dirt", "dirt", uv_scale=0.18, tint_hex="#C99252", tint_factor=0.52)
    MATS["Texas_Hill"] = make_pbr_material("Texas_Hill", "dirt", uv_scale=0.14, tint_hex="#B0743E", tint_factor=0.60)
    MATS["Gravel_Bed"] = make_pbr_material("Gravel_Bed", "rock", uv_scale=0.35, tint_hex="#6E6052", tint_factor=0.50)
    make_mat("Wood_Tent", "#E8D5B2", rough=0.78)
    make_mat("Tent_Red", "#C84632", rough=0.72)
    make_mat("Tent_Blue", "#3A5F8A", rough=0.72)
    make_mat("Headlight_Glow", "#FFE082", rough=0.20, em=10.0, em_hc="#FFD058")
    make_mat("Shock_Ring", "#FFD058", rough=0.35, em=4.2, em_hc="#FFB838")
    MATS["Bolt_Metal"] = make_pbr_material("Bolt_Metal", "metal", uv_scale=1.5, tint_hex="#3B424C", tint_factor=0.45)
    make_mat("Cloud_Warm", "#FFF4DF", rough=0.92, em=0.18, em_hc="#FFE4BA")
    make_mat("HUD_Plate", "#231B16", rough=0.55, em=0.22, em_hc="#2B211A")
    make_mat("HUD_Rim", "#F0B642", rough=0.42, em=0.45, em_hc="#F5BC48")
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


def make_cyl(name, r1, r2, d, mat_n, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None, segs=24, base_z=True, shadow=True):
    bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=d)
    if base_z: bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, d * 0.5))
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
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


def make_torus_ring(name, maj_r, min_r, mat_n, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    bm = bmesh.new()
    segs, rsegs = 32, 12
    verts = []
    for i in range(segs):
        a = 2 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(rsegs):
            b = 2 * math.pi * j / rsegs
            rr = maj_r + min_r * math.cos(b)
            ring.append(bm.verts.new((rr * ca, rr * sa, min_r * math.sin(b))))
        verts.append(ring)
    for i in range(segs):
        ni = (i + 1) % segs
        for j in range(rsegs):
            nj = (j + 1) % rsegs
            bm.faces.new((verts[i][j], verts[ni][j], verts[ni][nj], verts[i][nj]))
    me = bpy.data.meshes.new(name); bm.normal_update(); bm.to_mesh(me); bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me); o.location, o.rotation_euler = loc, rot
    me.materials.append(MATS[mat_n]); o.visible_shadow = False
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


def pop_in(o, f, dur=7, over=1.18, end_scale=None):
    es = end_scale or tuple(o.scale)
    f = max(2, int(f))
    key(o, "scale", 1, (0.001, 0.001, 0.001))
    key(o, "scale", f - 1, (0.001, 0.001, 0.001))
    key(o, "scale", f + max(2, int(dur * 0.6)), tuple(v * over for v in es))
    key(o, "scale", f + dur, es)


def b_lerp(b, frac): return int(round(b["start_frame"] + (b["end_frame"] - b["start_frame"]) * frac))


def w_frame(b, kw, fb=0.35):
    for w in b.get("words", []):
        if kw.lower() in w["word"].lower(): return int(w["start_frame"])
    return b_lerp(b, fb)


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


def make_cam(name, cam_col, lens=42.0, eye=(0, -10, 4), target=(0, 0, 1), dof=None):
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


def add_plains(prefix, col, f0, f1):
    make_box(f"{prefix}_Ground", (46, 46, 0.5), "Texas_Dirt", col, loc=(0, 0, -0.5), bevel=0.02)
    make_box(f"{prefix}_Bed", (38, 2.0, 0.12), "Gravel_Bed", col, loc=(0, 0, 0.0), bevel=0.02)
    for x in range(-16, 17, 2):
        cc0("kenney_trains__track_detailed", col, loc=(x, 0, 0.10), rot_z=90, h=0.24, name=f"{prefix}_Trk_{x}")
    # Rolling golden Texas hills on both sides
    for i, (hx, hy, rx, ry, rz) in enumerate([(-8, 12, 8, 5, 3.2), (7, 13, 9, 5, 3.6), (-10, -13, 8, 5, 2.8), (9, -12, 8, 5, 3.0)]):
        make_sphere(f"{prefix}_Hill_{i}", 1.0, "Texas_Hill", col, loc=(hx, hy, -0.6), scale=(rx, ry, rz), shadow=False)
    # Warm golden drifting clouds
    for i, (cx, cy, cz, sc) in enumerate([(-4, 18, 7.5, 1.5), (5, 20, 6.2, 1.3)]):
        cr = make_empty(f"{prefix}_Cld_{i}", col, loc=(cx, cy, cz)); cr.scale = (sc, sc, sc)
        for j, (pl, r) in enumerate([((0, 0, 0), 0.7), ((-0.7, 0, -0.1), 0.5), ((0.7, 0, -0.1), 0.5)]):
            make_sphere(f"{prefix}_Cld_{i}_{j}", r, "Cloud_Warm", col, loc=pl, parent=cr, shadow=False)
        key(cr, "location", f0, (cx, cy, cz)); key(cr, "location", f1, (cx + 1.8, cy, cz))


def add_circus_tent(name, col, loc, mat_top="Tent_Red", sc=1.0, parent=None):
    rt = make_empty(name, col, loc=loc, parent=parent); rt.scale = (sc, sc, sc)
    make_cyl(f"{name}_Wall", 1.15, 1.15, 0.85, "Wood_Tent", col, loc=(0, 0, 0), parent=rt, segs=12)
    make_cyl(f"{name}_Roof", 1.28, 0.08, 0.95, mat_top, col, loc=(0, 0, 0.82), parent=rt, segs=12)
    return rt


def add_headlight_and_chug(loco_root, col, f0, f1, side_x=1.35):
    """Add warm glowing brass headlamp + subtle rhythmic steam-engine chug vibration."""
    make_sphere(f"{loco_root.name}_Lamp", 0.22, "Headlight_Glow", col, loc=(side_x, 0, 1.38), parent=loco_root, shadow=False)
    ld = bpy.data.lights.new(f"{loco_root.name}_Light", "POINT")
    ld.color = (1.0, 0.80, 0.42); ld.energy = 850.0; ld.shadow_soft_size = 0.4
    lo = bpy.data.objects.new(f"{loco_root.name}_Light", ld); lo.location = (side_x * 1.25, 0, 1.42); lo.parent = loco_root
    col.objects.link(lo)
    # Subtle heavy chug vibration on child locomotive mesh
    for fr in range(f0, f1 + 1, 4):
        dz = 0.035 if ((fr - f0) // 4) % 2 == 0 else 0.0
        key(loco_root, "location", fr, (loco_root.location.x, loco_root.location.y, dz))


def build_all():
    with open(TIMELINE_PATH) as f: tl = json.load(f)
    fps, tot, beats = int(tl["fps"]), int(tl["total_frames"]), tl["beats"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = "EP02_CrashAtCrush"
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
    sc.view_settings.exposure = 0.05

    build_palette()
    cam_col = new_col("Cameras")
    sfx = []

    # ---- BEAT 1: IN-MEDIA-RES HOOK — inches before two glowing steam locomotives collide! (LOOP ANCHOR!) ----
    b1 = beats[0]; f0, f1 = b1["start_frame"], b1["end_frame"]
    c1 = new_col("Set_01_TrackCharge")
    add_plains("S1", c1, f0, f1)
    # Two rival locomotives inches apart in dramatic slow-mo tension before impact!
    t1L = make_empty("S1_TrainL", c1, loc=(-3.4, 0, 0.24))
    l1L = cc0("kenney_trains__train_locomotive_a", c1, loc=(0, 0, 0), rot_z=90, h=2.1, parent=t1L, name="S1_LocoL")
    cc0("kenney_trains__train_carriage_box", c1, loc=(-3.3, 0, 0), rot_z=90, h=1.8, parent=t1L, name="S1_CarL")
    add_headlight_and_chug(l1L, c1, f0, f1, side_x=1.25)

    t1R = make_empty("S1_TrainR", c1, loc=( 3.4, 0, 0.24))
    l1R = cc0("kenney_trains__train_locomotive_c", c1, loc=(0, 0, 0), rot_z=-90, h=2.1, parent=t1R, name="S1_LocoR")
    cc0("kenney_trains__train_carriage_coal", c1, loc=(3.3, 0, 0), rot_z=-90, h=1.8, parent=t1R, name="S1_CarR")
    add_headlight_and_chug(l1R, c1, f0, f1, side_x=-1.25)

    key(t1L, "location", f0, (-3.6, 0, 0.24)); key(t1L, "location", f1, (-1.65, 0, 0.24))
    key(t1R, "location", f0, ( 3.6, 0, 0.24)); key(t1R, "location", f1, ( 1.65, 0, 0.24))

    for i, (cx, cy) in enumerate([(-2.8, 3.0), (0.0, 3.4), (2.8, 3.1), (-1.8, -3.5), (2.2, -3.6)]):
        ch = cc0(f"kenney_characters__character_male_{chr(97 + i % 5)}", c1, loc=(cx, cy, 0), rot_z=180 if cy > 0 else 0, h=1.35, name=f"S1_Spec_{i}")
        animate_character(ch, mode="cheer", f_start=f0, f_end=f1, seed=10 + i)

    eye1_start, tgt1_start = (-0.6, -9.8, 2.3), (0.0, 0.0, 1.15)
    cam1, tgt1 = make_cam("Cam_Beat_01", cam_col, lens=44.0, eye=eye1_start, target=tgt1_start)
    key(cam1, "location", f0, eye1_start); key(cam1, "location", f1, (0.4, -7.2, 1.85))
    key(tgt1, "location", f0, tgt1_start); key(tgt1, "location", f1, (0.0, 0.0, 1.25))
    lbl1 = attach_hud(cam1, c1, "TEXAS, 1896", "S1_HUD")
    pop_in(lbl1, f0 + 3, dur=7, over=1.12)
    sfx.append({"sfx": "lid_reveal", "frame": f0 + 1, "gain": 0.55, "pitch": 1.25})
    sfx.append({"sfx": "factory_hum", "frame": f0 + 2, "gain": 0.36, "pitch": 1.15})
    set_vis(c1, f0, f1, tot)

    # ---- BEAT 2: Pop-up temporary town of Crush, Texas bouncing up beside tracks ----
    b2 = beats[1]; f0, f1 = b2["start_frame"], b2["end_frame"]
    c2 = new_col("Set_02_PopTown")
    add_plains("S2", c2, f0, f1)
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.45, "pitch": 1.05})
    pop_items = [
        (add_circus_tent("S2_Tent1", c2, loc=(-3.5, 3.8, 0), mat_top="Tent_Red", sc=1.15), 0.14),
        (add_circus_tent("S2_Tent2", c2, loc=( 2.8, 4.0, 0), mat_top="Tent_Blue", sc=1.05), 0.24),
        (cc0("kenney_suburban__building_type_a", c2, loc=(-0.4, 4.6, 0), rot_z=0, h=2.0, name="S2_Depot"), 0.34),
        (cc0("kenney_suburban__building_type_c", c2, loc=(-4.2, -4.0, 0), rot_z=180, h=1.8, name="S2_Stand1"), 0.44),
        (cc0("kenney_nature__tree_fat", c2, loc=(5.2, 3.5, 0), h=2.4, name="S2_Tree1"), 0.54),
        (cc0("kenney_nature__tree_oak", c2, loc=(-6.2, 3.2, 0), h=2.5, name="S2_Tree2"), 0.62),
        (cc0("kenney_suburban__building_type_d", c2, loc=(3.6, -4.2, 0), rot_z=180, h=1.8, name="S2_Stand2"), 0.70),
    ]
    for idx, (obj, frac) in enumerate(pop_items):
        fr = b_lerp(b2, frac)
        pop_in(obj, fr, dur=6, over=1.22, end_scale=tuple(obj.scale))
        sfx.append({"sfx": "wood_pop", "frame": fr, "gain": 0.42, "pitch": 0.90 + idx * 0.08})
    cam2, tgt2 = make_cam("Cam_Beat_02", cam_col, lens=40.0, eye=(-9.5, -13.5, 9.2), target=(0.2, 0.8, 0.8), dof=6.4)
    key(cam2, "location", f0, (-9.5, -13.5, 9.2)); key(cam2, "location", f1, (-3.5, -14.2, 9.8))
    key(tgt2, "location", f0, (0.2, 0.8, 0.8)); key(tgt2, "location", f1, (0.2, 1.0, 0.9))
    lbl2 = attach_hud(cam2, c2, "CRUSH, TEXAS", "S2_HUD")
    pop_in(lbl2, b_lerp(b2, 0.28), dur=7, over=1.10)
    set_vis(c2, f0, f1, tot)

    # ---- BEAT 3: Hills packed with cheering spectators overlooking the tracks ----
    b3 = beats[2]; f0, f1 = b3["start_frame"], b3["end_frame"]
    c3 = new_col("Set_03_Crowd")
    add_plains("S3", c3, f0, f1)
    add_circus_tent("S3_Tent", c3, loc=(-4.8, 5.4, 0), mat_top="Tent_Red", sc=1.1)
    # Rows of genuinely ANIMATED cheering CC0 spectators (arms waving, heads bobbing, zero T-pose!)
    chars = ["a", "b", "c", "d", "e", "f", "g"]
    for i in range(14):
        cx = -5.8 + i * 0.9
        cy = 2.6 + (i % 2) * 0.7
        ch = cc0(f"kenney_characters__character_male_{chars[i % len(chars)]}", c3,
                 loc=(cx, cy, 0.0), rot_z=180 + (i % 3 - 1) * 14, h=1.35, name=f"S3_Ch_{i}")
        animate_character(ch, mode="cheer", f_start=f0, f_end=f1, seed=30 + i)
        for hop in range(3):
            hf = b_lerp(b3, 0.12 + hop * 0.28 + (i % 3) * 0.04)
            key(ch, "location", hf, (cx, cy, 0.0))
            key(ch, "location", hf + 4, (cx, cy, 0.26))
            key(ch, "location", hf + 8, (cx, cy, 0.0))
    for i in range(6):
        cx = -3.8 + i * 1.4
        ch = cc0(f"kenney_characters__character_male_{chars[(i + 2) % len(chars)]}", c3,
                 loc=(cx, -3.2, 0.0), rot_z=0, h=1.35, name=f"S3_ChB_{i}")
        animate_character(ch, mode="cheer", f_start=f0, f_end=f1, seed=70 + i)
    cam3, tgt3 = make_cam("Cam_Beat_03", cam_col, lens=42.0, eye=(-7.5, -7.8, 3.8), target=(-1.5, 2.0, 0.9), dof=5.6)
    key(cam3, "location", f0, (-7.5, -7.8, 3.8)); key(cam3, "location", f1, (5.2, -8.2, 4.4))
    key(tgt3, "location", f0, (-1.8, 2.0, 0.9)); key(tgt3, "location", f1, (1.4, 2.0, 0.9))
    lbl3 = attach_hud(cam3, c3, "40,000 CROWD", "S3_HUD")
    pop_in(lbl3, f0 + 6, dur=7, over=1.10)
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.44, "pitch": 1.08})
    sfx.append({"sfx": "scale_reveal", "frame": f0 + 18, "gain": 0.42, "pitch": 1.15})
    set_vis(c3, f0, f1, tot)

    # ---- BEAT 4: Two steam locomotives racing straight toward each other at full speed! ----
    b4 = beats[3]; f0, f1 = b4["start_frame"], b4["end_frame"]
    c4 = new_col("Set_04_HeadOn")
    add_plains("S4", c4, f0, f1)
    tL = make_empty("S4_TrainL", c4, loc=(-13.5, 0, 0.24))
    cc0("kenney_trains__train_locomotive_a", c4, loc=(0, 0, 0), rot_z=90, h=2.1, parent=tL, name="S4_LocoL")
    cc0("kenney_trains__train_carriage_box", c4, loc=(-3.4, 0, 0), rot_z=90, h=1.8, parent=tL, name="S4_CarL")
    tR = make_empty("S4_TrainR", c4, loc=(13.5, 0, 0.24))
    cc0("kenney_trains__train_locomotive_c", c4, loc=(0, 0, 0), rot_z=-90, h=2.1, parent=tR, name="S4_LocoR")
    cc0("kenney_trains__train_carriage_coal", c4, loc=(3.4, 0, 0), rot_z=-90, h=1.8, parent=tR, name="S4_CarR")
    # Accelerate rapidly toward center collision point (both locomotives clearly in frame by mid_frame!)
    key(tL, "location", f0, (-8.8, 0, 0.24)); key(tL, "location", f1, (-1.45, 0, 0.24))
    key(tR, "location", f0, ( 8.8, 0, 0.24)); key(tR, "location", f1, ( 1.45, 0, 0.24))
    cam4, tgt4 = make_cam("Cam_Beat_04", cam_col, lens=32.0, eye=(0.4, -17.0, 5.8), target=(0.0, 0.0, 1.0), dof=6.4)
    key(cam4, "location", f0, (0.4, -17.5, 6.4)); key(cam4, "location", f1, (0.2, -11.5, 4.0))
    key(tgt4, "location", f0, (0.0, 0.0, 1.0)); key(tgt4, "location", f1, (0.0, 0.0, 1.1))
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.48, "pitch": 0.92})
    sfx.append({"sfx": "car_swoosh", "frame": b_lerp(b4, 0.45), "gain": 0.60, "pitch": 0.85})
    set_vis(c4, f0, f1, tot)

    # ---- BEAT 5: Stylized non-fire boiler-burst shockwave rings + flying metal bolts & tumbling trains! ----
    b5 = beats[4]; f0, f1 = b5["start_frame"], b5["end_frame"]
    c5 = new_col("Set_05_BoilerBurst")
    add_plains("S5", c5, f0, f1)
    # Buckled colliding locomotives rearing upward on impact
    wL = make_empty("S5_WreckL", c5, loc=(-1.35, 0, 0.24))
    cc0("kenney_trains__train_locomotive_a", c5, loc=(0, 0, 0), rot_z=90, h=2.1, parent=wL, name="S5_LocoL")
    wR = make_empty("S5_WreckR", c5, loc=( 1.35, 0, 0.24))
    cc0("kenney_trains__train_locomotive_c", c5, loc=(0, 0, 0), rot_z=-90, h=2.1, parent=wR, name="S5_LocoR")
    f_imp = f0 + 4
    key(wL, "rotation_euler", f0, (0, 0, 0)); key(wL, "rotation_euler", f_imp + 12, (R(10), R(-26), R(12))); key(wL, "rotation_euler", f1, (R(14), R(-22), R(18)))
    key(wR, "rotation_euler", f0, (0, 0, 0)); key(wR, "rotation_euler", f_imp + 12, (R(-12), R(28), R(-14))); key(wR, "rotation_euler", f1, (R(-16), R(24), R(-18)))
    key(wL, "location", f0, (-1.35, 0, 0.24)); key(wL, "location", f_imp + 12, (-2.0, 0.2, 0.85)); key(wL, "location", f1, (-2.3, 0.3, 0.45))
    key(wR, "location", f0, ( 1.35, 0, 0.24)); key(wR, "location", f_imp + 12, ( 2.0, -0.2, 0.85)); key(wR, "location", f1, ( 2.3, -0.3, 0.45))

    # Stylized geometric shockwave rings (ZERO smoke/fire — crisp toy-world energy rings!)
    for ri, delay in enumerate((0, 8, 16)):
        ring = make_torus_ring(f"S5_Ring_{ri}", 1.0, 0.12, "Shock_Ring", c5, loc=(0, 0, 1.6), rot=(R(78), 0, R(ri * 35)))
        key(ring, "scale", 1, (0.01, 0.01, 0.01))
        key(ring, "scale", f_imp + delay, (0.2, 0.2, 0.2))
        key(ring, "scale", f_imp + delay + 26, (5.8 + ri * 1.4, 5.8 + ri * 1.4, 5.8 + ri * 1.4))
        key(ring, "scale", f_imp + delay + 36, (0.01, 0.01, 0.01))

    # Flying chunky bevelled metal bolts/wheels arcing outward!
    for bi in range(12):
        ang = R(bi * 30 + 15)
        dist = 5.5 + (bi % 3) * 2.4
        bolt = make_box(f"S5_Bolt_{bi}", (0.28, 0.16, 0.16), "Bolt_Metal", c5, loc=(0, 0, 1.5), bevel=0.03)
        key(bolt, "location", f0, (0, 0, 1.4))
        key(bolt, "location", b_lerp(b5, 0.38), (math.cos(ang) * dist * 0.55, math.sin(ang) * dist * 0.55, 4.6 + (bi % 3) * 1.2))
        key(bolt, "location", f1, (math.cos(ang) * dist, math.sin(ang) * dist, 0.2))
        key(bolt, "rotation_euler", f0, (0, 0, 0))
        key(bolt, "rotation_euler", f1, (R(360 * 2), R(240), R(180)))

    # Startled animated spectators ducking & shielding heads during the boiler explosion!
    for i, (cx, cy) in enumerate([(-4.2, 3.2), (-1.4, 3.6), (1.8, 3.5), (4.4, 3.1)]):
        ch = cc0(f"kenney_characters__character_male_{chr(97 + i % 5)}", c5,
                 loc=(cx, cy, 0.0), rot_z=180, h=1.35, name=f"S5_Duck_{i}")
        animate_character(ch, mode="duck", f_start=f0, f_end=f1, seed=50 + i)

    # Camera impact shake + dramatic orbit out!
    cam5, tgt5 = make_cam("Cam_Beat_05", cam_col, lens=36.0, eye=(-1.0, -11.5, 4.5), target=(0.0, 0.0, 1.4), dof=6.4)
    key(cam5, "location", f0, (-1.0, -11.5, 4.5))
    key(cam5, "location", f_imp + 3, (-0.4, -10.8, 5.0))
    key(cam5, "location", f_imp + 7, (-1.6, -12.0, 4.1))
    key(cam5, "location", f1, (3.2, -14.5, 6.2))
    sfx.append({"sfx": "lid_reveal", "frame": f_imp, "gain": 0.90, "pitch": 0.88})
    sfx.append({"sfx": "wire_shimmer", "frame": f_imp + 6, "gain": 0.55, "pitch": 0.85})
    set_vis(c5, f0, f1, tot)

    # ---- BEAT 6: Golden dusk -> two fresh locomotives line up matching Frame 1 tension loop! ----
    b6 = beats[5]; f0, f1 = b6["start_frame"], b6["end_frame"]
    c6 = new_col("Set_06_AftermathLoop")
    add_plains("S6", c6, f0, f1)
    t6L = make_empty("S6_TrainL", c6, loc=(-3.6, 0, 0.24))
    cc0("kenney_trains__train_locomotive_a", c6, loc=(0, 0, 0), rot_z=90, h=2.1, parent=t6L, name="S6_LocoL")
    cc0("kenney_trains__train_carriage_box", c6, loc=(-3.3, 0, 0), rot_z=90, h=1.8, parent=t6L, name="S6_CarL")
    t6R = make_empty("S6_TrainR", c6, loc=( 3.6, 0, 0.24))
    cc0("kenney_trains__train_locomotive_c", c6, loc=(0, 0, 0), rot_z=-90, h=2.1, parent=t6R, name="S6_LocoR")
    cc0("kenney_trains__train_carriage_coal", c6, loc=(3.3, 0, 0), rot_z=-90, h=1.8, parent=t6R, name="S6_CarR")
    for i, (cx, cy) in enumerate([(-2.8, 3.0), (0.0, 3.4), (2.8, 3.1), (-1.8, -3.5), (2.2, -3.6)]):
        ch = cc0(f"kenney_characters__character_male_{chr(97 + i % 5)}", c6, loc=(cx, cy, 0), rot_z=180 if cy > 0 else 0, h=1.35, name=f"S6_Spec_{i}")
        animate_character(ch, mode="cheer", f_start=f0, f_end=f1, seed=10 + i)
    cam6, tgt6 = make_cam("Cam_Beat_06", cam_col, lens=44.0, eye=(-3.5, -13.5, 5.8), target=(0.0, 0.0, 1.1))
    key(cam6, "location", f0, (-3.5, -13.5, 5.8))
    key(cam6, "location", f1 - 22, eye1_start)
    key(cam6, "location", f1, eye1_start)
    key(tgt6, "location", f0, (0.0, 0.0, 1.1))
    key(tgt6, "location", f1 - 22, tgt1_start)
    key(tgt6, "location", f1, tgt1_start)
    sfx.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.42, "pitch": 0.90})
    sfx.append({"sfx": "dusk_swell", "frame": f0 + 4, "gain": 0.46, "pitch": 1.0})
    set_vis(c6, f0, f1, tot)

    # Bind marker cameras
    sc.camera = cam1
    sc.timeline_markers.clear()
    for b, cm in zip(beats, [cam1, cam2, cam3, cam4, cam5, cam6]):
        m = sc.timeline_markers.new(f"Beat_{b['index']:02d}", frame=b["start_frame"])
        m.camera = cm

    # Warm vintage golden plains lighting rig (Beat 6 dusk -> Beat 1 exact golden daylight in last 30f!)
    world = bpy.data.worlds.new("TexasWorld"); sc.world = world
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

    sd = bpy.data.lights.new("Sun_Key", "SUN"); sd.angle = R(4.0)
    sun = bpy.data.objects.new("Sun_Key", sd); sc.collection.objects.link(sun)
    fd = bpy.data.lights.new("Sky_Fill", "SUN"); fd.angle = R(28.0)
    fill = bpy.data.objects.new("Sky_Fill", fd); fill.rotation_euler = (R(55), R(-18), R(-140)); sc.collection.objects.link(fill)

    def kl(fr, sr, srgb, se, frgb, fe, sb, st, bgs):
        key(sun, "rotation_euler", fr, sr); key(sd, "color", fr, srgb); key(sd, "energy", fr, se)
        key(fd, "color", fr, frgb); key(fd, "energy", fr, fe)
        cb.color = hex_lin(sb); cb.keyframe_insert("color", frame=fr)
        ct.color = hex_lin(st); ct.keyframe_insert("color", frame=fr)
        bg.inputs["Strength"].default_value = bgs; bg.inputs["Strength"].keyframe_insert("default_value", frame=fr)

    GOLD = ((R(54), R(10), R(42)), (1.0, 0.88, 0.70), 3.6, (0.58, 0.78, 1.0), 0.80, "#F7D9B4", "#5C92CC", 0.92)
    DUSK = ((R(74), R(8), R(64)),  (1.0, 0.52, 0.25), 3.1, (0.42, 0.52, 0.94), 0.92, "#EB824E", "#283668", 0.84)
    kl(1, *GOLD); kl(b6["start_frame"] - 1, *GOLD)
    kl(b6["start_frame"], *DUSK); kl(tot - 30, *DUSK); kl(tot, *GOLD)

    os.makedirs(os.path.dirname(BLEND_OUT), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
    with open(SFX_CUES_OUT, "w") as f:
        json.dump({"fps": fps, "total_frames": tot, "cues": sfx}, f, indent=2)
    print(f"EP02_BUILT: {BLEND_OUT} ({len(bpy.data.objects)} objs, {len(sfx)} cues, 1..{tot})")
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
