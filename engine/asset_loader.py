"""Blender 5.3.1 CC0 asset loader, PBR polish, character animator & HDRI helper.

Loads .glb/.gltf models resolved from assets/catalog.json, grounds them cleanly
so the parent Empty sits at bottom center (x_center=0, y_center=0, z_min=0),
optionally scales to an exact target height, and automatically applies:
  - Auto-bevel + smooth-by-angle on static low-poly props (kills blocky 90° edges)
  - Procedural Ambient Occlusion crevice shading (preserves atlas textures)
  - Unified matte stylized diorama roughness/specular
  - Rigged character bone posing & animation (kills dead T-pose permanently!)
  - AmbientCG 1K PBR surface materials (wood, rock, dirt, metal)
  - Poly Haven 2k HDRI world lighting
"""
import json
import math
import os
import random
from pathlib import Path

import bpy
from mathutils import Vector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = PROJECT_ROOT / "assets" / "catalog.json"
HDRI_DIR = PROJECT_ROOT / "assets" / "packs" / "hdri"
TEX_DIR = PROJECT_ROOT / "assets" / "packs" / "textures"

_CATALOG_BY_ID = None
R = math.radians


def _get_catalog():
    global _CATALOG_BY_ID
    if _CATALOG_BY_ID is None:
        items = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        _CATALOG_BY_ID = {it["id"]: it for it in items}
    return _CATALOG_BY_ID


def _world_bounds(objs):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    xs, ys, zs = [], [], []
    for obj in objs:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(depsgraph)
        mw = ev.matrix_world
        for corner in ev.bound_box:
            w = mw @ Vector(corner)
            xs.append(w.x)
            ys.append(w.y)
            zs.append(w.z)
    if not xs:
        return Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))
    return Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))


def _polish_meshes(objs, bevel_width=0.012):
    """Add subtle bevel + smooth-by-angle on static low-poly meshes (skip skinned meshes)."""
    has_armature = any(o.type == "ARMATURE" for o in objs)
    for obj in objs:
        if obj.type != "MESH" or not obj.data or len(obj.data.polygons) == 0:
            continue
        # Never bevel skinned character meshes or already high-poly PBR scans (> 6000 polys)
        is_skinned = has_armature or any(m.type == "ARMATURE" for m in obj.modifiers)
        me = obj.data
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        try:
            me.set_sharp_from_angle(angle=R(38))
        except Exception:
            pass
        if not is_skinned and len(me.polygons) < 4000 and bevel_width > 0.0:
            if "DioramaBevel" not in obj.modifiers:
                mod = obj.modifiers.new("DioramaBevel", "BEVEL")
                mod.width = bevel_width
                mod.segments = 2
                mod.limit_method = "ANGLE"
                mod.angle_limit = R(32)
                mod.use_clamp_overlap = True


def _polish_materials(objs, diorama_roughness=0.72, specular_ior=0.35, ao_strength=0.30):
    """Harmonize matte diorama roughness and inject subtle AO crevice darkening."""
    visited = set()
    for obj in objs:
        if obj.type != "MESH" or not obj.data:
            continue
        for mat in obj.data.materials:
            if mat is None or mat.name in visited or not mat.node_tree:
                continue
            visited.add(mat.name)
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            rough = bsdf.inputs.get("Roughness")
            if rough is not None and not rough.is_linked:
                rough.default_value = diorama_roughness
            spec = bsdf.inputs.get("Specular IOR Level")
            if spec is not None and not spec.is_linked:
                spec.default_value = specular_ior

            # Inject procedural Ambient Occlusion multiplier into Base Color (idempotent)
            if ao_strength > 0.0 and not any(n.name == "DioramaAO" for n in nt.nodes):
                bc_in = bsdf.inputs["Base Color"]
                ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
                ao.name = "DioramaAO"
                ao.samples = 8
                ao.inputs["Distance"].default_value = 0.45

                mix = nt.nodes.new("ShaderNodeMix")
                mix.name = "DioramaAOMix"
                mix.data_type = "RGBA"
                mix.blend_type = "MULTIPLY"
                mix.inputs["Factor"].default_value = ao_strength

                if bc_in.is_linked:
                    src_sock = bc_in.links[0].from_socket
                    nt.links.remove(bc_in.links[0])
                    nt.links.new(src_sock, mix.inputs[6])
                else:
                    mix.inputs[6].default_value = tuple(bc_in.default_value)
                nt.links.new(ao.outputs["AO"], mix.inputs[7])
                nt.links.new(mix.outputs[2], bc_in)


def load_asset(
    asset_id,
    location=(0, 0, 0),
    rotation_deg=(0, 0, 0),
    target_height_m=None,
    scale=1.0,
    collection=None,
    diorama_roughness=0.72,
    name=None,
    polish=True,
    ao_strength=0.30,
):
    """Import a cataloged CC0 asset, ground at bottom-center Empty, polish, and return Empty."""
    catalog = _get_catalog()
    if asset_id not in catalog:
        raise KeyError(f"Unknown asset_id '{asset_id}' in {CATALOG_PATH}")

    filepath = str((PROJECT_ROOT / catalog[asset_id]["path"]).resolve())
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Asset file missing: {filepath}")

    target_col = collection or bpy.context.scene.collection

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=filepath)
    raw_new = [o for o in bpy.data.objects if o not in before]
    if not raw_new:
        raise RuntimeError(f"glTF import produced no objects for {filepath}")

    # Filter out Blender glTF bone-shape helper meshes ('glTF_not_exported' / unlinked)
    new_objs = []
    for o in raw_new:
        col_names = {c.name for c in o.users_collection}
        if not col_names or any(cn.startswith("glTF_not_exported") for cn in col_names):
            o.hide_viewport = True
            o.hide_render = True
            continue
        new_objs.append(o)
    if not new_objs:
        raise RuntimeError(f"glTF import produced only helper objects for {filepath}")

    for o in new_objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        target_col.objects.link(o)

    root = bpy.data.objects.new(name or asset_id, None)
    root.empty_display_size = 0.25
    target_col.objects.link(root)

    new_set = set(new_objs)
    top_level = [o for o in new_objs if o.parent is None or o.parent not in new_set]
    for o in top_level:
        o.parent = root

    bpy.context.view_layer.update()

    bmin, bmax = _world_bounds(new_objs)
    cx = 0.5 * (bmin.x + bmax.x)
    cy = 0.5 * (bmin.y + bmax.y)
    cz = bmin.z
    offset = Vector((-cx, -cy, -cz))
    for o in top_level:
        o.location = o.location + offset

    bpy.context.view_layer.update()

    cur_h = max(0.0, bmax.z - bmin.z)
    final_scale = float(scale)
    if target_height_m is not None and cur_h > 1e-5:
        final_scale = (float(target_height_m) / cur_h) * float(scale)
    root.scale = (final_scale, final_scale, final_scale)

    root.rotation_euler = tuple(math.radians(a) for a in rotation_deg)
    root.location = tuple(location)

    if polish:
        _polish_meshes(new_objs)
    if diorama_roughness is not None:
        _polish_materials(new_objs, diorama_roughness=diorama_roughness, ao_strength=ao_strength if polish else 0.0)

    # Auto-drop T-pose arms on rigged characters even if caller forgets animate_character()!
    arm = _find_armature(root)
    if arm is not None:
        _apply_relaxed_pose(arm)

    bpy.context.view_layer.update()
    return root


def _find_armature(root):
    for o in bpy.data.objects:
        if o.type != "ARMATURE":
            continue
        p = o
        while p is not None:
            if p == root:
                return o
            p = p.parent
    return None


def _apply_relaxed_pose(arm):
    """Immediately drop rigid T-pose arms down to a natural relaxed stance."""
    pb = arm.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"
    if "arm-left" in pb:
        pb["arm-left"].rotation_euler = (R(6), R(0), R(-62))
    if "arm-right" in pb:
        pb["arm-right"].rotation_euler = (R(6), R(0), R(62))


def animate_character(root, mode="idle", f_start=1, f_end=120, seed=0):
    """Animate rigged Kenney character bones across [f_start..f_end] so people feel alive!

    Modes: 'idle' | 'cheer' | 'row' | 'duck'
    """
    arm = _find_armature(root)
    if arm is None:
        return
    rng = random.Random(seed)
    pb = arm.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def krot(bname, fr, deg_xyz):
        if bname not in pb:
            return
        b = pb[bname]
        b.rotation_euler = tuple(R(a) for a in deg_xyz)
        b.keyframe_insert("rotation_euler", frame=fr)

    phase = rng.uniform(0.0, math.tau)
    step = max(6, int((f_end - f_start) / 10))
    frames = list(range(int(f_start), int(f_end), step)) + [int(f_end)]

    for i, fr in enumerate(frames):
        t = i * 0.85 + phase
        s = math.sin(t)
        c = math.cos(t * 0.7)
        if mode == "cheer":
            # Excited arms pumping overhead + joyful head & torso sway!
            krot("arm-left",  fr, (18 + 14 * s, 0,  42 + 22 * s))
            krot("arm-right", fr, (18 - 14 * s, 0, -42 - 22 * s))
            krot("torso",     fr, (4 + 5 * s, 6 * c, 8 * c))
            krot("head",      fr, (-8 + 8 * s, 5 * c, 10 * c))
            krot("leg-left",  fr, (8 * s, 0, 0))
            krot("leg-right", fr, (-8 * s, 0, 0))
        elif mode == "row":
            # Rhythmic boat rowing: torso leans forward/back, arms pull in unison!
            krot("torso",     fr, (14 + 18 * s, 0, 0))
            krot("arm-left",  fr, (38 + 26 * s, 0, -48))
            krot("arm-right", fr, (38 + 26 * s, 0,  48))
            krot("head",      fr, (-6 - 8 * s, 4 * c, 0))
        elif mode == "duck":
            # Startled explosion duck: hunched torso + arms shielding head!
            krot("torso",     fr, (26 + 6 * s, 4 * c, 0))
            krot("arm-left",  fr, (35, 10,  58 + 8 * s))
            krot("arm-right", fr, (35, -10, -58 - 8 * s))
            krot("head",      fr, (18 + 6 * s, 0, 8 * c))
        else:  # idle
            # Natural relaxed stance: arms gently down, subtle breathing & curious head look!
            krot("arm-left",  fr, (6 + 5 * s, 0, -60 + 4 * c))
            krot("arm-right", fr, (6 - 5 * s, 0,  60 - 4 * c))
            krot("torso",     fr, (2 * s, 2 * c, 3 * c))
            krot("head",      fr, (3 * s, 4 * c, 14 * c))


def make_pbr_material(name, tex_key, uv_scale=3.0, tint_hex=None, tint_factor=0.35, roughness_mult=1.0):
    """Build a Blender 5.3 PBR material using downloaded AmbientCG 1K CC0 textures (box-mapped)."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    tdir = TEX_DIR / tex_key
    col_p = next(tdir.glob("*Color*.jpg"), None) if tdir.exists() else None
    rgh_p = next(tdir.glob("*Roughness*.jpg"), None) if tdir.exists() else None
    nrm_p = next(tdir.glob("*NormalGL*.jpg"), None) if tdir.exists() else None

    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (uv_scale, uv_scale, uv_scale)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    if col_p:
        tex_c = nt.nodes.new("ShaderNodeTexImage")
        tex_c.image = bpy.data.images.load(str(col_p), check_existing=True)
        tex_c.projection = "BOX"
        tex_c.projection_blend = 0.25
        nt.links.new(mp.outputs["Vector"], tex_c.inputs["Vector"])
        if tint_hex:
            h = tint_hex.lstrip("#")
            rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
            lin = tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb) + (1.0,)
            mx = nt.nodes.new("ShaderNodeMix")
            mx.data_type = "RGBA"
            mx.blend_type = "MIX"
            mx.inputs["Factor"].default_value = tint_factor
            mx.inputs[7].default_value = lin
            nt.links.new(tex_c.outputs["Color"], mx.inputs[6])
            nt.links.new(mx.outputs[2], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tex_c.outputs["Color"], bsdf.inputs["Base Color"])

    if rgh_p:
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        img_r = bpy.data.images.load(str(rgh_p), check_existing=True)
        img_r.colorspace_settings.name = "Non-Color"
        tex_r.image = img_r
        tex_r.projection = "BOX"
        tex_r.projection_blend = 0.25
        nt.links.new(mp.outputs["Vector"], tex_r.inputs["Vector"])
        if abs(roughness_mult - 1.0) > 0.01:
            mul = nt.nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            mul.inputs[1].default_value = roughness_mult
            nt.links.new(tex_r.outputs["Color"], mul.inputs[0])
            nt.links.new(mul.outputs["Value"], bsdf.inputs["Roughness"])
        else:
            nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])

    if nrm_p:
        tex_n = nt.nodes.new("ShaderNodeTexImage")
        img_n = bpy.data.images.load(str(nrm_p), check_existing=True)
        img_n.colorspace_settings.name = "Non-Color"
        tex_n.image = img_n
        tex_n.projection = "BOX"
        tex_n.projection_blend = 0.25
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.55
        nt.links.new(mp.outputs["Vector"], tex_n.inputs["Vector"])
        nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def apply_hdri(mood, strength=1.0, rotation_z_deg=0.0):
    """Load assets/packs/hdri/<mood>.hdr into the active scene's World shader (Blender 5.3)."""
    fname = mood if mood.endswith(".hdr") else f"{mood}.hdr"
    hdr_path = (HDRI_DIR / fname).resolve()
    if not hdr_path.exists():
        raise FileNotFoundError(f"HDRI not found: {hdr_path}")

    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new(f"World_{mood}")
    world = scene.world
    nt = world.node_tree
    nt.nodes.clear()

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value[2] = math.radians(rotation_z_deg)

    env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
    img = bpy.data.images.load(str(hdr_path), check_existing=True)
    env_tex.image = img

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = float(strength)

    out = nt.nodes.new("ShaderNodeOutputWorld")

    nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env_tex.inputs["Vector"])
    nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world
