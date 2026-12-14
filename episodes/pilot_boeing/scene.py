"""Pilot Episode: 'The neighborhood that wasn't real' (Boeing Plant 2, Seattle 1942).

Builds the complete 6-beat vertical 3D miniature diorama scene from nothing
in Blender 5.3.1 (EEVEE), reading timings from work/pilot_boeing/timeline.json
and exporting frame-accurate SFX cues to work/pilot_boeing/sfx_cues.json.

Usage:
    /Applications/Blender.app/Contents/MacOS/Blender -b -P episodes/pilot_boeing/scene.py
"""
import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Vector

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from engine.asset_loader import load_asset

TIMELINE_PATH = os.path.join(PROJECT_ROOT, "work", "pilot_boeing", "timeline.json")
BLEND_OUT = os.path.join(PROJECT_ROOT, "work", "pilot_boeing", "scene.blend")
SFX_CUES_OUT = os.path.join(PROJECT_ROOT, "work", "pilot_boeing", "sfx_cues.json")

R = math.radians


# ---------------------------------------------------------------------------
# Color & Material Helpers (Blender 5.3 compliant — new materials have nodes)
# ---------------------------------------------------------------------------
def hex_to_linear(hex_color):
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(
        (c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in rgb
    ) + (1.0,)


MAT_CACHE = {}


def make_mat(name, hex_color, roughness=0.65, metallic=0.0, emission=0.0,
             emission_hex=None, alpha=1.0, noise_bump=0.0, noise_scale=18.0,
             coat=0.0, dithered=False):
    if name in MAT_CACHE:
        return MAT_CACHE[name]
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    col = hex_to_linear(hex_color)
    bsdf.inputs["Base Color"].default_value = col
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if emission > 0.0 or emission_hex is not None:
        ecol = hex_to_linear(emission_hex or hex_color)
        bsdf.inputs["Emission Color"].default_value = ecol
        bsdf.inputs["Emission Strength"].default_value = emission
    if alpha < 1.0 or dithered:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "DITHERED"
    if noise_bump > 0.0:
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = noise_bump
        bump.inputs["Distance"].default_value = 0.04
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        dark_col = tuple(c * 0.78 for c in col[:3]) + (1.0,)
        mix.inputs[6].default_value = col
        mix.inputs[7].default_value = dark_col
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(noise.outputs["Fac"], mix.inputs["Factor"])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    MAT_CACHE[name] = mat
    return mat


def build_palette():
    MAT_CACHE.clear()
    # Ground / diorama craft materials
    make_mat("Grass_Burlap", "#679444", roughness=0.88, noise_bump=0.22, noise_scale=16.0)
    make_mat("Grass_Light", "#7BA852", roughness=0.86, noise_bump=0.18, noise_scale=18.0)
    make_mat("Hill_Far", "#6F97A8", roughness=0.92)
    make_mat("Cloud_Day", "#FFFBF2", roughness=0.92, emission=0.14, emission_hex="#FFF8EA")
    make_mat("Cloud_Dusk", "#FFD2A8", roughness=0.90, emission=0.22, emission_hex="#FFB076")
    make_mat("Road_Tar", "#363C45", roughness=0.84, noise_bump=0.14, noise_scale=22.0)
    make_mat("Road_Stripe", "#F2EAD6", roughness=0.72)
    make_mat("Sidewalk", "#CFC8B8", roughness=0.84, noise_bump=0.10, noise_scale=20.0)
    make_mat("Driveway", "#B8B1A2", roughness=0.85, noise_bump=0.10, noise_scale=20.0)
    make_mat("Wood_Trim", "#8C5E3C", roughness=0.76, noise_bump=0.12, noise_scale=24.0)
    make_mat("Wood_Crate", "#C49A6C", roughness=0.78, noise_bump=0.14, noise_scale=18.0)
    make_mat("Fence_White", "#F4EFE2", roughness=0.68)

    # 1940s bungalow pastel wall & roof palette
    make_mat("Wall_Cream", "#F2E6CC", roughness=0.72, noise_bump=0.06, noise_scale=24.0)
    make_mat("Wall_Yellow", "#F0D278", roughness=0.70, noise_bump=0.06, noise_scale=24.0)
    make_mat("Wall_Sage", "#9DBB9B", roughness=0.74, noise_bump=0.06, noise_scale=24.0)
    make_mat("Wall_Coral", "#DE8264", roughness=0.72, noise_bump=0.06, noise_scale=24.0)
    make_mat("Wall_Blue", "#8EB0C7", roughness=0.74, noise_bump=0.06, noise_scale=24.0)

    make_mat("Roof_Rust", "#B54A34", roughness=0.76, noise_bump=0.14, noise_scale=26.0)
    make_mat("Roof_Slate", "#3C5068", roughness=0.78, noise_bump=0.14, noise_scale=26.0)
    make_mat("Roof_Cedar", "#7C5238", roughness=0.80, noise_bump=0.14, noise_scale=26.0)
    make_mat("Roof_Green", "#3D6C52", roughness=0.78, noise_bump=0.14, noise_scale=26.0)

    make_mat("Chimney_Brick", "#9A4234", roughness=0.82)
    make_mat("Window_Day", "#4D7698", roughness=0.22, coat=0.45)
    make_mat("Window_Dusk", "#4D7698", roughness=0.22, emission=0.0, emission_hex="#FFD270", coat=0.45)
    make_mat("Lamp_Globe_Day", "#F6F0E0", roughness=0.35, emission=0.10, emission_hex="#FFF2CE")
    make_mat("Lamp_Globe_Dusk", "#FFE4A6", roughness=0.25, emission=0.0, emission_hex="#FFD26B")
    make_mat("Door_Red", "#BC4032", roughness=0.58)
    make_mat("Door_Teal", "#386F75", roughness=0.58)
    make_mat("Door_Brown", "#66422C", roughness=0.65)
    make_mat("Hydrant_Red", "#D43D2F", roughness=0.48, coat=0.2)

    # Trees, chicken wire, faceless figure, ruler
    make_mat("Trunk", "#6E4A32", roughness=0.85, noise_bump=0.16, noise_scale=18.0)
    make_mat("Foliage_A", "#4A803D", roughness=0.84, noise_bump=0.25, noise_scale=20.0)
    make_mat("Foliage_B", "#609644", roughness=0.84, noise_bump=0.25, noise_scale=22.0)
    make_mat("Foliage_C", "#3D6E3A", roughness=0.86, noise_bump=0.25, noise_scale=18.0)
    make_mat("Foliage_Hero_Fade", "#4F8A40", roughness=0.82, alpha=1.0,
             noise_bump=0.22, noise_scale=20.0, dithered=True)
    make_mat("Chicken_Wire", "#D8E1EA", roughness=0.30, metallic=0.90,
             emission=0.0, emission_hex="#E6F2FF")
    make_mat("Ruler_Yellow", "#F2C13A", roughness=0.48)
    make_mat("Ruler_Black", "#1D2430", roughness=0.55)
    make_mat("Ruler_Red", "#D64234", roughness=0.45)

    # Faceless diorama figure
    make_mat("Fig_Head", "#F0D2B2", roughness=0.55)
    make_mat("Fig_Jacket", "#D25836", roughness=0.66)
    make_mat("Fig_Pants", "#2A3E59", roughness=0.75)
    make_mat("Fig_Shoes", "#3B2B22", roughness=0.62)
    make_mat("Fig_Hat", "#46576B", roughness=0.75)

    # Fake cars (vintage 40s painted plywood cutouts)
    make_mat("Car_Red", "#D04B38", roughness=0.55, coat=0.25)
    make_mat("Car_Teal", "#468C90", roughness=0.55, coat=0.25)
    make_mat("Car_Mustard", "#DFAB3B", roughness=0.55, coat=0.25)
    make_mat("Car_Navy", "#374F70", roughness=0.55, coat=0.25)
    make_mat("Car_Glass", "#94BBD1", roughness=0.30)
    make_mat("Car_Wheel", "#24282E", roughness=0.82)
    make_mat("Car_Hub", "#E2DBCC", roughness=0.35, metallic=0.6)

    # Street signs
    make_mat("Sign_Post", "#2C453B", roughness=0.45, metallic=0.6)
    make_mat("Sign_Plate", "#215A44", roughness=0.46, coat=0.22)
    make_mat("Sign_Border", "#F5EFE0", roughness=0.48)
    make_mat("Sign_Text", "#FFFDF6", roughness=0.32, emission=0.28, emission_hex="#FFF8E6")

    # Factory roof & interior bay
    make_mat("Factory_Roof", "#58626E", roughness=0.84, noise_bump=0.14, noise_scale=14.0)
    make_mat("Factory_Wall", "#3D4958", roughness=0.76, noise_bump=0.10, noise_scale=12.0)
    make_mat("Factory_Floor", "#5C636C", roughness=0.70, noise_bump=0.10, noise_scale=16.0)
    make_mat("Factory_Truss", "#293544", roughness=0.50, metallic=0.72)
    make_mat("Factory_Stripe", "#F0BE38", roughness=0.55)
    make_mat("Factory_Lamp_Shade", "#283A34", roughness=0.45, metallic=0.5)
    make_mat("Factory_Lamp_Glow", "#FFD482", roughness=0.20, emission=7.5, emission_hex="#FFC96B")
    make_mat("Skylight_Glass", "#83ACC4", roughness=0.22, metallic=0.12)

    # B-17 bomber
    make_mat("B17_Olive", "#5A6E4E", roughness=0.48, metallic=0.24, noise_bump=0.06, noise_scale=28.0)
    make_mat("B17_Belly", "#B2BCC6", roughness=0.38, metallic=0.68)
    make_mat("B17_Engine", "#30363F", roughness=0.36, metallic=0.85)
    make_mat("B17_Prop", "#22262C", roughness=0.38, metallic=0.72)
    make_mat("B17_PropTip", "#F0C438", roughness=0.45)
    make_mat("B17_Glass", "#92CBE6", roughness=0.16, metallic=0.15, coat=0.6,
             emission=0.22, emission_hex="#AEDCF4")
    make_mat("B17_Accent", "#E2A636", roughness=0.50)

    # HUD label plaques
    make_mat("HUD_Plate", "#1A2738", roughness=0.55, emission=0.22, emission_hex="#1D2C40")
    make_mat("HUD_Rim", "#F0C04E", roughness=0.42, emission=0.42, emission_hex="#F4C658")
    make_mat("HUD_Text", "#FFFDF4", roughness=0.30, emission=1.05, emission_hex="#FFFBF0")


# ---------------------------------------------------------------------------
# Geometry Primitives
# ---------------------------------------------------------------------------
def new_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def _link(obj, col):
    col.objects.link(obj)
    return obj


def make_empty(name, col, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    o.empty_display_size = 0.25
    o.location = loc
    o.rotation_euler = rot
    if parent is not None:
        o.parent = parent
    return _link(o, col)


def _mesh_obj(name, bm, mat_name, col, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1),
              parent=None, smooth=True, bevel=0.0, bevel_segs=3, shadow=True):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    if smooth and len(me.polygons):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        try:
            me.set_sharp_from_angle(angle=R(38))
        except Exception:
            pass
    o = bpy.data.objects.new(name, me)
    o.location = loc
    o.rotation_euler = rot
    o.scale = scale
    if mat_name:
        me.materials.append(MAT_CACHE[mat_name] if isinstance(mat_name, str) else mat_name)
    if bevel > 0.0:
        mod = o.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel
        mod.segments = bevel_segs
        mod.limit_method = "ANGLE"
        mod.angle_limit = R(30)
    o.visible_shadow = shadow
    if parent is not None:
        o.parent = parent
    return _link(o, col)


def make_box(name, size_xyz, mat_name, col, loc=(0, 0, 0), rot=(0, 0, 0),
             parent=None, bevel=0.03, base_z=True, shadow=True):
    sx, sy, sz = size_xyz
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z = (v.co.z + 0.5) * sz if base_z else v.co.z * sz
    return _mesh_obj(name, bm, mat_name, col, loc=loc, rot=rot, parent=parent,
                     smooth=False, bevel=bevel, shadow=shadow)


def make_cyl(name, r1, r2, depth, mat_name, col, loc=(0, 0, 0), rot=(0, 0, 0),
             parent=None, segs=24, base_z=True, bevel=0.0, shadow=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r1, radius2=r2, depth=depth)
    if base_z:
        bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, depth * 0.5))
    return _mesh_obj(name, bm, mat_name, col, loc=loc, rot=rot, parent=parent,
                     smooth=True, bevel=bevel, shadow=shadow)


def make_sphere(name, r, mat_name, col, loc=(0, 0, 0), scale=(1, 1, 1),
                parent=None, segs=24, rings=14, shadow=True):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=r)
    return _mesh_obj(name, bm, mat_name, col, loc=loc, scale=scale, parent=parent,
                     smooth=True, shadow=shadow)


def make_gable_roof(name, width_x, depth_y, height_z, mat_name, col,
                    loc=(0, 0, 0), rot=(0, 0, 0), parent=None, bevel=0.03):
    hw, hd = width_x * 0.5, depth_y * 0.5
    bm = bmesh.new()
    v0 = bm.verts.new((-hw, -hd, 0.0))
    v1 = bm.verts.new((hw, -hd, 0.0))
    v2 = bm.verts.new((0.0, -hd, height_z))
    v3 = bm.verts.new((-hw, hd, 0.0))
    v4 = bm.verts.new((hw, hd, 0.0))
    v5 = bm.verts.new((0.0, hd, height_z))
    bm.faces.new((v0, v1, v2))
    bm.faces.new((v4, v3, v5))
    bm.faces.new((v0, v2, v5, v3))
    bm.faces.new((v1, v4, v5, v2))
    bm.faces.new((v0, v3, v4, v1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _mesh_obj(name, bm, mat_name, col, loc=loc, rot=rot, parent=parent,
                     smooth=False, bevel=bevel)


def make_3d_text(name, body, mat_name, col, size=0.25, extrude=0.015, bevel=0.003,
                 loc=(0, 0, 0), rot=(0, 0, 0), parent=None, align_x="CENTER",
                 align_y="CENTER", shadow=True):
    curve = bpy.data.curves.new(name=name, type="FONT")
    curve.body = body
    curve.size = size
    curve.extrude = extrude
    curve.bevel_depth = bevel
    curve.bevel_resolution = 2
    curve.align_x = align_x
    curve.align_y = align_y
    curve.space_character = 1.06
    obj = bpy.data.objects.new(name, curve)
    obj.location = loc
    obj.rotation_euler = rot
    obj.data.materials.append(MAT_CACHE[mat_name])
    obj.visible_shadow = shadow
    if parent is not None:
        obj.parent = parent
    return _link(obj, col)


# ---------------------------------------------------------------------------
# Animation Helpers (Blender 5.x keyframe_insert + channelbag)
# ---------------------------------------------------------------------------
def key_prop(obj, data_path, frame, value=None, index=-1):
    if value is not None:
        if index >= 0:
            getattr(obj, data_path)[index] = value
        else:
            setattr(obj, data_path, value)
    obj.keyframe_insert(data_path=data_path, frame=frame, index=index)


def key_socket(socket, frame, value):
    socket.default_value = value
    socket.keyframe_insert(data_path="default_value", frame=frame)


def pop_in(obj, start_frame, dur=7, overshoot=1.18, end_scale=(1.0, 1.0, 1.0)):
    sx, sy, sz = end_scale
    start_frame = max(2, int(start_frame))
    key_prop(obj, "scale", 1, (0.001, 0.001, 0.001))
    key_prop(obj, "scale", start_frame - 1, (0.001, 0.001, 0.001))
    key_prop(obj, "scale", start_frame + max(2, int(dur * 0.58)),
             (sx * overshoot, sy * overshoot, sz * overshoot))
    key_prop(obj, "scale", start_frame + dur, (sx, sy, sz))


def beat_lerp(beat, frac):
    f0, f1 = int(beat["start_frame"]), int(beat["end_frame"])
    return int(round(f0 + (f1 - f0) * frac))


def word_frame(beat, keyword, fallback_frac=0.35):
    needle = keyword.lower()
    for w in beat.get("words", []):
        if needle in w["word"].lower():
            return int(w["start_frame"])
    return beat_lerp(beat, fallback_frac)


def set_beat_visibility(col, f_start, f_end, total_frames):
    """Show objects in `col` ONLY during [f_start, f_end] using CONSTANT visibility keys."""
    from bpy_extras import anim_utils

    for obj in list(col.all_objects):
        if obj.type == "CAMERA":
            continue
        if f_start > 1:
            key_prop(obj, "hide_viewport", 1, True)
            key_prop(obj, "hide_render", 1, True)
            key_prop(obj, "hide_viewport", f_start - 1, True)
            key_prop(obj, "hide_render", f_start - 1, True)
        key_prop(obj, "hide_viewport", f_start, False)
        key_prop(obj, "hide_render", f_start, False)
        key_prop(obj, "hide_viewport", f_end, False)
        key_prop(obj, "hide_render", f_end, False)
        if f_end < total_frames:
            key_prop(obj, "hide_viewport", f_end + 1, True)
            key_prop(obj, "hide_render", f_end + 1, True)
        ad = obj.animation_data
        if ad and ad.action and ad.action_slot:
            cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
            if cb:
                for fc in cb.fcurves:
                    if fc.data_path in ("hide_viewport", "hide_render"):
                        for kp in fc.keyframe_points:
                            kp.interpolation = "CONSTANT"


# ---------------------------------------------------------------------------
# Stylized Clouds, Micro-Props & Reusable Diorama Assets
# ---------------------------------------------------------------------------
def build_cloud(name, col, loc, scale=1.0, mat_name="Cloud_Day", f0=1, f1=100, drift_x=1.4):
    root = make_empty(name, col, loc=loc)
    root.scale = (scale, scale, scale)
    puffs = [
        ((0.0, 0.0, 0.0), 0.72, (1.25, 0.85, 0.78)),
        ((-0.78, 0.05, -0.10), 0.54, (1.1, 0.82, 0.74)),
        ((0.76, -0.05, -0.12), 0.52, (1.1, 0.82, 0.74)),
        ((-0.26, 0.12, 0.36), 0.48, (1.05, 0.85, 0.75)),
        ((0.32, -0.08, 0.28), 0.44, (1.0, 0.85, 0.75)),
    ]
    for i, (pl, rad, sc) in enumerate(puffs):
        make_sphere(f"{name}_P{i}", rad, mat_name, col, loc=pl, scale=sc,
                    parent=root, segs=16, rings=10, shadow=False)
    key_prop(root, "location", f0, loc)
    key_prop(root, "location", f1, (loc[0] + drift_x, loc[1], loc[2]))
    return root


# ---------------------------------------------------------------------------
# CC0 Asset Loader Wrapper (Kenney + KayKit via engine/asset_loader.py)
# ---------------------------------------------------------------------------
CC0_HOUSES = [
    "kenney_suburban__building_type_a",
    "kenney_suburban__building_type_b",
    "kenney_suburban__building_type_c",
    "kenney_suburban__building_type_d",
    "kenney_suburban__building_type_e",
]
CC0_TREES = [
    "kenney_nature__tree_oak",
    "kenney_nature__tree_fat",
    "kenney_nature__tree_default",
    "kenney_nature__tree_simple",
]
CC0_CARS = [
    "kaykit_city__car_sedan",
    "kaykit_city__car_hatchback",
    "kaykit_city__car_stationwagon",
    "kaykit_city__car_taxi",
]


def place_cc0(asset_id, col, loc, rot_z_deg=0.0, target_height_m=None, scale=1.0,
              parent=None, name=None, squash_z=1.0):
    root = load_asset(
        asset_id,
        location=loc,
        rotation_deg=(0.0, 0.0, rot_z_deg),
        target_height_m=target_height_m,
        scale=scale,
        collection=col,
        diorama_roughness=0.72,
        name=name,
    )
    if squash_z != 1.0:
        root.scale = (root.scale.x, root.scale.y, root.scale.z * squash_z)
    if parent is not None:
        root.parent = parent
    return root


def build_streetlamp(name, col, loc, lamp_mat="Lamp_Globe_Day", parent=None):
    root = place_cc0("kaykit_city__streetlight", col, loc=loc, rot_z_deg=0.0,
                     target_height_m=2.15, parent=parent, name=name)
    # Small cozy lantern glow in root-local coordinates (scaled ~2.2x by root -> ~0.11m globe)
    make_sphere(f"{name}_Glow", 0.052, lamp_mat, col, loc=(0.11, 0.0, 0.89),
                parent=root, segs=12, rings=8, shadow=False)
    return root


def build_hydrant(name, col, loc, parent=None):
    return place_cc0("kaykit_city__firehydrant", col, loc=loc, rot_z_deg=0.0,
                     target_height_m=0.48, parent=parent, name=name)


def build_bungalow(name, col, loc, rot_z=0.0, scale=1.0,
                   wall_mat="Wall_Cream", roof_mat="Roof_Rust",
                   door_mat="Door_Red", win_mat="Window_Day", parent=None):
    """Real CC0 Kenney suburban house scaled to ~1.78 m ('6 ft or less' diorama height)."""
    idx = sum(ord(c) for c in name) % len(CC0_HOUSES)
    asset_id = CC0_HOUSES[idx]
    return place_cc0(
        asset_id, col, loc=loc, rot_z_deg=math.degrees(rot_z),
        target_height_m=1.78 * scale, parent=parent, name=name,
    )


def build_tree(name, col, loc, scale=1.0, foliage_mat="Foliage_A",
               seed=0, parent=None, wireframe_core=False):
    """Real CC0 Kenney nature tree; uses custom see-through wire-core prop ONLY when wireframe_core=True."""
    if not wireframe_core:
        asset_id = CC0_TREES[abs(seed) % len(CC0_TREES)]
        return place_cc0(
            asset_id, col, loc=loc, rot_z_deg=(seed * 53) % 360,
            target_height_m=2.45 * scale, parent=parent, name=name,
        )

    rng = random.Random(seed)
    root = make_empty(name, col, loc=loc, parent=parent)
    root.scale = (scale, scale, scale)

    make_cyl(f"{name}_Trunk", 0.16, 0.10, 1.15, "Trunk", col, loc=(0, 0, 0.0),
             parent=root, segs=14, bevel=0.01)

    puffs = [
        ((0.0, 0.0, 1.55), 0.72, (1.05, 1.0, 0.95)),
        ((-0.44, -0.18, 1.32), 0.48, (1.0, 1.0, 0.92)),
        ((0.46, 0.14, 1.36), 0.50, (1.0, 0.95, 0.92)),
        ((0.08, -0.40, 1.38), 0.44, (1.0, 1.0, 0.90)),
        ((-0.12, 0.42, 1.44), 0.46, (1.0, 1.0, 0.94)),
        ((0.04, 0.04, 2.02), 0.45, (1.0, 1.0, 0.88)),
    ]

    for ang in (0, 120, 240):
        make_cyl(f"{name}_Rib_{ang}", 0.045, 0.03, 0.75, "Wood_Trim", col,
                 loc=(0, 0, 0.98), rot=(R(34), 0, R(ang)), parent=root, segs=8)
    for idx, (ploc, rad, psc) in enumerate(puffs):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=rad * 0.86)
        cage = _mesh_obj(f"{name}_Wire_{idx}", bm, "Chicken_Wire", col,
                         loc=ploc, scale=psc, parent=root, smooth=False)
        wf = cage.modifiers.new("Wireframe", "WIREFRAME")
        wf.thickness = 0.028
        wf.use_replace = True
        wf.use_even_offset = True

    for idx, (ploc, rad, psc) in enumerate(puffs):
        jitter = (rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04), rng.uniform(-0.03, 0.03))
        make_sphere(
            f"{name}_Canopy_{idx}", rad, foliage_mat, col,
            loc=(ploc[0] + jitter[0], ploc[1] + jitter[1], ploc[2] + jitter[2]),
            scale=psc, parent=root, segs=18, rings=12,
        )
    return root


def build_picket_fence(name, col, loc, length=3.0, rot_z=0.0, parent=None):
    return place_cc0("kenney_suburban__fence_1x3", col, loc=loc,
                     rot_z_deg=math.degrees(rot_z), target_height_m=0.45,
                     parent=parent, name=name)


def build_flat_fake_car(name, col, loc, rot_z=0.0, car_mat="Car_Red",
                        scale=1.0, parent=None, show_easel=False):
    """Real CC0 KayKit car flattened vertically (squash_z=0.46) + wooden prop struts to read as a fake decoy car!"""
    idx = sum(ord(c) for c in name) % len(CC0_CARS)
    asset_id = CC0_CARS[idx]
    root = make_empty(name, col, loc=loc, rot=(0, 0, rot_z), parent=parent)
    root.scale = (scale, scale, scale)
    # Place flattened CC0 car slightly lifted on wooden struts (rot +90 deg so car length aligns with X)
    place_cc0(asset_id, col, loc=(0, 0, 0.12), rot_z_deg=90.0,
              target_height_m=0.95, squash_z=0.46, parent=root, name=f"{name}_Mesh")
    for sx in (-0.42, 0.42):
        make_box(f"{name}_Strut_{sx:.1f}", (0.08, 0.08, 0.14), "Wood_Crate", col,
                 loc=(sx, 0.0, 0.0), parent=root, bevel=0.008)
    if show_easel:
        for sx in (-0.48, 0.48):
            make_box(f"{name}_Easel_{sx:.1f}", (0.07, 0.46, 0.07), "Wood_Crate", col,
                     loc=(sx, 0.42, 0.14), rot=(R(-28), 0, 0), parent=root, bevel=0.008, base_z=False)
    return root


def build_faceless_figure(name, col, loc, rot_z=0.0, parent=None):
    """Simple chunky faceless stylized human (~1.88 m tall — towers beside tiny 6-ft house)."""
    root = make_empty(name, col, loc=loc, rot=(0, 0, rot_z), parent=parent)
    for sx in (-0.13, 0.13):
        make_box(f"{name}_Shoe_{sx:.2f}", (0.16, 0.28, 0.11), "Fig_Shoes", col,
                 loc=(sx, -0.04, 0.0), parent=root, bevel=0.03)
        make_cyl(f"{name}_Leg_{sx:.2f}", 0.085, 0.095, 0.78, "Fig_Pants", col,
                 loc=(sx, 0.0, 0.08), parent=root, segs=16, bevel=0.015)
    make_box(f"{name}_Torso", (0.46, 0.28, 0.62), "Fig_Jacket", col,
             loc=(0, 0, 0.82), parent=root, bevel=0.08)
    make_cyl(f"{name}_ArmL", 0.075, 0.065, 0.56, "Fig_Jacket", col,
             loc=(-0.29, 0.0, 1.38), rot=(R(172), R(10), 0), parent=root, segs=14, bevel=0.015)
    make_sphere(f"{name}_HandL", 0.068, "Fig_Head", col, loc=(-0.38, -0.08, 0.84), parent=root)
    make_cyl(f"{name}_ArmR", 0.075, 0.065, 0.56, "Fig_Jacket", col,
             loc=(0.29, 0.0, 1.38), rot=(R(168), R(-12), 0), parent=root, segs=14, bevel=0.015)
    make_sphere(f"{name}_HandR", 0.068, "Fig_Head", col, loc=(0.40, -0.10, 0.84), parent=root)

    head_piv = make_empty(f"{name}_HeadPivot", col, loc=(0, 0, 1.44), parent=root)
    make_cyl(f"{name}_Neck", 0.065, 0.065, 0.12, "Fig_Head", col, loc=(0, 0, -0.04), parent=head_piv, segs=14)
    make_sphere(f"{name}_Head", 0.165, "Fig_Head", col,
                loc=(0, 0, 0.22), scale=(0.94, 0.96, 1.10), parent=head_piv, segs=22, rings=14)
    make_cyl(f"{name}_HatBrim", 0.25, 0.26, 0.03, "Fig_Hat", col,
             loc=(0, 0.01, 0.32), rot=(R(-6), R(4), 0), parent=head_piv, segs=22, bevel=0.008)
    make_cyl(f"{name}_HatCrown", 0.155, 0.135, 0.13, "Fig_Hat", col,
             loc=(0, 0.01, 0.34), rot=(R(-6), R(4), 0), parent=head_piv, segs=20, bevel=0.025)
    return root, head_piv


def build_height_ruler(name, col, loc, height=1.60, parent=None):
    """Chunky yellow/black striped 6-ft diorama measuring post standing beside tiny house."""
    root = make_empty(name, col, loc=loc, parent=parent)
    make_box(f"{name}_Foot", (0.28, 0.28, 0.06), "Ruler_Black", col, loc=(0, 0, 0.0), parent=root, bevel=0.01)
    # Continuous inner core rod ensures all segments & cap form one solid connected asset
    make_cyl(f"{name}_Core", 0.035, 0.035, height + 0.08, "Ruler_Black", col, loc=(0, 0, 0.02), parent=root, segs=10)
    segs = 6
    sh = height / segs
    for i in range(segs):
        m = "Ruler_Yellow" if i % 2 == 0 else "Ruler_Black"
        make_box(f"{name}_Seg_{i}", (0.11, 0.11, sh - 0.004), m, col,
                 loc=(0, 0, 0.05 + i * sh), parent=root, bevel=0.012)
    make_box(f"{name}_Cap", (0.34, 0.13, 0.09), "Ruler_Red", col,
             loc=(0, 0, 0.05 + height), parent=root, bevel=0.015)
    return root


def build_b17_bomber(name, col, loc=(0, 0, 0), rot_z=0.0, scale=1.0, parent=None,
                     spin_start=355, spin_end=507):
    """Stylized chunky B-17 bomber: 4 propeller engines, straight tapered wings, 1 tall tail fin."""
    root = make_empty(name, col, loc=loc, rot=(0, 0, rot_z), parent=parent)
    root.scale = (scale, scale, scale)

    fz = 1.45
    make_cyl(f"{name}_FuseMid", 0.62, 0.64, 4.2, "B17_Olive", col,
             loc=(0, -1.6, fz), rot=(R(-90), 0, 0), parent=root, segs=24)
    make_cyl(f"{name}_FuseTail", 0.62, 0.28, 3.3, "B17_Olive", col,
             loc=(0, -1.6, fz), rot=(R(90), 0, 0), parent=root, segs=24)
    make_cyl(f"{name}_FuseNose", 0.64, 0.42, 1.5, "B17_Olive", col,
             loc=(0, 2.6, fz), rot=(R(-90), 0, 0), parent=root, segs=24)
    make_sphere(f"{name}_NoseGlass", 0.42, "B17_Glass", col,
                loc=(0, 4.10, fz), scale=(1.0, 1.25, 1.0), parent=root, segs=20, rings=12)
    make_cyl(f"{name}_Belly", 0.54, 0.54, 3.6, "B17_Belly", col,
             loc=(0, -1.35, fz - 0.18), rot=(R(-90), 0, 0), parent=root, segs=20)
    make_box(f"{name}_Cockpit", (0.76, 1.15, 0.46), "B17_Glass", col,
             loc=(0, 2.15, fz + 0.38), parent=root, bevel=0.14)
    make_sphere(f"{name}_Turret", 0.28, "B17_Glass", col,
                loc=(0, 0.90, fz + 0.62), scale=(1.0, 1.0, 0.78), parent=root)

    # Straight tapered main wings
    for side in (-1, 1):
        bm = bmesh.new()
        x0, x1 = side * 0.42, side * 6.20
        z0, z1 = fz - 0.15, fz + 0.18
        t0, t1 = 0.26, 0.10
        r_ft = bm.verts.new((x0, 2.05, z0 + t0))
        r_bt = bm.verts.new((x0, -0.25, z0 + t0 * 0.7))
        r_fb = bm.verts.new((x0, 2.05, z0 - t0))
        r_bb = bm.verts.new((x0, -0.25, z0 - t0 * 0.7))
        t_ft = bm.verts.new((x1, 1.48, z1 + t1))
        t_bt = bm.verts.new((x1, 0.32, z1 + t1 * 0.7))
        t_fb = bm.verts.new((x1, 1.48, z1 - t1))
        t_bb = bm.verts.new((x1, 0.32, z1 - t1 * 0.7))
        bm.faces.new((r_ft, t_ft, t_bt, r_bt))
        bm.faces.new((r_fb, r_bb, t_bb, t_fb))
        bm.faces.new((r_ft, r_fb, t_fb, t_ft))
        bm.faces.new((r_bt, t_bt, t_bb, r_bb))
        bm.faces.new((t_ft, t_fb, t_bb, t_bt))
        bm.faces.new((r_ft, r_bt, r_bb, r_fb))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        _mesh_obj(f"{name}_Wing_{'R' if side > 0 else 'L'}", bm, "B17_Olive", col,
                  parent=root, smooth=False, bevel=0.05)
        make_box(f"{name}_WingStripe_{'R' if side > 0 else 'L'}", (0.42, 1.18, 0.26), "B17_Accent", col,
                 loc=(side * 5.35, 0.92, z1 - 0.03), parent=root, bevel=0.02, base_z=False)

    # FOUR propeller engines (fast smooth spin across Beat 4!)
    engine_xs = (-3.65, -1.95, 1.95, 3.65)
    for idx, ex in enumerate(engine_xs):
        ey = 2.05 if abs(ex) < 2.5 else 1.82
        ez = fz - 0.04 if abs(ex) < 2.5 else fz + 0.04
        make_cyl(f"{name}_Nacelle_{idx}", 0.30, 0.34, 1.25, "B17_Olive", col,
                 loc=(ex, ey - 0.65, ez), rot=(R(-90), 0, 0), parent=root, segs=18, bevel=0.02)
        make_cyl(f"{name}_Cowl_{idx}", 0.34, 0.31, 0.38, "B17_Engine", col,
                 loc=(ex, ey + 0.52, ez), rot=(R(-90), 0, 0), parent=root, segs=18, bevel=0.02)
        prop_hub = make_empty(f"{name}_PropHub_{idx}", col, loc=(ex, ey + 0.94, ez), parent=root)
        make_cyl(f"{name}_Spinner_{idx}", 0.12, 0.03, 0.22, "B17_Belly", col,
                 loc=(0, 0, 0), rot=(R(-90), 0, 0), parent=prop_hub, segs=12)
        for b_i in range(3):
            ang = R(b_i * 120 + idx * 25)
            blade = make_box(f"{name}_Blade_{idx}_{b_i}", (0.11, 0.03, 0.68), "B17_Prop", col,
                             loc=(0, 0.04, 0), rot=(0, ang, 0), parent=prop_hub, bevel=0.008, base_z=True)
            make_box(f"{name}_Tip_{idx}_{b_i}", (0.118, 0.038, 0.145), "B17_PropTip", col,
                     loc=(0, 0.0, 0.55), rot=(0, 0, 0), parent=blade, bevel=0.004, base_z=True)
        key_prop(prop_hub, "rotation_euler", spin_start, (0, R(idx * 30), 0))
        key_prop(prop_hub, "rotation_euler", spin_end, (0, R(idx * 30 + 360 * 6), 0))

    # ONE tall iconic B-17 vertical tail fin
    bm = bmesh.new()
    tx = 0.09
    pts_2d = [
        (-4.85, fz + 0.15), (-1.50, fz + 0.56), (-3.65, fz + 1.50),
        (-4.05, fz + 2.72), (-4.72, fz + 2.68), (-4.92, fz + 1.15),
    ]
    left_v = [bm.verts.new((-tx, y, z)) for y, z in pts_2d]
    right_v = [bm.verts.new((tx, y, z)) for y, z in pts_2d]
    bm.faces.new(left_v)
    bm.faces.new(list(reversed(right_v)))
    for i in range(len(pts_2d)):
        j = (i + 1) % len(pts_2d)
        bm.faces.new((left_v[i], right_v[i], right_v[j], left_v[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _mesh_obj(f"{name}_TailFin", bm, "B17_Olive", col, parent=root, smooth=False, bevel=0.03)
    make_box(f"{name}_TailBand", (0.21, 0.62, 0.24), "B17_Accent", col,
             loc=(0, -4.38, fz + 2.15), parent=root, bevel=0.015, base_z=False)

    # Horizontal tailplanes
    for side in (-1, 1):
        bm = bmesh.new()
        x0, x1 = side * 0.20, side * 2.35
        zt = fz + 0.16
        r_ft = bm.verts.new((x0, -3.55, zt + 0.09))
        r_bt = bm.verts.new((x0, -4.75, zt + 0.06))
        r_fb = bm.verts.new((x0, -3.55, zt - 0.09))
        r_bb = bm.verts.new((x0, -4.75, zt - 0.06))
        t_ft = bm.verts.new((x1, -3.95, zt + 0.05))
        t_bt = bm.verts.new((x1, -4.65, zt + 0.04))
        t_fb = bm.verts.new((x1, -3.95, zt - 0.05))
        t_bb = bm.verts.new((x1, -4.65, zt - 0.04))
        bm.faces.new((r_ft, t_ft, t_bt, r_bt))
        bm.faces.new((r_fb, r_bb, t_bb, t_fb))
        bm.faces.new((r_ft, r_fb, t_fb, t_ft))
        bm.faces.new((r_bt, t_bt, t_bb, r_bb))
        bm.faces.new((t_ft, t_fb, t_bb, t_bt))
        bm.faces.new((r_ft, r_bt, r_bb, r_fb))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        _mesh_obj(f"{name}_HStab_{'R' if side > 0 else 'L'}", bm, "B17_Olive", col,
                  parent=root, smooth=False, bevel=0.025)

    for sx in (-1.95, 1.95):
        make_cyl(f"{name}_Strut_{sx:.1f}", 0.07, 0.07, 1.05, "B17_Engine", col,
                 loc=(sx, 1.25, 0.35), parent=root, segs=12)
        make_cyl(f"{name}_Wheel_{sx:.1f}", 0.38, 0.38, 0.24, "Car_Wheel", col,
                 loc=(sx, 1.25, 0.38), rot=(0, R(90), 0), parent=root, segs=18, base_z=False)
    make_cyl(f"{name}_TailWheel", 0.18, 0.18, 0.12, "Car_Wheel", col,
             loc=(0, -4.30, 0.18), rot=(0, R(90), 0), parent=root, segs=14, base_z=False)
    make_cyl(f"{name}_TailStrut", 0.05, 0.05, 1.05, "B17_Engine", col,
             loc=(0, -4.30, 0.20), parent=root, segs=10)
    return root


# ---------------------------------------------------------------------------
# Camera & HUD Label Helpers
# ---------------------------------------------------------------------------
def make_camera(name, cam_col, lens=50.0, eye=(0, -10, 5), target=(0, 0, 0),
                dof_fstop=None):
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_fit = "VERTICAL"
    cam_data.sensor_height = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 300.0
    cam = bpy.data.objects.new(name, cam_data)
    cam.location = eye
    _link(cam, cam_col)

    tgt = make_empty(f"{name}_Target", cam_col, loc=target)
    con = cam.constraints.new("TRACK_TO", name="TrackTarget")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    if dof_fstop is not None:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_object = tgt
        cam_data.dof.aperture_fstop = dof_fstop
    return cam, tgt


def attach_hud_label(cam, col, text, name="HUD_Label", y_norm=0.835, x_norm=0.435):
    dist = 2.2
    lens = cam.data.lens
    half_h = dist * (cam.data.sensor_height * 0.5) / lens
    half_w = half_h * (1080.0 / 1920.0)
    cx = (x_norm - 0.5) * 2.0 * half_w
    cy = (y_norm - 0.5) * 2.0 * half_h

    plate_w = min(half_w * 1.40, 0.11 + len(text) * 0.052)
    plate_h = 0.135

    root = make_empty(name, col, loc=(cx, cy, -dist), rot=(0, 0, 0), parent=cam)
    make_box(f"{name}_Rim", (plate_w + 0.026, plate_h + 0.026, 0.012), "HUD_Rim", col,
             loc=(0, 0, -0.008), parent=root, bevel=0.004, base_z=False, shadow=False)
    make_box(f"{name}_Plate", (plate_w, plate_h, 0.014), "HUD_Plate", col,
             loc=(0, 0, 0.0), parent=root, bevel=0.004, base_z=False, shadow=False)
    make_3d_text(f"{name}_Text", text, "HUD_Text", col, size=0.068, extrude=0.004, bevel=0.001,
                 loc=(0, -0.005, 0.010), rot=(0, 0, 0), parent=root, shadow=False)
    return root


# ---------------------------------------------------------------------------
# Suburb Layout Generator (shared for Shot 1 & Shot 6 seamless loop!)
# ---------------------------------------------------------------------------
SUBURB_HOUSES = [
    (-4.8,  4.4,   0, "Wall_Cream",  "Roof_Rust",  "Door_Red",   1.00),
    (-1.4,  4.5,   0, "Wall_Yellow", "Roof_Slate", "Door_Teal",  0.96),
    ( 4.6,  4.4,   0, "Wall_Coral",  "Roof_Cedar", "Door_Brown", 1.00),
    ( 8.0,  4.5,   0, "Wall_Sage",   "Roof_Rust",  "Door_Red",   0.95),
    (-4.8, -4.4, 180, "Wall_Blue",   "Roof_Cedar", "Door_Red",   0.98),
    (-1.3, -4.5, 180, "Wall_Sage",   "Roof_Rust",  "Door_Brown", 1.02),
    ( 4.5, -4.4, 180, "Wall_Cream",  "Roof_Slate", "Door_Teal",  1.00),
    ( 8.0, -4.3, 180, "Wall_Yellow", "Roof_Green", "Door_Red",   0.96),
    (-8.2,  4.4,   0, "Wall_Blue",   "Roof_Slate", "Door_Brown", 0.96),
    (-8.2, -4.4, 180, "Wall_Coral",  "Roof_Cedar", "Door_Teal",  0.98),
    (-4.8,  8.8, 180, "Wall_Sage",   "Roof_Green", "Door_Red",   0.95),
    ( 4.6,  8.8, 180, "Wall_Cream",  "Roof_Rust",  "Door_Teal",  0.95),
    ( 8.2,  8.8, 180, "Wall_Yellow", "Roof_Slate", "Door_Brown", 0.96),
    (-1.4,  8.8, 180, "Wall_Coral",  "Roof_Cedar", "Door_Red",   0.95),
    ( 4.6, 12.6,   0, "Wall_Blue",   "Roof_Rust",  "Door_Teal",  0.95),
]

SUBURB_TREES = [
    (-6.6,  3.2, 0.95, "Foliage_A"), (-3.0,  3.1, 1.05, "Foliage_B"),
    ( 2.8,  3.2, 0.92, "Foliage_C"), ( 6.3,  3.1, 1.00, "Foliage_A"),
    (-6.4, -3.2, 1.00, "Foliage_B"), (-3.1, -3.1, 0.90, "Foliage_A"),
    ( 2.9, -3.2, 1.06, "Foliage_C"), ( 6.2, -3.1, 0.95, "Foliage_B"),
    (-2.8,  6.4, 1.02, "Foliage_C"), ( 6.4,  6.3, 0.98, "Foliage_A"),
    (-6.4,  6.2, 0.92, "Foliage_B"), (-0.2, -6.5, 1.05, "Foliage_A"),
    ( 5.8, -6.4, 0.94, "Foliage_C"), (-6.2, -6.4, 1.00, "Foliage_B"),
    (-9.4,  2.6, 0.96, "Foliage_A"), ( 9.4,  2.8, 1.02, "Foliage_C"),
    (-9.4, -2.6, 0.94, "Foliage_C"), ( 9.4, -2.8, 0.98, "Foliage_A"),
    ( 2.8, 10.6, 1.00, "Foliage_B"), ( 6.6, 11.2, 1.04, "Foliage_C"),
    ( 9.4,  7.0, 0.98, "Foliage_A"), ( 0.0, 11.4, 0.96, "Foliage_A"),
]

SUBURB_CARS = [
    (-3.2,  0.55,   0, "Car_Red",     0.85),
    ( 3.6, -0.55, 180, "Car_Teal",    0.85),
    ( 0.55, 3.8,   90, "Car_Mustard", 0.85),
    ( 1.95, -5.2, -90, "Car_Navy",    0.85),
]


def build_suburb_grid(prefix, col, win_mat="Window_Day", lamp_mat="Lamp_Globe_Day"):
    root = make_empty(f"{prefix}_Root", col)
    make_box(f"{prefix}_Lawn", (36.0, 36.0, 0.40), "Grass_Burlap", col,
             loc=(0, 0, -0.40), parent=root, bevel=0.04)

    for idx, (px, py) in enumerate([(-4.5, 5.2), (5.0, 5.2), (-4.5, -5.2), (5.0, -5.2)]):
        make_box(f"{prefix}_Patch_{idx}", (7.0, 5.4, 0.03), "Grass_Light", col,
                 loc=(px, py, 0.0), parent=root, bevel=0.01)

    make_box(f"{prefix}_RoadEW", (36.0, 2.50, 0.05), "Road_Tar", col, loc=(0, 0, 0.0), parent=root, bevel=0.01)
    make_box(f"{prefix}_RoadNS", (2.50, 36.0, 0.055), "Road_Tar", col, loc=(1.25, 0, 0.0), parent=root, bevel=0.01)

    # Painted white crosswalk bars at the intersection (instant miniature diorama charm!)
    for cw_i, off in enumerate((-0.78, -0.26, 0.26, 0.78)):
        make_box(f"{prefix}_CW_L_{cw_i}", (0.55, 0.22, 0.022), "Road_Stripe", col, loc=(-0.38, off, 0.052), parent=root)
        make_box(f"{prefix}_CW_R_{cw_i}", (0.55, 0.22, 0.022), "Road_Stripe", col, loc=( 2.88, off, 0.052), parent=root)
        make_box(f"{prefix}_CW_T_{cw_i}", (0.22, 0.55, 0.022), "Road_Stripe", col, loc=(1.25 + off,  1.62, 0.056), parent=root)
        make_box(f"{prefix}_CW_B_{cw_i}", (0.22, 0.55, 0.022), "Road_Stripe", col, loc=(1.25 + off, -1.62, 0.056), parent=root)

    for sy in (-1.58, 1.58):
        make_box(f"{prefix}_WalkEW_L_{sy:.1f}", (15.5, 0.62, 0.08), "Sidewalk", col, loc=(-8.0, sy, 0.0), parent=root, bevel=0.015)
        make_box(f"{prefix}_WalkEW_R_{sy:.1f}", (15.5, 0.62, 0.08), "Sidewalk", col, loc=(10.5, sy, 0.0), parent=root, bevel=0.015)
    for sx in (-0.33, 2.83):
        make_box(f"{prefix}_WalkNS_B_{sx:.1f}", (0.62, 15.0, 0.08), "Sidewalk", col, loc=(sx, -9.4, 0.0), parent=root, bevel=0.015)
        make_box(f"{prefix}_WalkNS_T_{sx:.1f}", (0.62, 15.0, 0.08), "Sidewalk", col, loc=(sx,  9.4, 0.0), parent=root, bevel=0.015)

    for dx in range(-12, 13, 2):
        if -1.0 <= dx <= 3.5:
            continue
        make_box(f"{prefix}_DashEW_{dx}", (0.95, 0.12, 0.025), "Road_Stripe", col, loc=(dx, 0, 0.048), parent=root, bevel=0.004)
    for dy in range(-12, 13, 2):
        if -2.2 <= dy <= 2.2:
            continue
        make_box(f"{prefix}_DashNS_{dy}", (0.12, 0.95, 0.025), "Road_Stripe", col, loc=(1.25, dy, 0.052), parent=root, bevel=0.004)

    houses = []
    for idx, (hx, hy, hrot, wmat, rmat, dmat, sc) in enumerate(SUBURB_HOUSES):
        h = build_bungalow(f"{prefix}_House_{idx:02d}", col, loc=(hx, hy, 0.02),
                           rot_z=R(hrot), scale=sc, wall_mat=wmat, roof_mat=rmat,
                           door_mat=dmat, win_mat=win_mat, parent=root)
        houses.append(h)
        py = hy - 1.55 if hrot == 0 else hy + 1.55
        if abs(hy) < 6.0:
            make_box(f"{prefix}_Path_{idx:02d}", (0.55, 1.35, 0.045), "Driveway", col,
                     loc=(hx, py, 0.015), parent=root, bevel=0.008)

    # Cozy corner streetlamps & hydrants
    for idx, (lx, ly) in enumerate([(-0.4, 1.65), (2.9, -1.65), (-5.8, -1.65), (6.0, 1.65)]):
        build_streetlamp(f"{prefix}_Lamp_{idx}", col, loc=(lx, ly, 0.06), lamp_mat=lamp_mat, parent=root)
    build_hydrant(f"{prefix}_Hydrant_0", col, loc=(-0.45, -1.72, 0.06), parent=root)
    build_hydrant(f"{prefix}_Hydrant_1", col, loc=( 2.95,  1.72, 0.06), parent=root)

    for idx, (fx, fy, flen) in enumerate([
        (-4.8, 2.25, 2.6), (-1.4, 2.25, 2.2), (4.6, 2.25, 2.6),
        (-4.8, -2.25, 2.6), (-1.3, -2.25, 2.2), (4.5, -2.25, 2.6),
    ]):
        build_picket_fence(f"{prefix}_Fence_{idx}", col, loc=(fx, fy, 0.02), length=flen, parent=root)

    for idx, (tx, ty, tsc, fmat) in enumerate(SUBURB_TREES):
        build_tree(f"{prefix}_Tree_{idx:02d}", col, loc=(tx, ty, 0.02),
                   scale=tsc, foliage_mat=fmat, seed=100 + idx, parent=root)

    for idx, (cx, cy, crot, cmat, csc) in enumerate(SUBURB_CARS):
        build_flat_fake_car(f"{prefix}_Car_{idx:02d}", col, loc=(cx, cy, 0.05),
                            rot_z=R(crot), car_mat=cmat, scale=csc, parent=root)

    return root, houses


# ---------------------------------------------------------------------------
# Beat Builders (with dynamic curved cameras, rich storytelling & SFX cues!)
# ---------------------------------------------------------------------------
def build_beat_01(beat, total_frames, cam_col, sfx_cues):
    """Beat 1: Sweeping crane arc push-in + subtle 'hollow prop tilt' hook on 'fake' + SEATTLE, 1942."""
    col = new_collection("Set_01_Suburb")
    _, houses = build_suburb_grid("S1", col, win_mat="Window_Day", lamp_mat="Lamp_Globe_Day")

    f0, f1 = beat["start_frame"], beat["end_frame"]
    # Frame 1 exact loop anchor (shared with end of Beat 6!)
    eye_start = (-7.5, -13.5, 14.5)
    tgt_start = (0.4, 0.5, 0.6)
    eye_mid = (-6.8, -10.4, 11.4)
    eye_end = (-3.6, -8.2, 8.8)
    tgt_end = (-0.4, 1.2, 0.7)

    cam, tgt = make_camera("Cam_Beat_01", cam_col, lens=46.0, eye=eye_start, target=tgt_start)
    key_prop(cam, "location", f0, eye_start)
    key_prop(cam, "location", beat_lerp(beat, 0.45), eye_mid)
    key_prop(cam, "location", f1, eye_end)
    key_prop(tgt, "location", f0, tgt_start)
    key_prop(tgt, "location", f1, tgt_end)

    # Visual scroll-stopper: right on "fake.", hero yellow house tilts subtly like a hollow prop!
    f_fake = max(f0 + 18, word_frame(beat, "fake", 0.72) - 4)
    hero_h = houses[1]  # yellow bungalow right near center
    key_prop(hero_h, "rotation_euler", f0, (0, 0, 0))
    key_prop(hero_h, "rotation_euler", f_fake, (0, 0, 0))
    key_prop(hero_h, "rotation_euler", min(f1 - 4, f_fake + 8), (R(-14), R(8), 0))
    key_prop(hero_h, "rotation_euler", f1, (R(-10), R(5), 0))
    key_prop(hero_h, "location", f0, tuple(hero_h.location))
    key_prop(hero_h, "location", f_fake, tuple(hero_h.location))
    key_prop(hero_h, "location", min(f1 - 4, f_fake + 8), (hero_h.location.x, hero_h.location.y, 0.42))
    key_prop(hero_h, "location", f1, (hero_h.location.x, hero_h.location.y, 0.30))

    lbl = attach_hud_label(cam, col, "SEATTLE, 1942", name="S1_Label")
    pop_in(lbl, f0 + 3, dur=7, overshoot=1.12)
    sfx_cues.append({"sfx": "wood_pop", "frame": f0 + 3, "gain": 0.42, "pitch": 1.05})
    sfx_cues.append({"sfx": "scale_reveal", "frame": f_fake, "gain": 0.55, "pitch": 1.18})

    set_beat_visibility(col, f0, f1, total_frames)
    return cam, {"eye_start": eye_start, "tgt_start": tgt_start, "lens": 46.0}


def build_beat_02(beat, total_frames, cam_col, sfx_cues):
    """Beat 2: Orbit close on tree turning to glowing chicken wire -> whip pullback to 6-ft ruler, house & figure."""
    col = new_collection("Set_02_WireTree")
    f0, f1 = beat["start_frame"], beat["end_frame"]

    make_box("S2_Lawn", (32.0, 32.0, 0.40), "Grass_Burlap", col, loc=(0, 3.0, -0.40), bevel=0.04)
    make_box("S2_Road", (32.0, 3.0, 0.05), "Road_Tar", col, loc=(0, -3.4, 0.0), bevel=0.01)
    make_box("S2_Walk", (32.0, 1.2, 0.08), "Sidewalk", col, loc=(0, -1.3, 0.0), bevel=0.015)

    # Soft distant blue-green hills + drifting clouds (kills sterile blank sky!)
    make_sphere("S2_Hill1", 9.0, "Hill_Far", col, loc=(-8.0, 22.0, -4.5), scale=(1.8, 0.8, 0.85), shadow=False)
    make_sphere("S2_Hill2", 8.5, "Hill_Far", col, loc=( 7.5, 24.0, -4.8), scale=(2.0, 0.8, 0.80), shadow=False)
    build_cloud("S2_Cloud1", col, loc=(-3.4, 15.0, 6.4), scale=1.35, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=1.6)
    build_cloud("S2_Cloud2", col, loc=( 3.2, 17.0, 5.2), scale=1.15, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=1.2)

    # Hero trio + chunky striped 6-ft measuring pole standing right beside roof peak!
    build_bungalow("S2_TinyHouse", col, loc=(-1.22, 0.35, 0.02), rot_z=R(14),
                   scale=0.84, wall_mat="Wall_Yellow", roof_mat="Roof_Rust", door_mat="Door_Red")
    ruler = build_height_ruler("S2_Ruler", col, loc=(-0.48, -0.42, 0.06), height=1.50)
    _, fig_head = build_faceless_figure("S2_Figure", col, loc=(0.18, -0.25, 0.06), rot_z=R(-12))
    build_tree("S2_HeroTree", col, loc=(1.18, 0.15, 0.02), scale=0.94,
               foliage_mat="Foliage_Hero_Fade", seed=7, wireframe_core=True)

    # Micro-life: figure gently tilts head sideways toward the tiny house as camera pulls back!
    f_wire = max(f0 + 6, word_frame(beat, "chicken", 0.16))
    f_pull = max(f_wire + 16, word_frame(beat, "most", 0.42))
    f_wide = min(f1 - 12, max(beat["mid_frame"], f_pull + 22))

    pop_in(ruler, f_pull + 4, dur=7, overshoot=1.18)
    key_prop(fig_head, "rotation_euler", f0, (0, 0, 0))
    key_prop(fig_head, "rotation_euler", f_pull, (0, 0, 0))
    key_prop(fig_head, "rotation_euler", f_wide + 8, (R(4), R(10), R(-12)))
    key_prop(fig_head, "rotation_euler", f1, (R(2), R(7), R(-8)))

    build_picket_fence("S2_FenceL", col, loc=(-3.8, -0.4, 0.02), length=2.4)
    build_picket_fence("S2_FenceR", col, loc=(3.4, 0.4, 0.02), length=2.4)
    build_streetlamp("S2_Lamp", col, loc=(-2.6, -1.2, 0.06))
    build_bungalow("S2_BgHouse1", col, loc=(-4.6, 5.4, 0.02), rot_z=R(-8),
                   scale=0.90, wall_mat="Wall_Blue", roof_mat="Roof_Slate", door_mat="Door_Brown")
    build_bungalow("S2_BgHouse2", col, loc=(4.2, 5.6, 0.02), rot_z=R(14),
                   scale=0.90, wall_mat="Wall_Cream", roof_mat="Roof_Cedar", door_mat="Door_Teal")
    build_tree("S2_BgTree1", col, loc=(-2.7, 4.4, 0.02), scale=0.95, foliage_mat="Foliage_C", seed=21)
    build_tree("S2_BgTree2", col, loc=(2.6, 4.2, 0.02), scale=1.0, foliage_mat="Foliage_B", seed=22)

    # Canopy X-ray fade + brief cool wire highlight pulse right on "chicken wire"!
    alpha_sock = MAT_CACHE["Foliage_Hero_Fade"].node_tree.nodes["Principled BSDF"].inputs["Alpha"]
    key_socket(alpha_sock, f0, 1.0)
    key_socket(alpha_sock, f_wire - 2, 1.0)
    key_socket(alpha_sock, f_wire + 16, 0.26)
    key_socket(alpha_sock, f1, 0.26)

    wire_em = MAT_CACHE["Chicken_Wire"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    key_socket(wire_em, f_wire - 2, 0.0)
    key_socket(wire_em, f_wire + 12, 0.45)
    key_socket(wire_em, f_wire + 32, 0.10)

    # Dynamic curved orbit around hero tree -> snappy pullback onto full trio inside safe area!
    eye_close1 = (2.15, -2.45, 1.65)
    eye_close2 = (0.75, -2.95, 1.75)
    tgt_close = (1.18, 0.15, 1.42)
    eye_wide = (0.30, -13.20, 2.60)
    tgt_wide = (0.28, 0.20, 1.05)

    cam, tgt = make_camera("Cam_Beat_02", cam_col, lens=39.0, eye=eye_close1, target=tgt_close)
    key_prop(cam, "location", f0, eye_close1)
    key_prop(cam, "location", f_pull - 4, eye_close2)
    key_prop(cam, "location", f_wide, eye_wide)
    key_prop(cam, "location", f1, (-0.15, -13.60, 2.75))

    key_prop(tgt, "location", f0, tgt_close)
    key_prop(tgt, "location", f_pull - 4, (1.05, 0.15, 1.38))
    key_prop(tgt, "location", f_wide, tgt_wide)
    key_prop(tgt, "location", f1, (0.25, 0.20, 1.04))

    lbl = attach_hud_label(cam, col, "6 FT OR LESS", name="S2_Label")
    pop_in(lbl, min(beat["mid_frame"] - 8, f_pull), dur=7, overshoot=1.14)

    sfx_cues.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.45, "pitch": 1.05})
    sfx_cues.append({"sfx": "wire_shimmer", "frame": f_wire - 2, "gain": 0.58, "pitch": 1.0})
    sfx_cues.append({"sfx": "scale_reveal", "frame": f_pull - 2, "gain": 0.62, "pitch": 0.96})
    sfx_cues.append({"sfx": "wood_pop", "frame": f_pull + 4, "gain": 0.45, "pitch": 1.22})

    set_beat_visibility(col, f0, f1, total_frames)
    return cam


def build_beat_03(beat, total_frames, cam_col, sfx_cues):
    """Beat 3: Sweeping street-level curve past propped plywood fake cars -> swaying SYNTHETIC ST / BURLAP BLVD."""
    col = new_collection("Set_03_Signs")
    f0, f1 = beat["start_frame"], beat["end_frame"]

    make_box("S3_Lawn", (32.0, 34.0, 0.40), "Grass_Burlap", col, loc=(0, 5.0, -0.40), bevel=0.04)
    make_box("S3_Road", (3.8, 30.0, 0.05), "Road_Tar", col, loc=(-0.2, 4.0, 0.0), bevel=0.01)
    make_box("S3_CrossRoad", (30.0, 3.2, 0.052), "Road_Tar", col, loc=(0, 8.2, 0.0), bevel=0.01)
    for dy in range(-4, 16, 2):
        if 6.0 <= dy <= 10.0:
            continue
        make_box(f"S3_Dash_{dy}", (0.14, 0.95, 0.025), "Road_Stripe", col, loc=(-0.2, dy, 0.050), bevel=0.004)
    # Crisp painted crosswalk right in front of the street sign intersection!
    for i, off in enumerate((-1.2, -0.55, 0.10, 0.75)):
        make_box(f"S3_CW_{i}", (0.34, 0.85, 0.022), "Road_Stripe", col, loc=(off, 6.15, 0.052))

    make_box("S3_WalkL", (1.2, 22.0, 0.08), "Sidewalk", col, loc=(-2.7, 1.0, 0.0), bevel=0.015)
    make_box("S3_WalkR", (1.2, 13.0, 0.08), "Sidewalk", col, loc=(2.3, 0.0, 0.0), bevel=0.015)

    # Stylized clouds & distant horizon hills
    make_sphere("S3_Hill1", 9.0, "Hill_Far", col, loc=(-6.0, 26.0, -4.6), scale=(2.0, 0.8, 0.85), shadow=False)
    build_cloud("S3_Cloud1", col, loc=(-3.6, 18.0, 7.2), scale=1.4, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=1.8)
    build_cloud("S3_Cloud2", col, loc=( 3.8, 21.0, 6.0), scale=1.2, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=1.4)

    # Flattened fake plywood cars WITH visible angled wooden prop-easels!
    build_flat_fake_car("S3_Car1", col, loc=(-1.15, -0.6, 0.05), rot_z=R(80), car_mat="Car_Red", scale=1.05, show_easel=True)
    build_flat_fake_car("S3_Car2", col, loc=( 0.92,  2.1, 0.05), rot_z=R(-82), car_mat="Car_Mustard", scale=1.02, show_easel=True)
    build_flat_fake_car("S3_Car3", col, loc=(-1.08,  4.4, 0.05), rot_z=R(84), car_mat="Car_Teal", scale=1.06, show_easel=True)
    build_hydrant("S3_Hydrant", col, loc=(1.95, 5.2, 0.08))
    build_streetlamp("S3_LampL", col, loc=(-2.4, 5.4, 0.08))

    # Hero Crossed Street Signpost
    sign_root = make_empty("S3_SignPost", col, loc=(0.35, 6.20, 0.06))
    make_cyl("S3_PostBase", 0.14, 0.10, 0.32, "Sign_Post", col, loc=(0, 0, 0.0), parent=sign_root, segs=16, bevel=0.015)
    make_cyl("S3_PostPole", 0.052, 0.048, 2.82, "Sign_Post", col, loc=(0, 0, 0.28), parent=sign_root, segs=16)
    make_sphere("S3_PostCap", 0.088, "Sign_Post", col, loc=(0, 0, 3.12), parent=sign_root, segs=16)

    def make_sign_blade(bname, label, z_pos, yaw_deg):
        br = make_empty(bname, col, loc=(0, 0, z_pos), rot=(0, 0, R(yaw_deg)), parent=sign_root)
        bw, bh = 1.92, 0.34
        make_cyl(f"{bname}_Collar", 0.072, 0.072, 0.14, "Sign_Post", col, loc=(0, 0, -0.07), parent=br, segs=14)
        make_box(f"{bname}_Mount", (0.16, 0.10, 0.12), "Sign_Post", col, loc=(0, -0.045, 0.0), parent=br, bevel=0.01, base_z=False)
        make_box(f"{bname}_Rim", (bw + 0.06, 0.045, bh + 0.06), "Sign_Border", col, loc=(0, -0.080, 0), parent=br, bevel=0.014, base_z=False)
        make_box(f"{bname}_Plate", (bw, 0.045, bh), "Sign_Plate", col, loc=(0, -0.108, 0), parent=br, bevel=0.014, base_z=False)
        make_3d_text(f"{bname}_Text", label, "Sign_Text", col, size=0.170, extrude=0.012,
                     bevel=0.002, loc=(0, -0.136, -0.01), rot=(R(90), 0, 0), parent=br, shadow=False)
        return br

    b_syn = make_sign_blade("S3_Blade_Syn", "SYNTHETIC ST", z_pos=2.68, yaw_deg=15)
    b_bur = make_sign_blade("S3_Blade_Bur", "BURLAP BLVD", z_pos=2.22, yaw_deg=-19)

    # Playful wooden sign swing/settle right as camera arrives on "Synthetic" / "Burlap"!
    f_mid_glide = word_frame(beat, "street", 0.34)
    f_signs = max(f_mid_glide + 16, word_frame(beat, "synthetic", 0.52))
    f_burlap = max(f_signs + 14, word_frame(beat, "burlap", 0.72))

    for blade, base_y, trig in ((b_syn, 15, f_signs), (b_bur, -19, f_burlap)):
        key_prop(blade, "rotation_euler", f0, (0, 0, R(base_y)))
        key_prop(blade, "rotation_euler", trig - 2, (0, 0, R(base_y)))
        key_prop(blade, "rotation_euler", min(f1 - 4, trig + 6), (0, R(4), R(base_y + 10)))
        key_prop(blade, "rotation_euler", min(f1 - 2, trig + 13), (0, R(-2), R(base_y - 4)))
        key_prop(blade, "rotation_euler", f1, (0, 0, R(base_y)))

    build_bungalow("S3_BgH1", col, loc=(-4.6, 4.2, 0.02), rot_z=R(-90), scale=0.95,
                   wall_mat="Wall_Cream", roof_mat="Roof_Rust", door_mat="Door_Red")
    build_bungalow("S3_BgH2", col, loc=( 4.4, 3.6, 0.02), rot_z=R(90), scale=0.95,
                   wall_mat="Wall_Blue", roof_mat="Roof_Slate", door_mat="Door_Teal")
    build_bungalow("S3_BgH3", col, loc=(-2.2, 11.8, 0.02), rot_z=R(0), scale=1.0,
                   wall_mat="Wall_Coral", roof_mat="Roof_Cedar", door_mat="Door_Brown")
    build_bungalow("S3_BgH4", col, loc=( 3.2, 11.8, 0.02), rot_z=R(0), scale=1.0,
                   wall_mat="Wall_Yellow", roof_mat="Roof_Green", door_mat="Door_Red")
    build_tree("S3_BgT1", col, loc=(-3.6, 9.6, 0.02), scale=1.05, foliage_mat="Foliage_A", seed=31)
    build_tree("S3_BgT2", col, loc=( 3.8, 9.5, 0.02), scale=1.05, foliage_mat="Foliage_B", seed=32)
    build_tree("S3_BgT3", col, loc=( 0.6, 12.2, 0.02), scale=1.10, foliage_mat="Foliage_C", seed=33)
    build_picket_fence("S3_FenceL", col, loc=(-3.2, 1.5, 0.02), length=4.2, rot_z=R(90))
    build_picket_fence("S3_FenceR", col, loc=( 3.0, 1.0, 0.02), length=4.2, rot_z=R(90))

    # Sweeping curved street-level dolly with subtle miniature DOF!
    cam, tgt = make_camera("Cam_Beat_03", cam_col, lens=40.0, eye=(-0.65, -3.40, 0.68),
                           target=(-0.45, 1.80, 0.55), dof_fstop=5.6)
    key_prop(cam, "location", f0,          (-0.65, -3.40, 0.68))
    key_prop(cam, "location", f_mid_glide, ( 0.55, -0.50, 1.18))
    key_prop(cam, "location", f_signs,     ( 0.42, -0.05, 1.98))
    key_prop(cam, "location", f1,          ( 0.65,  0.35, 2.12))

    key_prop(tgt, "location", f0,          (-0.45,  1.60, 0.58))
    key_prop(tgt, "location", f_mid_glide, ( 0.35,  5.60, 1.55))
    key_prop(tgt, "location", f_signs,     ( 0.52,  6.20, 2.02))
    key_prop(tgt, "location", f1,          ( 0.55,  6.20, 2.08))

    sfx_cues.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.44, "pitch": 1.08})
    sfx_cues.append({"sfx": "car_swoosh", "frame": f0 + 12, "gain": 0.46, "pitch": 1.0})
    sfx_cues.append({"sfx": "sign_clack", "frame": f_signs, "gain": 0.52, "pitch": 1.05})
    sfx_cues.append({"sfx": "sign_clack", "frame": f_burlap, "gain": 0.48, "pitch": 0.92})

    set_beat_visibility(col, f0, f1, total_frames)
    return cam


def build_beat_04(beat, total_frames, cam_col, sfx_cues):
    """Beat 4: Dramatic lid fling open on 'Underneath' -> dive into warm lit twin-B17 factory bay!"""
    col = new_collection("Set_04_FactoryLid")
    f0, f1 = beat["start_frame"], beat["end_frame"]

    bay_z = -6.2
    make_box("S4_FactoryFloor", (20.0, 20.0, 0.5), "Factory_Floor", col, loc=(0, 0, bay_z - 0.5), bevel=0.02)
    for sx in (-6.6, 6.6):
        make_box(f"S4_StripeX_{sx:.1f}", (0.24, 11.6, 0.03), "Factory_Stripe", col, loc=(sx, 0, bay_z))
    for sy in (-5.6, 5.6):
        make_box(f"S4_StripeY_{sy:.1f}", (13.6, 0.24, 0.03), "Factory_Stripe", col, loc=(0, sy, bay_z))
    # Subtle centerline guide stripes inside assembly bay
    for dx in (-4.5, -1.5, 1.5, 4.5):
        make_box(f"S4_BayDash_{dx:.1f}", (1.3, 0.18, 0.025), "Factory_Stripe", col, loc=(dx, -4.6, bay_z))

    wall_h = 6.2
    make_box("S4_WallBack",  (20.0, 0.8, wall_h), "Factory_Wall", col, loc=(0,  7.9, bay_z), bevel=0.02)
    make_box("S4_WallFront", (20.0, 0.8, wall_h), "Factory_Wall", col, loc=(0, -7.9, bay_z), bevel=0.02)
    make_box("S4_WallLeft",  (0.8, 16.6, wall_h), "Factory_Wall", col, loc=(-7.9, 0, bay_z), bevel=0.02)
    make_box("S4_WallRight", (0.8, 16.6, wall_h), "Factory_Wall", col, loc=( 7.9, 0, bay_z), bevel=0.02)

    for px in (-7.2, -3.6, 0.0, 3.6, 7.2):
        make_box(f"S4_ColBack_{px:.1f}", (0.45, 0.45, wall_h), "Factory_Truss", col, loc=(px, 7.35, bay_z), bevel=0.02)
    for py in (-5.0, 0.0, 5.0):
        make_box(f"S4_ColL_{py:.1f}", (0.45, 0.45, wall_h), "Factory_Truss", col, loc=(-7.35, py, bay_z), bevel=0.02)
        make_box(f"S4_ColR_{py:.1f}", (0.45, 0.45, wall_h), "Factory_Truss", col, loc=( 7.35, py, bay_z), bevel=0.02)
    # Industrial gantry crossbeam along back wall
    make_box("S4_GantryBeam", (15.2, 0.45, 0.55), "Factory_Truss", col, loc=(0, 7.0, -1.35), bevel=0.02)

    # Real CC0 wooden crates & red rolling tool cart inside factory bay
    place_cc0("kenney_pirate__crate", col, loc=(-5.4, 4.4, bay_z), rot_z_deg=14, target_height_m=0.95, name="S4_Crate1")
    place_cc0("kenney_pirate__crate", col, loc=(-4.2, 4.9, bay_z), rot_z_deg=-8, target_height_m=0.85, name="S4_Crate2")
    place_cc0("kenney_pirate__crate", col, loc=( 5.2, 4.5, bay_z), rot_z_deg=-18, target_height_m=0.95, name="S4_Crate3")
    make_box("S4_ToolCart", (1.0, 0.6, 0.85), "Hydrant_Red", col, loc=(4.8, -3.6, bay_z), rot=(0, 0, R(22)), bevel=0.03)

    # Warm back-wall sconces + dramatic amber key light into cool factory shadows!
    for idx, (lx, ly, lz) in enumerate([(-4.5, 6.8, -1.6), (0.0, 6.8, -1.6), (4.5, 6.8, -1.6)]):
        make_box(f"S4_LampArm_{idx}", (0.14, 0.85, 0.14), "Factory_Truss", col, loc=(lx, ly + 0.35, lz + 0.25), bevel=0.01)
        make_cyl(f"S4_LampShade_{idx}", 0.46, 0.16, 0.24, "Factory_Lamp_Shade", col, loc=(lx, ly, lz), segs=16)
        make_sphere(f"S4_LampBulb_{idx}", 0.20, "Factory_Lamp_Glow", col, loc=(lx, ly, lz - 0.06))
        ld = bpy.data.lights.new(f"S4_BayLight_{idx}", type="POINT")
        ld.color = (1.0, 0.78, 0.46)
        ld.energy = 2100.0
        ld.shadow_soft_size = 1.4
        lo = bpy.data.objects.new(f"S4_BayLight_{idx}", ld)
        lo.location = (lx, ly - 1.2, lz - 0.5)
        _link(lo, col)

    ld_fill = bpy.data.lights.new("S4_BayKey", type="AREA")
    ld_fill.color = (1.0, 0.82, 0.54)
    ld_fill.energy = 3200.0
    ld_fill.size = 8.0
    lo_fill = bpy.data.objects.new("S4_BayKey", ld_fill)
    lo_fill.location = (-2.0, -1.5, -0.4)
    lo_fill.rotation_euler = (R(15), R(-10), 0)
    _link(lo_fill, col)

    # HERO B-17 BOMBER front-and-center on factory floor!
    build_b17_bomber("S4_B17", col, loc=(-0.55, -0.35, bay_z), rot_z=R(-34), scale=0.78,
                     spin_start=f0, spin_end=f1)
    # Second partial B-17 nose tucked at far back-right bay (sells "massive assembly line"!)
    build_b17_bomber("S4_B17_Bg", col, loc=(6.0, 6.2, bay_z), rot_z=R(-124), scale=0.66,
                     spin_start=f0, spin_end=f1)

    # Surrounding fixed rooftop border + outer neighborhood props
    make_box("S4_RimFront", (36.0, 10.5, 0.55), "Grass_Burlap", col, loc=(0, -12.75, -0.55), bevel=0.03)
    make_box("S4_RimBack",  (36.0, 10.5, 0.55), "Grass_Burlap", col, loc=(0,  12.75, -0.55), bevel=0.03)
    make_box("S4_RimLeft",  (10.5, 15.0, 0.55), "Grass_Burlap", col, loc=(-12.75, 0, -0.55), bevel=0.03)
    make_box("S4_RimRight", (10.5, 15.0, 0.55), "Grass_Burlap", col, loc=( 12.75, 0, -0.55), bevel=0.03)
    make_box("S4_OuterRoadL", (10.5, 2.4, 0.05), "Road_Tar", col, loc=(-12.75, 0, 0.0))
    make_box("S4_OuterRoadR", (10.5, 2.4, 0.05), "Road_Tar", col, loc=( 12.75, 0, 0.0))
    build_bungalow("S4_OuterH1", col, loc=(-10.2, -3.6, 0.02), rot_z=R(180), scale=0.95,
                   wall_mat="Wall_Blue", roof_mat="Roof_Slate", door_mat="Door_Red")
    build_bungalow("S4_OuterH2", col, loc=( 10.2, -3.6, 0.02), rot_z=R(180), scale=0.95,
                   wall_mat="Wall_Coral", roof_mat="Roof_Cedar", door_mat="Door_Teal")
    build_tree("S4_OuterT1", col, loc=(-9.4, 3.0, 0.02), scale=1.0, foliage_mat="Foliage_A", seed=41)
    build_tree("S4_OuterT2", col, loc=( 9.4, 3.0, 0.02), scale=1.0, foliage_mat="Foliage_B", seed=42)

    # HINGED SQUARE SUBURB LID
    lid_hinge = make_empty("S4_LidHinge", col, loc=(0.0, 7.5, 0.0))
    make_box("S4_LidBase", (15.0, 15.0, 0.35), "Wood_Trim", col, loc=(0, -7.5, -0.35), parent=lid_hinge, bevel=0.03)
    make_box("S4_LidLawn", (14.9, 14.9, 0.14), "Grass_Burlap", col, loc=(0, -7.5, -0.02), parent=lid_hinge, bevel=0.02)
    make_box("S4_LidRoad", (14.9, 2.4, 0.05), "Road_Tar", col, loc=(0, -7.5, 0.12), parent=lid_hinge)
    for dx in (-5.0, -2.5, 0.0, 2.5, 5.0):
        make_box(f"S4_LidDash_{dx:.1f}", (1.0, 0.12, 0.02), "Road_Stripe", col, loc=(dx, -7.5, 0.17), parent=lid_hinge)
    for tx in (-5.0, 0.0, 5.0):
        make_box(f"S4_LidRibX_{tx:.1f}", (0.35, 14.6, 0.32), "Wood_Crate", col, loc=(tx, -7.5, -0.66), parent=lid_hinge, bevel=0.02)
    for ty in (-12.5, -7.5, -2.5):
        make_box(f"S4_LidRibY_{ty:.1f}", (14.6, 0.35, 0.32), "Wood_Crate", col, loc=(0, ty, -0.66), parent=lid_hinge, bevel=0.02)
    build_bungalow("S4_LidH1", col, loc=(-4.2, -3.8, 0.12), rot_z=R(0), scale=0.95,
                   wall_mat="Wall_Cream", roof_mat="Roof_Rust", door_mat="Door_Red", parent=lid_hinge)
    build_bungalow("S4_LidH2", col, loc=( 0.4, -3.8, 0.12), rot_z=R(0), scale=0.95,
                   wall_mat="Wall_Yellow", roof_mat="Roof_Slate", door_mat="Door_Teal", parent=lid_hinge)
    build_bungalow("S4_LidH3", col, loc=( 4.4, -3.8, 0.12), rot_z=R(0), scale=0.95,
                   wall_mat="Wall_Sage", roof_mat="Roof_Cedar", door_mat="Door_Brown", parent=lid_hinge)
    build_bungalow("S4_LidH4", col, loc=(-3.6, -11.2, 0.12), rot_z=R(180), scale=0.95,
                   wall_mat="Wall_Coral", roof_mat="Roof_Rust", door_mat="Door_Red", parent=lid_hinge)
    build_bungalow("S4_LidH5", col, loc=( 3.2, -11.2, 0.12), rot_z=R(180), scale=0.95,
                   wall_mat="Wall_Blue", roof_mat="Roof_Green", door_mat="Door_Teal", parent=lid_hinge)
    for idx, (tx, ty) in enumerate([(-6.0, -4.8), (2.4, -4.6), (-0.8, -11.4), (5.8, -10.8)]):
        build_tree(f"S4_LidT_{idx}", col, loc=(tx, ty, 0.12), scale=0.95,
                   foliage_mat="Foliage_A" if idx % 2 == 0 else "Foliage_B", seed=50 + idx, parent=lid_hinge)
    build_flat_fake_car("S4_LidCar", col, loc=(-1.2, -7.2, 0.17), rot_z=R(0), car_mat="Car_Red", scale=0.88, parent=lid_hinge)

    # Snappy spring-fling lid reveal right on "Underneath"!
    f_lid = max(f0 + 5, word_frame(beat, "underneath", 0.16) - 3)
    f_open = min(beat["mid_frame"] - 6, f_lid + 30)
    key_prop(lid_hinge, "rotation_euler", f0,          (R(0), 0, 0))
    key_prop(lid_hinge, "rotation_euler", f_lid,       (R(0), 0, 0))
    key_prop(lid_hinge, "rotation_euler", f_open,      (R(68), 0, 0))
    key_prop(lid_hinge, "rotation_euler", f_open + 10, (R(59), 0, 0))
    key_prop(lid_hinge, "rotation_euler", f_open + 18, (R(62), 0, 0))
    key_prop(lid_hinge, "rotation_euler", f1,          (R(62), 0, 0))

    # Dramatic crane-dive into the glowing factory bay while keeping full B-17 in safe zone!
    cam, tgt = make_camera("Cam_Beat_04", cam_col, lens=37.0, eye=(-4.4, -20.8, 16.8),
                           target=(0.6, 0.4, -1.2), dof_fstop=6.4)
    key_prop(cam, "location", f0,     (-4.4, -20.8, 16.8))
    key_prop(cam, "location", f_open, (-3.2, -19.2, 15.0))
    key_prop(cam, "location", f1,     (-0.8, -17.5, 13.8))

    key_prop(tgt, "location", f0,     (0.6, 0.4, -1.0))
    key_prop(tgt, "location", f_open, (1.0, 0.3, -2.6))
    key_prop(tgt, "location", f1,     (1.0, 0.1, -3.1))

    sfx_cues.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.45, "pitch": 0.92})
    sfx_cues.append({"sfx": "lid_reveal", "frame": f_lid, "gain": 0.85, "pitch": 1.0})
    sfx_cues.append({"sfx": "factory_hum", "frame": f_lid + 14, "gain": 0.34, "pitch": 1.0})

    set_beat_visibility(col, f0, f1, total_frames)
    return cam


def build_beat_05(beat, total_frames, cam_col, sfx_cues):
    """Beat 5: Sweeping 36° orbit around bare flat factory roof as suburb pops up rapidly with wood-pop SFX!"""
    col = new_collection("Set_05_RoofBuild")
    f0, f1 = beat["start_frame"], beat["end_frame"]

    make_box("S5_Ground", (48.0, 48.0, 0.4), "Factory_Floor", col, loc=(0, 0, -4.4), bevel=0.02)
    make_box("S5_PlantBody", (20.0, 18.0, 4.0), "Factory_Wall", col, loc=(0, 0, -4.0), bevel=0.05)
    make_box("S5_RoofDeck",  (19.6, 17.6, 0.16), "Factory_Roof", col, loc=(0, 0, -0.08), bevel=0.02)
    make_box("S5_RimF", (20.2, 0.35, 0.36), "Factory_Truss", col, loc=(0, -9.0, -0.02), bevel=0.02)
    make_box("S5_RimB", (20.2, 0.35, 0.36), "Factory_Truss", col, loc=(0,  9.0, -0.02), bevel=0.02)
    make_box("S5_RimL", (0.35, 18.2, 0.36), "Factory_Truss", col, loc=(-10.0, 0, -0.02), bevel=0.02)
    make_box("S5_RimR", (0.35, 18.2, 0.36), "Factory_Truss", col, loc=( 10.0, 0, -0.02), bevel=0.02)

    for wx in (-7.2, -4.4, -1.6, 1.6, 4.4, 7.2):
        make_box(f"S5_FactWin_{wx:.1f}", (2.0, 0.12, 1.5), "Skylight_Glass", col, loc=(wx, -9.02, -2.5), bevel=0.02)
    for wy in (-6.0, -2.0, 2.0, 6.0):
        make_box(f"S5_FactWinL_{wy:.1f}", (0.12, 2.4, 1.5), "Skylight_Glass", col, loc=(-10.02, wy, -2.5), bevel=0.02)
    for idx, (vx, vy) in enumerate([(-6.5, 5.5), (0.0, 5.5), (6.5, 5.5), (-6.5, -5.5), (6.5, -5.5)]):
        make_box(f"S5_Skylight_{idx}", (2.4, 1.2, 0.28), "Skylight_Glass", col, loc=(vx, vy, 0.08), bevel=0.02)

    build_cloud("S5_Cloud1", col, loc=(-1.5, 17.5, 5.2), scale=1.9, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=2.4)
    build_cloud("S5_Cloud2", col, loc=( 7.5, 19.5, 4.0), scale=1.6, mat_name="Cloud_Day", f0=f0, f1=f1, drift_x=1.8)

    sfx_cues.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.46, "pitch": 1.04})

    # Rapid-fire rhythmic pop-ins with ascending/varied marimba wood-pop SFX!
    pop_idx = 0
    def reg_pop(obj, frac, dur=6, overshoot=1.20, end_scale=(1.0, 1.0, 1.0), gain=0.38):
        nonlocal pop_idx
        fr = beat_lerp(beat, frac)
        pop_in(obj, fr, dur=dur, overshoot=overshoot, end_scale=end_scale)
        # Musical pentatonic pitch staircase so rapid builds sound joyful & addictive!
        scale_notes = (0.85, 0.95, 1.06, 1.19, 1.33, 1.49)
        sfx_cues.append({"sfx": "wood_pop", "frame": fr, "gain": gain, "pitch": scale_notes[pop_idx % len(scale_notes)]})
        pop_idx += 1

    for gname, (gx, gy), (gw, gd), frac in [
        ("S5_Grass_1", (-5.0, -4.6), (8.6, 6.8), 0.10),
        ("S5_Grass_2", ( 5.0, -4.6), (8.6, 6.8), 0.17),
        ("S5_Grass_3", (-5.0,  4.6), (8.6, 6.8), 0.56),
        ("S5_Grass_4", ( 5.0,  4.6), (8.6, 6.8), 0.62),
    ]:
        reg_pop(make_box(gname, (gw, gd, 0.12), "Grass_Burlap", col, loc=(gx, gy, 0.08), bevel=0.02),
                frac, dur=7, overshoot=1.06, gain=0.32)

    for sname, (sx, sy), (sw, sd), frac in [
        ("S5_Rd_1", (-4.8, 0.0), (9.2, 2.3), 0.14),
        ("S5_Rd_2", ( 4.8, 0.0), (9.2, 2.3), 0.21),
        ("S5_Rd_3", ( 0.0, -4.4), (2.3, 8.2), 0.25),
        ("S5_Rd_4", ( 0.0,  4.4), (2.3, 8.2), 0.53),
    ]:
        reg_pop(make_box(sname, (sw, sd, 0.14), "Road_Tar", col, loc=(sx, sy, 0.10), bevel=0.015),
                frac, dur=6, overshoot=1.05, gain=0.30)

    for idx, (hx, hy, hrot, wmat, rmat, dmat, frac) in enumerate([
        (-5.6, -3.8, 180, "Wall_Cream",  "Roof_Rust",  "Door_Red",   0.28),
        (-2.6, -3.8, 180, "Wall_Yellow", "Roof_Slate", "Door_Teal",  0.34),
        ( 3.2, -3.8, 180, "Wall_Coral",  "Roof_Cedar", "Door_Brown", 0.40),
        (-5.6,  3.8,   0, "Wall_Blue",   "Roof_Cedar", "Door_Red",   0.46),
        (-2.6,  3.8,   0, "Wall_Sage",   "Roof_Rust",  "Door_Teal",  0.50),
        ( 6.4, -3.8, 180, "Wall_Yellow", "Roof_Green", "Door_Red",   0.65),
        ( 3.2,  3.8,   0, "Wall_Cream",  "Roof_Slate", "Door_Brown", 0.70),
        ( 6.4,  3.8,   0, "Wall_Coral",  "Roof_Rust",  "Door_Teal",  0.75),
    ]):
        h = build_bungalow(f"S5_House_{idx:02d}", col, loc=(hx, hy, 0.20),
                           rot_z=R(hrot), scale=0.92, wall_mat=wmat, roof_mat=rmat, door_mat=dmat)
        reg_pop(h, frac, dur=6, overshoot=1.22, end_scale=tuple(h.scale), gain=0.44)

    for idx, (tx, ty, fmat, frac) in enumerate([
        (-7.4, -2.5, "Foliage_A", 0.37), (-4.0, -5.8, "Foliage_B", 0.43),
        ( 1.8, -5.6, "Foliage_C", 0.48), (-7.4,  2.5, "Foliage_B", 0.59),
        (-4.0,  5.8, "Foliage_A", 0.67), ( 4.8, -5.6, "Foliage_A", 0.73),
        ( 1.8,  5.8, "Foliage_C", 0.78), ( 4.8,  5.8, "Foliage_B", 0.81),
        ( 8.0,  2.5, "Foliage_A", 0.84), ( 8.0, -2.5, "Foliage_C", 0.87),
    ]):
        t = build_tree(f"S5_Tree_{idx:02d}", col, loc=(tx, ty, 0.20), scale=0.95,
                       foliage_mat=fmat, seed=60 + idx)
        reg_pop(t, frac, dur=5, overshoot=1.22, end_scale=tuple(t.scale), gain=0.30)

    for idx, (cx, cy, crot, cmat, frac) in enumerate([
        (-4.2, 0.45, 0, "Car_Red", 0.52),
        ( 4.2, -0.45, 180, "Car_Teal", 0.76),
        ( 0.45, 3.6, 90, "Car_Mustard", 0.83),
    ]):
        c = build_flat_fake_car(f"S5_Car_{idx}", col, loc=(cx, cy, 0.24),
                                rot_z=R(crot), car_mat=cmat, scale=0.88)
        reg_pop(c, frac, dur=5, overshoot=1.18, end_scale=tuple(c.scale), gain=0.32)

    # Dynamic sweeping 36° orbit around Boeing Plant 2 roof with miniature DOF!
    cam, tgt = make_camera("Cam_Beat_05", cam_col, lens=44.0, eye=(-13.2, -16.8, 15.8),
                           target=(0.5, 0.8, -0.4), dof_fstop=6.4)
    key_prop(cam, "location", f0, (-13.2, -16.8, 15.8))
    key_prop(cam, "location", beat_lerp(beat, 0.50), (-10.4, -17.8, 16.4))
    key_prop(cam, "location", f1, (-4.2,  -19.2, 16.8))
    key_prop(tgt, "location", f0, (0.5, 0.8, -0.4))
    key_prop(tgt, "location", f1, (0.4, 1.1,  0.1))

    set_beat_visibility(col, f0, f1, total_frames)
    return cam


def build_beat_06(beat, total_frames, loop_anchor, cam_col, sfx_cues):
    """Beat 6: Cozy warm sunset crane-rise -> exact Shot 1 framing & daylight over final 1.0 s!"""
    col = new_collection("Set_06_DuskLoop")
    build_suburb_grid("S6", col, win_mat="Window_Dusk", lamp_mat="Lamp_Globe_Dusk")

    f0, f1 = beat["start_frame"], beat["end_frame"]
    eye_low = (-3.6, -6.8, 5.6)
    eye_mid = (-6.2, -10.8, 10.6)
    tgt_low = (0.1, 1.2, 0.8)
    eye_loop = loop_anchor["eye_start"]
    tgt_loop = loop_anchor["tgt_start"]

    cam, tgt = make_camera("Cam_Beat_06", cam_col, lens=loop_anchor["lens"], eye=eye_low,
                           target=tgt_low, dof_fstop=7.1)
    key_prop(cam, "location", f0, eye_low)
    key_prop(cam, "location", beat_lerp(beat, 0.48), eye_mid)
    key_prop(cam, "location", f1 - 22, eye_loop)
    key_prop(cam, "location", f1, eye_loop)

    key_prop(tgt, "location", f0, tgt_low)
    key_prop(tgt, "location", f1 - 22, tgt_loop)
    key_prop(tgt, "location", f1, tgt_loop)

    # Cozy glowing windows & streetlamp globes during dusk -> seamlessly return to daylight in last 30 frames!
    f_trans = f1 - 30
    win_em = MAT_CACHE["Window_Dusk"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    key_socket(win_em, f0, 3.8)
    key_socket(win_em, f_trans, 3.8)
    key_socket(win_em, f1, 0.0)

    lamp_em = MAT_CACHE["Lamp_Globe_Dusk"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    key_socket(lamp_em, f0, 4.5)
    key_socket(lamp_em, f_trans, 4.5)
    key_socket(lamp_em, f1, 0.1)

    sfx_cues.append({"sfx": "cut_whoosh", "frame": f0, "gain": 0.42, "pitch": 0.90})
    sfx_cues.append({"sfx": "dusk_swell", "frame": f0 + 4, "gain": 0.45, "pitch": 1.0})

    set_beat_visibility(col, f0, f1, total_frames)
    return cam


# ---------------------------------------------------------------------------
# Global Lighting & World Rig (Daylight / Factory / Warm Dusk -> Daylight Loop)
# ---------------------------------------------------------------------------
def setup_lighting_and_world(beats, total_frames):
    scene = bpy.context.scene
    world = bpy.data.worlds.new("DioramaWorld")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[1].position = 0.55

    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    c_bot = ramp.color_ramp.elements[0]
    c_top = ramp.color_ramp.elements[1]

    sun_data = bpy.data.lights.new("Sun_Key", type="SUN")
    sun_data.angle = R(4.0)
    sun = bpy.data.objects.new("Sun_Key", sun_data)
    scene.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("Sky_Fill", type="SUN")
    fill_data.angle = R(28.0)
    fill = bpy.data.objects.new("Sky_Fill", fill_data)
    fill.rotation_euler = (R(55), R(-18), R(-145))
    scene.collection.objects.link(fill)

    def key_lighting(frame, sun_rot, sun_rgb, sun_e, fill_rgb, fill_e,
                     sky_bot_hex, sky_top_hex, bg_strength):
        key_prop(sun, "rotation_euler", frame, sun_rot)
        key_prop(sun_data, "color", frame, sun_rgb)
        key_prop(sun_data, "energy", frame, sun_e)
        key_prop(fill_data, "color", frame, fill_rgb)
        key_prop(fill_data, "energy", frame, fill_e)
        c_bot.color = hex_to_linear(sky_bot_hex)
        c_bot.keyframe_insert("color", frame=frame)
        c_top.color = hex_to_linear(sky_top_hex)
        c_top.keyframe_insert("color", frame=frame)
        key_socket(bg.inputs["Strength"], frame, bg_strength)

    DAY = dict(
        sun_rot=(R(44), R(12), R(38)),
        sun_rgb=(1.0, 0.94, 0.83),
        sun_e=3.4,
        fill_rgb=(0.68, 0.84, 1.0),
        fill_e=0.75,
        sky_bot_hex="#DCEFFA",
        sky_top_hex="#64A3E0",
        bg_strength=0.95,
    )
    FACT = dict(
        sun_rot=(R(42), R(10), R(34)),
        sun_rgb=(0.94, 0.92, 0.88),
        sun_e=2.1,
        fill_rgb=(0.52, 0.70, 0.96),
        fill_e=0.52,
        sky_bot_hex="#A5C3DC",
        sky_top_hex="#426794",
        bg_strength=0.62,
    )
    DUSK = dict(
        sun_rot=(R(72), R(8), R(60)),
        sun_rgb=(1.0, 0.56, 0.28),
        sun_e=3.2,
        fill_rgb=(0.45, 0.58, 0.98),
        fill_e=0.95,
        sky_bot_hex="#F0945E",
        sky_top_hex="#263870",
        bg_strength=0.88,
    )

    b4, b5, b6 = beats[3], beats[4], beats[5]
    key_lighting(1, **DAY)
    key_lighting(b4["start_frame"] - 1, **DAY)
    key_lighting(b4["start_frame"], **FACT)
    key_lighting(b4["end_frame"], **FACT)
    key_lighting(b5["start_frame"], **DAY)
    key_lighting(b5["end_frame"], **DAY)
    key_lighting(b6["start_frame"], **DUSK)
    key_lighting(total_frames - 30, **DUSK)
    key_lighting(total_frames, **DAY)


# ---------------------------------------------------------------------------
# Scene Initialization & Build Entrypoint
# ---------------------------------------------------------------------------
def reset_scene(fps, total_frames):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Pilot_Boeing"
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1920
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.frame_current = 1

    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    scene.eevee.taa_render_samples = 32
    if hasattr(scene.eevee, "use_raytracing"):
        scene.eevee.use_raytracing = True
    if hasattr(bpy.context.view_layer, "eevee") and hasattr(bpy.context.view_layer.eevee, "ambient_occlusion_distance"):
        bpy.context.view_layer.eevee.ambient_occlusion_distance = 1.6

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.08
    return scene


def build_all():
    with open(TIMELINE_PATH, encoding="utf-8") as f:
        tl = json.load(f)

    fps = int(tl["fps"])
    total_frames = int(tl["total_frames"])
    beats = tl["beats"]
    assert len(beats) == 6, f"Expected 6 beats, found {len(beats)}"

    scene = reset_scene(fps, total_frames)
    build_palette()

    sfx_cues = []
    cam_col = new_collection("Cameras")
    cam1, loop_anchor = build_beat_01(beats[0], total_frames, cam_col, sfx_cues)
    cam2 = build_beat_02(beats[1], total_frames, cam_col, sfx_cues)
    cam3 = build_beat_03(beats[2], total_frames, cam_col, sfx_cues)
    cam4 = build_beat_04(beats[3], total_frames, cam_col, sfx_cues)
    cam5 = build_beat_05(beats[4], total_frames, cam_col, sfx_cues)
    cam6 = build_beat_06(beats[5], total_frames, loop_anchor, cam_col, sfx_cues)

    cameras = [cam1, cam2, cam3, cam4, cam5, cam6]
    scene.camera = cam1

    scene.timeline_markers.clear()
    for beat, cam in zip(beats, cameras):
        m = scene.timeline_markers.new(f"Beat_{beat['index']:02d}", frame=beat["start_frame"])
        m.camera = cam

    setup_lighting_and_world(beats, total_frames)

    os.makedirs(os.path.dirname(BLEND_OUT), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_OUT)
    with open(SFX_CUES_OUT, "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "total_frames": total_frames, "cues": sfx_cues}, f, indent=2)
    print(f"SCENE_BUILT: {BLEND_OUT} ({len(bpy.data.objects)} objects, {len(sfx_cues)} SFX cues, frames 1..{total_frames})")
    return tl, cameras


def render_contact_sheet(tl, width=540, height=960, samples=24):
    scene = bpy.context.scene
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = samples
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"

    tmp_dir = os.path.join(PROJECT_ROOT, "work", "pilot_boeing", "cs_frames")
    os.makedirs(tmp_dir, exist_ok=True)

    for beat in tl["beats"]:
        fmid = int(beat["mid_frame"])
        cam = bpy.data.objects[f"Cam_Beat_{beat['index']:02d}"]
        scene.camera = cam
        scene.frame_set(fmid)
        fpath = os.path.join(tmp_dir, f"beat_{beat['index']:02d}_f{fmid:04d}.png")
        scene.render.filepath = fpath
        bpy.ops.render.render(write_still=True)
        print(f"CS_FRAME: beat={beat['index']} frame={fmid} -> {fpath}")

    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1920
    scene.eevee.taa_render_samples = 32


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    tl, _ = build_all()
    if "--contact-sheet" in argv:
        render_contact_sheet(tl)
