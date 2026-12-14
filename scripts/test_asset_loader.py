"""Visual smoke test for engine/asset_loader.py + Poly Haven HDRI in Blender 5.3.1.

Loads 5 real CC0 props (Kenney GLB + KayKit glTF) onto a ground plane under
bizarre_daylight.hdr, verifies grounding + blender-asset-qa, and renders
review/asset_smoke_test.png (540x960, BLENDER_EEVEE).

Usage:
    /Applications/Blender.app/Contents/MacOS/Blender -b -P scripts/test_asset_loader.py
"""
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / ".agents" / "skills" / "blender-asset-qa" / "scripts"))

from engine.asset_loader import apply_hdri, load_asset
import qa_check

OUT_PNG = str(PROJECT_ROOT / "review" / "asset_smoke_test.png")


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 540
    sc.render.resolution_y = 960
    sc.render.resolution_percentage = 100
    sc.eevee.taa_render_samples = 24
    if hasattr(sc.eevee, "use_raytracing"):
        sc.eevee.use_raytracing = True
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        sc.view_settings.look = "None"
    return sc


def make_ground():
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= 28.0
        v.co.y *= 28.0
        v.co.z = (v.co.z - 0.5) * 0.4  # top surface at exact z = 0.0
    me = bpy.data.meshes.new("Ground")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Ground", me)
    bpy.context.scene.collection.objects.link(obj)
    mat = bpy.data.materials.new("Ground_Mat")
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.14, 0.24, 0.09, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.85
    me.materials.append(mat)
    return obj


def check_grounded(root_empty):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    zs = []
    meshes = []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        p = o.parent
        while p is not None:
            if p == root_empty:
                meshes.append(o)
                break
            p = p.parent
    for o in meshes:
        ev = o.evaluated_get(depsgraph)
        mw = ev.matrix_world
        for c in ev.bound_box:
            zs.append((mw @ Vector(c)).z)
    return (min(zs), max(zs), [o.name for o in meshes]) if zs else (0.0, 0.0, [])


def main():
    sc = reset_scene()
    apply_hdri("bizarre_daylight", strength=0.85, rotation_z_deg=25.0)

    # Warm crisp sun key light complementing the HDRI
    sun_data = bpy.data.lights.new("Sun_Key", type="SUN")
    sun_data.energy = 2.6
    sun_data.color = (1.0, 0.95, 0.86)
    sun_data.angle = math.radians(3.5)
    sun = bpy.data.objects.new("Sun_Key", sun_data)
    sun.rotation_euler = (math.radians(46), math.radians(10), math.radians(32))
    sc.collection.objects.link(sun)

    make_ground()

    # 5 real downloaded CC0 props (Kenney GLB + KayKit glTF) arranged cleanly in two staggered rows
    specs = [
        ("Smoke_Industrial", "kenney_industrial__building_a", (-1.8,  2.2, 0.0), (0, 0,  18), 3.0),
        ("Smoke_Suburban",   "kenney_suburban__building_type_b", ( 1.8,  2.0, 0.0), (0, 0, -16), 2.5),
        ("Smoke_Tree",       "kenney_nature__tree_oak",       (-2.2, -0.8, 0.0), (0, 0,   0), 2.6),
        ("Smoke_Car",        "kaykit_city__car_sedan",        ( 0.0, -1.2, 0.0), (0, 0,  28), 1.15),
        ("Smoke_Character",  "kenney_characters__character_male_a", ( 1.8, -1.3, 0.0), (0, 0, -22), 1.75),
    ]

    print("=== LOAD & GROUNDING CHECK ===")
    for name, asset_id, loc, rot, th in specs:
        root = load_asset(asset_id, location=loc, rotation_deg=rot, target_height_m=th, name=name)
        zmin, zmax, mnames = check_grounded(root)
        res = qa_check.run(objects=mnames, profile="render")
        print(
            f"{name:18s} ({asset_id}): z=[{zmin:+.4f}, {zmax:.3f}] (target {th:.2f}m) | "
            f"qa_pass={res['pass']} errs={len(res['errors'])} {res['errors'][:1]}"
        )

    # Portrait camera framing all 5 props cleanly inside safe area
    cam_data = bpy.data.cameras.new("SmokeCam")
    cam_data.lens = 42.0
    cam_data.sensor_fit = "VERTICAL"
    cam_data.sensor_height = 36.0
    cam = bpy.data.objects.new("SmokeCam", cam_data)
    cam.location = (0.0, -15.5, 5.2)
    sc.collection.objects.link(cam)

    tgt = bpy.data.objects.new("SmokeTarget", None)
    tgt.location = (0.0, 0.4, 1.35)
    sc.collection.objects.link(tgt)
    con = cam.constraints.new("TRACK_TO", name="TrackTarget")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    sc.camera = cam

    os.makedirs(os.path.dirname(OUT_PNG), exist_ok=True)
    sc.render.filepath = OUT_PNG
    bpy.ops.render.render(write_still=True)
    print("SMOKE_RENDER_OK:", OUT_PNG)


if __name__ == "__main__":
    main()
